import yaml
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "none")
    from app import main
    return TestClient(main.app)


def test_files_created_with_comments_and_compose_values(env, monkeypatch, tmp_path):
    from app import config, plugins, settings
    monkeypatch.setenv("MUSIC_MATCH_MIN", "75")
    monkeypatch.setitem(config.LIBRARY_PATHS, "music", "/data/public/Multimedia (Cleaned)/Music")
    settings.file_for("music").unlink(missing_ok=True)          # as on a first start
    plugins.load()
    f = settings.file_for("music")
    text = f.read_text()
    assert "# How good (%) a MusicBrainz match must be" in text and "match_min: 75.0" in text
    assert 'destination_music: "/data/public/Multimedia (Cleaned)/Music"' in text
    assert "# track_name:" in text                                         # untouched defaults stay commented
    assert yaml.safe_load(text)["match_min"] == 75.0
    assert settings.file_for("ai").name == "ai.yaml" and settings.file_for("ai").exists()


def test_save_keeps_comments_applies_live_and_reset(env, monkeypatch):
    from app import config, plugins, settings
    plugins.load()
    u = settings.unit(plugins.registry(), "music")
    out = settings.save("music", u["label"], u["schema"], {"match_min": 70, "sources": "deezer, discogs"}, "music")
    assert config.MUSIC_MATCH_MIN == 70.0 and config.MUSIC_SOURCES == ["deezer", "discogs"]
    text = settings.file_for("music").read_text()
    assert "match_min: 70.0" in text and "# How good (%)" in text
    assert {r["key"]: r["source"] for r in out["settings"]}["match_min"] == "file"
    before = settings._ORIGINAL["MUSIC_MATCH_MIN"]
    settings.save("music", u["label"], u["schema"], {"match_min": None}, "music")
    assert config.MUSIC_MATCH_MIN == before and "# match_min: 70.0" in settings.file_for("music").read_text()
    with pytest.raises(ValueError):
        settings.save("music", u["label"], u["schema"], {"categories": "sometimes"}, "music")


def test_enable_disable_plugin_and_destination(env):
    from app import config, plugins, settings
    plugins.load()
    u = settings.unit(plugins.registry(), "comics")
    settings.save("comics", u["label"], u["schema"], {"enabled": False, "destination_comics": "/x/Comics"}, "comics")
    assert "comics" not in config.MODULES and config.LIBRARY_PATHS["comics"] == "/x/Comics"
    settings.save("comics", u["label"], u["schema"], {"enabled": None}, "comics")
    assert "comics" in config.MODULES


def test_inboxes_from_settings(env, tmp_path):
    from app import config, plugins, settings
    plugins.load()
    u = settings.unit(plugins.registry(), "general")
    box = tmp_path / "newbox"
    settings.save("general", u["label"], u["schema"], {"inboxes": [f"{box}=move:split"]})
    assert config.INBOXES_AUTO == [box] and config.INBOX_FLAGS[box] == {"split"}
    out = settings.save("general", u["label"], u["schema"], {"data_root": "/elsewhere"})
    assert out["restart_required"] == ["data_root"]


def test_secrets_masked_and_kept(env, client):
    from app import config
    r = client.post("/api/plugins/video", json={"values": {"tmdb_api_key": "s3cret"}}).json()
    row = {x["key"]: x for x in r["settings"]}["tmdb_api_key"]
    assert row["value"] != "s3cret" and config.TMDB_API_KEY == "s3cret"
    client.post("/api/plugins/video", json={"values": {"tmdb_api_key": row["value"], "tmdb_language": "el-GR"}})
    assert config.TMDB_API_KEY == "s3cret" and config.TMDB_LANGUAGE == "el-GR"
    units = client.get("/api/plugins").json()["units"]
    assert {"general", "ai", "integrations", "music", "adult", "video"} <= {u["name"] for u in units}
    assert client.post("/api/plugins/nope", json={"values": {}}).status_code == 404
    assert client.post("/api/plugins/music", json={"values": {"bogus": 1}}).status_code == 422


def test_llm_calls_are_logged(env, client, monkeypatch):
    import requests
    from app import config, llm

    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {"model": "swift", "usage": {"prompt_tokens": 1000, "completion_tokens": 50},
                    "choices": [{"message": {"content": '{"category": "Greek"}'}}]}
    monkeypatch.setattr(requests, "post", lambda *a, **k: R())
    monkeypatch.setattr(config, "LLM_PRICE_IN", 2.0)
    monkeypatch.setattr(config, "LLM_PRICE_OUT", 10.0)
    tok = llm.CURRENT_PLUGIN.set("music")
    assert llm.vision_json("sys", "what is it", [b"\xff\xd8jpeg"], purpose="music category") == {"category": "Greek"}
    llm.CURRENT_PLUGIN.reset(tok)

    def boom(*a, **k):
        raise requests.ConnectionError("endpoint down")
    monkeypatch.setattr(requests, "post", boom)
    with pytest.raises(requests.ConnectionError):
        llm.chat_json("sys", "hi", purpose="identify video")
    calls = client.get("/api/ai/calls").json()
    assert calls["total"] == 2
    bad, good = calls["items"]
    assert good["plugin"] == "music" and good["tokens_in"] == 1000 and good["images"] == 1
    assert abs(good["cost"] - (1000 / 1e6 * 2 + 50 / 1e6 * 10)) < 1e-9
    assert not bad["ok"] and "endpoint down" in bad["error"]
    one = client.get(f"/api/ai/calls/{good['id']}").json()
    assert "[image 1" in one["request"] and "base64" not in one["request"] and "Greek" in one["response"]
    u = client.get("/api/ai/usage").json()
    assert u["period"]["calls"] == 2 and u["period"]["errors"] == 1
    assert {p["name"] for p in u["period"]["by_plugin"]} == {"music", "system"}
