"""POST /v1/extract -- one request in, one contract response out.

Deliberately not a job API. Their system swaps us in where a Gemini call was, by env var, and the
smaller our interface the smaller their adapter stays. See ../plan/06-production-api.md section 1.

    ../.venv/Scripts/python.exe -m uvicorn serving.app:app --host 127.0.0.1 --port 8000
"""
import asyncio
import base64
import json
import logging
import re
import secrets
import sys
import time
import uuid
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

import config
import pipeline
from pipeline import Deadline, Retryable, Terminal

# Importing pipeline first is what puts src/ on the path; these have to follow it.
import requisition_reader as R
import stage2_extract as s2
import tolls

# Format carries no document content by design (R18): request id, size, pages, timing, status.
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("adv-clear")

app = FastAPI(title="ADV Clear — bill extraction", version="1.0.0",
              docs_url="/docs", openapi_url="/openapi.json")

# Bounds in-flight inference. Anything beyond it is refused immediately rather than queued:
# a request that waits 4 minutes for a slot then runs into the deadline has consumed a worker
# lease to produce a 504. The caller treats the 429 as retryable and comes back.
#
# One pool per reader, because they are bounded by different things and sharing a number meant the
# Gemini path inherited a ceiling chosen for an 8 GB card. The local reader holds the GPU; the
# Gemini reader holds none -- the page is read at Google and only rasterising and the guards run
# here. A local request can therefore never be crowded out by Gemini traffic, which is the other
# half of why they are separate rather than one larger pool.
# Keyed off config.READERS, so a reader added without a limit of its own fails at import rather than
# with a KeyError on the first request that happens to use it.
_slot_limits = {"local": config.MAX_CONCURRENT, "gemini": config.MAX_CONCURRENT_GEMINI,
                "company": config.MAX_CONCURRENT_COMPANY}
_slots = {reader: asyncio.Semaphore(_slot_limits[reader]) for reader in config.READERS}

ACCEPTED = ("application/pdf", "image/png", "image/jpeg", "image/jpg",
            "application/octet-stream")

_model_versions = {}


def _fail(status, code, message, retryable, request_id):
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "retryable": retryable}},
        headers={"X-Request-Id": request_id})


def _authorised(request):
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    # Constant-time: a plain == leaks the token's prefix through timing, one character at a time.
    return secrets.compare_digest(token, config.AUTH_TOKEN)


@app.on_event("startup")
async def _startup():
    if not config.AUTH_TOKEN:
        raise RuntimeError(
            "AUTH_TOKEN is not set. Refusing to start -- an unauthenticated endpoint that "
            "accepts documents containing national ID and bank numbers is not a default.")
    # Their schema file is not in the repo -- it is a file a person drops in, so a fresh machine
    # has to be told where it went. Without it every request would 500 inside validation, one
    # page at a time, after having already spent a minute of GPU on it. Fail at boot instead.
    if not s2.CONTRACT_SCHEMA.exists():
        raise RuntimeError(
            f"Their contract schema is not at {s2.CONTRACT_SCHEMA}. Refusing to start -- every "
            f"reply is validated against it, so the first request would fail after a minute of "
            f"inference. Copy the file over and set $env:CONTRACT_SCHEMA to its path.")
    for tag in (config.STAGE1_MODEL, config.STAGE2_MODEL):
        _model_versions[tag] = config.model_version(tag)
    log.info("ready backend=%s stage1=%s stage2=%s max_concurrent=local %d/gemini %d deadline=%ds",
             config.MODEL_BACKEND, config.STAGE1_MODEL, config.STAGE2_MODEL,
             config.MAX_CONCURRENT, config.MAX_CONCURRENT_GEMINI, config.INFERENCE_DEADLINE_S)
    # Said at boot rather than discovered on the first Gemini request. Never the key itself.
    unready = config.gemini_unready()
    log.info("reader default=%s gemini=%s", config.READER,
             f"ready model={config.GEMINI_MODEL} mode={config.GEMINI_MODE} "
             f"policy={config.GEMINI_DATA_POLICY}" if unready is None else f"off ({unready})")
    # A fingerprint, never the token. Two terminals disagreeing about AUTH_TOKEN presents as
    # "every authenticated request 401s while the bad-token check passes", which is hard to tell
    # from a broken endpoint. Comparing eight hex characters settles it in seconds, and a
    # truncated SHA-256 gives nothing away.
    unready = config.company_unready()
    log.info("company ai server=%s max_concurrent=%d",
             f"ready ctl={config.COMPANY_CTL_URL} stage1={config.COMPANY_STAGE1_MODEL} "
             f"stage2={config.COMPANY_STAGE2_MODEL}" if unready is None else f"off ({unready})",
             config.MAX_CONCURRENT_COMPANY)
    log.info("auth token fingerprint=%s from %s",
             config.token_fingerprint(), config.AUTH_TOKEN_SOURCE)


