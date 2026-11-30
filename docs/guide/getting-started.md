---
title: Getting started
nav_order: 2
---

# Getting started

This takes about 15 minutes on a QNAP with Container Station. Any machine that runs Docker works the same way.

## What you need

- A NAS (or server) with Docker. QNAP QTS 5 / QuTS hero with **Container Station 3** is tested.
- Your media on one or more shared folders.
- Optional: an AI endpoint. A PC with a GPU running Strata, Ollama, LocalAI or LM Studio, or a cloud key
  (OpenAI, OpenRouter). Without one, mediasorter still sorts everything the online catalogues recognise.
- Optional: free API keys for [TMDB](https://www.themoviedb.org/settings/api) (films and TV) and
  [AcoustID](https://acoustid.org/new-application) (music fingerprints).

## 1. Create the container

1. In Container Station: **Applications → Create**, name it `mediasorter`.
2. Paste [`deploy/qnap/docker-compose.yml`](https://github.com/supasteri/mediasorter/blob/main/deploy/qnap/docker-compose.yml).
3. Change the lines marked `CHANGE`:
   - `user:` your UID:GID (`id <user>` over SSH, or Control Panel → Users).
   - `volumes:` mount each share the sorter needs, e.g. `/share/Public:/data/public`.
4. Delete the optional services you don't want (Jellyfin, Stash, Audiobookshelf, Paperless), or keep them: they're
   preconfigured to read the library.
5. **Create**.

Over SSH instead: copy the file to `/share/Container/mediasorter/docker-compose.yml` and run
`docker compose up -d` there.

## 2. Sign in

Open `http://<nas>:8765`. The user is `admin`; the password is `ADMIN_PASSWORD` from the compose file, or, if you
left it empty, a generated one printed in the container log (Container Station → container → Logs).

## 3. Tell it where things are

Go to **Settings → General**:

- **Inboxes**: the folders it takes new items from, one per line, e.g.
  ```
  /data/public/Downloads/Complete=hardlink
  /data/public/Sorter/Inbox=move
  ```
  See [Inboxes](inboxes.md) for the modes and options.
- Then open each content type (**Video, Music, Ebooks...**) and set its folder, e.g. Movies to
  `/data/public/Multimedia/Video/Movies`. The **Mounted folders** list on the General page shows what the container
  can see.

Go to **Settings → AI provider**, enter your endpoint and model, and press **Test connections**.

## 4. Check before anything moves

mediasorter starts in **dry run**: it shows what it *would* do without touching a file.

1. On the **Queue** page you'll see everything in your inboxes.
2. Right-click a few items → **Process now**.
3. Check **Activity**: each card shows where the file would go and why.

## 5. Go live

1. Take a snapshot of your shares (QNAP: Storage & Snapshots), so anything can be rolled back.
2. **Settings → General → Dry run: Off**, Save.
3. Process a handful of items by hand and look at the results in **Folders** or **Library**.
4. When you're happy, switch on **Process automatically** on the Queue page.

Every move can be undone from its Activity card.

## Updating

```bash
cd /share/Container/mediasorter
docker compose pull sorter && docker compose up -d sorter
```

Your settings, queue and history live in `/config` and survive updates.
