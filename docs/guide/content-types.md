---
title: Content types
nav_order: 6
---

# Content types

Each content type is a plugin with its own settings page. Turn off what you don't use (**Enabled** on its page).
Folder paths below are the defaults; each is changeable.

## Movies, TV and other video

- **Identified by:** the release name (guessit), then **TMDB** for title, year, episode names and genres. Unknown
  videos are described to the AI from the file name, stream tags and optionally a short speech transcript.
- **Filed as:** `Movies/Title (Year)/Title (Year).mkv`, `TV Shows/Show (Year)/Season 01/Show - S01E04 - Episode.mkv`;
  documentaries, home videos and music videos to their own folders.
- **Needs:** a free [TMDB key](https://www.themoviedb.org/settings/api). **Read by:** Jellyfin.

## Music

![Music pipeline](../assets/diagrams/music.svg)

- **Category** (Greek, English, Soundtracks, Spoken Word, Ringtones...) is decided per album or track from its
  content; the list and the meaning of each category is the *categories file* on the Music settings page.
- **Matched by** beets: MusicBrainz and AcoustID fingerprints, plus Discogs, Deezer, Spotify if enabled. Albums at
  80 % match or better are filed automatically.
- **Filed as:** `Music/<Category>/Artist/Year - Album/01 - Artist - Title (Year).ext`; singles in
  `Artist/Singles/`. Templates are editable.
- **Needs:** nothing; an [AcoustID key](https://acoustid.org/new-application) and a
  [Discogs token](https://www.discogs.com/settings/developers) improve results. **Read by:** Jellyfin.

## Audiobooks and ebooks

- **Identified by:** embedded metadata (EPUB, MOBI/AZW3, M4B tags), ISBNs inside PDFs, folder names like
  `Author - Series 03 - Title`, then Open Library, Google Books and Audible; the AI as a last resort.
- **Filed as:** `Author/[Series/][Vol NN - ]Title (Year)/Title - Author.epub`, the layout Audiobookshelf expects.
  Several formats of one book are kept together (or only the best one).
- **Read by:** Audiobookshelf, or Calibre-Web-Automated for ebooks.

## Photos and camera videos

- **Filed by** the date taken (EXIF / QuickTime), into `Pictures/YYYY/YYYY-MM/`; screenshots and undated files
  separately. Sidecar files (.xmp, .aae) move with their photo; exact duplicates are skipped.
- **Read by:** Immich (external library), PhotoPrism, QuMagie.

## Documents

Handed to **Paperless-ngx** for OCR and classification (its consume folder). Short PDFs are documents; long ones
with an ISBN are books.

## Games (ROMs)

Verified against **No-Intro / Redump DAT** files with igir, renamed to the DAT name, one good copy per game
(1G1R) by your preferred regions. Put DAT files in the *DAT folder*. **Read by:** RomM or your emulator front-end.

## Podcasts, courses, comics, software, sheet music

| Type | Recognised by | Filed as |
|---|---|---|
| Podcasts | podcast tags, genre, RSS/OPML, "episode" names | `Podcasts/Show/YYYY-MM-DD - Episode.mp3` |
| Courses | folders of numbered lesson videos | `Courses/Course name/` (order kept) |
| Comics | cbz, cbr | `Comics/Series/` |
| Software | installers and images | `Software/<Platform>/<Name>/` |
| Sheet music | MusicXML, Guitar Pro, MIDI, MuseScore... | `Sheet Music/Artist/Title.ext` |

## Adult

Kept entirely separate: only items from **adult inboxes** go here, and only into adult folders.

- **Labelled by** a vision model you choose (frames from each video are sent to it). Labels come only from the
  *taxonomy file* you control, from broad categories to specific acts, positions and kinks.
- **Safety:** if the model thinks anyone could be under 18, or the content could be non-consensual or hidden-camera,
  the item is quarantined, never filed. A missing answer counts as a flag.
- **Stash:** labels are sent to Stash as tags; Stash's own Identify (StashDB, ThePornDB) adds performers and studios.
- Frames are only sent to the endpoint you configure; use a local model to keep them at home.
