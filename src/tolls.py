"""Sum a stapled set of expressway tickets into one ledger row.

FA staples a trip's toll tickets onto one or more sheets and wants one line in the ledger, the
same way a bill spanning several pages became one row. Agreed with FA for
`5223100 ค่าเดินทาง ในประเทศ`.

Two things make this safe to do deterministically:

  every ticket prints its own running number   so the photocopies can be dropped exactly
  every ticket prints its own amount           so the total is added, never inferred

The photocopies are not incidental. The ticket itself says
`กรุณาทำสำเนาเพื่อนำไปใช้ในธุรกรรมต่อไป` -- please make a copy for your next transaction -- so a
page routinely carries each ticket twice. Page 200 of P06690 holds three ticket images and two
real tickets: `202607131735220214` appears twice, at 25.00 both times. Counting the images gives
70 baht where the page is worth 45. Deduplicating by running number is therefore required, not an
optimisation, and it is the one part of this module that would be worth having even without the
summing.

**Three fields are deliberately left empty on a merged row**, because the tickets disagree and no
single value is honest:

  documentDate            page 200 alone carries tickets dated 13/07 and 20/07. The earliest is
                          used, so the row sorts into the period the trip began.
  amountBeforeVat, vat    page 201 carries one EXAT ticket at `Baht(Vat Included) 80.00` and one
                          กรมทางหลวง ticket at `Baht(Non Vat) 35.00`. There is no subtotal and no
                          tax figure that describes both, so both stay null.
  originalDocumentNumber  each ticket has its own. Picking one would look like a real reference
                          to a document that does not cover the row. Null, with every running
                          number kept in `lineItems[].description`.

These were sent to FA on 2026-08-31 and are still unanswered; each is a single constant here.

**A punch-card coupon sheet prints neither layout**, so until 2026-10-07 it came back as one bill
per coupon -- four rows for one sheet, and the sheet's page printed four times in the evidence PDF.
Those pages are summed from a third source: the reader's **own rows**, which already carry one
coupon each with its printed number, amount and date. See `_tickets_from_candidates`. Everything
such a row states is capped at `UNPARSED_CONFIDENCE`, under the review UI's threshold, because
nothing checked the coupon count against the page.

**Gated on the category**, and which categories those are is written down once, in
data/category_rules.json as `"sumTollTickets": true`. Nothing is merged unless the request
carried a category flagged that way; a clearing set filed under any other code keeps one row per
ticket, which is what it had before this module existed.
"""
import re

import regions as R

# Which categories this runs for is written down once, in data/category_rules.json, as
# `"sumTollTickets": true` on the account code. It used to be a constant here as well, which
# meant FA renumbering the travel code would have to be applied in two places -- and editing the
# JSON alone would look sufficient while silently switching the summing off.
#
# The flag is in that file and the parsing is in this one because they are different kinds of
# thing: which categories sum tolls is configuration FA can change, while how a ticket is read
# off two different printers' layouts is code. Expressing the second one in JSON would mean
# inventing a rule language, which is more complexity than it removes.
TOLL_FLAG = "sumTollTickets"

# Who issues expressway tickets. EXAT's own tax id is checksum-valid and is the strongest of
# these, but stage 1 drops or mangles it on some scans, so the printed names carry the detection.
#
# `ใบรับค่าธรรมเนียม` is deliberately the short form. It used to be the joined
# `ใบรับค่าธรรมเนียมผ่านทางหลวงพิเศษ`, which กรมทางหลวง's motorway coupon prints over **three**
# lines -- ใบรับค่าธรรมเนียม / ผ่านทางหลวงพิเศษ / ระหว่างเมือง -- so the joined phrase could never
# match it and the page's only hope was `กรมทางหลวง` appearing somewhere else on the sheet. Same
# defect `doctypes.HEADING_ROLES` was fixed for on 2026-10-07, in a second module. The short form
# matches the long one too, so nothing is lost.
TOLL_MARKERS = ("ใบรับค่าผ่านทางพิเศษ", "ใบรับค่าธรรมเนียม",
                "การทางพิเศษแห่งประเทศไทย", "กรมทางหลวง", "TOLLFARE", "EXAT",
                "ทางด่วนและรถไฟฟ้ากรุงเทพ")
EXAT_TAX_ID = "0994000165421"

