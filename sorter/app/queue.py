"""The processing queue.

discover()  walks the inboxes and records every top-level item with a status:
              settling   still being copied (changed in the last SETTLE_SECONDS)
              found      waiting for you (automatic processing is off)
              queued     will be processed by the worker
              processing being processed right now
              done       filed                      (also used for dry runs; `dry` = 1)
              review     processed, but something went to _review / was a duplicate
              failed     an error; `detail` says why
              held       you put it on hold; never processed until released
              gone       disappeared from the inbox before it was processed
work()      processes queued items (highest priority first), honouring pause and MAX_ITEMS_PER_SCAN.

Controls live in the settings table so the UI can change them without a restart:
  auto    "1" -> new items are queued automatically, "0" -> they stop at `found`
  paused  "1" -> the worker processes nothing (discovery still runs)
"""
from __future__ import annotations

import logging
import fnmatch
import os
import threading
import time
from pathlib import Path

from . import config, db, progress
from .detect import kind_of_unit
from .fsops import CURRENT_ITEM, CURRENT_MODE, broken_link, follow, iter_files, newest_mtime, unit_key

log = logging.getLogger("sorter.queue")
ACTIVE = ("found", "queued", "settling")
ATTENTION = ("_review", "_flagged", "_unclassified", "_duplicate", "_disabled", "module_disabled", "_superseded")
NOW = progress.NOW                           # what the worker is doing, for the UI
_stop = threading.Event()                    # set by pause to stop between items


# ---------------------------------------------------------------- controls
def auto() -> bool:
    return db.get_setting("auto", "1" if config.flag("AUTO_PROCESS", "true") else "0") == "1"


def paused() -> bool:
    return db.get_setting("paused", "0") == "1"


def set_controls(auto_on: bool | None = None, pause: bool | None = None):
    if auto_on is not None:
        db.set_setting("auto", "1" if auto_on else "0")
        if auto_on:                                   # switching auto on releases everything waiting
            for it in db.items("found", limit=100000)[1]:
                db.update_item(it["id"], status="queued")
    if pause is not None:
        db.set_setting("paused", "1" if pause else "0")
        if pause:
            _stop.set()
        else:
            _stop.clear()


# ---------------------------------------------------------------- discovery
def _inboxes():
    return [(i, False) for i in config.INBOXES_AUTO] + [(i, True) for i in config.INBOXES_ADULT]


def _outputs():
    out = {config.resolve(config.LIB / k).resolve() for k in config.LIBRARY_KEYS}
    out |= {config.resolve(config.LIB).resolve(), config.STAGING.resolve()}
    return out


def ignored() -> list[str]:
    import json
    try:
        return json.loads(db.get_setting("ignored", "[]"))
    except ValueError:
        return []


def set_ignored(paths: list[str]):
    import json
    db.set_setting("ignored", json.dumps(sorted(set(paths))))


def excluded(p: Path, ign: list[str] | None = None) -> bool:
    """EXCLUDE patterns (name or full path) and paths you chose to ignore from the Queue page."""
    sp = str(p)
    if any(fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(sp, pat) for pat in config.EXCLUDE):
        return True
    return any(sp == i or sp.startswith(i.rstrip("/") + "/") for i in (ignored() if ign is None else ign))


def _units(inbox: Path, blocked: set[Path], ign: list[str]):
    """Top-level entries of an inbox, or with :split the entries one level further down."""
    split = "split" in config.INBOX_FLAGS.get(inbox, set())

    def hidden(p: Path) -> bool:
        return p.name.startswith((".", "@", "#")) or excluded(p, ign)     # @Recycle, @eaDir, #recycle

    def rel(p: Path) -> str:
        try:
            rp = p.resolve()
        except OSError:
            return "ok"
        if rp in blocked:
            return "is"                                   # another inbox, or one of our destinations
        return "contains" if any(rp in o.parents for o in blocked) else "ok"
    for top in sorted(inbox.iterdir()):
        if hidden(top) or rel(top) == "is":
            continue
        real = follow(top)
        if split and real.is_dir():
            for child in sorted(real.iterdir()):
                if not hidden(child) and rel(child) == "ok":
                    yield child
        elif rel(top) == "ok":
            yield top


def discover():
    all_inboxes = _inboxes()
    outputs = _outputs()
    present = set()
    auto_on = auto()
    ign = ignored()
    for inbox, adult in all_inboxes:
        inbox.mkdir(parents=True, exist_ok=True)
        nested = {o.resolve() for o, _ in all_inboxes if o != inbox}
        for unit in _units(inbox, outputs | nested, ign):
            present.add(str(unit))
            existing = db.item_by_path(unit)
            if broken_link(unit):
                if not existing or existing["status"] != "failed":
                    target = os.readlink(unit)
                    db.upsert_item(unit, inbox=str(inbox), adult=int(adult), status="failed", name=unit.name,
                                   key=f"broken-link|{target}",
                                   detail=f"Symlink to {target}, which isn't visible in the container. "
                                          "Mount that share, add it to HOST_PATHS (e.g. "
                                          "/share/Public=/data/public), or move the real folder here.")
                continue
            try:
                settling = time.time() - newest_mtime(unit) < config.SETTLE_SECONDS
            except OSError:
                continue
            if settling:
                if not existing or existing["status"] in ("gone", "settling"):
                    db.upsert_item(unit, inbox=str(inbox), adult=int(adult), status="settling", name=unit.name)
                continue
            key = unit_key(unit)
            if existing and existing["key"] == key and existing["status"] != "settling":
                continue                                         # known, unchanged
            if existing and existing["status"] in ("processing", "held"):
                continue
            if not existing and db.is_seen(key):                 # processed before the queue existed
                db.upsert_item(unit, inbox=str(inbox), adult=int(adult), key=key, status="done",
                               name=unit.name, dry=int(config.DRY_RUN))
                continue
            files = list(iter_files(unit))
            size = 0
            for f in files:
                try:
                    size += f.stat().st_size
                except OSError:
                    pass
            db.upsert_item(unit, inbox=str(inbox), adult=int(adult), key=key, name=unit.name,
                           status="queued" if auto_on else "found", kind=kind_of_unit(follow(unit)),
                           size=size, files=len(files), detail="", dry=int(config.DRY_RUN))
    # things that vanished before they were processed
    for it in db.items(list(ACTIVE), limit=100000)[1]:
        if it["path"] in present:
            continue
        if not Path(it["path"]).exists():
            db.update_item(it["id"], status="gone", detail="Removed from the inbox before it was processed.")
        else:                                       # excluded, or the inbox options changed (e.g. :split)
            db.update_item(it["id"], status="dismissed", detail="No longer an inbox item.")


