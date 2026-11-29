import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setenv("ADMIN_USER", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "correct horse")
    monkeypatch.setenv("API_TOKEN", "tok123")
    from app import auth, main
    auth._fail.clear()
    auth.init()
    return TestClient(main.app, follow_redirects=False)


def _login(c, pw="correct horse"):
    return c.post("/login", content="user=admin&password=" + pw.replace(" ", "+"),
                  headers={"content-type": "application/x-www-form-urlencoded"})


def test_redirects_and_401(client):
    assert client.get("/").status_code == 303
    assert client.get("/api/actions").status_code == 401
    assert client.post("/scan").status_code == 401
    assert client.get("/healthz").status_code == 200


def test_login_csrf_and_actions(client):
    r = _login(client)
    assert r.status_code == 303 and r.headers["location"] == "/"
    page = client.get("/")
    assert page.status_code == 200
    token = re.search(r'<meta name="csrf" content="([0-9a-f]+)"', page.text).group(1)
    assert client.post("/scan").status_code == 403                       # no CSRF header
    assert client.post("/scan", headers={"X-CSRF-Token": "nope"}).status_code == 403
    assert client.post("/scan", headers={"X-CSRF-Token": token}).status_code == 200


def test_bad_password_and_throttle(client):
    for _ in range(5):
        assert "error=bad" in _login(client, "wrong").headers["location"]
    assert "error=slow" in _login(client).headers["location"]          # locked even with right pw


def test_bearer_token(client):
    assert client.get("/api/actions", headers={"Authorization": "Bearer tok123"}).status_code == 200
    assert client.get("/api/actions", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_password_change_revokes_sessions(client):
    from app import auth
    _login(client)
    assert client.get("/").status_code == 200
    auth.set_password("admin", "another pass")
    assert client.get("/").status_code == 303


def test_generated_password_on_first_start(env, monkeypatch, caplog):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    from app import auth
    auth.init()
    line = next(r.getMessage() for r in caplog.records if "first start" in r.getMessage())
    pw = line.split("password=")[1]
    assert auth.verify_password("admin", pw)
    assert (env.cfg.DB_PATH.parent / "auth.json").stat().st_mode & 0o077 == 0
