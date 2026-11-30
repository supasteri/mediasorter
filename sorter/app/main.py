import html
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import hmac
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, db, llm, plugins, progress, queue, ui_api
from .fsops import CURRENT_MODE, broken_link, clean, newest_mtime, place, undo, unit_key
from .plugins import Context, Unit

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sorter")
_scan_lock = threading.Lock()
_wake = threading.Event()

def ensure_layout():
    for d in config.LAYOUT:
        if d.startswith("inbox/"):
            continue
        p = config.STAGING / d.split("/", 1)[1] if d.startswith("staging/") else config.resolve(config.DATA / d)
        p.mkdir(parents=True, exist_ok=True)
    for d in config.INBOXES_AUTO + config.INBOXES_ADULT:
        d.mkdir(parents=True, exist_ok=True)
    Path(config.IGIR_DATS).mkdir(parents=True, exist_ok=True)
    beets_cfg = config.DB_PATH.parent / "beets" / "config.yaml"
    if not beets_cfg.exists():                       # first run: seed default beets config
        beets_cfg.parent.mkdir(parents=True, exist_ok=True)
        beets_cfg.write_text((Path(__file__).parent.parent / "defaults" / "beets.yaml").read_text())
    paths = Path(config.env("PATHS_FILE", "/config/paths.json"))
    if not paths.exists():                           # first run: seed an editable per-type location file
        paths.parent.mkdir(parents=True, exist_ok=True)
        paths.write_text((Path(__file__).parent.parent / "defaults" / "paths.json").read_text())
    tax = Path(config.ADULT_TAXONOMY)
    if not tax.exists():                             # first run: seed editable adult label list
        tax.parent.mkdir(parents=True, exist_ok=True)
        tax.write_text((Path(__file__).parent.parent / "defaults" / "adult_taxonomy.json").read_text())


# ---------------------------------------------------------------- routing
CTX = Context()


def process(unit_path: Path, inbox: Path, adult: bool):
    unit = Unit(unit_path, inbox, adult)
    plugin, score = plugins.route(unit)
    if plugin is None:
        CTX.to_review(unit_path, "unclaimed")
        return
    if not plugin.enabled():
        place(unit_path, config.REVIEW / f"{plugin.module}_disabled" / clean(unit_path.name),
              "module_disabled", {"plugin": plugin.name, "kind": unit.kind})
        return
    log.info("%s -> %s (%.2f)", unit.rel, plugin.name, score)
    progress.step(f"Identifying ({plugin.name})")
    tok = llm.CURRENT_PLUGIN.set(plugin.name)
    try:
        plugin.handle(unit, CTX)
    finally:
        llm.CURRENT_PLUGIN.reset(tok)


def run_batches():
    try:
        for p in plugins.registry():
            if p.enabled():
                progress.batch(f"Finishing up: {p.name}")
                try:
                    tok = llm.CURRENT_PLUGIN.set(p.name)
                    try:
                        p.batch(CTX)
                    finally:
                        llm.CURRENT_PLUGIN.reset(tok)
                except Exception:  # noqa: BLE001
                    log.exception("batch %s failed", p.name)
    finally:
        progress.batch(None)


def _staging_pending() -> bool:
    """Anything waiting in staging for a batch tool (beets, igir, ...)."""
    root = config.STAGING
    if not root.is_dir():
        return False
    for sub in root.iterdir():
        if sub.is_dir() and not sub.name.startswith("."):
            for _ in (x for x in sub.rglob("*") if x.is_file() and not x.name.startswith(".")):
                return True
    return False


def scan_once():
    """One cycle: find what's in the inboxes, process what's queued, then run batch tools."""
    if not _scan_lock.acquire(blocking=False):
        return
    ui_api.STATE["scanning"] = True
    try:
        queue.discover()
        did = queue.work(process)
        # also when nothing new was processed: staged work left over from a restart or an earlier failure
        if did or (_staging_pending() and not queue.paused()):
            run_batches()
    finally:
        ui_api.STATE.update(scanning=False, last_scan=time.time())
        _scan_lock.release()


def wake():
    _wake.set()