# ---------------------------------------------------------------- work
def work(process_fn) -> int:
    """Process queued items. Returns how many were processed."""
    if paused():
        return 0
    _stop.clear()
    per_inbox: dict[str, int] = {}
    done = 0
    for it in db.items("queued", limit=100000)[1]:
        if _stop.is_set() or paused():
            break
        if config.MAX_ITEMS_PER_SCAN and per_inbox.get(it["inbox"], 0) >= config.MAX_ITEMS_PER_SCAN:
            continue
        path, inbox = Path(it["path"]), Path(it["inbox"])
        if not follow(path).exists():
            db.update_item(it["id"], status="gone", detail="Removed from the inbox before it was processed.")
            continue
        per_inbox[it["inbox"]] = per_inbox.get(it["inbox"], 0) + 1
        run_one(it, process_fn)
        done += 1
    return done


def run_one(it: dict, process_fn):
    path, inbox = Path(it["path"]), Path(it["inbox"])
    real = follow(path)                               # a NAS symlink -> the real folder it points at
    key = unit_key(path) if real.exists() else it["key"]
    db.update_item(it["id"], status="processing", started=time.time(), detail="", dry=int(config.DRY_RUN))
    progress.start(it["id"])
    t_mode = CURRENT_MODE.set(config.INBOX_MODES.get(inbox))
    t_item = CURRENT_ITEM.set(it["id"])
    try:
        process_fn(real, inbox, bool(it["adult"]))
        if real != path and path.is_symlink():
            _prune_empty(real)                        # everything was moved out of the real folder
            if not real.exists():
                path.unlink()                         # so the inbox link would only dangle
        acts = db.actions_for_item(it["id"])
        latest = [a for a in acts if a["ts"] >= (db.item(it["id"])["started"] or 0) - 1]
        needs_look = any(any(s in a["kind"] for s in ATTENTION) for a in latest)
        db.update_item(it["id"], status="review" if needs_look else "done", finished=time.time(), key=key,
                       detail=_summary(latest))
        db.mark_seen(key, "ok")                       # keeps older tooling / tests consistent
    except Exception as e:  # noqa: BLE001
        log.exception("failed: %s", path)
        db.update_item(it["id"], status="failed", finished=time.time(), key=key, detail=f"{type(e).__name__}: {e}")
        db.mark_seen(key, "error", repr(e))
    finally:
        CURRENT_MODE.reset(t_mode)
        CURRENT_ITEM.reset(t_item)
        progress.finish()


def _prune_empty(p: Path):
    if not p.is_dir() or config.DRY_RUN:
        return
    for root, dirs, files in os.walk(p, topdown=False):
        if not files and not any((Path(root) / d).exists() for d in dirs):
            try:
                os.rmdir(root)
            except OSError:
                return


def _summary(actions: list[dict]) -> str:
    kinds = [a["kind"] for a in actions if a["kind"] not in ("subtitle", "photo_sidecar")]
    if not kinds:
        return "Nothing to do."
    if len(kinds) == 1:
        return kinds[0].replace("_", " ")
    counts: dict[str, int] = {}
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    return ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in counts.items())


# ---------------------------------------------------------------- user actions
def act(iid: int, action: str) -> dict:
    it = db.item(iid)
    if not it:
        raise KeyError(iid)
    st = it["status"]
    if action == "process":                           # process now / again
        if st == "processing":
            raise ValueError("It's being processed right now.")
        if not Path(it["path"]).exists():
            raise ValueError("It's no longer in the inbox.")
        if st in ("done", "review", "failed"):
            db.forget_seen(f"{'dry' if config.DRY_RUN else 'live'}|{it['path']}|")
        db.update_item(iid, status="queued", priority=10, detail="")
    elif action == "hold":
        if st == "processing":
            raise ValueError("It's being processed right now.")
        db.update_item(iid, status="held", priority=0)
    elif action == "release":
        if st != "held":
            raise ValueError("Only items on hold can be released.")
        db.update_item(iid, status="queued" if auto() else "found", key="")      # re-check on next discovery
    elif action == "unqueue":                         # back to waiting
        if st != "queued":
            raise ValueError("Only queued items can be taken out of the queue.")
        db.update_item(iid, status="found", priority=0)
    elif action == "ignore":                          # never pick this path up again
        if st == "processing":
            raise ValueError("It's being processed right now.")
        set_ignored(ignored() + [it["path"]])
        db.update_item(iid, status="dismissed", detail="Ignored")
    elif action == "dismiss":                         # forget a gone/failed entry
        if st not in ("gone", "failed", "done", "review"):
            raise ValueError("Only finished items can be dismissed.")
        db.update_item(iid, status="dismissed")
    else:
        raise ValueError(f"Unknown action {action!r}")
    return db.item(iid)
