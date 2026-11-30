import shutil
import subprocess
from pathlib import Path

import pytest

from . import fixtures as fx


@pytest.fixture()
def chain(env, tmp_path, monkeypatch):
    """Staging with three tracks: one album beets matches, one track only singleton mode matches,
    one that only the AI can name, and one nothing can."""
    from app import config, llm
    monkeypatch.setattr(config, "BEETS_ENABLED", True)
    monkeypatch.setattr(config, "DRY_RUN", False)
    monkeypatch.setattr(config, "MUSIC_SOURCES", ["deezer", "discogs"])
    monkeypatch.setattr(config, "DISCOGS_TOKEN", "tok")
    st = config.STAGING / "beets"
    fx.wav(st / "Good Album" / "01.wav")
    fx.wav(st / "Loose" / "single.wav")
    fx.wav(st / "Loose" / "Curtis Mayfield - Superfly - ScrewLab - Screwed.wav")
    fx.wav(st / "Loose" / "zzz_unknown.wav")
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "beet":
            dest = Path(cmd[cmd.index("-d") + 1])
            for p in map(Path, cmd[cmd.index("import") + 3:]):
                if "-g" in cmd and p.name == "Good Album":
                    dest.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(p), dest / "Artist" / "2001 - Good Album") if (dest / "Artist").mkdir(
                        parents=True, exist_ok=True) is None else None
                if "-s" in cmd and (p / "single.wav").exists():
                    (dest / "Someone" / "Singles").mkdir(parents=True, exist_ok=True)
                    shutil.move(str(p / "single.wav"), dest / "Someone" / "Singles" / "Single.wav")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def fake_llm(system, user, **kw):
        if "Superfly" in user:
            return {"artist": "Curtis Mayfield", "title": "Superfly (ScrewLab Screwed)", "album": None,
                    "year": None, "confidence": 0.8}
        return {"artist": None, "title": None, "confidence": 0.1}

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(llm, "chat_json", fake_llm)
    return calls


def test_chain_albums_then_tracks_then_ai_then_review(env, chain):
    from app import config
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    MusicPlugin().batch(Context())
    music = config.resolve(config.LIB / "music")
    assert (music / "Artist" / "2001 - Good Album" / "01.wav").exists()
    assert (music / "Someone" / "Singles" / "Single.wav").exists()
    ai = music / "Curtis Mayfield" / "Singles" / "Curtis Mayfield - Superfly (ScrewLab Screwed).wav"
    assert ai.exists()
    assert (config.REVIEW / "music" / "Loose" / "zzz_unknown.wav").exists()
    assert not (config.STAGING / "beets" / "Loose").exists()
    beets = [c for c in chain if c[0] == "beet"]
    assert "-g" in beets[0] and "-s" in beets[1]
    plugins = beets[0][beets[0].index("-p") + 1].split(",")
    assert {"musicbrainz", "chroma", "deezer", "discogs"} <= set(plugins)
    assert "-c" in beets[0] and "tok" in Path(beets[0][beets[0].index("-c") + 1]).read_text()
    from app import db
    a = [x for x in db.recent() if x["kind"] == "music_unverified"][0]
    assert '"source": "ai"' in a["meta"]


def test_discogs_skipped_without_token(env, chain, monkeypatch):
    from app import config
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    monkeypatch.setattr(config, "DISCOGS_TOKEN", "")
    MusicPlugin().batch(Context())
    beets = [c for c in chain if c[0] == "beet"]
    assert "discogs" not in beets[0][beets[0].index("-p") + 1]
    assert "discogs" not in Path(beets[0][beets[0].index("-c") + 1]).read_text()


def test_ai_and_singletons_can_be_turned_off(env, chain, monkeypatch):
    from app import config
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    monkeypatch.setattr(config, "MUSIC_SINGLETONS", False)
    monkeypatch.setattr(config, "MUSIC_AI_FALLBACK", False)
    MusicPlugin().batch(Context())
    assert not any("-s" in c for c in chain if c[0] == "beet")
    assert (config.REVIEW / "music" / "Loose" / "Curtis Mayfield - Superfly - ScrewLab - Screwed.wav").exists()


def test_host_paths_follow_nas_symlinks(env, tmp_path, monkeypatch):
    from app import config, db
    real = tmp_path / "container" / "public" / "Multimedia" / "Music" / "House MD"
    fx.wav(real / "01.wav")
    monkeypatch.setattr(config, "HOST_PATHS", [("/share/Public", str(tmp_path / "container" / "public"))])
    link = env.inbox / "House MD"
    link.symlink_to("/share/Public/Multimedia/Music/House MD")
    from .conftest import old
    old(real)
    env.scan()
    it = db.item_by_path(str(link))
    assert it["status"] != "failed" and it["kind"] == "audio" and it["files"] == 1


def test_followed_symlink_is_processed_and_link_removed(env, tmp_path, monkeypatch):
    from app import config, db
    from .conftest import old
    shared = tmp_path / "container" / "public"
    real = shared / "Video" / "Some.Movie.2010.1080p"
    fx.video(real / "Some.Movie.2010.1080p.mkv") if hasattr(fx, "video") else (real.mkdir(parents=True),
        (real / "Some.Movie.2010.1080p.mkv").write_bytes(b"\0" * 2048))
    monkeypatch.setattr(config, "HOST_PATHS", [("/share/Public", str(shared))])
    monkeypatch.setattr(config, "DRY_RUN", False)
    monkeypatch.setitem(config.INBOX_MODES, env.inbox, "move")
    link = env.inbox / "Some Movie"
    link.symlink_to("/share/Public/Video/Some.Movie.2010.1080p")
    old(real)
    env.scan()
    it = db.item_by_path(str(link))
    assert it["status"] in ("done", "review"), it["detail"]
    assert not real.exists() and not link.is_symlink()



def test_overlay_threshold_and_naming(env, chain, monkeypatch):
    import yaml
    from app import config
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    monkeypatch.setattr(config, "MUSIC_MATCH_MIN", 75)
    MusicPlugin().batch(Context())
    beets = [c for c in chain if c[0] == "beet"]
    ov = yaml.safe_load(Path(beets[0][beets[0].index("-c") + 1]).read_text())
    assert ov["match"]["strong_rec_thresh"] == 0.25 and ov["match"]["max_rec"]["missing_tracks"] == "strong"
    assert ov["paths"]["default"].endswith("$disc_and_track - $artist - $title%if{$year, ($year)}")
    assert ov["paths"]["singleton"] == "$artist/Singles/$artist - $title%if{$year, ($year)}"
    assert ov["paths"]["comp"].startswith("Various Artists/")


def test_clearly_tagged_album_is_filed_whole_not_as_singles(env, chain, monkeypatch):
    from app import config
    from app.plugins import music_classify as mc
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    st = config.STAGING / "beets"
    vol2 = st / "Kill Bill" / "Vol 2"
    for i in range(4):
        fx.wav(vol2 / f"0{i} track.wav")
    real = mc._tags
    monkeypatch.setattr(mc, "_tags", lambda f: {"album": "Kill Bill Vol. 2", "artist": f"A{f.name[1]}"}
                        if "Vol 2" in str(f) else real(f))
    MusicPlugin().batch(Context())
    beets = [c for c in chain if c[0] == "beet"]
    asis = [c for c in beets if "-A" in c]
    assert asis and str(vol2) in asis[0]
    single_args = [a for c in beets if "-s" in c for a in c]
    assert not any("Vol 2" in a for a in single_args) or not vol2.exists()
