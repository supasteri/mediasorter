---
title: Cleaning up existing folders
nav_order: 5
---

# Using existing shares and folders

> Everything below can be set in the web UI: inboxes under **Settings → General**, folders on each content type's
> settings page. The `INBOX_*` / `LIBRARY_PATHS` / `paths.json` forms shown here still work and are copied into
> the settings files on first start.

By default everything lives under one share (`MEDIA_ROOT`): `inbox/`, `staging/` and `library/<type>/`.
If your NAS already has a layout you want to keep, point each content type at its existing folder.

## Rules
- **Hardlinks only work inside one share** (on QuTS hero / ZFS and Synology Btrfs every shared folder is its own
  dataset/subvolume). Put each inbox on the **same share** as the library it mostly feeds, so `SORT_MODE=hardlink` is
  instant and uses no extra space. Across shares the sorter falls back to a copy (`HARDLINK_FALLBACK=copy`).
- Keep the adult review folders (`_review/adult_*`) on the same share as the adult library.
- Paths in `INBOX_*` / `LIBRARY_PATHS` / `paths.json` are paths **inside the container**: mount each share, then refer
  to it by its mount point.
- Remember to mount the same folders into the apps that read them (Jellyfin, Audiobookshelf, Stash).

## Example: QNAP with a `Public` share (general media) and a `Multimedia` share (adult)

```
Public/
  Downloads/Complete      <- torrent client output, becomes an inbox (hardlinks keep seeding)
  Multimedia/{Video,Music,Audiobooks,Pictures}
  Books/
  Games/Retro Gaming/
Multimedia/
  New/                    <- adult inbox
  Videos/  Pictures/
```

Sorter service:

```yaml
    volumes:
      - /share/Public:/data/public
      - /share/Multimedia:/data/multimedia
      - /share/Container/mediasorter/sorter:/config
    environment:
      DATA_ROOT: /data/public/Sorter            # staging + general review + default library live here
      INBOX_AUTO: /data/public/Downloads/Complete,/data/public/Sorter/Inbox
      INBOX_ADULT: /data/multimedia/New
```

`/config/paths.json` (same as `LIBRARY_PATHS`, easier to edit):

```json
{
  "movies": "/data/public/Multimedia/Video/Movies",
  "series": "/data/public/Multimedia/Video/TV",
  "documentaries": "/data/public/Multimedia/Video/Documentaries",
  "home_videos": "/data/public/Multimedia/Video/Home Videos",
  "courses": "/data/public/Multimedia/Video/Courses",
  "music": "/data/public/Multimedia/Music",
  "podcasts": "/data/public/Multimedia/Podcasts",
  "audiobooks": "/data/public/Multimedia/Audiobooks",
  "photos": "/data/public/Multimedia/Pictures",
  "ebooks": "/data/public/Books",
  "comics": "/data/public/Books/Comics",
  "sheet_music": "/data/public/Books/Sheet Music",
  "roms": "/data/public/Games/Retro Gaming",
  "software": "/data/public/Software",
  "adult": "/data/multimedia/Videos",
  "adult_pictures": "/data/multimedia/Pictures",
  "_review/adult_flagged": "/data/multimedia/_review/flagged",
  "_review/adult_unclassified": "/data/multimedia/_review/unclassified",
  "_review/adult_disabled": "/data/multimedia/_review/disabled"
}
```

Apps then mount the real folders, e.g. Jellyfin `- /share/Public/Multimedia:/media:ro`, Stash
`- /share/Multimedia:/data/multimedia` with `STASH_STASH=/data/multimedia` (the sorter pushes tags by path, so Stash
must see the files at the **same** path as the sorter).

Check the effective locations at `GET /api/status` (logged in) - it lists every inbox and every type's destination.

## Cleaning up an existing library in place

Point an inbox at the messy folder in **move** mode and send that type to a new clean folder on the same share.
Sorted items leave the messy folder as they go, so whatever remains still needs work, and moves within one
share are instant renames.

```yaml
      INBOX_AUTO: >-
        /data/public/Downloads/Complete=hardlink,
        /data/public/Multimedia/Music=move:categories
      MAX_ITEMS_PER_SCAN: 25
```
```json
  "music": "/data/public/Multimedia (Cleaned)/Music"
```

- `:categories` (music only) keeps each top-level folder as a category: `Music/Soundtracks/...` becomes
  `Music (Cleaned)/Soundtracks/Artist/Year - Album/`. Without it, everything is filed as `Artist/Year - Album/`.
- `:split` makes each entry *inside* a top-level folder its own item, so a huge folder (`Greek` with 60,000
  tracks, `xvideos` with 47,000 clips) goes through one album or one video at a time, and `MAX_ITEMS_PER_SCAN`
  can pace it. Combine with categories: `Music=move:categories:split` keeps `Greek` as the category.
- Use one inbox per content folder (`Multimedia/Music`, `Multimedia/Video/Movies`, ...), not the parent
  `Multimedia`: each item directly inside an inbox is handled as one unit, and folders that contain one of
  your destinations or another inbox are skipped.
- `EXCLUDE=Downloads,*.part,*/incomplete/*` keeps matching names or paths out of every inbox. To skip one
  particular item, right-click it on the Queue page and choose **Ignore permanently** (undo under Settings).
- Do one type at a time, start with `DRY_RUN=true`, and take a snapshot first.
