import json

from .conftest import old
from . import fixtures as fx


def test_ebooks_routed_and_named(env):
    old(fx.epub(env.inbox / "random_name_123.epub", series="Mistborn", index="1"))
    old(fx.mobi(env.inbox / "dune.mobi"))
    by_kind, _ = env.scan()
    assert env.rel(by_kind["ebook"]["dst"]) in {
        "library/ebooks/Brandon Sanderson/Mistborn/Vol 01 - The Final Empire (2006)/The Final Empire - Brandon Sanderson.epub",
        "library/ebooks/Frank Herbert/Dune/Dune - Frank Herbert.mobi",
    }
    dsts = {env.rel(a["dst"]) for a in env.scan()[1]}
    assert "library/ebooks/Frank Herbert/Dune/Dune - Frank Herbert.mobi" in dsts


def test_same_format_duplicate_goes_to_review(env):
    old(fx.epub(env.inbox / "a.epub"))
    env.scan()
    old(fx.epub(env.inbox / "b.epub"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "ebook_duplicate"


def test_epub_and_mobi_share_folder(env):
    old(fx.epub(env.inbox / "dune.epub", title="Dune", author="Frank Herbert", isbn="9780441013593", date="1965"))
    old(fx.mobi(env.inbox / "dune2.mobi"))
    env.scan()
    folder = env.root / "library/ebooks/Frank Herbert"
    files = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert files == ["Dune - Frank Herbert.epub", "Dune - Frank Herbert.mobi"]


def test_audiobook_folder_with_disc_subfolders(env):
    book = env.inbox / "Brandon Sanderson - Mistborn 01 - The Final Empire (2006)"
    fx.m4b(book / "CD1" / "part1.m4b")
    fx.m4b(book / "CD2" / "part2.m4b")
    fx.epub(book / "companion.epub")
    old(book)
    _, actions = env.scan()
    kinds = {a["kind"]: env.rel(a["dst"]) for a in actions}
    assert kinds["audiobook"] == "library/audiobooks/Brandon Sanderson/Mistborn/Vol 01 - The Final Empire (2006)"
    assert kinds["ebook"].startswith("library/ebooks/Brandon Sanderson/Mistborn/Vol 01 - The Final Empire")
    opf = env.root / kinds["audiobook"] / "metadata.opf"
    assert "calibre:series" in opf.read_text()


def test_author_folder_with_many_books(env):
    author = env.inbox / "Frank Herbert"
    fx.m4b(author / "Frank Herbert - Dune (1965)" / "dune.m4b")
    fx.m4b(author / "Frank Herbert - Dune Messiah (1969)" / "messiah.m4b")
    old(author)
    _, actions = env.scan()
    dsts = sorted(env.rel(a["dst"]) for a in actions if a["kind"] == "audiobook")
    assert dsts == ["library/audiobooks/Frank Herbert/Dune (1965)",
                    "library/audiobooks/Frank Herbert/Dune Messiah (1969)"]


def test_unidentifiable_book_goes_to_review(env):
    old(fx.epub(env.inbox / "xyz.epub", title=None, author=None, isbn=None, date=None))
    _, actions = env.scan()
    assert actions[0]["kind"] == "ebooks_review"


def test_short_pdf_is_document_long_pdf_with_meta_is_book(env):
    old(fx.pdf(env.inbox / "invoice.pdf", pages=2))
    old(fx.pdf(env.inbox / "novel.pdf", pages=120, title="Dune", author="Frank Herbert"))
    _, actions = env.scan()
    kinds = {env.rel(a["src"]).split("/")[-1]: a["kind"] for a in actions}
    assert kinds["invoice.pdf"] == "document"
    # PDF info confidence (0.5) alone is below MIN_CONFIDENCE without a lookup -> review, but claimed by ebooks
    assert kinds["novel.pdf"] in ("ebook", "ebooks_review")


def test_module_disabled(env, monkeypatch):
    monkeypatch.setattr(env.cfg, "MODULES", {"video"})
    old(fx.epub(env.inbox / "a.epub"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "module_disabled" and "ebooks_disabled" in actions[0]["dst"]


def test_adult_wall(env):
    old(fx.epub(env.adult / "book.epub"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult"


def test_music_vs_audiobook(env):
    old(fx.wav(env.inbox / "Some Band - Album" / "01 song.wav"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "music_staged"


def test_user_plugin(env):
    pdir = env.cfg.PLUGIN_DIR
    import os
    os.makedirs(pdir, exist_ok=True)
    open(f"{pdir}/podcasts.py", "w").write(
        "from app.plugins.base import Plugin\n"
        "class P(Plugin):\n"
        "    name='podcasts'; module=None; priority=70\n"
        "    def match(self, u): return 0.95 if 'podcast' in u.path.name.lower() else 0\n"
        "    def handle(self, u, ctx): ctx.place(u.path, ctx.lib/'podcasts'/u.path.name, 'podcast')\n"
        "PLUGINS=[P()]\n")
    from app import plugins
    plugins.load()
    old(fx.wav(env.inbox / "My Podcast Ep1.wav"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "podcast"


def test_undo_hardlink(env):
    from app import db, fsops
    old(fx.mobi(env.inbox / "dune.mobi"))
    _, actions = env.scan()
    a = db.get_action(actions[0]["id"])
    fsops.undo(a)
    assert not (env.root / env.rel(a["dst"])).exists() and (env.inbox / "dune.mobi").exists()


def test_move_mode_audiobook_with_companion(env, monkeypatch):
    monkeypatch.setattr(env.cfg, "MODE", "move")
    book = env.inbox / "Frank Herbert - Dune (1965)"
    fx.m4b(book / "dune.m4b")
    fx.epub(book / "dune.epub", title="Dune", author="Frank Herbert", isbn=None, date="1965")
    old(book)
    _, actions = env.scan()
    kinds = sorted(a["kind"] for a in actions)
    assert kinds == ["audiobook", "ebook"]
    assert (env.root / "library/audiobooks/Frank Herbert/Dune (1965)/dune.m4b").exists()
    assert (env.root / "library/ebooks/Frank Herbert/Dune (1965)/Dune - Frank Herbert.epub").exists()
    assert not book.exists() or not any(book.rglob("*.m4b"))


def test_lookup_upgrades_weak_metadata(env, monkeypatch):
    import sys
    lk = sys.modules["app.plugins.books.lookup"]
    from app.plugins.books.model import BookMeta
    monkeypatch.setattr(env.cfg, "BOOK_LOOKUP", True)
    monkeypatch.setattr(lk, "_ol", lambda q: [BookMeta(title="The Name of the Wind", authors=["Patrick Rothfuss"],
                                                       year="2007", isbn="9780756404741", source="openlibrary")])
    monkeypatch.setattr(lk, "_gb", lambda q: [])
    old(fx.epub(env.inbox / "notw.epub", title="The Name of the Wind", author=None, isbn=None, date=None))
    _, actions = env.scan()
    assert env.rel(actions[0]["dst"]) == \
        "library/ebooks/Patrick Rothfuss/The Name of the Wind (2007)/The Name of the Wind - Patrick Rothfuss.epub"


def test_per_type_paths_and_multiple_inboxes(env, tmp_path, monkeypatch):
    import importlib
    from app import config, main
    other = tmp_path / "othershare"
    monkeypatch.setenv("LIBRARY_PATHS", f"ebooks={other}/Books;_review=Review")
    monkeypatch.setenv("INBOX_AUTO", f"inbox/auto,{tmp_path}/downloads/complete")
    importlib.reload(config)
    main.ensure_layout()
    assert config.resolve(config.LIB / "ebooks" / "A" / "b.epub") == other / "Books" / "A" / "b.epub"
    assert config.resolve(config.LIB / "_review" / "x") == config.DATA / "Review" / "x"
    assert config.resolve(config.LIB / "movies") == config.LIB / "movies"
    old(fx.mobi(tmp_path / "downloads" / "complete" / "dune.mobi"))
    _, actions = env.scan()
    assert actions[0]["dst"] == str(other / "Books/Frank Herbert/Dune/Dune - Frank Herbert.mobi")
    assert (other / "Books/Frank Herbert/Dune/Dune - Frank Herbert.mobi").exists()


def test_paths_json_file(env, tmp_path, monkeypatch):
    import importlib, json
    from app import config
    f = tmp_path / "paths.json"
    f.write_text(json.dumps({"_doc": "x", "music": "/srv/Music", "movies": ""}))
    monkeypatch.setenv("PATHS_FILE", str(f))
    importlib.reload(config)
    assert config.resolve(config.LIB / "music" / "a") == __import__("pathlib").Path("/srv/Music/a")
    assert config.resolve(config.LIB / "movies") == config.LIB / "movies"


def test_hardlink_falls_back_to_copy_across_shares(env, monkeypatch):
    import errno, os
    from app import fsops

    def no_link(a, b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    monkeypatch.setattr(os, "link", no_link)
    old(fx.mobi(env.inbox / "dune.mobi"))
    _, actions = env.scan()
    assert actions[0]["mode"] == "copy" and (env.inbox / "dune.mobi").exists()
    assert (env.root / env.rel(actions[0]["dst"])).exists()


def test_hardlink_cross_share_error_mode(env, monkeypatch):
    import errno, os
    monkeypatch.setattr(env.cfg, "HARDLINK_FALLBACK", "error")
    monkeypatch.setattr(os, "link", lambda a, b: (_ for _ in ()).throw(OSError(errno.EXDEV, "x")))
    old(fx.mobi(env.inbox / "dune.mobi"))
    env.scan()
    from app import db
    assert db.errors() and "OSError(18" in db.errors()[0]["detail"]


def test_nested_adult_inbox_not_scanned_by_parent(env, tmp_path, monkeypatch):
    import importlib
    from app import config
    monkeypatch.setenv("INBOX_AUTO", f"{tmp_path}/dl/complete")
    monkeypatch.setenv("INBOX_ADULT", f"{tmp_path}/dl/complete/Porn")
    importlib.reload(config)
    old(fx.mobi(tmp_path / "dl/complete/dune.mobi"))
    old(fx.mobi(tmp_path / "dl/complete/Porn/clip.mobi"))
    _, actions = env.scan()
    kinds = sorted((a["kind"], a["src"].split("/")[-1]) for a in actions)
    assert kinds == [("adult", "clip.mobi"), ("ebook", "dune.mobi")]


def test_broken_symlinks_are_skipped_not_fatal(env):
    import os
    os.symlink("/nonexistent/share/House MD", env.inbox / "House MD")          # dangling top-level link
    d = env.inbox / "Some Band - Album"
    fx.wav(d / "01 song.wav")
    os.symlink("/nonexistent/x.wav", d / "02 missing.wav")                     # dangling link inside a folder
    old(d)
    by_kind, actions = env.scan()
    assert [a["kind"] for a in actions] == ["music_staged"]
    from app import db
    failed = db.items("failed")[1]
    assert len(failed) == 1 and "isn't visible" in failed[0]["detail"]
    env.scan()                                                                  # not re-reported every scan
    assert len(db.items("failed")[1]) == 1


def test_per_inbox_mode_and_output_guard_and_batch_limit(env, tmp_path, monkeypatch):
    import importlib
    from app import config
    music = tmp_path / "data/Music"                    # messy library used as a cleanup inbox
    monkeypatch.setenv("INBOX_AUTO", f"{tmp_path}/dl=hardlink,{music}=move")
    monkeypatch.setenv("LIBRARY_PATHS", f"ebooks={music}/Sorted Books")   # destination INSIDE the inbox
    monkeypatch.setenv("MAX_ITEMS_PER_SCAN", "1")
    importlib.reload(config)
    old(fx.mobi(tmp_path / "dl/dune.mobi"))
    old(fx.mobi(music / "a.mobi", title="Emma", author="Jane Austen", isbn="9780141439587"))
    old(fx.mobi(music / "b.mobi", title="Persuasion", author="Jane Austen", isbn="9780141439686"))
    env.scan()
    assert (tmp_path / "dl/dune.mobi").exists()                          # hardlink inbox keeps original
    left = sorted(p.name for p in music.iterdir() if p.is_file())
    assert len(left) == 1                                                # batch of 1 per scan, moved out
    env.scan()
    assert not [p for p in music.iterdir() if p.is_file()]               # second batch
    env.scan()                                                           # output inside inbox is not re-sorted
    sorted_books = sorted(p.name for p in (music / "Sorted Books").rglob("*.mobi"))
    assert sorted_books == ["Dune - Frank Herbert.mobi", "Emma - Jane Austen.mobi", "Persuasion - Jane Austen.mobi"]


def test_beets_leftovers_go_to_review(env):
    from app.plugins.base import Context
    from app.plugins.music import MusicPlugin
    left = env.cfg.STAGING / "beets" / "Unknown Album"
    fx.wav(left / "01.wav")
    art = env.cfg.STAGING / "beets" / "Only Art"
    art.mkdir(parents=True)
    (art / "cover.jpg").write_bytes(b"x")
    MusicPlugin._leftovers_to_review(Context())
    assert (env.cfg.REVIEW / "music" / "Unknown Album" / "01.wav").exists()
    assert not art.exists()


def test_music_categories_kept_and_grouped(env, tmp_path, monkeypatch):
    import importlib
    import shutil
    import subprocess
    from app import config
    music_in = tmp_path / "Music"
    monkeypatch.setenv("INBOX_AUTO", f"{music_in}=move:categories")
    monkeypatch.setenv("LIBRARY_PATHS", f"music={tmp_path}/Clean/Music")
    monkeypatch.setenv("BEETS_ENABLED", "true")
    monkeypatch.setenv("MUSIC_CATEGORY_SOURCE", "folder")      # this test is about the folder layout
    importlib.reload(config)
    assert config.INBOX_MODES[music_in] == "move" and config.INBOX_FLAGS[music_in] == {"categories"}
    fx.wav(music_in / "Soundtracks" / "Kill Bill" / "01 a.wav")
    fx.wav(music_in / "Ringtones" / "ring.wav")
    old(music_in)
    calls = []

    def fake_run(cmd, **kw):                       # pretend beets matched Kill Bill, not the ringtone
        calls.append(cmd)
        if cmd[0] == "beet" and "-g" in cmd:
            dest = cmd[cmd.index("-d") + 1]
            for p in cmd[cmd.index("-g") + 1:]:
                if p.endswith("/Kill Bill"):
                    shutil.move(p, f"{dest}/Various/2003 - Kill Bill")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    import os
    os.makedirs(tmp_path / "Clean/Music/Soundtracks/Various", exist_ok=True)
    monkeypatch.setattr(subprocess, "run", fake_run)
    from app import llm
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"artist": None, "title": None})
    env.scan()
    beet = [c for c in calls if c[0] == "beet"]
    assert any(c[c.index("-d") + 1].endswith("Clean/Music/Soundtracks") and "-g" in c for c in beet)
    assert (tmp_path / "Clean/Music/Soundtracks/Various/2003 - Kill Bill/01 a.wav").exists()
    assert (env.cfg.REVIEW / "music" / "Ringtones" / "ring.wav").exists()    # unmatched, category kept
    assert not any(music_in.iterdir())                                       # cleanup inbox emptied


def test_inbox_option_parsing_rejects_unknown_flags(env, tmp_path, monkeypatch):
    import importlib
    from app import config
    monkeypatch.setenv("INBOX_AUTO", f"{tmp_path}/a=move:bogus,{tmp_path}/b=copy")
    importlib.reload(config)
    assert config.INBOXES_AUTO == [tmp_path / "a=move:bogus", tmp_path / "b"]   # unknown option: left as a name
    assert config.INBOX_MODES.get(tmp_path / "b") == "copy"


def test_undo_of_vanished_copy_just_marks_it(env, monkeypatch):
    from app import db, fsops
    monkeypatch.setattr(env.cfg, "DRY_RUN", False)
    src = env.inbox / "a.txt"
    src.write_text("x")
    dst = fsops.place(src, env.cfg.REVIEW / "x" / "a.txt", "test", mode="copy")
    dst.unlink()
    a = db.recent()[0]
    assert fsops.undo(a) == "already gone" and db.get_action(a["id"])["undone"]
    assert src.exists()
