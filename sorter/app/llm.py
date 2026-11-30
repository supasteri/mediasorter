"""The AI provider: one OpenAI-compatible endpoint (Strata, LocalAI, Ollama, vLLM, LM Studio, OpenAI, ...)
configured under Settings > AI provider, used by every plugin.

Every request is recorded in the AI log (llm_calls): which plugin asked and why, model, time taken, tokens,
estimated cost, success or error, and (unless turned off) the prompt and reply with images left out."""
import base64
import contextvars
import json
import logging
import re
import time

import requests

from . import config

log = logging.getLogger("sorter.llm")

# who is asking: set by the worker around each plugin call (main.process / run_batches)
CURRENT_PLUGIN: contextvars.ContextVar = contextvars.ContextVar("llm_plugin", default=None)
_BODY_MAX = 20000


def _extract_json(txt: str) -> dict:
    txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        raise ValueError(f"no JSON in LLM reply: {txt[:200]}")
    return json.loads(txt[a:b + 1])


def _loggable(messages) -> tuple[str, int]:
    """The request as text for the log, with each image replaced by a short note."""
    images = 0
    out = []
    for m in messages:
        c = m.get("content")
        if isinstance(c, list):
            parts = []
            for p in c:
                if p.get("type") == "image_url":
                    images += 1
                    url = p.get("image_url", {}).get("url", "")
                    parts.append(f"[image {images}, {len(url) * 3 // 4 // 1024} KB]")
                else:
                    parts.append(p.get("text", ""))
            c = "\n".join(parts)
        out.append(f"--- {m.get('role')} ---\n{c}")
    return "\n".join(out)[:_BODY_MAX], images


def _item_id():
    try:
        from .fsops import CURRENT_ITEM
        return CURRENT_ITEM.get()
    except Exception:  # noqa: BLE001
        return None


def _record(*, kind, endpoint, model, purpose, started, ok, error=None, usage=None, images=0, request="",
            response=""):
    usage = usage or {}
    tin, tout = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
    cost = tin / 1e6 * float(config.LLM_PRICE_IN or 0) + tout / 1e6 * float(config.LLM_PRICE_OUT or 0)
    keep = bool(config.LLM_LOG_BODIES)
    try:
        from . import db
        db.log_llm(ts=time.time(), plugin=CURRENT_PLUGIN.get() or "system", purpose=purpose, item_id=_item_id(),
                   kind=kind, endpoint=endpoint, model=model, ms=int((time.time() - started) * 1000), ok=int(ok),
                   error=(str(error)[:1000] if error else None), tokens_in=tin, tokens_out=tout, images=images,
                   cost=round(cost, 6), request=request if keep else None,
                   response=(response[:_BODY_MAX] if keep and response else None))
    except Exception as e:  # noqa: BLE001  (logging must never break sorting)
        log.debug("couldn't record AI call: %s", e)


def chat_json(system: str, user, *, base_url=None, api_key=None, model=None, purpose: str = "") -> dict:
    """OpenAI-compatible chat call returning parsed JSON. `user` is a string or a content-parts list."""
    has_images = isinstance(user, list) and any(p.get("type") == "image_url" for p in user)
    model = model or ((config.LLM_VISION_MODEL or config.LLM_MODEL) if has_images else config.LLM_MODEL)
    endpoint = (base_url or config.LLM_BASE_URL).rstrip("/")
    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
    }
    req_text, images = _loggable(body["messages"])
    hdr = {"Authorization": f"Bearer {api_key or config.LLM_API_KEY}"}
    url = f"{endpoint}/chat/completions"
    started = time.time()
    reply = ""
    try:
        r = requests.post(url, json=body, headers=hdr, timeout=config.LLM_TIMEOUT)
        if r.status_code in (400, 422):          # server doesn't support response_format
            body.pop("response_format")
            r = requests.post(url, json=body, headers=hdr, timeout=config.LLM_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        reply = data["choices"][0]["message"]["content"] or ""
        parsed = _extract_json(reply)
    except Exception as e:
        detail = e
        if isinstance(e, requests.HTTPError) and e.response is not None:
            detail = f"{e} - {e.response.text[:500]}"
        _record(kind="chat", endpoint=endpoint, model=model, purpose=purpose, started=started, ok=False,
                error=detail, images=images, request=req_text, response=reply)
        raise
    _record(kind="chat", endpoint=endpoint, model=data.get("model") or model, purpose=purpose, started=started,
            ok=True, usage=data.get("usage"), images=images, request=req_text, response=reply)
    return parsed


def vision_json(system: str, text: str, images: list[bytes], *, base_url=None, api_key=None, model=None,
                purpose: str = "") -> dict:
    """Same as chat_json with JPEG images attached (OpenAI image_url data-URI format)."""
    parts = [{"type": "text", "text": text}]
    for img in images:
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}})
    return chat_json(system, parts, base_url=base_url, api_key=api_key, model=model, purpose=purpose)


def transcribe(wav_path, purpose: str = "transcribe audio") -> str:
    if not config.STT_BASE_URL:
        return ""
    started = time.time()
    endpoint = config.STT_BASE_URL.rstrip("/")
    try:
        with open(wav_path, "rb") as f:
            r = requests.post(f"{endpoint}/audio/transcriptions", files={"file": ("clip.wav", f, "audio/wav")},
                              data={"model": config.STT_MODEL}, timeout=900)
        r.raise_for_status()
        text = r.json().get("text", "")
    except Exception as e:
        _record(kind="speech", endpoint=endpoint, model=config.STT_MODEL, purpose=purpose, started=started, ok=False,
                error=e)
        raise
    _record(kind="speech", endpoint=endpoint, model=config.STT_MODEL, purpose=purpose, started=started, ok=True,
            response=text)
    return text


def test(base_url=None, api_key=None, model=None) -> dict:
    """For the Test button: list the models, then one tiny JSON request."""
    endpoint = (base_url or config.LLM_BASE_URL).rstrip("/")
    hdr = {"Authorization": f"Bearer {api_key or config.LLM_API_KEY}"}
    out = {"endpoint": endpoint, "models": [], "ok": False}
    t = time.time()
    try:
        r = requests.get(f"{endpoint}/models", headers=hdr, timeout=15)
        r.raise_for_status()
        out["models"] = [m.get("id") for m in (r.json().get("data") or []) if m.get("id")]
    except Exception as e:  # noqa: BLE001
        out["models_error"] = str(e)[:300]
    token = CURRENT_PLUGIN.set("settings")
    try:
        d = chat_json('Reply with ONLY this JSON: {"ok": true}', "Connection test.", base_url=base_url,
                      api_key=api_key, model=model, purpose="connection test")
        out["ok"] = bool(d.get("ok"))
        out["reply_ms"] = int((time.time() - t) * 1000)
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:500]
    finally:
        CURRENT_PLUGIN.reset(token)
    return out
