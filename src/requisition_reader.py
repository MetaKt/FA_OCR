"""Reads a ใบเบิกเงินทดรองจ่าย so เปิดชุดเคลียร์ can fill its boxes (FA, 2026-11-26).

    company   OpenThai 2.1 OCR (IT's server, plain text, printed documents) -> qwen picks the fields
    gemini    the page images straight to Gemini, the same prompt and schema -- the fallback

Only filling a form, never deciding anything: every value lands in an editable box a person checks
before the set is opened, so there are no guards here beyond the schema and a calendar fix. A value
the model cannot read is null and the box stays blank.

OpenThai is called directly, not through modelctl (IT's script: "เรียก service ตรง ไม่ผ่าน modelctl"):
POST {url}/ocr, multipart field "file" -> {"text": ..., "lines": [...]}. It cannot read handwriting,
which is why a reading that finds nothing useful is a failure that sends the page to Gemini.

Never logs or raises with document content (R18): errors carry a status and a short reason only.
"""
import io
import json
import re
import time

import httpx
import jsonschema

import company_reader as C
import gemini_reader as G

_TEXT = {"type": ["string", "null"]}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["advanceNo", "requesterName", "requesterEmployeeId", "businessUnit", "requestedAmount",
                 "purpose", "projectCode", "projectTitle", "dateFrom", "dateTo", "travelPurpose", "approvers"],
    "properties": {
        "advanceNo": _TEXT,
        "requesterName": _TEXT,
        "requesterEmployeeId": _TEXT,
        "businessUnit": _TEXT,
        "requestedAmount": {"type": ["number", "null"]},
        "purpose": {"type": ["string", "null"], "enum": ["project", "admin", None]},
        "projectCode": _TEXT,
        "projectTitle": _TEXT,
        "dateFrom": _TEXT,
        "dateTo": _TEXT,
        "travelPurpose": _TEXT,
        "approvers": {
            "type": "object",
            "additionalProperties": False,
            "required": ["projectDirector", "projectManager", "dceo", "cfo"],
            "properties": {"projectDirector": _TEXT, "projectManager": _TEXT, "dceo": _TEXT, "cfo": _TEXT},
        },
    },
}

PROMPT = """You read one ใบเบิกเงินทดรองจ่าย (advance requisition) of a Thai engineering company and return the header facts as JSON.
The input is either the page images or the OCR text of them (pages separated by ===== page N =====). OCR text may be imperfect; never invent.

Rules:
1. Report what the form says. Never compute or guess. A blank, unreadable or handwritten-and-illegible entry is null.
2. Dates in YYYY-MM-DD, Gregorian. The form writes Buddhist years: subtract 543. A two-digit year 69 means 2569, i.e. 2026. Thai month names: ม.ค.=01 ก.พ.=02 มี.ค.=03 เม.ย.=04 พ.ค.=05 มิ.ย.=06 ก.ค.=07 ส.ค.=08 ก.ย.=09 ต.ค.=10 พ.ย.=11 ธ.ค.=12.
3. Amounts are plain numbers, no commas.
4. Names: copy the person's name as printed, keep a title such as นาย / นาง / นางสาว / คุณ / ดร. if printed. Never return a role label as a name.

Where each field is:
- advanceNo: after "ADVANCE No." or "ADV.No." near the top. Often blank -> null.
- requesterName, requesterEmployeeId, businessUnit: line 1 "ข้าพเจ้า ____ รหัสพนักงาน ____ สังกัด BG ____ AG/AM/PL/UNIT ____".
  businessUnit is only what is written in those blanks, never the printed labels (สังกัด, BU, BG, AG/AM/PL/UNIT). If both blanks hold the same value, give it once.
- requestedAmount: "ขอเบิกเงินจำนวน ____ บาท".
- purpose: "project" when block 1.1 ทดรองจ่ายโครงการ is filled in, "admin" when block 1.2 (ADMIN) is. Else null.
- projectCode, projectTitle: "โครงการเลขที่ ____ ชื่อ ____" in block 1.1. The code looks like P05536. projectTitle is the name written after ชื่อ, exactly as written.
- dateFrom, dateTo: "วันที่ไป ____ วันที่กลับ ____".
- travelPurpose: the text after "วัตถุประสงค์ในการเดินทาง" (or "วัตถุประสงค์"), exactly as written.
- approvers: the names printed in brackets under the signature lines near the bottom, by role.
  - projectDirector: the person labelled PD or ผู้อำนวยการโครงการ (even when PD is also the ผู้เบิก).
  - projectManager: the person labelled MDBU, MD BU or ผู้จัดการโครงการ. On the plain printed form, the
    ผู้อนุมัติ signing beside the ผู้เบิก, when no role is printed for them, is the projectManager.
  - dceo: the person labelled DCEO.
  - cfo: the person labelled CFO.
  A role that does not appear on the form is null. Do not put the requester (ผู้เบิก) in a role unless that role label is printed beside them.

Do not read bank account numbers or telephone numbers.
Return JSON that matches the schema exactly."""


