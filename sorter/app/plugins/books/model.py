from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field

from ...fsops import clean


@dataclass
class BookMeta:
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    series: str | None = None
    volume: str | None = None          # str: allows "2.5"
    year: str | None = None
    isbn: str | None = None
    asin: str | None = None
    narrator: str | None = None
    language: str | None = None
    source: str = "file"               # file | foldername | openlibrary | google | audible | llm
    confidence: float = 0.0

    @property
    def author(self) -> str | None:
        return self.authors[0] if self.authors else None

    def merge(self, other: "BookMeta") -> "BookMeta":
        """Fill gaps from `other`; `other` wins on fields it is authoritative for (lookups)."""
        out = BookMeta(**asdict(self))
        for k, v in asdict(other).items():
            if k in ("source", "confidence"):
                continue
            if v and (not getattr(out, k) or other.confidence > self.confidence):
                setattr(out, k, v)
        if other.confidence > self.confidence:
            out.source, out.confidence = other.source, other.confidence
        return out

    def complete(self) -> bool:
        return bool(self.title and self.author)

    def to_dict(self):
        return asdict(self)


def norm(s: str | None) -> str:
    """Normalise for comparison: strip accents, punctuation, articles, subtitles."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.split(r"[:(\[]", s)[0]
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"^(the|a|an) ", "", s.strip())
    return " ".join(s.split())


def sort_author(name: str) -> str:
    """'Smith, John' -> 'John Smith' (Audiobookshelf/Calibre display order)."""
    if name and "," in name and name.count(",") == 1:
        last, first = [p.strip() for p in name.split(",")]
        if first and last:
            return f"{first} {last}"
    return name.strip() if name else name


def fmt_volume(v: str | None) -> str | None:
    if not v:
        return None
    v = str(v).strip()
    try:
        f = float(v)
    except ValueError:
        return clean(v)
    if f.is_integer():
        return f"{int(f):02d}"
    whole, frac = v.split(".", 1)
    return f"{int(whole):02d}.{frac}"


def book_dir(m: BookMeta) -> list[str]:
    """Audiobookshelf-compatible: Author/[Series/]['Vol NN - ']Title[ (Year)]"""
    author = clean(sort_author(m.author or "Unknown Author"))
    leaf = m.title or "Unknown Title"
    vol = fmt_volume(m.volume)
    if m.series and vol:
        leaf = f"Vol {vol} - {leaf}"
    if m.year:
        leaf = f"{leaf} ({m.year})"
    parts = [author]
    if m.series:
        parts.append(clean(m.series))
    parts.append(clean(leaf))
    return parts
