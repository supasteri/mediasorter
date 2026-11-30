"""JSON API behind the web UI: overview, activity with thumbnails, review queue, read-only library browser.
Everything here sits behind the auth middleware in main.py."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import quote

import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import config, db, llm, plugins, progress, queue, settings, thumbs
from .fsops import unit_key
from .detect import AUDIO, AUDIOBOOK, COMIC, EBOOK, IMAGE, RAW, ROM, SHEET, SOFTWARE, VIDEO, kind_of_file

router = APIRouter(prefix="/api")
STATE = {"last_scan": None, "scanning": False}
WAKE = lambda: None   # noqa: E731  (main.py replaces this with the scan loop's wake-up)

# ------------------------------------------------------------------ vocabulary
GROUPS = {
    "video": ("movie", "episode", "documentary", "home_video", "music_video", "video_review", "subtitle", "course"),
    "photos": ("photo", "camera_video", "photo_sidecar", "photo_duplicate"),
    "music": ("music_staged", "sheet_music"),
    "podcasts": ("podcast",),
    "books": ("audiobook", "audiobook_duplicate", "ebook", "ebook_cwa", "ebook_duplicate", "ebook_superseded",
              "comic", "audiobooks_review", "ebooks_review"),
    "documents": ("document",),
    "games": ("rom_staged", "rom_duplicate"),
    "software": ("software", "software_duplicate"),
    "adult": ("adult", "adult_flagged", "adult_unclassified"),
}
KIND_GROUP = {k: g for g, kinds in GROUPS.items() for k in kinds}
NEEDS_ATTENTION = ("_review", "_flagged", "_unclassified", "_duplicate", "_disabled", "module_disabled",
                   "_superseded")

# library browser: how each type is listed and which app opens it
LIBRARY = {
    "movies":         {"label": "Movies",        "list": "top",   "app": "jellyfin"},
    "series":         {"label": "TV shows",      "list": "top",   "app": "jellyfin"},
    "documentaries":  {"label": "Documentaries", "list": "leaf",  "app": "jellyfin"},
    "home_videos":    {"label": "Home videos",   "list": "files", "app": "jellyfin"},
    "courses":        {"label": "Courses",       "list": "top",   "app": "jellyfin"},
    "music":          {"label": "Music",         "list": "leaf",  "app": "jellyfin"},
    "music_videos":   {"label": "Music videos",  "list": "files", "app": "jellyfin"},
    "podcasts":       {"label": "Podcasts",      "list": "top",   "app": "abs"},
    "audiobooks":     {"label": "Audiobooks",    "list": "leaf",  "app": "abs"},
    "ebooks":         {"label": "Ebooks",        "list": "leaf",  "app": "abs"},
    "comics":         {"label": "Comics",        "list": "files", "app": "abs"},
    "photos":         {"label": "Photos",        "list": "leaf",  "app": None},
    "roms":           {"label": "Games",         "list": "files", "app": None},
    "software":       {"label": "Software",      "list": "files", "app": None},
    "sheet_music":    {"label": "Sheet music",   "list": "files", "app": None},
    "adult":          {"label": "Adult videos",  "list": "files", "app": "stash"},
    "adult_pictures": {"label": "Adult pictures", "list": "leaf", "app": "stash"},
}
MEDIA = VIDEO | AUDIO | AUDIOBOOK | IMAGE | RAW | EBOOK | COMIC | ROM | SOFTWARE | SHEET | {".pdf"}


def app_urls() -> dict:
    return {k: str(getattr(config, f"APP_URL_{k.upper()}", "") or "").rstrip("/")
            for k in ("jellyfin", "stash", "abs", "paperless")}


def open_link(app: str | None, name: str) -> dict | None:
    base = app_urls().get(app or "")
    if not base:
        return None
    q = quote(name)
    url = {
        "jellyfin": f"{base}/web/#/search.html?query={q}",
        "stash": f"{base}/scenes?q={q}",
        "paperless": f"{base}/documents?query={q}",
        "abs": f"{base}/",
    }[app]
    return {"app": {"jellyfin": "Jellyfin", "stash": "Stash", "abs": "Audiobookshelf",
                    "paperless": "Paperless"}[app], "url": url}


# ------------------------------------------------------------------ presentation
def _title(a: dict, meta: dict) -> tuple[str, str]:
    m = meta.get("match") or {}
    if m.get("title"):
        year = m.get("year")
        return (f"{m['title']} ({year})" if year else m["title"]), ", ".join(m.get("genres") or [])[:80]
    b = meta.get("book") or {}
    if b.get("title"):
        sub = ", ".join(b.get("authors") or [])
        if b.get("series"):
            sub += f", {b['series']}" + (f" #{b['volume']}" if b.get("volume") else "")
        return b["title"], sub
    if meta.get("show"):
        return meta.get("title") or Path(a["dst"]).stem, meta["show"]
    if meta.get("name"):
        return meta["name"], " ".join(x for x in (meta.get("platform"), meta.get("version")) if x)
    lab = meta.get("labels") or {}
    if lab.get("category"):
        return Path(a["dst"]).stem, ", ".join([lab["category"], *lab.get("tags", [])[:4]])
    if meta.get("date"):
        return Path(a["dst"]).name, meta["date"][:10] + (f", {meta['camera']}" if meta.get("camera") else "")
    return Path(a["dst"]).name, ""


def present(a: dict) -> dict:
    try:
        meta = json.loads(a.get("meta") or "{}")
    except ValueError:
        meta = {}
    title, subtitle = _title(a, meta)
    kind = a["kind"]
    group = KIND_GROUP.get(kind, "review" if any(s in kind for s in NEEDS_ATTENTION) else "other")
    conf = (meta.get("match") or meta.get("book") or meta.get("adult") or {}).get("confidence")
    return {
        "id": a["id"], "ts": a["ts"], "kind": kind, "group": group, "title": title, "subtitle": subtitle,
        "src": a["src"], "dst": a["dst"], "dry": bool(a["dry"]), "undone": bool(a["undone"]), "mode": a["mode"],
        "attention": any(s in kind for s in NEEDS_ATTENTION),
        "adult": group == "adult" or kind.startswith("adult"),
        "poster": (meta.get("match") or {}).get("poster"),
        "overview": (meta.get("match") or {}).get("overview"),
        "confidence": conf, "meta": meta,
    }


# ------------------------------------------------------------------ AI health
_ai = {"t": 0.0, "v": None}
_ai_lock = threading.Lock()


def ai_status() -> dict:
    with _ai_lock:
        if time.time() - _ai["t"] < 60 and _ai["v"] is not None:
            return _ai["v"]
    v = {"url": config.LLM_BASE_URL, "model": config.LLM_MODEL, "ok": False, "detail": ""}
    try:
        r = requests.get(f"{config.LLM_BASE_URL}/models", timeout=4,
                         headers={"Authorization": f"Bearer {config.LLM_API_KEY}"})
        v["ok"] = r.status_code == 200
        if v["ok"]:
            ids = [m.get("id") for m in r.json().get("data", [])]
            v["detail"] = ", ".join(i for i in ids if i) or "online"
            if config.LLM_MODEL not in ("default", "") and ids and config.LLM_MODEL not in ids:
                v["ok"], v["detail"] = False, f"model {config.LLM_MODEL} not loaded (loaded: {', '.join(ids)})"
        else:
            v["detail"] = f"HTTP {r.status_code}"
    except requests.RequestException as e:
        v["detail"] = "unreachable" if "connect" in str(e).lower() else str(e)[:120]
    with _ai_lock:
        _ai.update(t=time.time(), v=v)
    return v


# ------------------------------------------------------------------ helpers
def _allowed_roots() -> list[Path]:
    roots = {config.DATA.resolve(), config.STAGING.resolve(), *(p.resolve() for p in config.INBOXES_AUTO),
             *(p.resolve() for p in config.INBOXES_ADULT)}
    roots |= {config.resolve(config.LIB / k).resolve() for k in config.LIBRARY_KEYS}
    return list(roots)


def _inside(p: Path, roots) -> bool:
    try:
        rp = p.resolve()
    except OSError:
        return False
    return any(rp == r or r in rp.parents for r in roots)


def _review_roots() -> list[tuple[str, Path, bool]]:
    """(bucket label, path, is_adult). General review folder holds one sub-folder per bucket."""
    out = []
    general = config.resolve(config.REVIEW)
    if general.is_dir():
        for b in sorted(general.iterdir()):
            if b.is_dir():
                mapped = config.resolve(config.REVIEW / b.name)
                if mapped == b:                                   # not relocated elsewhere
                    out.append((b.name, b, b.name.startswith("adult")))
    for key in ("_review/adult_flagged", "_review/adult_unclassified", "_review/adult_disabled"):
        p = config.resolve(config.LIB / key)
        if p != config.resolve(config.REVIEW) / key.split("/", 1)[1] or p.is_dir():
            if p.is_dir() and all(p != r for _, r, _ in out):
                out.append((key.split("/", 1)[1], p, True))
    return out


def _pending(inbox: Path, others: set) -> list[Path]:
    try:
        return [u for u in inbox.iterdir() if not u.name.startswith((".", "@", "#")) and u.resolve() not in others]
    except OSError:
        return []


# ------------------------------------------------------------------ endpoints
@router.get("/summary")
def summary():
    now = time.time()
    recent = [present(a) for a in db.recent(2000) if now - a["ts"] < 86400 and not a["undone"]]
    by_group: dict[str, int] = {}
    for r in recent:
        if r["kind"] not in ("subtitle", "photo_sidecar"):
            by_group[r["group"]] = by_group.get(r["group"], 0) + 1
    all_inboxes = [(p, False) for p in config.INBOXES_AUTO] + [(p, True) for p in config.INBOXES_ADULT]
    inboxes = []
    for p, adult in all_inboxes:
        others = {o.resolve() for o, _ in all_inboxes if o != p}
        items = [u for u in _pending(p, others) if not db.is_seen(unit_key(u))]   # processed originals stay (hardlink)
        settling = sum(1 for u in items if now - _mtime(u) < config.SETTLE_SECONDS)
        inboxes.append({"path": str(p), "name": _short(p), "adult": adult, "items": len(items), "settling": settling,
                        "mode": config.INBOX_MODES.get(p, config.MODE)})
    review = sum(_count(r) for _, r, _ in _review_roots())
    counts = db.item_counts()
    now_item = db.item(queue.NOW["item"]) if queue.NOW["item"] else None
    return {
        "auto": queue.auto(), "paused": queue.paused(), "queue": counts,
        "now": {**progress.snapshot(), "name": now_item["name"], "id": now_item["id"]} if now_item else None,
        "batch": progress.BATCH["step"],
        "dry_run": config.DRY_RUN, "mode": config.MODE, "modules": sorted(config.MODULES),
        "scanning": STATE["scanning"], "last_scan": STATE["last_scan"], "scan_interval": config.SCAN_INTERVAL,
        "ai": ai_status(), "inboxes": inboxes, "today": by_group, "today_total": sum(by_group.values()),
        "review": review, "errors": counts.get("failed", 0),
        "attention_today": sum(1 for r in recent if r["attention"]),
        "apps": {k: bool(v) for k, v in app_urls().items()},
    }


def _short(p: Path) -> str:
    parts = p.parts
    return "/".join(parts[-2:]) if len(parts) >= 2 else str(p)


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0


def _count(d: Path, cap: int = 5000) -> int:
    n = 0
    try:
        for _ in d.iterdir():
            n += 1
            if n >= cap:
                break
    except OSError:
        pass
    return n


@router.get("/activity")
def activity(limit: int = 60, offset: int = 0, group: str = "", q: str = "", attention: bool = False):
    rows = [present(a) for a in db.recent(5000)]
    if group:
        rows = [r for r in rows if r["group"] == group]
    if attention:
        rows = [r for r in rows if r["attention"]]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["title"] + " " + r["subtitle"] + " " + r["src"] + " " + r["dst"]).lower()]
    rows = [r for r in rows if r["kind"] not in ("subtitle", "photo_sidecar")]
    return {"total": len(rows), "items": rows[offset:offset + min(limit, 200)]}


@router.get("/thumb/{aid}")
def thumb(aid: int):
    a = db.get_action(aid)
    if not a:
        raise HTTPException(404)
    for cand in (Path(a["dst"]), Path(a["src"])):
        if cand.exists():
            t = thumbs.get(cand)
            if t:
                return FileResponse(t, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
            break
    raise HTTPException(404)


@router.get("/thumb")
def thumb_path(path: str):
    p = Path(path)
    if not _inside(p, _allowed_roots()):
        raise HTTPException(403)
    t = thumbs.get(p)
    if not t:
        raise HTTPException(404)
    return FileResponse(t, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ------------------------------------------------------------------ folder browser
def _folder_roots() -> list[dict]:
    out, seen = [], set()

    def add(section, label, path: Path, adult=False, kind=None):
        rp = str(path)
        if rp in seen:
            return
        seen.add(rp)
        out.append({"section": section, "label": label, "path": rp, "adult": adult, "kind": kind,
                    "exists": path.is_dir()})
    for p in config.INBOXES_AUTO:
        add("Inboxes", _short(p), p, False, "inbox")
    for p in config.INBOXES_ADULT:
        add("Inboxes", _short(p), p, True, "inbox")
    for key, spec in LIBRARY.items():
        add("Library", spec["label"], config.resolve(config.LIB / key), key.startswith("adult"), "library")
    for bucket, root, adult in _review_roots():
        add("Review", bucket.replace("_", " ").strip().capitalize(), root, adult, "review")
    add("Working folders", "Staging", config.STAGING, False, "staging")
    return out


@router.get("/folders")
def folders():
    return {"roots": _folder_roots()}


def _root_of(p: Path) -> dict | None:
    best = None
    for r in _folder_roots():
        rp = Path(r["path"])
        if p == rp or rp in p.parents:
            if not best or len(r["path"]) > len(best["path"]):
                best = r
    return best


@router.get("/folders/list")
def folders_list(path: str, q: str = "", sort: str = "name", offset: int = 0, limit: int = 200, deep: bool = False):
    p = Path(path)
    if not p.is_absolute() or ".." in p.parts or not _inside(p, _allowed_roots()):
        raise HTTPException(403)
    if not p.is_dir():
        raise HTTPException(404, "That folder doesn't exist (yet).")
    root = _root_of(p)
    sp = str(p).rstrip("/")
    if deep and q.strip():
        return _deep_search(p, root, q.strip(), limit)
    # what the sorter put here (dst) and, for inboxes, where things from here went (src)
    filed: dict[str, dict] = {}
    filed_count: dict[str, int] = {}
    for a in db.actions_under("dst", sp):
        if a["dry"]:
            continue
        rest = a["dst"][len(sp) + 1:]
        head = rest.split("/", 1)[0] if rest else ""
        if not head:
            continue
        filed_count[head] = filed_count.get(head, 0) + 1
        if "/" not in rest and head not in filed:
            filed[head] = a
    went: dict[str, dict] = {}
    for a in db.actions_under("src", sp, limit=20000):
        rest = a["src"][len(sp) + 1:]
        head = rest.split("/", 1)[0] if rest else ""
        if head and head not in went and a["kind"] not in ("subtitle", "photo_sidecar"):
            went[head] = a
    queue_items = db.items_under(sp)
    entries = []
    try:
        it = list(os.scandir(p))
    except OSError as e:
        raise HTTPException(409, f"Can't read this folder: {e}") from e
    for e in it:
        if e.name.startswith((".", "@", "#")):
            continue
        if q and q.lower() not in e.name.lower():
            continue
        try:
            is_dir = e.is_dir()
            st = e.stat()
        except OSError:
            is_dir, st = False, None
        entries.append({"name": e.name, "path": e.path, "dir": is_dir,
                        "size": None if is_dir or not st else st.st_size,
                        "mtime": st.st_mtime if st else 0, "e": e})
    total = len(entries)
    if sort == "newest":
        entries.sort(key=lambda x: -x["mtime"])
    elif sort == "filed":
        entries.sort(key=lambda x: (-(filed.get(x["name"]) or {}).get("ts", 0), -filed_count.get(x["name"], 0),
                                    x["name"].lower()))
    else:
        entries.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    out = []
    for x in entries[offset:offset + limit]:
        e = x.pop("e")
        if x["dir"]:
            try:
                x["children"] = sum(1 for c in os.scandir(e.path) if not c.name.startswith((".", "@", "#")))
            except OSError:
                x["children"] = None
        a = filed.get(x["name"])
        if a:
            x["filed"] = {"id": a["id"], "kind": a["kind"], "ts": a["ts"], "src": a["src"], "mode": a["mode"]}
        if filed_count.get(x["name"]) and x["dir"]:
            x["filed_inside"] = filed_count[x["name"]]
        w = went.get(x["name"])
        if w:
            last = db.follow_action(w)
            x["went"] = {"id": last["id"], "kind": last["kind"], "ts": last["ts"], "dst": last["dst"],
                         "dry": bool(w["dry"]), "mode": w["mode"], "hops": last["id"] != w["id"],
                         "staged": "/staging/" in last["dst"] or last["dst"].startswith(str(config.STAGING))}
        qi = queue_items.get(x["path"])
        if qi:
            x["queue"] = {"id": qi["id"], "status": qi["status"], "detail": qi["detail"]}
        if not x["dir"]:
            x["thumb"] = f"/api/thumb?path={quote(x['path'])}"
        out.append(x)
    crumbs = []
    if root:
        rp = Path(root["path"])
        crumbs.append({"name": root["label"], "path": root["path"]})
        cur = rp
        for part in p.relative_to(rp).parts:
            cur = cur / part
            crumbs.append({"name": part, "path": str(cur)})
    return {"path": sp, "root": root, "crumbs": crumbs, "total": total, "entries": out,
            "parent": str(p.parent) if root and p != Path(root["path"]) else None}


def _deep_search(p: Path, root: dict | None, q: str, limit: int) -> dict:
    """Names containing q anywhere below p (folders and files), for the library's search box."""
    words = q.lower().split()
    found, visited, capped = [], 0, False
    for dirpath, dirnames, filenames in os.walk(p):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "@", "#")))
        for name, is_dir in [(d, True) for d in dirnames] + [(f, False) for f in sorted(filenames)]:
            visited += 1
            if name.startswith((".", "@", "#")):
                continue
            hay = f"{os.path.relpath(dirpath, p)}/{name}".lower()
            if all(w in hay for w in words):
                found.append((dirpath, name, is_dir))
        if len(found) >= limit or visited > 300000:
            capped = True
            break
    entries = []
    for dirpath, name, is_dir in found[:limit]:
        full = os.path.join(dirpath, name)
        try:
            st = os.stat(full)
        except OSError:
            continue
        e = {"name": name, "path": full, "dir": is_dir, "size": None if is_dir else st.st_size, "mtime": st.st_mtime,
             "rel": os.path.relpath(dirpath, p) if dirpath != str(p) else ""}
        if is_dir:
            try:
                e["children"] = sum(1 for c in os.scandir(full) if not c.name.startswith((".", "@", "#")))
            except OSError:
                e["children"] = None
        else:
            e["thumb"] = f"/api/thumb?path={quote(full)}"
        a = db.action_for_dst(full)
        if a:
            e["filed"] = {"id": a["id"], "kind": a["kind"], "ts": a["ts"], "src": a["src"], "mode": a["mode"]}
        entries.append(e)
    crumbs = []
    if root:
        rp = Path(root["path"])
        crumbs.append({"name": root["label"], "path": root["path"]})
        cur = rp
        for part in p.relative_to(rp).parts:
            cur = cur / part
            crumbs.append({"name": part, "path": str(cur)})
    return {"path": str(p), "root": root, "crumbs": crumbs, "total": len(entries), "entries": entries,
            "deep": True, "capped": capped, "parent": None}


