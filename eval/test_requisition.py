"""Reading a ใบเบิก for เปิดชุดเคลียร์: OpenThai text -> qwen, with Gemini behind it (2026-11-26).

Plumbing only, no network: OpenThai's multipart call, the qwen lease, the calendar fix, and the order
of the fallback -- company first, Gemini when it fails or finds nothing.

    ../.venv/Scripts/python.exe eval/test_requisition.py
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent / "serving")]

from PIL import Image

import app
import company_reader as C
import config
import gemini_reader as G
import pipeline
import requisition_reader as R

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<62} got {got!r}" + ("" if ok else f"  want {want!r}"))


ANSWER = {
    "advanceNo": None, "requesterName": "นายสรรพสิทธิ์ ทดสอบ", "requesterEmployeeId": "01E4803",
    "businessUnit": "PMCS", "requestedAmount": 4500, "purpose": "project", "projectCode": "P05536",
    "projectTitle": "โครงการก่อสร้างอาคารทดสอบ", "dateFrom": "2569-11-01", "dateTo": "2026-11-30", "travelPurpose": "ค่าใช้จ่ายโครงการ",
    "approvers": {"projectDirector": None, "projectManager": "นายทดสอบ อนุมัติ", "dceo": None, "cfo": None},
}


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.reason_phrase = status, body, "OK"

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


IMG = Image.new("RGB", (40, 40), "white")

print("\nnorm-01  a Buddhist-era date is brought back, a bad one is null, text is trimmed")
got = R.normalise(json.loads(json.dumps(ANSWER)))
check("dateFrom 2569 -> 2026", got["dateFrom"], "2026-11-01")
check("dateTo kept", got["dateTo"], "2026-11-30")
check("amount", got["requestedAmount"], 4500.0)
check("projectManager", got["approvers"]["projectManager"], "นายทดสอบ อนุมัติ")
check("travelPurpose", got["travelPurpose"], "ค่าใช้จ่ายโครงการ")
bad = dict(ANSWER, dateFrom="1 พ.ย. 69", requestedAmount=-5)
check("unparsed date is null", R.normalise(bad)["dateFrom"], None)
check("negative amount is null", R.normalise(bad)["requestedAmount"], None)

# สังกัด BU: the printed labels never come through (FA, 2026-12-02).
bu = lambda value: R.normalise(dict(ANSWER, businessUnit=value))["businessUnit"]
check("plain BU kept", bu("PMCS"), "PMCS")
check("BG + UNIT labels, same value once", bu("BG GFE AG/AM/PL/UNIT GFE"), "GFE")
check("label glued to the value", bu("BG GFEAG/AM/PL/UNIT"), "GFE")
check("two different values", bu("สังกัด BG GFE AG/AM/PL/UNIT PL2"), "GFE / PL2")
check("labels only is null", bu("สังกัด BG ___ AG/AM/PL/UNIT ___"), None)
check("BU label dropped", bu("BU: WRE"), "WRE")
check("a value containing BG letters kept", bu("BGTEAM"), "BGTEAM")
try:
    R.normalise(dict(ANSWER, extra="x"))
    check("extra key refused", False, True)
except Exception as exc:
    check("extra key refused", type(exc).__name__, "ValidationError")

print("\nnorm-02  a reading that found nothing is not useful")
empty = R.normalise(dict(ANSWER, requesterName=None, requestedAmount=None, projectCode=None, projectTitle=None))
check("empty not useful", R.useful(empty), False)
check("filled useful", R.useful(got), True)

print("\ncompany-01  OpenThai gets a PNG as multipart 'file', then qwen answers through the lease")
calls = []
script = []
real_post = R.httpx.post
real_c_post = C.httpx.post


def fake_post(url, **kw):
    calls.append((url, kw))
    item = script.pop(0)
    if isinstance(item, Exception):
        raise item
    return item


R.httpx.post = fake_post
C.httpx.post = fake_post
S = C.Settings(ctl_url="http://ctl:8095", host="gpu", stage1_lease="t", stage1_model="t",
               stage2_lease="qwen-lease", stage2_model="qwen-model")
try:
    script[:] = [
        FakeResponse(200, {"text": "ใบเบิกเงินทดรองจ่าย ข้าพเจ้า นายสรรพสิทธิ์ ... ขอเบิกเงินจำนวน 4500 บาท", "lines": []}),
        FakeResponse(200, {"lease": "L1", "port": 9002, "model": "qwen-model"}),
        FakeResponse(200, {"choices": [{"message": {"content": "```json\n" + json.dumps(ANSWER, ensure_ascii=False) + "\n```"},
                                        "finish_reason": "stop"}]}),
        FakeResponse(200, {}),                      # release
    ]
    fields = R.read_company([IMG], S, "http://ocr:8010/", time.perf_counter() + 60)
    check("OpenThai url", calls[0][0], "http://ocr:8010/ocr")
    check("OpenThai sends a PNG", calls[0][1]["files"]["file"][2], "image/png")
    check("qwen lease acquired", calls[1][0], "http://ctl:8095/models/qwen-lease/acquire")
    check("qwen asked for the requisition schema",
          calls[2][1]["json"]["response_format"]["json_schema"]["name"], "advance_requisition")
    check("lease released", calls[3][0], "http://ctl:8095/models/qwen-model/release")
    check("fields read", fields["projectCode"], "P05536")

    print("\ncompany-02  OpenThai down is a RequisitionError, not a crash")
    calls.clear()
    script[:] = [R.httpx.ConnectError("down")]
    try:
        R.read_company([IMG], S, "http://ocr:8010", time.perf_counter() + 60)
        check("raised", False, True)
    except R.RequisitionError as exc:
        check("raised", exc.message.startswith("OpenThai unreachable"), True)
finally:
    R.httpx.post = real_post
    C.httpx.post = real_c_post

print("\nroute-01  company first; Gemini when the company fails or reads nothing")
originals = (pipeline.load_pages, R.read_company, R.read_gemini, config.company_unready,
             config.gemini_unready, config.company_settings, config.OPENTHAI_URL)
try:
    pipeline.load_pages = lambda body, dim: [(1, IMG), (2, IMG)]
    config.company_unready = lambda: None
    config.gemini_unready = lambda: None
    config.company_settings = lambda: S
    config.OPENTHAI_URL = "http://ocr:8010"
    good = R.normalise(json.loads(json.dumps(ANSWER)))

    R.read_company = lambda *a, **k: good
    R.read_gemini = lambda *a, **k: (_ for _ in ()).throw(AssertionError("gemini must not be called"))
    check("company answers", app._read_requisition(b"%PDF")[1], "company")

    R.read_company = lambda *a, **k: (_ for _ in ()).throw(R.RequisitionError("qwen 503: busy"))
    R.read_gemini = lambda *a, **k: good
    fields, reader, why = app._read_requisition(b"%PDF")
    check("company fails -> gemini", reader, "gemini")
    check("the reason is kept, without content", why, "company: qwen 503: busy")

    R.read_company = lambda *a, **k: empty
    check("company reads nothing -> gemini", app._read_requisition(b"%PDF")[1], "gemini")

    config.OPENTHAI_URL = ""
    check("no OpenThai url -> gemini", app._read_requisition(b"%PDF")[1], "gemini")

    config.gemini_unready = lambda: "GEMINI_API_KEY is not set"
    try:
        app._read_requisition(b"%PDF")
        check("neither ready is terminal", False, True)
    except pipeline.Terminal as exc:
        check("neither ready is terminal", exc.code, "READER_NOT_CONFIGURED")
finally:
    (pipeline.load_pages, R.read_company, R.read_gemini, config.company_unready,
     config.gemini_unready, config.company_settings, config.OPENTHAI_URL) = originals

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
