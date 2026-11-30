import json
import re

import pytest
from fastapi.testclient import TestClient

from .conftest import old
from . import fixtures as fx


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "none")
    from app import main
    return TestClient(main.app, follow_redirects=False)


def test_pages_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and '<meta name="csrf"' in r.text and "{{" not in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/fonts/schibsted-grotesk-latin-wght-normal.woff2").status_code == 200
    lp = client.get("/login?error=bad")
    assert "t match" in lp.text and "{{" not in lp.text


def test_summary_activity_thumb(env, client):
    from PIL import Image
    im = env.inbox / "IMG_20210714_093000.jpg"
    Image.new("RGB", (64, 48), (10, 120, 200)).save(im)
    old(im)
    old(fx.epub(env.inbox / "a.epub", series="Mistborn", index="1"))
    env.scan()
    s = client.get("/api/summary").json()
    assert s["today_total"] == 2 and {"photos", "books"} <= set(s["today"])
    assert s["inboxes"][0]["items"] == 0          # processed originals (hardlink) don't count as waiting
    assert s["ai"]["ok"] is False
    a = client.get("/api/activity?group=books").json()
    assert a["total"] == 1 and a["items"][0]["title"] == "The Final Empire"
    assert "Brandon Sanderson" in a["items"][0]["subtitle"]
    photo = client.get("/api/activity?group=photos").json()["items"][0]
    t = client.get(f"/api/thumb/{photo['id']}")
    assert t.status_code == 200 and t.headers["content-type"] == "image/jpeg"


def test_thumb_path_is_confined(client):
    assert client.get("/api/thumb", params={"path": "/etc/passwd"}).status_code == 403


def test_review_and_requeue(env, client):
    (env.inbox / "mystery.bin").write_bytes(b"\0" * 10)
    old(env.inbox / "mystery.bin")
    env.scan()
    items = client.get("/api/review").json()["items"]
    assert len(items) == 1 and items[0]["bucket"] == "unknown" and "recognised" in items[0]["reason"]
    r = client.post("/api/review/requeue", json={"path": items[0]["path"]})
    assert r.status_code == 200
    assert client.get("/api/review").json()["items"] == []
    bad = client.post("/api/review/requeue", json={"path": str(env.inbox)})
    assert bad.status_code == 400


def test_library_browser(env, client, monkeypatch):
    monkeypatch.setattr(__import__("app.config").config, "APP_URL_ABS", "http://nas:13378")
    old(fx.epub(env.inbox / "a.epub", series="Mistborn", index="1"))
    old(fx.mobi(env.inbox / "dune.mobi"))
    env.scan()
    client.post("/api/library/refresh")
    idx = {t["key"]: t for t in client.get("/api/library").json()["types"]}
    assert idx["ebooks"]["exists"] and idx["ebooks"]["app_linked"]
    lib = client.get("/api/library/ebooks").json()
    names = sorted(i["name"] for i in lib["items"])
    assert names == ["Dune", "Vol 01 - The Final Empire (2006)"]
    assert all(i["open"]["app"] == "Audiobookshelf" for i in lib["items"])
    assert client.get("/api/library/ebooks?q=dune").json()["total"] == 1
    assert client.get("/api/library/nope").status_code == 404


def test_static_is_public_but_api_is_not(env, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "builtin")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw-123456")
    from app import auth, main
    auth.init()
    c = TestClient(main.app, follow_redirects=False)
    assert c.get("/static/app.css").status_code == 200
    assert c.get("/api/summary").status_code == 401
    assert c.get("/").status_code == 303
