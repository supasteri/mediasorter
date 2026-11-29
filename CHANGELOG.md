# Changelog

## [0.1.0-rc.1] - 2026-11-29

First public release candidate. QNAP (Container Station) is the first supported platform.

### Added
- Inbox → identify → rename → library pipeline with dry run, hardlink/move/copy, action log and undo.
- Plugin architecture (`/config/plugins/*.py`, `mediasorter.plugins` entry points) with 14 built-ins:
  video, photos, music, podcasts, audiobooks, ebooks, comics, courses, documents, ROMs, software,
  sheet music, adult (separate inbox), fallback.
- Any OpenAI-compatible AI backend (local or cloud) for fallback identification; separate endpoint for
  optional adult vision labelling with mandatory safety quarantine.
- Books: EPUB/MOBI/PDF/audio-tag metadata, ISBN detection, Audible / Open Library / Google Books lookups,
  Audiobookshelf-compatible layout, format-aware duplicate handling.
- Built-in web UI login (scrypt, signed sessions, CSRF, brute-force lockout) and API tokens.
- Multi-arch image (linux/amd64, linux/arm64) on GHCR; CI runs the test suite before publishing.
