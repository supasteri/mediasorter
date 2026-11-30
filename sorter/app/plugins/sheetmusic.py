"""Sheet music & tabs (MusicXML, MuseScore, Guitar Pro, TuxGuitar, MIDI, ABC, LilyPond)
-> library/sheet_music/<Artist or Composer>/<Title>.<ext>

Artist/title from MusicXML metadata when present, else "Artist - Title" file names, else _unsorted."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from ..detect import SHEET
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

_AT = re.compile(r"^(?P<artist>[^-]+?)\s+-\s+(?P<title>.+)$")


def _musicxml_meta(f: Path) -> tuple[str | None, str | None]:
    try:
        if f.suffix.lower() == ".mxl":
            with zipfile.ZipFile(f) as z:
                name = next(n for n in z.namelist() if n.endswith(".xml") and not n.startswith("META-INF"))
                root = ET.fromstring(z.read(name))
        else:
            root = ET.parse(f).getroot()
    except Exception:  # noqa: BLE001
        return None, None
    title = root.findtext(".//work/work-title") or root.findtext(".//movement-title")
    composer = next((c.text for c in root.iter("creator") if c.get("type") in ("composer", None) and c.text), None)
    return composer, title


def artist_title(f: Path) -> tuple[str | None, str]:
    if f.suffix.lower() in (".mxl", ".musicxml"):
        a, t = _musicxml_meta(f)
        if a and t:
            return a, t
    stem = re.sub(r"[_]+", " ", f.stem)
    if m := _AT.match(stem):
        return m["artist"].strip(), m["title"].strip()
    return None, stem


class SheetMusicPlugin(Plugin):
    name = "sheetmusic"
    module = "sheetmusic"
    label = "Sheet music"
    SETTINGS = [destination("sheet_music", "Sheet music")]
    priority = 50

    def match(self, unit: Unit) -> float:
        return 0.8 if unit.kind == "sheetmusic" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files:
            if f.suffix.lower() not in SHEET:
                continue
            artist, title = artist_title(f)
            ctx.place(f, ctx.lib / "sheet_music" / ctx.clean(artist or "_unsorted") /
                      (ctx.clean(title) + f.suffix.lower()), "sheet_music", {"artist": artist, "title": title})


PLUGINS = [SheetMusicPlugin()]
