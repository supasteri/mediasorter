"""Music -> staging/beets, then in batch() a matching chain, each step taking only what the last one left:

  1. albums       beets, MusicBrainz + AcoustID fingerprints (chroma), loose tracks grouped by album tag
  2. tracks       beets singleton mode: each leftover track matched on its own
  (both steps also query any MUSIC_SOURCES: deezer, spotify, discogs [needs DISCOGS_TOKEN])
  3. AI           the LLM reads the tags + filename; filed as Artist/Singles/Title, marked unverified
  4. review       whatever is still left, with the reason
"""
import json
import logging
import re
import shutil
import subprocess
from pathlib import Path

from .. import config, llm, progress
from ..detect import AUDIO
from . import music_classify as mc
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

log = logging.getLogger("sorter.music")

CAT = "_categories"           # staging/beets/_categories/<Category>/... keeps the user's top-level grouping
SOURCES = ("deezer", "spotify", "discogs")
AI_SYSTEM = (
    "You identify music tracks for a personal library from their existing tags and file path. "
    "Use only what the tags and path say; do not invent albums or years. Remix, edit or version info "
    "(e.g. 'Chopped & Screwed', 'Live', 'Radio Edit') belongs in the title in parentheses. "
    'Reply with ONLY JSON: {"artist": str|null, "title": str|null, "album": str|null, '
    '"year": int|null, "confidence": 0.0-1.0}'
)


