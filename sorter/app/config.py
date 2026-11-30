import os
from pathlib import Path


def env(k, d=None):
    return os.environ.get(k, d)


def flag(k, d="false"):
    return env(k, d).strip().lower() in ("1", "true", "yes", "on")


DATA = Path(env("DATA_ROOT", "/data"))
LIB = DATA / "library"                      # logical library root; each type can be relocated (LIBRARY_PATHS)
STAGING = Path(env("STAGING_ROOT", str(DATA / "staging")))
REVIEW = LIB / "_review"


MODES = ("hardlink", "move", "copy")
INBOX_FLAGS_KNOWN = ("categories", "split")
INBOX_MODES: dict[Path, str] = {}          # per-inbox override of SORT_MODE: "path=move"
INBOX_FLAGS: dict[Path, set] = {}          # per-inbox options: "path=move:categories"


def _paths(name: str, default: Path, raw: list[str] | None = None) -> list[Path]:
    """Comma-separated list; relative entries are resolved under DATA_ROOT.
    Each entry may end in =hardlink|=move|=copy to override SORT_MODE for that inbox, optionally followed by
    options, e.g. "/data/Music=move:categories" (top-level folders are kept as music categories) or
    "/data/New=move:split" (each entry INSIDE a top-level folder is its own item, not the whole folder)."""
    if raw is None:
        r = env(name, "")
        raw = [p.strip() for p in r.split(",") if p.strip()] if r else []
    items = [p.strip() for p in raw if p and p.strip()] or [str(default)]
    out = []
    for item in items:
        mode, flags = None, set()
        if "=" in item:
            head, tail = item.rsplit("=", 1)
            parts = [x.strip().lower() for x in tail.split(":")]
            if parts[0] in MODES and all(f in INBOX_FLAGS_KNOWN for f in parts[1:]):
                item, mode, flags = head.strip(), parts[0], set(parts[1:])
        p = Path(item) if Path(item).is_absolute() else DATA / item
        if mode:
            INBOX_MODES[p] = mode
        if flags:
            INBOX_FLAGS[p] = flags
        out.append(p)
    return out


def set_inboxes(auto: list[str] | None = None, adult: list[str] | None = None):
    """Replace the inbox lists (from the settings file); entries use the same path=mode:options syntax."""
    global INBOXES_AUTO, INBOXES_ADULT, INBOX_AUTO, INBOX_ADULT
    if auto is not None:
        INBOXES_AUTO = _paths("INBOX_AUTO", DATA / "inbox" / "auto", auto)
        INBOX_AUTO = INBOXES_AUTO[0]
    if adult is not None:
        INBOXES_ADULT = _paths("INBOX_ADULT", DATA / "inbox" / "adult", adult)
        INBOX_ADULT = INBOXES_ADULT[0]


# Never picked up from any inbox: comma-separated name or path patterns (shell-style, * and ?), e.g.
#   EXCLUDE="Downloads,*.part,*.!qB,*/incomplete/*,Thumbs.db"
EXCLUDE = [x.strip() for x in env("EXCLUDE", "").split(",") if x.strip()]
INBOX_AUTO_LIST = [x.strip() for x in env("INBOX_AUTO", "").split(",") if x.strip()]
INBOX_ADULT_LIST = [x.strip() for x in env("INBOX_ADULT", "").split(",") if x.strip()]
DATA_ROOT_SETTING = str(DATA)
INBOXES_AUTO = _paths("INBOX_AUTO", DATA / "inbox" / "auto")
INBOXES_ADULT = _paths("INBOX_ADULT", DATA / "inbox" / "adult")
INBOX_AUTO, INBOX_ADULT = INBOXES_AUTO[0], INBOXES_ADULT[0]
MAX_ITEMS_PER_SCAN = int(env("MAX_ITEMS_PER_SCAN", "0"))   # 0 = no limit; per inbox
HARDLINK_FALLBACK = env("HARDLINK_FALLBACK", "copy")      # copy | error  (when src/dst are on different shares)

# Per-type destinations. Keys are library sub-paths ("movies", "ebooks", "_review/adult_flagged", ...),
# values are absolute paths or paths relative to DATA_ROOT. Sources, later wins:
#   LIBRARY_PATHS="movies=/data/public/Video/Movies;music=/data/public/Music"   and   /config/paths.json
LIBRARY_KEYS = [
    "movies", "series", "documentaries", "home_videos", "music_videos", "courses", "music", "podcasts",
    "audiobooks", "ebooks", "comics", "sheet_music", "photos", "roms", "software", "adult", "adult_pictures",
    "_review", "_review/adult_flagged", "_review/adult_unclassified", "_review/adult_disabled",
]


