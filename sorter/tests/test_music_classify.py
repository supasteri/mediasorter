import json

import pytest

from . import fixtures as fx


@pytest.fixture()
def ai(monkeypatch):
    from app import llm
    seen = []

    def fake(system, user, **kw):
        seen.append(user)
        ev = user.split("Evidence:\n", 1)[1]
        if "notis_Agalmata" in ev:
            return {"category": "greek", "kind": "music", "artist": "Notis Sfakianakis", "title": "Agalmata",
                    "language": "Greek", "confidence": 0.9, "reason": "Greeklish name of a Notis Sfakianakis song"}
        if "sermon" in ev:
            return {"category": "Spoken Word", "kind": "speech", "confidence": 0.8, "reason": "a talk"}
        return {"category": "Banana", "confidence": 0.9}
    monkeypatch.setattr(llm, "chat_json", fake)
    return seen


def test_folder_is_only_a_hint(env, ai, tmp_path):
    from app.plugins import music_classify as mc
    f = fx.wav(tmp_path / "Ringtones" / "notis_Agalmata3.wav")
    r = mc.classify([f], tmp_path, "Ringtones")
    assert r["category"] == "Greek" and r["source"] == "ai" and "Sfakianakis" in r["reason"]
    assert '"folder_hint": "Ringtones"' in ai[0] and "Ringtones" in ai[0]


def test_unknown_ai_answer_falls_back_to_rules_then_folder(env, ai, tmp_path, monkeypatch):
    from app.plugins import music_classify as mc
    f = fx.wav(tmp_path / "x" / "clip.wav")                     # a 1-second clip
    assert mc.classify([f], tmp_path, "Whatever")["category"] == "Ringtones"   # rule: everything <= 40 s
    monkeypatch.setattr(mc, "_rules", lambda ev, cats: (None, ""))
    assert mc.classify([f], tmp_path, "Soundtracks")["category"] == "Soundtracks"
    assert mc.classify([f], tmp_path, "Soundtracks")["source"] == "folder"


def test_greek_script_rule_without_ai(env, tmp_path, monkeypatch):
    from app import llm
    from app.plugins import music_classify as mc
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    f = fx.wav(tmp_path / "Αγάλματα.wav")
    assert mc.classify([f], tmp_path, "English")["category"] == "Greek"


def test_mixed_folder_split_by_content(env, ai, tmp_path, monkeypatch):
    from app import config
    from app.plugins.base import Context, Unit
    from app.plugins.music import MusicPlugin
    inbox = tmp_path / "Music"
    fx.wav(inbox / "Ringtones" / "notis_Agalmata3.wav")
    fx.wav(inbox / "Ringtones" / "parish sermon 2019.wav")
    monkeypatch.setitem(config.INBOX_FLAGS, inbox, {"categories"})
    monkeypatch.setattr(config, "DRY_RUN", False)
    MusicPlugin().handle(Unit(inbox / "Ringtones", inbox, False), Context())
    st = config.STAGING / "beets" / "_categories"
    assert (st / "Greek" / "notis_Agalmata3.wav").exists()
    assert (st / "Spoken Word" / "parish sermon 2019.wav").exists()
    from app import db
    m = json.loads([a for a in db.recent() if a["dst"].endswith("notis_Agalmata3.wav")][0]["meta"])
    assert m["classified_by"] == "ai" and m["category"] == "Greek"


def test_undo_follows_the_chain(env, monkeypatch):
    from app import db, fsops
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    src = env.inbox / "a.wav"; src.write_bytes(b"x")
    staged = fsops.place(src, env.cfg.STAGING / "beets" / "a.wav", "music_staged", mode="move")
    fsops.place(staged, env.cfg.REVIEW / "music" / "a.wav", "music_review", mode="move")
    first = [a for a in db.recent() if a["kind"] == "music_staged"][0]
    assert fsops.undo(first) == "undone" and src.exists()
    assert all(a["undone"] for a in db.recent())
