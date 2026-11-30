---
title: AI provider and usage
nav_order: 7
---

# AI provider and usage

mediasorter uses AI only where catalogues can't decide: naming an unknown video, picking a music category,
identifying a book from its first pages, labelling adult media. Everything else (TMDB, MusicBrainz, ISBNs, photo
dates, DATs) works without it.

## Choosing an endpoint

Any **OpenAI-compatible** endpoint works. Set it under **Settings → AI provider**:

| Setting | Example |
|---|---|
| Endpoint URL | `http://192.168.1.20:8080/v1` (local), `https://api.openai.com/v1` (cloud) |
| API key | the key your server or provider expects (`none` for most local servers) |
| Model | the text model, e.g. `qwen2.5-14b-instruct`, `gpt-4o-mini` |
| Vision model | a model that understands images; empty = same as the text model |
| Speech-to-text | optional Whisper endpoint, used to tell speech from music and describe unknown videos |

Press **Test connections**: it lists the models the endpoint offers and sends one tiny request.

**Local or cloud?**

- **Local** (Strata, Ollama, LocalAI, vLLM, LM Studio on a PC with a GPU): free per request, nothing leaves your
  network, and you choose the model, including models without content restrictions for adult labelling. A 12 GB
  GPU runs a capable 7–14B model.
- **Cloud** (OpenAI, OpenRouter, others): no hardware, pay per token, and their content rules apply: most refuse
  adult images. You can point the adult plugin at a separate local endpoint and use the cloud for the rest.

## The AI usage page

Every request is logged: the plugin that asked, why (e.g. *music category*, *identify video*), the item, model,
how long it took, tokens in and out, estimated cost, and success or error. Open any request to see the full
prompt and reply (images are replaced by a note with their size).

- Set **Price per 1M input/output tokens** to see costs; leave 0 for local models.
- Turn off **Log prompts and replies** to keep only the numbers.
- Entries older than **Keep the AI log for** (90 days) are removed.

Use it to spot an endpoint that's down (a row of errors), a model that's slow, or a plugin that asks more than
expected.

## Tuning quality

- **Music:** edit the meanings in the categories file; the AI chooses from them.
- **Adult:** more frames (*Frames*) give better coverage; *Frames per call* controls how many go in one request;
  the taxonomy's `_min_votes` drops tags only one group of frames saw.
- Raise **Min confidence** (General) to send more borderline items to review instead of filing them.