class MusicPlugin(Plugin):
    name = "music"
    module = "music"
    label = "Music"
    SETTINGS = [
        destination("music", "Music"),
        Setting("categories", "inbox", "Which music gets a category folder (Greek, Soundtracks, ...): only from "
                "inboxes with :categories, or all music.", "choice", "MUSIC_CATEGORIES", choices=("inbox", "all")),
        Setting("category_source", "content", "How the category is decided: from each album's content (tags, "
                "length, fingerprint, AI), or simply the folder it came from.", "choice", "MUSIC_CATEGORY_SOURCE",
                choices=("content", "folder")),
        Setting("categories_file", f"{config.PLUGIN_DIR}/music/categories.json", "The categories and what each means "
                "(the AI chooses from these). Edit the file to add or rename categories.", "path", "MUSIC_TAXONOMY",
                seed=str(Path(__file__).parents[2] / "defaults" / "music_taxonomy.json"),
                migrate_from=("/config/music_taxonomy.json",), label="Categories file"),
        Setting("match_min", 80.0, "How good (%) a MusicBrainz match must be to file an album unattended.",
                "float", "MUSIC_MATCH_MIN", label="Minimum album match (%)"),
        Setting("album_path", "$albumartist/$year - $album%aunique{}", "Album folder (beets template).", "str",
                "MUSIC_ALBUM_PATH"),
        Setting("track_name", "$disc_and_track - $artist - $title%if{$year, ($year)}", "Track file name "
                "(beets template).", "str", "MUSIC_TRACK_NAME"),
        Setting("single_path", "$artist/Singles/$artist - $title%if{$year, ($year)}", "Path for single tracks "
                "(beets template).", "str", "MUSIC_SINGLE_PATH"),
        Setting("asis_albums", True, "File albums beets can't match but that are clearly one album by their own "
                "tags, whole, instead of track by track.", "bool", "MUSIC_ASIS_ALBUMS", label="Keep unmatched albums together"),
        Setting("singletons", True, "Try to match leftover tracks one by one.", "bool", "MUSIC_SINGLETONS",
                label="Match single tracks"),
        Setting("ai_fallback", True, "Let the AI name tracks nothing else matched (filed as Artist/Singles, "
                "marked Unverified).", "bool", "MUSIC_AI_FALLBACK", label="AI names what's left"),
        Setting("sources", [], "Extra catalogues for beets: deezer, spotify, discogs.", "list", "MUSIC_SOURCES",
                label="Extra catalogues"),
        Setting("discogs_token", "", "Discogs token (discogs.com > Settings > Developers). Much better for Greek "
                "and other non-English releases.", "secret", "DISCOGS_TOKEN"),
        Setting("acoustid_api_key", "", "AcoustID key (free: acoustid.org/new-application). Identifies tracks by "
                "their sound when classifying.", "secret", "ACOUSTID_API_KEY", label="AcoustID API key"),
        Setting("beets", True, "Use beets for matching (turn off to only categorise and stage).", "bool",
                "BEETS_ENABLED", label="Use beets"),
    ]
    priority = 40            # below books, so audiobooks are claimed first

    def match(self, unit: Unit) -> float:
        return 0.6 if unit.kind == "audio" else 0.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        flags = ctx.config.INBOX_FLAGS.get(unit.inbox, set())
        if "categories" not in flags and str(ctx.config.MUSIC_CATEGORIES).lower() != "all":
            ctx.place(unit.path, ctx.staging / "beets" / ctx.clean(unit.path.name), "music_staged", {})
            return
        self._classify_and_stage(unit, ctx)

    def _classify_and_stage(self, unit: Unit, ctx: Context) -> None:
        """Decide each album's / loose track's category from its own content, then stage it under it."""
        try:
            parts = unit.path.relative_to(unit.inbox).parts
        except ValueError:
            parts = (unit.path.name,)
        hint = "/".join(parts[:-1] if (unit.path.is_file() or len(parts) > 1) else parts)
        gs = mc.groups(unit.path)
        base = unit.path if unit.path.is_dir() else unit.path.parent
        decided = []
        for i, (folder, files) in enumerate(gs):
            progress.step("Classifying music", i, len(gs))
            sub = hint if folder is None or folder == unit.path else "/".join(p for p in (hint, folder.name) if p)
            decided.append((folder, files, mc.classify(files, base, sub)))
        stage = ctx.staging / "beets" / CAT

        def meta(r):
            ev = r.get("evidence") or {}
            return {"category": r["category"], "classified_by": r["source"], "reason": r.get("reason"),
                    "confidence": r.get("confidence"), "artist": r.get("artist"), "album": r.get("album"),
                    "language": r.get("language"), "tracks": ev.get("tracks"), "seconds": ev.get("seconds"),
                    "fingerprint": bool(ev.get("fingerprint_matches")), "transcript": bool(ev.get("transcript_30s"))}
        cats = {r["category"] for _, _, r in decided}
        if unit.path.is_dir() and len(cats) == 1:                  # one category: move the folder as it is
            r = decided[0][2]
            cat_dir = stage / ctx.clean(r["category"])
            same = mc._match(unit.path.name, {r["category"]: ""}) is not None   # "Soundtracks" folder -> Soundtracks
            ctx.place(unit.path, cat_dir if same else cat_dir / ctx.clean(unit.path.name), "music_staged", meta(r))
            return
        for folder, files, r in decided:
            dest = stage / ctx.clean(r["category"])
            if folder is not None:
                ctx.place(folder, dest / ctx.clean(folder.name), "music_staged", meta(r))
            elif len(files) > 1:                                   # loose tracks of one album: keep them together
                album = ctx.clean(r.get("album") or mc._tags(files[0]).get("album") or unit.path.name)
                for f in files:
                    ctx.place(f, dest / album / f.name, "music_staged", meta(r))
            else:
                ctx.place(files[0], dest / files[0].name, "music_staged", meta(r))

    # ------------------------------------------------------------------ batch
    def batch(self, ctx: Context) -> None:
        src = ctx.staging / "beets"
        cfg = ctx.config
        if not cfg.BEETS_ENABLED or cfg.DRY_RUN or not src.exists():
            return
        music = ctx.resolve(ctx.lib / "music")
        cats = src / CAT
        if cats.is_dir():
            for cat in sorted(p for p in cats.iterdir() if p.is_dir()):
                self._chain(ctx, cat, music / cat.name, ctx.review / "music" / cat.name)
                if cat.exists() and not any(cat.iterdir()):
                    cat.rmdir()
        self._chain(ctx, src, music, ctx.review / "music", skip={CAT})

    def _chain(self, ctx, src: Path, dest: Path, review: Path, skip=()):
        cfg = ctx.config
        left = lambda: [p for p in sorted(src.iterdir())  # noqa: E731
                        if not p.name.startswith(".") and p.name not in skip]
        if not left():
            return
        where = src.name if src.parent.name == CAT else "music"
        progress.batch(f"Music ({where}): matching albums")
        self._import(ctx, dest, left())                                   # 1. albums
        if cfg.MUSIC_ASIS_ALBUMS and left():
            albums = self._album_dirs(left())
            if albums:                                                    # 1b. known albums, as tagged
                progress.batch(f"Music ({where}): filing {len(albums)} unmatched album(s) by their own tags")
                self._import(ctx, dest, albums, asis=True)
        if cfg.MUSIC_SINGLETONS and left():
            progress.batch(f"Music ({where}): matching single tracks")
            self._import(ctx, dest, left(), singleton=True)               # 2. single tracks
        if cfg.MUSIC_AI_FALLBACK and left():
            files = [f for p in left() for f in ([p] if p.is_file() else sorted(p.rglob("*")))
                     if f.is_file() and f.suffix.lower() in AUDIO]
            for i, f in enumerate(files):
                progress.batch(f"Music ({where}): AI naming track {i + 1} of {len(files)}")
                self._ai_file(ctx, f, src, dest)                          # 3. AI from tags + filename
        self._leftovers_to_review(ctx, src, review, skip=skip)           # 4. review

    # ------------------------------------------------------------------ beets
    @staticmethod
    def _plugins(ctx) -> list[str]:
        """Plugins from the user's beets config, plus musicbrainz (beets >= 2.4 only queries it when
        listed) and any extra catalogues from MUSIC_SOURCES."""
        names = []
        try:
            import yaml
            conf = yaml.safe_load((ctx.config.DB_PATH.parent / "beets" / "config.yaml").read_text()) or {}
            raw = conf.get("plugins") or []
            names = raw.split() if isinstance(raw, str) else [str(x) for x in raw]
        except Exception:  # noqa: BLE001
            names = "chroma inline fetchart embedart info missing duplicates".split()
        for s in ["musicbrainz", *ctx.config.MUSIC_SOURCES]:
            if s == "discogs" and not ctx.config.DISCOGS_TOKEN:
                log.warning("MUSIC_SOURCES has discogs but DISCOGS_TOKEN is empty; skipping Discogs")
                continue
            if s in ("musicbrainz", *SOURCES) and s not in names:
                names.append(s)
        return names

    @staticmethod
    def _overlay(ctx) -> Path:
        """Settings the sorter owns, layered over the user's beets config.yaml (which stays theirs to edit)."""
        c = ctx.config
        thresh = max(0.01, min(0.6, 1 - c.MUSIC_MATCH_MIN / 100))
        y = lambda v: json.dumps(v)  # noqa: E731  (JSON strings are valid YAML scalars)
        lines = [
            "match:",
            f"  strong_rec_thresh: {thresh:.3f}",
            "  max_rec:",
            "    missing_tracks: strong       # a rip missing a bonus track is still that album",
            "    unmatched_tracks: medium",
            "paths:",
            f"  default: {y(c.MUSIC_ALBUM_PATH + '/' + c.MUSIC_TRACK_NAME)}",
            f"  comp: {y('Various Artists/$year - $album%aunique{}/' + c.MUSIC_TRACK_NAME)}",
            f"  singleton: {y(c.MUSIC_SINGLE_PATH)}",
        ]
        if c.DISCOGS_TOKEN:
            lines += ["discogs:", f"  user_token: {y(c.DISCOGS_TOKEN)}"]
        p = c.DB_PATH.parent / "beets" / "sorter-overlay.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(lines) + "\n")
        p.chmod(0o600)
        return p

    @staticmethod
    def _album_dirs(paths: list[Path]) -> list[Path]:
        """Folders that are clearly one album by their own tags (one album name and artist on most tracks).
        Track-by-track matching would scatter these across artists' Singles folders, so they are filed
        whole instead."""
        out = []
        for p in paths:
            if not p.is_dir():
                continue
            for d in [p, *sorted(x for x in p.rglob("*") if x.is_dir())]:
                files = [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in AUDIO]
                if len(files) < 3:
                    continue
                tags = [mc._tags(f) for f in files]
                albums = [t.get("album", "").strip().lower() for t in tags if t.get("album")]
                who = [t for t in tags if t.get("albumartist") or t.get("artist")]
                if albums and len(who) >= 0.6 * len(files):
                    top = max(set(albums), key=albums.count)
                    if albums.count(top) >= 0.6 * len(files):
                        out.append(d)
        return out

    def _import(self, ctx, dest: Path, paths: list[Path], singleton=False, asis=False):
        cmd = ["beet", "-p", ",".join(self._plugins(ctx))]
        cmd += ["-c", str(self._overlay(ctx))]
        # -q: accept strong matches only; -g: split folders of loose tracks into albums by album tag
        mode = ["-s"] if singleton else ["-A"] if asis else ["-g"]       # -A: no lookup, keep the file's tags
        cmd += ["-d", str(dest), "import", "-q", *mode, *map(str, paths)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode:
            log.warning("beets exited %s: %s", r.returncode, r.stderr[-2000:])

    # ------------------------------------------------------------------ AI fallback
    @staticmethod
    def _tags(f: Path) -> dict:
        try:
            import mutagen
            m = mutagen.File(f, easy=True)
            return {k: v[0] for k, v in (m.tags or {}).items() if v and k in
                    ("artist", "albumartist", "title", "album", "date", "tracknumber", "genre")} if m else {}
        except Exception:  # noqa: BLE001
            return {}

    def _ai_file(self, ctx, f: Path, src: Path, dest: Path):
        tags = self._tags(f)
        rel = f.relative_to(src)
        try:
            d = llm.chat_json(AI_SYSTEM, f"Path: {rel}\nTags: {tags}", purpose="name an unmatched track")
        except Exception as e:  # noqa: BLE001
            log.info("music AI fallback unavailable (%s); %s goes to review", e, rel)
            return
        artist, title = (d.get("artist") or "").strip(), (d.get("title") or "").strip()
        if not artist or not title or float(d.get("confidence") or 0) < 0.5:
            return
        year = str(d.get("year") or "")
        name = f"{artist} - {title}" + (f" ({year})" if re.fullmatch(r"\d{4}", year) else "")
        out = dest / ctx.clean(artist) / "Singles" / f"{ctx.clean(name)}{f.suffix.lower()}"
        self._write_tags(f, artist, title, d.get("album"), d.get("year"))
        ctx.place(f, out, "music_unverified",
                  {"source": "ai", "artist": artist, "title": title, "album": d.get("album"),
                   "year": d.get("year"), "confidence": d.get("confidence"), "original_tags": tags},
                  mode="move")

    @staticmethod
    def _write_tags(f: Path, artist, title, album, year):
        try:
            import mutagen
            m = mutagen.File(f, easy=True)
            if m is None:
                return
            if m.tags is None:
                m.add_tags()
            m["artist"], m["title"] = artist, title
            if album:
                m["album"] = str(album)
            if year and re.fullmatch(r"\d{4}", str(year)):
                m["date"] = str(year)
            m.save()
        except Exception as e:  # noqa: BLE001
            log.debug("couldn't write tags to %s: %s", f, e)

    # ------------------------------------------------------------------ review
    @staticmethod
    def _leftovers_to_review(ctx, src: Path = None, review: Path = None, skip=()):
        """Whatever nothing could match stays in staging; surface it in Review instead of hiding it there."""
        src = src or ctx.staging / "beets"
        review = review or ctx.review / "music"
        if not src.exists():
            return
        steps = "albums, single tracks" + (", AI" if ctx.config.MUSIC_AI_FALLBACK else "")
        for item in sorted(src.iterdir()):
            if item.name.startswith(".") or item.name in skip:
                continue
            has_audio = item.is_file() or any(f.suffix.lower() in AUDIO for f in item.rglob("*"))
            if has_audio:
                ctx.place(item, review / ctx.clean(item.name), "music_review",
                          {"reason": f"no confident match (tried {steps})"}, mode="move")
            else:                                     # matched audio is gone, only cover art/logs left
                shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)


PLUGINS = [MusicPlugin()]
