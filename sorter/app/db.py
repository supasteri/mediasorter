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
        create table if not exists items(
            id integer primary key, path text unique, inbox text, adult int, key text, status text,
            kind text, name text, size int, files int, priority int default 0,
            created real, updated real, started real, finished real, detail text, dry int default 0);
        create index if not exists ix_items_status on items(status);
        create table if not exists settings(key text primary key, value text);
        """
    )
    cols = {r[1] for r in _c.execute("pragma table_info(actions)")}
    if "item_id" not in cols:                                   # migrate pre-queue databases
        _c.execute("alter table actions add column item_id integer")
    _c.execute("create index if not exists ix_actions_item on actions(item_id)")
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


def log_action(src, dst, mode, kind, meta, dry, item_id=None):
    with _lock:
        _c.execute(
            "insert into actions(ts,src,dst,mode,kind,meta,dry,item_id) values(?,?,?,?,?,?,?,?)",
            (time.time(), str(src), str(dst), mode, kind, json.dumps(meta or {}, default=str), int(dry), item_id),
        )
        _c.commit()


def clear_dry_run() -> int:
    """Forget dry-run history: those actions moved nothing, and their queue items are re-checked live."""
    with _lock:
        n = _c.execute("delete from actions where dry=1").rowcount
        _c.execute("delete from items where dry=1 and status in ('done','review','failed','dismissed')")
        _c.execute("delete from seen where key like 'dry|%'")
        _c.commit()
    return n


def recent(n=300):
    with _lock:
        return [dict(r) for r in _c.execute("select * from actions order by id desc limit ?", (n,))]


def errors(n=100):
    with _lock:
        return [dict(r) for r in _c.execute(
            "select * from seen where status='error' order by ts desc limit ?", (n,))]


def actions_under(col: str, prefix: str, limit: int = 200000) -> list[dict]:
    """Latest actions whose src or dst is `prefix` itself or inside it (for the folder browser)."""
    assert col in ("src", "dst")
    pre = prefix.rstrip("/")
    esc = pre.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    with _lock:
        return [dict(r) for r in _c.execute(
            f"select id, src, dst, kind, mode, ts, dry, undone from actions "
            f"where undone=0 and ({col}=? or {col} like ? escape '\\') order by id desc limit ?",
            (pre, esc + "/%", limit))]


def follow_action(a: dict, hops: int = 6) -> dict:
    """The last action in a chain (inbox -> staging -> library/review): each next one moved the previous dst."""
    with _lock:
        for _ in range(hops):
            nxt = _c.execute("select * from actions where undone=0 and dry=? and src=? and id>? order by id limit 1",
                             (a["dry"], a["dst"], a["id"])).fetchone()
            if not nxt:
                break
            a = dict(nxt)
    return a


def chain_ids(first: dict, last: dict) -> list[int]:
    ids, a = [first["id"]], first
    with _lock:
        while a["id"] != last["id"]:
            nxt = _c.execute("select * from actions where undone=0 and dry=? and src=? and id>? order by id limit 1",
                             (a["dry"], a["dst"], a["id"])).fetchone()
            if not nxt:
                break
            a = dict(nxt)
            ids.append(a["id"])
    return ids


def action_for_dst(path: str) -> dict | None:
    with _lock:
        r = _c.execute("select * from actions where undone=0 and dry=0 and dst=? order by id desc limit 1",
                       (path,)).fetchone()
    return dict(r) if r else None


def items_under(prefix: str) -> dict[str, dict]:
    pre = prefix.rstrip("/")
    with _lock:
        rows = _c.execute("select * from items where path like ? and status != 'dismissed'",
                          (pre.replace("%", "") + "/%",))
        return {r["path"]: dict(r) for r in rows}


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


# ---------------------------------------------------------------- settings
def get_setting(key, default=None):
    with _lock:
        r = _c.execute("select value from settings where key=?", (key,)).fetchone()
        return r[0] if r else default


def set_setting(key, value):
    with _lock:
        _c.execute("insert or replace into settings values(?,?)", (key, str(value)))
        _c.commit()


# ---------------------------------------------------------------- items (the processing queue)
def item_by_path(path):
    with _lock:
        r = _c.execute("select * from items where path=?", (str(path),)).fetchone()
        return dict(r) if r else None


def item(iid):
    with _lock:
        r = _c.execute("select * from items where id=?", (iid,)).fetchone()
        return dict(r) if r else None


def upsert_item(path, **f):
    now = time.time()
    with _lock:
        r = _c.execute("select id from items where path=?", (str(path),)).fetchone()
        if r:
            sets = ", ".join(f"{k}=?" for k in f) + ", updated=?"
            _c.execute(f"update items set {sets} where id=?", (*f.values(), now, r[0]))
            iid = r[0]
        else:
            cols = ["path", "created", "updated", *f]
            _c.execute(f"insert into items({','.join(cols)}) values({','.join('?' * len(cols))})",
                       (str(path), now, now, *f.values()))
            iid = _c.execute("select last_insert_rowid()").fetchone()[0]
        _c.commit()
        return iid


def update_item(iid, **f):
    with _lock:
        sets = ", ".join(f"{k}=?" for k in f) + ", updated=?"
        _c.execute(f"update items set {sets} where id=?", (*f.values(), time.time(), iid))
        _c.commit()


def items(status=None, q="", limit=200, offset=0):
    sql, args = "select * from items where 1=1", []
    if status:
        sts = status if isinstance(status, (list, tuple)) else [status]
        sql += f" and status in ({','.join('?' * len(sts))})"
        args += list(sts)
    if q:
        sql += " and (name like ? or path like ?)"
        args += [f"%{q}%", f"%{q}%"]
    with _lock:
        total = _c.execute(sql.replace("select *", "select count(*)"), args).fetchone()[0]
        rows = [dict(r) for r in _c.execute(
            sql + " order by case status when 'processing' then 0 when 'queued' then 1 when 'found' then 2 "
                  "when 'settling' then 3 when 'failed' then 4 when 'review' then 5 when 'held' then 6 else 7 end, "
                  "priority desc, updated desc limit ? offset ?", (*args, limit, offset))]
    return total, rows


def item_counts():
    with _lock:
        return {r[0]: r[1] for r in _c.execute("select status, count(*) from items group by status")}


def actions_for_item(iid):
    with _lock:
        return [dict(r) for r in _c.execute("select * from actions where item_id=? order by id", (iid,))]
