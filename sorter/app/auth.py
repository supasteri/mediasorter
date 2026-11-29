"""Built-in authentication for the web UI and API.

AUTH_MODE=builtin (default)
    One admin account. Password from ADMIN_PASSWORD, or generated on first start and printed once to
    the container log. Stored scrypt-hashed in /config/auth.json. Signed, HttpOnly, SameSite=Strict
    session cookie; state-changing requests also need an X-CSRF-Token header. API clients can use
    `Authorization: Bearer <API_TOKEN>` instead (set API_TOKEN to enable).
AUTH_MODE=none
    No auth - only behind a reverse proxy that authenticates (Authelia, Authentik, QNAP portal...).

Change the password:  docker exec -it <container> python3 -m app.auth set-password
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import json
import logging
import secrets
import sys
import threading
import time
from pathlib import Path

from . import config

log = logging.getLogger("sorter.auth")
COOKIE = "ms_session"
SESSION_TTL = int(config.env("SESSION_HOURS", "168")) * 3600
PUBLIC = ("/login", "/healthz")
_fail: dict[str, list[float]] = {}
_fail_lock = threading.Lock()
MAX_FAILS, FAIL_WINDOW = 5, 300


def _auth_file() -> Path:
    return config.DB_PATH.parent / "auth.json"


def mode() -> str:
    return config.env("AUTH_MODE", "builtin").lower()


def _hash(pw: str, salt: bytes | None = None) -> dict:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(h).decode()}


def _load() -> dict:
    f = _auth_file()
    return json.loads(f.read_text()) if f.exists() else {}


def _save(d: dict):
    f = _auth_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    tmp.chmod(0o600)
    tmp.replace(f)


def set_password(user: str, pw: str):
    d = _load()
    d.update(user=user, secret=d.get("secret") or secrets.token_hex(32), **_hash(pw))
    d["generation"] = d.get("generation", 0) + 1          # invalidates existing sessions
    _save(d)


def init():
    """Called at startup. Ensures an account + signing secret exist."""
    if mode() == "none":
        log.warning("AUTH_MODE=none - the UI is open to anyone who can reach it")
        return
    user = config.env("ADMIN_USER", "admin")
    env_pw = config.env("ADMIN_PASSWORD", "")
    d = _load()
    if env_pw and not verify_password(user, env_pw, d):
        set_password(user, env_pw)
        log.info("admin password set from ADMIN_PASSWORD")
    elif not d.get("hash"):
        pw = secrets.token_urlsafe(12)
        set_password(user, pw)
        log.warning("=" * 60)
        log.warning("first start: login user=%s password=%s", user, pw)
        log.warning("change it: docker exec -it <container> python3 -m app.auth set-password")
        log.warning("=" * 60)


def verify_password(user: str, pw: str, d: dict | None = None) -> bool:
    d = d if d is not None else _load()
    if not d.get("hash") or not hmac.compare_digest(user, d.get("user", "")):
        return False
    expect = _hash(pw, base64.b64decode(d["salt"]))["hash"]
    return hmac.compare_digest(expect, d["hash"])


# ------------------------------------------------------------------ sessions
def _sign(msg: str, d: dict) -> str:
    return hmac.new(bytes.fromhex(d["secret"]), msg.encode(), hashlib.sha256).hexdigest()


def make_session(user: str) -> str:
    d = _load()
    body = f"{user}|{int(time.time()) + SESSION_TTL}|{d.get('generation', 0)}"
    return base64.urlsafe_b64encode(f"{body}|{_sign(body, d)}".encode()).decode()


def check_session(token: str | None) -> str | None:
    if not token:
        return None
    try:
        user, exp, gen, sig = base64.urlsafe_b64decode(token.encode()).decode().split("|")
    except Exception:  # noqa: BLE001
        return None
    d = _load()
    if not d.get("secret") or not hmac.compare_digest(sig, _sign(f"{user}|{exp}|{gen}", d)):
        return None
    if int(exp) < time.time() or int(gen) != d.get("generation", 0) or user != d.get("user"):
        return None
    return user


def csrf_token(session: str) -> str:
    return _sign("csrf|" + session, _load())[:32]


def check_bearer(header: str | None) -> bool:
    tok = config.env("API_TOKEN", "")
    if not tok or not header or not header.lower().startswith("bearer "):
        return False
    return hmac.compare_digest(header[7:].strip(), tok)


# ------------------------------------------------------------------ brute force
def throttled(ip: str) -> bool:
    now = time.time()
    with _fail_lock:
        hits = [t for t in _fail.get(ip, []) if now - t < FAIL_WINDOW]
        _fail[ip] = hits
        return len(hits) >= MAX_FAILS


def record_fail(ip: str):
    with _fail_lock:
        _fail.setdefault(ip, []).append(time.time())


def clear_fails(ip: str):
    with _fail_lock:
        _fail.pop(ip, None)


# ------------------------------------------------------------------ CLI
def _cli():
    if len(sys.argv) < 2 or sys.argv[1] != "set-password":
        print("usage: python3 -m app.auth set-password [user]")
        sys.exit(2)
    user = sys.argv[2] if len(sys.argv) > 2 else config.env("ADMIN_USER", "admin")
    pw = getpass.getpass("new password: ")
    if len(pw) < 8 or pw != getpass.getpass("repeat: "):
        print("passwords differ or shorter than 8 characters")
        sys.exit(1)
    set_password(user, pw)
    print(f"password updated for {user}; existing sessions signed out")


if __name__ == "__main__":
    _cli()