@router.get("/activity/{aid}")
def activity_one(aid: int):
    a = db.get_action(aid)
    if not a:
        raise HTTPException(404)
    return present(a)


@router.get("/review")
def review():
    by_dst = {}
    for a in db.recent(5000):
        by_dst.setdefault(a["dst"], a)
    out = []
    for bucket, root, adult in _review_roots():
        try:
            entries = sorted(root.iterdir(), key=_mtime, reverse=True)
        except OSError:
            continue
        for e in entries[:500]:
            a = by_dst.get(str(e))
            pres = present(a) if a else None
            out.append({
                "path": str(e), "name": e.name, "bucket": bucket, "adult": adult, "is_dir": e.is_dir(),
                "mtime": _mtime(e), "reason": _reason(bucket, pres), "action": pres,
            })
    out.sort(key=lambda r: r["mtime"], reverse=True)
    return {"items": out}


def _reason(bucket: str, pres: dict | None) -> str:
    b = bucket.replace("_", " ")
    if bucket.endswith("_disabled"):
        return f"The {bucket[:-9]} module is turned off."
    if bucket == "adult_flagged":
        return "The model flagged this for a safety check. Review it yourself before doing anything else."
    if bucket == "adult_unclassified":
        why = ((pres or {}).get("meta") or {}).get("adult", {}).get("reason") if pres else None
        return f"No confident labels ({why})." if why else "No confident labels."
    if bucket == "duplicates":
        return "An identical copy is already in the library."
    if bucket == "music":
        return ("No confident match: album lookup, single-track lookup and fingerprinting all missed, and the AI "
                "couldn't name it from the tags. Fix the tags (e.g. with MusicBrainz Picard) or rename it to "
                "Artist - Title / Artist - Album, then send it back.")
    if bucket in ("video", "ebooks", "audiobooks"):
        return f"Couldn't identify this {b.rstrip('s')} confidently enough."
    if bucket == "unknown" or bucket == "unclaimed":
        return "No plugin recognised this file type."
    return f"Needs a look ({b})."


