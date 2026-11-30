"""Per-plugin settings files: /config/plugins/<plugin>/settings.yaml

Every plugin declares its settings (SETTINGS = [Setting(...), ...]). From that list the sorter
  * writes a commented settings.yaml the first time it starts (values already set in docker-compose or
    paths.json are copied in; everything else is listed commented out with its default),
  * applies the file on start and whenever it is saved from the web UI, without a restart,
  * shows a form for it under Settings.

A value written in the file wins. A key that is commented out falls back to the docker-compose variable
(if any) and then to the default, so deleting a line restores the default.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import config

log = logging.getLogger("sorter.settings")
_lock = threading.RLock()

TYPES = ("str", "int", "float", "bool", "list", "choice", "path", "secret", "text")


@dataclass
class Setting:
    key: str                         # name in settings.yaml
    default: Any = None
    help: str = ""
    type: str = "str"                # one of TYPES
    attr: str | None = None          # the config.<ATTR> it drives (also the docker-compose variable name)
    choices: tuple = ()
    library: str | None = None       # a destination: LIBRARY_PATHS key (e.g. "movies")
    seed: str | None = None          # data file: copy this bundled default into place if nothing is there
    migrate_from: tuple = ()         # data file: older locations to move into place
    label: str = ""
    env: str | None = None           # compose variable when it differs from attr
    hook: Any = None                 # called with the value (None = back to compose/default) instead of setattr
    restart: bool = False            # only takes effect after a restart

    @property
    def env_name(self) -> str | None:
        return self.env or self.attr


@dataclass
class Section:
    """A settings file for something that isn't a content plugin (e.g. "general")."""
    name: str
    label: str
    settings: list[Setting] = field(default_factory=list)
    description: str = ""


def _sections() -> dict[str, "Section"]:
    S = Setting
    return {
        "general": Section("general", "General", [
            S("inboxes", [], "Folders the sorter takes new items from, one per line: path=mode:options, e.g.\n"
              "/data/public/Downloads/Complete=hardlink\n/data/public/Multimedia/Music=move:categories:split\n"
              "Modes: hardlink, move, copy. Options: categories, split. Paths must be inside a mounted share.",
              "list", "INBOX_AUTO_LIST", env="INBOX_AUTO", label="Inboxes",
              hook=lambda v: config.set_inboxes(auto=v if v is not None else _env_list("INBOX_AUTO"))),
            S("adult_inboxes", [], "Inboxes for adult content (labelled by the adult plugin, kept apart from "
              "everything else). Same format.", "list", "INBOX_ADULT_LIST", env="INBOX_ADULT", label="Adult inboxes",
              hook=lambda v: config.set_inboxes(adult=v if v is not None else _env_list("INBOX_ADULT"))),
            S("data_root", "/data", "Where the sorter keeps staging, its default library and review folders.",
              "path", "DATA_ROOT_SETTING", env="DATA_ROOT", label="Sorter data folder", restart=True),
            S("dry_run", True, "Dry run: show what would happen without moving anything.", "bool", "DRY_RUN"),
            S("scan_interval", 300, "Seconds between inbox scans.", "int", "SCAN_INTERVAL"),
            S("settle_seconds", 120, "Wait until an item hasn't changed for this long (still copying).", "int",
              "SETTLE_SECONDS"),
            S("max_items_per_scan", 0, "Process at most this many items per inbox per scan (0 = no limit).", "int",
              "MAX_ITEMS_PER_SCAN"),
            S("min_confidence", 0.7, "Below this AI confidence an item goes to review.", "float", "MIN_CONFIDENCE"),
            S("exclude", [], "Never pick up names or paths matching these patterns (* and ?).", "list", "EXCLUDE"),
            S("sort_mode", "hardlink", "Default way to take items from an inbox (each inbox can override it).",
              "choice", "MODE", choices=("hardlink", "move", "copy"), env="SORT_MODE"),
            S("hardlink_fallback", "copy", "When a hardlink is impossible (different shares): copy, or stop.",
              "choice", "HARDLINK_FALLBACK", choices=("copy", "error")),
            destination("_review", "Items that need a look"),
        ], "Settings that apply to everything."),
        "ai": Section("ai", "AI provider", [
            S("base_url", "http://host.docker.internal:8080/v1", "OpenAI-compatible endpoint: Strata, LocalAI, "
              "Ollama, vLLM, LM Studio, or a cloud API (https://api.openai.com/v1).", "str", "LLM_BASE_URL",
              label="Endpoint URL"),
            S("api_key", "none", "API key for the endpoint.", "secret", "LLM_API_KEY", label="API key"),
            S("model", "default", "Model for text tasks (classifying, naming).", "str", "LLM_MODEL"),
            S("vision_model", "", "Model for images (adult labelling, photos). Empty = the text model.", "str",
              "LLM_VISION_MODEL"),
            S("stt_base_url", "", "Optional speech-to-text endpoint (Whisper, OpenAI-compatible) for spoken audio.",
              "str", "STT_BASE_URL", label="Speech-to-text endpoint"),
            S("stt_model", "Systran/faster-whisper-large-v3", "Speech-to-text model.", "str", "STT_MODEL",
              label="Speech-to-text model"),
            S("timeout", 600, "Seconds to wait for one AI reply.", "int", "LLM_TIMEOUT"),
            S("price_in", 0.0, "Cost per million input tokens (your currency), for the usage page. 0 for local.",
              "float", "LLM_PRICE_IN", label="Price per 1M input tokens"),
            S("price_out", 0.0, "Cost per million output tokens.", "float", "LLM_PRICE_OUT",
              label="Price per 1M output tokens"),
            S("log_bodies", True, "Keep each prompt and reply (images left out) in the AI log.", "bool",
              "LLM_LOG_BODIES", label="Log prompts and replies"),
            S("log_days", 90, "Delete AI log entries older than this.", "int", "LLM_LOG_DAYS",
              label="Keep the AI log for (days)"),
        ], "Every plugin that needs AI uses this endpoint."),
        "integrations": Section("integrations", "Connected apps", [
            S("stash_url", "", "Stash, as the sorter reaches it (e.g. http://192.168.1.10:9999). Adult labels are "
              "pushed there as tags.", "str", "STASH_URL", label="Stash address"),
            S("stash_api_key", "", "Stash > Settings > Security > API key.", "secret", "STASH_API_KEY",
              label="Stash API key"),
            S("jellyfin_link", "", "Jellyfin address as your browser reaches it, for 'Open in Jellyfin' links.",
              "str", "APP_URL_JELLYFIN", label="Jellyfin link"),
            S("stash_link", "", "Stash address for 'Open in Stash' links.", "str", "APP_URL_STASH",
              label="Stash link"),
            S("audiobookshelf_link", "", "Audiobookshelf address for links.", "str", "APP_URL_ABS",
              label="Audiobookshelf link"),
            S("paperless_link", "", "Paperless-ngx address for links.", "str", "APP_URL_PAPERLESS",
              label="Paperless link"),
        ], "Apps the sorter hands things to or links to."),
    }


