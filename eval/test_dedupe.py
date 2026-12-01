"""One receipt read twice from one page is one bill; two genuine bills on a page stay two (2026-11-26).

    ../.venv/Scripts/python.exe eval/test_dedupe.py
"""
import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]

import dedupe

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<62} got {got!r}" + ("" if ok else f"  want {want!r}"))


def bill(page, **fields):
    base = {"chunkPageIndex": page, "sellerName": {"value": "ร้านทดสอบ", "confidence": 0.9},
            "clearingAmount": {"value": 170.1, "confidence": 0.9}, "originalTotal": {"value": 170.1, "confidence": 0.9},
            "documentDate": {"value": "2026-10-20", "confidence": 0.9},
            "originalDocumentNumber": {"value": None, "confidence": 0.0}, "lineItems": [{"description": "อาหาร", "amount": 170.1}]}
    for key, value in fields.items():
        base[key] = {"value": value, "confidence": 0.9} if key != "lineItems" else value
    return base


print("\ndup-01  the same receipt twice on one page is folded into one")
kept, report = dedupe.apply([bill(17), bill(17)])
check("one kept", len(kept), 1)
check("reported", report, [{"pages": [17], "keptPage": 17}])

print("\ndup-02  anything that differs keeps both")
for name, other in (("amount", bill(17, clearingAmount=170.0)), ("number", bill(17, originalDocumentNumber="A2")),
                    ("date", bill(17, documentDate="2026-10-21")), ("seller", bill(17, sellerName="ร้านอื่น")),
                    ("another page", bill(18))):
    check(name, len(dedupe.apply([bill(17), other])[0]), 2)

print("\ndup-05  line items misread on one copy do not keep a second bill (P06498 p17, 2026-12-01)")
misread = bill(17, lineItems=[{"description": "อาหาร", "amount": 172.13, "unitPrice": 47.49}])
check("one kept", len(dedupe.apply([bill(17), misread])[0]), 1)

print("\ndup-03  two blank readings are never folded (no seller name)")
blank = bill(17, sellerName=None)
check("both kept", len(dedupe.apply([blank, copy.deepcopy(blank)])[0]), 2)

print("\ndup-04  a repeat spanning a further page hands that page to the one kept")
long = bill(17)
long["_pages"] = [17, 18]
kept, _ = dedupe.apply([bill(17), long])
check("pages widened", kept[0].get("_pages"), [17, 18])

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
