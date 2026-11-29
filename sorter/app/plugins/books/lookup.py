"""Online metadata lookups. All free, no key required (Google Books key optional).
Every function returns BookMeta | None with a confidence that reflects how well the result
matches what we asked for - never trust the first hit blindly."""
from __future__ import annotations

import logging
import threading
import time
from difflib import SequenceMatcher
from functools import lru_cache

import requests

from ... import config
from .model import BookMeta, norm

log = logging.getLogger("sorter.books.lookup")
_S = requests.Session()
_S.headers["User-Agent"] = config.USER_AGENT
TIMEOUT = 20


def _sim(a, b) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _author_sim(want: list[str], got: list[str]) -> float:
    if not want or not got:
        return 0.5                      # unknown: neutral
    best = 0.0
    for w in want:
        for g in got:
            # surname match is good enough ("J. R. R. Tolkien" vs "John Ronald Reuel Tolkien")
            ws, gs = norm(w).split()[-1:], norm(g).split()[-1:]
            best = max(best, _sim(w, g), 0.9 if ws and ws == gs else 0.0)
    return best


def score(want: BookMeta, got: BookMeta) -> float:
    if want.isbn and got.isbn and want.isbn == got.isbn:
        return 0.95
    t = _sim(want.title, got.title)
    a = _author_sim(want.authors, got.authors)
    return round(0.65 * t + 0.35 * a, 3)


_last: dict[str, float] = {}
_lock = threading.Lock()
MIN_INTERVAL = 1.1          # be polite: Open Library asks for ~1 req/s per client


def _throttle(url):
    host = url.split("/")[2]
    with _lock:
        wait = _last.get(host, 0) + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.monotonic()


def _get(url, **params):
    _throttle(url)
    try:
        r = _S.get(url, params=params, timeout=TIMEOUT)
        if r.status_code == 429:
            log.warning("rate limited by %s", url)
            return None
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as e:
        log.debug("lookup failed %s: %s", url, e)
        return None


# ------------------------------------------------------------------ Open Library
@lru_cache(maxsize=2048)
def _ol(query: tuple) -> list[BookMeta]:
    params = dict(query)
    params.update(fields="title,author_name,first_publish_year,isbn,language", limit=5)
    data = _get("https://openlibrary.org/search.json", **params) or {}
    out = []
    for d in data.get("docs", []):
        isbns = [i for i in d.get("isbn", []) if len(i) == 13]
        out.append(BookMeta(
            title=d.get("title"), authors=d.get("author_name", [])[:3],
            year=str(d["first_publish_year"]) if d.get("first_publish_year") else None,
            isbn=isbns[0] if isbns else None, source="openlibrary"))
    return out


def openlibrary(want: BookMeta) -> BookMeta | None:
    if want.isbn:
        cands = _ol((("q", f"isbn:{want.isbn}"),))
        for c in cands:
            c.isbn, c.confidence = want.isbn, 0.95
        if cands:
            return cands[0]
    if not want.title:
        return None
    q = [("title", want.title)]
    if want.author:
        q.append(("author", want.author))
    return _best(want, _ol(tuple(q)))


# ------------------------------------------------------------------ Google Books
@lru_cache(maxsize=2048)
def _gb(q: str) -> list[BookMeta]:
    params = {"q": q, "maxResults": 5, "printType": "books"}
    if config.GOOGLE_BOOKS_API_KEY:
        params["key"] = config.GOOGLE_BOOKS_API_KEY
    data = _get("https://www.googleapis.com/books/v1/volumes", **params) or {}
    out = []
    for item in data.get("items", []):
        v = item.get("volumeInfo", {})
        ids = {i.get("type"): i.get("identifier") for i in v.get("industryIdentifiers", [])}
        out.append(BookMeta(
            title=v.get("title"), authors=v.get("authors", [])[:3],
            year=(v.get("publishedDate") or "")[:4] or None,
            isbn=ids.get("ISBN_13"), language=v.get("language"), source="google"))
    return out


def google(want: BookMeta) -> BookMeta | None:
    if want.isbn:
        cands = _gb(f"isbn:{want.isbn}")
        for c in cands:
            c.isbn, c.confidence = want.isbn, 0.95
        if cands:
            return cands[0]
    if not want.title:
        return None
    q = f'intitle:"{want.title}"' + (f' inauthor:"{want.author}"' if want.author else "")
    return _best(want, _gb(q))


# ------------------------------------------------------------------ Audible (catalog API used by Audiobookshelf)
@lru_cache(maxsize=2048)
def _aud(title: str, author: str | None) -> list[BookMeta]:
    if not config.AUDIBLE_REGION:
        return []
    params = {"title": title, "num_results": 5, "products_sort_by": "Relevance",
              "response_groups": "contributors,series,product_attrs,product_desc"}
    if author:
        params["author"] = author
    data = _get(f"https://api.audible.{config.AUDIBLE_REGION}/1.0/catalog/products", **params) or {}
    out = []
    for p in data.get("products", []):
        series = (p.get("series") or [{}])[0]
        out.append(BookMeta(
            title=p.get("title"), authors=[a["name"] for a in p.get("authors", [])][:3],
            narrator=", ".join(n["name"] for n in p.get("narrators", [])[:3]) or None,
            series=series.get("title"), volume=series.get("sequence"),
            year=(p.get("release_date") or "")[:4] or None,
            asin=p.get("asin"), language=p.get("language"), source="audible"))
    return out


def audible(want: BookMeta) -> BookMeta | None:
    if not want.title:
        return None
    return _best(want, _aud(want.title, want.author))


# ------------------------------------------------------------------
def _best(want: BookMeta, cands: list[BookMeta]) -> BookMeta | None:
    best = None
    for c in cands:
        c.confidence = score(want, c)
        if not best or c.confidence > best.confidence:
            best = c
    return best


def lookup(want: BookMeta, audiobook: bool) -> BookMeta | None:
    """Try providers in order of usefulness; stop at the first confident hit."""
    if not config.BOOK_LOOKUP:
        return None
    providers = [audible, openlibrary, google] if audiobook else [openlibrary, google]
    best = None
    for fn in providers:
        try:
            r = fn(want)
        except Exception:  # noqa: BLE001
            log.exception("%s lookup crashed", fn.__name__)
            continue
        if r and (not best or r.confidence > best.confidence):
            best = r
        if best and best.confidence >= 0.85:
            break
    return best
