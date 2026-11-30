import pytest
from fastapi.testclient import TestClient

from .conftest import old


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "none")
    from app import main
    return TestClient(main.app)


def test_roots_and_listing_with_sorter_marks(env, client, monkeypatch):
    from app import fsops
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    src = env.inbox / "Some Doc.txt"
    src.write_text("hello")
    dst = fsops.place(src, env.cfg.REVIEW / "manual" / "Some Doc.txt", "test_kind", mode="copy")
    (env.inbox / "sub").mkdir()
    roots = client.get("/api/folders").json()["roots"]
    assert {"Inboxes", "Library"} <= {r["section"] for r in roots}
    # inbox side: where it went
    r = client.get("/api/folders/list", params={"path": str(env.inbox)}).json()
    names = {e["name"]: e for e in r["entries"]}
    assert names["sub"]["dir"] and "went" not in names["sub"]
    assert names["Some Doc.txt"]["went"]["dst"] == str(dst)
    assert r["crumbs"][0]["path"] == str(env.inbox)
    # destination side: filed here, and counted on the parent folder
    r = client.get("/api/folders/list", params={"path": str(dst.parent)}).json()
    assert r["entries"][0]["filed"]["src"] == str(src)
    up = client.get("/api/folders/list", params={"path": str(dst.parent.parent)}).json()
    assert {e["name"]: e for e in up["entries"]}["manual"]["filed_inside"] == 1
    a = client.get(f"/api/activity/{r['entries'][0]['filed']['id']}").json()
    assert a["dst"] == str(dst)


def test_listing_refuses_paths_outside_roots(env, client):
    assert client.get("/api/folders/list", params={"path": "/etc"}).status_code == 403
    assert client.get("/api/folders/list", params={"path": str(env.inbox) + "/../../.."}).status_code == 403
    assert client.get("/api/folders/list", params={"path": "relative"}).status_code == 403


def test_underscores_in_paths_are_not_wildcards(env, client, monkeypatch):
    from app import fsops
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    a = env.inbox / "a.txt"; a.write_text("1")
    fsops.place(a, env.cfg.REVIEW / "x_y" / "a.txt", "k", mode="copy")
    b = env.inbox / "b.txt"; b.write_text("2")
    fsops.place(b, env.cfg.REVIEW / "xay" / "b.txt", "k", mode="copy")
    r = client.get("/api/folders/list", params={"path": str(env.cfg.REVIEW / "x_y")}).json()
    assert [e["name"] for e in r["entries"] if e.get("filed")] == ["a.txt"]


def test_went_follows_chain_to_final_place(env, client, monkeypatch):
    from app import fsops
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    src = env.inbox / "song.mp3"; src.write_bytes(b"x")
    staged = fsops.place(src, env.cfg.STAGING / "beets" / "song.mp3", "music_staged", mode="copy")
    final = fsops.place(staged, env.cfg.REVIEW / "music" / "song.mp3", "music_review", mode="move")
    r = client.get("/api/folders/list", params={"path": str(env.inbox)}).json()
    w = {e["name"]: e for e in r["entries"]}["song.mp3"]["went"]
    assert w["dst"] == str(final) and w["kind"] == "music_review" and not w["staged"]


def test_deep_search(env, client, monkeypatch):
    root = env.inbox / "Music" / "Greek" / "Notis" / "1997 - Album"
    root.mkdir(parents=True)
    (root / "04 - Notis Sfakianakis - Agalmata (1997).mp3").write_bytes(b"x")
    (env.inbox / "Music" / "other.mp3").write_bytes(b"x")
    r = client.get("/api/folders/list", params={"path": str(env.inbox / "Music"), "q": "notis agalmata",
                                                  "deep": 1}).json()
    assert r["deep"] and [e["name"] for e in r["entries"]] == ["04 - Notis Sfakianakis - Agalmata (1997).mp3"]
    assert r["entries"][0]["rel"] == "Greek/Notis/1997 - Album"
