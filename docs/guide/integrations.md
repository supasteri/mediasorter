---
title: Connected apps
nav_order: 8
---

# Connected apps

mediasorter files things where your media apps look, and some apps get more than files. Set them up under
**Settings → Connected apps** and the content type pages, then press **Test connections**.

| App or service | What mediasorter does with it | Where | How to get access |
|---|---|---|---|
| **Jellyfin** | files movies, TV, music; "Open in Jellyfin" links | Connected apps → Jellyfin link | the address your browser uses, e.g. `http://nas:8096` |
| **Stash** | sends adult labels as tags; "Open in Stash" links | Connected apps → Stash address + API key | Stash → Settings → Security → API key |
| **Audiobookshelf** | files audiobooks, ebooks, podcasts in its layout | Connected apps → link | the address your browser uses |
| **Paperless-ngx** | hands documents to its consume folder | Documents | point Paperless' consume folder at the sorter's `staging/paperless` |
| **TMDB** | identifies films and TV | Video → TMDB API key | free: themoviedb.org → Settings → API |
| **MusicBrainz** | matches albums (via beets) | always on | no key needed |
| **AcoustID** | identifies tracks by sound | Music → AcoustID key | free: acoustid.org/new-application |
| **Discogs** | extra catalogue, strong for non-English releases | Music → Discogs token, add `discogs` to extra catalogues | discogs.com → Settings → Developers |
| **Open Library / Google Books / Audible** | identify books and audiobooks | Ebooks / Audiobooks | no key needed (Google Books key optional) |
| **igir + DATs** | verifies and renames ROMs | Games | download No-Intro / Redump DATs into the DAT folder |

## Stash in practice

1. In Stash, add your adult library folders (the same paths the sorter uses) and run **Scan** with perceptual
   hashes.
2. Add a scene database under Settings → Metadata Providers → Stash-boxes (StashDB by invite, ThePornDB open).
3. Run **Identify** with tags set to **Merge**, so the sorter's tags are kept alongside the database's.

The sorter pushes tags for each file once Stash has scanned it; until then it retries on every pass.

## Terms of use

The free, self-hosted app uses each service with your own keys for personal use, which these services allow.
Check each service's terms if you use mediasorter commercially.
