"""Read embedded metadata from ebooks and audiobooks. No network here."""
from __future__ import annotations

import logging
import re
import struct
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import isbn as isbnlib
from .model import BookMeta

log = logging.getLogger("sorter.books.extract")

NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}


# ------------------------------------------------------------------ EPUB
def epub(p: Path) -> BookMeta:
    m = BookMeta(source="file")
    try:
        with zipfile.ZipFile(p) as z:
            root = ET.fromstring(z.read("META-INF/container.xml"))
            opf_path = root.find(".//c:rootfile", NS).attrib["full-path"]
            opf = ET.fromstring(z.read(opf_path))
    except Exception as e:  # noqa: BLE001
        log.debug("epub parse failed %s: %s", p, e)
        return m
    md = opf.find("opf:metadata", NS)
    if md is None:
        return m

    def all_(tag):
        return [(e.text or "").strip() for e in md.findall(f"dc:{tag}", NS) if (e.text or "").strip()]

    titles = all_("title")
    m.title = titles[0] if titles else None
    creators = []
    for e in md.findall("dc:creator", NS):
        role = e.attrib.get(f"{{{NS['opf']}}}role", "aut")
        if (e.text or "").strip() and role in ("aut", ""):
            creators.append(e.text.strip())
    m.authors = creators or all_("creator")
    m.language = (all_("language") or [None])[0]
    dates = all_("date")
    if dates and (y := re.search(r"\b(1[5-9]\d\d|20\d\d)\b", dates[0])):
        m.year = y.group(1)
    for ident in all_("identifier"):
        if n := isbnlib.normalise(ident.replace("urn:isbn:", "")):
            m.isbn = n
            break
    # Calibre (EPUB2) and EPUB3 series metadata
    for meta in md.findall("opf:meta", NS):
        name, prop = meta.attrib.get("name", ""), meta.attrib.get("property", "")
        if name == "calibre:series":
            m.series = meta.attrib.get("content")
        elif name == "calibre:series_index":
            m.volume = meta.attrib.get("content")
        elif prop == "belongs-to-collection" and not m.series:
            m.series = (meta.text or "").strip() or None
        elif prop == "group-position" and not m.volume:
            m.volume = (meta.text or "").strip() or None
    m.confidence = 0.75 if m.title and m.authors else 0.2       # retail EPUB metadata is usually right
    return m


# ------------------------------------------------------------------ MOBI / AZW3
_EXTH = {100: "author", 503: "title", 104: "isbn", 106: "date", 113: "asin", 524: "language"}


def mobi(p: Path) -> BookMeta:
    m = BookMeta(source="file")
    try:
        with open(p, "rb") as f:
            head = f.read(78)
            if len(head) < 78:
                return m
            nrec = struct.unpack(">H", head[76:78])[0]
            offsets = [struct.unpack(">I", f.read(8)[:4])[0] for _ in range(min(nrec, 2))]
            f.seek(offsets[0])
            rec0 = f.read(64 * 1024)
    except Exception as e:  # noqa: BLE001
        log.debug("mobi parse failed %s: %s", p, e)
        return m
    if rec0[16:20] != b"MOBI":
        return m
    mobi_len = struct.unpack(">I", rec0[20:24])[0]
    exth_flag = struct.unpack(">I", rec0[16 + 0x70:16 + 0x74])[0]
    vals: dict[str, list[str]] = {}
    if exth_flag & 0x40:
        pos = 16 + mobi_len
        if rec0[pos:pos + 4] == b"EXTH":
            count = struct.unpack(">I", rec0[pos + 8:pos + 12])[0]
            pos += 12
            for _ in range(count):
                if pos + 8 > len(rec0):
                    break
                rtype, rlen = struct.unpack(">II", rec0[pos:pos + 8])
                if rlen < 8:
                    break
                data = rec0[pos + 8:pos + rlen]
                if rtype in _EXTH:
                    vals.setdefault(_EXTH[rtype], []).append(data.decode("utf-8", "replace").strip())
                pos += rlen
    if not vals.get("title"):
        # full name from MOBI header
        off, ln = struct.unpack(">II", rec0[16 + 0x44:16 + 0x4C])
        if 0 < off < len(rec0):
            vals["title"] = [rec0[off:off + ln].decode("utf-8", "replace").strip()]
    m.title = (vals.get("title") or [None])[0]
    m.authors = [a for a in vals.get("author", []) if a]
    m.asin = (vals.get("asin") or [None])[0]
    m.language = (vals.get("language") or [None])[0]
    for i in vals.get("isbn", []):
        if n := isbnlib.normalise(i):
            m.isbn = n
            break
    if (d := (vals.get("date") or [""])[0]) and (y := re.search(r"\b(1[5-9]\d\d|20\d\d)\b", d)):
        m.year = y.group(1)
    m.confidence = 0.75 if m.title and m.authors else 0.2
    return m


