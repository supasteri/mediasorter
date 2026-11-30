import json
import logging
import subprocess
import tempfile
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import requests
from guessit import guessit

from .. import config, llm, progress
from ..detect import SIDECAR, VIDEO
from ..fsops import clean, place
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

log = logging.getLogger("sorter.video")
TMDB = "https://api.themoviedb.org/3"
DOC_GENRE = 99

LLM_SYSTEM = (
    "You classify video files for a home media library. Reply with ONLY a JSON object: "
    '{"type":"movie|episode|documentary|home_video|music_video|other",'
    '"title":str|null,"series":str|null,"season":int|null,"episode":int|null,'
    '"year":int|null,"genres":[str],"confidence":0.0-1.0}. '
    "Use null when unknown. Do not guess titles you are unsure of; lower confidence instead."
)


# ---------------------------------------------------------------- TMDB
def _tmdb(path, **params):
    progress.step("Looking it up on TMDB")
    if not config.TMDB_API_KEY:
        return {}
    hdr, q = {}, {"language": config.TMDB_LANGUAGE, **{k: v for k, v in params.items() if v}}
    if config.TMDB_API_KEY.startswith("eyJ"):          # v4 read token
        hdr["Authorization"] = f"Bearer {config.TMDB_API_KEY}"
    else:
        q["api_key"] = config.TMDB_API_KEY
    r = requests.get(TMDB + path, params=q, headers=hdr, timeout=20)
    r.raise_for_status()
    return r.json()


@lru_cache(maxsize=2)
def _genres(media):
    return {g["id"]: g["name"] for g in _tmdb(f"/genre/{media}/list").get("genres", [])}


def _score(guess, found, gyear, fyear):
    s = SequenceMatcher(None, guess.lower(), (found or "").lower()).ratio()
    if gyear and fyear:
        s += 0.15 if str(gyear) == str(fyear) else -0.2
    return max(0.0, min(1.0, s))


def _match_movie(title, year):
    res = _tmdb("/search/movie", query=title, year=year).get("results", [])
    if not res and year:
        res = _tmdb("/search/movie", query=title).get("results", [])
    if not res:
        return None
    m = res[0]
    fyear = (m.get("release_date") or "")[:4] or None
    return {
        "tmdb_id": m["id"], "title": m["title"], "year": fyear,
        "genres": [_genres("movie").get(g, str(g)) for g in m.get("genre_ids", [])],
        "documentary": DOC_GENRE in m.get("genre_ids", []),
        "poster": f"https://image.tmdb.org/t/p/w342{m['poster_path']}" if m.get("poster_path") else None,
        "overview": (m.get("overview") or "")[:400],
        "confidence": _score(title, m["title"], year, fyear),
    }


def _match_series(title, year):
    res = _tmdb("/search/tv", query=title, first_air_date_year=year).get("results", [])
    if not res and year:
        res = _tmdb("/search/tv", query=title).get("results", [])
    if not res:
        return None
    s = res[0]
    fyear = (s.get("first_air_date") or "")[:4] or None
    return {
        "tmdb_id": s["id"], "title": s["name"], "year": fyear,
        "genres": [_genres("tv").get(g, str(g)) for g in s.get("genre_ids", [])],
        "documentary": DOC_GENRE in s.get("genre_ids", []),
        "poster": f"https://image.tmdb.org/t/p/w342{s['poster_path']}" if s.get("poster_path") else None,
        "overview": (s.get("overview") or "")[:400],
        "confidence": _score(title, s["name"], year, fyear),
    }


def _episode_title(tv_id, season, ep):
    try:
        return _tmdb(f"/tv/{tv_id}/season/{season}/episode/{ep}").get("name")
    except requests.HTTPError:
        return None


# ---------------------------------------------------------------- probing
def ffprobe(p: Path) -> dict:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(p)],
            capture_output=True, text=True, timeout=120,
        ).stdout
        fmt = json.loads(out or "{}").get("format", {})
        return {"duration": float(fmt.get("duration") or 0), "tags": fmt.get("tags", {})}
    except Exception:  # noqa: BLE001
        return {"duration": 0, "tags": {}}


def _transcript(p: Path) -> str:
    if not config.STT_BASE_URL:
        return ""
    with tempfile.NamedTemporaryFile(suffix=".wav") as t:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "quiet", "-ss", "60", "-t", str(config.STT_SECONDS), "-i", str(p),
             "-vn", "-ac", "1", "-ar", "16000", t.name],
            timeout=600, check=False,
        )
        try:
            return llm.transcribe(t.name, purpose="what is this video")[:3000]
        except Exception as e:  # noqa: BLE001
            log.warning("transcription failed for %s: %s", p, e)
            return ""


def _llm_classify(p: Path, rel: str, probe: dict) -> dict:
    progress.step("Asking the AI what this is")
    user = json.dumps({
        "path": rel,
        "duration_minutes": round(probe["duration"] / 60, 1),
        "container_tags": {k: v for k, v in probe["tags"].items() if len(str(v)) < 300},
        "speech_sample": _transcript(p),
    }, ensure_ascii=False)
    try:
        return llm.chat_json(LLM_SYSTEM, user, purpose="identify video")
    except Exception as e:  # noqa: BLE001
        log.warning("LLM classify failed for %s: %s", p, e)
        return {"type": "other", "confidence": 0}


# ---------------------------------------------------------------- naming
def _genre_dir(genres):
    return [clean(genres[0])] if config.GENRE_FOLDERS and genres else []


