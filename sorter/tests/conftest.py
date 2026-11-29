import importlib
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Fresh data root + DB per test, offline (no lookups, LLM unreachable), live (non-dry) hardlink mode."""
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "config" / "sorter.db"))
    monkeypatch.setenv("PLUGIN_DIR", str(tmp_path / "config" / "plugins"))
    monkeypatch.setenv("IGIR_DATS", str(tmp_path / "config" / "dats"))
    monkeypatch.setenv("ADULT_TAXONOMY", str(tmp_path / "config" / "adult_taxonomy.json"))
    monkeypatch.setenv("STASH_URL", "")
    monkeypatch.setenv("PATHS_FILE", str(tmp_path / "config" / "paths.json"))
    monkeypatch.delenv("LIBRARY_PATHS", raising=False)
    monkeypatch.delenv("INBOX_AUTO", raising=False)
    monkeypatch.delenv("INBOX_ADULT", raising=False)
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("SETTLE_SECONDS", "0")
    monkeypatch.setenv("BOOK_LOOKUP", "false")
    monkeypatch.setenv("TMDB_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("BEETS_ENABLED", "false")
    monkeypatch.setenv("IGIR_ENABLED", "false")
    from app import config
    importlib.reload(config)
    from app import db, main, plugins
    db.init()
    main.ensure_layout()
    plugins.load()

    class E:
        cfg = config
        root = tmp_path / "data"
        inbox = config.INBOX_AUTO
        adult = config.INBOX_ADULT

        @staticmethod
        def scan():
            main.scan_once()
            return {a["kind"]: a for a in db.recent()}, db.recent()

        @staticmethod
        def rel(p):
            return str(Path(p).relative_to(tmp_path / "data"))

    yield E


def old(p: Path):
    t = time.time() - 3600
    for f in [p, *p.rglob("*")] if p.is_dir() else [p]:
        if f.exists():                       # skip dangling symlinks
            os.utime(f, (t, t))
    return p
