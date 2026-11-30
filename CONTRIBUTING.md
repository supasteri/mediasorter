# Contributing

- New media types belong in a plugin; see [PLUGINS.md](PLUGINS.md).
- Run the tests before opening a PR: `cd sorter && pip install -r requirements.txt pytest httpx && pytest -q`
  (needs ffmpeg on PATH). Add a test using the `env` fixture for any new behaviour.
- Never move files directly in a plugin; use `ctx.place()` so dry run and undo keep working.
- Platform deploy files (Synology, Unraid, TrueNAS) go in `deploy/<platform>/`.

## Contributor License Agreement

Before your first pull request is merged, you'll be asked to sign the [CLA](CLA.md) by posting one comment on
the PR; a bot records it and you never need to do it again. You keep the copyright in your work. The CLA lets
the project ship contributions under the GPL-3.0 and, when needed, under other licences (for example to a NAS
vendor that bundles mediasorter), which helps fund development. Everything accepted stays available under the
GPL-3.0 in this repository.