# One marker is enough here, unlike certlink or slips. These phrases are the issuer's own name or
# the form's title; nothing else in a clearing set says ใบรับค่าผ่านทางพิเศษ.
MIN_MARKERS = 1

# A row summed from the reader's own rows instead of from printed tickets is capped here, below
# the review UI's `< 0.5` threshold, so a person always looks at it. On the local Typhoon path the
# coupon sheet at P06690 p202 reads all four coupons correctly and then invents a fifth (เลขที่ 67,
# ราคา 67): summed unflagged that is a confident 212 where the sheet is worth 145, and one
# authoritative row hides the phantom where four visible rows let a reviewer count the sheet.
# Gemini reads the same page right, but on one run. Confidence is only ever lowered (invariant 7).
UNPARSED_CONFIDENCE = 0.45

# Two layouts, both real. EXAT and กรมทางหลวง print flat text with `Receipt Running No :`; BEM
# prints an HTML table whose first row is `No.`. The number is the ticket's identity in both.
_RUNNING_FLAT = re.compile(r"Receipt\s+Running\s+No(?:\s*[:：])?\s*(\d{6,})", re.I)   # not `\s*[:：]?\s*`: quadratic on a run of spaces
_RUNNING_TABLE = re.compile(r"<td>\s*No\.?\s*</td>\s*<td>\s*(\d{6,})\s*</td>", re.I)

# `Baht(Vat Included) 80.00` and `<td>Baht(Vat Included)</td><td>50.00</td>`. The wording of the
# bracket also says whether the ticket carries VAT, which is why a merged row cannot state one.
_AMOUNT_FLAT = re.compile(r"Baht\s*\(\s*(Vat Included|Non Vat)\s*\)\s*([\d,]+\.\d{2})", re.I)
# The BEM table writes the unit inside the cell -- `<td>25.00 บาท</td>` -- while EXAT's flat
# layout does not. Requiring a bare number here cost the two tickets on P06690 page 198: they were
# read, found to have no parseable amount, and dropped by the rule below. Correct behaviour from a
# pattern that was too strict, and worth 75 baht.
_AMOUNT_TABLE = re.compile(
    r"<td>\s*Baht\s*\(\s*(Vat Included|Non Vat)\s*\)\s*</td>\s*"
    r"<td>\s*([\d,]+\.\d{2})\s*(?:บาท|Baht|THB)?\s*</td>",
    re.I)

_DATE_FLAT = re.compile(r"Date\s*Time\s*(\d{2})/(\d{2})/(\d{4})", re.I)
_DATE_TABLE = re.compile(r"<td>\s*Date\s*Time\s*</td>\s*<td>\s*(\d{2})/(\d{2})/(\d{4})", re.I)


def is_toll_page(transcript):
    """True when the page carries expressway tickets."""
    if not transcript:
        return False
    hits = sum(m in transcript for m in TOLL_MARKERS)
    hits += EXAT_TAX_ID.replace(" ", "") in re.sub(r"\s+", "", transcript)
    return hits >= MIN_MARKERS


def _iso(day, month, year):
    """DD/MM/YYYY as printed -> YYYY-MM-DD. Toll tickets print the Gregorian year already."""
    return f"{year}-{month}-{day}"


def parse_tickets(transcript):
    """Every distinct ticket on the page, in the order printed, photocopies removed.

    Identity is the running number. Two images with the same number are the same ticket however
    many times the page repeats them; two different numbers are two journeys even when the amount
    and the second match, which happens on a busy day.

    A ticket whose number was read but whose amount was not is dropped rather than guessed at:
    the page total exists to be added up, and a ticket contributing an unknown amount would make
    the sum quietly wrong.
    """
    text = transcript or ""
    refs = [(m.start(), m.group(1)) for m in _RUNNING_FLAT.finditer(text)]
    refs += [(m.start(), m.group(1)) for m in _RUNNING_TABLE.finditer(text)]
    amounts = [(m.start(), m.group(1).lower(), float(m.group(2).replace(",", "")))
               for m in _AMOUNT_FLAT.finditer(text)]
    amounts += [(m.start(), m.group(1).lower(), float(m.group(2).replace(",", "")))
                for m in _AMOUNT_TABLE.finditer(text)]
    dates = [(m.start(), _iso(*m.groups())) for m in _DATE_FLAT.finditer(text)]
    dates += [(m.start(), _iso(*m.groups())) for m in _DATE_TABLE.finditer(text)]
    refs.sort()
    amounts.sort()
    dates.sort()

    def after(items, position, limit):
        """The first item printed after this ticket's number and before the next one."""
        return next((v for at, *v in items if position < at < limit), None)

    tickets, seen = [], set()
    for index, (position, ref) in enumerate(refs):
        limit = refs[index + 1][0] if index + 1 < len(refs) else len(text)
        money = after(amounts, position, limit)
        if money is None or ref in seen:
            continue
        seen.add(ref)
        stamp = after(dates, position, limit)
        tickets.append({"ref": ref, "amount": money[1], "vatIncluded": money[0] == "vat included",
                        "date": stamp[0] if stamp else None})
    # A label the strict reader could not take a number from means it read the page only in part: one
    # ticket written inline and the next in the table form, say. Its short list would stand at full
    # confidence, so the whole page goes to the table reader, and if that refuses too, to nothing --
    # which sends the page to the reader's own rows, capped for review.
    if tickets and len(_LABEL_RUNNING.findall(text)) > len(_RUNNING_FLAT.findall(text)):
        return _parse_side_by_side(text)
    return tickets or _parse_side_by_side(text)


