# Contributing

- New media types belong in a plugin; see [PLUGINS.md](PLUGINS.md).
- Run the tests before opening a PR: `cd sorter && pip install -r requirements.txt pytest httpx && pytest -q`
  (needs ffmpeg on PATH). Add a test using the `env` fixture for any new behaviour.
- Never move files directly in a plugin; use `ctx.place()` so dry run and undo keep working.
- Platform deploy files (Synology, Unraid, TrueNAS) go in `deploy/<platform>/`.

By contributing you agree your contributions are licensed under GPL-3.0.
