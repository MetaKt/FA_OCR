"""Fixtures for src/docdate.py -- a document date whose year cannot belong to the set.

The wrong years below are the ones Gemini 3.8 Flash actually returned on the golden key on
2026-10-05 (day and month right, year 2019-2024), plus the one the local model returned.

    ../.venv/Scripts/python.exe eval/test_docdate.py
"""
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]

import docdate as D

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<56} got {got!r}" + ("" if ok else f"  want {want!r}"))


JULY = date(2026, 7, 31)          # the golden key's month
OCTOBER = date(2026, 10, 5)

print("\nyear-01  a year the set cannot have is replaced, day and month kept")
for wrong, right in (("2024-07-13", "2026-07-13"), ("2019-07-03", "2026-07-03"),
                     ("2022-07-31", "2026-07-31"), ("2020-07-17", "2026-07-17")):
    check(f"{wrong} -> {right}", D.corrected(wrong, JULY), right)

print("\nyear-02  a date already inside the window is left alone")
check("same month", D.corrected("2026-07-01", JULY), None)
check("eleven months earlier", D.corrected("2025-09-01", JULY), None)
check("the reference day itself", D.corrected("2026-07-31", JULY), None)

print("\nyear-03  a date after the reference day is a wrong year too")
check("2029 -> 2026", D.corrected("2029-07-13", JULY), "2026-07-13")

print("\nyear-04  the year before, when this year would be in the future")
check("December read in October", D.corrected("2024-12-20", OCTOBER), "2025-12-20")

print("\nyear-05  a misread month stays misread -- only the year moves, and the field is flagged")
# The local model's 2029-02-13 for a bill dated 2026-07-13. No year can repair February.
check("2029-02-13 in July 2026", D.corrected("2029-02-13", JULY), "2026-02-13")

print("\nyear-06  nothing to read, nothing to change")
check("null", D.corrected(None, JULY), None)
check("not a date", D.corrected("13/07/69", JULY), None)
check("29 February with no leap year in reach", D.corrected("2024-02-29", date(2026, 7, 31)), None)

print("\napply-01  the field is corrected and its confidence capped under the review cut")
c = {"candidateIndex": 0, "documentDate": {"value": "2024-07-10", "confidence": 0.95}}
rows = D.apply([c], JULY)
check("value", c["documentDate"]["value"], "2026-07-10")
check("confidence lowered", c["documentDate"]["confidence"], D.CORRECTED_CONFIDENCE)
check("reported", rows, [{"candidateIndex": 0, "was": "2024-07-10", "now": "2026-07-10"}])

print("\napply-02  confidence is only ever lowered (invariant 7)")
c = {"candidateIndex": 1, "documentDate": {"value": "2024-07-10", "confidence": 0.2}}
D.apply([c], JULY)
check("a low confidence stays low", c["documentDate"]["confidence"], 0.2)

print("\napply-03  a good date and a missing one pass through untouched")
good = {"candidateIndex": 0, "documentDate": {"value": "2026-07-10", "confidence": 0.9}}
none = {"candidateIndex": 1, "documentDate": {"value": None, "confidence": 0.0}}
check("nothing changed", D.apply([good, none], JULY), [])
check("good date kept", good["documentDate"], {"value": "2026-07-10", "confidence": 0.9})

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