def _env_list(name: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


def destination(key: str, label: str) -> Setting:
    return Setting(f"destination_{key.replace('/', '_').lstrip('_')}", f"/data/library/{key}",
                   f"Folder for {label.lower()}. Must be inside a share mounted into the container.",
                   "path", library=key, label=f"{label} folder")


SECTIONS: dict[str, Section] = {}


def plugins_dir() -> Path:
    return Path(config.PLUGIN_DIR)


def file_for(name: str) -> Path:
    if name in SECTIONS:                                 # not a content type: /config/<name>.yaml
        return plugins_dir().parent / f"{name}.yaml"
    return plugins_dir() / name / "settings.yaml"


# ------------------------------------------------------------------ values
_ORIGINAL: dict[str, Any] = {}          # config attributes as they were before any file was applied


def _coerce(s: Setting, v: Any) -> Any:
    if v is None:
        return None
    t = s.type
    if t == "bool":
        if isinstance(v, bool):
            return v
        return str(v).strip().lower() in ("1", "true", "yes", "on")
    if t == "int":
        return int(v)
    if t == "float":
        return float(v)
    if t == "list":
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return [str(x) for x in v]
    if t == "choice":
        v = str(v)
        if s.choices and v not in s.choices:
            raise ValueError(f"{s.key}: must be one of {', '.join(s.choices)}")
        return v
    return str(v)


def _env_value(s: Setting) -> Any:
    if s.library:
        v = config.LIBRARY_PATHS.get(s.library)
        return v if v else None
    if s.env_name and s.env_name in os.environ:
        try:
            return _coerce(s, os.environ[s.env_name])
        except ValueError:
            return None
    return None


def read_file(name: str) -> dict:
    p = file_for(name)
    try:
        d = yaml.safe_load(p.read_text()) or {}
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, yaml.YAMLError) as e:
        log.error("%s: can't read (%s); using defaults", p, e)
        return {}


