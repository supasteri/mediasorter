"""inbox/adult -> library/adult/. Only this plugin ever sees inbox/adult, and it never sees anything else.

Default (ADULT_LLM=false): files go to library/adult/incoming; Stash identifies them by fingerprint
(StashDB / ThePornDB).

ADULT_LLM=true: a vision model (ADULT_LLM_* endpoint - intended to be LOCAL; most cloud providers
prohibit this use) looks at keyframes / sample images and returns labels from the user's taxonomy
(/config/adult_taxonomy.json). Labels are pushed to Stash as tags (STASH_URL) and optionally used
as a folder (ADULT_FOLDERS=true).

Hard rules, not configurable:
  * no person is identified or named from their appearance; performer names only ever come from
    file names or Stash's own metadata matching
  * anything the model flags as possibly involving a minor or non-consent, and anything the model
    refuses, is quarantined in _review/adult_flagged (or _review/adult_unclassified) with no labels
  * keyframes exist only in memory for the request; nothing is written to disk
"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import requests

from .. import config, db, llm
from ..detect import IMAGE, VIDEO
from .base import Context, Plugin, Unit

log = logging.getLogger("sorter.adult")

SINGLE = ("category", "format", "participants", "setting")     # one value each; every other group is multi-select

SYSTEM = (
    "You label adult media for a private, personal media library. You will see a few still frames. "
    "Choose labels ONLY from the allowed lists provided; for the single-choice groups give one value or null, "
    "for every other group give every value that is clearly visible (an empty list if none). "
    "Do not identify, name or describe any person, and do not describe the content beyond choosing labels. "
    "SAFETY: set \"flag\" to true, with a short reason and no labels, if any participant could plausibly "
    "be under 18, or if the content could be non-consensual, hidden-camera, or otherwise abusive. "
    "When unsure about this, flag. Reply with ONLY a JSON object: "
    '{"flag":bool,"flag_reason":str|null,"confidence":0.0-1.0, <one key per label group>}'
)


def taxonomy() -> dict:
    try:
        t = json.loads(Path(config.ADULT_TAXONOMY).read_text())
    except (OSError, ValueError):
        t = json.loads((Path(__file__).parents[2] / "defaults" / "adult_taxonomy.json").read_text())
    return {k: [str(x) for x in v] for k, v in t.items() if isinstance(v, list)}


# ------------------------------------------------------------------ frames
def _duration(p: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of",
                              "default=nw=1:nk=1", str(p)], capture_output=True, text=True, timeout=60).stdout
        return float(out.strip() or 0)
    except (ValueError, subprocess.SubprocessError):
        return 0.0


def _frame(p: Path, t: float | None) -> bytes | None:
    cmd = ["ffmpeg", "-v", "quiet"] + (["-ss", f"{t:.1f}"] if t is not None else []) + [
        "-i", str(p), "-frames:v", "1", "-vf", "scale='min(512,iw)':-2", "-q:v", "5", "-f", "image2pipe",
        "-vcodec", "mjpeg", "pipe:1"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        return r.stdout or None
    except subprocess.SubprocessError:
        return None


def frames_for(files: list[Path], n: int) -> list[bytes]:
    vids = [f for f in files if f.suffix.lower() in VIDEO]
    imgs = [f for f in files if f.suffix.lower() in IMAGE]
    out: list[bytes] = []
    if vids:
        v = max(vids, key=lambda f: f.stat().st_size)          # main feature, not a trailer
        d = _duration(v)
        times = [d * (i + 1) / (n + 1) for i in range(n)] if d > 0 else [None]
        out = [b for t in times if (b := _frame(v, t))]
    elif imgs:
        step = max(1, len(imgs) // n)
        out = [b for f in imgs[::step][:n] if (b := _frame(f, None))]
    return out


# ------------------------------------------------------------------ classify
def classify(unit: Unit) -> dict:
    """Returns {"status": ok|flagged|unclassified, "labels": {...}, "reason": str}."""
    imgs = frames_for(unit.files, max(1, config.ADULT_FRAMES))
    if not imgs:
        return {"status": "unclassified", "reason": "no frames"}
    tax = taxonomy()
    allowed = {k: v for k, v in tax.items() if not k.startswith("_")}
    prompt = ("Single-choice groups: " + ", ".join(k for k in allowed if k in SINGLE) +
              ". Multi-select groups: " + ", ".join(k for k in allowed if k not in SINGLE) +
              ".\nAllowed labels: " + json.dumps(allowed))
    try:
        d = llm.vision_json(
            SYSTEM, prompt, imgs,
            base_url=config.ADULT_LLM_BASE_URL or None, api_key=config.ADULT_LLM_API_KEY or None,
            model=config.ADULT_LLM_MODEL or None)
    except Exception as e:  # noqa: BLE001  refusal, no JSON, endpoint down
        return {"status": "unclassified", "reason": f"model error: {str(e)[:200]}"}
    if d.get("flag") is not False:                        # missing/garbled flag counts as flagged
        return {"status": "flagged", "reason": str(d.get("flag_reason") or "flagged by model")[:300]}
    labels = {}
    for group, values in allowed.items():
        v = d.get(group)
        if group in SINGLE:
            if v is not None and str(v) in values:
                labels[group] = str(v)
        else:                                          # multi-select group (tags, acts, positions, ...)
            vals = v if isinstance(v, list) else ([v] if v else [])
            picked = sorted({str(x) for x in vals if str(x) in values})
            if picked:
                labels[group] = picked
    conf = float(d.get("confidence") or 0)
    if conf < config.MIN_CONFIDENCE or "category" not in labels:
        return {"status": "unclassified", "reason": f"low confidence {conf:.2f}", "labels": labels}
    return {"status": "ok", "labels": labels, "confidence": conf}


def stash_tags(labels: dict) -> list[str]:
    tags = [f"{k}:{labels[k]}" for k in SINGLE if labels.get(k)]
    for group, vals in labels.items():
        if group not in SINGLE and isinstance(vals, list):
            tags += vals
    return sorted(set(tags), key=tags.index)


# ------------------------------------------------------------------ Stash GraphQL
_FIND = {
    "scene": ("findScenes(scene_filter:{path:{value:$p,modifier:EQUALS}}){scenes{id tags{id}}}", "findScenes",
              "scenes", "sceneUpdate"),
    "image": ("findImages(image_filter:{path:{value:$p,modifier:EQUALS}}){images{id tags{id}}}", "findImages",
              "images", "imageUpdate"),
    "gallery": ("findGalleries(gallery_filter:{path:{value:$p,modifier:EQUALS}}){galleries{id tags{id}}}",
                "findGalleries", "galleries", "galleryUpdate"),
}


def _gql(query: str, variables: dict) -> dict:
    hdr = {"ApiKey": config.STASH_API_KEY} if config.STASH_API_KEY else {}
    r = requests.post(f"{config.STASH_URL}/graphql", json={"query": query, "variables": variables},
                      headers=hdr, timeout=30)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(body["errors"][0].get("message"))
    return body["data"]


def _tag_id(name: str, cache: dict) -> str:
    if name in cache:
        return cache[name]
    d = _gql("query($n:String!){findTags(tag_filter:{name:{value:$n,modifier:EQUALS}}){tags{id}}}", {"n": name})
    tags = d["findTags"]["tags"]
    tid = tags[0]["id"] if tags else _gql("mutation($n:String!){tagCreate(input:{name:$n}){id}}",
                                          {"n": name})["tagCreate"]["id"]
    cache[name] = tid
    return tid


def push_to_stash():
    """Apply queued tags to Stash objects once Stash's scan has picked the files up."""
    if not config.STASH_URL:
        return
    cache: dict = {}
    for row in db.pending_tags():
        kind = row["kind"]
        q, field, key, update = _FIND[kind]
        try:
            found = _gql(f"query($p:String!){{{q}}}", {"p": row["path"]})[field][key]
            if not found:
                db.tags_done(row["path"], False)             # not scanned yet; retry next batch
                continue
            obj = found[0]
            ids = sorted({t["id"] for t in obj["tags"]} | {_tag_id(n, cache) for n in json.loads(row["tags"])})
            _gql(f"mutation($id:ID!,$t:[ID!]){{{update}(input:{{id:$id,tag_ids:$t}}){{id}}}}",
                 {"id": obj["id"], "t": ids})
            db.tags_done(row["path"], True)
        except Exception as e:  # noqa: BLE001
            log.warning("stash tag sync failed for %s: %s", row["path"], e)
            db.tags_done(row["path"], False)