def _movie_dst(m, ext):
    name = clean(f"{m['title']} ({m['year']})" if m.get("year") else m["title"])
    root = ["documentaries", "movies"] if m.get("documentary") else ["movies"]
    return config.LIB.joinpath(*root, *_genre_dir(m.get("genres")), name, name + ext)


def _episode_dst(s, season, ep, ep_title, ext):
    show = clean(f"{s['title']} ({s['year']})" if s.get("year") else s["title"])
    root = ["documentaries", "series"] if s.get("documentary") else ["series"]
    eps = ep if isinstance(ep, list) else [ep]
    code = f"S{int(season):02d}" + "".join(f"E{int(e):02d}" for e in eps)
    fname = clean(f"{s['title']} - {code}" + (f" - {ep_title}" if ep_title else "")) + ext
    return config.LIB.joinpath(*root, *_genre_dir(s.get("genres")), show, f"Season {int(season):02d}", fname)


def _write_nfo(dst: Path, kind: str, tmdb_id):
    if config.DRY_RUN or not tmdb_id:
        return
    tag = "movie" if kind == "movie" else "tvshow"
    nfo = dst.with_suffix(".nfo") if kind == "movie" else dst.parent.parent / "tvshow.nfo"
    if not nfo.exists():
        nfo.write_text(f'<?xml version="1.0" encoding="utf-8"?>\n<{tag}><uniqueid type="tmdb" default="true">'
                       f"{tmdb_id}</uniqueid></{tag}>\n")


def _sidecars(src: Path, dst: Path):
    for s in src.parent.glob(src.stem + "*"):
        if s != src and s.suffix.lower() in SIDECAR - {".nfo"} and s.is_file():
            place(s, dst.parent / (dst.stem + s.name[len(src.stem):]), "subtitle")


# ---------------------------------------------------------------- entry
def handle(p: Path, inbox: Path):
    if "sample" in p.stem.lower() and p.stat().st_size < 300 * 1024 * 1024:
        return
    rel = str(p.relative_to(inbox))
    ext = p.suffix.lower()
    g = guessit(rel)
    title, year = g.get("title"), g.get("year")
    meta = {"guessit": {k: str(v) for k, v in g.items()}}

    def try_tmdb(kind, title, year, season=None, ep=None):
        if not title:
            return None
        if kind == "episode" and ep is not None:
            s = _match_series(title, year)
            if s and s["confidence"] >= config.MIN_CONFIDENCE:
                season = season or 1
                first = ep[0] if isinstance(ep, list) else ep
                dst = _episode_dst(s, season, ep, _episode_title(s["tmdb_id"], season, first), ext)
                return "episode", dst, s
        elif kind == "movie":
            m = _match_movie(title, year)
            if m and m["confidence"] >= config.MIN_CONFIDENCE:
                return "movie", _movie_dst(m, ext), m
        return None

    hit = try_tmdb(g.get("type"), title, year, g.get("season"), g.get("episode"))
    if not hit:
        c = _llm_classify(p, rel, ffprobe(p))
        meta["llm"] = c
        t = c.get("type")
        if t == "episode":
            hit = try_tmdb("episode", c.get("series") or c.get("title"), c.get("year"),
                           c.get("season"), c.get("episode"))
        elif t in ("movie", "documentary"):
            hit = try_tmdb("movie", c.get("title"), c.get("year"))
        if not hit and float(c.get("confidence") or 0) >= config.MIN_CONFIDENCE and c.get("title"):
            name = clean(f"{c['title']} ({c['year']})" if c.get("year") else c["title"])
            if t == "documentary":
                hit = ("documentary", config.LIB / "documentaries" / "movies" / name / (name + ext), c)
            elif t == "home_video":
                hit = ("home_video", config.LIB / "home_videos" / str(c.get("year") or "unknown") / (name + ext), c)
            elif t == "music_video":
                hit = ("music_video", config.LIB / "music_videos" / (name + ext), c)

    if not hit:
        place(p, config.REVIEW / "video" / clean(p.name), "video_review", meta)
        return
    kind, dst, info = hit
    meta["match"] = info
    dst = place(p, dst, kind, meta)
    _sidecars(p, dst)
    _write_nfo(dst, kind, info.get("tmdb_id"))


# ---------------------------------------------------------------- plugin
class VideoPlugin(Plugin):
    name = "video"
    module = "video"
    label = "Video"
    SETTINGS = [
        destination("movies", "Movies"), destination("series", "TV shows"),
        destination("documentaries", "Documentaries"), destination("home_videos", "Home videos"),
        destination("music_videos", "Music videos"),
        Setting("tmdb_api_key", "", "TMDB API key (free: themoviedb.org/settings/api). Used to identify films and "
                "series and fetch posters.", "secret", "TMDB_API_KEY", label="TMDB API key"),
        Setting("tmdb_language", "en-US", "Language for titles from TMDB, e.g. en-US, el-GR.", "str", "TMDB_LANGUAGE",
                label="TMDB language"),
        Setting("genre_folders", False, "File films into a folder per genre.", "bool", "GENRE_FOLDERS"),
    ]
    priority = 50

    def match(self, unit: Unit) -> float:
        return 0.8 if unit.kind == "video" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        for f in unit.files:
            if f.suffix.lower() in VIDEO:
                handle(f, unit.base)


PLUGINS = [VideoPlugin()]
