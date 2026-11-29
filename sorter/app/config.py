import os
from pathlib import Path


def env(k, d=None):
    return os.environ.get(k, d)


def flag(k, d="false"):
    return env(k, d).strip().lower() in ("1", "true", "yes", "on")


DATA = Path(env("DATA_ROOT", "/data"))
INBOX_AUTO = DATA / "inbox" / "auto"
INBOX_ADULT = DATA / "inbox" / "adult"
LIB = DATA / "library"
STAGING = DATA / "staging"
REVIEW = LIB / "_review"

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
ADULT_FOLDERS = flag("ADULT_FOLDERS", "false")               # library/adult/<category>/...
ADULT_TAXONOMY = env("ADULT_TAXONOMY", "/config/adult_taxonomy.json")
STASH_URL = env("STASH_URL", "").rstrip("/")                 # e.g. http://stash:9999 -> tags pushed to Stash
STASH_API_KEY = env("STASH_API_KEY", "")

DB_PATH = Path(env("DB_PATH", "/config/sorter.db"))
BEETS_ENABLED = flag("BEETS_ENABLED", "true")
IGIR_ENABLED = flag("IGIR_ENABLED", "true")
IGIR_DATS = env("IGIR_DATS", "/config/dats")
IGIR_REGIONS = env("IGIR_REGIONS", "EUR,USA,WORLD")
IGIR_LANGUAGES = env("IGIR_LANGUAGES", "EN")
