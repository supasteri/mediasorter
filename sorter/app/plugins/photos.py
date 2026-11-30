"""Photos + camera videos -> library/photos/YYYY/YYYY-MM/<original name>

Date, in order: EXIF/QuickTime metadata (exiftool, else Pillow, else ffprobe) -> date in the file name
(IMG_20230105_101500, PXL_..., IMG-20230105-WA0001, 2023-01-05 10.15.00) -> _undated/. File mtime is
not trusted (copies reset it) unless PHOTO_USE_MTIME=true.
Sidecars (.xmp, .aae, Google Takeout .json) travel with their photo. Exact duplicates (sha1) go to
_review/duplicates/photos. Layout works as an Immich "external library" or with PhotoPrism.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .. import config, db
from ..detect import IMAGE, RAW, VIDEO
from ..fsops import sha1
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

log = logging.getLogger("sorter.photos")

CAMERA_NAME = re.compile(
    r"^(?:(?:img|vid|pxl|dsc[nf]?|_dsc|mvi|mov|gopr|g[hx]\d\d|dji|sam|wp|p\d)[_-]?\d{3,}"
    r"|(?:img|vid)-\d{8}-wa\d+|\d{8}[_-]\d{6}|\d{4}-\d{2}-\d{2}[ _]\d{2}[.-]\d{2}"
    r"|screenshot|screen shot|signal-\d{4}|photo[_-]\d|video[_-]\d)", re.I)
NAME_DT = [
    re.compile(r"(?P<y>(?:19|20)\d\d)[-_.]?(?P<m>[01]\d)[-_.]?(?P<d>[0-3]\d)[ _T-]?(?P<H>[0-2]\d)[-_.:]?"
               r"(?P<M>[0-5]\d)[-_.:]?(?P<S>[0-5]\d)"),
    re.compile(r"(?:IMG|VID|PXL|Screenshot)[-_](?P<y>(?:19|20)\d\d)(?P<m>[01]\d)(?P<d>[0-3]\d)", re.I),
]
SIDE_EXT = (".xmp", ".aae", ".json")
_EXIFTOOL = shutil.which("exiftool")


def _parse_dt(s) -> datetime | None:
    if not s:
        return None
    s = str(s).strip()
    for fmt, n in (("%Y:%m:%d %H:%M:%S", 19), ("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d %H:%M:%S", 19),
                   ("%Y:%m:%d", 10), ("%Y-%m-%d", 10)):
        try:
            dt = datetime.strptime(s[:n], fmt)
        except ValueError:
            continue
        return dt if 1970 < dt.year <= datetime.now().year + 1 else None
    return None


def _exiftool(files: list[Path]) -> dict[Path, dict]:
    if not _EXIFTOOL or not files:
        return {}
    out = {}
    for i in range(0, len(files), 200):
        chunk = files[i:i + 200]
        try:
            r = subprocess.run([_EXIFTOOL, "-json", "-n", "-q", "-DateTimeOriginal", "-CreateDate",
                                "-MediaCreateDate", "-CreationDate", "-GPSLatitude", "-GPSLongitude", "-Make",
                                "-Model", *map(str, chunk)], capture_output=True, text=True, timeout=600)
            for row in json.loads(r.stdout or "[]"):
                out[Path(row["SourceFile"])] = row
        except (subprocess.SubprocessError, ValueError) as e:
            log.warning("exiftool failed: %s", e)
    return out


def _pillow(f: Path) -> dict:
    try:
        from PIL import Image
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        with Image.open(f) as im:
            ex = im.getexif()
            sub = ex.get_ifd(0x8769)
            return {"DateTimeOriginal": sub.get(36867) or sub.get(36868) or ex.get(306),
                    "Make": ex.get(271), "Model": ex.get(272)}
    except Exception:  # noqa: BLE001
        return {}


def _ffprobe_dt(f: Path) -> datetime | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(f)],
                           capture_output=True, text=True, timeout=60)
        tags = json.loads(r.stdout or "{}").get("format", {}).get("tags", {})
        return _parse_dt(tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time"))
    except (subprocess.SubprocessError, ValueError):
        return None


def _name_dt(name: str) -> datetime | None:
    for pat in NAME_DT:
        if m := pat.search(name):
            d = m.groupdict()
            try:
                dt = datetime(int(d["y"]), int(d["m"]), int(d["d"]), int(d.get("H") or 0), int(d.get("M") or 0),
                              int(d.get("S") or 0))
            except ValueError:
                continue
            if 1970 < dt.year <= datetime.now().year + 1:
                return dt
    return None


def date_of(f: Path, exif: dict) -> tuple[datetime | None, str]:
    for k in ("DateTimeOriginal", "CreateDate", "MediaCreateDate", "CreationDate"):
        if dt := _parse_dt(exif.get(k)):
            return dt, "exif"
    if f.suffix.lower() in VIDEO and (dt := _ffprobe_dt(f)):
        return dt, "container"
    if dt := _name_dt(f.name):
        return dt, "filename"
    if config.flag("PHOTO_USE_MTIME"):
        return datetime.fromtimestamp(f.stat().st_mtime), "mtime"
    return None, "none"


def is_camera_file(f: Path) -> bool:
    return bool(CAMERA_NAME.match(f.stem)) or "dcim" in (p.lower() for p in f.parts)


def _sidecars(f: Path) -> list[Path]:
    out = []
    for c in f.parent.iterdir():
        if c == f or not c.is_file() or c.suffix.lower() not in SIDE_EXT:
            continue
        if c.stem in (f.stem, f.name) or c.name.startswith(f.name + "."):     # IMG_1.xmp, IMG_1.jpg.json
            out.append(c)
    return out


class PhotosPlugin(Plugin):
    name = "photos"
    module = "photos"
    label = "Photos"
    SETTINGS = [destination("photos", "Photos")]
    priority = 55

    def match(self, unit: Unit) -> float:
        media = [f for f in unit.files if f.suffix.lower() in IMAGE | RAW | VIDEO]
        if not media:
            return 0.0
        camera = sum(is_camera_file(f) for f in media)
        if camera / len(media) >= 0.6:
            return 0.85                       # beats video (0.8): phone/camera clips aren't movies
        return 0.7 if unit.kind == "image" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        media = [f for f in unit.files if f.suffix.lower() in IMAGE | RAW | VIDEO]
        meta_all = _exiftool(media)
        for f in media:
            exif = meta_all.get(f) or (_pillow(f) if f.suffix.lower() in IMAGE else {})
            dt, src = date_of(f, exif)
            meta = {"date": dt.isoformat() if dt else None, "date_source": src,
                    "camera": " ".join(x for x in (exif.get("Make"), exif.get("Model")) if x) or None,
                    "gps": [exif.get("GPSLatitude"), exif.get("GPSLongitude")] if exif.get("GPSLatitude") else None}

            digest = sha1(f)
            if (dup := db.known_hash(digest)) and Path(dup).exists():
                ctx.place(f, ctx.review / "duplicates" / "photos" / ctx.clean(f.name), "photo_duplicate",
                          {**meta, "existing": dup})
                continue

            base = ctx.lib / "photos"
            if f.stem.lower().startswith(("screenshot", "screen shot")):
                base = base / "screenshots"
            folder = base / f"{dt:%Y}" / f"{dt:%Y-%m}" if dt else base / "_undated"
            name = (f"{dt:%Y%m%d_%H%M%S}{f.suffix.lower()}" if dt and config.flag("PHOTO_RENAME") else
                    ctx.clean(f.name))
            dst = ctx.place(f, folder / name, "photo" if f.suffix.lower() not in VIDEO else "camera_video", meta)
            for s in _sidecars(f):
                ctx.place(s, dst.parent / (dst.name + s.name[len(f.name):] if s.name.startswith(f.name)
                                           else dst.stem + s.suffix), "photo_sidecar")
            if not config.DRY_RUN:
                db.remember_hash(digest, dst)


PLUGINS = [PhotosPlugin()]