@router.post("/review/requeue")
async def requeue(request: Request):
    body = await request.json()
    p = Path(body.get("path", ""))
    roots = [r for _, r, _ in _review_roots()]
    if not p.exists() or not _inside(p, roots) or any(p.resolve() == r.resolve() for r in roots):
        raise HTTPException(400, "Not an item in a review folder.")
    adult = any(_inside(p, [r]) for _, r, a in _review_roots() if a)
    inbox = (config.INBOXES_ADULT if adult else config.INBOXES_AUTO)[-1]
    target = inbox / p.name
    i = 1
    while target.exists():
        target = inbox / f"{p.stem} ({i}){p.suffix}"
        i += 1
    shutil.move(str(p), str(target))
    os.utime(target, (time.time() - 3600, time.time() - 3600))      # skip the settle delay
    db.log_action(p, target, "move", "requeued", {}, False)
    return {"ok": True, "inbox": str(inbox)}


# ------------------------------------------------------------------ library browser
_lib_cache: dict[str, tuple[float, list]] = {}


def _scan_library(key: str) -> list[dict]:
    hit = _lib_cache.get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    root = config.resolve(config.LIB / key)
    mode = LIBRARY[key]["list"]
    out: list[dict] = []
    if root.is_dir():
        if mode == "top":
            for e in root.iterdir():
                if not e.name.startswith((".", "@", "#")):
                    out.append(_entry(e, root))
        elif mode == "files":
            for dirpath, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith((".", "@", "#"))]
                for f in files:
                    fp = Path(dirpath) / f
                    if fp.suffix.lower() in MEDIA and kind_of_file(fp) != "sidecar":
                        out.append(_entry(fp, root))
                if len(out) > 20000:
                    break
        else:  # leaf: folders that directly contain media files, plus loose top-level files
            for dirpath, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith((".", "@", "#"))]
                d = Path(dirpath)
                media = [f for f in files if Path(f).suffix.lower() in MEDIA]
                if media and d != root:
                    out.append(_entry(d, root, count=len(media)))
                elif d == root:
                    out += [_entry(d / f, root) for f in media]
                if len(out) > 20000:
                    break
    out.sort(key=lambda e: e["mtime"], reverse=True)
    _lib_cache[key] = (time.time(), out)
    return out


