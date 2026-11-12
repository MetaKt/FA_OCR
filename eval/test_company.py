"""Fixtures for the company AI server as a reader -- IT's lease protocol, then a chat call.

Assertions are about plumbing: the lease is taken, used and *always* released, a busy server is
"ask again" and not an outage, stage 1 sends what the local reader sends, stage 2 survives what a
chat model wraps around JSON, and the pipeline reaches this reader and still runs every guard on its
answer. No network: every HTTP call is replaced.

    ../.venv/Scripts/python.exe eval/test_company.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent / "serving")]

import app
import company_reader as C
import config
import pipeline
import stage2_extract as s2

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<62} got {got!r}" + ("" if ok else f"  want {want!r}"))


class FakeResponse:
    def __init__(self, status=200, body=None, reason="OK"):
        self.status_code, self._body, self.reason_phrase = status, body, reason

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def chat(content, finish="stop"):
    return FakeResponse(200, {"choices": [{"message": {"content": content}, "finish_reason": finish}]})


S = C.Settings(ctl_url="http://ctl:8095", host="gpu", stage1_lease="typhoon-ocr3b",
               stage1_model="scb10x/typhoon-ocr1.5-3b", stage2_lease="qwen-lease",
               stage2_model="qwen-model", stage2_extra={"chat_template_kwargs": {"enable_thinking": False}})
LEASE = {"model": "typhoon-ocr3b", "port": 9001, "lease": "L1"}

calls = []
script = []        # responses handed out in order; an Exception instance is raised instead


def fake_post(url, **kw):
    calls.append((url, kw))
    item = script.pop(0)
    if isinstance(item, Exception):
        raise item
    return item


import time
import httpx

UNTIL = lambda: time.perf_counter() + 300

real_post = C.httpx.post
real_to_base64, real_unready = C.to_base64, config.company_unready
C.httpx.post = fake_post
C.to_base64 = lambda img: "QUJD"
try:
    print("\nlease-01  acquire -> call -> release, in that order, on the port the lease names")
    calls.clear()
    script[:] = [FakeResponse(200, LEASE), chat("<table>x</table>"), FakeResponse(200, {})]
    text = C.transcribe("img", S, seed=7, until=UNTIL())
    check("text comes back", text, "<table>x</table>")
    check("three calls", [u for u, _ in calls],
          ["http://ctl:8095/models/typhoon-ocr3b/acquire", "http://gpu:9001/v1/chat/completions",
           "http://ctl:8095/models/typhoon-ocr3b/release"])
    check("release names the lease", calls[2][1]["params"], {"lease": "L1"})
    check("acquire sends the ttl and lets the server wait", calls[0][1]["params"], {"ttl": 600, "wait": 120})

    print("\nstage1-01  the request is what the local reader sends: Typhoon's prompt, PNG, our sampling")
    body = calls[1][1]["json"]
    check("model", body["model"], "scb10x/typhoon-ocr1.5-3b")
    check("greedy", (body["temperature"], body["seed"], body["top_p"]), (0, 7, 0.6))
    check("repeat penalty is ours, not IT's 1.1", body["repeat_penalty"], 1.25)
    check("and under vLLM's name too", body["repetition_penalty"], 1.25)
    parts = body["messages"][0]["content"]
    check("image is a PNG data URL", parts[1]["image_url"]["url"], "data:image/png;base64,QUJD")
    check("prompt is Typhoon's", "Extract all text from the image" in parts[0]["text"], True)

    print("\nlease-02  the lease is released even when the model call fails")
    calls.clear()
    script[:] = [FakeResponse(200, LEASE), FakeResponse(500, {"detail": "boom"}), FakeResponse(200, {})]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.status, exc.retryable)
    check("a 500 is retryable", got, (500, True))
    check("and release still ran", calls[-1][0].endswith("/release"), True)

    print("\nlease-03  a lease that never comes is 'busy, ask again', not an outage")
    script[:] = [httpx.ReadTimeout("slow")]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.status, exc.retryable)
    check("429, retryable", got, (429, True))

    print("\nlease-04  what the server will refuse again is not retried")
    script[:] = [FakeResponse(404, {"detail": "unknown model"})]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.status, exc.retryable, exc.message)
    check("404 is terminal and says why", got, (404, False, "unknown model"))
    script[:] = [FakeResponse(200, {"nope": 1})]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.status, exc.retryable)
    check("a lease reply with no port is a server fault", got, (502, True))

    print("\nstage2-01  JSON survives a reasoning block and a fence; the schema is asked for")
    reduced = {"billCandidates": []}
    real_schema = s2.reduced_schema
    s2.reduced_schema = lambda: {"type": "object", "properties": {"billCandidates": {"type": "array"}},
                                 "required": ["billCandidates"]}
    calls.clear()
    wrapped = "<think>hmm</think>\n```json\n" + json.dumps(reduced) + "\n```"
    script[:] = [FakeResponse(200, {**LEASE, "model": "qwen-lease"}), chat(wrapped), FakeResponse(200, {})]
    got = C.extract("text", S, category="5211100", until=UNTIL())
    check("parsed", got, reduced)
    body = calls[1][1]["json"]
    check("stage-2 model", body["model"], "qwen-model")
    check("acquired the stage-2 lease", calls[0][0], "http://ctl:8095/models/qwen-lease/acquire")
    check("schema requested", body["response_format"]["type"], "json_schema")
    check("extra merged in", body["chat_template_kwargs"], {"enable_thinking": False})
    check("system prompt is ours", body["messages"][0]["role"], "system")

    print("\nstage2-02  a bad answer is asked for once more on the same lease, then fails retryable")
    calls.clear()
    script[:] = [FakeResponse(200, LEASE), chat("not json"), chat(json.dumps(reduced)), FakeResponse(200, {})]
    check("second answer taken", C.extract("t", S, until=UNTIL()), reduced)
    check("one lease for both tries", sum(u.endswith("/acquire") for u, _ in calls), 1)
    check("seed moved", [c[1]["json"]["seed"] for c in calls if "chat" in c[0]], [42, 43])
    script[:] = [FakeResponse(200, LEASE), chat('{"x": 1}'), chat("{}"), FakeResponse(200, {})]
    try:
        C.extract("t", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.message, exc.retryable)
    check("schema mismatch twice", got, ("answer did not match the schema", True))
    script[:] = [FakeResponse(200, LEASE), chat("{", finish="length"), chat("{", finish="length"),
                 FakeResponse(200, {})]
    try:
        C.extract("t", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = exc.message
    check("a truncated answer is not assembled", got, "answer stopped: length")
    s2.reduced_schema = real_schema

    print("\nreview-01  the findings of the Opus review, each as the failure it described")
    # A port that is not a number would turn into a different host in the URL.
    for bad in ("80@evil.example", 0, 70000, None):
        script[:] = [FakeResponse(200, {**LEASE, "port": bad})]
        try:
            C.transcribe("img", S, until=UNTIL())
            got = None
        except C.CompanyError as exc:
            got = exc.status
        check(f"port {bad!r} refused, nothing sent anywhere", got, 502)
    # A 200 with a body that is not JSON used to escape as a 500 and release nothing.
    script[:] = [FakeResponse(200, None)]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = (exc.status, exc.retryable)
    check("non-JSON lease reply is a retryable server fault", got, (502, True))
    # No model in the lease reply: release falls back to the lease name instead of failing.
    calls.clear()
    script[:] = [FakeResponse(200, {"port": 9001, "lease": "L2"}), chat("x"), FakeResponse(200, {})]
    C.transcribe("img", S, until=UNTIL())
    check("release uses the lease name when the reply has no model", calls[2][0],
          "http://ctl:8095/models/typhoon-ocr3b/release")
    # The model's own error text can quote the document; it must not travel.
    script[:] = [FakeResponse(200, LEASE), FakeResponse(400, {"error": "bad input: 1234567890123"}, "Bad Request"),
                 FakeResponse(200, {})]
    try:
        C.transcribe("img", S, until=UNTIL())
        got = None
    except C.CompanyError as exc:
        got = exc.message
    check("chat error text is not echoed", got, "Bad Request")
    # Out of time before the call is a timeout (the pipeline reports a deadline breach), not a fault.
    script[:] = [FakeResponse(200, LEASE)]
    try:
        C.transcribe("img", S, until=time.perf_counter() - 1)
        got = None
    except httpx.TimeoutException:
        got = "timeout"
    check("expired deadline", (got, len(script)), ("timeout", 1))
    script[:] = []

    # The answer is checked against the schema that was SENT. The contract schema is checked on the
    # assembled result later; failing a whole page here on a date written as 24/07/2569 is worse.
    real_schema = s2.reduced_schema
    s2.reduced_schema = lambda: {"type": "object", "required": ["d"],
                                 "properties": {"d": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}$"}}}
    script[:] = [FakeResponse(200, LEASE), chat('{"d": "24/07/2569"}'), FakeResponse(200, {})]
    check("a pattern the request did not carry is not enforced here", C.extract("t", S, until=UNTIL()),
          {"d": "24/07/2569"})
    s2.reduced_schema = lambda: {"type": "object", "required": ["x"], "properties": {"x": {"type": "integer"}}}
    # JSON survives a lone closing think tag and a sentence of prose.
    for wrapped in ('</think>\n{"x": 1}', 'Here you go:\n```json\n{"x": 1}\n```\nDone.'):
        script[:] = [FakeResponse(200, LEASE), chat(wrapped), FakeResponse(200, {})]
        check("tolerated wrapper", C.extract("t", S, until=UNTIL()), {"x": 1})
    # extra cannot replace what the reader decides; the chat model name comes from the lease.
    calls.clear()
    script[:] = [FakeResponse(200, {**LEASE, "model": "from-lease"}), chat('{"x": 1}'), FakeResponse(200, {})]
    C.extract("t", C.Settings(**{**S.__dict__, "stage2_model": "", "stage2_extra": {"model": "evil", "messages": []}}),
              until=UNTIL())
    body = calls[1][1]["json"]
    check("model from the lease reply, extra cannot override it", body["model"], "from-lease")
    check("messages not overridable", len(body["messages"]), 2)
    # A second attempt is warmer, and is skipped when there is no time for it.
    calls.clear()
    script[:] = [FakeResponse(200, LEASE), chat("no"), chat('{"x": 1}'), FakeResponse(200, {})]
    C.extract("t", S, until=UNTIL())
    check("temperatures 0 then 0.3", [c[1]["json"]["temperature"] for c in calls if "chat" in c[0]], [0, 0.3])
    calls.clear()
    script[:] = [FakeResponse(200, LEASE), chat("no"), FakeResponse(200, {})]
    try:
        C.extract("t", S, until=time.perf_counter() + 5)
    except C.CompanyError:
        pass
    check("no second attempt when under 30 s are left", sum("chat" in c[0] for c in calls), 1)
    s2.reduced_schema = real_schema

    print("\nconfig-02  a lease-service URL pasted with a path is cut back to its origin, as IT's script does")
    saved_ctl = config.COMPANY_CTL_URL
    try:
        config.COMPANY_CTL_URL = "http://192.168.3.181:8095/models/x"
        check("path dropped", config.company_settings().ctl_url, "http://192.168.3.181:8095")
        config.COMPANY_CTL_URL = "http://192.168.3.181:8095"
        check("plain origin kept", config.company_settings().ctl_url, "http://192.168.3.181:8095")
    finally:
        config.COMPANY_CTL_URL = saved_ctl

    print("\nconfig-01  the AI server is refused only when something it needs is empty")
    saved = (config.COMPANY_STAGE2_LEASE, config.COMPANY_STAGE2_MODEL, config.COMPANY_STAGE2_EXTRA)
    try:
        check("IT's own names are the defaults", config.company_unready(), None)
        config.COMPANY_STAGE2_LEASE = ""
        check("no stage-2 lease", bool(config.company_unready()), True)
        config.COMPANY_STAGE2_LEASE = "q"
        check("named", config.company_unready(), None)
        config.COMPANY_STAGE2_EXTRA = "[1]"
        check("extra must be an object", bool(config.company_unready()), True)
        config.COMPANY_STAGE2_EXTRA = "{"
        check("extra must be JSON", bool(config.company_unready()), True)
    finally:
        config.COMPANY_STAGE2_LEASE, config.COMPANY_STAGE2_MODEL, config.COMPANY_STAGE2_EXTRA = saved

    print("\nheader-01  x-reader: company is accepted")
    check("company", app._reader(type("R", (), {"headers": {"x-reader": "company"}})()), "company")
    check("it has its own slot pool", "company" in app._slots, True)

    print("\nroute-01  the pipeline reaches this reader for both stages, the category and seed passed on")
    TRANSCRIPT = "<table><tr><td>บิลเงินสด</td><td>รวม 120.00</td></tr></table> " * 4
    order = []
    originals = (pipeline.load_pages, pipeline.s2.validate, C.transcribe, C.extract,
                 config.company_unready, config.company_settings)
    pipeline.load_pages = lambda body, dim: [(1, "img")]
    pipeline.s2.validate = lambda response: (True, None)
    C.transcribe = lambda img, **kw: order.append("stage1") or TRANSCRIPT
    C.extract = lambda text, **kw: order.append(("stage2", kw["category"], kw["seed"])) or {
        "billCandidates": [{"documentType": {"value": "บิลเงินสด", "confidence": 0.9},
                            "originalTotal": {"value": 120, "confidence": 0.9}}]}
    config.company_unready = lambda: None
    config.company_settings = lambda: S
    try:
        response, _, _ = pipeline.run_validated(b"%PDF-x", pipeline.Deadline(600), None, "5211100", "company")
        check("stage 1 then stage 2", order, ["stage1", ("stage2", "5211100", 42)])
        check("the guards ran on it: doctypes tagged the page",
              [e["role"] for e in response["billCandidates"][0]["evidence"]], ["cash_bill"])

        print("\nroute-02  a looped transcript is re-read at another size, as on the local reader")
        looped = ("ใบรับค่าธรรมเนียม\n" + "".join(f"<td>{m} 1 2 3 4 5 6 7</td>\n"
                                                for m in ("JANUARY", "FEBRUARY", "MARCH", "APRIL")) * 12)
        reads = [looped, TRANSCRIPT]
        order.clear()
        C.transcribe = lambda img, **kw: order.append(img) or reads[min(len(order) - 1, 1)]
        pipeline.load_pages = lambda body, dim: [(1, f"img{dim}")]
        pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="company")
        check("first at 1500, then 1300", [o for o in order if isinstance(o, str)], ["img1500", "img1300"])

        print("\nroute-03  not configured is terminal for the request, and says so")
        config.company_unready = lambda: "COMPANY_STAGE2_LEASE and COMPANY_STAGE2_MODEL are not set"
        try:
            pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="company")
            got = None
        except pipeline.Terminal as exc:
            got = exc.code
        check("READER_NOT_CONFIGURED", got, "READER_NOT_CONFIGURED")

        print("\nroute-04  a busy server is MODEL_BUSY and retryable; a refusal it repeats is terminal")
        config.company_unready = lambda: None
        for status, retryable, want in ((429, True, "MODEL_BUSY"), (503, True, "READER_FAILED"),
                                        (404, False, "READER_FAILED")):
            C.transcribe = lambda img, **kw: (_ for _ in ()).throw(C.CompanyError(status, "x", retryable))
            try:
                pipeline.run(b"%PDF-x", pipeline.Deadline(600), reader="company")
                got = None
            except (pipeline.Retryable, pipeline.Terminal) as exc:
                got = (type(exc).__name__, exc.code)
            check(f"{status}", got, ("Retryable" if retryable else "Terminal", want))
    finally:
        (pipeline.load_pages, pipeline.s2.validate, C.transcribe, C.extract,
         config.company_unready, config.company_settings) = originals
finally:
    C.httpx.post = real_post
    C.to_base64 = real_to_base64

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