@app.get("/health")
async def health():
    """Is the service up, and which readers and models would it use?

    Since 2026-12-03 the webapp offers only the company server and Gemini, so this laptop's Ollama is no
    longer required: its models are reported only when it answers. A reader that is not configured is
    named with its reason; the service is unhealthy only when the default reader cannot run. The company
    server itself is not called here -- that would take a lease on IT's server for every health check.
    """
    company, gemini = config.company_unready(), config.gemini_unready()
    readers = {
        "company": {"ready": company is None, "reason": company,
                    "stage1": f"{config.COMPANY_STAGE1_LEASE}: {config.COMPANY_STAGE1_MODEL}",
                    "stage2": f"{config.COMPANY_STAGE2_LEASE}: {config.COMPANY_STAGE2_MODEL or '(model named by the lease)'}"},
        "gemini": {"ready": gemini is None, "reason": gemini, "model": f"{config.GEMINI_MODEL} ({config.GEMINI_MODE})"},
    }
    body = {"status": "ok", "defaultReader": config.READER, "readers": readers,
            "maxConcurrentGemini": config.MAX_CONCURRENT_GEMINI,
            "maxConcurrentCompany": config.MAX_CONCURRENT_COMPANY,
            "inferenceDeadlineSeconds": config.INFERENCE_DEADLINE_S}
    if config.READER in readers and not readers[config.READER]["ready"]:
        return JSONResponse(status_code=503, content={**body, "status": "unhealthy",
                                                      "reason": f"default reader {config.READER}: {readers[config.READER]['reason']}"})
    if config.READER != "local":
        return body
    try:
        r = httpx.get(f"{config.MODEL_BASE_URL.rstrip('/')}/api/tags", timeout=5)
        r.raise_for_status()
        have = {m["name"] for m in r.json().get("models", [])}
    except Exception as exc:
        return JSONResponse(status_code=503, content={
            "status": "unhealthy", "reason": f"model backend unreachable: {type(exc).__name__}"})

    missing = [t for t in (config.STAGE1_MODEL, config.STAGE2_MODEL)
               if t not in have and f"{t}:latest" not in have]
    if missing:
        return JSONResponse(status_code=503, content={
            "status": "unhealthy", "reason": f"model(s) not pulled: {', '.join(missing)}"})
    return {"status": "ok", "stage1": config.STAGE1_MODEL, "stage2": config.STAGE2_MODEL,
            "maxConcurrent": config.MAX_CONCURRENT,
            "maxConcurrentGemini": config.MAX_CONCURRENT_GEMINI,
            "maxConcurrentCompany": config.MAX_CONCURRENT_COMPANY,
            "inferenceDeadlineSeconds": config.INFERENCE_DEADLINE_S}


# The account code FA picked before uploading, sent by the webapp since 2026-09-01. Capped
# because it is used in a log line and echoed back in a header, and an unbounded header value
# should not decide the size of either. 64 matches the cap the webapp already applies.
#
# It is NOT sanitised beyond that, and does not need to be: `stage2_extract.category_prompt`
# uses the value only as a dictionary key to look up OUR OWN rule text, and appends that text.
# The value itself never reaches the model. A category we do not recognise -- junk, an injection
# attempt, or a code FA invents next year -- finds no entry and falls back to the shared prompt,
# which is exactly the behaviour every request had before this header existed.
MAX_CATEGORY_CHARS = 64

