# ADV Clear — model side

Two-stage local pipeline that turns a scanned Thai expense document into the webapp's
`billCandidates` JSON. **The owner took over the webapp on 2026-09-24 and now owns both halves** —
the colleague has left the project, so "ask them" is no longer a step and the contract is ours to
change on both sides. The webapp is `ratanapong2544-arch/team-adv-clear`, cloned to
`Desktop\Work\team-adv-clear`, base branch `codex/team-latest-2026-09-24`.
Client: บริษัท ทีม คอนซัลติ้ง เอนจิเนียริ่ง แอนด์ แมเนจเมนท์ จำกัด (มหาชน),
tax id `0107561000030` — this is *us* on every document, the buyer, never the seller.

**Keep this file current.** It is the shared memory across Claude Code windows. Anything a second
window would otherwise have to re-derive belongs here.

---

## How to work here

- **Discuss before writing or changing code.** Bring the plan, not the diff.
- **Never guess.** If a fact is not established, ask or measure it. Do not infer it.
- **Short answers.** Long explanations have been asked against repeatedly.
- **Deterministic guards beat prompt rules.** Measured: guards 6/6, prompt rules 0/6 (F15).
  Every accuracy win since has come from a rule, not from prompt wording.
- **Don't touch what already works.** Additive changes; leave working paths alone.
- **Simplest design that reuses what exists.** Before adding a module, constant, config key
  or loader, check whether one already covers it. Split on *kind*: configuration a person
  changes goes in `data/category_rules.json`, behaviour goes in code — and never write the
  same account code in both, because the stale copy fails silently.
- **This is a prototype on the user's own Windows machine.** Do not propose infrastructure
  hardening (DHCP, single GPU, hand-started uvicorn) — deferred to the company server.
- **Lao is descoped.** Thai and some English only, whatever the colleague's README says.
- **The 95% gate is not binding.** The goal is "as accurate as possible"; FA rechecks anyway.
- Documents carry **national IDs, names, addresses, bank numbers**. Company prefers self-hosted.

---

## Second brain

The user keeps a vault at `C:\Users\meta_k\Desktop\Claude_Second_Brain`. It carries the
cross-project record of how they work.

- **At session start**, read `Claude_Second_Brain\working-style.md`. It holds the working rules
  that are not specific to this project. This file still wins on anything about ADV Clear.
- **At session end**, if the session produced a decision or a conclusion worth keeping, write a
  short note to `Claude_Second_Brain\sessions\YYYY-MM-DD-<slug>.md` from that vault's
  `templates\Session.md`, with `project: FA_OCR`. Skip it for one-off lookups.
- **R18 still applies, and applies harder here.** Never write document content — names, national
  IDs, addresses, bank numbers, amounts from a real bill — into the vault. It lives on the
  Desktop and is synced to Obsidian's servers. Session notes record *decisions and measurements*,
  not data. A field-level accuracy discussion is fine; a customer's tax id is not.
- Accuracy numbers and their attribution stay in this file's Changelog, not in the vault. The
  vault gets the reasoning; this file stays the source of truth for the project.

---

## Architecture

```
PDF bytes
  -> rasterise            pypdfium2, TARGET_DIM=1500 (NOT 1800: @-burst degeneration)
  -> stage 1  typhoon-ocr1.5-3b   image -> Thai HTML/text     ~50 s/page
       degeneracy guard: loop / @-burst / empty -> re-read at 1300, then 2000
  -> stage 2  qwen3:4b            text -> JSON, constrained by reduced_schema()
  -> merge          joins one bill spanning several pages
  -> certlink       folds a 50 ทวิ WHT certificate into its receipt
  -> personlink     folds an ID card into the wage receipt it evidences
  -> slips          folds a transfer slip into the payment it proves
  -> tolls          sums a trip's expressway tickets into one row (category 5223100 only)
  -> dedupe         one receipt read twice from one page is one bill
  -> doctypes       tags each page's evidence role from its printed heading
  -> payee          decides company / individual from the seller's own name
  -> regions        assigns which pages each bill covers; attaches orphan pages
  -> arith          checks the money equations, lowers confidence on failures
  -> strip_internal removes bookkeeping keys, then validate against their schema
```

Both models run on **local Ollama** (`/api/chat`, native API — *not* `/v1`; `repeat_penalty`,
`num_ctx` and `seed` exist only on the native one and are silently dropped by `/v1`).

**Or Gemini reads instead, behind the same checks** (since 2026-10-05). A request with `x-reader: gemini`
— sent by the webapp's admin switch "Gemini + ตัวตรวจของเรา" — has `src/gemini_reader.py` read each page
(`GEMINI_MODE=one_call`: fields from the image, transcript alongside), and every step after stage 1/2
above runs on its answer unchanged. Key, model and data-policy declaration are the webapp's `GEMINI_*`
lines, handed to this server by the webapp's `start-local.ps1`; without them a Gemini request is refused
before anything is sent.

### Files

