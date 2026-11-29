import contextvars
import errno
import hashlib
import logging
import os
import shutil
from pathlib import Path

from . import config, db

log = logging.getLogger("sorter.fs")
_BAD = '<>:"/\\|?*'
CURRENT_MODE: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_mode", default=None)
CURRENT_ITEM: contextvars.ContextVar[int | None] = contextvars.ContextVar("current_item", default=None)


def clean(s, maxlen=180):
    s = "".join("_" if ch in _BAD or ord(ch) < 32 else ch for ch in str(s))
    s = " ".join(s.split()).strip(" .")
    return s[:maxlen] or "_"


def unique(dst: Path) -> Path:
    if not dst.exists():
        return dst
    i = 1
    while True:
        c = dst.with_name(f"{dst.stem} ({i}){dst.suffix}")
        if not c.exists():
            return c
        i += 1


def _link_tree(src: Path, dst: Path):
    for root, _dirs, files in os.walk(src):
        r = Path(root)
        t = dst / r.relative_to(src)
        t.mkdir(parents=True, exist_ok=True)
        for f in files:
            os.link(r / f, t / f)


def place(src: Path, dst: Path, kind: str, meta=None, mode=None) -> Path:
    """Move/hardlink/copy src (file or dir) to dst. Logged for undo. Honours DRY_RUN."""
    mode = mode or CURRENT_MODE.get() or config.MODE     # explicit > per-inbox > SORT_MODE
    dst = unique(config.resolve(dst))
    from . import progress
    progress.step({"move": "Moving into place", "hardlink": "Linking into place"}.get(mode, "Copying into place"))
    if not config.DRY_RUN:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if mode == "move":
            shutil.move(str(src), str(dst))          # across shares this is copy + delete
        elif mode == "hardlink":
            try:
                if src.is_dir():
                    _link_tree(src, dst)
                else:
                    os.link(src, dst)
            except OSError as e:
                if e.errno != errno.EXDEV or config.HARDLINK_FALLBACK != "copy":
                    raise
                # different share / filesystem: hardlinks impossible -> copy (original stays)
                if dst.exists():
                    shutil.rmtree(dst) if dst.is_dir() else dst.unlink()
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                mode = "copy"
        else:
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
    db.log_action(src, dst, mode, kind, meta, config.DRY_RUN, CURRENT_ITEM.get())
    log.info("%s%s [%s] %s -> %s", "DRY " if config.DRY_RUN else "", mode, kind, src, dst)
    return dst


def undo(action: dict):
    if action["dry"] or action["undone"]:
        return
    src, dst, mode = Path(action["src"]), Path(action["dst"]), action["mode"]
    if not dst.exists() and mode == "move":
        # it moved on (staging -> library/review): bring it back from wherever the sorter last put it
        last = db.follow_action(action)
        if last["id"] != action["id"] and Path(last["dst"]).exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(last["dst"], str(unique(src)))
            for aid in db.chain_ids(action, last):
                db.mark_undone(aid)
            return "undone"
    if not dst.exists():
        if mode in ("copy", "hardlink"):              # nothing to remove: the copy is already gone
            db.mark_undone(action["id"])
            return "already gone"
        raise FileNotFoundError(f"{dst} is no longer there. It was most likely taken over by beets (matched "
                                f"into your music library), Paperless or igir, which don't report where they put "
                                f"things; find it in the library and move it back to {src} by hand.")
    if mode == "move":
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(unique(src)))
    elif dst.is_dir():
        shutil.rmtree(dst)
    else:
        dst.unlink()
    db.mark_undone(action["id"])
    return "undone"


def sha1(p: Path, bs=1 << 20) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        while chunk := f.read(bs):
            h.update(chunk)
    return h.hexdigest()


def host_to_container(target: str) -> str | None:
    """Translate a host path (/share/Public/x) into its container path (/data/public/x) via HOST_PATHS."""
    for host, cont in config.HOST_PATHS:
        if target == host or target.startswith(host + "/"):
            return cont + target[len(host):]
    return None


def follow(p: Path) -> Path:
    """The path to read p's content through: p itself, or for a symlink whose target is a host path
    that's mounted elsewhere in the container, the translated target."""
    if not p.is_symlink() or p.exists():
        return p
    try:
        target = os.readlink(p)
    except OSError:
        return p
    if not os.path.isabs(target):
        target = os.path.normpath(os.path.join(p.parent, target))
    t = host_to_container(target)
    return Path(t) if t and Path(t).exists() else p


def broken_link(p: Path) -> bool:
    """A symlink whose target isn't visible, even after HOST_PATHS translation."""
    return p.is_symlink() and not follow(p).exists()


def iter_files(p: Path):
    """Files under p. Follows symlinks that resolve; silently skips dangling ones."""
    p = follow(p)
    if p.is_file():
        yield p
        return
    for root, _dirs, files in os.walk(p, followlinks=True):
        for f in files:
            fp = Path(root) / f
            if not f.startswith(".") and not broken_link(fp):
                yield fp


def unit_key(p: Path) -> str:
    size, mtime = 0, 0
    for f in iter_files(p):                   # iter_files follows a translated symlink; key keeps p
        try:
            st = f.stat()
        except FileNotFoundError:
            continue
        size += st.st_size
        mtime = max(mtime, int(st.st_mtime))
    return f"{'dry' if config.DRY_RUN else 'live'}|{p}|{size}|{mtime}"


def newest_mtime(p: Path) -> float:
    m = follow(p).stat().st_mtime             # follows symlinks; callers skip broken links first
    for f in iter_files(p):
        try:
            m = max(m, f.stat().st_mtime)
        except FileNotFoundError:
            pass
    return m
