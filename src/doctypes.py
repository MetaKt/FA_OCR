"""What each page *is*, in the contract's `evidence[].role` vocabulary.

`regions` says which pages belong to a bill. `evidence` says what each of those pages proves,
and the webapp's finance rules are written against it -- "a bill with no receipt must have a
transfer slip" cannot be evaluated at all while every list is empty.

Read from the transcript rather than from the extracted `documentType` field, for the reason that
holds everywhere else in this pipeline: the heading is printed in fixed wording that survives OCR,
while the field is a model output that is null more often than it is wrong.

**A page may hold more than one role, and all of them are kept.** Thai receipts are routinely
headed ใบเสร็จรับเงิน/ใบกำกับภาษี, one paper serving as receipt and tax invoice at once, because
under Thai law it genuinely is both. 15 of the 58 real pages in the corpus carry both headings --
26%, so this is the ordinary case rather than a corner. Confirmed with the webapp team on
2026-09-02: emit every role detected, two entries rather than a choice between them.

Nothing is guessed. A heading we do not recognise produces no entry rather than `other`, because
"we looked and it is something else" and "we did not know" are different claims and only the
second is true.
"""
import re

import certlink
import regions as R
import stage2_extract as s2

# Printed heading -> the role it establishes. Several headings map to `receipt`: a toll ticket
# and a wage form are both receipts for money paid, whatever the paper calls itself.
HEADING_ROLES = (
    ("ใบเสร็จรับเงิน", "receipt"),
    ("ใบรับเงิน", "receipt"),
    ("ใบรับค่าผ่านทางพิเศษ", "receipt"),
    # กรมทางหลวง's motorway coupon, the other half of the toll family. Measured on
    # `DT10-C…_p206.pdf`: the heading is printed over **three lines** --
    #
    #     ใบรับค่าธรรมเนียม
    #     ผ่านทางหลวงพิเศษ
    #     ระหว่างเมือง
    #
    # -- so the whole phrase never appears contiguously in a transcript and matching it would
    # never fire. The first line alone is what is printed on one line, and a document headed
    # "receipt for a fee" is a receipt whatever the fee was for.
    #
    # The bill's extracted `documentType` *does* read as one joined phrase, which is precisely
    # why this module reads the transcript instead: that field is a model output.
    #
    # Live consequence, 2026-10-07: these coupons carried no role, so the webapp's R-SLIP-001 --
    # which fires only when a bill has neither receipt nor tax invoice -- demanded a transfer slip
    # for them, while the EXAT coupons on the same trip passed.
    ("ใบรับค่าธรรมเนียม", "receipt"),
    ("ใบกำกับภาษี", "tax_invoice"),
    ("บิลเงินสด", "cash_bill"),
)

# `CASH SALE` is the English of บิลเงินสด, and on its own it is a real heading -- three corpus
# pages are Chinese-Thai shop forms headed only `CASH SALE 現兑單`, with no Thai heading at all.
#
# But it is also printed inside the combined title block of ordinary receipts, which list every
# type the pre-printed form can serve as. A live page came back headed
#
#     ใบเสร็จรับเงิน / ใบกำกับภาษี OFFICIAL RECEIPT / TAX INVOICE CASH SALE
#
# and was tagged all three roles. That document is a receipt and a tax invoice; the words CASH
# SALE belong to the form's list of its own possible headings, and the cash in it is the payment
# method, ticked further down as `☑ Cash เงินสด`.
#
# So the English heading counts only when nothing else on the page claims to be a receipt or a
# tax invoice. No corpus page has CASH SALE beside a Thai receipt heading, so this costs nothing
# that currently works and removes the one wrong role that was observed.
ENGLISH_CASH_HEADINGS = ("CASH SALE", "CASH SALES")
_OUTRANKS_ENGLISH_CASH = ("ใบเสร็จรับเงิน", "ใบกำกับภาษี")

# Headings deliberately left unmapped, so that a page carrying one gets no evidence entry:
#
#   ใบส่งของ      a delivery note. Proof that goods arrived, not that money was paid.
#   ใบแจ้งหนี้     a billing note. It requests payment; it does not evidence one.
#
# Both would have to be `other`, and `other` asserts we classified the page. We did not.

# `เลขที่ใบกำกับภาษี` is a receipt citing the invoice number it settles -- the words appear, the
# document is something else. Seven of the twenty-one pages mentioning ใบกำกับภาษี are this form,
# so ignoring the distinction would mislabel a third of them. Removed before matching rather than
# matched around, because the label turns up mid-sentence as often as at a line start.
_LABEL_FORMS = re.compile(r"(?:เลขที่|เลขที|อ้างอิง|ตาม|หมายเลข)\s*ใบกำกับ(?:ภาษี)?")

