"""Fixtures for stage2_extract.clean_document_number -- a number kept only where a label introduces it.

The table cases are the shape Gemini transcribed a receipt header into on 2026-10-05, when the right
number was thrown away on 11 of 34 golden pages because a cell boundary sat between label and value.

    ../.venv/Scripts/python.exe eval/test_docnumber.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]

import stage2_extract as s2

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<60} got {got!r}" + ("" if ok else f"  want {want!r}"))


clean = s2.clean_document_number

print("\nlabel-01  a label right before the number, as before")
check("เลขที่ INV-1", clean("INV-1", "ใบเสร็จ เลขที่ INV-1 วันที่"), "INV-1")
check("No. 0042", clean("0042", "Receipt No. 0042"), "0042")

print("\nlabel-02  the label in the cell before -- HTML and Markdown tables")
check("<td>เลขที่</td><td>", clean("INV2026070030", "<tr>\n  <td>เลขที่</td>\n  <td>INV2026070030</td>"), "INV2026070030")
check("<td>เลขที่ใบกำกับ</td><td>", clean("Vส69070101", "<td>เลขที่ใบกำกับ</td>\n    <td>Vส69070101</td>"), "Vส69070101")
check("| เลขที่ | value |", clean("2586", "| เลขที่ | 2586 |"), "2586")
check("bold **เลขที่เอกสาร :**", clean("IV6905479", "**เลขที่เอกสาร :** IV6905479"), "IV6905479")
check("เลขที่ใบเสร็จรับเงิน", clean("R-77", "เลขที่ใบเสร็จรับเงิน R-77"), "R-77")
check("numero sign №", clean("2546", "**Receipt/Tax Invoice**\n\n№ 2546"), "2546")

print("\nlabel-03  what the label check exists to reject still goes")
check("a postcode with no label", clean("10230", "กรุงเทพมหานคร 10230 โทร 02-1234567"), None)
check("a postcode in its own cell", clean("10230", "<td>กรุงเทพฯ</td><td>10230</td>"), None)
check("the book number, not the bill number", clean("08", "<td>เล่มที่ BOOK NO.</td><td>08</td>"), None)
check("a label with no digit at all", clean("BOOK NO.", "เล่มที่ BOOK NO."), None)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