# What may be echoed back in a response header. HTTP headers are latin-1 on the wire, and the
# webapp is allowed to send the code with its Thai label attached -- echoing that verbatim would
# raise inside the response encoder and turn a good extraction into a 500.
_HEADER_SAFE = re.compile(r"[^0-9A-Za-z._-]")


def _category(request):
    """The x-category-id header, or None. Absent and empty are the same thing."""
    value = (request.headers.get("x-category-id") or "").strip()[:MAX_CATEGORY_CHARS]
    return value or None


def _category_headers(category):
    """Tell the caller what the category actually did, so a silent mismatch is visible.

    Three outcomes look identical from the webapp side otherwise: the header never arrived, it
    arrived and drove something, and it arrived and nothing is keyed on that code. The first is
    their bug and the last is ours (or a code FA added that we have no handling for), so they
    need opposite fixes.

    The value names what fired, because a category can drive two unrelated things and reporting
    only one of them misleads. `5223100` has no stage-2 prompt rule but does gate toll summing,
    and the first version of this header called that `no-rule-for-this-code` -- true of the
    prompt, and wrong about the request, which had just merged five tickets into one row.

        none            no header arrived
        no-effect       the code arrived and nothing is keyed on it
        prompt          extra stage-2 rules from data/category_rules.json
        tolls           expressway tickets summed into one row
        prompt,tolls    both
    """
    if category is None:
        return {"X-Category-Id": "-", "X-Category-Rule": "none"}
    key = s2.category_key(category)
    fired = []
    if any(s2.category_key(k) == key for k in s2.load_category_rules()):
        fired.append("prompt")
    if tolls.applies(category):
        fired.append("tolls")
    return {"X-Category-Id": _HEADER_SAFE.sub("", key)[:MAX_CATEGORY_CHARS] or "-",
            "X-Category-Rule": ",".join(fired) if fired else "no-effect"}


def _reader(request):
    """Who reads the pages: the x-reader header (the webapp's admin switch), else config.READER.

    Returns None for a value we do not know, which is refused: a typo must not quietly send a
    clearing set somewhere other than where the switch says.
    """
    value = (request.headers.get("x-reader") or "").strip().lower() or config.READER
    return value if value in config.READERS else None


