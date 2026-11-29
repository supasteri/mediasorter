import json
import sqlite3
import threading
import time

from . import config

_lock = threading.Lock()
_c = None


def init():
    global _c
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _c = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    _c.row_factory = sqlite3.Row
    _c.executescript(
        """
        create table if not exists actions(
            id integer primary key, ts real, src text, dst text, mode text,
            kind text, meta text, dry int, undone int default 0);
        create table if not exists seen(key text primary key, ts real, status text, detail text);
        create index if not exists ix_actions_ts on actions(ts);
        create table if not exists file_hashes(sha1 text primary key, path text);
        create table if not exists stash_tags(path text primary key, kind text, tags text, ts real,
            synced int default 0, tries int default 0);
        """
    )
    _c.commit()


def is_seen(key):
    with _lock:
        return _c.execute("select 1 from seen where key=?", (key,)).fetchone() is not None


def mark_seen(key, status, detail=""):
    with _lock:
        _c.execute("insert or replace into seen values(?,?,?,?)", (key, time.time(), status, detail))
        _c.commit()


def forget_seen(prefix):
    with _lock:
        _c.execute("delete from seen where key like ?", (prefix + "%",))
        _c.commit()


def log_action(src, dst, mode, kind, meta, dry):
    with _lock:
        _c.execute(
            "insert into actions(ts,src,dst,mode,kind,meta,dry) values(?,?,?,?,?,?,?)",
            (time.time(), str(src), str(dst), mode, kind, json.dumps(meta or {}, default=str), int(dry)),
        )
        _c.commit()


def recent(n=300):
    with _lock:
        return [dict(r) for r in _c.execute("select * from actions order by id desc limit ?", (n,))]


def errors(n=100):
    with _lock:
        return [dict(r) for r in _c.execute(
            "select * from seen where status='error' order by ts desc limit ?", (n,))]


def get_action(aid):
    with _lock:
        r = _c.execute("select * from actions where id=?", (aid,)).fetchone()
        return dict(r) if r else None


def mark_undone(aid):
    with _lock:
        _c.execute("update actions set undone=1 where id=?", (aid,))
        _c.commit()


def queue_tags(path, kind, tags):
    with _lock:
        _c.execute("insert or replace into stash_tags(path,kind,tags,ts) values(?,?,?,?)",
                   (str(path), kind, json.dumps(tags), time.time()))
        _c.commit()


def pending_tags(limit=500):
    with _lock:
        return [dict(r) for r in _c.execute(
            "select * from stash_tags where synced=0 and tries<200 order by ts limit ?", (limit,))]


def tags_done(path, ok):
    with _lock:
        if ok:
            _c.execute("update stash_tags set synced=1 where path=?", (path,))
        else:
            _c.execute("update stash_tags set tries=tries+1 where path=?", (path,))
        _c.commit()


def known_hash(digest):
    """Library-wide exact-duplicate index (photos, software). Keys may carry a namespace prefix."""
    with _lock:
        r = _c.execute("select path from file_hashes where sha1=?", (digest,)).fetchone()
        return r[0] if r else None


def remember_hash(digest, path):
    with _lock:
        _c.execute("insert or replace into file_hashes values(?,?)", (digest, str(path)))
        _c.commit()
