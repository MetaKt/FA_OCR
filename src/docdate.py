"""documentDate's year, checked against when a clearing set can have been spent.

Measured 2026-10-05 on the golden key: Gemini read the day and the month right and the year wrong on
15 of its 16 date misses -- 2019 to 2024 for bills dated 2026, almost certainly a short พ.ศ. year
(`69`) taken as something else. The local model does it too, less often: 2020-07-17 for 2026-07-17.

A set is spent and cleared within weeks -- policy wants the receipts inside the trip, and
R-PERIOD-001 in the webapp holds them to the set's own dates. So a date more than `WINDOW_DAYS`
before the reference day, or after it, cannot belong to the set being read. When the same day and
month do fall inside the window in the reference year or the one before, that is the date the page
prints, and the year is replaced.

It corrects, and says that it did: confidence is capped at `CORRECTED_CONFIDENCE`, under the review
screen's 0.5 cut, so the field is highlighted for a person to check against the page. Day and month
are always kept. A window of a year holds every day of the year, so a date whose month was misread
too still gets a year inside it -- still wrong, but flagged, and R-PERIOD-001 on the webapp's side
catches a date outside the set's own trip.

The reference day is the day the page is read. That is right for an upload, which follows the
spending by weeks; re-reading a set more than a year later would wrongly move its dates, so the
eval harness passes the golden key's own month instead of today.
"""
from datetime import date, timedelta

WINDOW_DAYS = 366
CORRECTED_CONFIDENCE = 0.45


def corrected(value, reference):
    """The date with its year fixed, or None when it is fine or cannot be fixed this way."""
    try:
        read = date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    earliest = reference - timedelta(days=WINDOW_DAYS)
    if earliest <= read <= reference:
        return None
    for year in (reference.year, reference.year - 1):
        try:
            candidate = read.replace(year=year)
        except ValueError:          # 29 February in a year that has none
            continue
        if earliest <= candidate <= reference:
            return candidate.isoformat()
    return None


def apply(candidates, reference=None):
    """Fix the year in place on every candidate that needs it. Returns what changed, for the log."""
    reference = reference or date.today()
    changed = []
    for candidate in candidates:
        field = candidate.get("documentDate") or {}
        fixed = corrected(field.get("value"), reference)
        if fixed is None:
            continue
        changed.append({"candidateIndex": candidate.get("candidateIndex"),
                        "was": field.get("value"), "now": fixed})
        candidate["documentDate"] = {**field, "value": fixed,
                                     "confidence": min(field.get("confidence") or 0.0,
                                                       CORRECTED_CONFIDENCE)}
    return changed