# The company AI server's Typhoon writes tickets that sit side by side as ONE table, each label's value
# behind a line break or a cell tag -- `Receipt Running No :<br/>NUMBER`,
# `Baht(Vat Included)</td><td colspan="3">20.00`, `Date Time<br/>13/07/2026` -- and the second ticket's
# number is printed before the first ticket's amount. Neither of the layouts above reads that: the
# labels are not followed directly by their values, and "the first amount after this number and
# before the next" misses the first ticket. Measured on DT10-B (P06690 p200), 2026-11-12: the real
# page was worth 45 baht, nothing parsed, and the reader's own rows summed to 40.
#
# Used only when the strict parsers found nothing, so a page they read is read exactly as before.
_GAP = r"(?:\s|<[^>]*>)*"
_LABEL_RUNNING = re.compile(r"Receipt\s+Running\s+No", re.I)
_LABEL_AMOUNT = re.compile(r"Baht\s*\(\s*(?:Vat Included|Non Vat)\s*\)", re.I)
_LABEL_DATE = re.compile(r"Date\s*Time", re.I)
# `(?:\s*[:：])?` rather than `\s*[:：]?`: with the gap's own `\s` after it, a long run of spaces could
# be split between the two in quadratically many ways.
_RUNNING_LOOSE = re.compile(r"Receipt\s+Running\s+No(?:\s*[:：])?" + _GAP + r"(\d{6,})", re.I)
_AMOUNT_LOOSE = re.compile(r"Baht\s*\(\s*(Vat Included|Non Vat)\s*\)" + _GAP + r"([\d,]+\.\d{2})", re.I)
_DATE_LOOSE = re.compile(r"Date\s*Time" + _GAP + r"(\d{2})/(\d{2})/(\d{4})", re.I)
# `\Z` so an unclosed table ends the block instead of making every later `<table` rescan to the end.
_TABLE = re.compile(r"<table\b.*?(?:</table>|\Z)", re.I | re.S)


def _parse_side_by_side(text):
    """Tickets from a table that lays several side by side, paired by position.

    Inside one `<table>` the i-th number, the i-th amount and the i-th date belong to the i-th ticket.
    That is trusted only when every label has exactly one value -- the label counts equal the value
    counts, and the three are equal to each other -- because a value skipped over or read from the
    wrong cell leaves the counts equal and the pairing wrong, and one wrong total is worse than none.

    It is all-or-nothing for the page. Every ticket label on the page must land in a table that pairs
    cleanly, and a reprint of a ticket must agree with the first print on its amount; anything else
    returns nothing, and the caller falls back to the reader's own rows, which are capped for review.
    The first print of a ticket that does agree wins, and the copy is dropped by its number.
    """
    tickets, seen, captured = [], {}, 0
    for block in _TABLE.findall(text):
        refs = _RUNNING_LOOSE.findall(block)
        amounts = _AMOUNT_LOOSE.findall(block)
        dates = _DATE_LOOSE.findall(block)
        if not refs:
            continue
        if (len(_LABEL_RUNNING.findall(block)) != len(refs) or len(_LABEL_AMOUNT.findall(block)) != len(amounts)
                or len(_LABEL_DATE.findall(block)) != len(dates)
                or not (len(refs) == len(amounts) == len(dates))):
            return []
        captured += len(refs)
        for ref, (kind, amount), stamp in zip(refs, amounts, dates):
            value = float(amount.replace(",", ""))
            if ref in seen:
                if seen[ref] != value:
                    return []                     # a "copy" that disagrees is more likely a mispair
                continue
            seen[ref] = value
            tickets.append({"ref": ref, "amount": value, "vatIncluded": kind.lower() == "vat included",
                            "date": _iso(*stamp), "loose": True})
    # A ticket label outside any table, or inside one nested in another, was never looked at.
    if captured != len(_LABEL_RUNNING.findall(text)):
        return []
    return tickets