def _entry(p: Path, root: Path, count: int | None = None) -> dict:
    rel = p.relative_to(root)
    parent = str(rel.parent) if str(rel.parent) != "." else ""
    name = p.stem if p.is_file() else p.name
    return {"path": str(p), "name": name, "parent": parent, "is_dir": p.is_dir(), "mtime": _mtime(p),
            "count": count}


@router.get("/library")
def library_index():
    out = []
    for key, spec in LIBRARY.items():
        root = config.resolve(config.LIB / key)
        out.append({"key": key, "label": spec["label"], "path": str(root), "exists": root.is_dir(),
                    "adult": key.startswith("adult"), "app": spec["app"],
                    "app_linked": bool(app_urls().get(spec["app"] or ""))})
    return {"types": out}


@router.get("/library/{key}")
def library_list(key: str, q: str = "", offset: int = 0, limit: int = 60, sort: str = "recent"):
    if key not in LIBRARY:
        raise HTTPException(404)
    rows = _scan_library(key)
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["name"] + " " + r["parent"]).lower()]
    if sort == "name":
        rows = sorted(rows, key=lambda r: r["name"].lower())
    page = rows[offset:offset + min(limit, 200)]
    app = LIBRARY[key]["app"]
    for r in page:
        r = r.copy()
    return {"total": len(rows), "items": [{**r, "open": open_link(app, r["name"])} for r in page],
            "label": LIBRARY[key]["label"], "adult": key.startswith("adult")}