def _loop():
    db.init()
    try:
        db.purge_llm(config.LLM_LOG_DAYS)
    except Exception:  # noqa: BLE001
        pass
    ensure_layout()
    plugins.load()
    log.info("modules=%s mode=%s dry_run=%s llm=%s", sorted(config.MODULES), config.MODE,
             config.DRY_RUN, config.LLM_BASE_URL)
    while True:
        try:
            scan_once()
        except Exception:  # noqa: BLE001
            log.exception("scan loop")
        _wake.wait(config.SCAN_INTERVAL)
        _wake.clear()


@asynccontextmanager
async def _lifespan(_app):
    auth.init()
    threading.Thread(target=_loop, daemon=True).start()
    yield


app = FastAPI(title="mediasorter", lifespan=_lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ---------------------------------------------------------------- auth
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


@app.middleware("http")
async def _auth_mw(request: Request, call_next):
    if auth.mode() == "none" or request.url.path in auth.PUBLIC or request.url.path.startswith("/static/"):
        return await call_next(request)
    if auth.check_bearer(request.headers.get("authorization")):
        return await call_next(request)                 # API token: no cookie, no CSRF
    session = request.cookies.get(auth.COOKIE)
    user = auth.check_session(session)
    if not user:
        if request.method == "GET" and not request.url.path.startswith("/api/"):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, auth.csrf_token(session)):
            return JSONResponse({"detail": "csrf"}, status_code=403)
    request.state.user = user
    request.state.csrf = auth.csrf_token(session)
    return await call_next(request)


STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(ui_api.router)


@app.get("/login", response_class=HTMLResponse)
def login_page(error: str = ""):
    msg = {"bad": "That user name and password don't match.",
           "slow": "Too many attempts. Try again in 5 minutes."}.get(error, "")
    page = (STATIC / "login.html").read_text()
    return page.replace("{{ERROR}}", html.escape(msg)).replace("{{ERRCLASS}}", "show" if msg else "")


@app.post("/login")
async def login(request: Request):
    ip = _client_ip(request)
    if auth.throttled(ip):
        return RedirectResponse("/login?error=slow", status_code=303)
    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    user, pw = (form.get("user") or [""])[0], (form.get("password") or [""])[0]
    if not auth.verify_password(user, pw):
        auth.record_fail(ip)
        log.warning("failed login for %r from %s", user, ip)
        return RedirectResponse("/login?error=bad", status_code=303)
    auth.clear_fails(ip)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(auth.COOKIE, auth.make_session(user), max_age=auth.SESSION_TTL, httponly=True,
                 samesite="strict", secure=request.url.scheme == "https" or config.flag("COOKIE_SECURE"))
    return r


@app.post("/logout")
def logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE)
    return r


# ---------------------------------------------------------------- UI / API
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    page = (STATIC / "index.html").read_text()
    return page.replace("{{CSRF}}", getattr(request.state, "csrf", "")).replace(
        "{{AUTH}}", "on" if auth.mode() != "none" else "off")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def api_status():
    return {"modules": sorted(config.MODULES), "dry_run": config.DRY_RUN, "mode": config.MODE,
            "inboxes": {"auto": [str(p) for p in config.INBOXES_AUTO],
                        "adult": [str(p) for p in config.INBOXES_ADULT]},
            "paths": {k: str(config.resolve(config.LIB / k)) for k in config.LIBRARY_KEYS}}


@app.get("/api/plugins")
def api_plugins():
    return [{"name": p.name, "module": p.module, "priority": p.priority, "enabled": p.enabled()}
            for p in plugins.registry()]


@app.post("/scan")
def scan():
    _wake.set()
    return {"ok": True}


ui_api.WAKE = wake


@app.post("/undo/{aid}")
def undo_action(aid: int):
    a = db.get_action(aid)
    if not a:
        raise HTTPException(404)
    try:
        result = undo(a)
    except FileNotFoundError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True, "result": result}


@app.get("/api/actions")
def api_actions(limit: int = 300):
    return db.recent(min(limit, 5000))


@app.post("/api/retry-errors")
def retry_errors():
    for it in db.items("failed", limit=10000)[1]:
        try:
            queue.act(it["id"], "process")
        except ValueError:
            pass
    _wake.set()
    return {"ok": True}
