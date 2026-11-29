"""Plugin contract.

A plugin claims a *unit* (one top-level file or folder in an inbox) by returning a score from
`match()`; the highest score > 0 wins and its `handle()` files it. `batch()` runs once after every
scan (beets, igir, ...). Plugins never move files themselves: they call `ctx.place()` so every
action is dry-run aware, logged and undoable.

Minimal custom plugin (drop into /config/plugins/myplugin.py):

    from app.plugins.base import Plugin, Unit

    class Podcasts(Plugin):
        name = "podcasts"
        module = "podcasts"            # enable with MODULES=...,podcasts
        priority = 60                  # tie-breaker, higher wins

        def match(self, unit: Unit) -> float:
            return 0.9 if "podcast" in unit.path.name.lower() and unit.kind == "audio" else 0

        def handle(self, unit: Unit, ctx):
            ctx.place(unit.path, ctx.lib / "podcasts" / ctx.clean(unit.path.name), "podcast")

    PLUGINS = [Podcasts()]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from .. import config
from ..detect import kind_of_file, kind_of_unit
from ..fsops import clean, iter_files, place


@dataclass
class Unit:
    path: Path
    inbox: Path
    adult: bool = False
    extra: dict = field(default_factory=dict)       # scratch space shared between match() and handle()

    @cached_property
    def files(self) -> list[Path]:
        return sorted(iter_files(self.path))

    @cached_property
    def kind(self) -> str:
        return kind_of_unit(self.path)

    def files_of(self, *kinds: str) -> list[Path]:
        return [f for f in self.files if kind_of_file(f) in kinds]

    @property
    def base(self) -> Path:
        """What paths are relative to: the inbox, or for a followed NAS symlink the real folder's parent."""
        return self.inbox if self.path.is_relative_to(self.inbox) else self.path.parent

    @property
    def rel(self) -> str:
        return str(self.path.relative_to(self.base))


class Context:
    """What a plugin is allowed to touch."""

    config = config
    clean = staticmethod(clean)

    @staticmethod
    def resolve(p: Path) -> Path:
        """Where a logical library path really lives (per-type LIBRARY_PATHS)."""
        return config.resolve(p)
    place = staticmethod(place)

    @property
    def lib(self) -> Path:
        return config.LIB

    @property
    def staging(self) -> Path:
        return config.STAGING

    @property
    def review(self) -> Path:
        return config.REVIEW

    def to_review(self, path: Path, bucket: str, meta=None):
        return place(path, config.REVIEW / bucket / clean(path.name), f"{bucket}_review", meta)


class Plugin:
    name: str = "plugin"
    module: str | None = None      # MODULES gate; None = always on
    priority: int = 50
    adult_ok: bool = False         # only plugins with adult_ok=True ever see units from inbox/adult

    def enabled(self) -> bool:
        return self.module is None or self.module in config.MODULES

    def match(self, unit: Unit) -> float:      # 0 = not mine, 1 = certain
        return 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        raise NotImplementedError

    def batch(self, ctx: Context) -> None:     # optional post-scan hook
        return None

    def __repr__(self):
        return f"<{self.name} module={self.module} prio={self.priority}>"
