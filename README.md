# mediasorter

**Website and documentation: https://supasteri.github.io/mediasorter**

Self-hosted sorter for NAS devices. Drop files into an inbox, and mediasorter identifies them, renames them and files them into a library that Jellyfin, Stash, Audiobookshelf and Paperless index. Wherever a model is needed, it calls an **OpenAI-compatible endpoint you choose**: a local LLM (Strata, Ollama, LocalAI, vLLM) or a cloud API (OpenAI, OpenRouter).

## Platforms

| NAS | Status | Install |
|---|---|---|
| **QNAP** (QTS 5 / QuTS hero, Container Station 3) | ready | [`deploy/qnap/docker-compose.yml`](deploy/qnap/docker-compose.yml) |
| Synology (DSM 7.2 Container Manager) | planned | — |
| Unraid (Community Apps) | planned | — |
| TrueNAS SCALE (Apps) | planned | — |
| Any Docker host | works | `docker-compose.yml` (GPU box) |

The image is built for **linux/amd64 and linux/arm64** by GitHub Actions (`.github/workflows/image.yml`) and published to `ghcr.io/supasteri/mediasorter`.

![Overview](docs/screenshots/overview.png)

## Quick start: QNAP

1. Create a shared folder **Media**. All media goes in this one share, because hardlinks can't cross shares.
2. Container Station → Applications → Create. Paste `deploy/qnap/docker-compose.yml`, edit the lines marked `CHANGE`, and delete the optional blocks you don't need. Then Create.
3. Open `http://<nas>:8765` and sign in as `admin`, using `ADMIN_PASSWORD`, or the generated password printed in the container log (Container Station → container → Logs) if you left it empty. It starts in **dry-run** mode. Copy some files into `Media/inbox/auto` (or `Media/inbox/adult`), check the proposed moves, then set `DRY_RUN=false` and redeploy.
4. Set `MODULES` to the features you use, e.g. `video,music,documents`. Files for disabled modules go to `library/_review/<module>_disabled`.

## What goes where

| Media | Identified by | Lands in | Browsed with |
|---|---|---|---|
| Movies / series | guessit → TMDB (title, year, genres, episode names) | `library/movies`, `library/series` | Jellyfin :8096 |
| Documentaries | TMDB genre 99, or LLM fallback | `library/documentaries/{movies,series}` | Jellyfin |
| Unknown video | LLM (filename + ffprobe tags + optional Whisper sample) | `home_videos`, `music_videos` or `_review/video` | Jellyfin |
| Music | beets: AcoustID fingerprint → MusicBrainz (+ Deezer/Spotify/Discogs via `MUSIC_SOURCES`) as albums, then track by track; the AI names what's left from tags and filename (*Unverified*) | `library/music/Artist/Year - Album/`, `Artist/Singles/Title` | Jellyfin |
| Audiobooks | `.m4b`, spoken-word tags or long tracks → tags + folder name → Audible / Open Library → LLM | `library/audiobooks/Author/Series/Vol NN - Title (Year)/` + `metadata.opf` | Audiobookshelf :13378 |
| Ebooks | EPUB/MOBI/AZW3 built-in metadata, PDF ISBN → Open Library / Google Books → LLM | `library/ebooks/Author/Series/Vol NN - Title (Year)/Title - Author.epub` (same folder layout as audiobooks) | Audiobookshelf, or Calibre-Web-Automated (`EBOOK_TARGET=cwa`) |
| Comics | cbz/cbr | `library/comics/Series/` | Audiobookshelf / Kavita / Komga |
| Photos + camera videos | EXIF / QuickTime date (exiftool) → date in the file name; sha1 duplicate check; sidecars move with the photo | `library/photos/YYYY/YYYY-MM/`, `screenshots/`, `_undated/` | Immich (external library), PhotoPrism, QuMagie |
| Podcasts | iTunes podcast flag, Podcast genre, RSS/OPML files, "episode" in names | `library/podcasts/Show/YYYY-MM-DD - Episode.mp3` | Audiobookshelf (podcast library) |
| Courses | folders of ≥4 numbered lesson videos, or course keywords | `library/courses/Course name/` (structure kept) | Jellyfin "home videos" library |
| Software | exe/msi/dmg/pkg/deb/rpm/apk/AppImage/iso; name + version from the file name; sha1 duplicate check | `library/software/<Platform>/<Name>/` | — |
| Sheet music / tabs | MusicXML metadata or `Artist - Title` names (MuseScore, Guitar Pro, MIDI, ABC, LilyPond) | `library/sheet_music/Artist/Title.ext` | — |
| Documents | Paperless OCR (eng+ell) + auto-classifier | `library/documents/Year/Type/Correspondent/` | Paperless :8000 |
| ROMs | sha1 dedupe → igir vs No-Intro/Redump DATs (1G1R) | `library/roms/<DAT name>/` | (add RomM if wanted) |
| Adult | Stash scan + Identify (StashDB / ThePornDB fingerprints) | `library/adult/` | Stash :9999 |

