---
title: Settings reference
nav_order: 10
---

# Settings reference

Every part of mediasorter has its own settings file. The sorter creates each one on first start, with
every setting listed and explained; values you already had in docker-compose are copied in. Edit a file
by hand or use **Settings** in the web UI: saved changes apply without a restart (except where noted).

A line that is commented out uses the default shown. Delete a value (or click *Use the default*) to
go back to it.

| File | What it covers |
|---|---|
| `/config/general.yaml` | [General](#general) |
| `/config/ai.yaml` | [AI provider](#ai) |
| `/config/integrations.yaml` | [Connected apps](#integrations) |
| `/config/plugins/adult/settings.yaml` | [Adult](#adult) |
| `/config/plugins/video/settings.yaml` | [Video](#video) |
| `/config/plugins/photos/settings.yaml` | [Photos](#photos) |
| `/config/plugins/music/settings.yaml` | [Music](#music) |
| `/config/plugins/podcasts/settings.yaml` | [Podcasts](#podcasts) |
| `/config/plugins/audiobooks/settings.yaml` | [Audiobooks](#audiobooks) |
| `/config/plugins/ebooks/settings.yaml` | [Ebooks](#ebooks) |
| `/config/plugins/courses/settings.yaml` | [Courses](#courses) |
| `/config/plugins/documents/settings.yaml` | [Documents](#documents) |
| `/config/plugins/roms/settings.yaml` | [Games (ROMs)](#roms) |
| `/config/plugins/comics/settings.yaml` | [Comics](#comics) |
| `/config/plugins/software/settings.yaml` | [Software](#software) |
| `/config/plugins/sheetmusic/settings.yaml` | [Sheet music](#sheetmusic) |

<a id="general"></a>
## General

`/config/general.yaml`

Settings that apply to everything.

| Setting | Default | What it does |
|---|---|---|
| `inboxes` | `(none)` | Folders the sorter takes new items from, one per line: path=mode:options, e.g. /data/public/Downloads/Complete=hardlink /data/public/Multimedia/Music=move:categories:split Modes: hardlink, move, copy. Options: categories, split. Paths must be inside a mounted share. <br><sub>was `INBOX_AUTO`</sub> |
| `adult_inboxes` | `(none)` | Inboxes for adult content (labelled by the adult plugin, kept apart from everything else). Same format. <br><sub>was `INBOX_ADULT`</sub> |
| `data_root` | `/data` | Where the sorter keeps staging, its default library and review folders. **Needs a restart.** <br><sub>was `DATA_ROOT`</sub> |
| `dry_run` | `True` | Dry run: show what would happen without moving anything. <br><sub>was `DRY_RUN`</sub> |
| `scan_interval` | `300` | Seconds between inbox scans. <br><sub>was `SCAN_INTERVAL`</sub> |
| `settle_seconds` | `120` | Wait until an item hasn't changed for this long (still copying). <br><sub>was `SETTLE_SECONDS`</sub> |
| `max_items_per_scan` | `0` | Process at most this many items per inbox per scan (0 = no limit). <br><sub>was `MAX_ITEMS_PER_SCAN`</sub> |
| `min_confidence` | `0.7` | Below this AI confidence an item goes to review. <br><sub>was `MIN_CONFIDENCE`</sub> |
| `exclude` | `(none)` | Never pick up names or paths matching these patterns (* and ?). <br><sub>was `EXCLUDE`</sub> |
| `sort_mode` | `hardlink` | Default way to take items from an inbox (each inbox can override it). One of: hardlink, move, copy. <br><sub>was `SORT_MODE`</sub> |
| `hardlink_fallback` | `copy` | When a hardlink is impossible (different shares): copy, or stop. One of: copy, error. <br><sub>was `HARDLINK_FALLBACK`</sub> |
| `destination_review` | `/data/library/_review` | Folder for items that need a look. Must be inside a share mounted into the container. |

<a id="ai"></a>
## AI provider

`/config/ai.yaml`

Every plugin that needs AI uses this endpoint.

| Setting | Default | What it does |
|---|---|---|
| `base_url` | `http://host.docker.internal:8080/v1` | OpenAI-compatible endpoint: Strata, LocalAI, Ollama, vLLM, LM Studio, or a cloud API (https://api.openai.com/v1). <br><sub>was `LLM_BASE_URL`</sub> |
| `api_key` | `none` | API key for the endpoint. <br><sub>was `LLM_API_KEY`</sub> |
| `model` | `default` | Model for text tasks (classifying, naming). <br><sub>was `LLM_MODEL`</sub> |
| `vision_model` | `(empty)` | Model for images (adult labelling, photos). Empty = the text model. <br><sub>was `LLM_VISION_MODEL`</sub> |
| `stt_base_url` | `(empty)` | Optional speech-to-text endpoint (Whisper, OpenAI-compatible) for spoken audio. <br><sub>was `STT_BASE_URL`</sub> |
| `stt_model` | `Systran/faster-whisper-large-v3` | Speech-to-text model. <br><sub>was `STT_MODEL`</sub> |
| `timeout` | `600` | Seconds to wait for one AI reply. <br><sub>was `LLM_TIMEOUT`</sub> |
| `price_in` | `0.0` | Cost per million input tokens (your currency), for the usage page. 0 for local. <br><sub>was `LLM_PRICE_IN`</sub> |
| `price_out` | `0.0` | Cost per million output tokens. <br><sub>was `LLM_PRICE_OUT`</sub> |
| `log_bodies` | `True` | Keep each prompt and reply (images left out) in the AI log. <br><sub>was `LLM_LOG_BODIES`</sub> |
| `log_days` | `90` | Delete AI log entries older than this. <br><sub>was `LLM_LOG_DAYS`</sub> |

<a id="integrations"></a>
## Connected apps

`/config/integrations.yaml`

Apps the sorter hands things to or links to.

| Setting | Default | What it does |
|---|---|---|
| `stash_url` | `(empty)` | Stash, as the sorter reaches it (e.g. http://192.168.1.10:9999). Adult labels are pushed there as tags. <br><sub>was `STASH_URL`</sub> |
| `stash_api_key` | `(empty)` | Stash > Settings > Security > API key. <br><sub>was `STASH_API_KEY`</sub> |
| `jellyfin_link` | `(empty)` | Jellyfin address as your browser reaches it, for 'Open in Jellyfin' links. <br><sub>was `APP_URL_JELLYFIN`</sub> |
| `stash_link` | `(empty)` | Stash address for 'Open in Stash' links. <br><sub>was `APP_URL_STASH`</sub> |
| `audiobookshelf_link` | `(empty)` | Audiobookshelf address for links. <br><sub>was `APP_URL_ABS`</sub> |
| `paperless_link` | `(empty)` | Paperless-ngx address for links. <br><sub>was `APP_URL_PAPERLESS`</sub> |

<a id="adult"></a>
## Adult

`/config/plugins/adult/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle adult at all. |
| `destination_adult` | `/data/library/adult` | Folder for adult videos. Must be inside a share mounted into the container. |
| `destination_adult_pictures` | `/data/library/adult_pictures` | Folder for adult pictures. Must be inside a share mounted into the container. |
| `destination_review_adult_flagged` | `/data/library/_review/adult_flagged` | Folder for quarantined (flagged) items. Must be inside a share mounted into the container. |
| `destination_review_adult_unclassified` | `/data/library/_review/adult_unclassified` | Folder for unclassified adult items. Must be inside a share mounted into the container. |
| `destination_review_adult_disabled` | `/data/library/_review/adult_disabled` | Folder for adult items while labelling is off. Must be inside a share mounted into the container. |
| `vision` | `False` | Label adult media with the AI (frames are sent only to the AI endpoint). <br><sub>was `ADULT_LLM`</sub> |
| `endpoint` | `(empty)` | A separate OpenAI-compatible endpoint just for adult labelling. Empty = the AI provider's. <br><sub>was `ADULT_LLM_BASE_URL`</sub> |
| `api_key` | `(empty)` | Key for that separate endpoint. <br><sub>was `ADULT_LLM_API_KEY`</sub> |
| `model` | `(empty)` | Vision model for adult labelling. Empty = the AI provider's vision model. <br><sub>was `ADULT_LLM_MODEL`</sub> |
| `frames` | `6` | Frames taken from each video (more = better coverage, slower). <br><sub>was `ADULT_FRAMES`</sub> |
| `frames_per_call` | `4` | Frames per AI request; the answers are merged. <br><sub>was `ADULT_FRAMES_PER_CALL`</sub> |
| `frame_size` | `768` | Longest side of each frame in pixels. <br><sub>was `ADULT_FRAME_SIZE`</sub> |
| `min_votes` | `1` | Default number of requests that must agree on a tag (per-group values in the taxonomy file win). <br><sub>was `ADULT_MIN_VOTES`</sub> |
| `folders` | `False` | File into a folder per category (straight, group, ...). <br><sub>was `ADULT_FOLDERS`</sub> |
| `taxonomy_file` | `/config/plugins/adult/taxonomy.json` | The labels the AI may use. <br><sub>was `ADULT_TAXONOMY`</sub> |

<a id="video"></a>
## Video

`/config/plugins/video/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle video at all. |
| `destination_movies` | `/data/library/movies` | Folder for movies. Must be inside a share mounted into the container. |
| `destination_series` | `/data/library/series` | Folder for tv shows. Must be inside a share mounted into the container. |
| `destination_documentaries` | `/data/library/documentaries` | Folder for documentaries. Must be inside a share mounted into the container. |
| `destination_home_videos` | `/data/library/home_videos` | Folder for home videos. Must be inside a share mounted into the container. |
| `destination_music_videos` | `/data/library/music_videos` | Folder for music videos. Must be inside a share mounted into the container. |
| `tmdb_api_key` | `(empty)` | TMDB API key (free: themoviedb.org/settings/api). Used to identify films and series and fetch posters. <br><sub>was `TMDB_API_KEY`</sub> |
| `tmdb_language` | `en-US` | Language for titles from TMDB, e.g. en-US, el-GR. <br><sub>was `TMDB_LANGUAGE`</sub> |
| `genre_folders` | `False` | File films into a folder per genre. <br><sub>was `GENRE_FOLDERS`</sub> |

<a id="photos"></a>
## Photos

`/config/plugins/photos/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle photos at all. |
| `destination_photos` | `/data/library/photos` | Folder for photos. Must be inside a share mounted into the container. |

<a id="music"></a>
## Music

`/config/plugins/music/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle music at all. |
| `destination_music` | `/data/library/music` | Folder for music. Must be inside a share mounted into the container. |
| `categories` | `inbox` | Which music gets a category folder (Greek, Soundtracks, ...): only from inboxes with :categories, or all music. One of: inbox, all. <br><sub>was `MUSIC_CATEGORIES`</sub> |
| `category_source` | `content` | How the category is decided: from each album's content (tags, length, fingerprint, AI), or simply the folder it came from. One of: content, folder. <br><sub>was `MUSIC_CATEGORY_SOURCE`</sub> |
| `categories_file` | `/config/plugins/music/categories.json` | The categories and what each means (the AI chooses from these). Edit the file to add or rename categories. <br><sub>was `MUSIC_TAXONOMY`</sub> |
| `match_min` | `80.0` | How good (%) a MusicBrainz match must be to file an album unattended. <br><sub>was `MUSIC_MATCH_MIN`</sub> |
| `album_path` | `$albumartist/$year - $album%aunique{}` | Album folder (beets template). <br><sub>was `MUSIC_ALBUM_PATH`</sub> |
| `track_name` | `$disc_and_track - $artist - $title%if{$year, ($year)}` | Track file name (beets template). <br><sub>was `MUSIC_TRACK_NAME`</sub> |
| `single_path` | `$artist/Singles/$artist - $title%if{$year, ($year)}` | Path for single tracks (beets template). <br><sub>was `MUSIC_SINGLE_PATH`</sub> |
| `asis_albums` | `True` | File albums beets can't match but that are clearly one album by their own tags, whole, instead of track by track. <br><sub>was `MUSIC_ASIS_ALBUMS`</sub> |
| `singletons` | `True` | Try to match leftover tracks one by one. <br><sub>was `MUSIC_SINGLETONS`</sub> |
| `ai_fallback` | `True` | Let the AI name tracks nothing else matched (filed as Artist/Singles, marked Unverified). <br><sub>was `MUSIC_AI_FALLBACK`</sub> |
| `sources` | `(none)` | Extra catalogues for beets: deezer, spotify, discogs. <br><sub>was `MUSIC_SOURCES`</sub> |
| `discogs_token` | `(empty)` | Discogs token (discogs.com > Settings > Developers). Much better for Greek and other non-English releases. <br><sub>was `DISCOGS_TOKEN`</sub> |
| `acoustid_api_key` | `(empty)` | AcoustID key (free: acoustid.org/new-application). Identifies tracks by their sound when classifying. <br><sub>was `ACOUSTID_API_KEY`</sub> |
| `beets` | `True` | Use beets for matching (turn off to only categorise and stage). <br><sub>was `BEETS_ENABLED`</sub> |

<a id="podcasts"></a>
## Podcasts

`/config/plugins/podcasts/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle podcasts at all. |
| `destination_podcasts` | `/data/library/podcasts` | Folder for podcasts. Must be inside a share mounted into the container. |

<a id="audiobooks"></a>
## Audiobooks

`/config/plugins/audiobooks/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle audiobooks at all. |
| `destination_audiobooks` | `/data/library/audiobooks` | Folder for audiobooks. Must be inside a share mounted into the container. |
| `audible_region` | `com` | Audible region for lookups (com, co.uk, de, ...); empty disables. <br><sub>was `AUDIBLE_REGION`</sub> |

<a id="ebooks"></a>
## Ebooks

`/config/plugins/ebooks/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle ebooks at all. |
| `destination_ebooks` | `/data/library/ebooks` | Folder for ebooks. Must be inside a share mounted into the container. |
| `min_pages` | `80` | PDFs shorter than this are treated as documents. <br><sub>was `BOOK_MIN_PAGES`</sub> |
| `format_preference` | `epub, azw3, mobi, pdf` | Preferred formats, best first. <br><sub>was `BOOK_FORMAT_PREFERENCE`</sub> |
| `keep_formats` | `all` | Keep every format of a book, or only the best one. One of: all, best. <br><sub>was `BOOK_KEEP_FORMATS`</sub> |
| `target` | `library` | File into the library, or hand over to Calibre-Web-Automated. One of: library, cwa. <br><sub>was `EBOOK_TARGET`</sub> |
| `online_lookup` | `True` | Look books up on Open Library / Google Books. <br><sub>was `BOOK_LOOKUP`</sub> |
| `google_books_api_key` | `(empty)` | Optional Google Books key (more lookups per day). <br><sub>was `GOOGLE_BOOKS_API_KEY`</sub> |

<a id="courses"></a>
## Courses

`/config/plugins/courses/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle courses at all. |
| `destination_courses` | `/data/library/courses` | Folder for courses. Must be inside a share mounted into the container. |

<a id="documents"></a>
## Documents

`/config/plugins/documents/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle documents at all. |

<a id="roms"></a>
## Games (ROMs)

`/config/plugins/roms/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle games (roms) at all. |
| `destination_roms` | `/data/library/roms` | Folder for roms. Must be inside a share mounted into the container. |
| `igir` | `True` | Use igir with DAT files to verify, rename and de-duplicate. <br><sub>was `IGIR_ENABLED`</sub> |
| `dats` | `/config/dats` | Folder with No-Intro / Redump DAT files. <br><sub>was `IGIR_DATS`</sub> |
| `regions` | `EUR,USA,WORLD` | Preferred regions, best first. <br><sub>was `IGIR_REGIONS`</sub> |
| `languages` | `EN` | Preferred languages. <br><sub>was `IGIR_LANGUAGES`</sub> |

<a id="comics"></a>
## Comics

`/config/plugins/comics/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle comics at all. |
| `destination_comics` | `/data/library/comics` | Folder for comics. Must be inside a share mounted into the container. |

<a id="software"></a>
## Software

`/config/plugins/software/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle software at all. |
| `destination_software` | `/data/library/software` | Folder for software. Must be inside a share mounted into the container. |

<a id="sheetmusic"></a>
## Sheet music

`/config/plugins/sheetmusic/settings.yaml`

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `True` | Handle sheet music at all. |
| `destination_sheet_music` | `/data/library/sheet_music` | Folder for sheet music. Must be inside a share mounted into the container. |
