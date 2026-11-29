import html
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import hmac
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import auth, config, db, plugins
from .fsops import clean, newest_mtime, place, undo, unit_key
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
    plugin.handle(unit, CTX)


def run_batches():
    for p in plugins.registry():
        if p.enabled():
            try:
                p.batch(CTX)
            except Exception:  # noqa: BLE001
                log.exception("batch %s failed", p.name)


def scan_once():
    if not _scan_lock.acquire(blocking=False):
        return
    try:
        all_inboxes = [(i, False) for i in config.INBOXES_AUTO] + [(i, True) for i in config.INBOXES_ADULT]
        for inbox, adult in all_inboxes:
            inbox.mkdir(parents=True, exist_ok=True)
            # an inbox nested inside another (e.g. Downloads/Complete/Porn inside Downloads/Complete) belongs
            # only to itself: the parent must not pick it up as one of its items
            nested = {o.resolve() for o, _ in all_inboxes if o != inbox}
            for unit in sorted(inbox.iterdir()):
                if unit.name.startswith((".", "@", "#")):   # @Recycle, @eaDir, #recycle (QNAP/Synology)
                    continue
                if unit.resolve() in nested:
                    continue
                try:
                    if time.time() - newest_mtime(unit) < config.SETTLE_SECONDS:
                        continue                              # still being copied
                    key = unit_key(unit)
                    if db.is_seen(key):
                        continue
                    process(unit, inbox, adult)
                    db.mark_seen(key, "ok")
                except Exception as e:  # noqa: BLE001
                    log.exception("failed: %s", unit)
                    db.mark_seen(unit_key(unit) if unit.exists() else str(unit), "error", repr(e))
        run_batches()
    finally:
        _scan_lock.release()


def _loop():
    db.init()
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
    if auth.mode() == "none" or request.url.path in auth.PUBLIC:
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


_PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>mediasorter</title><style>
body{{font:13px system-ui;margin:1rem;max-width:1400px}}table{{border-collapse:collapse;width:100%}}
td{{border-bottom:1px solid #ddd;padding:4px;word-break:break-all;vertical-align:top}}
tr.u{{opacity:.4;text-decoration:line-through}}input,button{{font:inherit;padding:4px 8px}}
.err{{color:#a32d2d}}header{{display:flex;justify-content:space-between;align-items:center}}</style>
{body}"""


@app.get("/login", response_class=HTMLResponse)
def login_page(error: str = ""):
    msg = {"bad": "Wrong user or password.", "slow": "Too many attempts, wait 5 minutes."}.get(error, "")
    return _PAGE.format(body=f"""<h2>mediasorter</h2><form method=post action=/login style="max-width:280px">
<p><input name=user placeholder=user autocomplete=username required style="width:100%"></p>
<p><input name=password type=password placeholder=password autocomplete=current-password required
style="width:100%"></p><p><button>Sign in</button> <span class=err>{msg}</span></p></form>""")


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
    rows = []
    for a in db.recent():
        btn = "" if a["undone"] or a["dry"] else f'<button onclick="post(\'/undo/{a["id"]}\')">undo</button>'
        rows.append(
            f"<tr class='{'u' if a['undone'] else ''}'><td>{a['id']}</td>"
            f"<td>{time.strftime('%Y-%m-%d %H:%M', time.localtime(a['ts']))}</td>"
            f"<td>{html.escape(a['kind'])}{' (dry)' if a['dry'] else ''}</td>"
            f"<td>{html.escape(a['src'])}</td><td>{html.escape(a['dst'])}</td><td>{btn}</td></tr>")
    errs = "".join(f"<li>{html.escape(e['key'])}: {html.escape(e['detail'] or '')}</li>" for e in db.errors())
    status = (f"modules={html.escape(','.join(sorted(config.MODULES)))} · mode={config.MODE} · "
              f"dry_run={config.DRY_RUN} · llm={html.escape(config.LLM_BASE_URL)}")
    csrf = getattr(request.state, "csrf", "")
    signout = '<button onclick="post(\'/logout\')">Sign out</button>' if auth.mode() != "none" else ""
    return _PAGE.format(body=f"""<header><h2>mediasorter</h2><span>{signout}</span></header><p>{status}</p>
<p><button onclick="post('/scan')">Scan now</button> <button onclick="post('/api/retry-errors')">Retry errors</button></p>
<h3>Errors</h3><ul>{errs or '<li>none</li>'}</ul>
<h3>Actions</h3><table><tr><th>#</th><th>when</th><th>kind</th><th>from</th><th>to</th><th></th></tr>
{''.join(rows)}</table>
<script>
async function post(url){{
  const r = await fetch(url, {{method:'POST', headers:{{'X-CSRF-Token':'{csrf}'}}}});
  if (!r.ok) {{ const t = await r.text(); alert(r.status + ' ' + t); }}
  location.href = url === '/logout' ? '/login' : '/';
}}
</script>""")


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


@app.post("/undo/{aid}")
def undo_action(aid: int):
    a = db.get_action(aid)
    if not a:
        raise HTTPException(404)
    try:
        undo(a)
    except FileNotFoundError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}


@app.get("/api/actions")
def api_actions(limit: int = 300):
    return db.recent(min(limit, 5000))


@app.post("/api/retry-errors")
def retry_errors():
    for e in db.errors(10000):
        db.forget_seen(e["key"])
    _wake.set()
    return {"ok": True}