def _load_library_paths() -> dict[str, str]:
    out: dict[str, str] = {}
    for part in env("LIBRARY_PATHS", "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip().strip("/")] = v.strip()
    f = Path(env("PATHS_FILE", "/config/paths.json"))
    try:
        import json
        for k, v in json.loads(f.read_text()).items():
            if not k.startswith("_doc") and isinstance(v, str) and v.strip():
                out[k.strip("/")] = v.strip()
    except (OSError, ValueError):
        pass
    return out


LIBRARY_PATHS = _load_library_paths()


def resolve(p: Path) -> Path:
    """Map a logical library path (LIB/<type>/...) to where that type actually lives."""
    p = Path(p)
    try:
        rel = p.relative_to(LIB).as_posix()
    except ValueError:
        return p
    best = max((k for k in LIBRARY_PATHS if rel == k or rel.startswith(k + "/")), key=len, default=None)
    if best is None:
        return p
    target = Path(LIBRARY_PATHS[best])
    if not target.is_absolute():
        target = DATA / target
    rest = rel[len(best):].lstrip("/")
    return target / rest if rest else target

MODE = env("SORT_MODE", "hardlink")          # move | hardlink | copy
DRY_RUN = flag("DRY_RUN", "true")
SCAN_INTERVAL = int(env("SCAN_INTERVAL", "300"))
SETTLE_SECONDS = int(env("SETTLE_SECONDS", "120"))
GENRE_FOLDERS = flag("GENRE_FOLDERS", "false")
MIN_CONFIDENCE = float(env("MIN_CONFIDENCE", "0.7"))

TMDB_API_KEY = env("TMDB_API_KEY", "")
TMDB_LANGUAGE = env("TMDB_LANGUAGE", "en-US")

LLM_BASE_URL = env("LLM_BASE_URL", "http://host.docker.internal:8080/v1").rstrip("/")
LLM_API_KEY = env("LLM_API_KEY", "none")
LLM_MODEL = env("LLM_MODEL", "default")

STT_BASE_URL = env("STT_BASE_URL", "").rstrip("/")   # optional, OpenAI-compatible
STT_MODEL = env("STT_MODEL", "Systran/faster-whisper-large-v3")
STT_SECONDS = int(env("STT_SECONDS", "180"))

DEFAULT_MODULES = ("video,music,audiobooks,ebooks,comics,documents,roms,adult,"
                   "photos,podcasts,software,courses,sheetmusic")
MODULES = {m.strip() for m in env("MODULES", DEFAULT_MODULES).split(",") if m.strip()}   # custom plugins may add more
PLUGIN_DIR = env("PLUGIN_DIR", "/config/plugins")

# --- books ---
BOOK_MIN_PAGES = int(env("BOOK_MIN_PAGES", "80"))          # PDFs shorter than this lean "document"
BOOK_FORMAT_PREFERENCE = [f.strip().lower() for f in env("BOOK_FORMAT_PREFERENCE", "epub,azw3,mobi,pdf").split(",")]
BOOK_KEEP_FORMATS = env("BOOK_KEEP_FORMATS", "all")        # all | best
EBOOK_TARGET = env("EBOOK_TARGET", "library")             # library | cwa (Calibre-Web-Automated ingest)
GOOGLE_BOOKS_API_KEY = env("GOOGLE_BOOKS_API_KEY", "")
AUDIBLE_REGION = env("AUDIBLE_REGION", "com")             # com, co.uk, de, fr, ca, com.au, ... ; "" disables
BOOK_LOOKUP = flag("BOOK_LOOKUP", "true")
USER_AGENT = env("USER_AGENT", "mediasorter/0.1 (+https://github.com/supasteri/mediasorter)")

LAYOUT = [
    "inbox/auto", "inbox/adult",
    "staging/beets", "staging/paperless", "staging/roms",
    "library/movies", "library/series", "library/documentaries", "library/home_videos",
    "library/music_videos", "library/music", "library/audiobooks", "library/ebooks", "library/comics",
    "library/photos", "library/podcasts", "library/software", "library/courses", "library/sheet_music",
    "staging/cwa",
    "library/documents", "library/roms", "library/adult", "library/_review",
]

# --- adult (optional vision classification; separate endpoint so it can stay local) ---
ADULT_LLM = flag("ADULT_LLM", "false")
ADULT_LLM_BASE_URL = env("ADULT_LLM_BASE_URL", "")          # empty = LLM_BASE_URL
ADULT_LLM_API_KEY = env("ADULT_LLM_API_KEY", "")
ADULT_LLM_MODEL = env("ADULT_LLM_MODEL", "")
ADULT_FRAMES = int(env("ADULT_FRAMES", "6"))                 # keyframes per video / images per gallery
ADULT_FRAMES_PER_CALL = int(env("ADULT_FRAMES_PER_CALL", "4"))  # frames per model request; results are merged
ADULT_FRAME_SIZE = int(env("ADULT_FRAME_SIZE", "768"))       # longest side in px sent to the model
ADULT_MIN_VOTES = int(env("ADULT_MIN_VOTES", "1"))           # a tag must be seen in this many requests
ADULT_FOLDERS = flag("ADULT_FOLDERS", "false")               # library/adult/<category>/...
ADULT_TAXONOMY = env("ADULT_TAXONOMY", f"{env('PLUGIN_DIR', '/config/plugins')}/adult/taxonomy.json")
STASH_URL = env("STASH_URL", "").rstrip("/")                 # e.g. http://stash:9999 -> tags pushed to Stash
STASH_API_KEY = env("STASH_API_KEY", "")

DB_PATH = Path(env("DB_PATH", "/config/sorter.db"))
# AI cost tracking (per million tokens, in your currency); 0 for local models
LLM_PRICE_IN = float(env("LLM_PRICE_IN", "0"))
LLM_PRICE_OUT = float(env("LLM_PRICE_OUT", "0"))
LLM_LOG_BODIES = flag("LLM_LOG_BODIES", "true")      # keep prompts/replies (images left out) for troubleshooting
LLM_LOG_DAYS = int(env("LLM_LOG_DAYS", "90"))
LLM_VISION_MODEL = env("LLM_VISION_MODEL", "")       # empty = LLM_MODEL
LLM_TIMEOUT = int(env("LLM_TIMEOUT", "600"))
# Apps people open from the UI ("Open in Jellyfin"); the address as seen from your browser
APP_URL_JELLYFIN = env("APP_URL_JELLYFIN", "").rstrip("/")
APP_URL_STASH = env("APP_URL_STASH", "").rstrip("/")
APP_URL_ABS = env("APP_URL_ABS", "").rstrip("/")
APP_URL_PAPERLESS = env("APP_URL_PAPERLESS", "").rstrip("/")
BEETS_ENABLED = flag("BEETS_ENABLED", "true")
# Music matching chain: album match -> per-track match -> extra catalogues -> AI reads tags/filename
MUSIC_SINGLETONS = flag("MUSIC_SINGLETONS", "true")
MUSIC_ASIS_ALBUMS = flag("MUSIC_ASIS_ALBUMS", "true")   # unmatched but clearly-tagged albums: file whole, by their tags
MUSIC_SOURCES = [s.strip().lower() for s in os.environ.get("MUSIC_SOURCES", "").split(",") if s.strip()]
DISCOGS_TOKEN = os.environ.get("DISCOGS_TOKEN", "")
MUSIC_AI_FALLBACK = flag("MUSIC_AI_FALLBACK", "true")
MUSIC_CATEGORIES = env("MUSIC_CATEGORIES", "inbox").lower()          # inbox (only :categories inboxes) | all
MUSIC_CATEGORY_SOURCE = env("MUSIC_CATEGORY_SOURCE", "content").lower()  # content | folder
MUSIC_TAXONOMY = env("MUSIC_TAXONOMY", f"{env('PLUGIN_DIR', '/config/plugins')}/music/categories.json")
ACOUSTID_API_KEY = env("ACOUSTID_API_KEY", "")
MUSIC_MATCH_MIN = float(env("MUSIC_MATCH_MIN", "80"))          # % beets must reach to file an album unattended
# beets path templates (https://beets.readthedocs.io/en/stable/reference/pathformat.html)
MUSIC_ALBUM_PATH = env("MUSIC_ALBUM_PATH", "$albumartist/$year - $album%aunique{}")
MUSIC_TRACK_NAME = env("MUSIC_TRACK_NAME", "$disc_and_track - $artist - $title%if{$year, ($year)}")
MUSIC_SINGLE_PATH = env("MUSIC_SINGLE_PATH", "$artist/Singles/$artist - $title%if{$year, ($year)}")


def _host_paths() -> list[tuple[str, str]]:
    """HOST_PATHS=/share/Public=/data/public,... : how host paths map into the container, so symlinks
    created on the NAS (pointing at /share/...) can be followed in here."""
    out = []
    for part in os.environ.get("HOST_PATHS", "").split(","):
        if "=" in part:
            host, cont = (x.strip().rstrip("/") for x in part.split("=", 1))
            if host and cont:
                out.append((host, cont))
    return sorted(out, key=lambda hc: -len(hc[0]))


HOST_PATHS = _host_paths()
IGIR_ENABLED = flag("IGIR_ENABLED", "true")
IGIR_DATS = env("IGIR_DATS", "/config/dats")
IGIR_REGIONS = env("IGIR_REGIONS", "EUR,USA,WORLD")
IGIR_LANGUAGES = env("IGIR_LANGUAGES", "EN")