@router.post("/library/refresh")
def library_refresh():
    _lib_cache.clear()
    return {"ok": True}


def _inbox_label(p: Path) -> str:
    opts = [config.INBOX_MODES.get(p, config.MODE), *sorted(config.INBOX_FLAGS.get(p, ()))]
    return f"{p} ({', '.join(opts)})"


@router.get("/settings")
def settings_view():
    return {
        "exclude": config.EXCLUDE, "ignored": queue.ignored(),
        "inboxes": {"auto": [_inbox_label(p) for p in config.INBOXES_AUTO],
                    "adult": [_inbox_label(p) for p in config.INBOXES_ADULT]},
        "max_items_per_scan": config.MAX_ITEMS_PER_SCAN,
        "paths": {k: str(config.resolve(config.LIB / k)) for k in config.LIBRARY_KEYS},
        "modules": sorted(config.MODULES), "dry_run": config.DRY_RUN, "mode": config.MODE,
        "hardlink_fallback": config.HARDLINK_FALLBACK, "min_confidence": config.MIN_CONFIDENCE,
        "scan_interval": config.SCAN_INTERVAL, "settle_seconds": config.SETTLE_SECONDS,
        "ai": {"url": config.LLM_BASE_URL, "model": config.LLM_MODEL,
               "adult_vision": config.ADULT_LLM, "adult_model": config.ADULT_LLM_MODEL or config.LLM_MODEL},
        "tmdb": bool(config.TMDB_API_KEY), "stash": bool(config.STASH_URL), "apps": app_urls(),
    }


