"""Thumbnails for the web UI: a JPEG (max 480 px) for any file or folder the sorter handled.

Video -> frame at 15 %, image -> scaled copy, EPUB -> embedded cover, CBZ -> first page,
audio -> embedded art or cover.jpg next to it, PDF -> first page (pdftoppm).
Folders use a cover/folder image if present, else the first file that yields a thumbnail.
Results are cached in /config/thumbs keyed by path + mtime; misses are cached too.
"""
from __future__ import annotations

import hashlib
import io
import logging
import posixpath
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import config
from .detect import AUDIO, AUDIOBOOK, IMAGE, RAW, VIDEO

log = logging.getLogger("sorter.thumbs")
SIZE = 480
COVER_NAMES = ("cover", "folder", "front", "poster", "albumart")
_PDFTOPPM = shutil.which("pdftoppm")


def cache_dir() -> Path:
    d = config.DB_PATH.parent / "thumbs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key(p: Path) -> str:
    try:
        st = p.stat()
        stamp = f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        stamp = "missing"
    return hashlib.sha1(f"{p}|{stamp}".encode()).hexdigest()


def _jpeg(data: bytes) -> bytes | None:
    try:
        from PIL import Image, ImageOps
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((SIZE, SIZE))
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            out = io.BytesIO()
            im.save(out, "JPEG", quality=82, optimize=True)
            return out.getvalue()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ per type
def _video(p: Path) -> bytes | None:
    try:
        d = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of",
                            "default=nw=1:nk=1", str(p)], capture_output=True, text=True, timeout=60).stdout
        t = max(0.0, float(d.strip() or 0) * 0.15)
    except (ValueError, subprocess.SubprocessError):
        t = 0.0
    try:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-ss", f"{t:.1f}", "-i", str(p), "-frames:v", "1",
                            "-vf", f"scale='min({SIZE},iw)':-2", "-f", "image2pipe", "-vcodec", "mjpeg",
                            "pipe:1"], capture_output=True, timeout=120)
        return r.stdout or None
    except subprocess.SubprocessError:
        return None


def _image(p: Path) -> bytes | None:
    if p.suffix.lower() in RAW:                        # RAW: let ffmpeg/exiftool-free path try the embedded preview
        return _video(p)
    try:
        return _jpeg(p.read_bytes())
    except OSError:
        return None


def _epub(p: Path) -> bytes | None:
    ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container", "opf": "http://www.idpf.org/2007/opf"}
    try:
        with zipfile.ZipFile(p) as z:
            opf_path = ET.fromstring(z.read("META-INF/container.xml")).find(".//c:rootfile", ns).attrib["full-path"]
            opf = ET.fromstring(z.read(opf_path))
            base = posixpath.dirname(opf_path)
            items = {i.attrib.get("id"): i.attrib for i in opf.findall(".//opf:manifest/opf:item", ns)}
            href = None
            for i in items.values():                                  # EPUB3
                if "cover-image" in i.get("properties", ""):
                    href = i.get("href")
            if not href:                                              # EPUB2 <meta name="cover" content="id">
                for m in opf.findall(".//opf:metadata/opf:meta", ns):
                    if m.attrib.get("name") == "cover" and m.attrib.get("content") in items:
                        href = items[m.attrib["content"]].get("href")
            if not href:                                              # any image called cover
                href = next((i.get("href") for i in items.values()
                             if i.get("media-type", "").startswith("image/") and "cover" in i.get("href", "").lower()),
                            None)
            if not href:
                return None
            return _jpeg(z.read(posixpath.normpath(posixpath.join(base, href))))
    except Exception:  # noqa: BLE001
        return None


def _cbz(p: Path) -> bytes | None:
    try:
        with zipfile.ZipFile(p) as z:
            pages = sorted(n for n in z.namelist() if Path(n).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
            return _jpeg(z.read(pages[0])) if pages else None
    except Exception:  # noqa: BLE001
        return None


def _audio(p: Path) -> bytes | None:
    try:
        from mutagen import File as MFile
        m = MFile(p)
    except Exception:  # noqa: BLE001
        m = None
    if m is not None:
        pics = getattr(m, "pictures", None)                           # FLAC / OGG
        if pics:
            return _jpeg(pics[0].data)
        tags = m.tags or {}
        for k in list(tags.keys()):
            if str(k).startswith("APIC"):                             # MP3
                return _jpeg(tags[k].data)
        if "covr" in tags and tags["covr"]:                           # MP4 / M4B
            return _jpeg(bytes(tags["covr"][0]))
    return _folder_cover(p.parent)


def _pdf(p: Path) -> bytes | None:
    if not _PDFTOPPM:
        return None
    with tempfile.TemporaryDirectory() as td:
        try:
            subprocess.run([_PDFTOPPM, "-f", "1", "-l", "1", "-scale-to", str(SIZE), "-jpeg", str(p),
                            f"{td}/page"], capture_output=True, timeout=120)
        except subprocess.SubprocessError:
            return None
        out = sorted(Path(td).glob("page*.jpg"))
        return out[0].read_bytes() if out else None


def _folder_cover(d: Path) -> bytes | None:
    try:
        for f in sorted(d.iterdir()):
            if f.is_file() and f.suffix.lower() in IMAGE and f.stem.lower() in COVER_NAMES:
                return _image(f)
    except OSError:
        pass
    return None


def make(p: Path) -> bytes | None:
    if p.is_dir():
        if c := _folder_cover(p):
            return c
        for f in sorted(x for x in p.rglob("*") if x.is_file())[:200]:
            if (data := _file(f)) is not None:
                return data
        return None
    return _file(p)


def _file(p: Path) -> bytes | None:
    ext = p.suffix.lower()
    if ext in VIDEO:
        return _video(p)
    if ext in IMAGE or ext in RAW:
        return _image(p)
    if ext == ".epub":
        return _epub(p)
    if ext in (".cbz",):
        return _cbz(p)
    if ext in AUDIO or ext in AUDIOBOOK:
        return _audio(p)
    if ext == ".pdf":
        return _pdf(p)
    return None


def get(p: Path) -> Path | None:
    """Cached thumbnail path for p, or None if no preview can be made."""
    cache = cache_dir()
    k = _key(p)
    hit, miss = cache / f"{k}.jpg", cache / f"{k}.none"
    if hit.exists():
        return hit
    if miss.exists() or not p.exists():
        return None
    data = None
    try:
        data = make(p)
    except Exception:  # noqa: BLE001
        log.exception("thumbnail failed for %s", p)
    if not data:
        miss.touch()
        return None
    hit.write_bytes(data)
    return hit