# English headings (FA, 2026-12-03): a hotel's "RECEIPT / TAX INVOICE" page had no Thai heading, so it got
# no role and was asked for a transfer slip, as บิลเงินสด was the day before. Narrow on purpose, measured on
# the 47 stored transcripts (1 page gains, the right one): RECEIPT counts only as a heading -- OFFICIAL
# RECEIPT, RECEIPT / TAX INVOICE, or alone on its line -- never "Receipt Running No" (a toll ticket's
# label) or "Sales Receipt" inside a caption. TAX INVOICE counts unless a number or date follows it, the
# English of เลขที่ใบกำกับภาษี above ("TAX INVOICE NO. 17967").
ENGLISH_RECEIPT = re.compile(
    r"\bOFFICIAL\s+RECEIPT\b|\bRECEIPT\s*/\s*TAX\s+INVOICE\b|\bTAX\s+INVOICE\s*/\s*RECEIPT\b|^[\W_]*RECEIPT[\W_]*$",
    re.IGNORECASE | re.MULTILINE)
ENGLISH_TAX_INVOICE = re.compile(r"\bTAX\s+INVOICE\b(?!\s*(?:NO\b|NO\.|#|NUMBER|DATE|:?\s*\d))", re.IGNORECASE)


def roles_for_page(transcript):
    """Every role the page's own headings establish, in a stable order. Possibly empty."""
    if not transcript:
        return []
    text = _LABEL_FORMS.sub(" ", transcript)
    roles = []
    for heading, role in HEADING_ROLES:
        if heading in text and role not in roles:
            roles.append(role)
    english = []
    if ENGLISH_RECEIPT.search(text) and "receipt" not in roles:
        english.append("receipt")
    if ENGLISH_TAX_INVOICE.search(text) and "tax_invoice" not in roles:
        english.append("tax_invoice")
    roles += english
    if ("cash_bill" not in roles
            and any(h in text for h in ENGLISH_CASH_HEADINGS)
            and not any(h in text for h in _OUTRANKS_ENGLISH_CASH)
            and not english):
        roles.append("cash_bill")
    return roles


# The 50 ทวิ withholding certificate. Agreed with the webapp team on 2026-09-02 to become the
# ninth role, but the enum lives in their contract: emitting a value their validator does not
# know fails `enum` and voids the whole chunk, which is far worse than an untagged page. So it is
# gated on their own file -- drop in the new schema and it starts appearing, no code change and
# no restart. Same mechanism as `relatedDocumentNumber`.
CERTIFICATE_ROLE = "withholding_certificate"


def apply_document_types(candidates, transcripts, page_field="chunkPageIndex"):
    """Tag every page of every bill with the roles its headings establish.

    Runs last among the evidence steps, after `regions.attach_regions` has settled which pages
    each bill owns -- a role is a statement about a page, so the page has to belong somewhere
    first. `add_evidence` is idempotent, so pages already tagged `transfer_slip` or `id_document`
    by the modules that recognised them keep those entries and simply gain any heading roles too.
    """
    tagged = 0
    for candidate in candidates or []:
        for region in candidate.get("regions") or []:
            page = region.get(page_field)
            text = transcripts.get(page)
            roles = roles_for_page(text)
            if certlink.is_certificate(text) and CERTIFICATE_ROLE in s2.declared_roles():
                roles = roles + [CERTIFICATE_ROLE]
            for role in roles:
                R.add_evidence(candidate, role, page, page_field)
                tagged += 1
    return tagged


