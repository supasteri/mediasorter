import base64
import json
import logging
import re

import requests

from . import config

log = logging.getLogger("sorter.llm")


def _extract_json(txt: str) -> dict:
    txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        raise ValueError(f"no JSON in LLM reply: {txt[:200]}")
    return json.loads(txt[a:b + 1])


def chat_json(system: str, user, *, base_url=None, api_key=None, model=None) -> dict:
    """OpenAI-compatible chat call (Strata, LocalAI, Ollama, vLLM...) returning parsed JSON.
    `user` is a string or an OpenAI content-parts list (text + image_url)."""
    body = {
        "model": model or config.LLM_MODEL,
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
    }
    hdr = {"Authorization": f"Bearer {api_key or config.LLM_API_KEY}"}
    url = f"{(base_url or config.LLM_BASE_URL).rstrip('/')}/chat/completions"
    r = requests.post(url, json=body, headers=hdr, timeout=600)
    if r.status_code in (400, 422):          # server doesn't support response_format
        body.pop("response_format")
        r = requests.post(url, json=body, headers=hdr, timeout=600)
    r.raise_for_status()
    return _extract_json(r.json()["choices"][0]["message"]["content"])


def vision_json(system: str, text: str, images: list[bytes], *, base_url=None, api_key=None, model=None) -> dict:
    """Same as chat_json with JPEG images attached (OpenAI image_url data-URI format)."""
    parts = [{"type": "text", "text": text}]
    for img in images:
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}})
    return chat_json(system, parts, base_url=base_url, api_key=api_key, model=model)


def transcribe(wav_path) -> str:
    if not config.STT_BASE_URL:
        return ""
    with open(wav_path, "rb") as f:
        r = requests.post(
            f"{config.STT_BASE_URL}/audio/transcriptions",
            files={"file": ("clip.wav", f, "audio/wav")},
            data={"model": config.STT_MODEL},
            timeout=900,
        )
    r.raise_for_status()
    return r.json().get("text", "")
