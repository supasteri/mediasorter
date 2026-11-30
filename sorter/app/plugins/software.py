"""Installers & disk images -> library/software/<Platform>/<Name>/<file>

Platform from the file type; name + version parsed from the file name ("VLC-3.0.20-win64.exe" ->
Windows/VLC/). Exact duplicates (sha1) go to _review/duplicates/software. Game disc images are left to
the roms plugin when a DAT matches (it scores higher for ROM extensions; plain .iso lands here)."""
from __future__ import annotations

import re
from pathlib import Path

from .. import config, db
from ..detect import SOFTWARE
from ..fsops import sha1
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

PLATFORM = {
    ".exe": "Windows", ".msi": "Windows", ".msix": "Windows", ".msixbundle": "Windows", ".appx": "Windows",
    ".dmg": "macOS", ".pkg": "macOS",
    ".deb": "Linux", ".rpm": "Linux", ".appimage": "Linux", ".flatpak": "Linux", ".snap": "Linux",
    ".apk": "Android", ".xapk": "Android", ".apks": "Android",
    ".iso": "Disk images", ".img": "Disk images",
}
_VER = re.compile(r"[ _.-]v?(\d+(?:[._]\d+){1,3}[a-z]?)(?=[ _.-]|$)", re.I)
_JUNK = re.compile(r"[ _.-](x64|x86|win(32|64)?|amd64|arm64|aarch64|i386|setup|installer|portable|"
                   r"universal|mac(os)?|linux|full|final)(?=[ _.-]|$)", re.I)


def parse_name(stem: str) -> tuple[str, str | None]:
    ver = m.group(1).replace("_", ".") if (m := _VER.search(stem)) else None
    base = stem[:m.start()] if m else stem
    base = _JUNK.sub(" ", base)
    base = re.sub(r"[_.]+", " ", base).strip(" -")
    return (base or stem), ver


class SoftwarePlugin(Plugin):
    name = "software"
    module = "software"
    label = "Software"
    SETTINGS = [destination("software", "Software")]
    priority = 45

    def match(self, unit: Unit) -> float:
        return 0.8 if unit.kind == "software" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files:
            ext = f.suffix.lower()
            if ext not in SOFTWARE:
                continue
            name, ver = parse_name(f.stem)
            meta = {"name": name, "version": ver, "platform": PLATFORM.get(ext, "Other")}
            digest = sha1(f)
            if (dup := db.known_hash("sw:" + digest)) and Path(dup).exists():
                ctx.place(f, ctx.review / "duplicates" / "software" / ctx.clean(f.name), "software_duplicate",
                          {**meta, "existing": dup})
                continue
            dst = ctx.place(f, ctx.lib / "software" / PLATFORM.get(ext, "Other") / ctx.clean(name) /
                            ctx.clean(f.name), "software", meta)
            if not config.DRY_RUN:
                db.remember_hash("sw:" + digest, dst)


PLUGINS = [SoftwarePlugin()]