def _value(candidate, field):
    wrapped = candidate.get(field)
    return wrapped.get("value") if isinstance(wrapped, dict) else wrapped


def _tickets_from_candidates(owners):
    """The coupons as the reader already read them, for a layout `parse_tickets` cannot parse.

    A punch-card coupon sheet prints `เลขที่` and `ราคา` per coupon -- neither the EXAT flat text
    nor the BEM table -- so nothing parses and the sheet was left as one row per coupon. But the
    reader had already done the hard part: on `DT10-A…_p202.pdf` it returned the four coupons as
    four rows, 25/50/45/25 at เลขที่ 88/79/98/52, which is the ground truth of 145 baht this
    project has carried since 2026-09-03. Only the **grouping** was missing. Summing those rows
    runs the merge below unchanged and needs no third regex for a layout nobody has measured.

    Identity is still the printed number, so a coupon photocopied onto the sheet collapses exactly
    as a photocopied ticket does. A row with no number counts as its own coupon rather than being
    dropped: here the number only spots duplicates, where in `parse_tickets` it is what finds the
    amount.

    Refuses in two cases, because one wrong total is worse than several visible rows:

      a lone row      there is nothing to sum, and rewriting it would strip the document number
                      and the VAT split that an ordinary single toll receipt had read correctly
      a missing amount    a short total reads exactly as authoritative as a right one
    """
    if len(owners) < 2:
        return []
    tickets, seen = [], set()
    for candidate in owners:
        amount = _value(candidate, "originalTotal")
        if not isinstance(amount, (int, float)) or isinstance(amount, bool):
            return []
        ref = _value(candidate, "originalDocumentNumber")
        ref = str(ref).strip() if ref is not None else ""
        if ref and ref in seen:
            continue
        seen.add(ref)
        # `vatIncluded` is None rather than False: the merge below states no VAT either way, and a
        # coupon sheet prints no tax line to read one off. Nothing reads this key.
        tickets.append({"ref": ref, "amount": float(amount), "vatIncluded": None,
                        "date": _value(candidate, "documentDate")})
    return tickets


def ticket_images(transcript):
    """How many ticket images the page carries, photocopies included.

    `parse_tickets` removes the duplicates, so counting its result can never show how many were
    removed. This counts what was printed, which is what makes the drop visible in the log --
    and a page where images far outnumber tickets is worth a reviewer's eye.
    """
    text = transcript or ""
    strict = len(_RUNNING_FLAT.findall(text)) + len(_RUNNING_TABLE.findall(text))
    return strict or sum(len(_RUNNING_LOOSE.findall(b)) for b in _TABLE.findall(text))


def _runs(pages):
    """Consecutive page numbers grouped together. A gap starts a new trip."""
    groups = []
    for page in sorted(pages):
        if groups and page == groups[-1][-1] + 1:
            groups[-1].append(page)
        else:
            groups.append([page])
    return groups


def _cell(value, confidence=0.9):
    return {"value": value, "confidence": confidence}


def _line_item(ticket, confidence=0.9):
    """One ticket as a line item. Its running number is the only place the detail survives."""
    return {"description": _cell(f"TOLLFARE {ticket['ref']}".strip(), confidence),
            "quantity": _cell(None, 1.0), "unit": _cell(None, 1.0),
            "unitPrice": _cell(None, 1.0), "discount": _cell(None, 1.0),
            "amount": _cell(ticket["amount"], confidence)}


def applies(category):
    """Does this request's category ask for toll rows to be summed?

    Read from data/category_rules.json every call, through the loader that file already has --
    so FA turning it on for another travel code takes an edit and no restart, which is the same
    promise the prompt rules in that file make.
    """
    import stage2_extract as s2
    if category is None:
        return False
    wanted = s2.category_key(category)
    return any(s2.category_key(code) == wanted and bool(entry.get(TOLL_FLAG))
               for code, entry in s2.load_categories().items())


