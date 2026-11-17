"""A category that insists on a reader (data/category_rules.json "forceReader").

Toll tickets cannot be read by the company/local models, so 5223100 goes to Gemini whatever the
webapp's admin switch said. Driven through app.extract with a fake request and a stubbed pipeline,
so no model, no network.

    ../.venv/Scripts/python.exe eval/test_forcereader.py
"""
import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent / "serving")]

import app
import config
import pipeline
import stage2_extract as s2

passed = failed = 0


def check(name, got, want):
    global passed, failed
    ok = got == want
    passed, failed = passed + ok, failed + (not ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name:<56} got {got!r}" + ("" if ok else f"  want {want!r}"))


config.AUTH_TOKEN = "t"
seen = []


def fake_run(body, deadline, target_dim, category, reader):
    seen.append(reader)
    return {"billCandidates": []}, 1, 0


pipeline.run_validated = fake_run


class Req:
    def __init__(self, **headers):
        self.headers = {k.replace("_", "-").lower(): v for k, v in headers.items()}
        self.headers["authorization"] = "Bearer t"
        self.headers["content-type"] = "application/pdf"

    async def body(self):
        return b"%PDF"


def call(**headers):
    seen.clear()
    r = asyncio.run(app.extract(Req(**headers)))
    return r, (seen[0] if seen else None)


TOLL = "5223100"

# the loader
check("forced_reader on the travel code", s2.forced_reader(TOLL), "gemini")
check("forced_reader tolerates the Thai label", s2.forced_reader("5223100 ค่าเดินทาง"), "gemini")
check("forced_reader other category", s2.forced_reader("5122100"), None)
check("forced_reader no header", s2.forced_reader(None), None)

# gemini ready
config.gemini_unready = lambda: None
for requested in ("local", "company", "gemini"):
    r, used = call(x_reader=requested, x_category_id=TOLL)
    check(f"toll + x-reader {requested} -> gemini", used, "gemini")
    check(f"  X-Reader header ({requested})", r.headers["x-reader"], "gemini")
    check(f"  X-Reader-Requested ({requested})", r.headers["x-reader-requested"], requested)
r, used = call(x_category_id=TOLL)
check("toll, no x-reader -> gemini", used, "gemini")

# other categories untouched
for requested in ("local", "company"):
    r, used = call(x_reader=requested, x_category_id="5122100")
    check(f"other category keeps {requested}", used, requested)
r, used = call(x_reader="company")
check("no category keeps company", used, "company")
r, used = call(x_reader="company", x_category_id="999999")
check("unknown category keeps company", used, "company")

# unknown x-reader is still refused even with the toll category
r, used = call(x_reader="bogus", x_category_id=TOLL)
check("unknown x-reader still 400", r.status_code, 400)

# gemini not ready: refuse, never fall back, never reach the pipeline
config.gemini_unready = lambda: "GEMINI_API_KEY is not set"
r, used = call(x_reader="company", x_category_id=TOLL)
check("unready: 400", r.status_code, 400)
check("unready: code", json.loads(r.body)["error"]["code"], "READER_NOT_CONFIGURED")
check("unready: pipeline never called", used, None)
r, used = call(x_reader="company", x_category_id="5122100")
check("unready: other category unaffected", used, "company")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
