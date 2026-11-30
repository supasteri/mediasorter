---
title: Inboxes
nav_order: 4
---

# Inboxes

An inbox is a folder mediasorter takes items from. Set them under **Settings → General → Inboxes** (and
*Adult inboxes*), one per line:

```
/data/public/Downloads/Complete=hardlink
/data/public/Sorter/Inbox=move
/data/public/Multimedia/Music=move:categories:split
```

Each line is `path=mode:options`.

| Part | Values | Meaning |
|---|---|---|
| path | a folder inside a mounted share | where to look (paths as the container sees them) |
| mode | `hardlink`, `move`, `copy` | how items leave the inbox (see [How it works](how-it-works.md#moving-linking-or-copying)) |
| `categories` | option | music: keep the top-level folders as categories (now decided by content; the folder is a hint) |
| `split` | option | treat each entry **inside** a top-level folder as its own item |

## What counts as one item

Only the **top-level entries** of an inbox are items, and each is handled whole. A folder called `Some Album` is
one item; a folder called `Greek` holding 5,000 albums is also one item, unless you add `split`:

| Inbox line | Items |
|---|---|
| `Music=move` | `Greek` (all 5,000 albums at once) |
| `Music=move:split` | `Greek/Album 1`, `Greek/Album 2`, ... one each |

Use `split` for big folders so they go through gradually (with *Max items per scan* as the pace).

## Folders that are skipped automatically

- a folder that **is** one of your destinations, or **contains** one (so you can't feed the library to itself)
- another inbox inside this one (e.g. `Downloads/Complete/Porn` as an adult inbox inside `Downloads/Complete`)
- NAS system folders: `@Recycle`, `@eaDir`, `#recycle`, anything starting with `.`
- anything matching **Settings → General → Exclude** (e.g. `*.part`, `*/incomplete/*`)
- items you **Ignore permanently** from the Queue page (undo under Settings → Status)

## One general inbox is enough

mediasorter decides the type itself, so you don't need an inbox per type. Add separate inboxes only when they
need different handling (a hardlink downloads folder vs a move drop folder), when you're cleaning up an existing
collection in place ([see how](existing-shares.md)), and for adult content, which always has its own.

## Symlinks made on the NAS

A symlink created on a QNAP points at `/share/...`, which doesn't exist inside the container. Set
`HOST_PATHS=/share/Public=/data/public,/share/Multimedia=/data/multimedia` in the compose file and mediasorter
follows them; in move inboxes it moves the real folder and removes the link.