@router.get("/errors")
def errors():
    _, rows = db.items("failed", limit=500)
    return {"items": [{"id": r["id"], "key": r["path"], "detail": r["detail"], "ts": r["updated"]} for r in rows]}


# ------------------------------------------------------------------ queue & control
def _present_item(r: dict) -> dict:
    return {**r, "adult": bool(r["adult"]), "dry": bool(r["dry"]), "inbox_name": _short(Path(r["inbox"] or "/")),
            "thumb": f"/api/thumb?path={quote(r['path'])}"}


@router.get("/queue")
def queue_list(status: str = "", q: str = "", limit: int = 100, offset: int = 0):
    sts = [x for x in status.split(",") if x] or ["settling", "found", "queued", "processing", "failed", "review",
                                                   "held", "done", "gone"]
    total, rows = db.items(sts, q=q, limit=min(limit, 500), offset=offset)
    return {"total": total, "counts": db.item_counts(), "auto": queue.auto(), "paused": queue.paused(),
            "now": queue.NOW["item"], "progress": progress.snapshot(), "items": [_present_item(r) for r in rows]}


@router.get("/progress")
def progress_now():
    return progress.snapshot()


@router.get("/queue/{iid}")
def queue_item(iid: int):
    r = db.item(iid)
    if not r:
        raise HTTPException(404)
    return {**_present_item(r), "actions": [present(a) for a in db.actions_for_item(iid)]}


