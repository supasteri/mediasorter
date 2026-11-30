# Changelog

## [Unreleased]

### Added
- Website and documentation at https://supasteri.github.io/mediasorter (built from `docs/` by GitHub Pages): a landing page, architecture, item lifecycle and music pipeline diagrams, and guide pages for getting started, how it works, inboxes, cleaning up existing folders, content types, the AI provider and usage log, connected apps, the web UI, the settings reference, troubleshooting and writing plugins.
- A **Help** link in the sidebar and a **?** next to each page title, linking to the matching documentation page.

### Added
- **Settings per plugin.** Every content type has its own commented settings file (`/config/plugins/<name>/settings.yaml`); the sorter-wide ones are `/config/general.yaml` (inboxes, dry run, scanning), `/config/ai.yaml` and `/config/integrations.yaml`. On first start each file is written with every setting explained, and values already set in docker-compose or `paths.json` are copied in. **Settings** in the web UI is now a form per file with *Test connections* where it applies; saves keep the file's comments and apply without a restart (the data folder asks for a restart, with a button). Mounted folders are listed read-only. Generated reference: `docs/guide/settings.md`.
- **AI provider** settings: one OpenAI-compatible endpoint for everything (text and vision model, optional speech-to-text, timeout, prices).
- **AI usage** page: every AI request is logged with plugin, purpose, item, model, time, tokens, estimated cost and errors, plus the prompt and reply with images left out (`log_bodies`, kept `log_days`). Totals for today / 7 / 30 days, per day, per plugin, purpose and model; open any request to see it in full.
- Plugins can declare `SETTINGS` (see PLUGINS.md).

### Added
- Library has a **Folders** view next to the covers: browse each type's folder exactly as on disk, with breadcrumbs, and search a folder and everything below it by name (all words must match, path included). The choice is remembered.

### Fixed
- An album beets can't match but that is clearly one album by its own tags (one album name on most tracks) is now filed whole by those tags (`MUSIC_ASIS_ALBUMS`, on by default) instead of being matched track by track and scattered across each artist's Singles folder.

### Fixed
- Items left in staging (for example after a restart during music matching) are now finished on the next scan; before, the batch tools only ran in a cycle that processed a new item, so leftovers could sit in staging indefinitely.

### Changed
- Music file names include the artist and year: `01 - Nancy Sinatra - Bang Bang (2003).m4a`; singles `Artist/Singles/Artist - Title (Year)`; various-artists albums under `Various Artists/`. Change with `MUSIC_ALBUM_PATH`, `MUSIC_TRACK_NAME`, `MUSIC_SINGLE_PATH` (beets templates).
- Albums are filed unattended at **80 %** match or better (`MUSIC_MATCH_MIN`), and a rip missing a track can still match. Before, beets' near-perfect default rejected e.g. Kill Bill Vol. 1 at 82.5 % over typographic apostrophes and one missing track. These settings live in `/config/beets/sorter-overlay.yaml`, layered over your own beets `config.yaml`.

### Changed
- Music categories are decided from each album's or track's **content**, not the folder it came from: tags, durations, file names, the AI's knowledge of artists, an AcoustID fingerprint match (`ACOUSTID_API_KEY`) and, for speech, a 30-second transcript (`STT_BASE_URL`). The folder is only a hint. Mixed folders are split: a full-length Greek song in `Ringtones` goes to `Greek`, a sermon to `Spoken Word`. Categories and their meanings live in `music_taxonomy.json` (copy from `defaults/`). Without the AI, safe rules (Greek script, clips of 40 s or less) and then the folder name are used; `MUSIC_CATEGORY_SOURCE=folder` restores the old behaviour. `MUSIC_CATEGORIES=all` categorises music from every inbox, not just `:categories` ones. The details panel shows the category, who decided it and why.
- Undo of a move that has since moved on (staging, then review) brings the file back from where it ended up.

### Added
- Inbox option `:split`: each entry inside a top-level folder is its own queue item (one video, one album), so very large folders can be worked through gradually. With `:categories` the top-level folder stays the music category.
- `EXCLUDE` patterns (names or paths, `*`/`?`) are never picked up from any inbox, and **Ignore permanently** on the Queue page skips one item for good; both are listed under Settings, where ignoring can be undone.

### Changed
- A top-level inbox folder that contains another inbox is now skipped like one that contains a destination, instead of being swallowed whole. Queue entries that stop being inbox items (excluded, or inbox options changed) are retired from the list.

### Added
- **Folders** page: your inboxes, library folders, review folders and staging, browsed exactly as they are on disk. Each entry shows what the sorter did with it: in an inbox, where it went (followed through staging to its final place) and its queue status; in a destination, when it was filed and from where. Click a mark to open the details. Activity details gain "Show in folder" and "Show where it came from".

### Fixed
- Adult thumbnails on the Queue page are blurred like everywhere else unless "Show adult previews" is on.

### Changed
- Adult category is decided for the whole video, not by majority of frame groups: "other" (intro, interview) only wins when nothing else was seen, and the most specific category seen wins (an FFM threesome with girl-girl moments is `group`, not `lesbian`). `trans`/`bisexual` need two groups agreeing. Participants ties go to the larger count.
- The taxonomy file can explain labels to the model (`_help`) and require more agreement per group (`_min_votes`, e.g. `{"body": 2}` drops body/clothing tags only one frame group saw). The detailed taxonomy ships with both.

