"""ROMs -> staging/roms; batch(): sha1 dedupe (duplicates to review, never deleted) then igir
against No-Intro/Redump DATs (1G1R, canonical names, per-system folders)."""
import glob
import logging
import subprocess
from pathlib import Path

from .. import db
from ..detect import ROM
from ..fsops import clean, iter_files, sha1, unique
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

log = logging.getLogger("sorter.roms")


class RomsPlugin(Plugin):
    name = "roms"
    module = "roms"
    label = "Games (ROMs)"
    SETTINGS = [
        destination("roms", "ROMs"),
        Setting("igir", True, "Use igir with DAT files to verify, rename and de-duplicate.", "bool", "IGIR_ENABLED",
                label="Use igir"),
        Setting("dats", "/config/dats", "Folder with No-Intro / Redump DAT files.", "path", "IGIR_DATS",
                label="DAT folder"),
        Setting("regions", "EUR,USA,WORLD", "Preferred regions, best first.", "str", "IGIR_REGIONS"),
        Setting("languages", "EN", "Preferred languages.", "str", "IGIR_LANGUAGES"),
    ]
    priority = 50

    def match(self, unit: Unit) -> float:
        return 0.8 if unit.kind == "rom" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        ctx.place(unit.path, ctx.staging / "roms" / ctx.clean(unit.path.name), "rom_staged")

    def batch(self, ctx: Context) -> None:
        if ctx.config.DRY_RUN:
            return
        self._dedupe(ctx)
        self._igir(ctx)

    def _dedupe(self, ctx):
        src = ctx.staging / "roms"
        if not src.exists():
            return
        seen = {}
        for f in sorted(iter_files(src)):
            if f.suffix.lower() not in ROM | {".zip", ".7z"}:
                continue
            h = sha1(f)
            if h in seen:
                dst = unique(ctx.review / "duplicates" / "roms" / clean(f.name))
                dst.parent.mkdir(parents=True, exist_ok=True)
                f.rename(dst)
                db.log_action(f, dst, "move", "rom_duplicate", {"sha1": h, "kept": str(seen[h])}, False)
            else:
                seen[h] = f

    def _igir(self, ctx):
        cfg, src = ctx.config, ctx.staging / "roms"
        if not cfg.IGIR_ENABLED or not src.exists() or not any(src.iterdir()):
            return
        pattern = str(Path(cfg.IGIR_DATS) / "**" / "*.dat")
        if not glob.glob(pattern, recursive=True):
            log.warning("no DAT files in %s - ROMs stay in staging", cfg.IGIR_DATS)
            return
        r = subprocess.run([
            "igir", "move", "test", "report",
            "--dat", pattern, "--input", str(src), "--output", str(ctx.resolve(ctx.lib / "roms")),
            "--dir-dat-name", "--single",
            "--prefer-region", cfg.IGIR_REGIONS, "--prefer-language", cfg.IGIR_LANGUAGES,
            "--report-output", "/config/igir_%YYYY-%MM-%DDT%HH%mm%ss.csv",
        ], capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode:
            log.warning("igir exited %s: %s", r.returncode, r.stderr[-2000:])


PLUGINS = [RomsPlugin()]