# ------------------------------------------------------------------ plugin
class AdultPlugin(Plugin):
    name = "adult"
    module = "adult"
    priority = 100
    adult_ok = True

    def match(self, unit: Unit) -> float:
        return 1.0

    def handle(self, unit: Unit, ctx: Context) -> None:
        name = ctx.clean(unit.path.name)
        has_video = any(f.suffix.lower() in VIDEO for f in unit.files)
        base = ctx.lib / ("adult" if has_video else "adult_pictures")      # each relocatable via LIBRARY_PATHS
        if not config.ADULT_LLM:
            ctx.place(unit.path, base / "incoming" / name, "adult")
            return
        res = classify(unit)
        meta = {"adult": {k: v for k, v in res.items() if k != "labels"}, "labels": res.get("labels")}
        if res["status"] == "flagged":
            log.warning("adult content flagged and quarantined: %s (%s)", unit.path, res["reason"])
            ctx.place(unit.path, ctx.review / "adult_flagged" / name, "adult_flagged", meta)
            return
        if res["status"] != "ok":
            ctx.place(unit.path, ctx.review / "adult_unclassified" / name, "adult_unclassified", meta)
            return
        labels = res["labels"]
        folder = base / (ctx.clean(labels["category"]) if config.ADULT_FOLDERS else "incoming")
        dst = ctx.place(unit.path, folder / name, "adult", meta)
        if config.DRY_RUN:
            return
        tags = stash_tags(labels)
        if dst.is_dir():
            db.queue_tags(dst, "gallery", tags)
            for f in dst.rglob("*"):
                if f.suffix.lower() in VIDEO:
                    db.queue_tags(f, "scene", tags)
        else:
            db.queue_tags(dst, "scene" if dst.suffix.lower() in VIDEO else "image", tags)

    def batch(self, ctx: Context) -> None:
        if not ctx.config.DRY_RUN:
            push_to_stash()


PLUGINS = [AdultPlugin()]
