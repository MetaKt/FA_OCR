"""Fixtures for the reader switch -- the local models, or Gemini behind the same checks.

The point of putting Gemini behind our server rather than in the webapp is that every guard runs on
its answer. So the assertions are about plumbing: does `x-reader` pick the reader, does each Gemini
mode reach the calls it should and nothing else, does a refusal from the API become the right one of
this server's two error kinds, and does the reply text survive Gemini's response format.

No network: every Gemini and Ollama call is replaced.

    ../.venv/Scripts/python.exe eval/test_reader.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent / "serving")]

import app
import config
import gemini_reader as G
import pipeline

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<62} got {got!r}" + ("" if ok else f"  want {want!r}"))


class FakeRequest:
    def __init__(self, headers):
        self.headers = headers


TRANSCRIPT = "<table><tr><td>บิลเงินสด</td><td>รวม 120.00</td></tr></table> " * 4

print("\nheader-01  x-reader picks the reader; nothing named means the server's default")
check("gemini", app._reader(FakeRequest({"x-reader": "gemini"})), "gemini")
check("case and spaces do not matter", app._reader(FakeRequest({"x-reader": " Gemini "})), "gemini")
check("absent -> config.READER", app._reader(FakeRequest({})), config.READER)
check("unknown -> refused, never quietly rerouted", app._reader(FakeRequest({"x-reader": "gpt"})), None)

print("\nconfig-01  Gemini is refused until the key and the data-policy declaration are both set")
saved = (config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY, config.GEMINI_MODE)
try:
    config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY, config.GEMINI_MODE = "", "no_training", "two_step"
    check("no key", config.gemini_unready(), "GEMINI_API_KEY is not set")
    config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY = "k", ""
    check("no declaration", bool(config.gemini_unready()), True)
    config.GEMINI_DATA_POLICY = "no_training"
    check("both set", config.gemini_unready(), None)
finally:
    config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY, config.GEMINI_MODE = saved

# ------------------------------------------------------------------ the pipeline, every call replaced
calls = []
originals = (pipeline.load_pages, pipeline.ocr_page, pipeline.s2.extract, pipeline.s2.validate,
             G.transcribe, G.extract, G.read_page,
             config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY, config.GEMINI_MODE,
             config.GEMINI_RETRY_READS)

# A transcript the degeneracy guard calls a loop, shaped like the one that caused this: DT10-C's
# coupon sheet prints a monthly calendar grid, and Gemini transcribes the whole of it on roughly
# half of its reads. Measured on the real page 2026-10-07:
# `loop(unique=0.31 compressed=0.10 segments=48)`.
LOOPED = ("ใบรับค่าธรรมเนียม ผ่านทางหลวงพิเศษ ระหว่างเมือง\n"
          + "".join(f"<td>{m} 1 2 3 4 5 6 7</td>\n"
                    for m in ("JANUARY", "FEBRUARY", "MARCH", "APRIL")) * 12)


def bill(total):
    return {"billCandidates": [{"documentType": {"value": "บิลเงินสด", "confidence": 0.9},
                                "originalTotal": {"value": total, "confidence": 0.9}}]}


try:
    pipeline.load_pages = lambda body, dim: [(1, "img")]
    pipeline.s2.validate = lambda response: (True, None)
    pipeline.ocr_page = lambda *a, **kw: calls.append("typhoon") or TRANSCRIPT
    pipeline.s2.extract = lambda *a, **kw: calls.append("qwen") or bill(120)
    G.transcribe = lambda img, **kw: calls.append("gemini.transcribe") or TRANSCRIPT
    G.extract = lambda text, **kw: calls.append(("gemini.extract", kw.get("category"))) or bill(120)
    G.read_page = lambda img, **kw: calls.append(("gemini.read_page", kw.get("category"))) or (TRANSCRIPT, bill(120))
    config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY = "k", "no_training"

    print("\nroute-01  local reads with the local models only")
    calls.clear()
    pipeline.run_validated(b"%PDF-x", pipeline.Deadline(600), None, "5211100")
    check("typhoon then qwen", calls, ["typhoon", "qwen"])

    print("\nroute-02  gemini two_step: Gemini for both stages, the category still reaching stage 2")
    config.GEMINI_MODE = "two_step"
    calls.clear()
    response, _, _ = pipeline.run_validated(b"%PDF-x", pipeline.Deadline(600), None, "5211100", "gemini")
    check("transcribe then extract", calls, ["gemini.transcribe", ("gemini.extract", "5211100")])
    check("and the guards ran: doctypes tagged the page", [e["role"] for e in response["billCandidates"][0]["evidence"]], ["cash_bill"])

    print("\nroute-03  gemini one_call: one request for both, the guards still on its answer")
    config.GEMINI_MODE = "one_call"
    calls.clear()
    response, _, _ = pipeline.run_validated(b"%PDF-x", pipeline.Deadline(600), None, "5211100", "gemini")
    check("one call", calls, [("gemini.read_page", "5211100")])
    check("doctypes tagged the page", [e["role"] for e in response["billCandidates"][0]["evidence"]], ["cash_bill"])

    print("\nretry-01  one_call asks again when the transcript loops, and keeps the bills it gets")
    # The reason the retry is worth more here than on the local path: the fields and the transcript
    # arrive in one answer, so a transcript the guard rejects takes correctly-read fields with it.
    config.GEMINI_MODE, config.GEMINI_RETRY_READS = "one_call", 2
    answers = [(LOOPED, bill(120)), (TRANSCRIPT, bill(120))]
    G.read_page = lambda img, **kw: calls.append("read") or answers[min(len(calls) - 1, len(answers) - 1)]
    calls.clear()
    response, _ = pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
    check("read twice", len(calls), 2)
    check("and the page is not lost", len(response["billCandidates"]), 1)

    print("\nretry-02  a page that loops every time is still reported bill-free, after the retries")
    answers = [(LOOPED, bill(120))]
    calls.clear()
    response, _ = pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
    check("one read plus two retries", len(calls), 3)
    check("no bills invented from a broken transcript", response["billCandidates"], [])

    print("\nretry-03  the retry is a knob, and 0 restores the single read")
    config.GEMINI_RETRY_READS = 0
    calls.clear()
    pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
    check("read once", len(calls), 1)

    print("\nretry-04  only a loop is worth asking again -- a blank page is not")
    config.GEMINI_RETRY_READS = 2
    answers = [("", bill(120))]
    calls.clear()
    response, _ = pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
    check("not re-read", len(calls), 1)
    check("still bill-free", response["billCandidates"], [])

    G.read_page = lambda img, **kw: calls.append(("gemini.read_page", kw.get("category"))) or (TRANSCRIPT, bill(120))

    print("\nerror-01  the API's refusals become this server's two kinds of failure")
    config.GEMINI_MODE = "two_step"
    for status, retryable, kind, code in ((400, False, pipeline.Terminal, "READER_FAILED"),
                                          (429, True, pipeline.Retryable, "MODEL_BUSY"),
                                          (503, True, pipeline.Retryable, "READER_FAILED")):
        def refuse(img, **kw):
            raise G.GeminiError(status, "refused", retryable)
        G.transcribe = refuse
        try:
            pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
            check(f"{status}", "no error", kind.__name__)
        except (pipeline.Terminal, pipeline.Retryable) as exc:
            check(f"{status} -> {kind.__name__} {code}", (type(exc).__name__, exc.code), (kind.__name__, code))

    print("\nerror-02  unconfigured is terminal before anything is sent")
    config.GEMINI_API_KEY = ""
    calls.clear()
    G.transcribe = lambda img, **kw: calls.append("sent") or TRANSCRIPT
    try:
        pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="gemini")
        check("refused", "no error", "READER_NOT_CONFIGURED")
    except pipeline.Terminal as exc:
        check("refused", exc.code, "READER_NOT_CONFIGURED")
    check("and nothing left the machine", calls, [])
finally:
    (pipeline.load_pages, pipeline.ocr_page, pipeline.s2.extract, pipeline.s2.validate,
     G.transcribe, G.extract, G.read_page,
     config.GEMINI_API_KEY, config.GEMINI_DATA_POLICY, config.GEMINI_MODE,
     config.GEMINI_RETRY_READS) = originals

# ------------------------------------------------------------------ Gemini's own response format
print("\nreply-01  thought parts are left out; an answer that stopped early is not used")


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body, self.reason_phrase = status, body, "x"

    def json(self):
        return self._body


saved_post = G.httpx.post
sent = {}
try:
    def post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, body=json)
        return FakeResponse(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": "thinking...", "thought": True}, {"text": '{"billCandidates": []}'}]}}]})
    G.httpx.post = post
    check("text without the thought", G.generate([{"text": "x"}], "k", "m"), '{"billCandidates": []}')
    check("key in a header, not the URL", ("k" in sent["url"], sent["headers"]), (False, {"x-goog-api-key": "k"}))

    G.httpx.post = lambda *a, **kw: FakeResponse(200, {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]})
    try:
        G.generate([{"text": "x"}], "k", "m")
        check("truncated answer refused", "accepted", "GeminiError")
    except G.GeminiError as exc:
        check("truncated answer refused, worth a retry", exc.retryable, True)

    G.httpx.post = lambda *a, **kw: FakeResponse(400, {"error": {"message": "API key not valid"}})
    try:
        G.generate([{"text": "x"}], "k", "m")
        check("400", "accepted", "GeminiError")
    except G.GeminiError as exc:
        check("400 is not retried, and says why", (exc.retryable, exc.message), (False, "API key not valid"))
finally:
    G.httpx.post = saved_post

print("\nschema-01  `pattern` is taken out for Gemini, everything else kept")
schema = G._without_patterns({"anyOf": [{"type": "string", "pattern": "^[0-9]{4}$"}, {"type": "null"}]})
check("pattern gone", schema, {"anyOf": [{"type": "string"}, {"type": "null"}]})

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
