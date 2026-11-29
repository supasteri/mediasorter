"""Music -> staging/beets; beets fingerprints (AcoustID), matches MusicBrainz and renames in batch()."""
import logging
import shutil
import subprocess
from pathlib import Path

from ..detect import AUDIO
from .base import Context, Plugin, Unit

log = logging.getLogger("sorter.music")


CAT = "_categories"           # staging/beets/_categories/<Category>/... keeps the user's top-level grouping


class MusicPlugin(Plugin):
    name = "music"
    module = "music"
    priority = 40            # below books, so audiobooks are claimed first

    def match(self, unit: Unit) -> float:
        return 0.6 if unit.kind == "audio" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        if unit.path.is_dir() and "categories" in ctx.config.INBOX_FLAGS.get(unit.inbox, set()):
            cat = ctx.clean(unit.path.name)
            ctx.place(unit.path, ctx.staging / "beets" / CAT / cat, "music_staged", {"category": cat})
            return
        ctx.place(unit.path, ctx.staging / "beets" / ctx.clean(unit.path.name), "music_staged", {})

    def batch(self, ctx: Context) -> None:
        src = ctx.staging / "beets"
        cfg = ctx.config
        if not cfg.BEETS_ENABLED or cfg.DRY_RUN or not src.exists():
            return
        music = ctx.resolve(ctx.lib / "music")
        cats = src / CAT
        if cats.is_dir():
            for cat in sorted(p for p in cats.iterdir() if p.is_dir()):
                self._import(music / cat.name, [cat])
                self._leftovers_to_review(ctx, cat, ctx.review / "music" / cat.name)
                if not any(cat.iterdir()):
                    cat.rmdir()
        plain = sorted(p for p in src.iterdir() if p.name != CAT and not p.name.startswith("."))
        if plain:
            self._import(music, plain)
            self._leftovers_to_review(ctx, src, ctx.review / "music", skip={CAT})

    @staticmethod
    def _import(dest: Path, paths: list[Path]):
        # -q: accept strong matches only; -g: split folders of loose tracks into albums by their album tag
        r = subprocess.run(["beet", "-d", str(dest), "import", "-q", "-g", *map(str, paths)],
                           capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode:
            log.warning("beets exited %s: %s", r.returncode, r.stderr[-2000:])

    @staticmethod
    def _leftovers_to_review(ctx, src: Path = None, review: Path = None, skip=()):
        """Whatever beets couldn't match stays in staging; surface it in Review instead of hiding it there."""
        src = src or ctx.staging / "beets"
        review = review or ctx.review / "music"
        for item in sorted(src.iterdir()):
            if item.name.startswith(".") or item.name in skip:
                continue
            has_audio = item.is_file() or any(f.suffix.lower() in AUDIO for f in item.rglob("*"))
            if has_audio:
                ctx.place(item, review / ctx.clean(item.name), "music_review",
                          {"reason": "beets found no confident MusicBrainz match"}, mode="move")
            else:                                     # beets took the audio, only cover art/logs left
                shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)


PLUGINS = [MusicPlugin()]
