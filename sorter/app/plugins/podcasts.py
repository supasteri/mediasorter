"""Podcasts -> library/podcasts/<Show>/<YYYY-MM-DD - Episode>.mp3  (an Audiobookshelf podcast library)

Recognised by: iTunes podcast flag (ID3 PCST / MP4 pcst), genre "Podcast", RSS/OPML files next to the
audio, or "podcast"/"episode"/"ep 12" in file or folder names. Claims before audiobooks, because long
spoken-word episodes otherwise look like audiobooks."""
from __future__ import annotations

import re
from pathlib import Path

from mutagen import File as MFile

from ..detect import AUDIO
from .base import Context, Plugin, Unit
from .photos import _name_dt, _parse_dt
from ..settings import Setting, destination

NAME_HINT = re.compile(r"podcast|\bepisode\b|\bep\.?\s?\d+\b|\bs\d+e\d+\b", re.I)


def _tags(f: Path) -> tuple[dict, dict]:
    try:
        easy, raw = MFile(f, easy=True), MFile(f)
    except Exception:  # noqa: BLE001
        return {}, {}
    et = {k.lower(): (v[0] if isinstance(v, list) and v else v) for k, v in ((easy.tags or {}).items() if easy else [])}
    rt = {k.lower(): v for k, v in ((raw.tags or {}).items() if raw and raw.tags else [])}
    return et, rt


def is_podcast_file(f: Path) -> bool:
    et, rt = _tags(f)
    if "pcst" in rt or any(k.startswith("pcst") for k in rt):
        return True
    if "podcast" in str(et.get("genre", "")).lower():
        return True
    return bool(NAME_HINT.search(" ".join(f.parts[-3:])))


class PodcastsPlugin(Plugin):
    name = "podcasts"
    module = "podcasts"
    label = "Podcasts"
    SETTINGS = [destination("podcasts", "Podcasts")]
    priority = 65

    def match(self, unit: Unit) -> float:
        audio = [f for f in unit.files if f.suffix.lower() in AUDIO]
        if not audio:
            return 0.0
        if any(f.suffix.lower() in (".opml", ".rss") or f.name.lower() == "feed.xml" for f in unit.files):
            return 0.9
        hits = sum(is_podcast_file(f) for f in audio[:50])
        return 0.85 if hits / min(len(audio), 50) >= 0.5 else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files:
            if f.suffix.lower() not in AUDIO:
                continue
            et, _ = _tags(f)
            show = et.get("album") or et.get("albumartist") or et.get("artist") or \
                (f.parent.name if f.parent != unit.base else None) or "_unknown_show"
            title = et.get("title") or f.stem
            dt = _parse_dt(et.get("date") or et.get("originaldate")) or _name_dt(f.name)
            name = (f"{dt:%Y-%m-%d} - {title}" if dt else str(title))
            ctx.place(f, ctx.lib / "podcasts" / ctx.clean(show) / (ctx.clean(name) + f.suffix.lower()),
                      "podcast", {"show": show, "title": title, "date": dt.isoformat() if dt else None})


PLUGINS = [PodcastsPlugin()]
