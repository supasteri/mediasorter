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
import re
from collections import Counter
import logging
import subprocess
from pathlib import Path

import requests

from .. import config, db, llm, progress
from ..detect import IMAGE, VIDEO
from .base import Context, Plugin, Unit
from ..settings import Setting, destination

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


def _taxonomy_raw() -> dict:
    try:
        return json.loads(Path(config.ADULT_TAXONOMY).read_text())
    except (OSError, ValueError):
        return json.loads((Path(__file__).parents[2] / "defaults" / "adult_taxonomy.json").read_text())


def taxonomy() -> dict:
    return {k: [str(x) for x in v] for k, v in _taxonomy_raw().items() if isinstance(v, list)}


# When different parts of a video get different categories, the most specific one that was seen wins:
# an FFM threesome has girl-girl moments ("lesbian") and an intro interview ("other"), but it is "group".
CATEGORY_PRIORITY = ["trans", "bisexual", "group", "straight", "gay", "lesbian", "solo_male", "solo_female",
                     "hentai", "other"]
RARE = {"trans": 2, "bisexual": 2}       # need this many requests agreeing (when there are enough requests)
DEFAULT_HELP = {
    "category": "straight = exactly one man and one woman; group = 3 or more people having sex together "
                "(any mix); lesbian = only women; gay = only men; bisexual = a man with a man AND a woman; "
                "trans = a trans performer; solo_female / solo_male = one person; hentai = drawn or animated; "
                "other = no sex in these frames (interview, intro, credits).",
    "participants": "how many people take part in sex in these frames, not crew or interviewers.",
}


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
        "-i", str(p), "-frames:v", "1", "-vf",
        f"scale='if(gt(iw,ih),min({config.ADULT_FRAME_SIZE},iw),-2)':'if(gt(iw,ih),-2,min({config.ADULT_FRAME_SIZE},ih))'",
        "-q:v", "3", "-f", "image2pipe",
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
        for i, t in enumerate(times):
            progress.step("Extracting frames", i, len(times))
            if b := _frame(v, t):
                out.append(b)
    elif imgs:
        step = max(1, len(imgs) // n)
        out = [b for f in imgs[::step][:n] if (b := _frame(f, None))]
    return out


# ------------------------------------------------------------------ classify
def _norm(v, values: list[str]) -> str | None:
    """Match a model answer to an allowed value: case, spaces/dashes, numbers, one-item lists."""
    if isinstance(v, list):
        v = v[0] if v else None
    if v is None:
        return None
    key = re.sub(r"[\s\-]+", "_", str(v).strip().lower())
    for x in values:
        if key == x.lower():
            return x
    return None


def _prompt(allowed: dict, hint: str, help_: dict) -> str:
    skeleton = {"flag": False, "flag_reason": None, "confidence": 0.0}
    skeleton.update({g: (None if g in SINGLE else []) for g in allowed})
    meanings = "".join(f"\n- {g}: {t}" for g, t in help_.items() if g in allowed)
    return ("Fill in EVERY key of this JSON object. Single-choice keys take the one allowed value that fits best. "
            "List keys take every allowed value that is clearly visible in at least one frame, or []. "
            "confidence = how sure you are of the labels overall.\n"
            f"{json.dumps(skeleton)}\nAllowed values: {json.dumps(allowed)}"
            f"{chr(10) + 'Meanings:' + meanings if meanings else ''}\n"
            f"Context (filename, may name the studio or series): {hint}")


def _ask(imgs: list[bytes], allowed: dict, hint: str, help_: dict | None = None) -> dict:
    return llm.vision_json(SYSTEM, _prompt(allowed, hint, help_ or DEFAULT_HELP), imgs,
                           base_url=config.ADULT_LLM_BASE_URL or None, api_key=config.ADULT_LLM_API_KEY or None,
                           model=config.ADULT_LLM_MODEL or None, purpose="label adult frames")


def _decide(group: str, c: Counter, n: int, values: list[str]) -> str | None:
    """One value for the whole video from the per-request answers."""
    if not c:
        return None
    real = Counter({v: k for v, k in c.items() if v != "other"}) or c      # "other" only if nothing else
    if group == "category":
        need = lambda v: min(RARE.get(v, 1), max(1, n - 1))  # noqa: E731
        for v in CATEGORY_PRIORITY + [x for x in values if x not in CATEGORY_PRIORITY]:
            if real.get(v, 0) >= need(v):
                return v
        return real.most_common(1)[0][0]
    if group == "participants":                               # ties go to the larger count
        return max(real, key=lambda v: (real[v], [*values].index(v) if v in values else 0))
    return real.most_common(1)[0][0]


def classify(unit: Unit) -> dict:
    """Returns {"status": ok|flagged|unclassified, "labels": {...}, "reason": str}.

    The frames are sent in small groups (ADULT_FRAMES_PER_CALL) so the model looks at each one properly;
    single-choice answers are decided by vote, list labels are merged (ADULT_MIN_VOTES), and a safety
    flag from ANY group quarantines the item."""
    imgs = frames_for(unit.files, max(1, config.ADULT_FRAMES))
    if not imgs:
        return {"status": "unclassified", "reason": "no frames"}
    raw_tax = _taxonomy_raw()
    allowed = {k: v for k, v in taxonomy().items() if not k.startswith("_")}
    help_ = {**DEFAULT_HELP, **(raw_tax.get("_help") or {})}
    min_votes = raw_tax.get("_min_votes") or {}
    per = max(1, config.ADULT_FRAMES_PER_CALL)
    groups = [imgs[i:i + per] for i in range(0, len(imgs), per)]
    hint = unit.path.stem[:200]
    singles: dict[str, Counter] = {g: Counter() for g in allowed if g in SINGLE}
    multi: dict[str, Counter] = {g: Counter() for g in allowed if g not in SINGLE}
    confs, errors, raw = [], [], []
    for gi, chunk in enumerate(groups):
        progress.step(f"AI labelling {len(imgs)} frames", gi, len(groups))
        try:
            d = _ask(chunk, allowed, hint, help_)
        except Exception as e:  # noqa: BLE001  refusal, no JSON, endpoint down
            errors.append(str(e)[:200])
            continue
        raw.append(d)
        if d.get("flag") is not False:                    # missing/garbled flag counts as flagged
            return {"status": "flagged", "reason": str(d.get("flag_reason") or "flagged by model")[:300]}
        for g, c in singles.items():
            if (v := _norm(d.get(g), allowed[g])) is not None:
                c[v] += 1
        for g, c in multi.items():
            v = d.get(g)
            for x in (v if isinstance(v, list) else ([v] if v else [])):
                if (n := _norm(x, allowed[g])) is not None:
                    c[n] += 1
        try:
            confs.append(float(d.get("confidence") or 0))
        except (TypeError, ValueError):
            confs.append(0.0)
    if not raw:
        return {"status": "unclassified", "reason": f"model error: {errors[0] if errors else 'no reply'}"}
    labels: dict = {g: v for g, c in singles.items() if (v := _decide(g, c, len(raw), allowed[g]))}
    for g, c in multi.items():
        votes = min(int(min_votes.get(g, config.ADULT_MIN_VOTES)), len(raw))
        picked = sorted(v for v, n in c.items() if n >= votes)
        if picked:
            labels[g] = picked
    conf = sum(confs) / len(confs)
    base = {"labels": labels, "confidence": round(conf, 2), "requests": len(raw), "frames": len(imgs),
            "votes": {g: dict(c) for g, c in singles.items() if c}, "raw": raw[:10]}
    if conf < config.MIN_CONFIDENCE:
        return {**base, "status": "unclassified", "reason": f"low confidence {conf:.2f}"}
    if not any(isinstance(v, list) for v in labels.values()) and "category" not in labels:
        return {**base, "status": "unclassified", "reason": "the model returned no usable labels"}
    return {**base, "status": "ok"}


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
    label = "Adult"
    SETTINGS = [
        destination("adult", "Adult videos"), destination("adult_pictures", "Adult pictures"),
        destination("_review/adult_flagged", "Quarantined (flagged) items"),
        destination("_review/adult_unclassified", "Unclassified adult items"),
        destination("_review/adult_disabled", "Adult items while labelling is off"),
        Setting("vision", False, "Label adult media with the AI (frames are sent only to the AI endpoint).",
                "bool", "ADULT_LLM", label="AI labelling"),
        Setting("endpoint", "", "A separate OpenAI-compatible endpoint just for adult labelling. Empty = the AI "
                "provider's.", "str", "ADULT_LLM_BASE_URL", label="Separate endpoint (optional)"),
        Setting("api_key", "", "Key for that separate endpoint.", "secret", "ADULT_LLM_API_KEY"),
        Setting("model", "", "Vision model for adult labelling. Empty = the AI provider's vision model.", "str",
                "ADULT_LLM_MODEL"),
        Setting("frames", 6, "Frames taken from each video (more = better coverage, slower).", "int", "ADULT_FRAMES"),
        Setting("frames_per_call", 4, "Frames per AI request; the answers are merged.", "int",
                "ADULT_FRAMES_PER_CALL"),
        Setting("frame_size", 768, "Longest side of each frame in pixels.", "int", "ADULT_FRAME_SIZE"),
        Setting("min_votes", 1, "Default number of requests that must agree on a tag (per-group values in the "
                "taxonomy file win).", "int", "ADULT_MIN_VOTES"),
        Setting("folders", False, "File into a folder per category (straight, group, ...).", "bool", "ADULT_FOLDERS",
                label="Category folders"),
        Setting("taxonomy_file", f"{config.PLUGIN_DIR}/adult/taxonomy.json", "The labels the AI may use.", "path",
                "ADULT_TAXONOMY", seed=str(Path(__file__).parents[2] / "defaults" / "adult_taxonomy.detailed.json"),
                migrate_from=("/config/adult_taxonomy.json",), label="Taxonomy file"),
    ]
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
        meta = {"adult": {k: v for k, v in res.items() if k not in ("labels", "raw")}, "labels": res.get("labels"),
                "model_reply": res.get("raw")}
        if res["status"] == "flagged":
            log.warning("adult content flagged and quarantined: %s (%s)", unit.path, res["reason"])
            ctx.place(unit.path, ctx.review / "adult_flagged" / name, "adult_flagged", meta)
            return
        if res["status"] != "ok":
            ctx.place(unit.path, ctx.review / "adult_unclassified" / name, "adult_unclassified", meta)
            return
        labels = res["labels"]
        folder = base / (ctx.clean(labels.get("category", "other")) if config.ADULT_FOLDERS else "incoming")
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