Sorter UI: **http://<box>:8765**. It shows every action with an undo button, plus errors and a "Scan now" button.

## Advanced deployment modes

- **All on the NAS** (recommended): see Quick start. Use [`deploy/qnap/docker-compose.yml`](deploy/qnap/docker-compose.yml); over SSH, `docker compose -f deploy/qnap/docker-compose.yml up -d`. Intel models with `/dev/dri` get QuickSync transcoding in Jellyfin and Stash. On QuTS hero, keep everything in **one** shared folder, because each share is a separate ZFS dataset and hardlinks across them fail.
- **All on a GPU host** (`docker-compose.yml`): the QNAP is NFS storage only, and the GPU is local. Sections 1–2 below apply to this mode.

## GPU box mode: 1. NAS NFS export

1. Control Panel → Network & File Services → NFS Service: enable NFSv4 (and v3).
2. Shared Folders → `Media` → Edit Shared Folder Permission → NFS host access: allow the GPU host's IP, read/write, squash = **no root squash** (or map to the PUID/PGID below).
3. Turn off QNAP's own media indexing on that share if it's running (Multimedia Console). It wastes the NAS CPU.

## GPU box mode: 2. Host

```bash
sudo apt install nfs-common
showmount -e NAS_IP                               # confirm the export path
sudo mkdir -p /mnt/nas/media
echo 'NAS_IP:/Media /mnt/nas/media nfs4 rw,hard,noatime,_netdev 0 0' | sudo tee -a /etc/fstab
sudo mount -a

# folder layout (ONE filesystem, so hardlinks work)
cd /mnt/nas/media
mkdir -p inbox/{auto,adult} staging/{beets,paperless,roms} \
  library/{movies,series,documentaries,home_videos,music_videos,music,audiobooks,ebooks,documents,roms,adult,_review}
```

You also need the NVIDIA driver plus `nvidia-container-toolkit` (for Jellyfin NVENC and the optional CUDA STT).

If you use Strata as the local LLM: start it listening on the Docker bridge, e.g. `./setup.sh --host 0.0.0.0 --api-key <secret>`, and put the same key in `LLM_API_KEY`.

## GPU box mode: 3. Run

```bash
cp .env.example .env        # set TMDB_API_KEY, LLM_API_KEY, PUID/PGID, PAPERLESS_*
sudo mkdir -p /opt/mediasorter && sudo chown $PUID:$PGID /opt/mediasorter
docker compose up -d --build
# optional speech sample for unknown videos:
docker compose --profile stt up -d   # then set STT_BASE_URL=http://speaches:8000/v1
```

1. Leave `DRY_RUN=true`, copy a mixed sample into `inbox/auto`, wait `SETTLE_SECONDS`, and check :8765.
2. When the destinations look right, set `DRY_RUN=false` and run `docker compose up -d`.
3. To control exactly what gets processed, switch off **Process automatically** on the Overview or Queue page (or start with `AUTO_PROCESS=false`). New items then wait on the Queue page; right-click one, or select several, and choose **Process now**. **Pause** stops after the current item.
3. `SORT_MODE=hardlink` (the default) leaves the originals in the inbox, so nothing is lost. Once you trust it, switch to `move`.

## 4. One-time app setup

- **Jellyfin:** libraries on `/data/library/movies`, `series`, `documentaries`, `home_videos`, `music`.
- **Stash:** Settings → Metadata Providers → Stash-box: add StashDB (API key from stashdb.org) and/or ThePornDB. Tasks → Scan (enable *perceptual hashes*) → Identify. Images get organised by gallery/folder. Unmatched items stay untagged for manual tagging. Optional: the community *renamer* plugin, to rename files from the matched metadata.
- **Audiobookshelf:** a book library on `/audiobooks` and an ebook library on `/ebooks`. Use "Match" for Audible/Google metadata.
- **Paperless:** `docker compose run --rm paperless createsuperuser`. Create a few tags and document types and assign about 20 documents by hand; the auto-matcher learns from those. Optional: paperless-gpt for LLM titles and tags via Strata.
- **ROMs:** put No-Intro (datomatic.no-intro.org) and Redump DAT files in `config/dats/`. Without DATs, ROMs wait in `staging/roms`. Exact duplicates go to `_review/duplicates/roms` and are never deleted.

## Choosing where things go

Every content type has its own destination, and you can point any of them at an existing folder or another share. Use `LIBRARY_PATHS` (`movies=/data/x/Movies;ebooks=/data/x/Books`) or the file `/config/paths.json`, which is created on first start. You can list several inboxes in `INBOX_AUTO` and `INBOX_ADULT`, for example a torrent client's `Complete` folder. If source and destination are on different shares, hardlinks fall back to copies. Full example: [docs/guide/existing-shares.md](docs/guide/existing-shares.md).

## Books