def _buyer(request):
    """The x-buyer header: the set's company when it is not TEAM, as base64 of its JSON identity.

    Returns (buyer or None, ok). Absent is TEAM and fine. Present but unreadable is refused rather than
    read as TEAM, because reading another company's bills as TEAM's would stamp the wrong buyer on
    every one of them.
    """
    raw = (request.headers.get("x-buyer") or "").strip()
    if not raw:
        return None, True
    try:
        value = json.loads(base64.b64decode(raw, validate=True).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, False
    keys = ("name", "address", "taxId")
    if not isinstance(value, dict) or not all(isinstance(value.get(k), str) for k in keys) or not value["name"].strip():
        return None, False
    return {k: value[k].strip() for k in keys}, True


def _model_headers(reader):
    """X-Model-Name / X-Model-Version for the reader that actually ran."""
    if reader == "gemini":
        return {"X-Model-Name": f"{config.GEMINI_MODEL}:{config.GEMINI_MODE}",
                "X-Model-Version": "gemini-api"}
    if reader == "company":
        # The stage-2 model name comes back in IT's lease reply; when it is not set here, the lease name
        # is what identifies it (it was recorded blank, "typhoon+", until 2026-12-03).
        return {"X-Model-Name": f"{config.COMPANY_STAGE1_MODEL}+{config.COMPANY_STAGE2_MODEL or config.COMPANY_STAGE2_LEASE}",
                "X-Model-Version": "company-ai-server"}
    return {"X-Model-Name": f"{config.STAGE1_MODEL}+{config.STAGE2_MODEL}",
            "X-Model-Version": f"{_model_versions.get(config.STAGE1_MODEL, 'unknown')}+"
                               f"{_model_versions.get(config.STAGE2_MODEL, 'unknown')}"}


# A ใบเบิก is one or two pages; a longer file is somebody's whole clearing set dropped in by mistake.
REQUISITION_MAX_PAGES = 3


def _read_requisition(body):
    """The company server first (OpenThai text -> qwen), then Gemini. Returns (fields, reader, why).

    Blocking, run off the event loop. Either reader failing, or the company one finding nothing it
    can use (OpenThai reads no handwriting), passes the pages to the next one.
    """
    deadline = Deadline(config.REQUISITION_DEADLINE_S)
    images = [img for _, img in pipeline.rasterise(body, config.TARGET_DIM, deadline)][:REQUISITION_MAX_PAGES]
    reasons = []
    if config.OPENTHAI_URL and config.company_unready() is None:
        until = time.perf_counter() + min(config.REQUISITION_COMPANY_S, max(5.0, deadline.remaining - 30))
        try:
            fields = R.read_company(images, config.company_settings(), config.OPENTHAI_URL, until)
            if R.useful(fields):
                return fields, "company", None
            reasons.append("company: nothing useful read")
        except (R.RequisitionError, httpx.HTTPError) as exc:
            reasons.append(f"company: {getattr(exc, 'message', type(exc).__name__)}")
    else:
        reasons.append("company: not configured")
    unready = config.gemini_unready()
    if unready:
        raise Terminal("READER_NOT_CONFIGURED", "; ".join(reasons + [f"gemini: {unready}"]))
    if deadline.remaining < 15:
        raise Retryable("DEADLINE_EXCEEDED", "; ".join(reasons + ["gemini: no time left"]))
    try:
        fields = R.read_gemini(images, config.GEMINI_API_KEY, config.GEMINI_MODEL, timeout=deadline.remaining)
    except R.RequisitionError as exc:
        raise Retryable("READER_FAILED", "; ".join(reasons + [exc.message])) from exc
    return fields, "gemini", "; ".join(reasons)


@app.post("/v1/requisition")
async def requisition(request: Request):
    """One ใบเบิกเงินทดรองจ่าย in, its header facts out, to fill เปิดชุดเคลียร์ (FA, 2026-11-26).

    Not a bill extraction: no contract schema, no guards, and nothing kept. Every value lands in a
    box a person checks before the set is opened.
    """
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    started = time.perf_counter()
    if not _authorised(request):
        return _fail(401, "UNAUTHORISED", "missing or invalid bearer token", False, request_id)
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type and content_type not in ACCEPTED:
        return _fail(400, "UNSUPPORTED_MEDIA_TYPE", f"{content_type!r} is not accepted", False, request_id)
    body = await request.body()
    if not body:
        return _fail(400, "EMPTY_BODY", "request body is empty", False, request_id)
    if len(body) > config.MAX_BODY_BYTES:
        return _fail(413, "PAYLOAD_TOO_LARGE", f"exceeds the {config.MAX_BODY_MB} MB limit", False, request_id)
    try:
        fields, reader, fell_back = await asyncio.to_thread(_read_requisition, body)
    except Terminal as exc:
        log.info("id=%s requisition 400 %s", request_id, exc.code)
        return _fail(400, exc.code, exc.message, False, request_id)
    except Retryable as exc:
        log.warning("id=%s requisition 503 %s", request_id, exc.code)
        return _fail(503, exc.code, exc.message, True, request_id)
    except Exception as exc:
        log.exception("id=%s requisition 500 %s", request_id, type(exc).__name__)
        return _fail(500, "INTERNAL_ERROR", type(exc).__name__, True, request_id)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    # The reasons a reader was passed over carry no document content (R18): status codes and labels.
    log.info("id=%s requisition 200 reader=%s ms=%d%s", request_id, reader, elapsed_ms,
             f" fell_back=({fell_back})" if fell_back else "")
    return JSONResponse(content={"requisition": fields}, headers={
        "X-Request-Id": request_id, "X-Reader": reader, "X-Processing-Ms": str(elapsed_ms)})


@app.post("/v1/extract")
async def extract(request: Request):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    started = time.perf_counter()
    category = _category(request)

    if not _authorised(request):
        log.warning("id=%s 401 unauthorised", request_id)
        return _fail(401, "UNAUTHORISED", "missing or invalid bearer token", False, request_id)

    reader = _reader(request)
    if reader is None:
        return _fail(400, "UNKNOWN_READER",
                     f"x-reader must be one of {', '.join(config.READERS)}", False, request_id)

    # A category may insist on a reader (data/category_rules.json "forceReader"): toll tickets are
    # unreadable by the other models. It wins over the header. If that reader is not ready we refuse
    # visibly -- never fall back to another reader, never send anything anywhere unconfigured.
    requested = reader
    forced = s2.forced_reader(category)
    if forced:
        reader = forced
        if reader == "gemini" and config.gemini_unready():
            log.warning("id=%s 400 category %s forces gemini but it is not ready", request_id, category)
            return _fail(400, "READER_NOT_CONFIGURED",
                         f"category forces the gemini reader: {config.gemini_unready()}", False, request_id)

    buyer, buyer_ok = _buyer(request)
    if not buyer_ok:
        return _fail(400, "INVALID_BUYER", "x-buyer must be base64 of {name, address, taxId}", False, request_id)
    # Request-scoped: asyncio.to_thread below carries this context into the pipeline's thread.
    s2.REQUEST_BUYER.set(buyer)

    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type and content_type not in ACCEPTED:
        return _fail(400, "UNSUPPORTED_MEDIA_TYPE",
                     f"{content_type!r} is not one of {', '.join(ACCEPTED)}", False, request_id)

    body = await request.body()
    if not body:
        return _fail(400, "EMPTY_BODY", "request body is empty", False, request_id)
    if len(body) > config.MAX_BODY_BYTES:
        return _fail(413, "PAYLOAD_TOO_LARGE",
                     f"{len(body)} bytes exceeds the {config.MAX_BODY_MB} MB limit",
                     False, request_id)

    slots, limit = _slots[reader], _slot_limits[reader]
    if slots.locked():           # locked() is True exactly when no permits remain
        log.info("id=%s 429 all %d %s slot(s) busy", request_id, limit, reader)
        return _fail(429, "MODEL_BUSY",
                     f"all {limit} {reader} inference slot(s) in use", True, request_id)

    deadline = Deadline(config.INFERENCE_DEADLINE_S)
    async with slots:
        try:
            # The pipeline is blocking (sync httpx into Ollama). Off the event loop, or /health
            # stops answering for the whole of a four-minute extraction.
            response, n_pages, retries = await asyncio.to_thread(
                pipeline.run_validated, body, deadline, None, category, reader)
        except Terminal as exc:
            log.info("id=%s 400 %s bytes=%d", request_id, exc.code, len(body))
            return _fail(400, exc.code, exc.message, False, request_id)
        except Retryable as exc:
            status = 504 if exc.code == "DEADLINE_EXCEEDED" else 500
            log.warning("id=%s %d %s bytes=%d elapsed=%.1fs",
                        request_id, status, exc.code, len(body), deadline.elapsed)
            return _fail(status, exc.code, exc.message, True, request_id)
        except httpx.HTTPError as exc:
            log.warning("id=%s 503 backend %s", request_id, type(exc).__name__)
            return _fail(503, "MODEL_UNAVAILABLE",
                         f"model backend error: {type(exc).__name__}", True, request_id)
        except Exception as exc:
            log.exception("id=%s 500 unexpected %s", request_id, type(exc).__name__)
            return _fail(500, "INTERNAL_ERROR", type(exc).__name__, True, request_id)

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    log.info("id=%s 200 bytes=%d pages=%d bills=%d retries=%d ms=%d category=%s reader=%s",
             request_id, len(body), n_pages, len(response["billCandidates"]), retries, elapsed_ms,
             category or "-", reader)

    # Metadata goes in headers, never in the body: their validator is strict at the root, so an
    # extra key there would fail the whole chunk. D2 wants the model recorded per extraction.
    return JSONResponse(content=response, headers={
        "X-Request-Id": request_id,
        **_model_headers(reader),
        "X-Reader": reader,
        "X-Reader-Requested": requested,
        "X-Processing-Ms": str(elapsed_ms),
        "X-Page-Count": str(n_pages),
        **_category_headers(category),
    })