### Added
- Progress for the item being sorted: the Queue page shows the current step (frames being extracted, AI labelling 3 of 5, TMDB lookup, moving into place) with a bar, time so far and an estimate, updated every 1.5 s. The Overview shows the step too, and what the post-processing tools (beets etc.) are doing between items.

### Fixed
- The empty yellow selection bar showing on the Queue page with nothing selected.

### Changed
- Adult labelling: frames go to the model in groups of `ADULT_FRAMES_PER_CALL` (default 4) and the answers are merged (single-choice by vote, tags kept when seen in `ADULT_MIN_VOTES` groups). A safety flag from any group still quarantines. Frames are sent sharper (`ADULT_FRAME_SIZE`, default 768 px), the filename is given as context, answers are matched case- and spacing-insensitively, and a missing category no longer sends an otherwise well-labelled item to review. The model's raw replies are kept in the activity details.

### Fixed
- Music: beets 2.4+ only queries MusicBrainz when `musicbrainz` is in its plugin list, which the default config didn't have, so almost nothing matched. The sorter now always adds it.

### Added
- Music matching chain: album match, then track-by-track (`MUSIC_SINGLETONS`), then the AI names what's left from its tags and filename (`MUSIC_AI_FALLBACK`), filed as `Artist/Singles/Title` and marked *Unverified*; only what still fails goes to review. Extra catalogues via `MUSIC_SOURCES=deezer,spotify,discogs` (Discogs needs `DISCOGS_TOKEN`).
- `HOST_PATHS=/share/Public=/data/public,...`: symlinks made on the NAS (pointing at host paths) are followed inside the container. In move inboxes the real folder is moved and the link removed.
- Processing queue: every inbox item now has a status (copying, waiting, queued, processing, done, needs a look, failed, on hold, gone), shown on a new **Queue** page. Turn off "Process automatically" (or set `AUTO_PROCESS=false`) and new items wait until you right-click them, or select several, and choose **Process now**. Items can be put on hold, released, taken out of the queue, retried and removed from the list. **Pause** stops the worker after the current item. The overview shows what's being sorted right now.
- Music categories: `INBOX_AUTO=/data/Music=move:categories` keeps each top-level folder (Soundtracks, Game Soundtracks, ...) as a category, so beets files into `<music>/<Category>/Artist/Year - Album/`, and unmatched items go to `_review/music/<Category>/`.
- Loose tracks are grouped into albums by their album tag before matching (beets `--group-albums`).
- Per-inbox sort mode: `INBOX_AUTO=/path/a=hardlink,/path/b=move` (downloads keep seeding, cleanup inboxes empty as they go).
- `MAX_ITEMS_PER_SCAN` limits how many items each inbox handles per scan, for working through a big existing library gradually.
- Music that beets can't match no longer sits silently in staging: it goes to `_review/music` with a reason.
- Destinations, review and staging folders inside an inbox are never picked up as inbox items, so a messy library folder can be its own cleanup inbox.
- New web UI: an overview showing inboxes, sorter state and destinations; an activity contact sheet with thumbnails (TMDB posters, video frames, covers, photos) and a detail panel with undo; a review queue with reasons and "send back to inbox"; a read-only library browser with "Open in Jellyfin/Stash/Audiobookshelf/Paperless" links (`APP_URL_*`); and a settings view. Adult previews are blurred unless you turn them on. Light and dark themes, works on mobile, no external CDNs.
- Thumbnail service (`/config/thumbs` cache): video frames, images, EPUB/CBZ covers, embedded album art, first page of PDFs (poppler).
- Per-type destinations: `LIBRARY_PATHS` / `/config/paths.json` let every content type (and the adult review folders) live in any folder or share.
- Multiple inboxes: `INBOX_AUTO` and `INBOX_ADULT` accept comma-separated lists.
- Adult picture sets go to their own `adult_pictures` destination.
- `/api/status` lists the effective inbox and library locations.

### Fixed
- Hardlink mode across shares/filesystems failed with EXDEV; it now falls back to a copy (`HARDLINK_FALLBACK=copy|error`).
- Symlinks whose target isn't visible inside the container (e.g. pointing at an unmounted share) no longer fail the item: dangling links inside folders are skipped, and a dangling top-level link is reported once with a clear message.
- An inbox nested inside another inbox (e.g. `Downloads/Complete/Porn` as adult inbox inside `Downloads/Complete`) is no longer picked up by the parent inbox.

## [0.1.0-rc.1] - 2026-11-29

First public release candidate. QNAP (Container Station) is the first supported platform.

### Added
- Inbox → identify → rename → library pipeline with dry run, hardlink/move/copy, action log and undo.
- Plugin architecture (`/config/plugins/*.py`, `mediasorter.plugins` entry points) with 14 built-ins:
  video, photos, music, podcasts, audiobooks, ebooks, comics, courses, documents, ROMs, software,
  sheet music, adult (separate inbox), fallback.
- Any OpenAI-compatible AI backend (local or cloud) for fallback identification; separate endpoint for
  optional adult vision labelling with mandatory safety quarantine.
- Books: EPUB/MOBI/PDF/audio-tag metadata, ISBN detection, Audible / Open Library / Google Books lookups,
  Audiobookshelf-compatible layout, format-aware duplicate handling.
- Built-in web UI login (scrypt, signed sessions, CSRF, brute-force lockout) and API tokens.
- Multi-arch image (linux/amd64, linux/arm64) on GHCR; CI runs the test suite before publishing.