def apply_tolls(candidates, transcripts, category, page_field="chunkPageIndex"):
    """Merge each run of consecutive toll pages into one candidate. Returns (candidates, report).

    Runs after `slips` and **before** `regions.attach_orphans`, the same slot the other folding
    steps use. Setting `_pages` and letting `attach_regions` rebuild `regions` afterwards is what
    keeps the page invariants true: a toll page adopted by a neighbouring bill cannot end up
    claimed by that bill and by the merged row at once.
    """
    if not applies(category):
        return candidates, []

    toll_pages = {p for p, t in transcripts.items() if is_toll_page(t)}
    if not toll_pages:
        return candidates, []

    report, merged_out, consumed = [], [], set()
    for run in _runs(toll_pages):
        tickets, seen, unread = [], set(), []
        for page in run:
            found = parse_tickets(transcripts[page])
            if not found and any(c.get(page_field) == page for c in candidates):
                unread.append(page)           # a page with bills on it that parsed no ticket
            for ticket in found:
                if ticket["ref"] not in seen:
                    seen.add(ticket["ref"])
                    tickets.append(ticket)
        if unread:
            # Summing only the pages that parsed would drop the others' rows in silence, at full
            # confidence. Better the reader's own rows for the whole run, capped for review.
            tickets = []

        owners = [c for c in candidates if c.get(page_field) in run]
        if not owners:
            continue

        parsed = bool(tickets)
        loose = parsed and any(t.get("loose") for t in tickets)
        if not parsed:
            # No layout this module can parse -- a punch-card coupon sheet. The reader has already
            # split the coupons into rows of its own, so sum those.
            tickets = _tickets_from_candidates(owners)
        if not tickets:
            # Nothing readable from either source. Leave whatever the model made of the run; the
            # degeneracy log already says the pages could not be read.
            continue

        base = dict(owners[0])
        total = round(sum(t["amount"] for t in tickets), 2)
        dates = sorted(t["date"] for t in tickets if t["date"])
        # Everything the merged row states is capped when the coupons came from the reader's rows
        # rather than from printed tickets. See UNPARSED_CONFIDENCE.
        stated = 0.9 if parsed and not loose else UNPARSED_CONFIDENCE

        base["_pages"] = sorted(set(run) | {p for c in owners for p in R.page_span(c, page_field)})
        base[page_field] = run[0]
        base["originalTotal"] = _cell(total, stated)
        base["clearingAmount"] = _cell(total, stated)
        # No honest single value: a run can mix VAT-inclusive and non-VAT tickets on one page.
        base["amountBeforeVat"] = _cell(None, 0.0)
        base["vat"] = _cell(None, 0.0)
        base["vatRate"] = _cell(None, 0.0)
        # Each ticket has its own number; one field cannot carry them, so none of them goes in it.
        base["originalDocumentNumber"] = _cell(None, 0.0)
        base["documentBookNumber"] = _cell(None, 0.0)
        base["documentDate"] = _cell(dates[0], stated) if dates else _cell(None, 0.0)
        base["lineItems"] = [_line_item(t, stated) for t in tickets]
        base["evidence"] = [e for c in owners for e in (c.get("evidence") or [])]
        # `regions` is deliberately NOT set here. This runs before `regions.attach_regions`, which
        # rebuilds it from `_pages` for every candidate -- so the merged row cannot end up
        # claiming a page that a neighbouring bill also claims, which is invariant 4.
        base.pop("regions", None)

        consumed.update(id(c) for c in owners)
        merged_out.append(base)
        report.append({"pages": run, "tickets": len(tickets), "total": total,
                       "rowsReplaced": len(owners), "source": ("tickets-side-by-side" if loose else "tickets") if parsed else "rows",
                       "copiesDropped": (sum(ticket_images(transcripts[p]) for p in run)
                                         - len(tickets)) if parsed else len(owners) - len(tickets)})

    if not merged_out:
        return candidates, []

    kept, inserted = [], set()
    for candidate in candidates:
        if id(candidate) in consumed:
            for row in merged_out:
                if candidate.get(page_field) in row["_pages"] and id(row) not in inserted:
                    inserted.add(id(row))
                    kept.append(row)
            continue
        kept.append(candidate)
    for row in merged_out:
        if id(row) not in inserted:
            kept.append(row)
    return kept, report
