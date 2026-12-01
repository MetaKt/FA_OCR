"""One receipt read twice is one bill (2026-11-26).

Measured in the webapp's own database that day: on one set the company reader returned the same
receipt from the same page as two candidates -- same amount, same date, same everything -- and both
became bills, so the set cleared the money twice. Nothing downstream caught it: `merge` joins
continuations across a page break, not two copies on one page, and the webapp's duplicate check only
asks a person afterwards.

The rule is deliberately narrow, because two genuine bills on one page do exist (several coupons on a
sheet, a cash bill stapled to a receipt): a later candidate is dropped only when it shares a page with
an earlier one AND agrees with it on every field that identifies a bill -- the money, the date, the
document and book numbers, and the seller (not the line items, since 2026-12-01). A seller name is required, so two blank
readings are never folded into one. Anything that differs keeps both.

Runs after `tolls`, which already sums and de-duplicates a toll sheet by its printed numbers, and
before `attach_orphans`, so the dropped candidate's pages are rebuilt on the one kept.
"""
import json
import re

import regions as R

PAGE_FIELD = "chunkPageIndex"

# Every field that says which bill this is. Two candidates equal on all of them are the same paper.
# Line items are NOT among them (2026-12-01): they are the noisiest thing read, and P06498 page 17 came
# back as two bills equal on every figure, the date, the seller and its tax id, differing only in one
# line's unit price (41.49 vs 47.49) -- the same fuel receipt, cleared twice. Two real bills on one page
# that agree on all the money, the date, both numbers and the seller are not a case worth keeping apart.
IDENTITY = ("originalTotal", "clearingAmount", "amountBeforeVat", "vat", "withholdingTax", "discount",
            "documentDate", "originalDocumentNumber", "documentBookNumber", "sellerTaxId", "sellerName",
            "currency")


def _value(candidate, field):
    wrapped = candidate.get(field)
    return wrapped.get("value") if isinstance(wrapped, dict) and "value" in wrapped else wrapped


def _norm(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return f"{float(value):.2f}"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return re.sub(r"\s+", "", str(value)).lower() or None


def _key(candidate):
    return tuple(_norm(_value(candidate, field)) for field in IDENTITY)


def apply(candidates, page_field=PAGE_FIELD):
    """Drop later candidates that repeat an earlier one on a shared page. Returns (kept, report)."""
    kept, report = [], []
    for candidate in candidates:
        key = _key(candidate)
        pages = set(R.page_span(candidate, page_field))
        twin = None
        if _norm(_value(candidate, "sellerName")) is not None:
            twin = next((k for k in kept if _key(k) == key and pages & set(R.page_span(k, page_field))), None)
        if twin is None:
            kept.append(candidate)
            continue
        for page in sorted(pages - set(R.page_span(twin, page_field))):
            R.widen(twin, page, page_field)
        report.append({"pages": sorted(pages), "keptPage": twin.get(page_field)})
    return kept, report