- **Sources of identity, in order:** metadata inside the file (EPUB metadata, MOBI header, PDF info + ISBN from the first and last pages, audio tags incl. series/narrator/ASIN) → folder and file names (`Author - Series 03 - Title (Year)`, `Author/Series/03 - Title`) → online lookup → LLM fallback. Results below `MIN_CONFIDENCE` go to `_review/{audiobooks,ebooks}`.
- **One folder can hold many audiobooks:** folders that directly contain audio files are treated as books, and `CD1`/`Disc 2` sub-folders are merged into their parent. Ebooks inside an audiobook folder take that audiobook's identity.
- **Duplicates:** a second copy of the same format goes to `_review/duplicates/ebooks`. Different formats of one book share a folder (`BOOK_KEEP_FORMATS=all`), or only the best one is kept according to `BOOK_FORMAT_PREFERENCE` (`best`).
- **Book or document?** A PDF counts as a book if it has a valid ISBN, or ≥ `BOOK_MIN_PAGES` pages plus an outline or metadata. If unclear, the LLM decides; if there's no LLM, it goes to Paperless.

## Adult content

- **Default:** files from `inbox/adult` go to Stash, which identifies them by fingerprint (StashDB / ThePornDB).
- **`ADULT_LLM=true`:** a vision model looks at `ADULT_FRAMES` keyframes (or sample images from a gallery) and picks labels **only** from `/config/adult_taxonomy.json`. `category`, `format`, `participants` and `setting` take one value; any other group you add (acts, positions, kink, clothing, …) is multi-select. Anything else it returns is dropped. For more accurate labels raise `ADULT_FRAMES` (e.g. 16-20): frames are sent `ADULT_FRAMES_PER_CALL` at a time and the answers merged, so more frames means more requests, not a worse look at each one. `ADULT_MIN_VOTES=2` keeps only tags seen in at least two groups. For a fine-grained starting point copy `defaults/adult_taxonomy.detailed.json` (~330 labels in 18 groups) to `/config/adult_taxonomy.json`. Labels become Stash tags (`category:lesbian`, `pov`, …) once Stash's scan has picked up the file, and with `ADULT_FOLDERS=true` the category also becomes a folder.
- **Use a local vision model** via its own endpoint (`ADULT_LLM_BASE_URL`). OpenAI, Anthropic and most other cloud APIs don't allow this use, and will refuse or may suspend the account.
- **Rules you can't turn off:**
  - No person is identified from their appearance. Performer names come only from file names or Stash's metadata matching.
  - If the model flags possible under-18 or non-consensual content, or returns no clear flag, the item goes to `_review/adult_flagged` with no labels and a warning is logged. Refusals and low-confidence results go to `_review/adult_unclassified`.
  - Keyframes are only held in memory for the request and are never written to disk.
- Items in `inbox/adult` never reach other plugins, and nothing from `inbox/auto` reaches this one.

## Security

- The web UI needs a login: one admin account, a scrypt-hashed password in `/config/auth.json`, and a signed HttpOnly SameSite=Strict session cookie (7 days). Every button that changes something also needs a CSRF token. After 5 failed logins an IP is locked out for 5 minutes.
- Change the password with `docker exec -it <container> python3 -m app.auth set-password`. This signs out all sessions. If `ADMIN_PASSWORD` is set, it is applied again at every start.
- For scripts, set `API_TOKEN` and send `Authorization: Bearer <token>`.
- `AUTH_MODE=none` is only safe behind a reverse proxy that does its own authentication. Don't expose port 8765 to the internet; use a VPN, or HTTPS through a proxy (set `COOKIE_SECURE=true`).
- `/healthz` is the only page that works without logging in, and it reveals nothing.

## Extending

See [PLUGINS.md](PLUGINS.md). Drop a `*.py` file into `/config/plugins/` to add a media type, or to replace a built-in plugin by using its name.

## Routing rules

- Each top-level item in an inbox (a file or folder) is one unit. Every plugin scores the unit and the highest score wins. A folder's type is its dominant content by size, so cover art and NFO files don't count.
- Anything in `inbox/adult` goes to Stash as-is. Nothing in `inbox/auto` is ever routed to Stash.
- Anything below `MIN_CONFIDENCE` goes to `library/_review/<kind>/`.
- Music that nothing matched goes to `_review/music` with the reason. Fix the tags or the name and send it back from the Review page, or run `docker compose exec sorter beet import <path>` to match it interactively.
- Symlinks made on the NAS point at host paths (`/share/Public/...`) that don't exist in the container. Set `HOST_PATHS=/share/Public=/data/public,/share/Multimedia=/data/multimedia` and the sorter follows them.
- Every move or link is logged in SQLite (`/opt/mediasorter/sorter/sorter.db`). Undo works until a downstream tool (beets, Paperless, igir) has consumed the file.
- `GENRE_FOLDERS=true` puts movies and series under their primary TMDB genre. All genres are always recorded in the action log, and Jellyfin reads them from TMDB via the `.nfo` id that gets written.

## Licence

GPL-3.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE) for third-party components.