| File | Owns |
|---|---|
| `src/ocr_pipeline.py` | rasterising, prompt building, one stage-1 call |
| `src/stage2_extract.py` | the two schemas, the prompt, per-category rules, assemble, validate |
| `src/degeneracy.py` | is a transcript usable — loop / @-burst / empty |
| `src/merge.py` | joining a bill across page breaks |
| `src/certlink.py` | receipt + withholding certificate into one bill |
| `src/regions.py` | which pages a bill covers (`_pages` internal, `regions` on the wire) |
| `src/arith.py` | the money equations |
| `src/personlink.py` | ID card + ใบรับเงิน — cross-check, fold, fill the payee's ID |
| `src/slips.py` | bank transfer slips — detect, fold on amount match, tag the role |
| `src/tolls.py` | expressway tickets — parse, drop photocopies, sum a trip into one row |
| `src/doctypes.py` | printed heading -> `evidence[].role` (receipt / tax_invoice / cash_bill); a printed สำเนา caps confidence, and in the heading also tags documentType "(สำเนา)" (2026-11-12, for the webapp's `R-COPY-001`) |
| `src/payee.py` | `payeeType` — company / individual (ภ.ง.ด.53 vs ภ.ง.ด.3), from sellerName + sellerTaxId |
| `src/docdate.py` | a `documentDate` year the set cannot have — day and month kept, confidence capped at 0.45 |
| `src/gemini_reader.py` | Gemini as the reader (REST, no SDK); nothing after the reading lives here |
| `src/requisition_reader.py` | a ใบเบิก for เปิดชุดเคลียร์: OpenThai text -> qwen, Gemini fallback (`POST /v1/requisition`) |
| `src/dedupe.py` | a candidate repeating an earlier one on the same page, every identifying field equal, is dropped |
| `serving/app.py` | HTTP, auth, concurrency, error taxonomy |
| `serving/pipeline.py` | the orchestration above; the only place stages are wired |
| `serving/config.py` | every knob, all from env; nothing else reads `os.environ` |
| `data/category_rules.json` | per-category prompt additions, keyed by account code |
| `eval/test_*.py` | 555 CPU-only checks — no GPU, no server, no network |

### Two schemas, do not conflate

- `reduced_schema()` — the grammar handed to stage 2. Small on purpose.
- `contract_schema()` — the colleague's file minus `DROPPED_FIELDS`, used to validate replies.
  Read **live off disk** each call (cached on mtime), so dropping in a new schema file needs no
  code change and no restart.

Their validator is `additionalProperties: false`: **one stray key voids the entire chunk**, not
just that field.

---

## Invariants — breaking these breaks the webapp

1. `regions` carries **which pages**, not geometry. Every box is `0,0,1000,1000`, forever.
2. Each candidate's own `chunkPageIndex` must appear in its own `regions`.
3. The union of all `regions` must cover every page in the chunk — no page unclaimed.
4. No page claimed twice.
5. Never emit a key their schema does not declare (see `declared_fields()`).
6. Never invent a page number. No page means no `regions` key — a loud failure, not a fake page 0.
7. Confidence is only ever **lowered**, never raised.
8. Never write document content to disk (R18). `DEBUG_DUMP_INVALID` stays false.

---

## Running it

```bash
for t in tolls payee doctypes slips personlink category arith degeneracy retry regions merge certlink docdate reader docnumber buyer company forcereader requisition dedupe; do .venv/Scripts/python.exe eval/test_$t.py; done
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn serving.app:app --host <today's IP> --port 8000
```

**Since 2026-09-24 the webapp runs on this same laptop, so `--host 127.0.0.1` is now correct** and
`LOCAL_VISION_URL=http://127.0.0.1:8000`. The old rule — today's LAN IP, never loopback — existed
only because the colleague's laptop had to reach this one across the LAN. **This also stays right
in production** on the planned single box, where the worker and the model share a host; loopback
means nothing on the network can reach the model at all. Only a split box (GPU separate from the
worker) needs the LAN IP back, and that is one env var plus this flag, never a code change.

uvicorn binds **one** address, so whatever is chosen here must match `LOCAL_VISION_URL` exactly.

Windows notes: prefix Python with `PYTHONIOENCODING=utf-8` or cp1252 throws on Thai output.
`pdftoppm`/poppler is **not** installed — render pages with pypdfium2. PowerShell has no inline
env-var prefix. Heredoc patches are a trap: `\n` inside a quoted heredoc stays literal, and it has
silently skipped replacements twice — prefer the Edit/Write tools for multi-line content.

---

## Current state — 2026-09-03

### Accuracy
**76.7% (497/648)** on the 34-case golden key, their scorer, 2026-09-03, every guard live,
`payeeType` back to two values. Printed 78.2 / handwritten 74.3 / English 73.0 (n=37, a warning
not a measurement).

**Treat 76.7–77.3% as one number.** Four runs of the same 34 cases across two weeks gave 77.3 /
76.7 / 76.9 / 76.7, and roughly 620 of 648 fields are byte-identical between any two of them. The
±9-field churn is on money, date and name fields and swamps every code change measured so far.
**Do not report a 1–4 field move as a regression or a win** — attribute it field by field first,
the way the 2026-09-03 entries do.

`payeeType` on its own: **29/32**. The 3 misses are fall-throughs where neither the name nor a
valid tax id decides, so the model guesses.

### Live and verified
- `regions` — passes all four of the colleague's criteria on real files
- multi-page bills, certificate folding, orphan-page attachment
- **stage-1 loop guard + re-read** — deployed; toll set 190 to 265 baht; 5/5 runs identical.
  Widened 2026-09-03 after transcribing all 138 corpus pages: 8 caught, was 6. p118 went
  514 -> 3514 baht. **Not yet on the server** — restart to deploy.
- **arith guard** — deployed
- **`x-category-id`** — deployed. `data/category_rules.json` finally executes.
- **personlink** — deployed. ID card folds into its wage receipt and supplies the payee's ID.
- **slips** — deployed. Transfer slips detected, folded on an amount match, tagged
  `transfer_slip`. `id_document` tagged too, so `evidence[]` is no longer always empty.
- **doctypes** — deployed. `receipt` / `tax_invoice` / `cash_bill` from the printed heading.
- **payee** — deployed. `company` / `individual` only, deterministically, from sellerName then a
  checksum-valid tax id. State bodies (`กรม…`, `การทางพิเศษ…`, `โรงพยาบาล…`) → `company`.
  **`shop` was added 2026-09-02 and removed 2026-09-03** — see the changelog before re-adding it.
  **Not yet on the server** — restart to deploy.
- **tolls** — deployed. A trip's tickets sum to one row; photocopies dropped by running number.
  **Punch-card coupon sheets now sum too** (2026-10-07), from the reader's own rows rather than a
  third regex, capped at 0.45. **Deployed and confirmed through the webapp** — both sheets came back
  one bill each, 4 line items, confidence 0.45, role `receipt`, the page printed once.
- **gemini retry** — deployed. A Gemini transcript the degeneracy guard calls a loop is read again,
  twice (`GEMINI_RETRY_READS`).

### Server
`192.168.54.43:8000`, deadline 600 s. Running all current code as of 2026-09-02.
The IP moved twice today (`.61.45` -> `.253.49` -> `.54.43`). A bind failure that says
*could not bind on any address* usually means the address is gone, not that the port is held —
check `Get-NetIPAddress` before killing processes.

### Next, in order
1. **phase 07 capacity** — **one question left: ask FA how often a batch is run and how many sets
   arrive together.** That is the last number the server spec needs. Sizing is a question of *how
   many* GPUs, not how big: the card is compute-bound at 20.7 GB of 32, so scale out, not up.
   **The concurrency raise is done for the reader that could take it** (2026-10-08):
   `MAX_CONCURRENT_GEMINI=4`, while local stays at **1** because one stream is 5351 MiB of this
   laptop's 8151. Raising *local* to the 5090's measured operating point of 4 is a one-line env
   change **on hardware that has the VRAM for it** — it is not a code change and not open work.
2. ~~Run migrations `0035` and `0036`~~ — **applied to the live DB 2026-09-29** with the owner's
   approval; a dry run afterwards reports nothing pending.
3. **Correct `handover/README.md`**: it promises we normalise `5-122-100`. Since 2026-09-29 the
   webapp sends the category's `account_code` instead (see Changelog), so that promise is moot too.
4. Confirm the three toll defaults with FA (below); each is one constant in `src/tolls.py`

---

## Known defects

| | |
|---|---|
| Punch-card toll coupons, several per sheet | **Measured properly 2026-09-03 on `DT10-A…_p202.pdf`, 4 coupons, true total 145฿** (25+50+45+25; FA's own handwritten `145` is on the sheet). Stage 1 **loops at every size — 1300/1500/2000/2500/3000** — so the guard fires, both retry sizes also loop, and the retry has nowhere to go. Two causes, both confirmed by the owner: the punched calendar border (JAN..DEC, 1..31) drives the loop, and four coupons over route maps give the model no way to tell which numbers are the target. Resolution *helps monotonically but never fixes it*: `ราคา` emitted **46 / 22 / 9 / 6** times at 1300 / 1500 / 2000 / 2500 where the truth is 4. **2500 px is the best ever seen** — it reads all four coupons correctly (prices 25/50/45/25, เลขที่ 88/79/98/52) **and then invents a fifth** (เลขที่ 67, ราคา 67), summing to 212. 3000 px regresses, emitting no `ราคา` label at all. **Do not run the resolution sweep again.** Neither summing nor dedupe-by-number can rescue it, because the ticket *count* is wrong and the phantom carries its own number. **SOLVED ON THE GEMINI PATH, 2026-10-07.** Read through the webapp on `gemini_checked` (`gemini-3.8-flash:one_call@gemini-api`, prompt v7, `bill_count = 4`): เลขที่ 88/79/98/52 at 25/50/45/25 — the recorded ground truth exactly, **no phantom fifth**, total 145. This was "the concrete test case for any bigger vision model" and the bigger model passes it. **n=1 and Gemini is not deterministic**, so repeat before quoting it as a rate. **Typhoon+qwen is unchanged** — the defect above stands in full on the local path, and the resolution sweep is still not to be re-run. **The four-rows-per-sheet half is fixed, 2026-10-07, and live**: `tolls` sums a coupon sheet from the reader's own rows, so the sheet is one bill at 145 and its page is printed once instead of four times — confirmed through the webapp after deployment, 4 line items at confidence 0.45. The *reading* is untouched — on the local path the phantom fifth coupon is still read, and now sums to a single 212, which is why such a row is capped at 0.45 and always reaches a reviewer. |
| ใบรับเงิน gross misread | `24,826.80` for a true `24,226.80`. Now **caught** by `arith` — 2.93% is not a legal WHT rate. |
| ID number on ใบรับเงิน | read as 12 digits. **personlink now supplies it** from the stapled card, which is printed and check-digited. The *name* still disagrees (`ปรีดา` vs `ปรีชา`, ratio 0.897) and is not corrected — only flagged when the two clearly differ. |
| ID card makes a phantom candidate | **fixed** — personlink drops a candidate on a card page that reports no money at all. |
| Photocopy double-count | **fixed for tolls; not a defect elsewhere.** `tolls.parse_tickets` dedupes by `Receipt Running No`. Swept all 138 corpus pages 2026-09-03: exactly one non-toll photocopy exists (p26, a receipt printed twice on one sheet) and **stage 2 already returns one candidate for it**. No general dedupe was built — the failure does not reach the output. Tolls are the exception because there the model must judge *which* of several different tickets are copies. |
| Cold start changes answers | n=1. Warm the model before any run whose numbers you intend to quote. |
| Slip detection unverified for wage transfers | All six real slips are Kasikorn K+ **bill-payment** slips. Markers were chosen bank- and purpose-neutral and score 0 false positives on 105 pages, but no real `โอนเงิน` wage slip has ever been tested. |
| 6 of 58 corpus pages get no role | Honest misses, not misclassifications: a Trip.com receipt with no Thai heading, a toll ticket whose heading OCR dropped, two logo-heavy pages, and a **withholding certificate** — which genuinely has no role among the contract's eight. Untagged is the correct answer for all of them. |

---

## Contract with the webapp team

The handover lives in the webapp repo, `docs/handover/model/`, on **`codex/team-latest-2026-09-24`**.
Read that branch: the GitHub default `codex/adv-clear-implementation` is weeks and seven migrations
behind, and `master` is not the base either. `bill-extraction.schema.json` is **generated** from
`packages/contracts/src/extraction.ts` by `npm run handover:model` — change the Zod schema, never
the JSON by hand.

Settled as of 2026-09-01, corrected 2026-09-24 against the code rather than their notes:

- **`x-category-id`** is **digits only, whole string** (`/^[0-9]{1,64}$/` in
  `localVisionProvider.ts`). A value that fails it is **dropped entirely** and logged
  `LOCAL_VISION_CATEGORY_ID_NOT_NUMERIC`, not repaired. **The "this is fine" that stood here was
  wrong** — it was checked against the CSV in `docs/categories/`, not the live DB. On the live
  catalogue the **project** ids are `P-5274100` (33/33); only admin ids are bare. So the header was
  dropped on **every project upload** until 2026-09-29, when the webapp began sending the
  category's stored `account_code` instead (commit `6ade86d`). Keys in `data/category_rules.json`
  are digits (85/85) and match account codes. An absent header still means the shared prompt.
- **`confidence`**: their review UI already thresholds at **`< 0.5`**, so our `0.3` on an
  arithmetically suspect field flags immediately. No UI work needed on their side.
- **`evidence[].role`**: safe to release **one role at a time**. Settled 2026-09-02: **keep
  every role detected** — a page headed ใบเสร็จรับเงิน/ใบกำกับภาษี gets two entries, not a
  choice. Verified against their schema: `evidence` has no uniqueness constraint and a
  double-tagged page validates.
- **`payeeType` is `company` / `individual` on both sides.** The webapp declared a third value,
  `shop`, until **2026-09-24, when it was removed there too** — enum, reviewer patch schema, UI
  dropdown, and a `0035` migration narrowing the `check` constraint. It answered neither return, and
  `decideWithholdingForm` had always sent it to NONE/needsDecision, exactly where `null` goes. The
  "shop carries its own evidence rule" justification was **backwards**: no rule row or selector has
  ever keyed on `payeeType`, and the policy groups ร้านค้า *with* บุคคลธรรมดา on one evidence set.
  "Policy 88/2568" does exist in their docs, but the three-party split is not in the policy
  transcript — the pattern that document itself warns about.
- **A ninth `evidence[].role`, `withholding_certificate`,** was agreed 2026-09-02 for the
  50 ทวิ certificate. **Still not declared** — re-verified 2026-09-24, the enum is 8 — so we detect
  the page and withhold the tag. Adding it now means editing `extraction.ts` and regenerating.
- **`BillCandidate` has exactly 32 keys**, all required, `additionalProperties: false`. Our derived
  `contract_schema()` matches it key for key.
- **Two wrapped-field keys are theirs to fill, not ours**: `sourceRegions` and `unreadable`, both
  carrying a Zod `.default()`. `contract_schema()` strips both. `unreadable` (prompt v7, migration
  0029) says *the document states this and the model could not read it*, as against a plain null
  meaning *not stated*. **We do not answer it yet**; `false` is the safer default. Answering it is
  a real future win — it would route a reviewer to the page instead of past it.
- **`evidence[].role`** is one of 8: `receipt`, `tax_invoice`, `cash_bill`, `id_document`,
  `transfer_slip`, `exchange_rate_evidence`, `approval_document`, `other`.

Still outstanding:

- ~~Schema files never delivered~~ — **closed 2026-09-24.** They had been committed since
  2026-09-02; we simply had no repo access to see them. `contract/bill-extraction.schema.json` and
  the Downloads copy both now hold the real file. **Both must be updated together** — the Downloads
  path is what `CONTRACT_SCHEMA` defaults to, `contract/` is what `setup-vast.sh` ships to a rental
  box, and the stale one wins silently wherever it is read.
- Three FA decisions on merged toll rows: `documentDate`, VAT fields, `originalDocumentNumber`.
- Which role for a document headed **ใบเสร็จรับเงิน/ใบกำกับภาษี** (both at once).

**Their `README.md` is the original acceptance contract and parts of it are stale** — but only
*parts*, and the difference matters:

| README says | status |
|---|---|
| Lao support, 95% accuracy gate | dropped by the user |
| 5-minute worker lease | **superseded → 900 s**, plus a 660 s client abort, confirmed 2026-08-28 |
| ≤ 40 MB / 40-page chunks | **not ours.** `prepareSource` splits **every** PDF to `LOCAL_VISION_MAX_PAGES = 7`, whatever the reader — corrected 2026-10-08 |
| 300 pages per job, 5 concurrent | **not superseded.** Ours is `MAX_CONCURRENT=1` for the local reader, 4 for Gemini (2026-10-08) |

`serving/config.py` used to call a 7-page chunk "their ceiling", and that was **retracted in error
on 2026-09-02**. Nothing they *sent* said it; their code said it all along and still does —
`LOCAL_VISION_MAX_PAGES = 7`. **A chunk is ≤ 7 pages**, so 7 × 57.1 s ≈ 400 s already fits the 600 s
deadline on this laptop and the 40-page sizing in `plan/07-capacity.md` section 1 was never our
problem. What is still open there is concurrency and how often FA runs a batch, not chunk size.

**"applied only when the provider is local" was wrong, corrected 2026-10-08.** `prepareSource` calls
`split(original, LOCAL_VISION_MAX_PAGES)` unconditionally — there is no provider branch in it, so the
Gemini path is cut at 7 as well. This is not free: **the cut lands wherever it lands**, and a file of
(receipt, ID card) pairs whose pair straddles it has the two halves read in different requests, where
nothing can pair them. **Fixed the same day**: `prepareSource` now asks `maxPagesFor(provider)` —
local 7, `gemini_checked` **14**. See the 2026-10-08 entries.

**"Raising it is one change with `MAX_CONCURRENT`" was also written here today, and is wrong.** A
request with no slot is refused **immediately** with a retryable **429 `MODEL_BUSY`**, not queued, and
`RETRYABLE_STATUSES` in `localVisionProvider.ts` already includes 429 — so a second chunk is turned
away in milliseconds and retried later. It never waits out a predecessor, so the **660 s** client abort
(`FALLBACK_TIMEOUT_MS`, no env override set) bounds **one** chunk, never a queue of them. The two
limits are independent, and each is now set from what actually bounds it: the chunk by the 600 s
deadline and `MAX_BODY_MB`, the slot count by VRAM for local and by host memory for Gemini.

---

## Domain facts worth not re-deriving

- Thai tax id is 13 digits with a **mod-11 check digit** — verify before trusting one.
  EXAT's `0994000165421` is checksum-valid.
- **VAT is 7%, one rate.** WHT legal rates: 1, 1.5, 2, 3, 5, 10, 15%.
- **Withholding is computed on the pre-VAT subtotal**, never on the VAT-inclusive total.
- `clearingAmount` means different things per document type — it equals `originalTotal` on
  ordinary bills and the net after withholding on a ใบรับเงิน. **There is no single identity to
  test**, which is why `arith` does not test one.
- `vat = 0` is a real value (`Baht(Non Vat)` toll tickets), not a missing one.
- Stage 1 is **greedy** (`temperature 0`): the same image at the same size gives the same output
  every time. Changing `seed` does nothing — **change the image size instead.**
- **Size is not an unlimited lever.** On punch-card toll coupons it improves the answer
  monotonically from 1300 to 2500 px and still never reaches a correct one; 3000 px is worse
  than 2500. A page can be *less broken* at every step and never become right — check whether a
  gradient actually reaches the answer before spending runs on it. See Known defects.
- Ollama shares a prompt cache across requests, so a page's output can depend on what ran before
  it. `ocr_pipeline.unload()` exists to get independent measurements.
- **Concurrency is limited by compute, not VRAM — measured on a 5090, 2026-09-25.** Peak VRAM held
  flat at 20.7 GB of 32 from 1 to 8 requests in flight while throughput plateaued at 15–17
  pages/min. `setup-vast.sh` derives streams as `(VRAM − 2000 MiB) / 5351 MiB`, which models a
  memory limit and therefore **overstates what a large card buys**. It is fine as a floor for "will
  it fit"; it is not a throughput estimate. Two smaller cards beat one larger one.
- **`OLLAMA_NUM_PARALLEL` must be confirmed on the running server, not assumed from a script.** A
  whole concurrency run was wasted on 2026-09-18 because Vast's template had already started Ollama
  before `setup-vast.sh` set it, and the result — flat throughput — looked like a hardware ceiling
  rather than a misconfiguration.
- Attachment page-count metadata is unreliable (claimed 611 pages for a 216-page PDF). Verify
  with pypdfium2.

---

## Changelog

Newest first. **Add an entry whenever behaviour changes.**

### 2026-12-03 (two readers: company AI server and Gemini)

- **English "RECEIPT / TAX INVOICE" headings now give roles** (FA, hotel bill `…P05925…-0001`, asked for a slip). `doctypes`
  read only Thai headings, so an English-only page got no role. `ENGLISH_RECEIPT` (OFFICIAL RECEIPT, RECEIPT / TAX INVOICE,
  RECEIPT alone on a line) and `ENGLISH_TAX_INVOICE` (TAX INVOICE not followed by No./#/date/digits). On the 47 stored
  transcripts exactly 1 page changes, correctly (clr-p036); "Receipt Running No", "Sales Receipt" in a caption and
  "TAX INVOICE NO." stay unmatched. An English receipt heading also outranks CASH SALE. `test_doctypes` 78. Bills already
  read keep their roles — fix by แก้ประเภทเอกสาร in จัดการเอกสาร. Model server restarted.

- **This laptop's own models are out of the webapp** (owner): the admin switch, `AiProviderSchema`, `AI_PROVIDERS`
  and `maxPagesFor` know only `ai_server` (default) and `gemini_checked`. `AI_PROVIDER=ai_server` in `apps/web/.env`,
  `.env.trial`, `.env.etimesheet` (a stored or configured `local` is now invalid). `start-local.ps1` no longer starts
  Ollama. Gemini stays the fallback when the company server fails or reads nothing. Webapp `ba98f38`, 2,020 tests pass.
- **Model server:** `READER` defaults to `company`; `/health` no longer needs Ollama — it reports each reader's
  readiness and models (`readers.company.stage1/stage2`, `readers.gemini.model`) and is 503 only when the default
  reader is not configured. The local path (`x-reader: local`) still works if called; nothing calls it. A company
  read's `X-Model-Name` now names the stage-2 lease when `COMPANY_STAGE2_MODEL` is blank (it was recorded `typhoon+`).
- **การอ่านเอกสาร shows โมเดลที่ใช้อยู่**, read from the model server's `/health` (`lib/ai/modelServerStatus.ts`).
- **Changing a model later is a setting + restart, not code:** company — `COMPANY_STAGE1_LEASE/MODEL` (page reader),
  `COMPANY_STAGE2_LEASE/MODEL` (field picker), once IT has loaded it under a lease; Gemini — `GEMINI_MODEL`. Before
  switching, score the new model on the golden key with `eval/compare_reader.py` and keep it only if not worse.
- **Company server baseline, measured 2026-12-03** (`eval/results-company-2026-12-03`, served path, every guard, ~20 s/page,
  34/34 read, all schema-valid): **75.8% (491/648)** against Gemini one_call's 88.4% and the laptop's 76.4%. Every future
  company model is compared against this label. **One field explains most of the gap: `originalTotal` 14.7%** (Gemini
  94.1%) — the same pattern Gemini had before its one-call prompt gained the webapp's rule 9h (a page's single total
  went only into `clearingAmount`). **Fixed the same day**: the shared stage-2 prompt never defined originalTotal
  (the company Qwen left it null on 29/34 pages; the laptop's qwen3:4b filled it anyway). One rule line, the same
  wording as Gemini's, took originalTotal **14.7% → 85.3%** and the company score **75.8% → 79.8% (517/648)**
  (`results-company-2026-12-03-totals`, the new baseline label). amountBeforeVat 47.1 → 41.2 (2 fields, inside churn).
  Model server restarted. Also weak: sellerAddress 39.4, sellerName 44.1,
  paymentMethod 25.0. Better than Gemini: payeeType 84.4 (vs 71.9), vatRate 100.

### 2026-12-01 (sign-in with e-Timesheet; FA's trial sets open to all)

- **Everyone signs in with their e-Timesheet username (รหัสพนักงาน) and password** (owner, from IT's
  `authen_etimesheet_api` note). `lib/auth/etimesheet.ts` POSTs `json=1&token=<base64 JSON>` to `ETIMESHEET_AUTH_URL`
  (apps/web/.env; `https://etimesheet.team.co.th/authen/th/service/signin`, reachable from the office LAN at 192.168.29.10:443).
  The password is passed once and never logged or stored. Route `/api/auth/etimesheet`: separate Thai messages for wrong
  password, never changed / older than 90 days (link to e-Timesheet's change page), inactive, unreachable (503, not a wrong
  password); 5 wrong passwords per username per 5 min → wait.
- **e-Timesheet decides the password, our users table the role.** Matched by employee number (migration **0050**,
  `users.employee_no`, unique); an account made before is matched by email and given its number. **Anyone e-Timesheet
  accepts who is not on FA's sheet is opened as a preparer** (owner) — sees only sets they open or are added to.
  `scripts/import-finance-staff.mts` now writes each person's employee number (re-run 2026-12-01, 12 people): OWNER and
  Super Admin = `rule_admin`, Verlify = `finance`; Super Admins see their sheet companies, the two with none see all (owner).
- **The 14 sets FA made under `uat-preparer@` are `jobs.shared_trial`** (0050): every account sees them and works on them
  by role (owner). `watchesJob` passes them for every accountant; new `ownsJob(job, actor)` in `billContext.ts` replaced
  all 33 `job.ownerEmail ===/!==` checks. Sets opened afterwards follow the normal owner/company rules.
- **Trial login off** (owner): `AUTH_TEST_MODE=false`, `AUTH_TEST_EMAIL` / `UAT_ACCESS_CODE` commented out in
  apps/web/.env (old copy `.env.pre-etimesheet`); the login page shows only the e-Timesheet form where it is configured.
  `plainHttpTrial` (session cookie without Secure on an `http://` APP_ORIGIN) now keys on a non-production build instead
  of test mode, else nobody could stay signed in over the LAN link.
- Webapp `93f54e5`, 1,950 tests pass (+9 in `etimesheetSignIn.test.ts`, against a fake e-Timesheet). **Not verified: a
  real e-Timesheet sign-in** (no real password may be typed by Claude) — the owner's first login is the test, including
  whether Node accepts the server's TLS certificate. The owner's own old dev sets (owner `meta22888@…`) are not shared
  trial sets, so an e-Timesheet login under a company email will not see them. **Plain http on the LAN**: real passwords
  cross the office network unencrypted to this laptop until the app moves behind HTTPS.
- **The owner's own login is admin, all companies** (owner): a `users` row by the owner's employee number with a
  placeholder email `<number>@pending.invalid`; the first e-Timesheet login swaps in the real email (`signInEtimesheet`,
  webapp `ab1a6f3`). The same placeholder works for anyone else who must be set up before their first login.
- **Verified live 2026-12-01 by the owner:** a correct e-Timesheet login signs in (Node trusts the server's certificate),
  the placeholder email was replaced by the real `@team.co.th` one with `rule_admin` / all companies kept, and a wrong
  password shows รหัสพนักงานหรือรหัสผ่านไม่ถูกต้อง — so e-Timesheet does answer `authenticated:false`, and the 5-try pause
  counts. The two unknowns below are closed; kept for the record.
- **On-screen ฝ่ายบัญชี → แผนกบัญชี** (owner): 40 strings in 23 webapp files, tests included; 1,951 tests pass.
- **Two stapled invoices were read as one bill — `merge.py` now keeps them apart** (FA's P06595 feedback, 2026-12-01, bill `…-0002`). Two CRC tax
  invoices on consecutive pages, same seller and same date, each printing `หน้าที่ 1/1` and its own NWMIE number. The reader returned page 1 with no
  document number, so no conflict stopped the two-field rule (seller + date) from joining them: the bill kept page 1's money and page 2's number, and
  page 2's 347.00 had no row. New `merge.separate_documents(text_a, text_b)`, read from the **transcripts** (so it works when the model missed a
  number): (1) either page says `หน้าที่ 1/1` / `Page 1 of 1` → complete, never joins; (2) both pages print a labelled document number (≥4 digits,
  ≥6 characters; labels เลขที่… / Invoice No / Receipt Running No / BILL NO; **not** a bare `No.`, so Order No. and house numbers are ignored) and
  share none → different documents. A real continuation repeats its header number and still joins. `eval/test_merge.py` 26 → 43; all 21 model
  suites pass. Not yet re-run on the real P06595 pages. **Still open from the same feedback:** bill `…-0011`, a handwritten cash bill (420) glued
  to the invoice before it as a leftover page — `regions.attach_orphans` attaches a page the reader returned no bill for; a guard for a page with
  its own printed heading was proposed and is **not built** (owner wants its consequences explained first). The two re-uploads that failed
  (`PROVIDER_REQUEST_FAILED`, 30/11 13:43–13:56) predate the model server's current start (16:27) — cause unconfirmed.
- **2026-12-01, later: trial login back on** (FA is still testing and must switch between preparer and finance): `apps/web/.env` restored to the trial
  accounts (`AUTH_TEST_MODE=true`, `AUTH_TEST_EMAIL`, `UAT_ACCESS_CODE`) and `ETIMESHEET_AUTH_URL` commented out, so the login page shows the old buttons
  and no e-Timesheet form. **No code was reverted** — everything is env-driven. To go back to e-Timesheet: copy `.env.etimesheet` over `.env` and restart the
  web app. Sets opened by real e-Timesheet logins are not visible to the `uat-` accounts unless their company matches.
- **2026-12-02: e-Timesheet login back on** (FA asked): `.env.etimesheet` copied over `.env`, web app restarted, login page shows only
  the e-Timesheet form. The trial-login copy is kept as `apps/web/.env.trial` (copy it over `.env` and restart to switch back).
  Same day, owner: **both at once** — `AUTH_TEST_MODE=true`, `AUTH_TEST_EMAIL=uat-preparer@example.com` only, `UAT_ACCESS_CODE` kept,
  `ETIMESHEET_AUTH_URL` kept; the login page shows the e-Timesheet form with the test card below (no code change). Everyone on
  uat-preparer is one person to the set lock and the audit. Remove the three lines when FA's testing ends.
- **2026-12-02: preparers share a project** (owner). Migration **0051** (applied locally): `projects.owner_email` (backfilled
  from the `project.create` audit row; all 26 local projects got one) and `project_members`. The owner alone adds/removes a
  preparer on the project's set list (`ProjectMembersPanel`, actions `project.members` / `project.setMember`); the person
  must have signed in once. **A member sees the project and every set in it, and works on them as a set contributor**
  (bills, uploads, lock) — done by widening `isJobContributor`, so set header, advance and sending stay the set owner's.
  A preparer outside an owned project no longer sees it, and `job.create` refuses `NOT_PROJECT_MEMBER`; a taken project
  code names its owner on สร้างโครงการใหม่. Set-level ผู้ร่วมอัปโหลด unchanged. `app_can_read_job` (RLS) not widened — it never
  counted set contributors either. Webapp `8b41bd3`, 1,964 tests pass. **Not seen in the browser** (no second account).
  FA's trial projects are owned by uat-preparer, so only someone signed in as uat-preparer can add members to them.
- **2026-12-02: บิลเงินสด counts as a receipt** (FA, answers the open R-SLIP-001 question): new rule set
  `docs/rules/2026-12-02-baseline-rules.csv`, R-SLIP-001 `whenMissingAll` gains `cash_bill`. Published locally (superseding
  2026-11-12, 8 regression cases pass), which queued a re-check of 190 bills in sets still with the preparer; sets in review or
  exported keep the rules they were checked with. A cash bill the reader did not tag `cash_bill` still asks for a slip.
  **Found on the way:** the ประกาศใช้ button on /rules/import never sends `supersedes`, so publishing a corrected baseline from
  the screen is refused (same rule ids overlap) — only a script can replace a set today.
- **2026-12-02: a category decides its own document and WHT checks; both admin pages edit a row at a time** (owner).
  `lib/services/categoryRules.ts` builds each category's `required_evidence` rules and `R-WHT-RATE-<cat>` from the
  category; existing rules are matched by category + document so **rule ids (and signed exceptions) never change**.
  `ruleAdminService.ts`: `category.save` writes a new catalog version + a new rule set (live regression cases copied,
  must pass, old set retired) in one transaction; `rules.saveRule` edits any rule that is not category-owned;
  a category CSV upload rebuilds the rules; the rules CSV import refuses category rows that disagree with the
  categories and its ประกาศใช้ now retires the set it fully repeats (refuses by name if it would drop rules) — the
  screen import could never publish before. Admin ค่าแรง (6111500 6112400 6211500 6211801 6281500 6281801) now asks
  for ID card (no waiver) + slip (waiver), same as project — owner's choice; in the repo CSV and live locally
  (set `c17befce…`; diffed: 36 rules unchanged, 12 added). New regression case `tc-admin-labour-no-transfer-slip`.
  Pages: แก้ per row + ดาวน์โหลด CSV on /admin/categories and /rules/import; everything else looks as before.
  A ticked document is required **on its own** (ticking receipt + tax invoice asks for both, not either).
  Webapp `49ef583`, `c761484`, `1034544` (a fresh DB with no rules in force skips the rebuild); 2,002 tests pass. **Not clicked through in a browser** (no rule_admin test login).
  **Before the company-server deploy: download both CSVs from the two pages and commit them to `docs/`** — screen
  edits make the repo files fall behind the database. Trap hit: a one-off tsx script with a raw `pg.Client` reads
  `date` columns as UTC-shifted (one day early); import `packages/db/src/postgresClient.ts` for its type parsers.
- **2026-12-02: no new project could be made after P05797 was deleted by hand** (generic สร้างโครงการไม่สำเร็จ). The id was
  `project-<row count + 1>`: 26 rows after the delete gave `project-27`, which exists → `projects_pkey` (23505). Now
  `nextNumberedId` = highest `project-N` + 1, in both `createProject` and `projectIdFor` (`job.create` with a new code).
  Webapp `62cd1f1`, 2,018 tests pass. **Set ids (`job-N`) fixed the same way** (owner), webapp `bedb8ef`, so deleting a
  set by hand no longer blocks new sets; 834 service tests pass.
- **2026-12-02: สังกัด BU ran off the ป.3 PDF** (FA, set `08-CA-P06945-26110001-01`, already exported so left as is). The ใบเบิก
  prints "สังกัด BG ___ AG/AM/PL/UNIT ___" and the reader kept the labels ("BG GFE AG/AM/PL/UNIT GFE"). Model side:
  `requisition_reader._business_unit` cuts the labels (also when glued to the value), keeps a value once if both blanks
  agree, joins different ones with " / "; prompt now describes the real line. `test_requisition` 30. Model server restarted.
  Webapp `5083676`: every BU print in `evidencePdf.ts` uses `lineToFit` (shrinks to 6 pt, then clips). Sets already read keep
  their BU — fix by hand in หัวฟอร์ม ป.3 before อนุมัติ.
- **2026-12-02: P05797 deleted by hand broke project creation** — new project ids were `project-<count+1>`, so deleting
  `project-15` made the next id collide. Fixed in webapp `62cd1f1` (highest number + 1). Lesson: don't delete rows by hand.
  **ชุดเคลียร์ทั้งหมด got a search box** (`7263f07`, `matchingSets` in `lib/jobs/projectSearch.ts`).
- **A file stayed "อ่านไม่สำเร็จ" over a bill that existed — fixed** (FA, P06595 `ค่าวัสดุ-ไม่มีVAT.pdf`). หยุดอ่าน was pressed 33 s after
  สั่งอ่านใหม่; the reader's answer still landed (Gemini fallback) and filed bill 0045, but the cancel had parked `finalize_source` and nothing
  re-armed it, and สั่งอ่านใหม่ then said NOTHING_TO_RETRY. Now `applyProviderSuccess` re-arms a settled finalizer after every chunk answer, and
  `retry` re-arms a failed finalizer when every chunk already succeeded. The stuck file was repaired through `retry` (audit row carries the preparer's
  email, though Claude ran it). Webapp 1,954 tests pass. **Found in the same check, not fixed:** WHT.pdf / PPV files show 0 pages 0 bills because
  they were แนบไฟล์ onto bills (WHT.pdf onto 0008 **as สลิปโอนเงิน**, which wrongly satisfies the slip rule); discarding the second bill of an
  invoice+receipt pair drops that page from every bill (P06782, P06788); `ค่าวัสดุ-ซีอาร์ซี.pdf` was never re-sent after 30/11.
- **No page drops out of an upload any more** (owner: "the total pages sometimes do not fully come out"). Measured across the local DB: pages in
  no bill all came from **chunks the reader returned 0 bills for** (P06755 24 pages, P06791 23, P06498 5, P06782 3, SP0024 1, P06315 1) — sampled,
  every one a non-bill (ป.3 cover, contract, memo, photos, mailing list, 50 ทวิ, slip), but they vanished from the set and its evidence PDF. The
  model's `attach_orphans` only reaches inside one chunk. Now `finalize_source` calls `extractionService.attachUnlinkedPages`: each such page goes
  onto the nearest active bill of the **same file** (the one before it, else the first after) as **เอกสารแนบ** (`attachment`, which a re-read
  never writes or withdraws); a confirmed receiver goes back to unconfirmed and is re-checked. A file with no bill at all keeps its pages under
  ยังไม่ผูกกับบิล, which now counts only pages on no active bill. Owner declined a "pages the reader found no bill in" note on the bill. Applies to
  files read from now on; old sets are not back-filled.
- **`dedupe.py` no longer compares line items** (P06498 p17: two bills equal on every figure, date, seller and tax id, one line's unit price
  misread 41.49/47.49). `test_dedupe` 10 checks; all model suites pass; model server restarted. Webapp 1,958 tests pass.
- **Evidence pane "ไม่สามารถแสดงตัวอย่างเอกสารได้ · เปิดไฟล์ต้นฉบับ" until a reload** (FA, P06782 bill 0008): `EvidenceViewer` re-drew on
  every new evidence array and never cancelled the running pdf.js render, so two renders hit one canvas. Now keyed on file + page and the
  old render is cancelled (webapp `2842650`). Cause inferred from the code, not reproduced; a dev rebuild mid-load gives the same message.
- **Unknowns for the first live login (closed, see above):** IT's note shows only a success, so a wrong password is *assumed* to come back as
  `authenticated:false`; if it comes back as an HTTP error or HTML instead, FA would see "ติดต่อ e-Timesheet ไม่ได้" and the
  5-try pause never counts. A failed connection now logs `ETIMESHEET_UNAVAILABLE` with the cause code (a certificate code
  names a TLS trust problem). **For the company-server deploy:** a production build sets the session cookie Secure, so it
  needs HTTPS — over plain http nobody stays signed in.

### 2026-11-30 (Thai user manual for FA's UAT)

- **`manual/คู่มือการใช้งาน_TEAM_ADV_Clear.docx`** (40 pages, all three roles, UAT login). Screenshots in `manual/shots/`;
  text and generator in `manual/source/` (`content.cjs` + `sec567.cjs` → `node build.cjs`, needs `npm i docx`). No code changed.
- **Built on a demo set in the local DB:** project `DEMO-MANUAL` (`project-23`), set `01-CA-DEMO-MANUAL-26110001-01` (`job-32`, exported),
  read from `data/samples/บิลเงินสด_ร้านค้า_5ใบ.pdf` with the owner's own accounts. Fake ใบเบิก/memo/slip in `manual/demo-files/`. Delete it only if the owner asks.
- **Driving the webapp headless:** `INVALID_ORIGIN` from anything but `APP_ORIGIN`, and Next dev serves no client JS to `127.0.0.1`.
  The way through is `manual/source/proxy.cjs` (localhost:3100 → :3000, Origin rewritten on writes); Playwright `route.continue`/`route.fetch` header overrides do not work (Origin is browser-owned; multipart file bodies are dropped).
- **Found on arrival: the model server on :8000 was down**, so FA's uploads had been failing; restarted via `start-local.ps1`.

### 2026-11-26 (FA's UAT feedback: slip after approval, ใบเบิก read on เปิดชุดเคลียร์, signer names, Gemini fallback, lost pages and duplicates)

- **Slip after approval** (owner, reverses 2026-09-30): อนุมัติ no longer waits for the transfer slip. After approval a set that moves money
  **either way** (returned to the company, or paid to the employee) waits for the preparer's slip; finance **ยืนยัน** closes it, or sends the slip
  back with a reason. Balance 0 or "rest goes to the next round" closes at อนุมัติ. Derived, not new statuses: `packages/domain/src/settlement.ts`
  (`settlementState`), jobs columns `settlement_confirmed_*`, `return_slip_rejected_*` (migration **0047**, applied to the local DB). Actions
  `finance.confirmSettlement` / `finance.rejectReturnSlip` (route `/api/finance/jobs/[id]/settlement`); `job.attachReturnSlip` allowed until confirmed
  and **left out of the set lock** on purpose (only finance may hold an approved set). The finance queue also lists approved sets whose slip waits (`stage`).
  Excel/PDF still made by finance after อนุมัติ.
- **Approve / export cards** moved to the top of สรุปและอนุมัติ, styled as the one action card (navy edge, big blue button); a WorkList blocker
  with no guidance no longer prints its code (`RETURN_SLIP_MISSING` showed to FA).
- **ป.3 signer names**: six `signer_*` columns + `project_title` (the ใบเบิก's own project name, printed over the project's stored name). ผู้บันทึกรายการ
  defaults to the preparer's `users.name`; ผู้ตรวจสอบ (FA-ACC) is written at อนุมัติ from the approver's name, before the snapshot. PD → ผู้อำนวยการโครงการ,
  MDBU → ผู้จัดการโครงการ (owner). Editable on เปิดชุดเคลียร์ and the ป.3 header form; printed in the PDF (and four of them in the Excel ใบสรุป).
- **ใบเบิก read on เปิดชุดเคลียร์**: choosing the file fills the form's empty boxes (`RequisitionPrefill`, route `/api/advance-requisition/read`) from the
  model server's new **`POST /v1/requisition`** (`src/requisition_reader.py`): **OpenThai 2.1 OCR** (`OPENTHAI_URL`, default `http://192.168.3.181:8010`,
  no lease, printed text only) → **qwen** via the lease picks the fields; Gemini when that fails or reads nothing. Nothing is stored by the read.
  `eval/test_requisition.py` (22). **Not run against the real OpenThai or company server** (unreachable from this laptop).
- **Gemini fallback for bills** (owner: "if any bill reading fails, fall back to Gemini"): `internalWorkerClient.extractWithProvider` re-reads a chunk
  with `x-reader: gemini` when the company or local reading fails **or returns zero bills**. Log `READER_FALLBACK_TO_GEMINI`. Needs the Gemini key and
  data policy on the model server, else the first failure stands.
- **Lost pages, measured in the local DB**: 35 pages in 6 files sat in no bill; **every one was in a chunk the company reader answered with zero bills**
  (e.g. pages 8–30 of one 30-page file) while the file read "succeeded". The zero-bill fallback above is the fix; pages already lost stay lost (re-upload).
- **Duplicates, measured**: one receipt returned twice from one page (same amount/date, same extraction) → two bills. `src/dedupe.py` drops a later
  candidate equal on every identifying field on a shared page (seller name required), after tolls, before attach_orphans. `eval/test_dedupe.py` (9).
- Webapp tests updated for the reversed slip rule; model suites all pass. **Not clicked through in the browser; nothing committed.**
- **2026-11-27, เปิดชุดเคลียร์ (owner):** the ผังหมวด cards are shown only when the preparer has no project yet; otherwise `/api/jobs/create`
  takes the scope from the chosen project (`project.list`), since job.create refuses any other. The ใบเบิก section moved up in their place.
  **เรื่อง is now วัตถุประสงค์** — still the set's `title`, filled from the ใบเบิก's วัตถุประสงค์ในการเดินทาง (`travelPurpose`, added to
  `/v1/requisition`). Existing sets keep their old titles. The ตำแหน่งผู้เบิก list still offers both halves; a wrong half is refused on submit.
- **2026-11-27, project codes accept `_`** (FA's `EB_Admin` was refused with a raw `{"error":"jobCode"}` page): `normalizeJobCode` allows
  `[A-Z0-9_-]`; a malformed code now returns to สร้างโครงการใหม่ with a Thai message instead of JSON. Webapp `ad2ebf3`.
- **2026-11-27, Over** (FA): the requester draws **more than their position's ceiling** by special approval. **A switch, not a position** —
  an `OVER` position was built first on a misreading (`b4db560`, migration 0048) and reverted; **0049** restores the position constraint and
  adds `jobs.advance_over_limit`. The switch sits under ตำแหน่งผู้เบิก on เปิดชุดเคลียร์ and in หัวฟอร์ม ป.3 (saved with บันทึกตำแหน่ง); while on,
  `R-ADVANCE-LIMIT-*` passes, **R-RATIO-120 still applies**, a later round inherits it, and a yellow **Over · เบิกเกินวงเงิน** badge shows beside
  ผังโครงการ on ใบสรุป ป.3 and beside the set number on สรุปและส่งงาน. Webapp `149279f`, `5f480e2`; 0048 and 0049 applied to the local DB.
  Switch seen in the browser on both forms; **the badge not yet seen** (no set had it on). 0047's recorded checksum on the local DB was
  re-recorded after the file was edited post-apply — the company server will apply 0047–0049 fresh.

### 2026-11-25 (trial link for FA over the office LAN)

- IT is busy, so no login or server move yet; FA tries the webapp on this laptop at `http://<laptop LAN IP>:3000`. **Webapp test-mode login has no
  passwords** (anyone could sign in as any email, or any role via `test-google-id-token:email:role`). Added `UAT_ACCESS_CODE`: when set, the test
  credential needs the code (`accessCode` in the body, login page shows a box) and the role claim is ignored. Unset = old behaviour. Webapp, uncommitted;
  tests in `authRoute.test.ts` / `GoogleLogin.test.tsx` pass (run with `--config vitest.workspace.ts --project web`).
- `apps/web/.env` now: `APP_ORIGIN` = the LAN IP (**must be edited and the web app restarted whenever the IP changes**, or saves fail `INVALID_ORIGIN`),
  `AUTH_TEST_EMAIL` = two accounts `uat-preparer@` / `uat-finance@example.com` (created in the local DB), `UAT_ACCESS_CODE`. Old env at `.env.pre-uat`.
  `next.config.ts` gains `allowedDevOrigins`. Model server stays on 127.0.0.1. **To go back to solo use: restore `.env.pre-uat`, restart.**
- Windows Firewall rule for port 3000 needs an admin shell (the laptop is on the Domain profile, not Private).

### 2026-11-23 (status before deploy — read this first)

- **Committed locally, not pushed** (webapp up to `4889bc1`, model side `6139255` + this entry). Webapp 1,928 tests, model 18 suites pass.
- **2026-11-17, not recorded before:** `PageBody` (`components/lifted/primitives.tsx`) gets `gridAutoRows: max-content` — `TableCard` has
  `overflow:hidden`, so auto rows squeezed the cards to the screen and clipped them (ผู้ใช้, หมวดค่าใช้จ่าย, finance queue, projects, set list);
  owner's screenshot confirms the user list now scrolls. **Every on-screen การเงิน became บัญชี** (102 strings, 43 files; owner: the accounting
  department is strict). Still present in `docs/`, `.claude/skills/adv-clear` scripts (may print it into their Excel), and the DB test user's name.
- **To make the laptop current:** restart the model server via `start-local.ps1` (check `gemini=ready`), restart worker/Next, check Gemini credits
  (402 = out), remove and re-upload the failed 17-page toll file.
- **Not verified in the real app:** toll→Gemini routing, release-set button, wording, Admin PDF, Back guard; e2e never run.
- **For the company-server deploy:** push both repos; `npm run db:migrate` (0035–0046 exist only on this laptop's DB); set `GEMINI_*` / `COMPANY_*`
  there (`start-local.ps1` hands over only `GEMINI_*`); `/health` still needs Ollama; company-server speed unmeasured.
- **Open with FA:** ADMIN BU meaning; R-SLIP-001 on cash bills; R-COPY-001 waivable; the three toll-row defaults.
- **Built 2026-11-23 (webapp `8638779`):** ป.3 in FA's confirmed format — header from the set (ADV.No. line, project's own name from
  `Projects.name`, requester, ID No., BU, trip dates; blank when the set holds none), **six signatures** (ผู้บันทึกรายการ / ผู้จัดการโครงการ / DCEO,
  ผู้ตรวจสอบ (FA-ACC) / ผู้อำนวยการโครงการ / CFO, names blank), a ruled **บาท column**, and the company short name bottom-right
  (`companies.short_name`, also replaces the admin form's hard-coded TEAM). **Preparer downloads the evidence PDF** on สรุปและส่งงาน once the set is
  exported (`export.latestPdf`; `fileAccessService` gives owner/contributors the `evidence_pdf` only, never the xlsx). Rendered and checked, not
  exercised on a real export; 1,932 tests pass.

### 2026-11-17 (toll category forced to Gemini; 4-page chunks on the company server; release-set button; finance rules)

- **Category 5223100 is read by Gemini whatever the admin switch says** (owner: the company server cannot read toll tickets). `data/category_rules.json`
  `"forceReader": "gemini"` on the 5223100 entry, read live by `stage2_extract.forced_reader()`, applied in `serving/app.py` `extract()` right after
  `x-reader` is validated; the concurrency slot, log and pipeline all use the overridden reader. `X-Reader` = reader used, new `X-Reader-Requested` = what
  the webapp asked. **If Gemini is not ready the request is refused** (400 `READER_NOT_CONFIGURED`, no fallback, nothing sent to Google) — after a restart
  check the log line `gemini=ready`. `eval/test_forcereader.py` (23). **Restart the model server through `start-local.ps1`.** The webapp still cuts the
  file by the admin provider's chunk size (4 on the company server), which is fine for Gemini.
- **Why a 17-page toll file failed** (`PROVIDER_REQUEST_FAILED`): the reader in force was `ai_server`; a 7-page toll chunk ran ~600 s (toll pages run
  85+ s/page there because looping pages are re-read) and hit `INFERENCE_DEADLINE_S` (504, retried, then `failed_needs_user`). Not credits, not schema.
  The model server's own log was not readable, so the 504 was inferred from DB timings; the webapp logs `LOCAL_VISION_REQUEST_FAILED status= elapsedMs=`.
  **Fix:** `AI_SERVER_MAX_PAGES = 4` in `lib/queue/internalWorkerClient.ts` (`maxPagesFor("ai_server")`); applies to NEW uploads only — remove and re-upload a
  failed file. Do not raise the deadline: the webapp's 660 s client abort leaves ~60 s. **Advice to users:** per file ≤20 pages on the company server (≤30 max,
  ~8 chunks one after another), 30 pages is fine on Gemini (14/chunk), ~14 on the local laptop; split toll-coupon sheets to ~10 pages. Failed read: สั่งอ่านใหม่
  once, else นำไฟล์ออก and re-upload split. Still bare: the webapp maps every non-OK status to `PROVIDER_REQUEST_FAILED` (402/504/too-large not distinguished).
- **A queued re-check can sit behind a long read**: the worker is serial, so a `revalidate_bill` queued by a move waited ~10 min behind that toll chunk —
  the owner saw R-SLIP-001 persist after refresh although the slip role was attached. Not fixed (would need a separate lane for revalidation).
- **เสร็จแล้ว · ปล่อยชุด did nothing**: `SetLockBanner.release()` deleted the lock, but the pointerdown that pressed the button set `active`, and the next
  check-in re-claimed (`claim = wasActive && heldBefore`). Now `release()` clears both and sets `releasedByMe`: the banner turns green
  "คุณปล่อยชุดแล้ว · ชุดนี้ว่าง" with เริ่มแก้อีกครั้ง and stays released. `tests/SetLockBanner.test.tsx` (2).
- **Finance edit rules (for the briefing, read from code):** finance/rule_admin (company-matched) can only OPEN a draft/preparing/ready/returned set and its
  bill table; they cannot edit, confirm, upload or hold the lock (preparer owner/contributor only) and it is not in their queue until sent. In
  `in_finance_review` finance edits and confirms bills, approves or returns; the preparer is locked out. `approved`: finance may export or return it;
  `exported` is final. **Suspected inconsistencies, unchanged:** a watcher can edit a draft's header/advance at service level; finance sees no banner
  explaining why they cannot edit a draft.
- Tests: model server 18 suites pass, webapp 1,928.

### 2026-11-13 (later: narrow-screen review page, Back-button guard, set-page advance commas)

- **Bill review at <=900px wide works**: the cause was one `globals.css` rule (`min-height:100dvh` on `main[data-page=bill-review]`, the only non-lifted
  element) so the page could not scroll and the commit bar sat below the screen. Removed; the stacked panes scroll inside `bill-review-shell` (`SHELL_CSS`),
  the bar stays at the foot, the header no longer overlaps (`BillReviewHeader` ScopedStyles), the bill-list sheet sits above the bar via a measured
  `--commit-bar-h`. The reconfirm note moved into the verdict text so the bar no longer jumps 76→121px. Measured by Opus in the browser at 390/768/1024/1280.
  **Dead CSS:** most of `globals.css` 2314-2336 and 3011-3051 never applies (the unlayered `[data-lifted]{all:revert}` beats `@layer app`).
- **Back button asks before dropping unsaved edits** (sentinel history entry + capture `popstate` in `BillReviewShell`). **Known limit:** a Back that
  jumps 2+ entries (`history.go(-2)`, long-press menu) is not caught — Next switches route before popstate fires; `beforeunload` still covers full loads.
- **Set-page ยอดเงินทดรองจ่าย has commas too** (`AdvanceReceivedForm`; route strips only well-formed grouping, `1,2,3` is refused).
- 1,926 webapp tests pass. Last small fixes (sheet offset, guard hardening, strict commas) were **not re-reviewed by Opus** after the agent applied them.
  Not done: summary page is cramped at 768px (pre-existing).

### 2026-11-13 (webapp: review footer, tax-id display, advance commas, drag-and-drop)

- **Bill review footer** (`BillReviewShell` / `BillFieldsForm` / `ConfirmBillButton`): the "บันทึก N ช่องที่แก้" button moved from the form into the
  commit bar, left of ข้ามไว้ก่อน (React portal into a slot; `BillFieldsForm` gets `saveSlot` + `onDirtyChange`; shown only while edits are unsaved).
  **Confirm is greyed and `confirm()` returns early while edits are unsaved** ("บันทึกช่องที่แก้ก่อนยืนยัน"); เปิดบิลที่ต้องดูถัดไป is a button.
  A confirmed bill with unsaved edits says "บันทึกแล้วต้องยืนยันใหม่" (not shown to finance, whose save needs no reconfirmation).
  **Leaving with unsaved edits asks first**: `beforeunload` plus a document-level click guard (`window.confirm`), one prompt only (`leavingRef`).
  Back/forward and code-driven navigation are still not guarded. `react-dom` has no types installed: one `@ts-expect-error` in `BillFieldsForm`
  (becomes a build error once `@types/react-dom` is added — then delete it).
- **Tax id no longer shown as money**: `isNumericBillField` / `isMoneyBillField` (`packages/domain/src/materialFields.ts`); `ReadEditsPanel` formats
  only money fields at 2 decimals, rates shown as stored; `readEdits.sameReadValue` compares text exactly (a tax id's leading 0 and an address comma now count as edits).
- **เปิดชุดเคลียร์ใหม่: ยอดเงินทดรองจ่าย has thousands commas** (`MoneyInput`, blur-formatted; the create route strips them, contract unchanged).
  `AdvanceReceivedForm` on the set page still has no commas (not done).
- **Dropzone drag-and-drop works** (`UploadBatchPanel`, covers category page, review queue and attach panel) plus a window-level guard so a near-miss drop does not open the PDF.
- Workflow: Opus 5.5 planned, three Sonnet agents built, Opus reviewed three times (first 6 defects, then 4, then a browser check). 1,915 tests pass.
  **Known, not fixed:** bill review breaks at ≤900px wide (pre-existing: the app shell is `overflow:hidden` while `globals.css:3008` expects the page to scroll;
  the bar ends below the screen at 768px); the bar jumps 76→121px at 1024 when the first edit appears on a confirmed bill.

### 2026-11-13 (webapp: the evidence PDF now draws the Admin form, FM-FA-07)

- **Admin sets' ป.3 and ใบรายละเอียด follow `Template\TEAM-แบบฟอร์มชุดเคลียร์ค่าใช้จ่ายดำเนินการ (Admin).pdf`**: ADM.BU line, ADV.No. + "โปรดแนบสำเนา",
  สถานะ box (ป.1,2 / ป.4), 4=(1+2-3), MD BU / กรรมการบริหาร / TEAM, the FA/ACC NAME-DATE box, one frame round the sheet; detail has ใบแนบ and
  ADMIN EXPENSE BU. Admin group headings 5/6/7 now carry the template's "อื่นๆ", "(ป.1 - ป.2)", "(ป.4)" (also in the Excel sheets).
- **Left blank on purpose** (nothing we hold): วันที่เบิกเงินทดรองจ่าย, the **Job No. / ชื่อ / BU line** (names the project a ป.1-2 / ป.4 cost belongs to),
  signatures. **สถานะ is ticked from the form's own groups** (owner, 2026-11-13): ป.1,2 when group 6 holds a figure, ป.4 when group 7 does (`stagesOf`);
  both can be ticked. **Open for FA:** does ADMIN BU mean the requester's BU (we print that)?
- **Project form: withholding now prints negative in the PDF** (summary and detail), so 4=(1+2+3) adds up like the Excel sheets; admin keeps it positive (1+2-3).
  Side money column (advance / รวม / ยอดคงเหลือ) shrinks to fit; a รวม row no longer lands alone at the top of a page; detail headings shrink instead of "…".
- Opus 5.5 reviewed it as an FA user (7 defects, all fixed except the optional สถานะ ticking). **Fixes not re-reviewed**; verified by rendering admin, millions-scale and project sets. 1,883 tests pass.

### 2026-11-12 (webapp: the evidence PDF opens with FA's own forms; next round keeps its number; "ให้บัญชี")

- **Evidence PDF** (`lib/export/evidencePdf.ts`): the ป.3 and ใบรายละเอียด were plain text tables. They are now drawn like FA's references
  (`samples\ทดลอง\1.1` / `1.2`): letterhead + FM-FA-05, the set's facts across the top, account codes outside the left edge, ruled money
  columns, the advance and the foot beside the table, signature block and CASHITER/CF No./BANK boxes; the detail has the yellow header
  on every page, yellow รวม rows, a cyan รวมทั้งสิ้น, short Thai dates (`14 ก.ค. 69`), the expense type only on the category heading.
  Order is ป.3, then รายละเอียด, then the bills (it already was). `PrintedRow.kind` and `PrintedForm.meta` carry what the layout needs;
  the project's own code (P06690) is read from `Projects`, not the set number. Money is shrunk to fit, **never clipped**.
  Admin sets get FM-FA-07 and the กรรมการบริหาร signature; **the rest of the admin form (ใบแนบ, ADMIN BU, สถานะ ป.1/2/4) is not drawn** —
  the template is `Template\TEAM-แบบฟอร์มชุดเคลียร์ค่าใช้จ่ายดำเนินการ (Admin).pdf`. Opus 5.5 reviewed it as an FA user (cut-off totals,
  overprinted code, missing tick glyph, group headings struck by rules — all fixed and re-rendered); **the fixes were not re-reviewed**.
- **A next round keeps the running number of the set it continues** (owner): `…26110002-01` → `…26110002-02`, same month only; another
  month takes the next free number. Migration **0046** puts the round into `jobs_number_key` (applied to the local DB). The round 2
  already in the local DB (`…26110003-02`) is not renumbered.
- The button is **ส่งชุดเคลียร์ให้บัญชี** (owner). Other strings still say ให้การเงิน (`ส่งให้การเงินแล้ว`, `ที่จะส่งให้การเงิน`, ReturnNoteBanner,
  several panels) — only the button and its direct references were changed.

### 2026-11-12 (webapp: merge dialog, header badge, edit marks, and เอกสารแนบ)

- **Merge dialog** asks what to do with the money (owner's choice): `keep` the original's figures (default; right for a ใบกำกับภาษี + its
  ใบเสร็จ) or `sum` them (an item split over several bills). The target list shows `Bill ID · seller · ฿amount`. `sum` adds originalTotal /
  (1) / vatExemptAmount / (2) / (3) / (4) / discount, concatenates line items, records each change as the actor's own `field_edit`, sets
  confidence 1, **re-derives a stale VAT rate** (like an edit) and **refuses mixed currencies** (`MERGE_CURRENCY_MISMATCH`). A donor's
  borrowed figures are not counted twice.
- **Header badge** counts everything the banner lists (rules, signatures, the reader's doubts, a broken equation), so it no longer says
  "อ่านชัดทุกช่อง" over a warning. **Edit marks ("แก้เอง") now survive a re-read**: `loadReadEdits` dropped its "after the latest read"
  cutoff (a re-read keeps edited fields) and instead requires the bill to still hold the value the person left.
- **New document type เอกสารแนบ = evidence role `attachment`**, settable by a person only (organizer checkboxes and the attach panel); a
  re-read never writes or withdraws it. **Deliberately not `other`**: exceptions offer `other` pages as approval evidence. Migration
  **0045** (bill_evidence + upload_batches constraints) **applied to the local DB**; the model contract copies were regenerated and are
  identical (`contract/`, Downloads, webapp `docs/handover/model`). Model side needed no code: `declared_roles` is read live.
- Opus 5.5 reviewed it; fixed: donor double-count, summing across currencies, stale rates after a sum, dialog wording. **Not re-reviewed
  after those fixes.** Webapp 1,878 tests pass. Not clicked through on a real merge.

### 2026-11-12 (webapp: bill numbers have no holes — a freed number is lent on)

- **Owner:** after merging 0002 into 0001 and uploading more, the set read 0001, 0003, 0004, 0005. **Policy reversed**: the spec said a
  cancelled running number is never reused (spec §11). `allocateDisplayIds(job, count, held)` now gives new bills the **lowest numbers no
  ACTIVE bill holds**; the job counter stays a high-water mark. The partial unique index is on active display ids, so this is legal in the
  DB; spec §11, `entities.ts` and the summary-page comment were rewritten, and the merge/split dialogs say so in Thai.
- **Split** gives the split bill's own number to its replacement (splitting 0002 of {1,2,3} leaves {1,2,3,4}). **Undoing a duplicate void**
  whose number was lent meanwhile brings the bill back under the next free number (audit `renumbered`), instead of failing on the index.
- **Not renumbered**: bills that already have a hole (the owner's `…26110002-01` set) keep their numbers; the next upload fills 0002.
- **Known consequence**: one printed number can name two bills over time (a voided 0002 in the audit trail and a live 0002). Everything
  keys on the uuid, so no export mixes them. Opus 5.5 reviewed this; its three bugs/risks were fixed, but **these fixes were not
  re-reviewed**.

### 2026-11-12 (webapp: merge keeps the original; edited fields stop being flagged)

- **Owner's report, bill `…-0003`:** a merge minted a new number with the added pages before the original, ยอดก่อนภาษี came out wrong,
  and "ต้องตรวจอีก" stayed after the preparer had checked and typed. Causes: merge retired both bills and built a new one from the
  first listed, then re-read all pages (replacing checked figures); `updateFields` saved a value but never touched
  `field_confidence`; a stale printed VAT rate (6 for a page that prints 7) kept R-VAT-RATE-001 failing with no field to fix.
- **Merge** (`evidenceService.merge`): the lowest running number (`compareBillNumbers`, by the trailing sequence, not the text) survives with
  its Bill ID and figures; the others are retired into it; its pages first; no re-read; confirmation withdrawn. **If the survivor has no
  clearing amount** (an ID-card/slip page the reader took for a bill) it takes the figures from the first retired bill that has one.
- **Edits**: an edited field gets confidence 1 and loses its `unreadable` mark; `deriveStaleVatRate` only ever corrects a wrong stored
  rate **to 7** when 7% exactly explains the typed (1)/(2) (the rule's own satang maths) — it never clears a rate, because a cleared rate
  switches R-VAT-RATE-001 off. **A re-read keeps every field a person edited, and the whole money group** (so (4) never disagrees with a
  typed (1)).
- **Doubts after confirmation**: `lowConfidenceFields(bill, role)` is empty once the **preparer** has confirmed; finance keeps them. The
  panel says "ผู้จัดทำตรวจแล้ว" instead of claiming the reader was sure.
- **Opus 5.5 review** found and had fixed: the VAT-clearing hole, a merge losing a receipt's money, (4) drifting after a re-read, finance
  losing the doubts, the old "บิลใหม่จะแทนที่ทั้งสองใบ" text, wrong survivor after a month change. **Not done**: the merge target list shows
  Bill IDs only (no seller/amount); the header badge "อ่านชัดทุกช่อง" ignores low-confidence fields (older); `loadReadEdits` drops the
  "แก้เอง" marks after a re-read; one edit after confirming brings every doubt back (by design).
- Webapp 1,853+ tests pass; verified in the code and service tests, **not clicked through on a real merge** (the walkthrough would send pages
  to the reader).

### 2026-11-12 (buyer name: สำนักงานใหญ่ at the end is no longer required or added)

- **Owner:** the trailing สำนักงานใหญ่ is out of the buyer-name check. Webapp `normalizeCompanyName` strips it (tone mark on ใหญ่ optional)
  from both sides before comparing; only the END of the name is forgiven, a suffix-only block is still half-filled, and the tax id is
  still compared exactly. The model's filled-in TEAM `buyerName` therefore **no longer appends it** (`BUYER_IDENTITY["Name"]`); the
  branch stays in `buyerBranch`. This reverses the 2026-10-08 choice, which existed only to satisfy the old exact-name check.
  Expect `buyerName` on the golden key to score *better* (31 of 32 answers are written without it).
- Existing bills keep their stored R-BUYER-001 result until they are re-checked or edited. Opus 5.5 reviewed both halves; its two
  findings (a dropped tone mark regressing, a suffix-only block read as blank) are fixed and tested.

### 2026-11-12 (tolls: the company server's side-by-side ticket table)

- **Measured on the real server, DT10-B (true total 45):** its Typhoon writes two tickets side by side in one `<table>` with values
  behind `<br/>` / cell tags, and the second ticket's number precedes the first's amount. Neither strict parser read it, so the
  reader's own rows were summed — **40**, Qwen having read one 25.00 as 20.00. Also measured: the loop guard fired and the 2000 px
  re-read recovered the page, as on the local path. **DT10-A (coupon sheet) is unread** by this Typhoon at every size — same model,
  same known defect; Gemini is the reader that gets it.
- **`tolls._parse_side_by_side`**, used only when the strict parsers find nothing (or read a page only in part): the i-th number, amount
  and date of one table are one ticket. **Refuses (returns nothing) unless** every label has exactly one value, the three counts agree,
  every `Receipt Running No` label on the page landed in such a table, and a reprint of a ticket agrees on its amount. Refusing sends the
  page to the reader's own rows, capped at 0.45.
- **Its result is capped at 0.45 too** (`source=tickets-side-by-side`): it rests on one real page. Lifting the cap is one line in
  `apply_tolls` once more pages have been seen.
- **A run where one page parsed and another with bills on it did not** is now summed from the reader's rows for the whole run, capped —
  before, the unparsed page's rows were consumed silently at 0.9 (older defect, found by the Opus review).
- Strict `_RUNNING_FLAT` changed to `No(?:\s*[:：])?\s*` (same matches; was quadratic on a long run of spaces, verified by fuzz).
- `eval/test_tolls.py` 78 -> 103. Real DT10-B after the fix: 45.00 at 0.45. **Not re-run on the real server after the second round of
  review fixes** (they cannot touch that page: strict finds nothing there).

### 2026-11-12 (a copy needs its original — and an Opus review of the day's work)

- **Owner: a bill printed สำเนา must have its original attached.** Model side `doctypes.apply_copy_marks` now
  writes **"(สำเนา)" into `documentType`** — a value rewrite, which the 2026-10-31 A4 entry said it would never
  do, so it is bounded: only a mark in the **first 600 characters** (the heading), never when **any page of the
  bill prints ต้นฉบับ/original**, and `COPY_NOT_A_STAMP` gained `ถ่ายสำเนา`, `สำเนาถึง/ส่ง/หนังสือ/สัญญา/ใบอนุญาต`,
  `แนบสำเนา`, `copy paper`, `customer/merchant/bank copy`. Capping is unchanged. **`สำเนาใบกำกับ…` is deliberately
  NOT excluded** — that is how a real copy invoice is headed. Not re-measured on the 138 pages (only the 47
  stored transcripts exist); the review's false-positive cases are in `test_doctypes.py` instead.
- **Webapp**: rule **`R-COPY-001`** (`copy_requires_original`, ruleset `2026-11-12-baseline-rules.csv`, 36 rules),
  new evidence role **`original_document`** ("ต้นฉบับเอกสาร", set by a person only; in the extraction contract
  enum, `SETTABLE_EVIDENCE_ROLES`, the attach panel). Migrations **0043** (`bill_evidence` role + rule type) and
  **0044** (`upload_batches.target_evidence_role` — attaching the original goes through a batch; 0043 alone
  refused it). **Applied to the local DB only**; the new rule set is published locally, `2026-10-04` retired.
  Once an original is attached, `isFullTaxInvoice(…, originalAttached)` grants the VAT credit again.
- **R-COPY-001 is `exception` / `exception_allowed true`, chosen by analogy to R-SLIP-001 — NOT confirmed by
  FA.** Flip to `error` in the CSV if a lost original should not be waivable. Also open with FA: should a copy
  waived by exception stay without VAT credit (today it does).
- **Review fixes**: a re-read neither withdraws nor lets the reader write `original_document`; a person's
  correction of `documentType` (`field_edits`) survives a re-read, otherwise any evidence move would bring a
  false tag back; the lock banner re-claims on activity if this person held the set (two tabs / return from
  idle) and `assertFree` takes the same `for update` as `beat`.
- **Known, left as is**: the tag shows in the GL description / Bill Detail / FM-05 text (L1); the ผังหมวด
  checklist never lists the original as *missing* (`evidenceSchedule` only knows `required_evidence` and
  `conditional_evidence`), so only the failed rule says so (L2); **one** attached original clears the copy check
  for the **whole** bill (L3). The model contract copies (`contract/`, Downloads, webapp `docs/handover`) were
  regenerated and are identical.
- **The other window's `src/tolls.py` / `eval/test_tolls.py` edits were in progress during this work** and are
  not part of these commits.

### 2026-11-12 (a third reader: IT's company AI server)

- **`x-reader: company`** — `src/company_reader.py`. IT's shared server runs Typhoon OCR 1.5 3B and a Qwen 27B
  (`qwen27-vllm`, model name taken from the lease reply). Protocol from IT's own scripts: `POST {MODELCTL_URL}/models/{lease}/acquire`
  (`ttl`, `wait`) -> chat call on `{MODEL_HOST}:{port}/v1/chat/completions` -> `release`. **A lease per call**, released in a
  `finally`. Every guard after the reading runs unchanged, including the re-read at another size on a looped page.
- **Settings** (`serving/config.py`): `MODELCTL_URL`, `MODEL_HOST` (IT's names; defaults are their LAN addresses),
  `COMPANY_STAGE1_LEASE/MODEL`, `COMPANY_STAGE2_LEASE/MODEL`, `COMPANY_STAGE2_EXTRA` (default `enable_thinking: false`, as in IT's
  sample), `COMPANY_LEASE_TTL`, `COMPANY_ACQUIRE_TIMEOUT_S`, `COMPANY_REPEAT_PENALTY` (1.25, not IT's 1.1), `MAX_CONCURRENT_COMPANY` (1).
- **Webapp**: provider `ai_server` ("เซิร์ฟเวอร์ AI บริษัท") in the admin switch; needs no Gemini setting; chunk size 7 until its speed is measured.
  Removing the local option later is one entry in each of: `AiProviderSchema`, `AI_PROVIDERS`, the switch's `OPTIONS`.
- **Opus 5.5 review, applied**: answers checked against the schema *as sent* (no `pattern`); every call under one absolute deadline
  (`until`); lease port validated as an int; non-JSON lease reply and missing `model` handled; model error text never echoed (R18);
  penalty sent as both `repeat_penalty` and `repetition_penalty`; retry is warmer (0.3) and skipped under 30 s left; parser tolerates a
  lone `</think>` and prose around a fence.
- **Not verified**: nothing has run against the real server (unreachable from this laptop on 2026-11-12). Unknown: whether Typhoon is
  served by vLLM or llama.cpp (which penalty name counts), whether `response_format` is enforced, the seconds per page, and whether
  swapping the two leases per page is slow. **Known gaps**: `/health` still returns 503 without Ollama (must change when local is
  removed); `start-local.ps1` hands over only `GEMINI_*`, so a non-default `COMPANY_*` must be set in the model server's own environment.
- `eval/test_company.py` (57). Do not commit the webapp's untracked `test_companyservermodel_api.py` (holds a local sample path).

### 2026-11-10 (owner's review of the TEAM-CM test set)

- **"Can't upload to Gemini" was the Gemini key's prepaid credits running out** — Google answers **402** before
  reading anything. The webapp shows it only as `PROVIDER_REQUEST_FAILED` (that code covers every failed
  answer from the model server); the reason is in the model server's window. Owner declined surfacing it for now.
  The `x-buyer` header for a non-TEAM set was confirmed accepted by the running server on the way.
- **สถานะการอ่าน: the file name opens ตรวจบิล on that file's first active bill** (`firstBillId` on
  `SourceProcessingStatus`, by `display_id`); a file with no bill yet still links to สรุป.
- **Company filter moved to the set list** (`/jobs`, `?company=XX`, chips shown only when the list holds sets
  of more than one company). **โครงการ is one plain list again** — a project can hold sets of several
  companies, so the company belongs to the set. `ProjectSummary.byCompany` removed; `SetSummary.companyId` added.
- **Next-round card says when it opens**: "เมื่อแผนกบัญชีอนุมัติชุดนี้แล้ว ปุ่ม เคลียร์ครั้งถัดไป จะขึ้นที่หน้านี้".
  The flow itself is unchanged (owner, keep after-approval). **Owner: say แผนกบัญชี, not การเงิน** — done on
  this card only; ~79 other UI strings still say การเงิน.
- **An empty ยอดก่อนภาษีมูลค่าเพิ่ม (1) is yellow** (`#fff6cc`, border `#d4a017`) until filled, unless the
  low-confidence warning already applies. No bill in the local DB has an empty (1) — the read fills it — so
  this shows when a person clears it, or on a future read that leaves it blank. Seen in the browser.
- **Answered, not built:** สำเนา is detected (model side, caps documentType and VAT at 0.45 — the "ต้องดู" on
  `…26120001-01-0004`) and a documentType containing สำเนา makes VAT unclaimable, but **nothing requires the
  ต้นฉบับ to be attached.** That would be a new rule.
- **เลือกหมวดอื่น offers 3.6.1 / 3.6.2 / 3.7.1 / 3.7.2** (owner: "I cannot see the selection… do what you think
  most fitted"). Each split category becomes an optgroup of three options, one per vehicle:
  motorcycle/pickup and machinery under .1, passenger car ≤10 seats under .2. **The choice is stored as
  category + `vehicleClass` in one save** (`category.chooseOther` gains an optional `vehicleClass`;
  `VEHICLE_CLASS_NOT_APPLICABLE` on a non-`conditional` category, the upload's rule), and a vehicle change on
  the same category is a decision that re-checks the bill too. **The line is still not stored**: .1 also needs
  VAT on a full tax invoice dated in the set's month, and the dropdown says so under the choice. Every option
  now carries its ป.3 number (`groupByP3`). The 3.x.1 meaning (*VAT claimable*) is unchanged.
  Verified in the browser on job-10 `…-0003`, the owner's Fortuner fuel bill filed under ค่าเช่า: moved to
  3.7.2, `vehicle_class car_le10`, re-check succeeded, the ป.3 shows it on 3.7.2, the bill back to unconfirmed.
- A lock test used a fixed date against the dispatcher's real clock and broke the next day; fixed. Webapp
  **1,835 tests pass**, typecheck and lint clean. Not committed.

### 2026-11-09 (the cover sheet carries the set's own company)

- **FA asked that ใบปะหน้าชุดเคลียร์ (the ป.3 / Admin cover, FM-FA-05) be headed with the set's company.**
  It is produced twice: the **ใบสรุป ป.3** sheet (and FM-FA-05 รายละเอียด) in the workbook, and the
  **first page of the evidence PDF** (`buildPrintedForms`). Both read the single `companyIdentity`
  setting — TEAM on every set, ATT's included.
- **Now `setCompany(tx, jobId)` in `storageExportWorkers.ts`** reads the set's company from `companies`,
  for the heading and also for **รายงานภาษีซื้อ** and the **50 ทวิ draft**, which had the same source and
  would have put TEAM's tax id on another company's filing papers (widened beyond the ask; told the owner).
- **Owner: FA's list for every company, TEAM included** — so TEAM's heading loses the `สำนักงานใหญ่` the
  setting carries, matching FA's own sample. The buyer **check** is unchanged: TEAM still uses the setting.
- Test reads the workbook back for a TEAM and an ATT set. **Not verified in the browser** (needs a fresh
  export). FA's resource folder is `FA_OCR\POC FA\` (templates, 3 sample sheets, policy 88/2568, 8 real
  clearing sets — those not opened).
- **Roles mapped in `scripts/import-finance-staff.mts`** (owner, 2026-11-06): `Verlify` → finance,
  `Super Admin` and `OWNER` (CFO) → rule_admin; re-running now updates roles. Loaded locally: 7 / 5.
- **Shared sets: one editor at a time, a lock on the whole set** (owner chose lock over warning, and whole
  set over per bill — per bill can be added later on top). Migration **`0042`** (`job_locks`, local DB only),
  `lib/services/setLockService.ts`, `lock.beat` / `lock.release`, route `/api/jobs/[jobId]/lock`, and
  `SetLockBanner` mounted in `AppShell` above every `/jobs/<id>` page.
  - Opening a set **claims** it if free; the page checks in every 10 s. The lock lapses after **2 min with no
    check-in** (tab closed, laptop asleep) or **15 min with no click or key**, and is let go on leaving the set
    or pressing **เสร็จแล้ว · ปล่อยชุด**. A plain check-in never claims — a waiting page shows
    **ชุดนี้ว่างแล้ว · เริ่มแก้** and the person must press it, so an empty desk never holds a set.
  - **Enforced in `dispatchAction`**, not only on screen: `SET_REFS` lists every state-changing set action
    and the id it names the set by; a live lock held by someone else refuses with `SET_IN_USE` (Thai in the
    12 forms that map codes). **A new set action must be added to `SET_REFS`.** `job.create` and
    `job.setContributor` are left out on purpose. A free set is not claimed by an action.
  - Who may hold it follows status: owner or contributor (preparer) while draft/preparing/ready/returned,
    a company-matched watcher during finance review and after approval, nobody once exported. So sending
    the set hands it to finance with nothing pressed, and a viewer who could not edit sees who has it.
  - **Contributors may now open and edit bills** (`loadBillContext`); header, advance and sending stay the owner's.
  - Controls are **not greyed out** for the person waiting; their saves are refused with the message.
  - Verified in the browser on job-9 with a temporary second preparer (removed): the bar naming the holder, a
    save refused then accepted after เริ่มแก้, ปล่อยชุด, and the lock let go on leaving the set. **A real second
    login was not used** (one browser session). Webapp **1,834 tests pass**, typecheck and lint clean.

### 2026-11-06 (group 2 built: companies, set numbers, clearing rounds, finance access per company)

- **Owner's answers today:** the round part counts from **01** (01 = first clearing, 02 = second — "they
  are non programmers"); the 120% limit is on the **whole advance** across rounds; a later round
  **inherits the ใบเบิก**; the next round opens only **after finance approves** the one before; the CFO and
  the Corporate Account director (no company on FA's sheet) see **all companies**; login itself is last.
- **Migration `0041`** (webapp): `companies` (FA's 8, public registration only), `jobs.company_id`
  (NOT NULL, default and backfill `'01'` — every earlier set was TEAM's), `number_month`/`number_sequence`
  (unique per company + project + month), `clearing_round`, `previous_job_id` (unique: one next round),
  `original_advance_satang`, `prior_rounds_cleared_satang`, `continues_next_round`; `users.all_companies`
  and `user_companies`; the RLS backstop (`app_can_read_job`, jobs policies) now checks the company too.
  **Applied to the local DB only.**
- **Set number made by the system**: `buildSetNumber` → `01-CA-<project code>-<YY><MM><seq4>-<round2>`,
  Western YY from the set's date. A hand-typed `jobCode` is still accepted by the contract (scripts and
  ~30 fixtures use it) and keeps the old Bill ID; the form no longer offers it. **Bills on a system-numbered
  set are `<set number>-0001`** (`buildSetBillDisplayId`). Admin sets use their project's code in the
  project slot — `AO` once FA sets up the admin project that way (owner's reading, unconfirmed by FA).
- **Rounds**: ป.3/สรุป offers **เคลียร์ส่วนที่เหลือในครั้งถัดไป** in place of the return slip
  (`job.setContinuesNextRound`, preparer only); finance then approves without a slip; once approved, the
  set shows **เคลียร์ครั้งถัดไป** → `/jobs/new?previous=…`, which carries company, project, chart, ADV.No.
  and requester. The new round's advance is what is left (`original − prior`), worked out server-side.
  **120% across rounds** is one function, `clearingCeilingSatang`, used by reconciliation, the
  `ratio_limit` rule, export readiness and the R-RATIO-120 question.
- **The ใบเบิก is read, not copied**: copying the row failed live on `advance_requisitions_document_key`
  (one file, one row). `advance.get` walks `previous_job_id` back to the round that has it.
- **Finance access per company (A11's data half)**: `watchesJob(access, job)` in `billContext.ts` replaces
  every role-only "finance sees it" check (≈25 sites across 13 services, the queue, export, file downloads).
  `scripts/import-finance-staff.mts <xlsx>` loads FA's staff sheet **at run time** (no names or emails in
  git): everyone as `finance`, companies replaced each run, `TCM`→`TEAM-CM`. Loaded locally: 12 people.
  The test DB sets `all_companies` default true so pre-0041 fixtures keep "finance sees every set";
  production's default stays false. **The sheet's Type (OWNER / Super Admin / Verlify) is not mapped yet.**
- **Projects page grouped by company**, with each company's own figures (`ProjectSummary.byCompany`).
- **Buyer per company, both sides.** Webapp: `loadCompanyIdentity(tx, companyId)` — TEAM keeps the
  `companyIdentity` setting (so nothing about a TEAM set changes), others come from `companies`. The worker
  sends `x-buyer` (base64 JSON) **only for non-TEAM sets**. Model: `stage2_extract.REQUEST_BUYER`, a
  context variable set per request in `serving/app.py`; `buyer_identity()`, `buyer_is_named()` and the
  prompt follow it. **For a non-TEAM company the evidence is tax id or name, never the address** — all 8
  share 151 นวลจันทร์. A malformed `x-buyer` is a 400, never read as TEAM. `eval/test_buyer.py` (14).
- **Two bugs found only in the browser**, both fixed: the `company.list` schema had lost a backslash
  (`/^d{2}$/`, every response refused — a contract test now parses the real list), and the requisition copy
  above. **Verified in the browser**: the 8 companies on เปิดชุดเคลียร์, no hand-typed number, projects
  grouped under TEAM, a round 2 opened from job-3 as **`01-CA-TT-26110001-02`** carrying **82,749.73**
  (100,000 − 17,250.27) and round 1's ใบเบิก, and the next-round answer saved. **job-9 is that test round.**
- **Not verified**: a real bill read for a non-TEAM set (the `x-buyer` path end to end), a per-company
  finance login (the 12 staff cannot sign in until login is built), and FA's `AO` admin numbering.
- **Known limits left as they are**: TEAM's buyer evidence still includes the shared address, so in a TEAM
  set a sister company's bill can be stamped TEAM (as before 0041); `BUYER_TAX_ID` rejection in
  certlink/personlink is still TEAM's only. Webapp **1,824 tests**, model **555 checks**. Committed: webapp `06445fd`, model `604827a`; not pushed.

### 2026-11-05 (finance meeting feedback, group 2: decided, not built)

- **A3 — superseded the next day by FA's own format (2026-11-06 entry).** First recorded as `<companyCode>_<projectNumber>_<YYMM>_<001>` (owner, exact format).
  **YYMM is the Western year** (`2611`) — owner's choice, although bill numbers today use the Thai
  year (`6907`). The running `001` is per company + project + month.
  **A bill number becomes `<setNumber>-0001`** (owner's choice): the month is already in the set number.
  Today the set number is typed by hand on เปิดชุดเคลียร์ and `normalizeJobCode` accepts only
  `[A-Z0-9-]`, so the underscore has to be allowed. The bill number comes from
  `buildBillDisplayId` (`<jobCode>-<พ.ศ. YYMM>-<0001>`).
- **Waiting on A2, the company list** (names, tax ids, codes). The owner chose to build the company
  table, the company choice and the numbering together once the list arrives, rather than TEAM-only
  first. Same list will replace the TEAM-only `BUYER_IDENTITY` on this side.
- **2026-11-06 — FA answered, and it supersedes the A3 format above.** The list is
  `Downloads\รายชื่อบริษัท พนักงานบัญชี.xlsx`: **8 companies** (code, short name, tax id, name, address —
  every tax id passes mod-11; codes are 2 digits but some cells are stored as numbers, so pad to 2) and
  **10 accountants + 2 above them** with role (OWNER / Super Admin / `Verlify`) and the companies each
  handles — the A11 access data. The staff sheet's `TCM` **is** `TEAM-CM` (code 15), owner confirmed.
- **The set number is `<code>-CA-<project>-<YY><MM><seq4>-<round2>`**, e.g. `01-CA-P0xxx-26110001-00`.
  Western YY; `seq4` runs per company + project + month and **every clearing takes the next one, rounds
  included** (owner, following FA's own example `…26110002-01` for a second round); `round2` is `00` for the
  first clearing of an advance, `01` for the second. An ฝ่ายบริหาร set puts `AO` where the project number
  goes — owner's reading of FA's example, **not confirmed by FA**: there is no project number on that side.
- **One advance may be cleared in several rounds** (FA: borrowed 100,000, cleared 80,000 then 20,000).
  Owner's choice: the next round is opened **from the earlier set**, carrying company, project, ADV.No.
  and the advance still outstanding; the refund is settled on the last round.
- **A10 — the build FA saw was the one before group 1**, so what they reported is what group 1 fixed.
  Checked on the current build: the bill-review back arrow (`BillReviewHeader`, labelled
  กลับไปตารางบิลของหมวด) **always goes to the category table**, even when the bill was opened from
  ป.3's ตรวจบิล. **Owner: it should go back to the page the bill was opened from — built.**
  `lib/shell/reviewReturn.ts`: the sidebar (on every page) remembers the last page that was not a bill,
  per tab in sessionStorage, and the arrow reads it; stepping bill to bill leaves it alone. Not carried
  on the link, because a bill is reached from a dozen places and `document.referrer` misses soft
  navigation. A page inside a **different** set is refused, and an empty or refused store falls back to
  the category table as before. Label becomes กลับไปหน้าที่เปิดบิลนี้มา when the origin is known.
  Seen in the browser from ป.3 (then next bill) and from ตารางข้อมูลบิล. Webapp **1,813 tests pass**.
- **A3, the label half, done (owner, 2026-11-05):** the Advance number is `ADV.No.` on every screen.
  Only เปิดชุดเคลียร์ said `ADV No.`; the ป.3 header, the set page, the ใบเบิก line and the Excel
  ป.3 header already said `ADV.No.`. Seen in the browser.
- **A11 deferred by the owner**: email login, and which finance user sees which project or set.
  Details to come.

### 2026-10-31 (finance meeting feedback, group 1: A4–A9, A12)

- **A meeting with FA produced 16 items (A1–A16).** Group 1 — the ones needing no further answer — is
  built here; A2/A3 wait on the company list and job-code format, A10 on which build was demoed, A11 on
  the login talk with พี่นพ and an email channel. A1, A13–A16 are not code.
- **A4, model side — a page printed สำเนา caps `documentType` (and `vat` when > 0) at 0.45.**
  `doctypes.copy_marked` / `apply_copy_marks`, run right after `apply_document_types`. **Confidence only (see 2026-11-12: a heading mark now also tags documentType),
  no value rewritten**: the stamp cannot say which document on the page it marks. Excluded phrases were
  measured, not guessed — on the 94 transcripts the word is mostly สำเนาบัตรประชาชน / สำเนาถูกต้อง (ID
  cards) and the toll ticket's กรุณาทำสำเนา. **3 of 47 golden pages flag**, each a real copy label or a form
  printing ต้นฉบับ/สำเนา both. A documentType already saying สำเนา is left alone (the webapp acts on it).
  Runs on both readers. `eval` **541 pass** (+16).
- **A7, webapp — (4) is computed, not read: (1)+(2)−(3) always** (`billService.settleMoney`, both first read
  and re-read). Where the reader's own (4) disagrees, its confidence is capped at 0.45 so it still reaches
  a person. A THB bill stating no VAT, no rate and no withholding takes its total as (1) — **not** when tax
  was withheld, because on a ใบรับเงิน the total may already be the net. The form already recomputed (4)
  on edit; only the read path was wrong.
- **A7, money format.** Excel sheets built from `formatSatang` wrote money as text, so it never showed a
  comma; money columns are now numbers with the form's format (Bill Detail, รายงานภาษีซื้อ, WHT, GL).
  ภาษีหัก ณ ที่จ่าย prints with a minus on ใบรายละเอียด / ใบสรุป ป.3 via a number format — **the stored
  value stays positive**, so `(4)=(1+2-3)` formulas are untouched — and on the ป.3 and table screens
  (`format.deduction`).
- **A8 — ค่ารับรอง needed nothing**: `5274100` is `show_only`, so it is never claimable, never on the
  VAT report, and its VAT moves into the expense line (`vatSplit`). Verified in code, not on a real bill.
  **ค่าเช่ายานพาหนะ is now 3.6.1 / 3.6.2** like fuel: `5224100` → `conditional` in the catalogue CSV and
  `P3_SPLIT_LINES`, so the upload asks the vehicle and a passenger car lands on 3.6.2. **Re-imported into
  the local DB 2026-11-01** through `categoryCatalogImportService` (new version `…-60`), after a diff
  showed the live catalogue and the CSV differed only on 5224100's policy and note.
- **A9 — the workbook is `<jobCode>_GL.xlsx`** (revision stays in the storage path), and the GL sheet is
  styled off FA's sample: Arial title, Verdana 8 bold header, grey with the keyed columns yellow, Verdana
  10 rows, `#,##0.00`, posting date a real `mm-dd-yy` date. The sample's G–I header cells use a theme
  colour that could not be named, so they are unshaded. Downloads now carry the file name
  (`content-disposition: inline`). **All 12 sheets are still in the file** — whether FA wants only GL is
  not established.
- **A5/A6 — fields a person changed from the AI's reading** (`lib/services/readEdits.ts`): read from
  `field_edits`, counting only edits after the bill's latest read, so a re-read clears stale marks. Shown
  as `แก้เอง` + `AI อ่านเป็น …` in the edited colour (`#003b84` on `#e5f1ff`), listed above the form and in
  finance's preview pane, counted per bill (`ต้องดูก่อนอนุมัติ` now includes it) and per set on the queue.
  Low-confidence fields moved from dim amber to the attention ink on a tinted fill. In-app only — the
  meeting agreed email is for returns only.
- **A12** — the menu and page are คิวงานแผนกบัญชี.
- **Verified 2026-11-01 in the browser on the local stack:** คิวงานแผนกบัญชี with the new column; job-6's
  ป.3 prints WHT as −1,484.54 and links 3.6.1/3.6.2 to the rental upload; bill `P0002-6907-0002` shows
  `ผู้จัดทำแก้ค่าที่ AI อ่าน 2 ช่อง` and the edited field in blue; `/api/files` returns the file name.
  **Not exercised in the browser:** a new export (the `_GL` name and GL styling are covered by unit tests
  reading the written workbook back) and the สำเนา guard on a live read. Webapp **1,808 tests pass**.
- **Trap found while verifying:** on 2026-10-31 another Claude session's preview (`webapp/src/server.js`)
  held :3000, so our `next dev` never bound and the worker's ticks got that app's `302 /login`. If the
  worker window prints `tick 302: Found. Redirecting to /login`, check who owns :3000 before debugging auth.
- **Nothing is committed** on either repo.

### 2026-10-08 (the chunk and the slot now follow the reader, because they are bounded by different things)

- **A 10-page file of five (ใบรับเงิน, บัตรประชาชน) pairs is now read in one request, so no pair is cut.**
  `prepareSource` asks `maxPagesFor(providerFrom(deps))` instead of the flat 7: **local stays 7**,
  `gemini_checked` is **14**. Verified against the live setting and the real file with a read-only
  script, no page sent anywhere: `reader gemini_checked · maxPages 14 · chunks 1 · pages 1-10`. It was
  two chunks, 1–7 and 8–10, which is what orphaned the fourth ID card this morning.
- **The cut can never be made safe in general, and that is worth stating plainly.** It happens before
  anything is read, so it lands wherever it lands; to avoid cutting through a document you would have
  to know where documents start, which is what reading tells you. The only honest aim is to cut **less
  often**, and a file that fits one request is never cut at all.
- **14, not 20, and the margin is the retry rather than the average.** Gemini runs 15.4–18.1 s/page
  through this server (measured from this machine's own `extractions` rows), so 14 × 18 ≈ 250 s against
  the 600 s deadline. A page whose transcript loops is read up to three times (`GEMINI_RETRY_READS`),
  ~120 s rather than ~18 s, and **three** such pages in one chunk still lands near 550 s. At 20 pages
  **two** bad pages already breach, and a breach costs the whole chunk.
- **Checked against `MAX_BODY_MB = 40`, which refuses terminally rather than retrying.** The real
  corpus runs 0.23–0.93 MB/page, so 14 pages is ~13 MB at the worst page observed — about 3× headroom.
  Doubling the chunk doubles its bytes, so this is the number to re-check before raising it again.
- **`MAX_CONCURRENT` is now per reader: `MAX_CONCURRENT` (local, 1) and `MAX_CONCURRENT_GEMINI` (4).**
  One number for both meant the Gemini path inherited a ceiling chosen for an 8 GB card. The local
  reader holds the GPU — one stream was 5351 MiB of 8151 on this laptop — while the Gemini reader holds
  **none**: the page is read at Google and only rasterising, the degeneracy check and the guards run
  here. The pools are separate rather than one larger pool so that **a local request can never be
  crowded out by Gemini traffic**. `serving/app.py` keys them off `config.READERS`, so a reader added
  without a limit of its own fails at import rather than with a `KeyError` on the first request.
  Confirmed live: `/health` reports `maxConcurrent 1`, `maxConcurrentGemini 4`.
- **The memory that bounds the Gemini pool is host, not VRAM.** `pipeline.run` rasterises a whole chunk
  up front (`list(load_pages(...))`), so each in-flight request holds its pages: ~6.75 MB per page at
  `TARGET_DIM=1500`, ~95 MB for a 14-page chunk, ~380 MB across four.
- **"Chunk size and concurrency are one change" — said earlier today, and wrong.** A request with no
  slot is refused **immediately** with a retryable **429 `MODEL_BUSY`** (`RETRYABLE_STATUSES` in
  `localVisionProvider.ts` includes it), not queued. So a second chunk is turned away in milliseconds
  and retried later; it never waits out a predecessor and never reaches the 660 s abort. The two are
  independent, and the 660 s figure constrains **one** chunk, not a queue of them.
- **`scripts/check-chunk-split.mts`** (webapp, new): says how the reader in force would cut a document
  already on disk, reading the live `app_settings.aiProvider` and calling `splitPdf` only. Read-only
  and model-free, so the question "how will this file be cut?" costs nothing and ships no ID card
  anywhere to answer it.
- `eval` **525 pass**, webapp **1,794 pass** (+4). One existing webapp test asserted `gemini_checked`
  still split at seven; its real subject was the `x-reader` header and the span was a secondary claim,
  now corrected rather than deleted.
- **Deployed**: both servers restarted through `start-local.ps1` (the only way the model server keeps
  its `GEMINI_*`), `/health` confirming the two pools.
- **Still true, and the reason the morning's work stands:** a file longer than 14 pages is still cut,
  so a pair can still straddle a seam. The difference is that it happens far less often, and when it
  does the move repairs it with no further answer.

### 2026-10-08 (webapp: the re-read now keeps the roles it is best placed to see)

- **A bill is re-read after its evidence changed, which means the model is shown exactly that bill's
  pages and nothing else** — the one condition under which a stapled ID card is obviously the receipt's.
  `persistBillExtraction` replaced the bill's *values* and left `bill_evidence` untouched, so that
  answer was thrown away and a role written at the first read stood for good.
- **This is what made the morning's fix need a person at all.** The move already queued a re-read, the
  re-read already saw the card with its receipt, and its `id_document` went in the bin. With this, the
  move alone fixes it and `evidence.setRoles` becomes the override rather than the only route.
- **Four things it deliberately will not do:**
  - **`primary` is never written or removed** — bill membership belongs to move, split and merge. The
    reader is handed the pages; it does not decide which pages the bill is made of.
  - **`approval_document` and `other` are never withdrawn.** `exceptionService.evidenceOptionsFor`
    selects on exactly those two, so a signed exception may be standing on one of those rows.
  - **A row carrying `role_set_by_email` is never touched, in either direction** — not withdrawn, and
    not re-added once a person removed it. This is what `0040` was for, landed hours earlier.
  - **If the bill's pages changed while the model was answering**, the roles are left alone and the next
    re-read settles them. The values are still taken: they came from pages that were its own when asked.
- **The page mapping is recomputed from the bill's own evidence rows**, not carried in the payload,
  because that is what `providerWorkCoordinator` derived it from. It **cannot** reuse `persistChunk`'s
  `sourcePageStart + chunkPageIndex` arithmetic — a bill's pages are contiguous only until the first
  move leaves a gap.
- **Verified against the live local stack, not only in tests.** The hand-set role on `P0002-6907-0011`
  was deleted to restore exactly what the reader had left, an `extract_bill` task was queued as a move
  writes it, and the real worker and Gemini did the rest: **`id_document` appeared on the card page by
  itself** with `role_set_by_email` null, the checklist went to **2/2**, `R-LABOUR-ID-5122100` cleared,
  and **every figure on the bill came back byte-identical** (seller, 5,154.64 / 154.64 / 5,000.00,
  2026-07-24) — so a re-read is not a coin flip on the money here.
- Webapp **1,790 tests pass** (+7), typecheck and lint clean.
- **The seam itself is untouched and will keep happening.** A 10-page file of five (receipt, ID card)
  pairs is still cut 7/3, so pair 4 still comes out as a one-page bill plus a stray on the next bill —
  the difference is that moving the page now repairs it with no further answer. **Making the file come
  out as 5 bills of 2 pages on the first read needs the chunk size to follow the reader**, measured
  below and not done.
- **Measured while deciding not to do it:** `prepareSource` cuts **every** PDF at
  `LOCAL_VISION_MAX_PAGES = 7` with **no provider check** — this file's note that the 7 applies "only
  when the provider is local" **is wrong**, and has been corrected in the Contract section. Gemini
  through our server runs **15.4–18.1 s/page** on multi-page chunks (from this machine's own
  `extractions` rows), so ~20 pages ≈ 360 s against the 600 s deadline. The blocker is not the deadline
  but **`MAX_CONCURRENT = 1`**: two 20-page chunks queued back to back is ~720 s, past the webapp's
  **660 s** client abort (`FALLBACK_TIMEOUT_MS`). So the chunk size and the concurrency raise are one
  change, not two — which is already first on *Next, in order*.
- **Also found, for whoever deploys:** the worker tick declares `maxDuration = 60` while a 7-page read
  takes 127 s. It works here only because `next dev` ignores it; on Vercel the function would be killed
  mid-read.

### 2026-10-08 (webapp: the ID card was in the bill, and the rule still said it was missing)

- **The owner moved a สำเนาบัตรประชาชน onto its ใบรับเงิน and `R-LABOUR-ID-5122100` went on failing.**
  The move was right and could not have helped: `evidence.move` writes `bill_id` and `sort_order` only,
  so the page arrived carrying the one role it had ever had, `primary`. **No `id_document` row existed
  for that page anywhere** — and `evaluateBill.required_evidence` reads exactly those rows.
- **The cause is the 7-page chunk boundary, and it is ours.** `Sample_ใบรับเงิน_5ชุด.pdf` is 10 pages —
  five (ใบรับเงิน, บัตรประชาชน) pairs — and a local read splits at `LOCAL_VISION_MAX_PAGES = 7`. Pages
  **0–6** and **7–9** went out as separate requests, so the receipt on page 6 and its card on page 7 were
  never in the same chunk and **personlink could not fold them**. Measured in the live DB: the cards on
  pages 1, 3, 5 and 9 all carry `id_document`; page 7 carries `primary` alone. One seam, one miss.
  **Not fixed** — the split is untouched — but it is why a correction has to exist, and it will recur on
  any set whose pairs straddle a multiple of 7.
- **A re-read cannot repair it either, which was the second surprise.** The move queues `extract_bill`
  and it ran (two extractions, seconds after the move), but `persistBillExtraction` rewrites the bill's
  read values and **never touches `bill_evidence`**. Roles are frozen at the first read, permanently.
- **`evidence.setRoles` — a person may now say what a page is**, offered in two places from one action:
  inside ย้าย (a page is moved because the grouping was wrong, and a page grouped wrongly was usually
  described wrongly too), and on its own, because the pages that most need correcting — the
  **กรมทางหลวง coupons of 2026-10-07** — are already on the right bill and never move. Their only escape
  had been to sign an exception stating the bill has no receipt, which is false.
- **It rides inside the move's payload, not as a second request.** The move calls `markUnconfirmed`,
  which bumps **both** bills' versions, so a follow-up call would carry a stale `expectedVersion` and be
  refused every time. One action, one transaction.
- **Six roles are settable, not nine, and this is the load-bearing restriction.**
  `exceptionService.evidenceOptionsFor` selects approval evidence on `approval_document` and `other`, so
  typing either onto any page would undo 2026-10-04, where the bill's own pages stopped being offered
  because *every exception signed in testing pointed at the bill itself*. **`other` is the obvious thing
  to click when unsure** — so this is an ordinary mislabel granting approval standing, not an attack.
  `primary` is out for a different reason: it is not a claim about the document, it records that the
  reader built the bill from that page. Refused by the contract's enum and again on the rows.
- **The answer is the page's whole truth, not a delta**, so one call both adds a role the reader missed
  and removes one it invented. Adding costs **two** inserts: `bill_evidence` is UNIQUE on
  `source_region_id`, so each role owns a region — which is how the reader writes them, and why the
  viewer and the evidence PDF (both grouping by file+page) show no extra page.
- **Migration `0040` records who answered.** Null is the reader's own role, which a re-read may replace;
  an address is a person's, which it must not. `attachSourceEvidence` fills it too, from the file's
  owner — แนบไฟล์'s role is typed by a person, and leaving it null would license the same overwrite.
  **Nothing reads the column yet.** It exists so that teaching the re-read to rewrite roles — the proper
  fix for how this arose — does not erase people's answers on its way past.
- **It queues `revalidate_bill`, never a re-read**: the point of the answer is that it overrules the
  reader. A move carrying one revalidates directly as well, rather than waiting on its own re-read,
  because the person pressed ย้าย precisely to make a rule stop asking.
- **Verified in the browser on `P0002-6907-0011`**, the bill that started this: checklist 1/2 → **2/2**,
  สำเนาบัตรประชาชน **แนบแล้ว**, `R-LABOUR-ID-5122100` gone from the failures, the page listed as
  หน้าบิล / สำเนาบัตรประชาชน, `primary` untouched, the audit carrying both sides, and the bill back to
  unconfirmed as changed evidence should leave it. Webapp **1,783 tests pass** (+23), typecheck clean,
  `0040` applied to the **local** DB.
- **A running `next dev` does not pick this up** — workspace package changes (`@adv/contracts`,
  `@adv/db`) do not hot-reload, and the organizer rendered without the new button until the server was
  restarted. Worth remembering before concluding a webapp change did not work.

### 2026-10-08 (TEAM is named the way the webapp stores it)

- **`buyerName` now carries สำนักงานใหญ่.** The webapp's `R-BUYER-001` compares the field against its
  stored identity for TEAM, whose name ends in สำนักงานใหญ่. We were reading the branch off the page
  into `buyerBranch` and leaving the name without it, so bills **correctly** addressed to TEAM failed
  the rule and the preparer had to append it by hand — the workaround recorded on 2026-09-30, where
  the owner chose no migration on their side.
- **Both halves move together**: the prompt sentence that tells the model which side of the document
  it is reading, and `BUYER_IDENTITY`, which is what fills the field when the page does not name us.
  Written in two places because they answer two different questions; the tax id is still the one that
  settles identity, and it is unchanged.
- `buyerBranch` is untouched — a สาขา or สำนักงานใหญ่ printed beside the name still goes there as well.
- **This will score worse on the golden key, and that is expected, not a regression.** Measured in
  `data/golden/golden.json`: **31 of 32** `buyerName` answers are the name *without* สำนักงานใหญ่ (the
  32nd is the English `… PCL. (Head Office)`), because the key records what the page prints. So the
  field can lose up to 31 of 648 — about 4.8 points, far outside the ±9-field churn band — while being
  *right* for the webapp. **Do not attribute a drop on the next run to anything else before checking
  this field.** Whoever re-scores should decide then whether the key or the rule is the thing to move.
- **It also sits against the prompt's own instruction two lines below it** — *copy whatever the
  customer block actually says*. The suffix is now asserted from `BUYER_IDENTITY` rather than read, so
  this is the webapp's identity string winning over the document. That is the trade the 2026-09-30
  entry chose by hand; this only moves it off the preparer.
- 525 checks pass.

### 2026-10-07 (the Gemini read is asked again when its transcript loops)

- **A coupon sheet came back "อ่านครบ · สร้างบิล 0 ใบ", and the cause was the degeneracy guard, not
  the summing above.** `extract_page` logged
  `gemini page=0 transcript unusable (loop(unique=0.31 compressed=0.10 segments=48))` and reported
  the page bill-free. The instrumented run is unambiguous: **0 candidates reached `apply_tolls`**, so
  nothing merged them away. The read is where the page was lost.
- **`DT10-C…_p206.pdf` prints a monthly calendar grid** — `+ตารางประจำเดือน` is in its own filename —
  and Gemini transcribes the whole of it on **roughly half** of its reads. Both measures land just
  inside the loop region (unique 0.31 against `MAX_REPEAT_RATIO` 0.35, compression 0.10 against
  `MAX_COMPRESSION` 0.12), so the guard is not obviously wrong; the page really is repetitive.
- **The defect this exposed is the one-call path's shape.** On `GEMINI_MODE=one_call` the fields and
  the transcript arrive in one answer, so **a transcript the guard rejects takes correctly-read
  fields down with it** — and unlike the local path, which re-reads at 1300 then 2000 px, that
  branch returned `[], text` with no second attempt. Not coupon-specific: any page whose transcript
  reads as repetitive loses its bills on a coin flip.
- **`config.GEMINI_RETRY_READS = 2`, and here asking again is enough.** Stage 1 is greedy, so the
  local retry has to change the image size to get a different answer; Gemini is not deterministic,
  so the same call is already a fresh sample. Only a loop is retried (`degeneracy.worth_rereading`),
  the deadline is respected exactly as in the local loop, and `0` restores the single read.
  `two_step` is untouched — it reads the transcript on its own and already uses the size-based path.
- **Verified on the real page**, three runs: two read clean, the third logged
  `loop(unique=0.34 …)` then `loop(unique=0.33 …)` and `recovered on read 3, 4490 chars`. All three
  produced one bill at **120.00**, the sheet's true total. A single read was 2 of 4 before.
- **Not caused by the summing change**, which was the first suspicion and is worth writing down:
  that commit touches `tolls.py` (which runs after the read), a log line, tests and this file. The
  same bad read would have returned 0 bills the day before. The two earlier uploads of this page
  simply landed on good reads.
- **The local reader on this sheet returns one row at 1000 baht at confidence 0.9** — `parse_tickets`
  finds two phantom tickets in the Typhoon transcript and sums them. Pre-existing and not from the
  coupon work (that path is the parsed one, uncapped), but it is a confident wrong total and is the
  sharpest argument yet for `gemini_checked` being the provider.
- `eval/test_reader.py` 22 → **29**, total **525**. **Deployed 2026-10-07** — server restarted through `start-local.ps1` (which skips what is already running, so only the model server moved) and both coupon sheets re-uploaded: `bill_count = 1` on each.

### 2026-10-07 (a coupon sheet is one bill, summed — read off the reader's rows, not a third regex)

- **The owner found it in the evidence PDF: one coupon sheet, its page printed four times.** That is
  a symptom of the grouping, not a PDF fault — the book prints each (file, page) once **per bill**,
  and the sheet had produced four bills. Measured in the live DB: `DT10-A…_p202.pdf` is 4 bills,
  25+50+45+25 = **145**, เลขที่ 88/79/98/52; `DT10-C…_p206.pdf` is 4 bills × 30 = **120**,
  เลขที่ 091–094. One page each, both `5223100`, both read by `gemini-3.8-flash:one_call`.
- **The category header was not the problem.** `uploaded_category_id = 5223100` on all three
  extractions, so `tolls.applies` was true and `X-Category-Rule: tolls` was honest. The blocker was
  `parse_tickets`, which knows the EXAT `Receipt Running No :` flat text and the BEM `<td>No.</td>`
  table. A punch-card coupon prints `เลขที่` / `ราคา`, neither of those, so it returned no tickets
  and `apply_tolls` skipped the page — exactly as this file said that morning.
- **Summed from the reader's own rows, not from a third regex.** The reader had already done the
  hard part: four rows, one coupon each, with the printed number, amount and date. Only the
  *grouping* was missing. `_tickets_from_candidates` builds the ticket list out of those rows and
  the existing merge body runs unchanged — same `_runs`, same `_pages`, same regions rebuild, same
  three FA defaults. Writing a `เลขที่`/`ราคา` pattern would have meant inventing a layout from a
  transcript nobody has measured, for numbers already in hand.
- **Identity is still the printed number**, so a coupon photocopied onto the sheet collapses exactly
  as a photocopied ticket does — the rule that made this module worth having.
- **It refuses rather than state a wrong total.** A lone row on the page is left alone (there is
  nothing to sum, and rewriting it would strip the document number and VAT split an ordinary single
  toll receipt read correctly), and one coupon with no readable amount stops the whole sum, because
  a short total reads exactly as authoritative as a right one.
- **Capped at 0.45, under the webapp's `< 0.5` review cut, and this is the load-bearing part.** On
  the local Typhoon path this same sheet reads all four coupons and then invents a fifth
  (เลขที่ 67, ราคา 67). Four visible rows let a reviewer count the sheet; one confident row at
  **212** does not. Summing does not make that read worse, it makes it less visible — so a row
  summed from rows always reaches a person. A row summed from printed tickets stays at 0.9.
  The log line now names which (`source=tickets` / `rows`).
- **Earliest date kept** (owner's call), as the existing rule already does. DT10-A's coupons span
  22 Jan – 21 Feb 2026, so three of its four coupons sit under a date that is not theirs. Coupons
  carry no VAT, so the 2026-10-06 `OUTSIDE_VAT_PERIOD` rule moves no money here. This is one of the
  three merged-row questions still open with FA.
- **`TOLL_MARKERS` carried the same joined-heading defect `doctypes` was fixed for that morning.**
  It held `ใบรับค่าธรรมเนียมผ่านทางหลวงพิเศษ`, which กรมทางหลวง's coupon prints over three lines, so
  the phrase could never match and the page's only hope was `กรมทางหลวง` appearing elsewhere on the
  sheet. Shortened to the contiguous `ใบรับค่าธรรมเนียม`, which matches the long form too. One known
  cost: a non-toll fee receipt filed under `5223100` is now a toll page, and with two or more
  candidates on it could be merged — at 0.45, in front of a reviewer.
- `eval/test_tolls.py` 54 → **78**, total **518**. Fixtures are the two real sheets' own numbers.
- **The four bills already in the DB do not change.** A reader runs once and `processing.retry`
  refuses a file that already succeeded, so the route is **remove the file and upload it again**
  (owner's choice; new Bill IDs). The webapp's own merge would not have summed them —
  `applyLineage` takes `template = contexts[0].bill`, so it inherits the *first* coupon's figures.
- **Deployed and verified end to end through the webapp, 2026-10-07.** Both sheets re-uploaded after
  the restart: `DT10-A…_p202.pdf` → **one bill, 145.00**, 4 line items; `DT10-C…_p206.pdf` →
  **one bill, 120.00**, 4 line items. Both at confidence **0.45** (so both sit in front of a reviewer,
  as designed), `originalDocumentNumber` null with every coupon number in `lineItems`, role `receipt`,
  and **one `bill_evidence` page each** — so the sheet is printed once in the evidence PDF instead of
  four times, which is the complaint that started this.
- **The merged row's date is not stable between reads, and the prediction made from the old read was
  wrong.** DT10-A was expected to land on 2026-01-22 (the earliest of the four coupon dates in the
  13:28 read) and came back **2026-07-25**: Gemini reads the coupon dates differently run to run, and
  `docdate` corrects an impossible year. The *earliest-wins* rule is doing what it says; what varies is
  the dates it is choosing between. Worth remembering before quoting a merged toll date as expected.
- Restarting by hand still drops the Gemini environment — use `start-local.ps1`, which hands
  `GEMINI_*` over and starts only what is not already up.

### 2026-10-07 (webapp: the bill you had to open was the one that would not open)
- **`DOCUMENT_DATE_REQUIRED` crashed ตรวจบิล on any bill with no date.** `reviewService.getBill` — a
  **read** — called `selectEffectiveRules` unguarded. Rules carry effective dates, so that function
  refuses an undated bill, correctly, for validation; from a read it meant the page threw. The date is
  typed **on that very screen**, so the one bill a person had to open was the one bill that would not open.
- **The other two callers already handled it; this one was missed.** `validationService.revalidateIfDated`
  catches the error and returns null; `jobCollaborationService` guards before calling and says so in Thai.
  `getBill` did neither. Same guard now, written where the other two are.
- **The reason travels with the empty list.** New `BillDetail.evidenceScheduleUnavailable`
  (`"document_date_required" | null`): an empty ผังหมวด checklist with nothing said reads as *this bill
  needs no documents*, which is a different and false statement. The strip prints
  ยังตรวจไม่ได้ — ระบุวันที่เอกสารก่อน instead.
- **Found on the highway bills**: five undated bills in job-5, all `5223100`, all from the two คูปองทางด่วน
  sheets. A coupon sheet rarely prints a date per coupon, so null is the honest answer and this will recur.
- Verified in the browser on `P00001-6907-0012`: the bill opens, the strip states the reason, วันที่เอกสาร
  is editable, and saving it runs the existing revalidate which fills the checklist in.
  Webapp **1,760 tests pass** (+3), typecheck clean.

### 2026-10-07 (a toll heading printed on three lines, so it could never have matched)
- **`ใบรับค่าธรรมเนียม` added to `doctypes.HEADING_ROLES` → `receipt`.** กรมทางหลวง's motorway coupon
  carried **no role at all**, so the webapp's `R-SLIP-001` — which fires only when a bill has neither
  receipt nor tax invoice — demanded a **สลิปโอนเงิน** for it, while the EXAT coupons on the same trip
  passed. The owner found it: two toll PDFs, one asking for a slip and one not.
- **The heading is printed over three lines** on `DT10-C…_p206.pdf` — `ใบรับค่าธรรมเนียม` /
  `ผ่านทางหลวงพิเศษ` / `ระหว่างเมือง` — verified by rendering the page, since the PDF is a scan with no
  text layer. **Matching the joined phrase would never have fired**, and a test now asserts exactly
  that. The first line is the only part contiguous in a transcript, and a document headed "receipt for
  a fee" is a receipt whatever the fee was for.
- **The bill's `documentType` field *does* read as one joined phrase**, which is why it looked matchable
  from the database — and is precisely why this module reads the **transcript** instead. That was
  already the stated reason in its docstring; this is the first time it has cost something.
- `eval/test_doctypes.py` +3 (42 → 45), total **494**. **Deployed** — server restarted 2026-10-07 and
  the real file re-read through it: 4 bills, `roles=['receipt']` on every one, `X-Category-Rule: tolls`.
- **A role is written at read time and there is no way to correct one afterwards.** The four coupons
  already in the local DB keep their empty `evidence[]`, and `processing.retry` refuses a file that
  already succeeded (`NOTHING_TO_RETRY`), so สั่งอ่านใหม่ cannot help. The only outs are to **remove the
  file and upload it again** (owner's choice, new Bill IDs) or to **sign an exception stating the bill
  has no receipt — which is false**. Nothing in the action registry can set `bill_evidence.role`:
  `evidence.move` moves pages between bills, and the attach panel sets a role only for a newly attached
  file. **A reader's misclassification should not be escapable only by signing an untrue statement** —
  `evidence.setRoles` is the open fix, deferred by the owner on 2026-10-07.
- **Restarting the model server by hand drops the Gemini environment.** `start-local.ps1` passes
  `GEMINI_*` through the process environment; a plain `uvicorn` line starts with
  `gemini=off (GEMINI_API_KEY is not set)` and, since the webapp is on `gemini_checked`, every read is
  then refused before anything is sent. Export them from `apps/web/.env` first — the log line
  `reader default=local gemini=ready …` is the thing to check after any manual restart.

### 2026-10-07 (the punch-card coupon sheet, read correctly at last — by Gemini)
- **`DT10-A…_p202.pdf` came back right.** Found while looking at something else: the owner uploaded the
  coupon sheet through the webapp on `gemini_checked` and it produced **four bills, 25 + 50 + 45 + 25 =
  145**, เลขที่ **88 / 79 / 98 / 52** — the ground truth this file has carried since 2026-09-03, on both
  the count and the numbers, with **no phantom fifth coupon**.
- **Verified from the extraction record, not from the screen**: `extractions.model =
  gemini-3.8-flash:one_call@gemini-api`, `prompt_version = bill-extraction-v7`, `bill_count = 4`,
  one page. `app_settings.aiProvider = gemini_checked`, so it read through this server and every guard
  ran on its answer.
- **This closes the question phase 03 parked as "3b vs 7b until server hardware exists"**, arriving from
  the accuracy side: the page was named here as *the* concrete test for any bigger vision model, and the
  bigger model passes it. **Typhoon+qwen is unchanged** — the defect stands in full on the local path,
  and the resolution sweep is still not to be re-run.
- **n=1.** Gemini is not deterministic; repeat before quoting this as anything but one run.
- **Toll summing did not fire on it, and that is expected, not a fault.** `tolls.parse_tickets` reads the
  EXAT flat-text and BEM table layouts; a punch-card coupon sheet is neither, so the four coupons stayed
  four rows. Whether FA wants a coupon sheet summed is a separate question from the three already open.
- **Four of the five toll bills have no `documentDate`** (one DT10-A coupon, all four of DT10-C). Coupon
  sheets rarely print a per-coupon date, so null is the honest answer — but it is also what exposed the
  `getBill` crash below.

### 2026-10-07 (webapp: ค่าน้ำมัน — the question that was never asked, so 3.7.1 was unreachable)
- **The owner tried to upload fuel bills by clicking 3.7.1 and found plain text.** The reading behind
  the report was reversed — **3.7 is the link** (`/jobs/<id>/categories/5224200`) and 3.7.1 / 3.7.2 are
  not categories at all: one category, `5224200`, split for display by `vatClaimable` (2026-10-05). The
  empty รหัส column on both sub-lines is the tell.
- **But there was a real defect under it.** `5224200` is the **only `conditional` category** in the
  project chart, and for a conditional category `decideVatClaimable` tests the vehicle *first*: no
  vehicle class → `VEHICLE_CLASS_UNKNOWN` → not claimable. `vehicleClass` was editable **only in
  `BillFieldsForm`**, never at upload — so **every fuel bill landed on 3.7.2 and stayed there** until
  somebody opened the bill and answered. 3.7.1 was effectively unreachable through the upload path.
  Found in the live data: the owner's own fuel bill prints **359.81 VAT**, has no vehicle class, and is
  `vat_claimable = false` — that VAT written off as expense because nobody was asked.
- **The upload now asks ประเภทยานพาหนะ** whenever the category's `vatPolicy` is `conditional`, and
  holds the dropzone until it is answered. The answer rides on the **batch** (`0039`), exactly as the
  attachment target does (`0033`) and for the reason that migration gives: `extractionService` already
  loads SourceFile → UploadBatch → Job at the line where a bill is built, and the worker payload schemas
  are strict and re-parsed by a remote worker. One drop, one vehicle.
- **It is the person's answer, never the model's** — the vehicle is on no receipt. `buildBillRow` takes
  it from the batch; a vehicle class the model reads would still win.
- **`createBatch` refuses a vehicle class on any non-conditional category** (`VEHICLE_CLASS_NOT_APPLICABLE`),
  and the operation-replay check now includes it, so a second drop answered differently is a conflict
  rather than silently filed under the first answer.
- **3.7.1 and 3.7.2 are links**, both to `5224200?upload`, which opens that category's own upload with
  the vehicle question. They are still not categories and never become one: **no account code, no GL
  change, no รายงานภาษีซื้อ change**, and which line a bill lands on is still decided after reading.
- **FA's wording is still open.** "มี VAT / ไม่มี VAT" is not the same split as "ใช้ภาษีซื้อได้ /
  ไม่ใช้ภาษีซื้อ" — a passenger car's receipt prints VAT that is never claimable. Built on the current
  (claimable) labels at the owner's instruction; confirm with FA before renaming the lines.
- Verified in the browser on job-5: both sub-lines link, the dropzone is held until answered, the three
  Thai options come from the existing `VEHICLE_CLASS_TH`. Webapp **1,757 tests pass** (+10), typecheck
  clean. `0039` applied to the **local** DB.

### 2026-10-07 (webapp: a duplicate decision that was saved and shown nowhere)
- **The owner's report — "I pick เป็นสองรายการจริง, type the reason, press บันทึก, nothing happens; go to
  คู่ถัดไป and back and it is all gone" — was not a failed save.** The live database held **7 rows** in
  `duplicate_decisions` for job-5, every one with its typed reason. The writes had always worked.
- **`duplicateService.detect` never looked at what had been decided.** `submissionService` has filtered
  answered pairs for the submit gate all along; detection did not, so the pair came back after every
  answer — indistinguishable from a save that failed. The rule is now written once,
  `duplicatePairKey` in `@adv/domain/duplicates`, and both sides use it.
- **Nothing anywhere displayed `duplicate_decisions`.** New `duplicate.decisions` returns the answers
  that stand, and the panel lists them under the decider: both Bill IDs, what was decided, by whom,
  when, and the reason. For a void it names which side was kept and which was marked the duplicate.
- **The panel never refreshed.** It was rendered with no `onDecided`, and its form state is local — so
  the reason vanished on navigation. It now clears the form and calls `router.refresh()` on success,
  the same pattern the four set-level actions took on 2026-10-05.
- **Two of those 7 rows are the same pair one second apart** — the button stayed pressable while the
  first request was in flight. It now disables and reads กำลังบันทึก…, and the service refuses a second
  answer on a decided pair (`DUPLICATE_ALREADY_DECIDED`) so the double write cannot happen at all.
- **A decision can be taken back** (owner's call, option A of three). `duplicate.reopen` writes a
  `reopened` row beside the original — **nothing is deleted**, the audit keeps both and names what was
  cancelled — and the pair is asked again. The standing answer per pair is the newest row that is not a
  cancellation. Cancelling a void **brings the bill back active and unconfirmed**, so its figures are
  looked at again before they count. Without this a mis-clicked "เก็บทั้งสองใบ" hid a real duplicate for
  good, with the submit gate counting it as settled. **No migration**: `decision` has no check
  constraint, so a third value needed none.
- **The section can be hidden**, and folds itself when there is nothing to answer — the header still
  reads `เหลือ n คู่ · ตัดสินแล้ว n คู่`, so a folded panel is never one with something hidden behind it.
  The toggle is deliberately not remembered (owner's call): a reload shows what is outstanding today.
- Refusals are in Thai per code rather than one sentence for every cause (`FAILURE_TH`), the same
  correction `BillFieldsForm` took on 2026-10-06.
- Verified in the browser on job-5, which is where the 7 rows came from: 6 decided pairs read back,
  one cancelled and re-decided end to end, `audit_events` naming the cancelled decision.
  Webapp **1,747 tests pass** (+18), typecheck clean.

### 2026-10-06 (webapp: the month a set files for, and a header that can be corrected)
- **The export's six blockers now say which one fired.** An unready set threw past `FAILURE_MESSAGES`
  and the panel could only print "สร้างไฟล์ไม่สำเร็จ". `ADVANCE_NOT_RECORDED`, `GL_SPLIT_IMBALANCE`,
  `OVERSPEND_NEEDS_APPROVAL`, `VAT_REPORT_MISMATCH`, `WHT_TABLE_MISMATCH` and
  `WITHHOLDING_RETURN_UNDECIDED` are refusals with Thai wording in `dispatchAction` and `ExportPanel`.
  Confirmed in the browser on job-3, which was failing `VAT_REPORT_MISMATCH`.
- **Why job-3 could not be exported: รายงานภาษีซื้อ takes only bills dated in the set's month, while the
  reconciliation counted every creditable bill.** job-3 is dated 05/10 and all eight of its bills are
  July, so the report totalled 0 against a creditable 255.46 and nothing could resolve it. job-1 and
  job-2 only exported because they had **zero** claimable bills. A set cleared late for earlier-month
  receipts is ordinary, so this would have hit real sets.
- **Owner's answer (option B of three): a bill outside the set's month is not creditable at all.**
  One rule in `decideVatClaimable` — `OUTSIDE_VAT_PERIOD`, tested **last**, so a bill that fails on its
  own merits still says what is wrong with the document. Everything follows from that one place:
  validation stores `vat_creditable = 0` and moves the VAT into `cost_amount_gl`, so the GL stays
  balanced; the report already filtered by month; the two sides now agree. **The consequence is real
  money** — that VAT is never claimed, it becomes expense — and the owner chose it knowingly. Whether
  Thai law lets an earlier month's invoice onto a later report is **still an open FA question**; the
  repo's policy docs give only the filing deadline (ภายในวันที่ 15 ของเดือนถัดไป).
  A document with no date is outside every month, which is what the report already did with it.
- **`VatClaimReason` had never been displayed anywhere**, so the VAT would simply have vanished.
  ตารางข้อมูลบิล now prints **ไม่เครดิต · คนละเดือน** on exactly those rows, and nothing extra elsewhere.
- **`job.updateHeader` — the ป.3 header is editable after the set is opened** (owner's call). Every box
  was typed once on เปิดชุดเคลียร์ or copied off a ใบเบิก and **nothing could change it afterwards**;
  `businessDate` in particular had no control anywhere, so a set opened in the wrong month was stuck.
  Editable: วันที่ของชุด · ชื่อชุด · ADV.No. · ID No. · สังกัด BU · ประเภทเงิน · วันที่ไป · วันที่กลับ.
  **Deliberately not editable**: รหัสชุด (inside every Bill ID already issued), and the project and its
  scope (they decide the chart of accounts and the advance ceiling — changing them is a different set).
  Same hands and same lock as the advance and the position (owner or finance, `expectedVersion`,
  refused once อนุมัติ/ออกเอกสารแล้ว), audit carries **both sides of every field that moved**, and the save
  queues a re-check of every active bill — the month decides which VAT may be credited.
  **Bill IDs already issued keep their month**: `…-6910-0002` stays, because handing out a running
  number twice is worse than numbering that shows when each bill arrived. The form says so before saving.
- **A bill edit on a locked set was discarded in silence** (owner found it, editing job-3 as finance).
  `assertBillEditable` answers `JOB_LOCKED` on an approved set, and the route maps it to **409** — the
  same status a version conflict uses. `BillFieldsForm` branched on the *status*, so a refusal took the
  conflict path: it fetched the server's copy, overwrote every field typed, and called `setMessage(null)`.
  The edit and the reason vanished with nothing on screen. It now branches on the **code** — only
  `VERSION_CONFLICT` is a conflict — and `JOB_LOCKED`, `JOB_LOCKED_FOR_PREPARER`,
  `JOB_NOT_IN_FINANCE_REVIEW`, `EDIT_REASON_REQUIRED`, `BILL_NOT_FOUND` and `INVALID_BILL_PATCH` each
  say so in Thai, with what was typed left alone.
- **The save row was three things on one flex line and they overlapped.** The reason box carried
  `width: 100%` with 12px padding either side and no `box-sizing`, so it measured 26px wider than its
  share and ran under the button at the row's right edge — the same defect the line-items table already
  carries a comment about. The reason now has its own full-width row, with the message and the button
  on a second; a refusal that says *why* needs more room than fits beside a button.
- **Approval is no longer one-way** (owner, 2026-10-06, found while trying to move job-3). `jobUnderReview`
  refused anything that was not `in_finance_review`, so an approved set could be neither returned nor
  corrected: an export the readiness gate refused left it with nothing anyone could press, and a wrong
  figure found after approval had no route back. **Finance may now ส่งกลับผู้จัดทำ an approved set** —
  the same judgement, the same hands, the same note — which undoes the approval and its frozen snapshot.
  The dialog says so there (เปิดชุดกลับให้ผู้จัดทำแก้ / ยกเลิกอนุมัติและส่งกลับผู้จัดทำ) because pressing it
  costs more than one step earlier. **`exported` stays final** (`JOB_EXPORTED`): those files are out, and
  a correction is a new set. Approving still starts only from `in_finance_review`.
- **job-3 moved to July through the UI end to end**, no database write: return → วันที่ของชุด 31/07/2569 →
  7 bills re-checked → ส่งชุดเคลียร์ให้การเงิน → อนุมัติ (new final R03) → **export published**, 8 bills,
  17,250.27. The two creditable bills (112.00 + 143.46 = 255.46) are now in the set's own month, so the
  VAT **is** claimed rather than written off, and the report and the reconciliation agree.
- Webapp **1,729 tests pass** (+20), typecheck clean. The form was exercised in the browser on job-4:
  date moved to July, the warning shown, saved, and both changes recorded in `audit_events`.

### 2026-10-06 (webapp: opening a set — the refusal that never said why)
- **ฝ่ายบริหาร is the Admin form** (`Template/แบบฟอร์มเคลียร์ Adv Admin.xlsx`): 6-xxx accounts, its own
  seven groups and its own advance ceilings by grade (C-Level / DBD·SD / D / AD·SM / M), where โครงการ is
  the ป.3 with 5-xxx and PD / PM / PC. A set's position must come from its scope's half of the table.
- **That refusal always showed the catch-all** "เปิดชุดเคลียร์ไม่สำเร็จ กรุณาตรวจข้อมูลแล้วลองใหม่": the route
  looked for `requesterPosition` at `path[0]`, and the contract's issue path is `["payload", …]`. Now
  `lib/jobs/createJobRefusal.ts`, tested against the contract's real errors.
- **A set must use its project's scope** (`PROJECT_SCOPE_MISMATCH` in `job.create`, owner's call). Nothing
  stopped a โครงการ set inside an ฝ่ายบริหาร project before — the owner was opening one. The form shows
  each project's scope in the dropdown and preselects it when opened from the project's own list (it ships
  no client JS, so it cannot follow the dropdown). `projects.scope` is NOT NULL, so no legacy case.
- Webapp 1,730 tests pass; checked in the browser.
- **จัดการเอกสาร reworked (owner's steps 1 and 2 of 3; drag-and-drop is step 3, not built).** Four bold
  headings and no explanation lines: หมวดค่าใช้จ่าย · จัดกลุ่มหลักฐาน + แยกออกเป็นหลายบิล · ย้ายหลักฐานไปบิลอื่น /
  รวมกับบิลใบอื่นในชุด · ยกเลิกเอกสารที่อัปโหลดผิด. Pages are listed **once each**, with a thumbnail, the file name
  and Thai roles, picked by checkbox — they were listed **per evidence row by raw UUID**, so one page showed
  twice and the move could take its หน้าบิล row and leave its บิลเงินสด row behind. `evidence.move` now also
  takes `evidenceIds` (one transaction; `evidenceId` still works). The organizer was never told when it
  succeeded: a move now re-reads the page, a split/merge opens the bill that replaced the retired one.
  Move/split/merge/discard had **0 uses** in all testing to date.
- **Then the owner's own layout for the middle:** one card, **จัดกลุ่มหลักฐาน**, tick pages, two buttons —
  **แยกหน้าที่เลือกไปบิลใหม่** and **ย้ายหลักฐานไปบิลอื่น / รวมกับบิลใบอื่นในชุด**, the second dropping down a choice
  of bill. Some pages ticked = move (both IDs kept, no dialog); every page ticked = that whole bill, so it is
  a **merge** (confirmed first, both IDs retired). Merge is now with one bill at a time.
- **Then down to one cancel, reading the same selection** (owner, 2026-10-06). **ลบบิลนี้ถาวร dropped** —
  `bill.discard` already takes the bill off every form and export, and the only thing delete added was
  erasing the row. **ยกเลิกไฟล์ที่อัปโหลด dropped** — it is `source.discard`, which voids the file's bills but,
  unlike **นำไฟล์ออก** on สถานะการอ่าน, leaves the file listed, does not stop a read still running and does not
  detach the file's pages from other bills; two features for one intent, and the weaker one was here.
  **ยกเลิกบิลนี้** is now a third button beside แยก and ย้าย/รวม, enabled only when **every** page is ticked
  (a partial tick says so rather than sitting dead), then reason + typed Bill ID as before. `DiscardBillPanel`
  deleted. `bill.delete` / `bill.deleteMany` / `source.discard` are left in the backend but are now
  **unreachable from any screen** — BillsTable's bulk delete needs `deletable`, which no page passes.
  **The audit survives a permanent delete**: `audit_events` has no foreign keys and the row is written
  before the erase. Webapp 1,736 tests pass; checked in the browser on job-3 (nothing submitted).
- **Then those three were removed properly** (owner, 2026-10-06): `bill.delete`, `bill.deleteMany` and
  `source.discard` are gone from the contracts, the registry, `MUTATION_ROLES`, `BROWSER_ACTIONS`, the
  dispatcher, `duplicateService` (with its `erase()` helper) and `BillsTable`, which loses the `deletable`
  mode nothing passed. `bill.discard` — the one cancel — stays. **No migration and no data touched**: these
  only ever deleted on request.
- **`gemini` (Gemini ตรง) removed as well.** Both readers now go through our model server, so the webapp
  never calls Google itself: `AI_PROVIDERS` is `["local", "gemini_checked"]`, the switch has two cards, and
  `extractorFrom` plus the `extractor` dep are gone from the queue. **`AI_PROVIDER` now defaults to `local`,
  not `gemini`** — the old default is no longer a valid value, and local is the safer one. The stored
  setting was already `gemini_checked`, so nothing moved; a stored `gemini` would fall back to the env.
  The data-policy declaration is still demanded, in the two places that matter — `settingsService`
  before the reader can be chosen, and `serving/config.gemini_unready` where Google is actually called.
  `extractChunkBills` stays for `npm run predict:extraction` / `extract:samples`, and the advance-requisition
  reader still shares its helpers. Webapp **1,707 tests pass** (29 fewer: the removed features' own tests);
  checked in the browser on /admin/reader and job-3, with a clean console.

### 2026-10-05 (later — Gemini reads behind our checks: 88.4% on the golden key)
- **Owner's decision: Gemini goes through this server, not around it.** `x-reader: gemini` (sent by the
  webapp's new admin choice "Gemini + ตัวตรวจของเรา", provider `gemini_checked`) has
  `src/gemini_reader.py` read each page; merge, certlink, personlink, slips, tolls, regions, doctypes,
  payee, docdate and arith then run on its answer exactly as on Typhoon+qwen's. Only the page image and
  our own prompt leave the machine. `READER` defaults to `local`; an unknown `x-reader` is a 400; Gemini
  without a key or a `GEMINI_DATA_POLICY` declaration is refused before anything is sent.
- **Measured through `serving/pipeline.run` on all 34 golden pages** (`eval/harness.run_served`, new —
  `run_cases` stops at `assemble` and never saw slips/payee/doctypes/docdate), reference date pinned to
  2026-07-31: **`one_call` 88.4% (573/648)**, every page one bill. `two_step` scored 77.2%, and its plain
  transcription tripped Google's RECITATION filter on 3 of 34 pages — intermittently, the same pages
  read fine when asked again. `GEMINI_MODE` defaults to `one_call`; RECITATION is now retried.
- **Three things were found on the way, two of them ours:**
  1. With our stage-2 prompt Gemini put a page's single total only in `clearingAmount` (originalTotal
     68%). One sentence in the one-call prompt — the webapp's own rule 9h — took it to 94%. Gemini-only;
     the local prompt is untouched.
  2. **`clean_document_number` was throwing away correct numbers** whose label sat in the previous table
     cell, in Markdown bold, or was `เลขที่เอกสาร` / `เลขที่ใบเสร็จ` / `№`. It now ignores tags, pipes and
     asterisks and knows those labels: originalDocumentNumber 61% → 82%. **This touches the local path**,
     so it was A/B'd on one set of qwen answers over the cached golden transcripts, old rule against new:
     24 unchanged, **3 gained, 0 lost**, 1 blank became a wrong number (clr-p036, a reference number the
     model picked; the scorer counted the blank wrong too).
  The local models through the served path, docdate live and the old number rule: **76.4%** — the same as
  the 76.7% on record, so docdate costs local nothing; with the number fix, ~76.9% by the A/B above.
  3. `src/docdate.py` (new): a year the set cannot have, day and month kept, confidence capped at 0.45 —
     documentDate 100% on Gemini (51.5% direct).
- **Still below Gemini-direct, and why:** payeeType 72% — the golden key calls the 5-bill shops `company`
  where our stage-2 prompt says an unregistered ร้าน is `individual`; a policy question, not a read error.
  amountBeforeVat 53% — both prompts say null when no subtotal is printed and the key expects one.
- Gemini is not deterministic (no temperature any more): three runs of the same mode moved by 1–2 points
  with the fixes landing between them. Treat 87–88% as the figure.
- 491 checks (+19 docdate, +22 reader, +12 docnumber). Webapp: provider `gemini_checked`, `x-reader`
  header, three-way admin switch, `start-local.ps1` hands `GEMINI_*` to the model server through the
  process environment (never a command line); 1,726 tests pass.

### 2026-10-05 (Gemini 3.8 Flash measured on the golden key — 81.5% against local 76.7%)
- **Owner approved sending the 34 golden pages to Google** (`GEMINI_DATA_POLICY=no_training`; whether the
  key's project has active billing — which is what actually stops training — is unverified). Read one page
  per request through the webapp's own `extractChunkBills`, category context `5211100` as its predict
  script sends, scored by their `scoreExtraction.ts` via `eval/harness.py`'s unchanged adapter. Raw
  responses in `eval/results-gemini/` (gitignored, like `eval/results/`). Local baseline re-scored the same
  day from `eval/results/prediction.json`: 76.7% (497/648), as on record.
- **Gemini 81.5% (528/648)**, one candidate on all 34 pages, median 19.6 s/page at 4 in flight. Far better
  on sellerName 65 vs 27, sellerAddress 76 vs 18, originalDocumentNumber 93 vs 54, documentBookNumber 95 vs
  71, clearingAmount 96 vs 74, vat 100 vs 77. Handwritten 70.6 vs 74.3 and cash_bill 68.1 vs 74.4 — worse.
- **77 of its 120 misses are four systematic patterns, all guard-shaped:** documentDate has the right day and
  month and a wrong year (2019–2024 for 2026) on 15 of 16 misses — a two-digit พ.ศ. read as something else;
  amountBeforeVat is null wherever the page prints no pre-VAT figure (16), because its prompt says never
  compute; payeeType null on 9 (its prompt says leave null; our `payee.py` decides these); buyer name/address
  copied as abbreviated (`บ.ทีม`, `ถ.`, `กรุงเทพฯ`) on 36 — and the buyer is always TEAM.
- Its confidence is not predictive: the 0.80–0.95 band is 42% right, below the <0.50 band's 79%.
- `temperature: 0` removed from both Gemini calls — 3.8 Flash lists it as a deprecated parameter to strip.
  `GEMINI_MODEL=gemini-3.8-flash` set in the webapp's `.env` (GA 2026-09-02). The webapp's code default
  stays `gemini-3.6-flash`, which does exist — it was measured on 2026-08-21 (`billExtractionSchema.test`).
- **Caveat:** single clean pages, one bill each. Production sends 20-page chunks, and none of slips /
  personlink / tolls / certlink / doctypes run on the Gemini path, so a real set will differ by more than
  this score shows.

### 2026-10-04 (webapp: exceptions, file removal, return note, reader switch — owner's four decisions)
- **A signed exception now stands while its rule keeps asking.** It used to be tied to the bill version,
  so any edit voided it — bill 0002's R-SLIP-001 was signed **6 times**. The open page did not know, so
  ยืนยัน failed with "โปรดโหลดหน้าใหม่": that was the "manual refresh" complaint. Edits now re-check the
  bill **inside the save** (was queued), and the review screen re-reads itself after save/sign/confirm.
- **R-RATIO-120 is judged against the set total, live.** It was evaluated per bill at each bill's last
  check, so which bills "carried" it was arbitrary ("มีผลกับบิล 1 ใบ"). An answer records the total it
  approved (`exceptions.approved_total_satang`) and is asked again only if the set grows past it.
- **Export no longer refuses an approved overspend.** `OVERSPEND_NEEDS_APPROVAL` ignored the signed
  R-RATIO-120, so any set over 120% could be approved and then never exported. job-2 (146.7%) was one.
- **Approval evidence must be an approval document** (role เอกสารอนุมัติ/อื่น ๆ) in the set, enforced in
  the service. Every exception signed in testing pointed at the bill's own PDF. The per-bill checkbox bug
  (all pages of one PDF ticking together) was the same root: options keyed by file, listed by page.
  Approvals can be attached from inside both forms; signed answers are shown back afterwards.
- **Named approvers removed** from R-SLIP-001: new `docs/rules/2026-10-04-baseline-rules.csv`
  (one line differs), published locally superseding 2026-09-06 (retired, not deleted).
- **สถานะการอ่าน: นำไฟล์ออก** (`processing.remove`) voids the file's bills, detaches pages it added to
  other bills, stops its reading, and clears the `PROCESSING_FAILED` blocker that used to hold a set
  forever. Soft — `source_files.removed_*`. The five per-page "actions" there were plain text; replaced
  with real สั่งอ่านใหม่ / นำไฟล์ออก.
- **Finance's return note reaches the preparer** (banner on ป.3 and สรุป, note on the list row). It had
  only ever been written to `audit_events`.
- **Local ↔ Gemini is an admin switch** (`/admin/reader`, `app_settings.aiProvider`), read every tick, no
  restart; `AI_PROVIDER` stays the default. Gemini still needs `GEMINI_API_KEY` + `GEMINI_DATA_POLICY`
  in `apps/web/.env` — **not set yet**. Gemini bypasses every guard on our model side.
- Migration `0038` applied to the **local** DB. `TableRepository.insert` no longer reads the whole table
  before each row (rule_results was scanned once per rule per check).
- R-RATIO-120 answers written before `set_level` existed no longer count, on screen or in the workbook,
  so job-2 must sign its 120% approval once more, this time with an approval file.
- Webapp: **1,705 tests pass** (was 1,683), typecheck clean. Not committed; branch `claude/workflow-cleanup`.
- **2026-10-05 follow-up:** the approval forms' upload offered the full role list, so a file could be
  filed as สลิปโอนเงิน and then refused as the approval ("ไฟล์หลักฐานต้องเป็นเอกสารอนุมัติ…"). Both forms
  now attach as เอกสารอนุมัติ with no choice (`AttachEvidencePanel.fixedRole`), and send only ticked
  files the list still offers.
- **2026-10-05:** finance's "อ่านเหตุผล" was plain text and its preview pane showed no reason. It now
  links to `?bill=…#open-bill`, and the pane lists the bill's signed answers (reason, approver, file,
  who/when), and a link to the set's 120% approval (`#set-exceptions`). Approver and reason sit on
  two labelled lines (`ผู้อนุมัติ:` / `เหตุผล:`) — run together, a reason of "-" was unreadable. (The
  120% approval was briefly printed inline in the pane too; owner asked for it undone.)
- **2026-10-05:** the four set-level actions — ส่งชุดเคลียร์ให้การเงิน, ส่งกลับผู้จัดทำ, อนุมัติ, สร้างไฟล์ส่งออก —
  updated only their own box, so the status and the next step (e.g. the export panel after approval)
  needed F5. Each now calls `router.refresh()` on success. `e2e/finance-review.spec.ts` asserts the
  refreshed page state instead of the vanished boxes' messages; **e2e not run** (it writes to the DB).
- **2026-10-05:** the evidence PDF printed one page per `bill_evidence` row, and a page carries a row per
  role (`primary` + `cash_bill`, or `primary` + `receipt` + `tax_invoice`) — job-2's book had 23 evidence
  pages for 14. `evidencePdf.ts` now prints each (file, page) once per bill, the rule the ตรวจบิล viewer
  already used; rebuilt in memory from job-2: 14. And `registerFile` refuses the same content (sha256)
  attached to the same bill twice, counting files not yet filed (`ALREADY_ATTACHED_TO_BILL`, shown as
  "ไฟล์นี้แนบกับบิลนี้แล้ว"). The double slip already on job-2 bill 0002 was left for the owner to remove.
  Webapp after all 2026-10-05 changes: **1,713 tests pass**, typecheck clean, still uncommitted. Answers signed before 2026-10-04
  still show the bill's own PDF as their "evidence" — they stand, and finance can now see that.
- **2026-10-05: ค่าน้ำมัน prints as 3.7.1 / 3.7.2** (owner's four answers: split by *claimed* VAT, project
  form only, vehicle type stays optional, screens too). 3.7 stays as a heading with no money; 3.7.1
  `ค่าน้ำมัน (ใช้ภาษีซื้อได้)` takes bills whose stored `vatClaimable` is true, 3.7.2 `(ไม่ใช้ภาษีซื้อ)` the rest —
  including a passenger car's receipt that prints VAT, and any bill whose ประเภทยานพาหนะ was left blank.
  One rule (`P3_SPLIT_LINES` in `packages/domain/src/p3Form.ts`) feeds the ใบสรุป and ใบรายละเอียด sheets, the
  PDF's printed forms, the ป.3 page and สรุปและส่งงาน's แยกตามหมวด; reconciliation gains `lineTotals`. No
  category added, so GL and รายงานภาษีซื้อ are unchanged. Webapp **1,724 tests pass**.
- **Answered 2026-10-05:** job-3's "missing" exception reason was never there — all 7 bills are
  receipts/tax invoices and pass every rule; R-SLIP-001 only fires with neither receipt nor tax invoice.
  หัก ณ ที่จ่าย is in the export: column (3) of ใบสรุป/ใบรายละเอียด, `WHT ภงด.3`, `WHT ภงด.53`, `50 ทวิ (ร่าง)`.
  The summary page described the workbook as "4 ชีต", made "when the set is sent"; it is 12 sheets, made by
  finance after approval — corrected.
- **Open for FA:** R-SLIP-001 fires on every บิลเงินสด — does a cash purchase paid at the counter need a
  transfer slip? The policy text groups ร้านค้า/บุคคลธรรมดา with "+ หลักฐานการโอนเงิน".

### 2026-10-02 (webapp: the review flow stops dead-ending)
- After an upload the page goes to สถานะการอ่าน; failures say why in Thai with อัปโหลดใหม่ / นำออก
  (`4bd675a`). สถานะการอ่าน's header now refreshes while files are read (`1db5cb6`).
- **"ยอดไม่ตรง" asks "ยอดที่จ่ายจริงคือเท่าไร?"** (`0bfa778`): the calculated (4) with the amount withheld,
  or "ไม่ได้หักภาษี ณ ที่จ่าย" when the gap is exactly (3). No skip and no exception, on purpose: send and
  export test the same equation. The real case was a receipt's gross in (4) with 3% WHT read — the
  model's `clearingAmount` equalled `originalTotal`, the ใบรับเงิน-vs-receipt ambiguity noted in
  Domain facts. Whether WHT was actually withheld is the preparer's to say; the form now asks.

### 2026-09-30 (the webapp moves off Supabase onto this laptop)
- **Owner's decision: develop fully local now; deploy later to the company server**, which can be
  reached from outside; whether the frontend goes on Vercel waits on the owner confirming that bill
  data rendered on Vercel is acceptable. No real users exist yet, so the local database starts clean.
- **Why now:** from the office network the Supabase pooler's ports 5432 and 6543 time out on every
  address while HTTPS to the same project answers — every page crashed with *Connection terminated
  due to connection timeout*. Not idle time; the network.
- Webapp `31ab0f0`: `STORAGE_MODE=local` puts files under `LOCAL_STORAGE_ROOT`, uploads go to a
  same-origin HMAC-signed `/api/storage/object`, `/api/files` answers with the bytes. PostgreSQL 17
  (the test suite's PGlite is 17.5). `npm run db:create`, `db:migrate`, `bootstrap`, then
  `npm run start:local` starts Ollama, **this repo's model server**, the web app and the queue worker.
  Steps: `team-adv-clear/docs/operations/local-setup.md`.
- **The P06690 set with real ID cards still sits in Supabase (Singapore).** Delete it once local runs.
- **Local runs, verified end to end the same day** on the 5-bill บิลเงินสด sample: upload → worker →
  this model server (5 bills, ~4 min) → rules → exceptions → confirm → send → finance approve →
  export → download, every file on disk. Test accounts `meta22888@` (preparer), `+finance@`, `+admin@`.
- **Export had never worked through the Next server** (webapp `0a37485`): Turbopack rewrote the Thai
  font's `require.resolve` into a virtual `[project]/…` id; the unit tests passed only because they run
  without Turbopack. Probably broken on Vercel too — unverified.
- **R-BUYER-001 fails bills correctly addressed to TEAM** when the model puts สำนักงานใหญ่ in
  `buyerBranch` rather than the name: the stored identity's name ends in สำนักงานใหญ่. Owner's call: no
  migration; the preparer adds it to the name.
- **Money owed back now holds approval until its slip is attached** (webapp `6d64d41`, owner's option B):
  the slip may come before or after sending; finance cannot approve without it. **Open question for
  FA:** policy says the balance goes back "ภายในวันทำการถัดไป" — after what (clearing, sending,
  approval)? The answer may move this to a send-time requirement. Migration `0037` is applied to the
  **local** database only; Supabase never got it.

### 2026-09-29 (webapp workflow cleanup — and the category header was never arriving)
- **`x-category-id` never reached the model for a project upload.** The live catalogue's project ids
  are `P-5274100`; the provider sends only an all-digit value, so every project read went out with
  no header — `category_rules.json` and toll summing never fired from the webapp. The "59/59 digits"
  check had been run against the CSV, not the database. Fixed in the webapp (`6ade86d`): the queued
  read now carries the category's `account_code`. Live on the local dev server (inline worker);
  **Vercel is not redeployed**. Any accuracy measured *through the webapp* before this was measured
  without category rules.
- Webapp, branch `claude/workflow-cleanup` (commit `315fbde`), owner-approved: steps in work order,
  one `ตรวจบิล` entry that opens the first unconfirmed bill, set-wide next/previous, header facts
  edited once on the ป.3, **R-RATIO-120 answered once per set**, the summary's bulk permanent delete
  removed, bill review as a 50/50 two-pane (form 350 → 688 px at 1440). 1648 unit tests pass.
- **Model-side guards (plan step 4) measured on the 34 golden predictions, not built:** seller read
  as TEAM — 1 case, and name similarity cannot separate it (two genuine sellers score 0.57–0.58
  against TEAM's name, the bad one 0.54); a printed label as a value (`BOOK NO.`) — 0 cases on the
  golden key, 2 seen only in the webapp's own run; an impossible date (2029) — 1 case. At most 1–2
  fields of 648, inside the churn. Waiting on the owner.
- The webapp's `.env` points at the **production** Supabase, and Playwright's own dev server reads
  it too — so the E2E suite would write into live data. It was not run.

### 2026-09-25 (the 5090 concurrency question, answered — and it is compute, not VRAM)
- **The 2026-09-18 flat result was the config, exactly as suspected.** With `OLLAMA_NUM_PARALLEL=5`
  set and confirmed, throughput is no longer flat. **That entry's "cause not established" is now
  resolved, and its ~10.4 pages/min must not be quoted as anything.**
- **Measured, RTX 5090, 30 pages per level, 0 errors at every level:**

  | in flight | 1 | 2 | 3 | 4 | 5 | 6 | 8 |
  |---|---|---|---|---|---|---|---|
  | pages/min | 9.7 | 12.6 | 12.5 | 14.8 | 14.0 | 15.1 | 16.7 |
  | per page avg (s) | 6.2 | 9.4 | 14.3 | 15.6 | 21.0 | 23.0 | 27.2 |
  | per page p95 (s) | 7.1 | 12.0 | 17.9 | 21.1 | 25.9 | 30.0 | 35.3 |
  | peak VRAM (GB) | 20.8 | 20.7 | 20.7 | 20.7 | 20.7 | 20.7 | 20.7 |

- **Parallelism works and scales badly: 8× the requests buys 1.7× the throughput.** Throughput
  plateaus at 15–17 pages/min while per-page latency climbs nearly linearly. Above 5 in flight the
  extra pages simply wait in Ollama's queue, which is what `NUM_PARALLEL=5` means.
- **VRAM is flat at 20.7 GB of 32 at every level. This is the load-bearing number.** The card is
  **compute-bound, not memory-bound**, which inverts the procurement advice this file has carried
  since 2026-09-15. A bigger card buys little; **a second card or a second box scales nearly
  linearly. Scale out, not up.**
- **Four in flight is the operating point**, not eight: 14.8 pages/min at 15.6 s/page against
  16.7 at 27.2 s. The last 13% of throughput costs 74% more latency.
- **The deadline is not a constraint for us.** The notebook's `40-page chunk` column shows only 3
  such chunks fitting 600 s, but their code sends the local provider **7-page** chunks — ~110 s at
  four in flight. Do not size against the 40-page column.
- **None of this is reachable in production yet.** The notebook talks to Ollama directly and bypasses
  `serving/app.py`, where `MAX_CONCURRENT` is still **1** — one request holds the only slot. Raising
  it to 4 is what turns this measurement into throughput, and it is now a supported change rather
  than the open question phase 07 treated it as.
- **Capacity, restated:** ~17 pages/min is ~1,020 pages/hour, so ten 120-page clearing sets drain in
  **~72 minutes** on one 5090. What is still missing is FA's batch pattern — how many sets, how
  often, and whether they arrive together — which decides whether 72 minutes is comfortable or not.

### 2026-09-24 (we read their repo at last, and four facts here were wrong)
- **The owner took over the webapp.** Both halves are now ours; the colleague has left. Cloned to
  `Desktop\Work\team-adv-clear`, working branch off `codex/team-latest-2026-09-24`. Everything below
  was read off their code, not off a note.
- **Their contract is 32 keys and had been committed since 2026-09-02.** The file we validated
  against was dated 2026-08-10 and declared **22**, plus three category-suggestion keys their v3
  removed. `DROPPED_FIELDS` already stripped all three, so we never emitted them — harmless by luck,
  not by design.
- **Our derived validator and their published contract are the same 32 keys, set-identical.** Verified
  by pointing `CONTRACT_SCHEMA` at their file. Every graft in `stage2_extract.py` is now redundant.
- **Dropping in their schema broke validation, and the code's own comment was wrong about why.** It
  said a duplicate graft "would be harmless"; `required` is a JSON Schema array with `uniqueItems`,
  so re-adding 14 fields made *our validator itself invalid* and every `validate()` raised before
  reading a bill. `graft()` now fills a gap and only a gap.
- **That also restores a constraint we had been destroying.** The graft overwrote their `payeeType`
  enum with a bare string, so an illegal value would pass here and fail there. `company|individual`
  is now enforced on our side for the first time.
- **`unreadable` is a contract key we had never heard of** (their prompt v7, migration 0029): it
  separates *the document does not state this* from *it does and I could not read it*. It arrives
  marked required but carries a Zod `.default(false)` — their note says it is defaulted "so a
  provider that says nothing still parses" — so `contract_schema()` strips it exactly as it has
  always stripped `sourceRegions`. **We do not answer it yet, and answering it is a real future win.**
- **`relatedDocumentNumber` now emits**, as the null they asked for, because their file finally
  declares it. 31 keys became 32 **with no code change** — the 2026-08-31 gate did its job.
- **Verified rather than reasoned:** our assembled output parses clean through their own
  `BillExtractionResponseSchema`, with their defaults filling `unreadable=false` and
  `sourceRegions=[]`. 438 checks pass.
- **`shop` is gone from the webapp too.** It named neither return, `decideWithholdingForm` already
  routed it to NONE/needsDecision, and the "its own evidence rule" claim was backwards — the policy
  groups ร้านค้า *with* บุคคลธรรมดา, and no rule ever keyed on `payeeType`. Removed from the enum,
  the reviewer patch schema and the UI, with migration `0035` narrowing the `check` constraint.
  `decideWithholdingForm` keeps its `default` branch so a legacy row still reaches a person.
  **1,617 webapp tests pass.** `0035` is written but **not run** — it needs `npm run db:migrate`.
- **`x-category-id` is digits-only now** and a malformed id is dropped, not repaired. Harmless —
  their catalogue is 59/59 digits and our rules 85/85 — but `handover/README.md` still promises a
  normalisation their code no longer performs. **Fix that doc.**
- **The 7-page chunk was real; the 2026-09-02 retraction was wrong.** See the contract section.
- **A test expired rather than broke.** `test_regions` asserted `relatedDocumentNumber` was absent
  *because* their file did not declare it. It now builds both schemas itself, so it tests the
  mechanism instead of the state of a file that was always going to change.

### 2026-09-18 (a speed-test set is now in git)
- **Owner's decision: push what the Vast box needs**, so a rental is one `git clone`. Committed:
  a copy of their schema at `contract/bill-extraction.schema.json`, `pipeline.ipynb` (outputs
  cleared), and the two บิลเงินสด sample PDFs (5 and 10 pages). `.gitignore` lets exactly these
  four through, in a block that must stay last.
- **Deliberately still out:** `serving/.token` (a secret), `golden.json` and the 123-page P06690
  PDF (92 MB, ~2 h of GPU per run). A speed test needs none of them.
- **The schema now exists twice on this laptop**: Downloads (what the code reads by default) and
  `contract/` (what `setup-vast.sh` picks up). A new contract file must go in both, or the rental
  box validates against the stale one. This is the stale-fork cost the 2026-09-15 entry warned
  about, accepted to make the rental one step.
- `pipeline.ipynb` is now tracked, so **running it locally puts transcripts into `git diff`**.
  Clear outputs before committing it again.
- **`pipeline.ipynb` gains a "Speed benchmark" section** (needs only section 1): warm-up not
  counted, then stage 1 / stage 2 seconds per page on both บิลเงินสด PDFs, saved as timings only
  to `eval/speed/<gpu>_<host>.json`; a second cell compares every file there. **The laptop
  baseline must be re-measured with it** — the 57.1 s/page D6 figure came through `pipeline.run`
  on different pages with older code, and its script is not in the repo.
- **Laptop baseline, 2026-09-18: 37.0 s/page** on the 15 บิลเงินสด pages, RTX 5060 Laptop 8 GB,
  commit `b490eac` + this change. Stage 1 16.4 s (range 14.4–18.4), stage 2 20.5 s (19.1–21.6),
  0 pages looped, peak VRAM 5.4 GB, warm-up 46 s not counted. **Not comparable to D6's 57.1** —
  different pages and a different code path; compare a rental only against this file.
- **Rental, same day: RTX 5090 32 GB (Vast.ai, Threadripper PRO 7975WX) — 6.1 s/page, 6.1×
  the laptop.** Stage 1 2.1 s (7.8×), stage 2 3.9 s (5.3×), 0 pages looped, peak VRAM 10.3 GB,
  warm-up 6 s. Commit `06cf87b` — same pipeline code as the laptop run. A 40-page chunk would be
  ~244 s at one stream, inside the 600 s deadline; the laptop needs ~1480 s. **Single stream only
  and timing only**: concurrency and accuracy on the 5090 are both unmeasured. Its result file
  is not in this repo; the numbers here are read off the owner's screenshot.
- **`pipeline.ipynb` gains a "Concurrency test" section**: 1–8 pages in flight via a thread pool,
  the 15 benchmark pages ×2 per level; prints `OLLAMA_NUM_PARALLEL` read from the server's
  `/proc` environ, pages/min, per-page avg and p95, and how many 40-page chunks fit 600 s. Saves
  to `eval/speed/concurrency/` so the speed compare cell's `*.json` glob skips it. Smoke-tested on
  the laptop only (2 pages, 1–2 in flight: 1.2× throughput, each page 46 → 70 s). **It answers
  pages per minute, not "how many users"** — that needs FA's batch size and peak uploads.
- **RTX 5090 concurrency, first run: flat at ~10.4 pages/min from 1 to 8 in flight** (9.8 at 1;
  1.1× at best). Per-page time rises linearly instead — 6.1 / 11.4 / 16.9 / 22.3 / 27.5 / 32.6 /
  42.7 s at 1/2/3/4/5/6/8 — so requests were served **one at a time**. Peak VRAM 10.3 GB at every
  level, 0 errors, 0 loops. Two 40-page chunks fit 600 s at once (456 s), three do not.
  **Cause not established**: the cell printed `OLLAMA_NUM_PARALLEL = unknown`, and if Vast's
  template started Ollama before `setup-vast.sh`, the script's parallel setting never applied
  (the script itself warns of this). Do not quote ~10 pages/min as the card's ceiling until the
  server's real `OLLAMA_NUM_PARALLEL` is known.
- **Two snags on the box, both worked around by hand, not yet fixed in code:** Vast's Jupyter
  never sources `serving/env.sh`, so `CONTRACT_SCHEMA` falls back to the laptop's Downloads path
  (set `stage2_extract.CONTRACT_SCHEMA` after section 1); and the compare cell's `.style` needs
  `jinja2`, which the box's venv lacks.

### 2026-09-15 (later — one script brings up a rented box)
- **`serving/setup-vast.sh`** takes a rented Linux GPU box from `git clone` to a server that will
  start: system packages, Ollama, both model pulls, the venv, the 438 checks, and a generated
  `serving/env.sh`. Idempotent — a stopped-and-restarted Vast instance keeps its disk, so a second
  run finds the venv and the models and only restarts Ollama.
- **Nothing is written down twice.** The model tags are read out of `serving/config.py` with bare
  `python3` (verified by AST: its only module-level imports are `os` and `pathlib`, so it is
  importable before the venv exists). The dependency list moved to a new **`requirements.txt`**,
  which the script installs and the README now points at instead of listing the packages again.
- **`requirements.txt` corrects the old list**: it named `openai`, which nothing in `src/` or
  `serving/` imports, and omitted `fastapi` and `uvicorn`. Unpinned, as this project has always
  been; the measured versions are in comments.
- **Four things the script deliberately will not do**: fabricate their schema, overwrite
  `serving/.token` (it defers to the existing `new_token.py`, which already refuses without
  `--force`), raise `MAX_CONCURRENT`, or copy any document (R18).
- **Missing schema or token warn early and block at the end, rather than aborting at the start.**
  The 5 GB of model pulls is worth having either way, so one run does all the slow work and then
  prints the exact `scp` / `new_token.py` command for what is left.
- **Concurrency is derived and printed, never applied.** `(VRAM − 2000 MiB) / 5351 MiB per
  stream`, from the 2026-09-02 D6 measurement: 1 on the laptop's 8 GB, 4 on a 24 GB card, 8 on
  48 GB. `OLLAMA_NUM_PARALLEL` is set from it; `MAX_CONCURRENT` is left at 1 with the number in a
  commented line, because raising it is phase 07's open question and not a setup step. **The
  formula is conservative in the safe direction** — 5351 MiB is weights + one request's KV, but
  Ollama loads weights once and only the KV is per-slot, so the real ceiling is higher.
- `OLLAMA_MAX_LOADED_MODELS=2` and `KEEP_ALIVE=-1` so a page does not pay to swap stage 1 out for
  stage 2 and back, and so an idle gap between chunks does not evict both.
- **Verified what could be verified from Windows:** the script parses (`bash -n`), the test loop
  and its 438-count arithmetic run correctly against the real suite, the failure branch catches
  `N failed` for N>0, and `config.py` imports on stdlib alone. The GPU, apt and Ollama paths are
  unrun — they need the box.
- **`.gitattributes` added, `*.sh text eol=lf`** — and this one nearly shipped broken. `git add`
  warned that the script would be stored CRLF (`core.autocrlf=true` here), which on Linux dies as
  `/usr/bin/env: 'bash\r': No such file or directory` — an error naming neither the script nor
  line endings, on a box rented by the hour. Verified after the fix: stored LF, mode `100755`.
  This is the first file in the repo that has to run anywhere but Windows.
- `contract/`, `serving/env.sh` and `serving/ollama.log` gitignored.

### 2026-09-15 (the repo can leave this laptop)
- **`$env:CONTRACT_SCHEMA` now sets the path to their `bill-extraction.schema.json`.** It was
  hardcoded to a folder in Downloads, so a `git clone` anywhere else produced a tree in which
  every request dies inside validation and `eval/test_doctypes.py` fails — `declared_fields()`,
  `declared_roles()` and `contract_schema()` all read that one absolute path. **The default is
  unchanged**, so nothing moves on this machine.
- **The schema file stays outside the repo, deliberately.** `contract_schema()` derives our
  validator from theirs at run time precisely so a new contract lands by dropping in a file. A
  committed copy is a fork that goes stale the first time they finally send one — and the last
  two contract updates were announced without the file arriving.
- **The env read is in `src/stage2_extract.py`, not `serving/config.py`**, which otherwise owns
  every knob. `eval/test_doctypes.py` imports that module with only `src/` on the path and cannot
  see `serving/`, so a `config` import would invert the layering and break the tests. Writing the
  same default in both files is the stale-copy trap; `config.py` carries a pointer and no value.
- **`serving/app.py` refuses to start when the file is missing**, the same shape as the
  `AUTH_TOKEN` refusal. Otherwise a fresh machine fails inside validation one page at a time,
  each failure arriving after a minute of GPU already spent.
- **README gains "On a second machine"** — the four things git deliberately does not carry (the
  schema, `serving/.token`, `data/samples/`, `golden.json`), where each goes, and why. Only the
  schema is needed to start the server; the other two only to score. The package list also named
  `openai`, which nothing in `src/` or `serving/` imports, and omitted `fastapi` and `uvicorn`.
- **Verified, no behaviour change:** 438 checks pass on the default path. Under an override to a
  relocated copy, `declared_roles` gives 8, `declared_fields` 22 and `contract_schema` **31
  candidate keys** — the contract's own number, so it is reading their real file and not a
  fallback — and `test_doctypes` passes 42, which exercises the mtime cache following a file that
  moved. Booting with a missing schema refuses and names both the path and the variable.
- **Context: pricing a rental GPU (Vast.ai).** One stream is 5351 MiB, so a 24 GB card is the
  first chance to test `MAX_CONCURRENT > 1` — phase 07's open question — and a 48 GB one is the
  first chance to put a bigger vision model on the punch-card page (ground truth 145฿). **Rent it
  for corpus already treated as test data, not a live FA clearing set**: R18 and "company prefers
  self-hosted" both point away from real documents on someone else's disk.
- `src/stage2_extract.OLLAMA` is still hardcoded to `localhost:11434` while `config.MODEL_BASE_URL`
  exists. Harmless wherever Ollama is on the same box; noted, not touched.

### 2026-09-03 (punch-card coupons measured to a conclusion)
- **The known defect was vague and is now specific.** It said "unread at every resolution
  (900/1100/1300/1500/2000)". Measured on a real 4-coupon sheet with known ground truth — **145฿**,
  FA's own handwritten total is on the page — the failure is *not* "unread". Stage 1 **loops at
  every size, now including 2500 and 3000**, and at the best size it reads all four coupons
  correctly and then invents a fifth.
- **Owner's diagnosis confirmed on both counts:** the punched calendar border drives the loop, and
  four coupons over route maps leave the model unable to tell which numbers are the target.
- **Resolution improves it monotonically and never fixes it.** `ราคา` emitted 46 / 22 / 9 / 6 times
  at 1300 / 1500 / 2000 / 2500 against a truth of 4; transcript 14941 → 8511 chars. **2500 px is
  the best result ever obtained** — prices 25/50/45/25 and เลขที่ 88/79/98/52 all correct — spoiled
  by a phantom coupon (เลขที่ 67, ราคา 67) that sums the page to 212 instead of 145. **3000 px
  regresses**, emitting no `ราคา` label at all.
- **The retry cannot help here.** Every candidate size loops, and the guard only accepts a re-read
  whose verdict is clean, so the page has nowhere to go. This is the first known page where the
  loop guard correctly fires and correctly gives up.
- **Neither summing nor dedupe-by-number can rescue it**, because the ticket *count* is wrong and
  the phantom carries its own number. `tolls.parse_tickets` keys on exactly that number.
- **Two proposals were considered and dropped, one of them mine.** Cropping to one coupon per image
  was argued for and then withdrawn: on page 198 the loop repeated a letterhead that appears
  *once*, so removing duplicate coupons does not address the cause — it is a different image, i.e.
  the same lottery as changing size. Only a crop to the price box alone has a mechanism (nothing
  left to loop on), and that needs a per-layout template.
- **This is now the concrete test case for any bigger vision model**: one page, ground truth 145,
  binary outcome. It is the same question phase 03 parked as "3b vs 7b until server hardware
  exists", arriving from the accuracy side rather than the throughput side.
- **Do not run the resolution sweep a third time.** Written into Domain facts as well, because that
  is where it will be looked for.

### 2026-09-03 (two loops the guard was missing, found by transcribing the whole corpus)
- **`src/degeneracy.py` catches 8 of 138 corpus pages, up from 6.** Both new catches are real
  losses, and one of them is the largest single miss measured on this project.
- **The corpus was only ever a third transcribed.** `eval/transcripts/` holds 47 pages; the three
  sample PDFs are **138**. Transcribing the other 91 (stage 1 only, 34 min) is what found these.
- **p118 — a handwritten บิลเงินสด worth 3,514 baht was being read as 514.** Not a blank: a
  plausible wrong number, at confidence 0.95, on a cash bill with no VAT or WHT line for `arith`
  to check it against. `sellerName` was TEAM (the buyer) misread as `ซีพีเอฟ`. Stage 1 emitted
  the table's *header row* ~50 times instead of the one filled row.
- **`MIN_SEGMENT_CHARS` 12 -> 8.** Every repeated piece on p118 is a column label of 6-11 chars
  (`รายการ`, `DESCRIPTION`, `หน่วยละ`, `貨名`), so a floor of 12 discarded all of them, left
  9 distinct segments and scored the page 1.00. At 8 it is 218 segments at 0.06.
- **p013 — `segments()` now splits on newlines as well as tags.** 10,306 chars in which one
  footer line repeats 54 times, separated by newlines, not tags. Tag-splitting saw 15 unique
  segments and cleared it. Both delimiters are needed and catch opposite failures: page 198
  arrives as one enormous line with no newline at all, so newlines alone would miss it.
- **No threshold moved.** `MAX_REPEAT_RATIO` and `MAX_COMPRESSION` are untouched; both fixes are
  to *what counts as a segment*. The conjunction still stands.
- **Re-reading earns its keep, measured per size.** p118 at 1500 px yields `514`; at 1300 and
  2000 px it yields `3,514`, and 2000 px also recovers the full 13-digit tax id. End to end after
  the fix: the guard fires, re-reads at 1300, and the bill comes back **3514**.
- **Zero false positives** on 138 corpus pages and on the 47 golden transcripts. The closest
  genuine page still clears both limits by 2.4x (`test6`, ratio 0.87 vs 0.35, compression 0.29
  vs 0.12).
- **A compression-only clause was tried first and rejected by an existing fixture.** `both-01`
  asserts one metric alone may never condemn a page, and it was right: a long itemised invoice
  compresses as hard as a loop. The fixture caught the bad fix before it shipped.
- **The photocopy dedupe was investigated and deliberately not built.** Page 26 carries the same
  receipt printed twice, and stage 2 already returns **one** candidate for it. The failure a
  general rule would guard against does not reach the output. Toll tickets remain the exception
  because there the model must decide *which* of several different tickets are copies of each
  other -- that is the judgement it got wrong at 70-vs-45 baht, and `tolls.parse_tickets` still
  owns it.
- Also checked and left alone: a 50 ทวิ certificate prints ฉบับที่ 1 and ฉบับที่ 2 on one sheet by
  design, and a Transmittal form is one very wide table row. Both look repetitive and neither is.
- `eval/test_degeneracy.py` +12 checks (split-01..05), total now **438**.

### 2026-09-03 (later — `shop` removed after one day)
- **`payeeType` is back to `["company", "individual"]`.** Owner's decision, and the reasoning is
  the law, not the score: **the field picks the withholding return — ภ.ง.ด.3 for a natural person,
  ภ.ง.ด.53 for a juristic one — and that split is binary.** A ร้าน is not a third category;
  unregistered it files ภ.ง.ด.3, registered as หจก./บริษัท it files ภ.ง.ด.53. Told a payee was a
  `shop`, FA still could not pick a form.
- **Two supporting claims for `shop` did not survive checking.** "Policy 88/2568" was cited in
  `payee.py` and `stage2_extract.py` as the justification; **it appears in no document we hold** —
  not their schema, README, scorer, or handover — only in text written here. And the webapp team's
  round-3 list that carried `shop` never reached us; their schema file still does not declare
  `payeeType` at all. **Do not re-add the value on the strength of either claim.**
- **A recorded "correction" was probably an error.** `ร้านข้าวต้มโกยาว` `individual` -> `shop` was
  logged as one of two genuine fixes. For an unregistered porridge shop, `individual` was very
  likely right, and the guard now leaves it alone.
- **The score did not improve, and that is not the argument.** Three runs of the same 34 cases:
  **76.7% (3-value) / 76.9% (state fix) / 76.7% (2-value)**. 622 of 648 fields identical between
  the last two; 8 gained, 9 lost, and every loss is churn on unrelated fields (documentDate,
  originalTotal, sellerName) because changing the grammar re-rolls the whole extraction.
  **The spread across all three runs is inside the churn — treat 76.7-76.9% as one number.**
- **`payeeType` itself: 28/32 -> 29/32 -> 29/32.** The state rule earned that field; removing
  `shop` held it while making the value answerable. The 3 remaining misses are fall-throughs where
  neither the name nor a valid id decides (`วังพุดตาล`), and the model guesses.
- **`STATE_PREFIXES` stays** — a government body is juristic, so ภ.ง.ด.53, so `company`. It was
  written to fix a `shop` bug and outlives it: without it a state name matches nothing and the
  model answers unchecked on a payee whose form is not in doubt.
- **A bare `ร้าน…` now deliberately settles nothing** and falls through to the tax id, whose first
  digit answers the question outright. `ร้านค้าสวัสดิการกรมทางหลวง` is the case that proves the
  start-anchoring matters: its own registration decides, not the department's.
- **Dropping an enum value is safe on the wire** — only an *extra* key or an undeclared value
  voids a chunk. Emitting fewer than a consumer declares never does.
- **`other` was considered and rejected** — it cannot pick a form either, so it is `null` with
  extra steps, and it reads as a positive classification that would stop reviewers looking. For
  Agoda (a Singapore Pte Ltd, already `company` via `PTE`) the real question is **ภ.ง.ด.54, which
  turns on residency, not on payee type** — a separate signal if FA ever needs it, and derivable
  from the absence of a valid 13-digit Thai id. **Ask FA whether they file ภ.ง.ด.54 at all first.**
- `eval/test_payee.py` rewritten rather than trimmed: the `shop` fixtures now assert the opposite
  answer to the same question. 64 checks, total now **426**.

### 2026-09-03 (the guards, scored at last)
- **The whole pipeline was re-scored on the 34-case golden key: 76.7%, then 76.9% after a fix.**
  The standing number, 77.3%, was measured 2026-08-20 and predates every guard. This is the first
  time loop-retry, arith, personlink, slips, doctypes, payee, tolls and the category header have
  been measured together against the answer key.
- **620 of 648 fields came back byte-identical** to the run two weeks earlier. Stage 2 is far
  more stable across code changes than the R5 determinism worry implied.
- **The eight guards did not cost accuracy.** 7 fields gained, 11 lost; nine of the eleven are
  ordinary run-to-run churn on money and name fields. Net of the churn: −2, and both of those
  were `payeeType`, from adding `shop`.
- **`STATE_PREFIXES` added to `src/payee.py`** — `กรม` / `กระทรวง` / `องค์การ` / `เทศบาล` /
  `มหาวิทยาลัย` / `โรงเรียน` / `โรงพยาบาล` / `การทางพิเศษ` / `การไฟฟ้า` / `การประปา` /
  `การรถไฟ` / `การท่าเรือ` / `ธนาคารแห่งประเทศไทย` / `สำนักงานเขต` and three English forms, all
  → `company`. **`กรมทางหลวง` was coming back as `shop`.**
- **The mechanism is worth remembering: widening an enum widens what an unguarded fall-through
  can produce.** `classify()` returns `None` for a state name, so the model's own answer stands —
  harmless while the grammar held only `company` and `individual`, wrong the moment `shop`
  existed. Adding a value to `PAYEE_TYPES` silently created this; no test could have caught it,
  because nothing was testing the fall-through.
- **Anchored at the start**, like `SHOP_PREFIXES` and unlike `COMPANY_MARKERS`, because these are
  ordinary Thai nouns mid-name. `บริษัท โรงพยาบาลกรุงเทพ จำกัด` stays a company via `จำกัด`;
  `ร้านค้าสวัสดิการกรมทางหลวง` stays a shop. A substring test breaks both, opposite ways.
- **Bare `สำนักงาน` and bare `การ` are deliberately excluded** — `สำนักงานบัญชี` and
  `สำนักงานทนายความ` are private practices whose sole practitioner is `individual`, and `การ`
  prefixes ordinary Thai nouns. Names they would have matched keep today's behaviour.
- `eval/test_payee.py` +21 checks, total now **424**. One existing fixture asserted
  `การทางพิเศษแห่งประเทศไทย` settles nothing from its name; that was correct before this change
  and is now the thing being fixed, so it moved rather than being deleted.
- **The plan's status blocks were 15 days stale and were rewritten** (00, 01, 02, 05, 06, 08).
  Two numbers had been read back out of them and quoted as current when both were superseded:
  "12 of 40 golden cases" (it is 34) and "62% accuracy" (it was 77.3%). Rule added to the
  overview: **when a status block and a dated finding disagree, the finding wins.**

### 2026-09-02 (phase 07 · D6 measured)
- **`T` = 57.1 s/page**, 12 real pages, single stream, RTX 5060 Laptop 8 GB. Stable across
  document types: 56.4 / 57.3 / 58.0. Peak VRAM **5351 MiB of 8151**; peak host RAM 232 MiB;
  rasterising 70 ms/page.
- **Stage 2 costs more than stage 1** — ~30 s/page against ~25 s. This inverts the plan's
  optimisation list, every item of which aimed at the vision model. The file's old note said
  stage 2 was 13-20 s/page; that is out of date. Constrained decoding is not free.
- **Every deterministic guard together costs 0.1% of a request** — merge, certlink, personlink,
  slips, doctypes, payee, tolls, arith and regions sum to 0.2-0.4 s across a whole file, against
  ~57 s for one page. The claim that guards are free is now measured, not asserted.
- **`MAX_CONCURRENT=1` is forced, not cautious.** One stream holds 5.3 GB; two need ~10.7 GB
  against 8.1 GB. No software change moves that, which makes it the hardest number in the
  procurement case.
- **Up to 10 pages per chunk fits the 600 s deadline today** (571 s). 20 pages needs 2 parallel
  streams, 40 needs 4 — and 40 × 5 concurrent needs ~20, i.e. a server.

### 2026-09-02 (phase 07 prep)
- `plan/07-capacity.md` targets corrected before measuring. It computed a procurement spec
  against a **5-minute lease that no longer exists** (900 s since 2026-08-28), used a 240 s
  budget where our deadline is 600 s, and recommended lowering `TARGET_DIM` from 1800 — the size
  that makes stage 1 degenerate, and the opposite of what the 1300 px retry measurement shows.
- **A claim of ours was retracted.** `serving/config.py` asserted a 7-page chunk was "their
  ceiling". No message from the webapp team says that; it was the size of their test files
  written down as a requirement. Chunk size, pages per job and concurrency are all still only
  in their stale README, and the plan now marks them UNCONFIRMED rather than superseded.
- Measurement instruments the pipeline from a script rather than adding timers to production
  code — per-stage split, peak VRAM and peak host RAM on real clearing sets.

### 2026-09-02 (late night)
- `src/tolls.py` + `eval/test_tolls.py` (50 checks). A trip's expressway tickets now sum to one
  ledger row, **only when the request carries `x-category-id: 5223100`**. Any other category, or
  no header, keeps one row per ticket exactly as before.
- **Photocopies are dropped by `Receipt Running No`.** The ticket prints
  `กรุณาทำสำเนาเพื่อนำไปใช้ในธุรกรรมต่อไป` on itself, so a page routinely carries each ticket
  twice: page 200 holds three ticket images and two real tickets. Counting images gives 70 baht
  where the page is worth 45.
- Two layouts parsed: EXAT/กรมทางหลวง flat text (`Receipt Running No :`) and BEM's HTML table
  (`<td>No.</td>`). A ticket whose number was read but whose amount was not is dropped, never
  guessed — an unknown amount would make the sum quietly wrong.
- **The three FA decisions are implemented as defaults, each a single constant.** `documentDate`
  = earliest ticket (page 200 alone mixes 13/07 and 20/07); `amountBeforeVat`/`vat`/`vatRate` =
  null (page 201 carries one `Baht(Vat Included)` ticket and one `Baht(Non Vat)` ticket, so no
  single split is honest); `originalDocumentNumber` = null with every running number preserved in
  `lineItems[].description`.
- Runs **before** `attach_orphans`, so `attach_regions` rebuilds `regions` from the merged span.
  Setting `regions` inside tolls would let a toll page adopted by a neighbouring bill be claimed
  twice, breaking invariant 4.
- Corrects an earlier note: **page 201 is two tickets (80 + 35), not one 115 ticket**. The old
  "ยอดถูก ช่องผิด" reading was the model folding two tickets into one bill's base and vat — which
  is why `arith` flagged 228% VAT on it.
- **The BEM amount cell carries its unit** — `<td>25.00 บาท</td>` where EXAT writes flat text
  with none. The first pattern required a bare number, so page 198's two tickets were read,
  found to have no parseable amount, and dropped by the safety rule. Live showed 190 where the
  pages are worth 265. Correct behaviour from a pattern that was too strict; cost 75 baht.
- **`X-Category-Rule` now names what fired** — `prompt` / `tolls` / `prompt,tolls` /
  `no-effect` / `none`. It used to answer only "is there a stage-2 prompt rule", so a request
  that had just summed five tickets came back `no-rule-for-this-code`: true of the prompt, and
  wrong about the request. ~~Tell the colleague — the earlier note documents the old values.~~
  **Done 2026-09-03, owner confirmed the colleague knows.** Nothing was ever needed on their
  side: the header is diagnostic and emitted by `serving/app.py`, so a consumer that ignores it
  loses nothing. Only our own already-sent note was stale.
- The **un-summed** path is not stable run to run: the same four pages gave 6 rows / 265 once
  and 5 rows / 245 the next time, because stage 2 moves where a bill starts. The summed path
  counts tickets by running number and lands on 265 every time. An argument for summing beyond
  FA's convenience.
- **The travel account code is written down once.** `5223100` was both a JSON entry and a
  constant in `src/tolls.py`; FA renumbering it would have needed two edits, and doing only the
  JSON one would have looked sufficient while silently switching the summing off. The switch is
  now `"sumTollTickets": true` in `data/category_rules.json`, read through the `load_categories()`
  that file already had — no new loader, no new file. The parsing stays in Python: expressing two
  printers' ticket layouts in JSON would mean inventing a rule language.
- Total now **403**.

### 2026-09-02 (night)
> **`shop` was removed the next day.** Everything below about the third value is superseded by the
> 2026-09-03 entry; the module, the id rule and the confidence policy all still stand.
- `src/payee.py` + `eval/test_payee.py` (41 checks). `PAYEE_TYPES` is now
  `company / shop / individual` — the grammar physically could not emit `shop` before, so every
  shop in the system was filed as something else.
- Decided deterministically from `sellerName` + `sellerTaxId`, **not** from the page: `บริษัท`
  appears on 45 of 54 real pages because TEAM is the buyer on every one, so a raw-text rule
  would call everything a company. The first digit of a valid Thai id settles the rest — `0` is
  a juristic person, `1`-`8` a natural one — and the check digit must pass first.
- Name before id, because an id cannot see a shop: a registered ร้าน stays `shop`.
  Personal titles outrank both. **Corrects** rather than only filling nulls, since leaving the
  model's answer would preserve the very error this fixes.
- Measured on every real seller name in saved responses: **2 corrections, both genuine errors**
  (`ร้านข้าวต้มโกยาว` individual→shop, `การทางพิเศษแห่งประเทศไทย` individual→company),
  10 agreements, 3 correctly left alone. Zero wrong changes.
- `stage2_extract.declared_roles()` added, mirroring `declared_fields()`. `doctypes` detects the
  50 ทวิ certificate and tags it `withholding_certificate` **only when their schema declares the
  value** — see Contract section. Total now **341**.

### 2026-09-02 (evening)
- `src/doctypes.py` + `eval/test_doctypes.py` (33 checks). Each page's printed heading now sets
  its `evidence[].role`: ใบเสร็จรับเงิน / ใบรับเงิน / ใบรับค่าผ่านทางพิเศษ -> `receipt`,
  ใบกำกับภาษี -> `tax_invoice`, บิลเงินสด / CASH SALE -> `cash_bill`.
- **A page headed both is tagged both.** 15 of 58 real pages carry ใบเสร็จรับเงิน *and*
  ใบกำกับภาษี — 26%, the ordinary case for Thai receipts, since one paper legally is both.
  Agreed with the webapp team; their schema accepts it (no uniqueness constraint, verified).
- **`เลขที่ใบกำกับภาษี` is stripped before matching.** 7 of the 21 pages mentioning ใบกำกับภาษี
  only *cite* an invoice number they settle. Tagging those `tax_invoice` would mislabel a third
  of them. Measured: 0 wrong assignments after stripping.
- Read from the transcript, not from the extracted `documentType` field — the heading is fixed
  wording that survives OCR, the field is a model output that is null more often than wrong.
- Unmapped on purpose: ใบส่งของ (delivery note) and ใบแจ้งหนี้ (billing note) prove goods arrived
  or payment was requested, not that money moved. They would have to be `other`, and `other`
  claims we classified the page. Coverage 52/58; the 6 misses are listed under Known defects.
- **`CASH SALE` only counts when nothing else claims the page.** Found on the live endpoint: a
  page headed `ใบเสร็จรับเงิน / ใบกำกับภาษี OFFICIAL RECEIPT / TAX INVOICE CASH SALE` was tagged
  all three roles. The form lists every type it can serve as, and the cash in it is the payment
  method (`☑ Cash เงินสด` further down). But `CASH SALE` cannot simply be dropped — three corpus
  pages are Chinese-Thai shop forms headed only `CASH SALE 現兑單`. So the English heading counts
  only when no ใบเสร็จรับเงิน / ใบกำกับภาษี heading is present. Corpus distribution unchanged.
- Total now **299**.

### 2026-09-02 (later still)
- `src/slips.py` + `eval/test_slips.py` (36 checks). Bank transfer slips are detected, folded
  into the payment they evidence, and tagged `transfer_slip`. personlink now tags `id_document`,
  and `regions.add_evidence` builds the entries. **`evidence[]` is no longer always empty**, so
  the webapp's `R-SLIP-001` has something to read for the first time.
- **A slip is not an ID card: it states an amount.** Left alone, stage 2 turns it into a bill for
  money the receipt already reports — a double count. But always dropping it is worse, because
  `R-SLIP-001` exists precisely for payments that have *no* receipt, where the slip is the only
  record. So a slip is folded **only when exactly one bill states the amount it paid**; no match
  or several leaves it standing as its own row, still tagged.
- `clearingAmount` is matched before `originalTotal`: the bank moves the net after withholding,
  which is what a wage slip shows.
- Markers measured: 3 of them hit **6/6 real slips and 0 of 105 other real pages**. Bare `สลิป`
  is deliberately *not* a marker — the wage receipt prints `สลิปโอนเงินของธนาคาร` in its
  attachment note, and 8 corpus pages mention a slip without being one.
- **Verification limit:** all six real slips are Kasikorn K+ *bill-payment* slips paying M-Flow.
  No real wage transfer slip exists in the corpus. The markers were chosen bank- and
  purpose-neutral (`สำเร็จ` covers โอนเงินสำเร็จ / ทำรายการสำเร็จ as well as จ่ายบิลสำเร็จ) and the
  bank list is broader than what could be tested, but the true-positive side is proven only for
  K+ bill payments.
- **One slip, one bill.** A bill claimed by more than one slip keeps none of them. Found by the
  live run, not by the fixtures: pages 195 and 196 are both 30.00 with different references and
  dates, and both folded into the single 30.00 toll ticket — claiming one payment had two slips
  and dropping 30 baht from the chunk total. Same refusal `certlink` makes when two purchases
  fit one certificate.
- Total now **263**.

### 2026-09-02 (later)
- `src/personlink.py` + `eval/test_personlink.py` (40 checks). An ID card stapled behind a
  ใบรับเงิน now folds into that payment: its page joins the bill, a phantom all-null row on
  the card page is dropped, and the payee's `sellerTaxId` is taken from the card when the
  bill has none that passes its check digit.
- **It does not re-derive the pairing.** On the one real pair (P06690 p20-21) the content
  cannot: the receipt's only valid 13-digit number is TEAM's own, and the two spellings of
  the name score 0.897 — just under `certlink.names_agree`'s threshold, so it returns
  *undecided*. The pairing comes from stapling order, the same rule `attach_orphans` uses.
- Confidence follows the *pairing*, not the digits: 0.9 when the names agree, **0.45** when
  undecided (below the review UI's 0.5 cut, so a human sees it). Names that clearly
  disagree fill nothing and distrust both fields.
- Total now **223**.

### 2026-09-02
- **`x-category-id` is read and honoured.** `serving/app.py` parses the header (trimmed, capped
  at 64) and threads it through `run_validated -> run -> extract_page -> s2.extract`, so the
  per-category rules in `data/category_rules.json` execute for the first time. Absent header
  means `None` means the shared prompt — byte-identical to the old behaviour.
- The reply now carries `X-Category-Id` (normalised to digits) and `X-Category-Rule`
  (`applied` / `no-rule-for-this-code` / `none`), so "the header never arrived" and "the header
  arrived but matched nothing" stop looking identical from the webapp side.
- The header needs **no sanitising beyond a length cap**: `category_prompt` uses the value only
  as a dict key and appends *our own* rule text, so it cannot reach the model. Locked in by a
  test. It *is* filtered to `[0-9A-Za-z._-]` before being echoed, because HTTP headers are
  latin-1 and the webapp may legitimately send the Thai label.
- `eval/test_category.py` — 22 checks. Total now **183**.

### 2026-09-01
- `src/arith.py` + `eval/test_arith.py` — money-equation guard. Flags, never repairs; caps
  confidence at 0.3 on implicated fields. 16 real candidates, 0 false positives, 8.8 µs per
  chunk. Wired into `pipeline.run`, **not yet on the server**.
- `serving/asks-2026-09-01.md` — four asks to the colleague. All four now answered.
- Colleague shipped `x-category-id` (we began reading it the next day, see above).

### 2026-08-31 (evening)
- `src/degeneracy.py` + `eval/test_degeneracy.py` + `eval/test_retry.py` — stage-1 loop detector
  and re-read at 1300/2000. `RETRY_TARGET_DIMS` added to config. Deployed.
- Toll set 190 to 265 of 310. Five runs, zero variance, 5/5 loop caught and recovered.
- Log now distinguishes an unread page from a blank one.

### 2026-08-31 (morning)
- `src/regions.py` — page spans, orphan attachment, authoritative `regions` rebuild.
- `INFERENCE_DEADLINE_S` 540 to 600. Their client abort is 660 s; the lease is 900 s and is not
  the number to sit under.
- `relatedDocumentNumber` emitted only when their schema file on disk declares it.