def current(s: Setting, file_values: dict) -> tuple[Any, str]:
    """(value, where it came from: file | compose | default)"""
    if s.key in file_values and file_values[s.key] is not None:
        try:
            return _coerce(s, file_values[s.key]), "file"
        except (ValueError, TypeError):
            log.warning("%s: bad value %r, ignored", s.key, file_values[s.key])
    if s.library:
        o = _ORIGINAL.get(f"lib:{s.library}", config.LIBRARY_PATHS.get(s.library))
        return (o, "compose") if o else (s.default, "default")
    if s.attr:
        o = _ORIGINAL.get(s.attr, getattr(config, s.attr, s.default))
        return o, ("compose" if s.env_name and s.env_name in os.environ else "default")
    return s.default, "default"


# ------------------------------------------------------------------ the file
def _dump(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if v is None:
        return "null"
    return json.dumps(v, ensure_ascii=False)     # JSON strings and lists are valid YAML


def render(name: str, label: str, schema: list[Setting], values: dict[str, Any], description: str = "") -> str:
    out = [f"# {label} settings for mediasorter.",
           "# Edit here or under Settings in the web UI; saved changes apply without a restart.",
           "# A commented-out line uses the default shown (or the docker-compose variable, if set).",
           ""]
    if description:
        out += [f"# {line}" for line in description.splitlines()] + [""]
    for s in schema:
        for line in (s.help or s.key).splitlines():
            out.append(f"# {line}".rstrip())
        if s.choices:
            out.append(f"# One of: {', '.join(s.choices)}")
        if s.env_name:
            out.append(f"# (was {s.env_name} in docker-compose)")
        if s.key in values:
            out.append(f"{s.key}: {_dump(values[s.key])}")
        else:
            out.append(f"# {s.key}: {_dump(s.default)}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def _set_lines(text: str, changes: dict[str, Any], removals: set[str]) -> str:
    """Change values in place, keeping every comment."""
    lines = text.splitlines()
    for key, v in changes.items():
        pat = re.compile(rf"^#?\s*{re.escape(key)}\s*:")
        for i, line in enumerate(lines):
            if pat.match(line):
                lines[i] = f"{key}: {_dump(v)}"
                break
        else:
            lines += ["", f"{key}: {_dump(v)}"]
    for key in removals:
        pat = re.compile(rf"^{re.escape(key)}\s*:")
        for i, line in enumerate(lines):
            if pat.match(line):
                lines[i] = f"# {line}"
    return "\n".join(lines).rstrip() + "\n"


def _place_data_file(s: Setting, target: str):
    p = Path(target)
    if p.exists():
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    for old in s.migrate_from:
        if Path(old).is_file():
            shutil.copy2(old, p)
            log.info("moved %s into %s (the old file is left in place)", old, p)
            return
    if s.seed and Path(s.seed).is_file():
        shutil.copy2(s.seed, p)


def ensure_file(name: str, label: str, schema: list[Setting], description: str = "") -> Path:
    """First start: write the commented file, copying in what docker-compose / paths.json already set."""
    p = file_for(name)
    with _lock:
        if p.exists():
            return p
        migrated = {}
        for s in schema:
            v = _env_value(s)
            if v is not None and v != s.default:
                migrated[s.key] = v
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render(name, label, schema, migrated, description))
        if migrated:
            log.info("%s: copied %s from docker-compose / paths.json", p, ", ".join(migrated))
        return p


# ------------------------------------------------------------------ applying
def _snapshot(schema: list[Setting], module: str | None):
    for s in schema:
        if s.attr and s.attr not in _ORIGINAL:
            _ORIGINAL[s.attr] = getattr(config, s.attr, None)
        if s.library and f"lib:{s.library}" not in _ORIGINAL:
            _ORIGINAL[f"lib:{s.library}"] = config.LIBRARY_PATHS.get(s.library)
    if module and f"mod:{module}" not in _ORIGINAL:
        _ORIGINAL[f"mod:{module}"] = module in config.MODULES


def apply(name: str, schema: list[Setting], module: str | None = None, restore: set[str] = frozenset(),
          startup: bool = False):
    """Push the file's values into the running config. Keys in `restore` (just removed from the file) go back
    to what docker-compose / the defaults gave them."""
    _snapshot(schema, module)
    vals = read_file(name)
    for s in schema:
        in_file = s.key in vals and vals[s.key] is not None
        if not in_file and s.key not in restore:
            if s.type == "path" and (s.seed or s.migrate_from):
                _place_data_file(s, str(current(s, vals)[0] or s.default))
            continue
        v, _ = current(s, vals)
        if s.restart and not startup:
            continue                                     # picked up on the next start
        if s.hook:
            s.hook(v if in_file else None)
        elif s.key == "enabled" and module:
            on = v if in_file else _ORIGINAL.get(f"mod:{module}", True)
            (config.MODULES.add if on else config.MODULES.discard)(module)
        elif s.library:
            target = v if in_file else _ORIGINAL.get(f"lib:{s.library}")
            if target:
                config.LIBRARY_PATHS[s.library] = str(target)
            else:
                config.LIBRARY_PATHS.pop(s.library, None)
        elif s.attr:
            setattr(config, s.attr, v if in_file else _ORIGINAL.get(s.attr))
        if s.type == "path" and (s.seed or s.migrate_from) and v:
            _place_data_file(s, str(v))


def save(name: str, label: str, schema: list[Setting], values: dict[str, Any], module: str | None = None,
         description: str = "") -> dict:
    """Validate and write the given keys (None = back to default), keeping comments; then apply."""
    by_key = {s.key: s for s in schema}
    changes, removals = {}, set()
    for k, v in values.items():
        s = by_key.get(k)
        if not s:
            raise ValueError(f"Unknown setting: {k}")
        if v is None or v == "":
            removals.add(k)
            continue
        if s.type == "secret" and v == SECRET_MASK:
            continue                                     # unchanged
        changes[k] = _coerce(s, v)
    with _lock:
        p = ensure_file(name, label, schema, description)
        p.write_text(_set_lines(p.read_text(), changes, removals))
    apply(name, schema, module, restore=removals)
    out = describe(name, schema)
    by = {x.key: x for x in schema}
    out["restart_required"] = sorted(k for k in (set(changes) | removals) if by[k].restart)
    return out


SECRET_MASK = "••••••••"


def describe(name: str, schema: list[Setting]) -> dict:
    vals = read_file(name)
    out = []
    for s in schema:
        v, src = current(s, vals)
        if s.type == "secret" and v:
            v = SECRET_MASK
        out.append({"key": s.key, "label": s.label or s.key.replace("_", " ").capitalize(), "help": s.help,
                    "type": s.type, "choices": list(s.choices), "value": v, "default": s.default, "source": src,
                    "env": s.env_name, "restart": s.restart})
    return {"file": str(file_for(name)), "settings": out}


# ------------------------------------------------------------------ registry
SECTIONS.update(_sections())


def schema_for(plugin) -> list[Setting]:
    on = Setting("enabled", True, f"Handle {getattr(plugin, 'label', plugin.name).lower()} at all.", "bool",
                 label="Enabled")
    return [on, *getattr(plugin, "SETTINGS", [])]


def _units(plugins) -> list[dict]:
    """Every settings file: the sections, then one per content plugin (by module, first plugin wins)."""
    out = [{"name": n, "label": sec.label, "schema": sec.settings, "module": None, "description": sec.description,
            "kind": "section"} for n, sec in SECTIONS.items()]
    seen = set()
    for p in plugins:
        if not p.module or p.module in seen:
            continue
        seen.add(p.module)
        out.append({"name": p.module, "label": getattr(p, "label", p.module.capitalize()), "schema": schema_for(p),
                    "module": p.module, "description": (p.__doc__ or "").strip().split("\n")[0], "kind": "plugin"})
    return out


def setup(plugins):
    """Create missing files (copying in compose values once) and apply them all."""
    for u in _units(plugins):
        try:
            ensure_file(u["name"], u["label"], u["schema"], u["description"])
            apply(u["name"], u["schema"], u["module"], startup=True)
        except OSError as e:
            log.error("settings for %s: %s", u["name"], e)


def unit(plugins, name: str) -> dict | None:
    return next((u for u in _units(plugins) if u["name"] == name), None)


def overview(plugins) -> list[dict]:
    out = []
    for u in _units(plugins):
        d = describe(u["name"], u["schema"])
        if u["module"]:
            for row in d["settings"]:
                if row["key"] == "enabled" and row["source"] != "file":
                    row["value"] = u["module"] in config.MODULES
        out.append({**{k: v for k, v in u.items() if k != "schema"}, **d})
    return out
