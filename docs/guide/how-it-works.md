---
title: How it works
nav_order: 3
---

# How it works

![Architecture](../assets/diagrams/architecture.svg)

mediasorter is one container on your NAS. It watches **inboxes**, keeps a **queue** of everything it finds, hands
each item to the **plugin** for its content type, and files the result into your **library** folders, which your
media apps read. Online catalogues are always tried first; the AI is only asked when they can't tell.

## The life of one item

![Lifecycle of an item](../assets/diagrams/lifecycle.svg)

1. **Found.** Each scan (every 5 minutes by default, or *Scan now*) lists the top-level entries of every inbox.
   An entry that is still changing is left alone until it has been quiet for `settle_seconds`.
2. **Waiting or queued.** With *Process automatically* on, it's queued straight away; otherwise it waits on the
   Queue page for you.
3. **Identified.** The router asks every plugin how sure it is that the item is theirs (a video, an album, a book...)
   and the most confident one handles it. The plugin works out the proper name using its own sources.
4. **Filed or staged.** Most plugins file directly into the library. Music, games and documents are *staged* for a
   finishing tool (beets, igir, Paperless) that runs right after.
5. **Review.** Anything not certain enough goes to a review folder with the reason, never to a wrong place.

## Plugins

Each content type is a plugin with three parts: **match** (is this mine?), **handle** (identify and file it) and an
optional **batch** step (run a finishing tool). Every plugin has its own settings file and settings page. You can
switch any of them off, and add your own: see [Writing a plugin](plugins.md).

## Moving, linking or copying

Each inbox has a mode:

| Mode | What happens | Use it for |
|---|---|---|
| `hardlink` | A second name for the same file; no extra space, the original stays | Torrent downloads that must keep seeding |
| `move` | The file is moved | Drop folders, cleaning up old collections |
| `copy` | A full copy | When you want the original untouched |

Hardlinks only work **within one shared folder** (on QuTS hero and Synology Btrfs each share is its own filesystem).
Across shares, mediasorter falls back to a copy.

## Safety

- **Dry run** first: nothing moves until you switch it off.
- **Undo** on every Activity card puts the file back, following it through staging if needed.
- **Review instead of guessing:** low-confidence results are set aside.
- **Adult content is walled off:** it only comes from adult inboxes, only goes to adult folders, and anything the
  model flags as doubtful is quarantined.
