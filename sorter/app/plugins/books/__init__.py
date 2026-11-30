"""Books: audiobooks + ebooks share one identifier and one naming scheme so the ebook and
audiobook of the same title land in matching folders.

  identify = embedded metadata (EPUB OPF / MOBI EXTH / PDF info+ISBN / audio tags)
           + folder/file name patterns ("Author - Series 03 - Title (Year)")
           + online lookup (Audible / Open Library / Google Books)
           + LLM fallback (OpenAI-compatible) for messy names
  layout   = <library>/{audiobooks,ebooks}/Author/[Series/]['Vol NN - ']Title[ (Year)]/
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from mutagen import File as MFile

from ... import config, llm
from ...detect import AUDIO, AUDIOBOOK, EBOOK, kind_of_file
from ...fsops import clean, place
from ..base import Context, Plugin, Unit
from . import extract
from .lookup import lookup
from .model import BookMeta, book_dir
from ...settings import Setting, destination

log = logging.getLogger("sorter.books")
_DISC = re.compile(r"^(cd|disc|disk|part|pt)[\s._-]*\d+$", re.I)
SPOKEN = ("audiobook", "audio book", "speech", "spoken", "hörbuch", "books & spoken")

LLM_SYSTEM = (
    "You identify books (ebooks or audiobooks) from file names, folder names, embedded metadata and "
    "sample text. Reply with ONLY a JSON object: "
    '{"title":str|null,"authors":[str],"series":str|null,"volume":str|null,"year":str|null,'
    '"isbn":str|null,"confidence":0.0-1.0}. Title without series/volume. Authors as "First Last". '
    "Use null when unknown; never invent an ISBN; lower confidence rather than guessing."
)
LLM_IS_BOOK = (
    "Decide whether a PDF is a BOOK (published book, novel, textbook, manual sold as a book, comic) or a "
    "DOCUMENT (invoice, letter, statement, form, receipt, contract, report, paperwork). Reply with ONLY "
    '{"is_book":true|false,"confidence":0.0-1.0}.'
)


# ------------------------------------------------------------------ identification
def _parents(unit: Unit, path: Path) -> list[str]:
    """Folder names between the inbox and `path` (exclusive), e.g. ['Author', 'Series']."""
    rel = path.relative_to(unit.base).parts[:-1]
    return [p for p in rel if not _DISC.match(p)]


def _llm(path: Path, unit: Unit, have: BookMeta, sample: str = "") -> BookMeta | None:
    payload = {
        "path": str(path.relative_to(unit.base)),
        "embedded": {k: v for k, v in have.to_dict().items() if v and k not in ("source", "confidence")},
        "sample_text": sample[:2500],
    }
    try:
        d = llm.chat_json(LLM_SYSTEM, json.dumps(payload, ensure_ascii=False), purpose="identify book")
    except Exception as e:  # noqa: BLE001
        log.warning("LLM book identify failed for %s: %s", path, e)
        return None
    authors = d.get("authors") or []
    if isinstance(authors, str):
        authors = [authors]
    return BookMeta(
        title=d.get("title"), authors=[a for a in authors if a], series=d.get("series"),
        volume=str(d["volume"]) if d.get("volume") not in (None, "") else None,
        year=str(d["year"])[:4] if d.get("year") else None,
        isbn=extract.isbnlib.normalise(d.get("isbn")), source="llm",
        confidence=min(float(d.get("confidence") or 0), 0.8),     # LLM alone never outranks a lookup
    )


def identify(unit: Unit, path: Path, embedded: BookMeta, audiobook: bool, sample: str = "",
             hint: BookMeta | None = None) -> BookMeta:
    name = path.name if path.is_dir() else path.stem
    m = embedded.merge(extract.from_name(name, _parents(unit, path)))
    if hint:                                   # e.g. companion ebook inside an identified audiobook folder
        m = m.merge(hint)
    if (hit := lookup(m, audiobook)) and hit.confidence >= config.MIN_CONFIDENCE:
        m = m.merge(hit)
    if not m.complete() or m.confidence < config.MIN_CONFIDENCE:
        if guess := _llm(path, unit, m, sample):
            m = m.merge(guess)
            if (hit := lookup(m, audiobook)) and hit.confidence >= config.MIN_CONFIDENCE:
                m = m.merge(hit)
    return m


# ------------------------------------------------------------------ audiobooks
def is_audiobook(files: list[Path]) -> bool:
    audio = [f for f in files if f.suffix.lower() in AUDIO | AUDIOBOOK]
    if not audio:
        return False
    if any(f.suffix.lower() in AUDIOBOOK for f in audio):
        return True
    lengths, genres = [], []
    for f in audio[:40]:
        try:
            mf = MFile(f, easy=True)
        except Exception:  # noqa: BLE001
            mf = None
        if not mf:
            continue
        lengths.append(float(getattr(mf.info, "length", 0) or 0))
        g = (mf.tags or {}).get("genre") if mf.tags else None
        genres.append(str(g[0] if isinstance(g, list) and g else g or "").lower())
    if any(any(s in g for s in SPOKEN) for g in genres):
        return True
    avg = sum(lengths) / max(1, len(lengths))
    return avg > 15 * 60 or (len(audio) == 1 and avg > 60 * 60)


def book_roots(unit: Unit) -> list[Path]:
    """One unit may hold many books (an author folder). A book root is the folder that directly holds
    the audio files; CD1/Disc 2 sub-folders roll up into their parent."""
    if unit.path.is_file():
        return [unit.path]
    roots = set()
    for f in unit.files:
        if f.suffix.lower() in AUDIO | AUDIOBOOK:
            d = f.parent
            while _DISC.match(d.name) and d != unit.path:
                d = d.parent
            roots.add(d)
    # a root that contains another root is an author/series folder, not a book
    return sorted(r for r in roots if not any(o != r and r in o.parents for o in roots))


def _write_opf(dst: Path, m: BookMeta):
    if config.DRY_RUN or not dst.is_dir() or (dst / "metadata.opf").exists():
        return
    esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
    parts = [f"<dc:title>{esc(m.title)}</dc:title>"]
    parts += [f'<dc:creator opf:role="aut">{esc(a)}</dc:creator>' for a in m.authors]
    if m.narrator:
        parts.append(f'<dc:creator opf:role="nrt">{esc(m.narrator)}</dc:creator>')
    if m.year:
        parts.append(f"<dc:date>{m.year}</dc:date>")
    if m.isbn:
        parts.append(f'<dc:identifier opf:scheme="ISBN">{m.isbn}</dc:identifier>')
    if m.asin:
        parts.append(f'<dc:identifier opf:scheme="ASIN">{m.asin}</dc:identifier>')
    if m.series:
        parts.append(f'<meta name="calibre:series" content="{esc(m.series)}"/>')
        if m.volume:
            parts.append(f'<meta name="calibre:series_index" content="{esc(m.volume)}"/>')
    (dst / "metadata.opf").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
        + "".join(parts) + "</metadata></package>\n", encoding="utf-8")


class AudiobookPlugin(Plugin):
    name = "audiobooks"
    module = "audiobooks"
    label = "Audiobooks"
    SETTINGS = [
        destination("audiobooks", "Audiobooks"),
        Setting("audible_region", "com", "Audible region for lookups (com, co.uk, de, ...); empty disables.", "str",
                "AUDIBLE_REGION"),
    ]
    priority = 60

    def match(self, unit: Unit) -> float:
        if unit.kind == "audiobook":
            return 0.9
        if unit.kind == "audio" and is_audiobook(unit.files):
            return 0.8
        return 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        # 1) identify every book in the unit
        identified: list[tuple[Path, BookMeta]] = []
        for root in book_roots(unit):
            files = sorted(f for f in ([root] if root.is_file() else root.rglob("*"))
                           if f.is_file() and f.suffix.lower() in AUDIO | AUDIOBOOK)
            identified.append((root, identify(unit, root, extract.audio(files), audiobook=True)))

        # 2) companion ebooks inherit their audiobook's identity; filed first so move-mode doesn't lose them
        for f in unit.files_of("ebook"):
            hint = next((m for r, m in identified if r.is_dir() and r in f.parents), None)
            EBOOKS.handle_file(unit, f, ctx, hint=hint)

        # 3) file the audiobooks
        for root, m in identified:
            if not root.exists():
                continue
            meta = {"book": m.to_dict()}
            if not m.complete() or m.confidence < config.MIN_CONFIDENCE:
                ctx.to_review(root, "audiobooks", meta)
                continue
            dst = ctx.lib.joinpath("audiobooks", *book_dir(m))
            real = ctx.resolve(dst)
            if real.exists() and any(real.iterdir()):
                place(root, config.REVIEW / "duplicates" / "audiobooks" / clean(root.name), "audiobook_duplicate",
                      {**meta, "existing": str(real)})
                continue
            out = place(root, dst / clean(root.name) if root.is_file() else dst, "audiobook", meta)
            _write_opf(out if out.is_dir() else out.parent, m)


# ------------------------------------------------------------------ ebooks
def _rank(ext: str) -> int:
    pref = config.BOOK_FORMAT_PREFERENCE
    e = ext.lower().lstrip(".")
    return pref.index(e) if e in pref else len(pref)


def _embedded(f: Path) -> tuple[BookMeta, str]:
    ext = f.suffix.lower()
    if ext == ".epub":
        return extract.epub(f), ""
    if ext in (".mobi", ".azw3", ".azw"):
        return extract.mobi(f), ""
    if ext == ".pdf":
        m, facts = extract.pdf(f)
        return m, facts["text"]
    return BookMeta(), ""


def pdf_book_score(f: Path) -> float:
    m, facts = extract.pdf(f)
    pages, text = facts["pages"], facts["text"]
    if m.isbn:
        return 0.85
    if pages and pages < 20:
        return 0.0
    if pages >= config.BOOK_MIN_PAGES and (facts["has_outline"] or m.complete()):
        return 0.7
    try:
        d = llm.chat_json(LLM_IS_BOOK, json.dumps({"file": f.name, "pages": pages, "text": text[:2500]},
                                                   ensure_ascii=False), purpose="book or document?")
    except Exception:  # noqa: BLE001
        return 0.0                      # unsure + no LLM -> let Paperless have it
    return 0.6 if d.get("is_book") and float(d.get("confidence") or 0) >= config.MIN_CONFIDENCE else 0.0


class EbookPlugin(Plugin):
    name = "ebooks"
    module = "ebooks"
    label = "Ebooks"
    SETTINGS = [
        destination("ebooks", "Ebooks"),
        Setting("min_pages", 80, "PDFs shorter than this are treated as documents.", "int", "BOOK_MIN_PAGES"),
        Setting("format_preference", ["epub", "azw3", "mobi", "pdf"], "Preferred formats, best first.", "list",
                "BOOK_FORMAT_PREFERENCE"),
        Setting("keep_formats", "all", "Keep every format of a book, or only the best one.", "choice",
                "BOOK_KEEP_FORMATS", choices=("all", "best")),
        Setting("target", "library", "File into the library, or hand over to Calibre-Web-Automated.", "choice",
                "EBOOK_TARGET", choices=("library", "cwa")),
        Setting("online_lookup", True, "Look books up on Open Library / Google Books.", "bool", "BOOK_LOOKUP"),
        Setting("google_books_api_key", "", "Optional Google Books key (more lookups per day).", "secret",
                "GOOGLE_BOOKS_API_KEY"),
    ]
    priority = 60

    def match(self, unit: Unit) -> float:
        if unit.kind == "ebook":
            return 0.85
        if unit.kind == "document":
            pdfs = [f for f in unit.files if f.suffix.lower() == ".pdf"]
            others = [f for f in unit.files_of("document") if f.suffix.lower() != ".pdf"]
            if not pdfs or others or len(pdfs) > 20:
                return 0.0
            scores = [pdf_book_score(f) for f in pdfs]
            return min(scores) if all(scores) else 0.0      # only claim folders that are ALL books
        return 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files:
            if f.suffix.lower() in EBOOK or (f.suffix.lower() == ".pdf" and unit.kind == "document"):
                self.handle_file(unit, f, ctx)

    def handle_file(self, unit: Unit, f: Path, ctx: Context, hint: BookMeta | None = None) -> None:
        embedded, sample = _embedded(f)
        m = identify(unit, f, embedded, audiobook=False, sample=sample, hint=hint)
        meta = {"book": m.to_dict()}
        if not m.complete() or m.confidence < config.MIN_CONFIDENCE:
            ctx.to_review(f, "ebooks", meta)
            return
        fname = clean(f"{m.title} - {m.author}") + f.suffix.lower()
        if config.EBOOK_TARGET == "cwa":                      # Calibre-Web-Automated ingests + dedupes itself
            place(f, ctx.staging / "cwa" / fname, "ebook_cwa", meta)
            return
        folder = ctx.lib.joinpath("ebooks", *book_dir(m))
        real = ctx.resolve(folder)
        existing = [x for x in real.iterdir() if x.is_file() and kind_of_file(x) in ("ebook", "document")] \
            if real.is_dir() else []
        if any(x.suffix.lower() == f.suffix.lower() for x in existing):
            place(f, config.REVIEW / "duplicates" / "ebooks" / clean(f.name), "ebook_duplicate", meta)
            return
        if config.BOOK_KEEP_FORMATS == "best" and existing:
            best_existing = min(existing, key=lambda x: _rank(x.suffix))
            if _rank(best_existing.suffix) <= _rank(f.suffix):
                place(f, config.REVIEW / "duplicates" / "ebooks" / clean(f.name), "ebook_duplicate",
                      {**meta, "kept": str(best_existing)})
                return
            for x in existing:                                # new file is better: retire the worse ones
                place(x, config.REVIEW / "duplicates" / "ebooks" / clean(x.name), "ebook_superseded",
                      {"by": fname}, mode="move")
        place(f, folder / fname, "ebook", meta)


EBOOKS = EbookPlugin()
PLUGINS = [AudiobookPlugin(), EBOOKS]
