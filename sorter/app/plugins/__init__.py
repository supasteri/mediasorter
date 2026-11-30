"""Plugin registry: built-ins + user plugins from PLUGIN_DIR (/config/plugins/*.py)
+ pip-installed packages exposing the `mediasorter.plugins` entry point."""
from __future__ import annotations

import importlib
import importlib.util
import logging
from importlib.metadata import entry_points
from pathlib import Path

from .. import config
from .base import Context, Plugin, Unit

log = logging.getLogger("sorter.plugins")
BUILTIN = ["adult", "video", "photos", "music", "podcasts", "books", "courses", "documents", "roms", "comics",
           "software", "sheetmusic", "fallback"]
_registry: list[Plugin] = []


def _collect(mod, origin):
    found = list(getattr(mod, "PLUGINS", []))
    for p in found:
        if not isinstance(p, Plugin):
            log.warning("%s: %r is not a Plugin, ignored", origin, p)
    return [p for p in found if isinstance(p, Plugin)]


def load() -> list[Plugin]:
    _registry.clear()
    for name in BUILTIN:
        _registry.extend(_collect(importlib.import_module(f"{__name__}.{name}"), name))

    pdir = Path(config.PLUGIN_DIR)
    if pdir.is_dir():
        for f in sorted(pdir.glob("*.py")):
            try:
                spec = importlib.util.spec_from_file_location(f"user_plugin_{f.stem}", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _registry.extend(_collect(mod, f))
            except Exception:  # noqa: BLE001
                log.exception("failed to load user plugin %s", f)

    for ep in entry_points(group="mediasorter.plugins"):
        try:
            _registry.extend(_collect(ep.load(), ep.name))
        except Exception:  # noqa: BLE001
            log.exception("failed to load plugin entry point %s", ep.name)

    # later registrations with the same name override built-ins (lets users replace a plugin)
    by_name = {}
    for p in _registry:
        by_name[p.name] = p
    _registry[:] = sorted(by_name.values(), key=lambda p: -p.priority)
    from .. import settings
    settings.setup(_registry)            # per-plugin settings.yaml: create on first start, apply
    log.info("plugins: %s", ", ".join(f"{p.name}{'' if p.enabled() else '(off)'}" for p in _registry))
    return _registry


def registry() -> list[Plugin]:
    return _registry or load()


def route(unit: Unit) -> tuple[Plugin | None, float]:
    """Highest score wins; ties broken by priority. Disabled plugins can still *claim* a unit so it
    goes to review instead of being mis-filed by a weaker plugin."""
    best, best_score = None, 0.0
    for p in registry():
        if p.adult_ok != unit.adult:          # hard wall between inbox/adult and everything else
            continue
        try:
            s = float(p.match(unit) or 0)
        except Exception:  # noqa: BLE001
            log.exception("%s.match failed on %s", p.name, unit.path)
            continue
        if s > best_score:
            best, best_score = p, s
    return best, best_score


__all__ = ["Context", "Plugin", "Unit", "load", "registry", "route"]
