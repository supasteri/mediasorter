import pytest

from .conftest import old


def _drop(env, name="note.txt", text="hello"):
    p = env.inbox / name
    p.write_text(text)
    return old(p)


def _status(name):
    from app import db
    return {r["name"]: r["status"] for r in db.items(limit=1000)[1]}.get(name)


@pytest.fixture()
def manual(env):
    from app import queue
    queue.set_controls(auto_on=False)
    return queue


def test_auto_processes_by_default(env):
    _drop(env)
    env.scan()
    assert _status("note.txt") in ("done", "review")


def test_manual_mode_waits_then_process_action(env, manual):
    from app import db
    _drop(env)
    env.scan()
    assert _status("note.txt") == "found" and (env.inbox / "note.txt").exists()
    it = db.item_by_path(str(env.inbox / "note.txt"))
    manual.act(it["id"], "process")
    assert _status("note.txt") == "queued"
    env.scan()
    assert _status("note.txt") in ("done", "review")
    assert db.actions_for_item(it["id"])


def test_hold_blocks_even_in_auto(env):
    from app import db, queue
    queue.set_controls(auto_on=False)
    _drop(env)
    env.scan()
    it = db.item_by_path(str(env.inbox / "note.txt"))
    queue.act(it["id"], "hold")
    queue.set_controls(auto_on=True)                  # releasing found items must not touch held ones
    env.scan()
    assert _status("note.txt") == "held"
    queue.act(it["id"], "release")
    env.scan()
    assert _status("note.txt") in ("done", "review")


def test_turning_auto_on_queues_waiting(env, manual):
    _drop(env, "a.txt"); _drop(env, "b.txt")
    env.scan()
    assert _status("a.txt") == _status("b.txt") == "found"
    manual.set_controls(auto_on=True)
    assert _status("a.txt") == _status("b.txt") == "queued"


def test_pause_stops_work(env):
    from app import queue
    queue.set_controls(pause=True)
    _drop(env)
    env.scan()
    assert _status("note.txt") == "queued"
    queue.set_controls(pause=False)
    env.scan()
    assert _status("note.txt") in ("done", "review")


def test_failure_recorded_with_detail(env, monkeypatch):
    from app import main
    def boom(*a, **k):
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(main, "process", boom)
    _drop(env)
    env.scan()
    from app import db
    it = db.item_by_path(str(env.inbox / "note.txt"))
    assert it["status"] == "failed" and "disk on fire" in it["detail"]


def test_invalid_transitions(env, manual):
    from app import db
    _drop(env)
    env.scan()
    it = db.item_by_path(str(env.inbox / "note.txt"))
    with pytest.raises(ValueError):
        manual.act(it["id"], "release")
    with pytest.raises(ValueError):
        manual.act(it["id"], "dismiss")
    with pytest.raises(ValueError):
        manual.act(it["id"], "explode")


def test_vanished_item_is_gone(env, manual):
    p = _drop(env)
    env.scan()
    p.unlink()
    env.scan()
    assert _status("note.txt") == "gone"


def test_queue_api(env, monkeypatch, manual):
    monkeypatch.setenv("AUTH_MODE", "none")
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    _drop(env, "a.txt"); _drop(env, "b.txt")
    env.scan()
    r = c.get("/api/queue").json()
    assert r["total"] == 2 and r["auto"] is False and r["counts"]["found"] == 2
    assert r["items"][0]["thumb"].startswith("/api/thumb?path=")
    ids = [i["id"] for i in r["items"]]
    b = c.post("/api/queue/bulk", json={"ids": ids, "action": "hold"}).json()
    assert sorted(b["ok"]) == sorted(ids) and not b["failed"]
    b = c.post("/api/queue/bulk", json={"ids": ids, "action": "release"}).json()
    assert len(b["ok"]) == 2
    assert c.post(f"/api/queue/{ids[0]}/release").status_code == 409
    assert c.post(f"/api/queue/{ids[0]}/process").json()["status"] == "queued"
    assert c.post("/api/queue/999999/process").status_code == 404
    d = c.get(f"/api/queue/{ids[0]}").json()
    assert d["status"] == "queued" and d["actions"] == []
    assert c.post("/api/control", json={"paused": True}).json() == {"auto": False, "paused": True}
    s = c.get("/api/summary").json()
    assert s["paused"] is True and s["queue"]["queued"] == 1
    assert c.get("/api/queue?status=found").json()["total"] == 1


