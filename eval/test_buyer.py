"""The buyer is the set's own company, not always TEAM (finance meeting 2026-10, A2).

CPU-only: no model, no server. Run with  .venv/Scripts/python.exe eval/test_buyer.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import stage2_extract as s2  # noqa: E402

ATT = {"name": "บริษัท เอทีที คอนซัลแตนท์ จำกัด",
       "address": "เลขที่ 151 ถนนนวลจันทร์ แขวงนวลจันทร์ เขตบึงกุ่ม กรุงเทพมหานคร 10230",
       "taxId": "0105533048510"}

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL", name)


def as_buyer(buyer, fn):
    token = s2.REQUEST_BUYER.set(buyer)
    try:
        return fn()
    finally:
        s2.REQUEST_BUYER.reset(token)


def filled(transcript):
    full = {f"buyer{p}": {"value": None, "confidence": 0.0} for p in s2.PARTY_PARTS}
    return s2.apply_buyer_identity(full, transcript)


# No header: TEAM, exactly as before.
check("default-01 identity is TEAM's constant", s2.buyer_identity() is s2.BUYER_IDENTITY)
check("default-02 prompt untouched", s2.category_prompt(None) == s2.PROMPT)
check("default-03 TEAM page fills TEAM", filled("ลูกค้า บริษัท ทีม คอนซัลติ้ง")["buyerTaxId"]["value"] == s2.BUYER_TAX_ID)
check("default-04 TEAM name carries no trailing head office, which has its own field", filled("ลูกค้า บริษัท ทีม คอนซัลติ้ง")["buyerName"]["value"].endswith("(มหาชน)") and filled("ลูกค้า บริษัท ทีม คอนซัลติ้ง")["buyerBranch"]["value"] == "สำนักงานใหญ่")

# ATT's set.
check("att-01 identity is ATT", as_buyer(ATT, s2.buyer_identity)["TaxId"] == ATT["taxId"])
check("att-02 branch is never assumed", as_buyer(ATT, s2.buyer_identity)["Branch"] is None)
check("att-03 named by tax id", as_buyer(ATT, lambda: s2.buyer_is_named("เลขประจำตัวผู้เสียภาษี 0 1055 33048 51 0")))
check("att-04 named by name", as_buyer(ATT, lambda: s2.buyer_is_named("นามลูกค้า บจก. เอทีที คอนซัลแตนท์")))
check("att-05 address alone is not ATT", not as_buyer(ATT, lambda: s2.buyer_is_named("151 ถนนนวลจันทร์ เขตบึงกุ่ม")))
check("att-06 a TEAM bill is not ATT's", not as_buyer(ATT, lambda: s2.buyer_is_named("บริษัท ทีม คอนซัลติ้ง 0107561000030")))
att_page = as_buyer(ATT, lambda: filled("ลูกค้า บริษัท เอทีที คอนซัลแตนท์ จำกัด"))
check("att-07 fills ATT's name", att_page["buyerName"]["value"] == ATT["name"])
check("att-08 leaves branch blank", att_page["buyerBranch"]["value"] is None and att_page["buyerBranch"]["confidence"] == 0.0)
check("att-09 page naming nobody stays blank", as_buyer(ATT, lambda: filled("ใบรับค่าผ่านทาง"))["buyerName"]["value"] is None)
prompt = as_buyer(ATT, lambda: s2.category_prompt(None))
check("att-10 prompt names ATT", ATT["taxId"] in prompt and prompt.startswith(s2.PROMPT.rstrip()))
check("att-11 the variable does not leak", s2.REQUEST_BUYER.get() is None)

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
