"""The company AI server as a reader: the two jobs Typhoon and qwen do locally, on IT's machine.

Only what leaves this process lives here -- the page image and our own instructions, sent to a server
inside the company network. Everything that decides what a reading means (degeneracy, merge,
certlink, personlink, slips, tolls, doctypes, payee, regions, docdate, arith) stays in
serving/pipeline.py and runs on this reader's answer exactly as it runs on the others'.

The server is IT's. A model is not always loaded, so every call follows the protocol of their own
scripts: ask the control service for a lease -> call the model on the port it names -> release the
lease. The model itself speaks the OpenAI chat-completions dialect.

    stage 1   transcribe   page image -> Markdown/HTML text, Typhoon's own prompt
    stage 2   extract      transcript -> reduced JSON, our stage-2 prompt and category rules

The lease is taken per call, not held across a file: a lease nobody released blocks the model for
everyone else on a shared server until its TTL runs out, and our pipeline alternates between the two
models page by page. If swapping proves slow in practice, holding a lease across a request is the
change to make -- it is not made on a guess.

No SDK, and nothing here reads the environment: serving/config.py builds a `Settings` and hands it in.
Every call takes `until`, an absolute time.perf_counter() deadline, so a slow acquire cannot leave the
model call with a fresh full timeout.
"""
import contextlib
import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx
import jsonschema

import stage2_extract as s2
from gemini_reader import _without_patterns
from ocr_pipeline import build_prompt, to_base64

log = logging.getLogger("adv-clear")

# Statuses worth another attempt by the caller. A 4xx the server will repeat -- an unknown lease
# name, a request body it cannot take -- only spends the caller's lease.
RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}

# Below this many seconds left, a second stage-2 attempt cannot finish; better to fail now.
MIN_RETRY_S = 30.0


class CompanyError(Exception):
    """The AI server refused or broke. `message` carries no document content."""

    def __init__(self, status, message, retryable):
        super().__init__(message)
        self.status, self.message, self.retryable = status, message, retryable


@dataclass(frozen=True)
class Settings:
    ctl_url: str                    # the lease service, e.g. http://host:8095
    host: str                       # where the model's port is, e.g. host
    stage1_lease: str               # names the model to the lease service
    stage1_model: str               # names it to the chat endpoint
    stage2_lease: str
    stage2_model: str = ""          # empty: use the model name the lease reply carries
    ttl: int = 600                  # seconds a lease lives if nobody releases it
    acquire_timeout: float = 120.0  # how long the server may wait for a model before "busy"
    repeat_penalty: float = 1.25
    max_tokens: int = 12000
    stage2_max_tokens: int = 8192
    stage2_extra: dict = field(default_factory=dict)   # merged into the stage-2 body first


def _message(response):
    try:
        body = response.json()
        message = body.get("detail") or body.get("error") or body.get("message") or ""
        if isinstance(message, dict):
            message = message.get("message", "")
    except ValueError:
        message = ""
    return str(message or response.reason_phrase or "no message")[:200]


def _check(response, echo=True):
    """Raise on a refusal. `echo=False` for the model's own endpoint: an OpenAI-style server puts a
    slice of the rejected input in its error text, and that input is the document (R18). The lease
    service never sees a document, so its message is safe to pass on."""
    if response.status_code >= 400:
        message = _message(response) if echo else (response.reason_phrase or "refused")
        raise CompanyError(response.status_code, message, response.status_code in RETRYABLE_STATUSES)
    return response


def _left(until):
    """Seconds to the caller's deadline. Out of time is a timeout, which pipeline._deadline_aware
    reports as a deadline breach rather than a fault of the server."""
    left = until - time.perf_counter()
    if left <= 0:
        raise httpx.ReadTimeout("deadline reached")
    return left