@router.post("/queue/bulk")
async def queue_bulk(request: Request):
    body = await request.json()
    ok, failed = [], []
    for iid in body.get("ids", [])[:5000]:
        try:
            queue.act(int(iid), body.get("action", ""))
            ok.append(iid)
        except (KeyError, ValueError) as e:
            failed.append({"id": iid, "error": str(e)})
    if ok and body.get("action") in ("process", "release"):
        WAKE()
    return {"ok": ok, "failed": failed}


@router.post("/queue/{iid}/{action}")
def queue_action(iid: int, action: str):
    try:
        r = queue.act(iid, action)
    except KeyError:
        raise HTTPException(404) from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    if action in ("process", "release"):
        WAKE()
    return _present_item(r)


# ------------------------------------------------------------------ settings (one file per plugin)
def _mounts() -> list[dict]:
    """What the container can see: set by docker-compose volumes, so shown here read-only."""
    out = []
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            f = line.split()
            root, point = f[3], f[4]
            if point.startswith(("/data", "/config")) or point in ("/media",):
                out.append({"container": point, "host": root})
    except OSError:
        pass
    return sorted(out, key=lambda m: m["container"])


@router.get("/plugins")
def plugins_settings():
    return {"units": settings.overview(plugins.registry()), "mounts": _mounts(),
            "config_dir": str(Path(config.PLUGIN_DIR).parent)}


@router.post("/plugins/{name}")
async def plugins_save(name: str, request: Request):
    u = settings.unit(plugins.registry(), name)
    if not u:
        raise HTTPException(404)
    body = await request.json()
    try:
        out = settings.save(name, u["label"], u["schema"], body.get("values") or {}, u["module"], u["description"])
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e
    WAKE()
    return out


def _probe(url: str, **kw) -> dict:
    import requests
    try:
        r = requests.get(url, timeout=10, **kw)
        return {"ok": r.status_code < 400, "status": r.status_code, "detail": r.text[:200] if r.status_code >= 400 else ""}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": str(e)[:300]}


