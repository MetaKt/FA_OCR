# ADV Clear — how to get the code and run it

ADV Clear is two repositories that work together:

| Repo | Branch | What it is |
|---|---|---|
| `https://github.com/ratanapong2544-arch/team-adv-clear` | `claude/workflow-cleanup` | the web app (Next.js + PostgreSQL + queue worker) |
| `https://github.com/MetaKt/FA_OCR` | `claude/gemini-reader` | the model server (Python, reads the scanned bills) |

To **only read the source code**, step 1 is enough. Steps 2–6 are for running it on your own Windows machine.

---

## 1. Get the code

Put both folders **side by side** (the web app looks for `..\FA_OCR`):

```powershell
mkdir C:\Work; cd C:\Work
git clone -b claude/workflow-cleanup https://github.com/ratanapong2544-arch/team-adv-clear.git
git clone -b claude/gemini-reader https://github.com/MetaKt/FA_OCR.git
```

Where to start reading:
- `FA_OCR\CLAUDE.md` — the project's full record: architecture, decisions, changelog. Read this first.
- `team-adv-clear\docs\operations\local-setup.md` — running the web app on one machine.
- Model pipeline: `FA_OCR\serving\pipeline.py` (the order of every step), `FA_OCR\src\` (one file per step).
- Web app: `team-adv-clear\apps\web\` (pages in `app\`, business logic in `lib\services\`), shared types in `packages\`.

## 2. Install

- **Node.js 20+** and **Git**
- **PostgreSQL 17** (Windows installer from postgresql.org; keep port 5432, remember the `postgres` password)
- **Python 3.11+**

## 3. Model server (FA_OCR)

```powershell
cd C:\Work\FA_OCR
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe serving\new_token.py
```

`new_token.py` writes `serving\.token` (a secret, never committed). You'll put the same value in the web app's `.env` below.

The contract schema is already in the repo at `contract\bill-extraction.schema.json`. Point the server at it:

```powershell
[Environment]::SetEnvironmentVariable("CONTRACT_SCHEMA", "C:\Work\FA_OCR\contract\bill-extraction.schema.json", "User")
```

(Open a new PowerShell window afterwards so the setting is picked up.)

The readers:
- **Company AI server** (default) — only reachable from the office LAN. Its addresses are built into `serving\config.py`.
- **Gemini** — needs a Gemini API key (see step 4).

## 4. Web app settings (team-adv-clear)

```powershell
cd C:\Work\team-adv-clear
npm install
copy .env.example apps\web\.env
```

Open `apps\web\.env` and set at least these lines (ask the project owner for the shared values; **never commit this file**):

```
DATABASE_URL=postgres://postgres:<your postgres password>@127.0.0.1:5432/adv_clear
DATABASE_POOL_MAX=10
STORAGE_MODE=local
LOCAL_STORAGE_ROOT=C:\ADVClearData\files
APP_ORIGIN=http://localhost:3000
AI_PROVIDER=ai_server
LOCAL_VISION_URL=http://127.0.0.1:8000
LOCAL_VISION_TOKEN=<contents of FA_OCR\serving\.token>
AUTH_TEST_MODE=true
AUTH_TEST_EMAIL=<your email>
```

Optional, for the Gemini reader:

```
GEMINI_API_KEY=<key>
GEMINI_DATA_POLICY=no_training
GEMINI_MODEL=gemini-3.8-flash
```

Also fill in the `*_SECRET` lines from `.env.example` with any long random strings.

Keep `LOCAL_STORAGE_ROOT` **outside** the repo — uploaded clearing sets contain ID cards.

## 5. Create the database (once)

```powershell
cd C:\Work\team-adv-clear
npm run db:create
npm run db:migrate
npm run bootstrap -- --admin <your email> --catalog docs/categories/2026-08-21-category-catalog.csv --rules docs/rules/2026-12-02-baseline-rules.csv --test-cases docs/rules/2026-08-19-baseline-test-cases.json
```

## 6. Start everything (every time)

```powershell
cd C:\Work\team-adv-clear
npm run start:local
```

This opens separate windows for the model server, the web app and the queue worker. It checks that PostgreSQL answers, and it skips anything already running.
- Open **http://localhost:3000** and sign in with the test account you put in `AUTH_TEST_EMAIL`.
- The **queue worker window must stay open**. Uploads, reading and rule checks all wait for it.
- In the model server window, check for the line `reader default=company ... gemini=ready` (or `gemini=off` if you set no key).

## Run the tests (no server needed)

```powershell
cd C:\Work\team-adv-clear
npm test
```

```powershell
cd C:\Work\FA_OCR
$env:PYTHONIOENCODING="utf-8"
foreach ($t in "tolls","payee","doctypes","slips","personlink","category","arith","degeneracy","retry","regions","merge","certlink","docdate","reader","docnumber","buyer","company","forcereader","requisition","dedupe") { .\.venv\Scripts\python.exe eval\test_$t.py }
```

## Not in the repos (on purpose)

- `apps\web\.env` and `serving\.token`: secrets.
- Real scanned documents and the golden answer key (`data\samples\`, `data\golden\`): they contain personal data. Ask the owner if you need them for scoring.
