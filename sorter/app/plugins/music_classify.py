"""Deep classification of music into categories, one album or loose track at a time.

Evidence: tags, durations, file names, the folder it came from (only as a hint), an AcoustID fingerprint
match when ACOUSTID_API_KEY is set, and for speech-like audio a short transcript when STT_BASE_URL is set.
The LLM chooses a category from music_taxonomy.json and explains why; without an LLM a few safe rules
(Greek script, clip length) and finally the folder name are used."""
from __future__ import annotations

import json
import logging
import re
import statistics
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from .. import config, llm
from ..detect import AUDIO

log = logging.getLogger("sorter.music")

GREEK = re.compile(r"[Ͱ-Ͽἀ-῿]")
SYSTEM = (
    "You classify audio for a personal music library. Use the evidence given: tags, file names, durations, "
    "fingerprint matches, transcript, and your own knowledge of artists and songs. The folder name is only a "
    "hint and is often wrong. Decide what each item really is. Reply with ONLY JSON: "
    '{"category": str, "kind": "music"|"speech"|"clip"|"effects", "artist": str|null, "album": str|null, '
    '"title": str|null, "language": str|null, "confidence": 0.0-1.0, "reason": str}'
)


def taxonomy() -> dict[str, str]:
    for p in (Path(config.MUSIC_TAXONOMY), Path("/config/music_taxonomy.json"),
              Path(__file__).parents[2] / "defaults" / "music_taxonomy.json"):
        try:
            cats = json.loads(p.read_text()).get("categories") or {}
            if cats:
                return {str(k): str(v) for k, v in cats.items()}
        except (OSError, ValueError, AttributeError):
            continue
    return {"Other": "Anything."}


# ------------------------------------------------------------------ grouping
def _audio(p: Path) -> list[Path]:
    if p.is_file():
        return [p] if p.suffix.lower() in AUDIO else []
    return sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in AUDIO and not f.name.startswith("."))


def _tags(f: Path) -> dict:
    out = {}
    try:
        import mutagen
        m = mutagen.File(f, easy=True)
        if m is not None:
            for k in ("artist", "albumartist", "album", "title", "genre", "date", "language", "tracknumber"):
                v = (m.tags or {}).get(k) if m.tags else None
                if v:
                    out[k] = str(v[0])[:120]
            if getattr(m, "info", None) is not None:
                out["seconds"] = round(float(getattr(m.info, "length", 0) or 0), 1)
                if getattr(m.info, "channels", None):
                    out["channels"] = m.info.channels
                if getattr(m.info, "bitrate", None):
                    out["kbps"] = int(m.info.bitrate / 1000)
    except Exception:  # noqa: BLE001
        pass
    return out


def groups(path: Path) -> list[tuple[Path | None, list[Path]]]:
    """Split a unit into albums / loose tracks: (folder to move whole, or None, [audio files])."""
    if path.is_file():
        return [(None, [path])]
    subdirs = sorted(d for d in path.iterdir() if d.is_dir() and not d.name.startswith((".", "@")) and _audio(d))
    direct = sorted(f for f in path.iterdir() if f.is_file() and f.suffix.lower() in AUDIO)
    if not subdirs:
        by_album: dict[str, list[Path]] = defaultdict(list)
        for f in direct:
            by_album[_tags(f).get("album", "").strip().lower()].append(f)
        named = {k: v for k, v in by_album.items() if k and len(v) >= 2}
        if len(named) == 1 and not by_album.get(""):            # one album, maybe with loose bonus tracks
            return [(path, direct)]
        out = [(None, v) for v in named.values()]
        for k, v in by_album.items():
            if k not in named:
                out += [(None, [f]) for f in v]                  # each loose track on its own
        return out
    if not direct and len(subdirs) == 1:
        return [(path, _audio(path))]
    return [(d, _audio(d)) for d in subdirs] + [(None, [f]) for f in direct]