def test_clear_dry_run(env, monkeypatch):
    from app import db
    monkeypatch.setattr(env.cfg, "DRY_RUN", True)
    _drop(env)
    env.scan()
    assert db.recent() and all(a["dry"] for a in db.recent())
    assert db.clear_dry_run() >= 1
    assert db.recent() == [] and db.item_by_path(str(env.inbox / "note.txt")) is None
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    env.scan()                                              # picked up again, live
    assert _status("note.txt") in ("done", "review")


def _names():
    from app import db
    return {r["name"]: r["status"] for r in db.items(limit=1000)[1]}


def test_exclude_patterns(env, manual, monkeypatch):
    monkeypatch.setattr(env.cfg, "EXCLUDE", ["Downloads", "*.part", "*/skipme/*"])
    (env.inbox / "Downloads").mkdir()
    old(env.inbox / "Downloads")
    _drop(env, "movie.mkv.part"); _drop(env, "keep.txt")
    env.scan()
    n = _names()
    assert "keep.txt" in n and "Downloads" not in n and "movie.mkv.part" not in n


def test_ignore_permanently_and_undo(env, manual):
    from app import db, queue
    _drop(env, "junk.txt")
    env.scan()
    it = db.item_by_path(str(env.inbox / "junk.txt"))
    queue.act(it["id"], "ignore")
    env.scan()
    assert _names()["junk.txt"] == "dismissed" and str(env.inbox / "junk.txt") in queue.ignored()
    queue.set_ignored([])
    db.update_item(it["id"], key="")
    env.scan()
    assert _names()["junk.txt"] == "found"


def test_split_makes_each_inner_entry_an_item(env, manual, monkeypatch):
    big = env.inbox / "xvideos"
    for i in range(3):
        _drop(env, f"xvideos/clip{i}.txt") if (big.mkdir(exist_ok=True) or True) else None
    _drop(env, "loose.txt")
    old(big)
    env.scan()
    assert "xvideos" in _names()                                 # without split: one item
    monkeypatch.setitem(env.cfg.INBOX_FLAGS, env.inbox, {"split"})
    env.scan()
    n = _names()
    assert {"clip0.txt", "clip1.txt", "clip2.txt", "loose.txt"} <= set(n)
    assert n["xvideos"] == "dismissed"                           # the old whole-folder item is retired


def test_split_keeps_outputs_and_nested_inboxes_out(env, manual, monkeypatch, tmp_path):
    from app import config
    monkeypatch.setitem(env.cfg.INBOX_FLAGS, env.inbox, {"split"})
    lib_inside = env.inbox / "Video" / "Movies"
    lib_inside.mkdir(parents=True)
    monkeypatch.setitem(config.LIBRARY_PATHS, "movies", str(lib_inside))
    _drop(env, "Video/Some Clip.txt")
    old(env.inbox / "Video")
    env.scan()
    n = _names()
    assert "Some Clip.txt" in n and "Movies" not in n and "Video" not in n


def test_music_category_kept_under_split(env, tmp_path, monkeypatch):
    import importlib
    from app import config
    from app.plugins.base import Context, Unit
    from app.plugins.music import MusicPlugin
    from . import fixtures as fx
    inbox = tmp_path / "Music"
    fx.wav(inbox / "Greek" / "Album A" / "01.wav")
    monkeypatch.setitem(config.INBOX_FLAGS, inbox, {"categories", "split"})
    monkeypatch.setattr(__import__("app.config").config, "MUSIC_CATEGORY_SOURCE", "folder")      # this test is about the folder layout
    monkeypatch.setattr(config, "DRY_RUN", False)
    MusicPlugin().handle(Unit(inbox / "Greek" / "Album A", inbox, False), Context())
    assert (config.STAGING / "beets" / "_categories" / "Greek" / "Album A" / "01.wav").exists()


def test_leftover_staging_is_finished_without_new_items(env, monkeypatch):
    from app import main, plugins
    ran = []
    monkeypatch.setattr(main, "run_batches", lambda: ran.append(1))
    env.scan()
    assert not ran                                               # nothing staged, nothing processed
    (env.cfg.STAGING / "beets").mkdir(parents=True, exist_ok=True)
    (env.cfg.STAGING / "beets" / "left.mp3").write_bytes(b"x")  # e.g. the container restarted mid-batch
    env.scan()
    assert ran
