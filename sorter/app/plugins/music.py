"""Music -> staging/beets; beets fingerprints (AcoustID), matches MusicBrainz and renames in batch()."""
import logging
import shutil
import subprocess

from ..detect import AUDIO
from .base import Context, Plugin, Unit

log = logging.getLogger("sorter.music")


class MusicPlugin(Plugin):
    name = "music"
    module = "music"
    priority = 40            # below books, so audiobooks are claimed first

    def match(self, unit: Unit) -> float:
        return 0.6 if unit.kind == "audio" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        ctx.place(unit.path, ctx.staging / "beets" / ctx.clean(unit.path.name), "music_staged")

    def batch(self, ctx: Context) -> None:
        src = ctx.staging / "beets"
        cfg = ctx.config
        if not cfg.BEETS_ENABLED or cfg.DRY_RUN or not src.exists() or not any(src.iterdir()):
            return
        r = subprocess.run(["beet", "-d", str(ctx.resolve(ctx.lib / "music")), "import", "-q", str(src)], capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode:
            log.warning("beets exited %s: %s", r.returncode, r.stderr[-2000:])
        self._leftovers_to_review(ctx)

    @staticmethod
    def _leftovers_to_review(ctx):
        """Whatever beets couldn't match stays in staging; surface it in Review instead of hiding it there."""
        src = ctx.staging / "beets"
        for item in sorted(src.iterdir()):
            if item.name.startswith("."):
                continue
            has_audio = item.is_file() or any(f.suffix.lower() in AUDIO for f in item.rglob("*"))
            if has_audio:
                ctx.place(item, ctx.review / "music" / ctx.clean(item.name), "music_review",
                          {"reason": "beets found no confident MusicBrainz match"}, mode="move")
            else:                                     # beets took the audio, only cover art/logs left
                shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)


PLUGINS = [MusicPlugin()]
