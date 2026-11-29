import json
import subprocess

import pytest

from .conftest import old


def _jpg(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "quiet", "-f", "lavfi", "-i", "color=c=gray:s=64x64", "-frames:v", "1",
                    str(path)], check=True)
    return path


def _video(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "quiet", "-f", "lavfi", "-i", "color=c=gray:s=64x64:d=3", "-r", "5",
                    str(path)], check=True)
    return path


@pytest.fixture()
def vision(env, monkeypatch):
    from app import llm
    monkeypatch.setattr(env.cfg, "ADULT_LLM", True)
    calls = {}

    def fake(system, text, images, **kw):
        calls["n_images"] = len(images)
        calls["system"] = system
        calls["text"] = text
        return calls["reply"]

    monkeypatch.setattr(llm, "vision_json", fake)
    return calls


def test_default_no_llm(env):
    old(_jpg(env.adult / "a.jpg"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult" and "/adult_pictures/incoming/" in actions[0]["dst"]


def test_classified_with_folders_and_label_filtering(env, vision, monkeypatch):
    from app import db
    monkeypatch.setattr(env.cfg, "ADULT_FOLDERS", True)
    vision["reply"] = {"flag": False, "category": "straight", "format": "professional", "participants": "2",
                       "setting": "made-up", "tags": ["pov", "not-in-list"], "confidence": 0.9}
    old(_video(env.adult / "clip.mp4"))
    _, actions = env.scan()
    a = actions[0]
    assert a["kind"] == "adult" and "/adult/straight/clip.mp4" in a["dst"]
    labels = json.loads(a["meta"])["labels"]
    assert labels == {"category": "straight", "format": "professional", "participants": "2", "tags": ["pov"]}
    assert vision["n_images"] >= 1 and "under 18" in vision["system"]
    queued = db.pending_tags()
    assert json.loads(queued[0]["tags"]) == ["category:straight", "format:professional", "participants:2", "pov"]


@pytest.mark.parametrize("reply", [
    {"flag": True, "flag_reason": "possible minor"},
    {"category": "straight", "confidence": 0.99},            # missing flag field -> treated as flagged
])
def test_flagged_quarantined_without_labels(env, vision, reply):
    from app import db
    vision["reply"] = reply
    old(_jpg(env.adult / "set" / "1.jpg"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult_flagged" and "_review/adult_flagged" in actions[0]["dst"]
    assert json.loads(actions[0]["meta"])["labels"] is None and db.pending_tags() == []


def test_model_error_or_low_confidence_unclassified(env, vision, monkeypatch):
    from app import llm
    vision["reply"] = {"flag": False, "category": "straight", "confidence": 0.3}
    old(_jpg(env.adult / "x.jpg"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult_unclassified"

    def boom(*a, **k):
        raise RuntimeError("refused")
    monkeypatch.setattr(llm, "vision_json", boom)
    old(_jpg(env.adult / "y.jpg"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult_unclassified"


def test_adult_inbox_never_reaches_other_plugins_and_vice_versa(env, vision):
    vision["reply"] = {"flag": False, "category": "straight", "confidence": 0.9}
    from . import fixtures as fx
    old(fx.epub(env.inbox / "book.epub"))                 # auto inbox
    _, actions = env.scan()
    assert actions[0]["kind"] == "ebook" and "n_images" not in vision


def test_stash_sync(env, vision, monkeypatch):
    from app import db
    from app.plugins import adult
    vision["reply"] = {"flag": False, "category": "lesbian", "tags": ["romantic"], "confidence": 0.9}
    old(_jpg(env.adult / "p.jpg"))
    env.scan()
    monkeypatch.setattr(env.cfg, "STASH_URL", "http://stash:9999")
    sent = []

    def gql(q, v):
        sent.append((q, v))
        if "findImages" in q:
            return {"findImages": {"images": [{"id": "7", "tags": [{"id": "1"}]}]}}
        if "findTags" in q:
            return {"findTags": {"tags": []}}
        if "tagCreate" in q:
            return {"tagCreate": {"id": str(100 + len(sent))}}
        return {"imageUpdate": {"id": "7"}}

    monkeypatch.setattr(adult, "_gql", gql)
    adult.push_to_stash()
    upd = [v for q, v in sent if "imageUpdate" in q][0]
    assert upd["id"] == "7" and "1" in upd["t"] and len(upd["t"]) == 3
    assert db.pending_tags() == []


def test_detailed_taxonomy_multi_groups(env, vision, monkeypatch):
    from pathlib import Path
    from app import db
    detailed = Path(__file__).parents[1] / "defaults" / "adult_taxonomy.detailed.json"
    monkeypatch.setattr(env.cfg, "ADULT_TAXONOMY", str(detailed))
    vision["reply"] = {"flag": False, "category": "straight", "participants": "2", "confidence": 0.9,
                       "oral": ["rimjob", "bogus"], "penetration": ["pegging", "strap_on"],
                       "bdsm": ["bdsm"], "manual": "prostate_massage", "positions": []}
    old(_video(env.adult / "scene.mp4"))
    _, actions = env.scan()
    labels = json.loads(actions[0]["meta"])["labels"]
    assert labels == {"category": "straight", "participants": "2", "oral": ["rimjob"],
                      "penetration": ["pegging", "strap_on"], "bdsm": ["bdsm"], "manual": ["prostate_massage"]}
    assert '"foreplay": []' in vision["text"] and '"category": null' in vision["text"]
    tags = json.loads(db.pending_tags()[0]["tags"])
    assert {"category:straight", "rimjob", "pegging", "strap_on", "bdsm", "prostate_massage"} <= set(tags)


def test_frames_sent_in_groups_and_merged_by_vote(env, vision, monkeypatch):
    from pathlib import Path
    from app.plugins import adult
    detailed = Path(__file__).parents[1] / "defaults" / "adult_taxonomy.detailed.json"
    monkeypatch.setattr(env.cfg, "ADULT_TAXONOMY", str(detailed))
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES", 8)
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES_PER_CALL", 3)
    monkeypatch.setattr(env.cfg, "ADULT_MIN_VOTES", 2)
    monkeypatch.setattr(adult, "frames_for", lambda files, n: [b"x"] * n)
    replies = iter([
        {"flag": False, "category": "Straight", "participants": 2, "oral": ["rimjob", "blowjob"], "confidence": 0.9},
        {"flag": False, "category": "straight", "oral": ["Rimjob"], "bdsm": ["shibari"], "confidence": 0.8},
        {"flag": False, "category": "group", "oral": ["blowjob"], "confidence": 0.7},
    ])
    sizes = []

    def fake(system, text, images, **kw):
        sizes.append(len(images))
        return next(replies)
    from app import llm
    monkeypatch.setattr(llm, "vision_json", fake)
    old(_video(env.adult / "scene.mp4"))
    _, actions = env.scan()
    meta = json.loads(actions[0]["meta"])
    assert sizes == [3, 3, 2]
    assert meta["labels"] == {"category": "group", "participants": "2", "oral": ["blowjob", "rimjob"]}   # 3+ seen once
    assert meta["adult"]["requests"] == 3 and meta["adult"]["confidence"] == 0.8
    assert len(meta["model_reply"]) == 3


def test_flag_in_any_group_quarantines(env, vision, monkeypatch):
    from app.plugins import adult
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES", 4)
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES_PER_CALL", 2)
    monkeypatch.setattr(adult, "frames_for", lambda files, n: [b"x"] * n)
    replies = iter([{"flag": False, "category": "straight", "confidence": 0.9},
                    {"flag": True, "flag_reason": "possible minor"}])
    from app import llm
    monkeypatch.setattr(llm, "vision_json", lambda *a, **k: next(replies))
    old(_video(env.adult / "x.mp4"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult_flagged"


def test_missing_category_still_files_with_tags(env, vision):
    vision["reply"] = {"flag": False, "tags": ["pov"], "confidence": 0.95}
    old(_video(env.adult / "y.mp4"))
    _, actions = env.scan()
    assert actions[0]["kind"] == "adult"


def test_category_reconciled_across_scene_parts():
    from collections import Counter
    from app.plugins.adult import _decide
    cats = ["straight", "lesbian", "gay", "bisexual", "trans", "group", "other"]
    # interview intro, girl-girl part, then the threesome
    assert _decide("category", Counter({"other": 1, "lesbian": 1, "group": 2}), 4, cats) == "group"
    assert _decide("category", Counter({"other": 3}), 3, cats) == "other"
    assert _decide("category", Counter({"straight": 3, "trans": 1}), 4, cats) == "straight"   # one stray vote
    assert _decide("category", Counter({"straight": 2, "trans": 2}), 4, cats) == "trans"
    assert _decide("participants", Counter({"4": 1, "3": 2}), 3, ["1", "2", "3", "4", "5+"]) == "3"
    assert _decide("participants", Counter({"2": 1, "3": 1}), 2, ["1", "2", "3", "4", "5+"]) == "3"
    assert _decide("setting", Counter({"other": 2, "studio": 1}), 3, ["studio", "other"]) == "studio"


def test_per_group_min_votes_and_meanings_in_prompt(env, vision, monkeypatch, tmp_path):
    from app import llm
    from app.plugins import adult
    tax = {"_help": {"category": "TEST-MEANING"}, "_min_votes": {"body": 2},
           "category": ["straight", "other"], "body": ["blonde", "petite"], "oral": ["rimjob"]}
    f = tmp_path / "tax.json"
    f.write_text(json.dumps(tax))
    monkeypatch.setattr(env.cfg, "ADULT_TAXONOMY", str(f))
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES", 4)
    monkeypatch.setattr(env.cfg, "ADULT_FRAMES_PER_CALL", 2)
    monkeypatch.setattr(adult, "frames_for", lambda files, n: [b"x"] * n)
    replies = iter([{"flag": False, "category": "straight", "body": ["blonde", "petite"], "oral": ["rimjob"],
                     "confidence": 0.9},
                    {"flag": False, "category": "straight", "body": ["blonde"], "confidence": 0.9}])
    texts = []
    monkeypatch.setattr(llm, "vision_json", lambda s, t, i, **k: (texts.append(t), next(replies))[1])
    old(_video(env.adult / "z.mp4"))
    _, actions = env.scan()
    labels = json.loads(actions[0]["meta"])["labels"]
    assert labels["body"] == ["blonde"] and labels["oral"] == ["rimjob"]    # petite seen once: dropped
    assert "TEST-MEANING" in texts[0]