@router.post("/plugins/{name}/test")
def plugins_test(name: str):
    """Check the connections a settings page depends on."""
    import requests
    checks: dict[str, dict] = {}
    if name == "ai":
        t = llm.test()
        checks["AI endpoint"] = {"ok": t["ok"], "detail": t.get("error") or
                                 f"replied in {t.get('reply_ms', 0)} ms; models: {', '.join(t['models'][:12]) or 'not listed'}"}
        if config.STT_BASE_URL:
            checks["Speech-to-text"] = _probe(f"{config.STT_BASE_URL}/models")
    elif name == "adult":
        if config.ADULT_LLM_BASE_URL:
            t = llm.test(config.ADULT_LLM_BASE_URL, config.ADULT_LLM_API_KEY or None, config.ADULT_LLM_MODEL or None)
            checks["Adult endpoint"] = {"ok": t["ok"], "detail": t.get("error") or f"replied in {t.get('reply_ms')} ms"}
        else:
            checks["Adult endpoint"] = {"ok": True, "detail": "uses the AI provider (test it there)"}
        if config.STASH_URL:
            checks["Stash"] = _stash_check()
    elif name == "integrations":
        if config.STASH_URL:
            checks["Stash"] = _stash_check()
        for key, label in (("jellyfin", "Jellyfin link"), ("stash", "Stash link"), ("abs", "Audiobookshelf link"),
                           ("paperless", "Paperless link")):
            url = app_urls().get(key)
            if url:
                c = _probe(url)
                c["detail"] = c["detail"] or "reachable from the NAS (your browser may use a different address)"
                checks[label] = c
    elif name == "video":
        if config.TMDB_API_KEY:
            checks["TMDB"] = _probe("https://api.themoviedb.org/3/configuration",
                                    params={"api_key": config.TMDB_API_KEY})
        else:
            checks["TMDB"] = {"ok": False, "detail": "no API key set"}
    elif name == "music":
        checks["MusicBrainz"] = _probe("https://musicbrainz.org/ws/2/release/?query=test&limit=1&fmt=json",
                                       headers={"User-Agent": config.USER_AGENT})
        if config.DISCOGS_TOKEN:
            checks["Discogs"] = _probe("https://api.discogs.com/oauth/identity",
                                       headers={"Authorization": f"Discogs token={config.DISCOGS_TOKEN}",
                                                "User-Agent": config.USER_AGENT})
        if config.ACOUSTID_API_KEY:
            try:
                r = requests.get("https://api.acoustid.org/v2/lookup", timeout=10,
                                 params={"client": config.ACOUSTID_API_KEY, "trackid": "00000000-0000-0000-0000-000000000000"})
                bad = "invalid API key" in r.text
                checks["AcoustID"] = {"ok": not bad, "detail": "invalid API key" if bad else "key accepted"}
            except Exception as e:  # noqa: BLE001
                checks["AcoustID"] = {"ok": False, "detail": str(e)[:200]}
    else:
        return {"checks": {}}
    return {"checks": checks}


def _stash_check() -> dict:
    import requests
    try:
        r = requests.post(f"{config.STASH_URL}/graphql", json={"query": "{ systemStatus { status } }"},
                          headers={"ApiKey": config.STASH_API_KEY} if config.STASH_API_KEY else {}, timeout=10)
        if r.status_code == 401:
            return {"ok": False, "detail": "Stash refused the API key"}
        st = (r.json().get("data") or {}).get("systemStatus", {}).get("status")
        return {"ok": r.ok and bool(st), "detail": f"status: {st}" if st else r.text[:200]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": str(e)[:300]}


@router.post("/restart")
def restart():
    """Exit; Docker's restart policy starts the container again with the saved settings."""
    import os
    import threading
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return {"ok": True}


# ------------------------------------------------------------------ AI usage
@router.get("/ai/usage")
def ai_usage(days: int = 30):
    import time as _t
    now = _t.time()
    return {"today": db.llm_stats(now - (now % 86400)), "week": db.llm_stats(now - 7 * 86400),
            "period": db.llm_stats(now - days * 86400), "days": days,
            "endpoint": config.LLM_BASE_URL, "model": config.LLM_MODEL,
            "prices": {"in": config.LLM_PRICE_IN, "out": config.LLM_PRICE_OUT}}


@router.get("/ai/calls")
def ai_calls(plugin: str = "", ok: str = "", q: str = "", limit: int = 100, offset: int = 0):
    total, rows = db.llm_calls(plugin, ok, q, min(limit, 500), offset)
    return {"total": total, "items": rows}


@router.get("/ai/calls/{cid}")
def ai_call(cid: int):
    r = db.llm_call(cid)
    if not r:
        raise HTTPException(404)
    if r.get("item_id"):
        it = db.item(r["item_id"])
        r["item"] = {"id": it["id"], "name": it["name"], "path": it["path"]} if it else None
    return r


@router.post("/ignored/remove")
async def ignored_remove(request: Request):
    path = (await request.json()).get("path", "")
    queue.set_ignored([p for p in queue.ignored() if p != path])
    WAKE()
    return {"ignored": queue.ignored()}


@router.post("/clear-dry-run")
def clear_dry_run():
    n = db.clear_dry_run()
    WAKE()
    return {"removed": n}


@router.get("/control")
def control_get():
    return {"auto": queue.auto(), "paused": queue.paused()}


@router.post("/control")
async def control_set(request: Request):
    body = await request.json()
    queue.set_controls(auto_on=body.get("auto"), pause=body.get("paused"))
    if body.get("auto") or body.get("paused") is False:
        WAKE()
    return {"auto": queue.auto(), "paused": queue.paused()}