# ------------------------------------------------------------------ PDF
def pdf(p: Path, text_pages: int = 6) -> tuple[BookMeta, dict]:
    """Returns (meta, facts) where facts = {pages, text, has_outline} for the book-vs-document test."""
    m, facts = BookMeta(source="file"), {"pages": 0, "text": "", "has_outline": False}
    try:
        from pypdf import PdfReader
        r = PdfReader(str(p), strict=False)
        facts["pages"] = len(r.pages)
        info = r.metadata or {}
        m.title = (info.get("/Title") or "").strip() or None
        a = (info.get("/Author") or "").strip()
        m.authors = [x.strip() for x in re.split(r";|&| and ", a) if x.strip()] if a else []
        try:
            facts["has_outline"] = bool(r.outline)
        except Exception:  # noqa: BLE001
            pass
        chunks = []
        idx = list(range(min(text_pages, len(r.pages))))
        if len(r.pages) > text_pages:            # copyright page is sometimes at the back
            idx.append(len(r.pages) - 1)
        for i in idx:
            try:
                chunks.append(r.pages[i].extract_text() or "")
            except Exception:  # noqa: BLE001
                pass
        facts["text"] = "\n".join(chunks)[:20000]
    except Exception as e:  # noqa: BLE001
        log.debug("pdf parse failed %s: %s", p, e)
        return m, facts
    found = isbnlib.find(facts["text"])
    m.isbn = found[0] if found else None
    # producer-generated junk titles
    if m.title and re.match(r"^(untitled|microsoft word|document\d*|\S+\.(docx?|indd|tex))", m.title, re.I):
        m.title = None
    m.confidence = 0.5 if m.title and m.authors else 0.1        # PDF info dicts are often junk
    return m, facts


# ------------------------------------------------------------------ audio
_SERIES_KEYS = ("series", "mvnm", "txxx:series", "----:com.apple.itunes:series", "grouping", "©grp")
_PART_KEYS = ("series-part", "seriespart", "mvin", "txxx:series-part", "----:com.apple.itunes:series-part")


def _first(v):
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    if hasattr(v, "text"):
        v = v.text[0] if v.text else None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    if isinstance(v, tuple):                       # mp4 mvin is (n, total)
        v = v[0]
    return str(v).strip() if v not in (None, "") else None


def audio(files: list[Path]) -> BookMeta:
    from mutagen import File as MFile

    m = BookMeta(source="file")
    if not files:
        return m
    f = files[0]
    try:
        easy = MFile(f, easy=True)
        raw = MFile(f)
    except Exception:  # noqa: BLE001
        return m
    et = {k.lower(): _first(v) for k, v in ((easy.tags or {}).items() if easy else [])}
    rt = {k.lower(): v for k, v in ((raw.tags or {}).items() if raw and raw.tags else [])}

    m.title = et.get("album") or et.get("title")
    author = et.get("albumartist") or et.get("artist") or et.get("composer")
    m.authors = [a.strip() for a in re.split(r";|/|&", author)] if author else []
    if (d := et.get("date") or et.get("originaldate")) and (y := re.search(r"\b(1[5-9]\d\d|20\d\d)\b", d)):
        m.year = y.group(1)
    m.narrator = _first(rt.get("txxx:narrator") or rt.get("©nrt") or rt.get("----:com.apple.itunes:narrator"))
    for k in _SERIES_KEYS:
        if k in rt and (v := _first(rt[k])):
            m.series = v
            break
    for k in _PART_KEYS:
        if k in rt and (v := _first(rt[k])):
            m.volume = v
            break
    m.asin = _first(rt.get("txxx:asin") or rt.get("----:com.apple.itunes:asin") or rt.get("txxx:audible_asin"))
    m.confidence = 0.7 if m.title and m.authors else 0.1
    return m


# ------------------------------------------------------------------ names
_PATTERNS = [
    # Author - Series 03 - Title (2001)   |   Author - Series #3 - Title
    re.compile(r"^(?P<author>[^-]+?) - (?P<series>.+?),? (?:#|Book |Vol\.? ?|Volume |)(?P<volume>\d+(?:\.\d+)?) - "
               r"(?P<title>.+?)(?: \((?P<year>\d{4})\))?$"),
    # Author - Title (2001)
    re.compile(r"^(?P<author>[^-]+?) - (?P<title>.+?)(?: \((?P<year>\d{4})\))?$"),
    # Title (2001)
    re.compile(r"^(?P<title>.+?) \((?P<year>\d{4})\)$"),
]
_NOISE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|\b(unabridged|abridged|mp3|m4b|epub|retail|audiobook|ebook|"
                    r"\d{2,3}\s?kbps|\d+k)\b", re.I)


def from_name(name: str, parents: list[str] | None = None) -> BookMeta:
    """Parse 'Author - Series 03 - Title (Year)' style names; parents are folder names above the unit
    (e.g. ['Brandon Sanderson', 'Mistborn']) used as author/series hints."""
    s = _NOISE.sub(" ", Path(name).stem if "." in name[-6:] else name)
    s = " ".join(s.replace("_", " ").split()).strip(" -.")
    m = BookMeta(source="foldername", confidence=0.0)
    if lead := re.match(r"^(\d{1,3}(?:\.\d)?)\s*[-.]\s+(.+)$", s):     # "03 - Title" inside a series folder
        m.volume, s = lead.group(1), lead.group(2)
    strength = 0.0
    for i, pat in enumerate(_PATTERNS):
        if g := pat.match(s):
            d = g.groupdict()
            m.title = d.get("title")
            m.authors = [d["author"].strip()] if d.get("author") else []
            m.series, m.year = d.get("series"), d.get("year")
            m.volume = d.get("volume") or m.volume
            # structured names are strong evidence; plain "A - B" could be "Title - Author"
            strength = [0.75, 0.7 if m.year else 0.6, 0.3][i]
            break
    else:
        m.title = s or None
    # leading "03 - Title" inside a series folder
    if m.title and (v := re.match(r"^(\d{1,3}(?:\.\d)?)\s*[-.]\s*(.+)$", m.title)):
        m.volume = m.volume or v.group(1)
        m.title = v.group(2)
    from_pattern = bool(m.authors)
    parents = [p for p in (parents or []) if p]
    if not m.authors and parents:
        m.authors = [parents[0]]
        if len(parents) > 1 and not m.series:
            m.series = parents[1]
    m.confidence = (strength if from_pattern else 0.45) if m.title and m.authors else 0.1
    return m
