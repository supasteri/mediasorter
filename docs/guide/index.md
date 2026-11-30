---
title: Documentation
nav_order: 1
permalink: /guide/
---

# mediasorter documentation

mediasorter is a self-hosted sorter for NAS devices. Files dropped into an *inbox* folder are identified,
renamed and filed into a library that Jellyfin, Stash, Audiobookshelf and Paperless read. Wherever a guess is
needed it asks an AI endpoint **you** choose, and everything it does is visible and undoable in a web UI.

![How mediasorter fits together](../assets/diagrams/architecture.svg)

## Start here

| If you want to... | Read |
|---|---|
| Install it on a QNAP (or any Docker host) | [Getting started](getting-started.md) |
| Understand what happens to a file | [How it works](how-it-works.md) |
| Decide which folders it watches | [Inboxes](inboxes.md) |
| Tidy up a collection you already have | [Cleaning up existing folders](existing-shares.md) |
| Know what each content type does | [Content types](content-types.md) |
| Set up the AI (local GPU or cloud) and see its costs | [AI provider and usage](ai.md) |
| Connect Jellyfin, Stash, Audiobookshelf, Paperless, TMDB... | [Connected apps](integrations.md) |
| Find your way round the web UI | [The web UI](web-ui.md) |
| Look up a setting | [Settings reference](settings.md) |
| Fix something | [Troubleshooting](troubleshooting.md) |
| Add support for a new kind of file | [Writing a plugin](plugins.md) |
