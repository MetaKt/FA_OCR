"""Fixtures for src/doctypes.py -- what each page is, in the contract's evidence vocabulary.

The measurement that shaped this module: of 58 real pages, 15 carry both ใบเสร็จรับเงิน and
ใบกำกับภาษี. That is 26%, so a page holding two roles is the ordinary case for Thai receipts, not
a corner. The webapp team confirmed on 2026-09-02 that every detected role is kept.

The other measurement: 7 of the 21 pages mentioning ใบกำกับภาษี only cite it, as
`เลขที่ใบกำกับภาษี`, the number of an invoice the receipt settles. Treating those as tax invoices
would mislabel a third of them.

    ../.venv/Scripts/python.exe eval/test_doctypes.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]

import doctypes as D
import regions as R

passed = failed = 0
ROLES = ("receipt", "tax_invoice", "cash_bill", "id_document", "transfer_slip",
         "exchange_rate_evidence", "approval_document", "other")


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<56} got {got!r}" + ("" if ok else f"  want {want!r}"))


print("map-01  one heading, one role")
check("ใบเสร็จรับเงิน", D.roles_for_page("ใบเสร็จรับเงิน เลขที่ 5"), ["receipt"])
check("ใบกำกับภาษี", D.roles_for_page("ใบกำกับภาษี/RECEIPT"), ["tax_invoice"])
check("บิลเงินสด", D.roles_for_page("บิลเงินสด ร้านค้า"), ["cash_bill"])
check("CASH SALE", D.roles_for_page("CASH SALE No. 8"), ["cash_bill"])
check("ใบรับเงิน (the wage form)", D.roles_for_page("# ใบรับเงิน"), ["receipt"])
check("ใบรับค่าผ่านทางพิเศษ (a toll ticket)",
      D.roles_for_page("การทางพิเศษแห่งประเทศไทย ใบรับค่าผ่านทางพิเศษ"), ["receipt"])
# The other half of the toll family, and the one that was missing. Measured on `DT10-C…_p206.pdf`:
# the heading is printed over three lines, so only the first line is ever contiguous in a
# transcript -- matching the whole phrase would never fire. Live consequence before this: the
# webapp demanded a transfer slip for these coupons and not for the EXAT ones on the same trip.
check("ใบรับค่าธรรมเนียม (กรมทางหลวง's motorway coupon), wrapped as it is printed",
      D.roles_for_page("กองทางหลวงพิเศษ\nระหว่างเมือง\n"
                       "ใบรับค่าธรรมเนียม\nผ่านทางหลวงพิเศษ\nระหว่างเมือง\nราคา 30 บาท"), ["receipt"])
# What the old rule would have had to match, and why it never could: the full phrase is not
# contiguous anywhere on the page.
check("the joined phrase is never what a transcript carries",
      "ใบรับค่าธรรมเนียมผ่านทางหลวงพิเศษระหว่างเมือง"
      in "ใบรับค่าธรรมเนียม\nผ่านทางหลวงพิเศษ\nระหว่างเมือง", False)
# A page that only cites one is not one, the same way เลขที่ใบกำกับภาษี is handled.
check("the two toll headings do not double-tag a page carrying both",
      D.roles_for_page("ใบรับค่าผ่านทางพิเศษ ใบรับค่าธรรมเนียม"), ["receipt"])

print("\nmap-02  a page headed both is both -- 26% of the corpus")
# Under Thai law one paper genuinely serves as receipt and tax invoice at once. Forcing a choice
# would throw away something the page states.
check("ใบเสร็จรับเงิน/ใบกำกับภาษี",
      D.roles_for_page("ใบเสร็จรับเงิน/ใบกำกับภาษี"), ["receipt", "tax_invoice"])
check("order is stable regardless of how they appear",
      D.roles_for_page("ใบกำกับภาษี ... ใบเสร็จรับเงิน"), ["receipt", "tax_invoice"])
check("and a role is never repeated",
      D.roles_for_page("บิลเงินสด CASH SALE บิลเงินสด"), ["cash_bill"])

print("\ncash-01  CASH SALE is a heading on its own, but not inside a receipt's title block")
# Found on the live endpoint, not in the fixtures. The first line below is verbatim from page 3
# of the 5-page file: the form lists every type it can serve as, and the cash in it is the
# payment method, ticked lower down as `☑ Cash เงินสด`. It is a receipt and a tax invoice.
combined = ("ใบเสร็จรับเงิน / ใบกำกับภาษี OFFICIAL RECEIPT / TAX INVOICE CASH SALE\n"
            "☑ Cash เงินสด 1,712 บาท (โอน)")
check("not also a cash bill", D.roles_for_page(combined), ["receipt", "tax_invoice"])
# Three corpus pages are Chinese-Thai shop forms headed only this way, with no Thai heading.
check("but CASH SALE alone still is one", D.roles_for_page("CASH SALE 現兑單"), ["cash_bill"])
check("and the Thai heading always wins, combined or not",
      D.roles_for_page("บิลเงินสด/ใบกำกับภาษี เลขที่ 2586"), ["tax_invoice", "cash_bill"])

print("\nlabel-01  citing an invoice number is not being an invoice")
# 7 of 21 real pages mentioning ใบกำกับภาษี are this. It is a receipt that settles an invoice.
check("เลขที่ใบกำกับภาษี alone", D.roles_for_page("เลขที่ใบกำกับภาษี IV-6801"), [])
check("on a receipt, only the receipt role survives",
      D.roles_for_page("ใบเสร็จรับเงิน เลขที่ใบกำกับภาษี IV-6801"), ["receipt"])
for prefix in ("เลขที่", "อ้างอิง", "ตาม", "หมายเลข"):
    check(f"{prefix}ใบกำกับภาษี", D.roles_for_page(f"{prefix}ใบกำกับภาษี 001"), [])
check("but a real heading beside a citation still counts",
      D.roles_for_page("ใบกำกับภาษี\nเลขที่ใบกำกับภาษี IV-1"), ["tax_invoice"])

print("\nblank-01  an unrecognised page gets no entry, never `other`")
# "We looked and it is something else" and "we did not know" are different claims.
check("empty", D.roles_for_page(""), [])
check("None", D.roles_for_page(None), [])
check("a delivery note is deliberately unmapped", D.roles_for_page("ใบส่งของ"), [])
check("so is a billing note", D.roles_for_page("ใบแจ้งหนี้"), [])
check("a withholding certificate has no role among the eight",
      D.roles_for_page("หนังสือรับรองการหักภาษี ณ ที่จ่าย 50 ทวิ"), [])
check("and an ID card is personlink's job, not this one",
      D.roles_for_page("บัตรประจำตัวประชาชน วันออกบัตร"), [])

print("\napply-01  every page a bill owns is tagged from its own transcript")
c = {"chunkPageIndex": 0, "regions": [R.whole_page(0), R.whole_page(1)]}
D.apply_document_types([c], {0: "ใบเสร็จรับเงิน/ใบกำกับภาษี", 1: "บิลเงินสด"})
check("roles follow the page they were found on",
      [(e["role"], e["regions"][0]["chunkPageIndex"]) for e in c["evidence"]],
      [("receipt", 0), ("tax_invoice", 0), ("cash_bill", 1)])

print("\napply-02  entries set by the other modules survive and are not duplicated")
# personlink and slips run earlier and tag pages they recognised. A second opinion about the
# same page must add to that, never replace it.
c = {"chunkPageIndex": 0, "regions": [R.whole_page(0), R.whole_page(1)]}
R.add_evidence(c, "transfer_slip", 1)
D.apply_document_types([c], {0: "ใบเสร็จรับเงิน", 1: "บิลเงินสด"})
D.apply_document_types([c], {0: "ใบเสร็จรับเงิน", 1: "บิลเงินสด"})     # a second pass
check("slip entry kept, headings added, nothing doubled",
      [(e["role"], e["regions"][0]["chunkPageIndex"]) for e in c["evidence"]],
      [("transfer_slip", 1), ("receipt", 0), ("cash_bill", 1)])

print("\napply-03  a page with no transcript, and a bill with no regions, are both safe")
c = {"chunkPageIndex": 0, "regions": [R.whole_page(0)]}
check("no transcript for that page", D.apply_document_types([c], {}), 0)
check("no evidence invented", c.get("evidence"), None)
check("no regions key at all", D.apply_document_types([{"chunkPageIndex": 0}], {0: "บิลเงินสด"}), 0)
check("empty inputs", (D.apply_document_types([], {}), D.apply_document_types(None, {})), (0, 0))

print("\ncontract-01  every role emitted is one the schema declares")
seen = set()
for text in ("ใบเสร็จรับเงิน/ใบกำกับภาษี", "บิลเงินสด", "CASH SALE", "ใบรับเงิน",
             "ใบรับค่าผ่านทางพิเศษ", "ใบรับค่าธรรมเนียม"):
    seen.update(D.roles_for_page(text))
check("roles used", sorted(seen), ["cash_bill", "receipt", "tax_invoice"])
check("all declared by the contract", seen <= set(ROLES), True)

print("\ncert-01  the ninth role is detected now, emitted only once their schema declares it")
# The webapp team agreed to add `withholding_certificate` on 2026-09-02, but the enum lives in
# their contract. Emitting a value their validator does not know fails `enum` and voids the whole
# chunk -- far worse than an untagged page. So it waits for their file, the way
# relatedDocumentNumber does.
import json
import tempfile

import certlink
import stage2_extract as s2

CERT = ("หนังสือรับรองการหักภาษี ณ ที่จ่าย ตามมาตรา 50 ทวิ "
        "ผู้มีหน้าที่หักภาษี ณ ที่จ่าย ผู้ถูกหักภาษี ณ ที่จ่าย")
check("the page is recognised as a certificate", certlink.is_certificate(CERT), True)
check("their file does not declare the role yet",
      D.CERTIFICATE_ROLE in s2.declared_roles(), False)

c = {"chunkPageIndex": 0, "regions": [R.whole_page(0)]}
D.apply_document_types([c], {0: CERT})
check("so nothing is emitted -- not even an empty list", c.get("evidence"), None)

schema = json.loads(s2.CONTRACT_SCHEMA.read_text(encoding="utf-8"))
role = schema["properties"]["billCandidates"]["items"]["properties"]["evidence"]["items"]
role["properties"]["role"]["enum"].append(D.CERTIFICATE_ROLE)
patched = Path(tempfile.gettempdir()) / "v7-with-cert-role.schema.json"
patched.write_text(json.dumps(schema), encoding="utf-8")
original, s2.CONTRACT_SCHEMA = s2.CONTRACT_SCHEMA, patched
try:
    check("once declared, it is available", D.CERTIFICATE_ROLE in s2.declared_roles(), True)
    c = {"chunkPageIndex": 0, "regions": [R.whole_page(0)]}
    D.apply_document_types([c], {0: CERT})
    check("and the certificate page is tagged",
          [e["role"] for e in c["evidence"]], [D.CERTIFICATE_ROLE])
finally:
    s2.CONTRACT_SCHEMA = original
    patched.unlink(missing_ok=True)
check("the cache follows the file back", D.CERTIFICATE_ROLE in s2.declared_roles(), False)

print("\ncorpus-01  the real pages, if they are present")
corpus = [p for d in ("transcripts", "spanpages", "degenerate")
          for p in (HERE / d).glob("*.txt")]
if not corpus:
    print("  SKIP  eval/transcripts*/ absent (gitignored: real personal data).")
else:
    tagged = [D.roles_for_page(p.read_text(encoding="utf-8")) for p in corpus]
    both = sum(1 for r in tagged if r == ["receipt", "tax_invoice"])
    check("most pages get a role", sum(1 for r in tagged if r) >= len(corpus) * 0.8, True)
    check("the double-role case is common, not a corner", both >= 10, True)
    check("no role outside the contract's eight",
          all(role in ROLES for r in tagged for role in r), True)

print("\ncopy-01  สำเนา -- a page that says it is a copy (finance meeting 2026-10, A4)")
check("a stamped สำเนา is a copy mark", D.copy_marked("ใบกำกับภาษี\n(สำเนา)\nเลขที่ 5"), True)
check("TAX INVOICE COPY is one too", D.copy_marked("TAX INVOICE COPY"), True)
check("a form printing ต้นฉบับ/สำเนา is not sure, so it is flagged", D.copy_marked("ต้นฉบับ / สำเนา ใบส่งของ"), True)
check("an ID card's สำเนาบัตรประชาชน is not", D.copy_marked("สำเนาบัตรประชาชน ขอรับรองสำเนาถูกต้อง"), False)
check("a toll ticket's กรุณาทำสำเนา is not", D.copy_marked("กรุณาทำสำเนาเพื่อนำไปใช้ในธุรกรรมต่อไป"), False)
check("Copyright is not", D.copy_marked("Copyright 2026 ร้านค้า"), False)
check("an original is not", D.copy_marked("ใบเสร็จรับเงิน/ใบกำกับภาษี ต้นฉบับ"), False)
check("no transcript, no mark", D.copy_marked(None), False)


def copy_bill(doc_type, vat, page=0):
    return {"candidateIndex": 0, "regions": [R.whole_page(page)],
            "documentType": {"value": doc_type, "confidence": 0.9},
            "vat": {"value": vat, "confidence": 0.95}}


b1 = copy_bill("ใบกำกับภาษี", 70.0)
rows = D.apply_copy_marks([b1], {0: "ใบกำกับภาษี (สำเนา)"})
check("documentType and VAT are capped under review",
      (b1["documentType"]["confidence"], b1["vat"]["confidence"]), (0.45, 0.45))
check("documentType says it is a copy, VAT is untouched", (b1["documentType"]["value"], b1["vat"]["value"]), ("ใบกำกับภาษี (สำเนา)", 70.0))
check("the log names the page, not the content",
      rows, [{"candidateIndex": 0, "pages": [0], "capped": ["documentType", "vat"], "tagged": True}])
b2 = copy_bill("บิลเงินสด", None)
D.apply_copy_marks([b2], {0: "สำเนา"})
check("no VAT, so only documentType is capped",
      (b2["documentType"]["confidence"], b2["vat"]["confidence"]), (0.45, 0.95))
b3 = copy_bill("สำเนาใบกำกับภาษี", 70.0)
check("a documentType already saying สำเนา needs no warning",
      D.apply_copy_marks([b3], {0: "สำเนาใบกำกับภาษี"}), [])
b4 = copy_bill("ใบกำกับภาษี", 70.0)
D.apply_copy_marks([b4], {0: "ใบกำกับภาษี ต้นฉบับ"})
check("an original page is untouched", b4["documentType"]["confidence"], 0.9)
b4b = copy_bill("ใบกำกับภาษี", 70.0)
rows = D.apply_copy_marks([b4b], {0: "ต้นฉบับ / สำเนา ใบกำกับภาษี"})
check("a form printing both is capped but not called a copy",
      (b4b["documentType"]["confidence"], b4b["documentType"]["value"], rows[0]["tagged"]), (0.45, "ใบกำกับภาษี", False))
b4c = copy_bill(None, None)
D.apply_copy_marks([b4c], {0: "สำเนา"})
check("an unread documentType becomes just the tag", b4c["documentType"]["value"], "(สำเนา)")
# The 2026-11-12 review: wording that is not a stamp, and a mark that is not in the heading.
for name, text in [("a card-machine slip's own label", "ใบกำกับภาษี\nCUSTOMER COPY"),
                   ("stationery", "ใบกำกับภาษี\nA4 copy paper 1 รีม"),
                   ("a photocopy-service receipt", "ใบเสร็จรับเงิน\nค่าถ่ายสำเนาเอกสาร 20 บาท"),
                   ("a cc line", "บันทึกข้อความ\nสำเนาถึง ฝ่ายบัญชี"),
                   ("an attachment note", "ใบเสร็จรับเงิน\nแนบสำเนาใบกำกับภาษี 1 ฉบับ")]:
    bx = copy_bill("ใบเสร็จรับเงิน", 70.0)
    rows = D.apply_copy_marks([bx], {0: text})
    check(f"{name} is not a copy", (rows, bx["documentType"]["value"], bx["documentType"]["confidence"]),
          ([], "ใบเสร็จรับเงิน", 0.9))
bh = copy_bill("ใบเสร็จรับเงิน", 70.0)
rows = D.apply_copy_marks([bh], {0: "ใบเสร็จรับเงิน\n" + "รายการสินค้า " * 80 + "\nสำเนา"})
check("a mark far below the heading is capped but not tagged",
      (bh["documentType"]["confidence"], bh["documentType"]["value"], rows[0]["tagged"]), (0.45, "ใบเสร็จรับเงิน", False))
bo = {"candidateIndex": 0, "regions": [R.whole_page(0), R.whole_page(1)],
      "documentType": {"value": "ใบกำกับภาษี", "confidence": 0.9}, "vat": {"value": 70.0, "confidence": 0.95}}
rows = D.apply_copy_marks([bo], {0: "ใบกำกับภาษี สำเนา", 1: "ใบกำกับภาษี ต้นฉบับ"})
check("the original on another page of the same bill makes it ambiguous",
      (bo["documentType"]["value"], rows[0]["tagged"]), ("ใบกำกับภาษี", False))
b5 = copy_bill("ใบกำกับภาษี", 70.0)
b5["documentType"]["confidence"] = 0.3
D.apply_copy_marks([b5], {0: "สำเนา"})
check("confidence is only ever lowered", b5["documentType"]["confidence"], 0.3)
check("a bill with no regions is safe", D.apply_copy_marks([{"candidateIndex": 1}], {0: "สำเนา"}), [])

# English headings (FA, 2026-12-03): a hotel receipt headed only in English had no role at all.
check("RECEIPT / TAX INVOICE", D.roles_for_page("One Budget Hotel\nRECEIPT / TAX INVOICE\nTAX INVOICE NO. 17967 (ORIGINAL)"), ["receipt", "tax_invoice"])
check("OFFICIAL RECEIPT alone", D.roles_for_page("ABC Co., Ltd.\nOFFICIAL RECEIPT\nNo. 55"), ["receipt"])
check("RECEIPT on its own line", D.roles_for_page("Shop\n**RECEIPT**\nTotal 100"), ["receipt"])
check("a tax invoice number is not a heading", D.roles_for_page("Payment for TAX INVOICE NO. 4455"), [])
check("a toll ticket's running number is not a heading", D.roles_for_page("Receipt Running No : 123"), [])
check("Sales Receipt in a caption is not a heading", D.roles_for_page("(Invoice/Shipment/Sales Receipt)"), [])
check("English receipt outranks CASH SALE", D.roles_for_page("OFFICIAL RECEIPT / TAX INVOICE CASH SALE"), ["receipt", "tax_invoice"])
check("CASH SALE alone is still a cash bill", D.roles_for_page("CASH SALE 現兑單"), ["cash_bill"])

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
