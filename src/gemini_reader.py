"""Gemini as a reader: the two jobs Typhoon and qwen do locally, through Google's API instead.

Only what leaves the machine lives here -- the page image and our own instructions. Everything that
decides what a reading means (degeneracy, merge, certlink, personlink, slips, tolls, doctypes,
payee, regions, docdate, arith) stays in serving/pipeline.py and runs on Gemini's answer exactly as
it runs on the local models'. That is the reason this sits behind our server rather than in the
webapp: measured 2026-10-05 on the golden key, Gemini called directly scored 81.5% and 77 of its
120 misses were patterns those checks exist for.

Two ways to use it, chosen by `serving/config.GEMINI_MODE`:

- `two_step` -- `transcribe` then `extract`. The same shape as the local pipeline: stage 1 is given
  Typhoon's own prompt, so the transcript is the Markdown-with-HTML-tables every guard was written
  against, and stage 2 gets our stage-2 prompt, the category's rules and the reduced schema.
- `one_call` -- `read_page`. The fields come from the image itself, which is how the 81.5% was
  measured, with the transcript asked for alongside so the guards still have text to read.

No SDK: one REST call through the httpx every other model call here already uses. Nothing here
reads the environment -- the key and model are passed in by serving/config.py.
"""
import json

import httpx

import stage2_extract as s2
from ocr_pipeline import build_prompt, to_base64

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Statuses worth another attempt. Everything else in 4xx is a request the API will refuse again --
# a bad key, a schema it cannot take, a model name that does not exist -- so retrying only spends
# the caller's lease.
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class GeminiError(Exception):
    """The API refused or broke. `message` carries no document content and never the key."""

    def __init__(self, status, message, retryable):
        super().__init__(message)
        self.status, self.message, self.retryable = status, message, retryable


def _without_patterns(node):
    """The reduced schema minus `pattern`, which Gemini's structured output has refused before.

    Measured on the webapp's side on 2026-08-21, which drops it for the same reason. Nothing is
    lost: every reply is still validated against their contract after assembly.
    """
    if isinstance(node, list):
        return [_without_patterns(item) for item in node]
    if isinstance(node, dict):
        return {key: _without_patterns(value) for key, value in node.items() if key != "pattern"}
    return node


def _error_message(response):
    try:
        message = response.json().get("error", {}).get("message", "")
    except ValueError:
        message = ""
    return (message or response.reason_phrase or "no message")[:200]


def generate(parts, api_key, model, system=None, schema=None, timeout=300):
    """One generateContent call. Returns the reply's text, thought parts left out."""
    body = {"contents": [{"role": "user", "parts": parts}]}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if schema is not None:
        body["generationConfig"] = {"responseMimeType": "application/json",
                                    "responseJsonSchema": _without_patterns(schema)}
    response = httpx.post(API.format(model=model), headers={"x-goog-api-key": api_key},
                          json=body, timeout=timeout)
    if response.status_code != 200:
        raise GeminiError(response.status_code, _error_message(response),
                          response.status_code in RETRYABLE_STATUSES)

    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise GeminiError(200, f"no answer: {reason}", False)
    candidate = candidates[0]
    finish = candidate.get("finishReason")
    if finish not in (None, "STOP"):
        # MAX_TOKENS, SAFETY, RECITATION... A truncated or withheld answer is not one to assemble.
        # RECITATION is Google's filter for text it thinks it has seen before, and a receipt's
        # printed boilerplate trips it: measured 2026-10-05, three plain transcriptions in 34 were
        # stopped, and the same pages read cleanly when asked again. So it is worth a retry.
        raise GeminiError(200, f"answer stopped: {finish}", finish in ("MAX_TOKENS", "RECITATION"))
    return "".join(part.get("text", "") for part in (candidate.get("content") or {}).get("parts", [])
                   if not part.get("thought"))


def _image(img):
    """Lossless PNG, as Typhoon is sent: JPEG artefacts blur exactly the thin strokes that matter."""
    return {"inlineData": {"mimeType": "image/png", "data": to_base64(img)}}


def _json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GeminiError(200, "answer was not JSON", True) from exc


def transcribe(img, api_key, model, timeout=300):
    """Stage 1. Typhoon's own prompt, so the text has the shape every guard reads."""
    return generate([_image(img), {"text": build_prompt(figure_language="English")}],
                    api_key, model, timeout=timeout)


def extract(transcript, api_key, model, category=None, timeout=300):
    """Stage 2. The local model's system prompt, category rules and reduced schema, unchanged."""
    return _json(generate([{"text": transcript}], api_key, model,
                          system=s2.category_prompt(category), schema=s2.reduced_schema(),
                          timeout=timeout))


READ_PAGE = """This is one scanned page from a Thai expense-clearing set. Do two things, in this order.

1. transcript -- transcribe the whole page, following these instructions exactly:

{stage1}

2. billCandidates -- the bills on this page, by the rules you were given. Those rules speak of text
that has already been transcribed: read every value from the page image itself, and use your
transcript only to keep your place.

originalTotal is the document's own total and clearingAmount is the amount actually handed over --
the จำนวนเงินสุทธิ or ยอดชำระ line, which on a bill with withholding tax is less than the total. When
the page prints only one total, that total is both originalTotal and clearingAmount."""


def read_page(img, api_key, model, category=None, timeout=300):
    """Both stages in one call. Returns (transcript, reduced).

    `transcript` is first in the schema so it is written before the fields are chosen.
    """
    reduced = s2.reduced_schema()
    schema = {"type": "object",
              "properties": {"transcript": {"type": "string"}, **reduced["properties"]},
              "required": ["transcript", *reduced["required"]],
              "additionalProperties": False}
    prompt = READ_PAGE.format(stage1=build_prompt(figure_language="English").strip())
    data = _json(generate([_image(img), {"text": prompt}], api_key, model,
                          system=s2.category_prompt(category), schema=schema, timeout=timeout))
    return data.pop("transcript", "") or "", data