class RequisitionError(Exception):
    """A reading failed. `message` never carries document content."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def _date(value):
    """YYYY-MM-DD, with a Buddhist-era year a model forgot to convert brought back; anything else is null."""
    if not isinstance(value, str):
        return None
    match = _DATE.match(value.strip())
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    if year > 2400:
        year -= 543
    if not (1990 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _text(value, limit=300):
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned[:limit] or None


_BU_LABELS = re.compile(r"สังกัด|AG\s*/\s*AM\s*/\s*PL\s*/\s*UNIT|\bB[GU]\b", re.IGNORECASE)


def _business_unit(value):
    """The filled-in BU only, never the form's printed labels.

    The form prints "สังกัด BG ____ AG/AM/PL/UNIT ____", and a reading that copies the line whole gives
    "BG GFE AG/AM/PL/UNIT GFE", which then runs off the ป.3 (FA, 2026-12-02). The labels are cut out
    wherever they sit, even glued to a value ("GFEAG/AM/PL/UNIT"); what is left in each blank is kept,
    once if both blanks say the same, joined with " / " if they differ.
    """
    text = _text(value, 200)
    if not text:
        return None
    parts = []
    for part in _BU_LABELS.split(text):
        part = part.strip(" :-_/.,")
        if part and part not in parts:
            parts.append(part)
    return (" / ".join(parts))[:60] or None


def normalise(data):
    """The answer as the webapp's form takes it: trimmed text, real dates, a non-negative amount."""
    jsonschema.validate(data, SCHEMA)
    amount = data.get("requestedAmount")
    approvers = data.get("approvers") or {}
    return {
        "advanceNo": _text(data.get("advanceNo"), 60),
        "requesterName": _text(data.get("requesterName"), 120),
        "requesterEmployeeId": _text(data.get("requesterEmployeeId"), 40),
        "businessUnit": _business_unit(data.get("businessUnit")),
        "requestedAmount": round(float(amount), 2) if isinstance(amount, (int, float)) and amount >= 0 else None,
        "purpose": data.get("purpose") if data.get("purpose") in ("project", "admin") else None,
        "projectCode": _text(data.get("projectCode"), 40),
        "projectTitle": _text(data.get("projectTitle")),
        "dateFrom": _date(data.get("dateFrom")),
        "dateTo": _date(data.get("dateTo")),
        "travelPurpose": _text(data.get("travelPurpose")),
        "approvers": {key: _text(approvers.get(key), 120) for key in ("projectDirector", "projectManager", "dceo", "cfo")},
    }


def useful(fields):
    """Did the reading find the form at all? OpenThai cannot read handwriting, and a filled-in form
    read as nothing should go to the fallback rather than come back as a page of blanks."""
    return any(fields.get(key) for key in ("requesterName", "requestedAmount", "projectCode", "projectTitle"))


def _png(img):
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


def openthai_text(img, url, until):
    """One page through OpenThai OCR. Plain text, lines in reading order."""
    left = until - time.perf_counter()
    if left <= 5:
        raise RequisitionError("no time left for OpenThai")
    try:
        response = httpx.post(f"{url.rstrip('/')}/ocr", files={"file": ("page.png", _png(img), "image/png")},
                              timeout=left)
    except httpx.HTTPError as exc:
        raise RequisitionError(f"OpenThai unreachable: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        raise RequisitionError(f"OpenThai refused: {response.status_code}")
    try:
        return str(response.json().get("text") or "")
    except ValueError as exc:
        raise RequisitionError("OpenThai reply was not JSON") from exc


def read_company(images, settings, openthai_url, until):
    """OpenThai reads every page into text, then qwen (through IT's lease) picks the fields."""
    text = "\n".join(f"===== page {index + 1} =====\n{openthai_text(img, openthai_url, until)}"
                     for index, img in enumerate(images))
    if not text.strip() or len(text) < 40:
        raise RequisitionError("OpenThai found no text")
    body_schema = G._without_patterns(SCHEMA)
    try:
        with C.lease(settings, settings.stage2_lease, until) as got:
            reply, finish = C._chat(settings, got["port"], {
                **settings.stage2_extra,
                "model": settings.stage2_model or got["model"],
                "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
                "max_tokens": 2048, "temperature": 0, "seed": 42,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "advance_requisition", "strict": True, "schema": body_schema}},
            }, until)
    except C.CompanyError as exc:
        raise RequisitionError(f"qwen {exc.status}: {exc.message}") from exc
    except httpx.HTTPError as exc:
        raise RequisitionError(f"qwen unreachable: {type(exc).__name__}") from exc
    if finish == "length":
        raise RequisitionError("qwen answer stopped: length")
    try:
        return normalise(C._parse(reply))
    except C.CompanyError as exc:
        raise RequisitionError(exc.message) from exc
    except jsonschema.ValidationError as exc:
        raise RequisitionError("qwen answer did not match the schema") from exc


def read_gemini(images, api_key, model, timeout):
    """All pages in one call: the form's fields refer to each other across its two pages."""
    parts = [G._image(img) for img in images] + [{"text": PROMPT}]
    try:
        reply = G.generate(parts, api_key, model, schema=SCHEMA, timeout=timeout)
        return normalise(json.loads(reply))
    except G.GeminiError as exc:
        raise RequisitionError(f"gemini {exc.status}: {exc.message}") from exc
    except httpx.HTTPError as exc:
        raise RequisitionError(f"gemini unreachable: {type(exc).__name__}") from exc
    except (ValueError, jsonschema.ValidationError) as exc:
        raise RequisitionError("gemini answer did not match the schema") from exc