@contextlib.contextmanager
def lease(settings, name, until):
    """Hold a model for the length of the with-block, and give it back whatever happens.

    Acquire waits while the model loads or while someone else holds it. IT's `wait` parameter makes the
    *server* do the waiting, so a lease is not granted to a caller who has already given up. It is
    bounded by `acquire_timeout` and by the caller's deadline: running out of the first is "busy, ask
    again" (429), running out of the second is a deadline breach.
    """
    ctl = settings.ctl_url.rstrip("/")
    budget = min(float(settings.acquire_timeout), _left(until))
    try:
        response = httpx.post(f"{ctl}/models/{name}/acquire",
                              params={"ttl": settings.ttl, "wait": int(budget)}, timeout=budget + 10)
        got = _check(response).json()
        token = got["lease"]
        model = got.get("model") or name
        port = int(got["port"])
        if not 0 < port < 65536:
            raise ValueError("port out of range")
    except httpx.TimeoutException as exc:
        if budget < settings.acquire_timeout:
            raise                                       # the deadline ran out, not the wait
        raise CompanyError(429, f"no lease on {name} within {budget:.0f}s", True) from exc
    except (KeyError, TypeError, ValueError) as exc:    # includes a body that is not JSON
        raise CompanyError(502, "the lease reply was not usable", True) from exc
    try:
        yield {"port": port, "model": model}
    finally:
        try:
            released = httpx.post(f"{ctl}/models/{model}/release", params={"lease": token}, timeout=15)
            if released.status_code >= 400:
                log.warning("company lease on %s not released (%d)", name, released.status_code)
        except Exception as exc:                        # TTL frees it anyway; never mask the real error
            log.warning("company lease on %s not released (%s)", name, type(exc).__name__)


def _chat(settings, port, body, until):
    """One chat-completions call. Returns (text, finish_reason)."""
    response = _check(httpx.post(f"http://{settings.host}:{port}/v1/chat/completions",
                                 json=body, timeout=_left(until)), echo=False)
    try:
        choice = response.json()["choices"][0]
        return choice["message"].get("content") or "", choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise CompanyError(502, "the model's reply had no choices", True) from exc


def transcribe(img, settings, seed=42, until=None):
    """Stage 1. Typhoon's own prompt and the same sampling as the local reader, so the text has the
    shape every guard reads. Greedy, so a looped page is retried at another size, as locally.

    The penalty is sent under both names -- `repeat_penalty` (llama.cpp, Ollama) and
    `repetition_penalty` (vLLM) -- because which engine serves Typhoon is not known, and the loop fix
    depends on it being applied. A server ignores the one it does not know."""
    body = {
        "model": settings.stage1_model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": build_prompt(figure_language="English")},
            # Lossless PNG, as to the local model: JPEG artefacts blur the thin strokes that matter.
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{to_base64(img)}"}}]}],
        "max_tokens": settings.max_tokens, "temperature": 0, "top_p": 0.6, "seed": seed,
        "repeat_penalty": settings.repeat_penalty, "repetition_penalty": settings.repeat_penalty,
    }
    with lease(settings, settings.stage1_lease, until) as got:
        text, _ = _chat(settings, got["port"], body, until)
    return text


_THINK_END = "</think>"
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def _parse(text):
    """The reply as JSON, tolerating what a chat model wraps around it: a reasoning block (a lone
    closing tag included), a fence, a sentence of prose."""
    cleaned = (text or "").rpartition(_THINK_END)[2].strip()
    cleaned = _FENCE.sub("", cleaned).strip()
    first, last = cleaned.find("{"), cleaned.rfind("}")
    if first != -1 and last > first:
        cleaned = cleaned[first:last + 1]
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise CompanyError(200, "answer was not JSON", True) from exc


def extract(transcript, settings, category=None, seed=42, until=None):
    """Stage 2. Our system prompt, the category's rules and the reduced schema, unchanged.

    The schema is asked for through `response_format`, but whether this server enforces it is not
    something IT has said, so the answer is checked here either way -- against the schema as sent
    (no `pattern`), because the contract schema is validated on the assembled result afterwards and
    a stricter check here would fail a whole page on one date written the wrong way. A bad answer is
    asked for once more on the same lease, warmer, since a greedy repeat would answer the same.
    """
    schema = _without_patterns(s2.reduced_schema())
    system = s2.category_prompt(category)
    last = None
    with lease(settings, settings.stage2_lease, until) as got:
        for attempt in range(2):
            if attempt and _left(until) < MIN_RETRY_S:
                break
            body = {
                **settings.stage2_extra,
                "model": settings.stage2_model or got["model"],
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": transcript}],
                "max_tokens": settings.stage2_max_tokens, "temperature": 0.3 if attempt else 0,
                "seed": seed + attempt,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "bill_candidates", "strict": True,
                                                    "schema": schema}},
            }
            text, finish = _chat(settings, got["port"], body, until)
            if finish == "length":                      # the same limit would cut it again
                raise CompanyError(200, "answer stopped: length", True)
            try:
                data = _parse(text)
                jsonschema.validate(data, schema)
                return data
            except CompanyError as exc:
                last = exc
            except jsonschema.ValidationError:
                last = CompanyError(200, "answer did not match the schema", True)
    raise last or CompanyError(504, "no time left for a second attempt", True)
