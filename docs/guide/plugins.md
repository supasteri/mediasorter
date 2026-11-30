---
title: Writing a plugin
nav_order: 12
---

# Writing plugins

All routing in mediasorter goes through plugins, including the built-in ones (`sorter/app/plugins/`). Each top-level item in an inbox (a file or folder) is a **unit**. Every plugin scores the unit, and the highest score wins.

```python
from app.plugins.base import Plugin, Unit, Context

class Podcasts(Plugin):
    name = "podcasts"        # unique; reusing a built-in name replaces that plugin
    module = "podcasts"      # turned on when MODULES contains it (None = always on)
    priority = 60            # breaks ties between equal scores (higher wins)

    def match(self, unit: Unit) -> float:          # 0 = not mine ... 1 = certain
        return 0.9 if unit.kind == "audio" and "podcast" in unit.path.name.lower() else 0

    def handle(self, unit: Unit, ctx: Context):
        ctx.place(unit.path, ctx.lib / "podcasts" / ctx.clean(unit.path.name), "podcast")

    def batch(self, ctx: Context):                 # optional, runs after every scan
        pass

PLUGINS = [Podcasts()]
```

**Ways to install a plugin**
- Put the file in `/config/plugins/*.py` (on QNAP: `Container/mediasorter/sorter/plugins/`) and restart the container.
- Or publish a pip package with an entry point: `[project.entry-points."mediasorter.plugins"] podcasts = "mypkg.podcasts"`.

**Rules**
- Never move files yourself. Use `ctx.place(src, dst, kind, meta)`, which handles dry run, the hardlink/move/copy setting, unique names, the action log and undo. `ctx.to_review(path, bucket, meta)` sends a file to review.
- `unit.kind` is the dominant content type: `video audio audiobook ebook comic document image rom software sheetmusic unknown`. `unit.files` lists every file in the unit; `unit.files_of("ebook", ...)` filters by type.
- `unit.extra` is a dict for passing data from `match()` to `handle()`.
- `match()` runs for every unit, so keep it cheap. Make network or LLM calls in `handle()` unless you can't decide without one.
- Units from `inbox/adult` are only shown to plugins with `adult_ok = True`, and those plugins see nothing else.
- If a disabled plugin has the highest score, the unit goes to `_review/<module>_disabled` instead of being filed by the next-best plugin.
- For anything needing a model, use `app.llm.chat_json(system, user)`. It goes to whatever OpenAI-compatible endpoint the user configured.

**Built-in plugins**

| Plugin | Module | Priority | Claims |
|---|---|---|---|
| adult | adult | 100 | everything in `inbox/adult`: Stash fingerprints, plus optional vision labels from your taxonomy pushed to Stash as tags |
| podcasts | podcasts | 65 | audio with a podcast flag, genre, RSS/OPML, or "episode" names (checked before audiobooks) |
| audiobooks | audiobooks | 60 | `.m4b/.aa/.aax`, spoken-word audio, long tracks |
| ebooks | ebooks | 60 | `.epub/.mobi/.azw3/...`, plus PDFs that look like books |
| photos | photos | 55 | images and RAW files; camera/phone videos (`IMG_`, `PXL_`, `VID_`, `DJI_`, `DCIM/`…) checked before video |
| courses | courses | 55 | folders of numbered lesson videos (checked before video) |
| video | video | 50 | video files (TMDB, LLM fallback) |
| sheetmusic | sheetmusic | 50 | MusicXML, MuseScore, Guitar Pro, MIDI, ABC, LilyPond |
| roms | roms | 50 | ROMs and zips containing ROMs (sha1 dedupe + igir) |
| comics | comics | 50 | `.cbz/.cbr/.cb7/.cbt` |
| software | software | 45 | installers and disk images by platform |
| music | music | 40 | other audio (beets) |
| documents | documents | 30 | other documents (Paperless) |
| fallback | — | 0 | anything left: goes to review |

Run the tests with `cd sorter && pytest -q`. Add a test that uses the `env` fixture in `tests/conftest.py` for any new plugin.


## Settings for your plugin

Declare a `SETTINGS` list on the plugin class and mediasorter gives it its own commented settings file
(`/config/plugins/<module>/settings.yaml`), a form under **Settings** in the web UI, and live reloading:

```python
from app.plugins.base import Plugin
from app.settings import Setting, destination

class KaraokePlugin(Plugin):
    name = "karaoke"
    module = "karaoke"
    label = "Karaoke"
    SETTINGS = [
        destination("karaoke", "Karaoke tracks"),                       # where things are filed
        Setting("min_seconds", 60, "Ignore clips shorter than this.", "int", "KARAOKE_MIN_SECONDS"),
        Setting("api_key", "", "Key for the lyrics service.", "secret", "KARAOKE_API_KEY"),
    ]
```

- `type` is one of `str`, `int`, `float`, `bool`, `list`, `choice` (with `choices=(...)`), `path`, `secret`.
- The fifth argument is the `config.<ATTR>` the value drives (also read once from the environment variable of
  the same name, so existing docker-compose settings are migrated). Read it in your code as `config.ATTR`.
- `hook=callable` runs your function instead of setting an attribute; `restart=True` marks settings that only
  apply after a restart; `seed=`/`migrate_from=` place a data file (e.g. a taxonomy) next to the settings.
- Every plugin automatically gets an `enabled` switch.

AI calls made through `app.llm` are logged on the **AI usage** page under your plugin's name; pass
`purpose="..."` so the log says why.
