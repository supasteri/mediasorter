"""What the worker is doing right now, for the UI's progress bar.

Plugins call step("Labelling frames", 2, 5) as they go; done/total are optional (no bar, just the text)."""
import time

NOW = {"item": None, "since": None, "step": None, "done": None, "total": None, "step_since": None}
BATCH = {"step": None, "since": None}          # post-processing tools (beets, igir, ...) between items


def start(item_id):
    NOW.update(item=item_id, since=time.time(), step="Starting", done=None, total=None, step_since=time.time())


def step(text: str, done: int | None = None, total: int | None = None):
    if NOW["item"] is None:
        return
    if text != NOW["step"]:
        NOW["step_since"] = time.time()
    NOW.update(step=text, done=done, total=total)


def finish():
    NOW.update(item=None, since=None, step=None, done=None, total=None, step_since=None)


def batch(text: str | None):
    BATCH.update(step=text, since=time.time() if text else None)


def snapshot() -> dict:
    return {**NOW, "batch": dict(BATCH)}