# --- สำเนา: a page that says it is a copy (finance meeting 2026-10, A4) --------------------------
#
# Input VAT may only be credited against the *original* tax invoice. The webapp already refuses the
# credit when `documentType` itself says สำเนา, but that field is a model output and the stamp is
# often a separate mark the model leaves out of it. So the printed word is read here, and a bill on
# a page that carries it is put in front of a person -- confidence is capped, never raised.
#
# Owner, 2026-11-12: a copy needs its original, so a page that prints the mark IN ITS HEADING now also
# writes "(สำเนา)" into documentType, which the webapp's `R-COPY-001` and the VAT credit read. That is a
# value rewrite, and the word alone cannot say *which* document on a page it stamps -- so it is bounded
# three ways: only the heading zone counts (a body line such as "copy paper" or a cc list does not),
# more phrases are excluded, and any page of the bill printing ต้นฉบับ/original makes it ambiguous.
# A marked page outside the heading, or an ambiguous bill, is capped exactly as before and not tagged.
#
# Phrases removed before looking, each measured on the corpus (94 transcripts, 2026-10-31): every
# one of them uses the word for something other than "this paper is a copy". ID-card pages carry
# สำเนาบัตรประชาชน and the certification สำเนาถูกต้อง; a toll ticket prints กรุณาทำสำเนา...
COPY_NOT_A_STAMP = re.compile(
    r"สำเนา\s*บัตร|รับรอง\s*สำเนา|สำเนา\s*ถูกต้อง|ทำ\s*สำเนา|สำเนา\s*ทะเบียน|สำเนา\s*เพื่อ"
    # Found by the 2026-11-12 review: a photocopy-service receipt, a cc line, an attachment note, a
    # card-machine slip's own copy label and stationery -- none of them says "this paper is a copy".
    r"|ถ่าย\s*สำเนา|สำเนา\s*(?:ถึง|ส่ง|หนังสือ|สัญญา|ใบอนุญาต)|แนบ\s*สำเนา"
    r"|copy\s*paper|(?:customer|merchant|bank)\s*copy", re.IGNORECASE)
COPY_MARKS = re.compile(r"สำเนา|\bcopy\b|\bduplicate\b", re.IGNORECASE)
# Under the webapp's `< 0.5` review cut, as docdate, personlink and tolls do.
COPY_CONFIDENCE = 0.45
# The fields whose meaning changes on a copy: what the paper is, and the VAT it would credit.
COPY_FIELDS = ("documentType", "vat")
# Owner, 2026-11-12: a copy needs its original, and the webapp's `R-COPY-001` reads the bill's documentType
# to know it is a copy -- so a marked page now also writes "(สำเนา)" into it. The caution above is real,
# so it is bounded: a page that prints ต้นฉบับ as well (a form with both boxes) cannot be told from a
# true copy, so it stays capped and untagged. A person can always edit the field.
COPY_ALSO_ORIGINAL = re.compile(r"ต้นฉบับ|\boriginal\b", re.IGNORECASE)
COPY_TAG = "(สำเนา)"
# Where a document says what it is. A mark further down the page is a body line, not a stamp.
COPY_HEADING_CHARS = 600


def copy_in_heading(transcript):
    """True when the copy mark is in the first COPY_HEADING_CHARS of the page, where the type is stated."""
    return copy_marked((transcript or "")[:COPY_HEADING_CHARS])


def copy_marked(transcript):
    """True when the page prints a copy mark that is not one of the known other uses of the word."""
    if not transcript:
        return False
    return bool(COPY_MARKS.search(COPY_NOT_A_STAMP.sub(" ", transcript)))


def apply_copy_marks(candidates, transcripts, page_field="chunkPageIndex"):
    """Cap documentType (and VAT, when there is any) on every bill that owns a copy-marked page.

    Runs after `regions.attach_regions`, for the same reason `apply_document_types` does: the mark is
    a statement about a page, so which bill owns the page has to be settled first. A documentType
    that already says สำเนา is left alone -- the webapp acts on it, and there is nothing to warn about.
    Returns one row per bill flagged, for the log; no document content in it (R18).
    """
    flagged = []
    for candidate in candidates or []:
        pages = [r.get(page_field) for r in candidate.get("regions") or []]
        marked = [p for p in pages if copy_marked(transcripts.get(p))]
        if not marked:
            continue
        doc_type = (candidate.get("documentType") or {}).get("value") or ""
        if COPY_MARKS.search(doc_type):
            continue
        capped = []
        for name in COPY_FIELDS:
            field = candidate.get(name)
            if not isinstance(field, dict):
                continue
            if name == "vat" and not (isinstance(field.get("value"), (int, float)) and field["value"] > 0):
                continue
            field["confidence"] = min(field.get("confidence") or 0.0, COPY_CONFIDENCE)
            capped.append(name)
        # Any page of the bill printing "original" -- the original and its copy can share one upload.
        ambiguous = any(COPY_ALSO_ORIGINAL.search(transcripts.get(p) or "") for p in pages)
        headed = any(copy_in_heading(transcripts.get(p)) for p in marked)
        tagged = False
        field = candidate.get("documentType")
        if headed and not ambiguous and isinstance(field, dict):
            field["value"] = f"{doc_type.strip()} {COPY_TAG}".strip()
            tagged = True
        flagged.append({"candidateIndex": candidate.get("candidateIndex"), "pages": marked, "capped": capped, "tagged": tagged})
    return flagged