# ------------------------------------------------------------------ evidence
def _acoustid(f: Path) -> dict | None:
    key = config.ACOUSTID_API_KEY
    if not key:
        return None
    try:
        import acoustid
        d = acoustid.match(key, str(f), meta="recordings releasegroups", parse=False, timeout=30)
        best = max(d.get("results") or [], key=lambda r: r.get("score", 0), default=None)
        if not best or best.get("score", 0) < 0.6:
            return None
        rec = (best.get("recordings") or [{}])[0]
        rgs = rec.get("releasegroups") or []
        return {"score": round(best["score"], 2), "title": rec.get("title"),
                "artists": [a.get("name") for a in rec.get("artists") or []],
                "release_groups": [{"title": g.get("title"), "type": g.get("type"),
                                    "secondary": g.get("secondarytypes")} for g in rgs[:3]]}
    except Exception as e:  # noqa: BLE001
        log.debug("acoustid lookup failed for %s: %s", f, e)
        return None


def _transcript(f: Path, seconds: float) -> str:
    if not config.STT_BASE_URL:
        return ""
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "clip.wav"
        start = max(0.0, seconds / 2 - 15) if seconds else 0.0
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-ss", f"{start:.0f}", "-t", "30", "-i", str(f), "-ac", "1",
                            "-ar", "16000", str(wav)], capture_output=True, timeout=120)
        if r.returncode or not wav.exists():
            return ""
        try:
            return llm.transcribe(wav, purpose="is this speech?")[:500]
        except Exception:  # noqa: BLE001
            return ""


def evidence(files: list[Path], base: Path, hint: str) -> dict:
    sample = files[:12]
    tracks = []
    for f in sample:
        try:
            rel = str(f.relative_to(base))
        except ValueError:
            rel = f.name
        tracks.append({"file": rel, **_tags(f)})
    secs = [t.get("seconds", 0) for t in tracks if t.get("seconds")]
    ev = {"folder_hint": hint, "tracks": len(files), "sample": tracks,
          "seconds": {"min": min(secs), "median": statistics.median(secs), "max": max(secs)} if secs else None}
    fp = [m for f in files[:3] if (m := _acoustid(f))]
    if fp:
        ev["fingerprint_matches"] = fp
    musicish = any(t.get("genre") or t.get("album") for t in tracks)
    if not musicish and secs and statistics.median(secs) > 60:
        tx = _transcript(files[0], secs[0])
        if tx:
            ev["transcript_30s"] = tx
    return ev


# ------------------------------------------------------------------ decision
def _match(name: str | None, cats: dict) -> str | None:
    if not name:
        return None
    k = re.sub(r"[^a-z0-9]+", "", str(name).lower())
    for c in cats:
        if re.sub(r"[^a-z0-9]+", "", c.lower()) == k:
            return c
    return None


def _rules(ev: dict, cats: dict) -> tuple[str | None, str]:
    text = json.dumps(ev["sample"], ensure_ascii=False)
    if "Greek" in cats and GREEK.search(text):
        return "Greek", "Greek script in the tags or file names"
    s = ev.get("seconds") or {}
    if "Ringtones" in cats and s and s["max"] <= 40:
        return "Ringtones", f"every clip is {s['max']:.0f} s or shorter"
    return None, ""


def classify(files: list[Path], base: Path, hint: str) -> dict:
    """{"category", "reason", "confidence", "source": ai|rules|folder, "evidence"}"""
    cats = taxonomy()
    ev = evidence(files, base, hint)
    if str(config.MUSIC_CATEGORY_SOURCE).lower() != "folder":
        prompt = (f"Categories and what they mean:\n{json.dumps(cats, ensure_ascii=False, indent=1)}\n"
                  f"Pick exactly one category name from that list.\nEvidence:\n"
                  f"{json.dumps(ev, ensure_ascii=False)}")
        try:
            d = llm.chat_json(SYSTEM, prompt, purpose="music category")
            c = _match(d.get("category"), cats)
            conf = float(d.get("confidence") or 0)
            if c and conf >= 0.4:
                return {"category": c, "reason": str(d.get("reason") or "")[:300], "confidence": round(conf, 2),
                        "source": "ai", "kind": d.get("kind"), "artist": d.get("artist"), "album": d.get("album"),
                        "language": d.get("language"), "evidence": ev}
        except Exception as e:  # noqa: BLE001
            log.info("music classification AI unavailable (%s); using rules", e)
        c, why = _rules(ev, cats)
        if c:
            return {"category": c, "reason": why, "confidence": 0.6, "source": "rules", "evidence": ev}
    c = _match(hint.split("/")[0] if hint else None, cats)
    return {"category": c or (hint.split("/")[0] if hint else "Other"), "confidence": 0.3, "source": "folder",
            "reason": "category taken from the folder it was in", "evidence": ev}
