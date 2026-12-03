"""
Is a new model better than the one in use? Score it on the golden key and compare, field by field.

    .venv/Scripts/python.exe eval/compare_reader.py --reader company --label company-2026-12-03
    .venv/Scripts/python.exe eval/compare_reader.py --reader company --label company-qwen3-next --against company-2026-12-03
    .venv/Scripts/python.exe eval/compare_reader.py --score-only --label company-2026-12-03 --against served-gemini-one-v3

How to try a new model (owner, 2026-12-03): set the model server's settings for it -- COMPANY_STAGE1_LEASE /
COMPANY_STAGE1_MODEL (the page reader), COMPANY_STAGE2_LEASE / COMPANY_STAGE2_MODEL (the field picker),
or GEMINI_MODEL -- in this shell, run this with a new --label and --against the label of the model in use,
and switch the running server only if the new score is not worse. Settings are read from the environment
of this process, so the running server is not touched by a trial.

Every case goes through serving/pipeline.run, the path a real request takes, with every guard. The score
comes from the webapp team's own scorer (harness.SCORER), never from a second implementation here.
What is kept: eval/results-<label>/ (gitignored, like every results folder) holds the scorer's two input
files, and scores.json beside them holds numbers only -- no field values -- so two runs can be compared
later without re-reading anything. Nothing here prints what is written on a document.
"""
import argparse
from datetime import date
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

ROOT = harness.ROOT
REFERENCE_DATE = date(2026, 7, 31)  # the golden key's month; pins src/docdate.py so the score does not drift
LINE = re.compile(r"^\s{2}(\S.*?)\s+(\d+\.\d)%\s+\((\d+)/(\d+)\)\s*$")
OVERALL = re.compile(r"^overall\s+(\d+\.\d)%\s+\((\d+)/(\d+) fields\)")


def results_dir(label):
    return ROOT / "eval" / f"results-{label}"


def score(label):
    """Run their scorer on a results folder; return {'overall': (pct, ok, n), 'fields': {name: (pct, ok, n)}}."""
    folder = results_dir(label)
    gold, pred = folder / "golden.scorable.json", folder / "prediction.json"
    if not (gold.exists() and pred.exists()):
        sys.exit(f"no results for '{label}' at {folder}")
    run = subprocess.run(f'npx tsx score-extraction.mts "{gold}" "{pred}"', cwd=harness.SCORER, shell=True,
                         capture_output=True, text=True, encoding="utf-8")
    if run.returncode != 0:
        sys.exit(f"scorer failed for '{label}' (exit {run.returncode})")
    result, section = {"overall": None, "fields": {}}, None
    for line in run.stdout.splitlines():
        found = OVERALL.match(line)
        if found:
            result["overall"] = (float(found[1]), int(found[2]), int(found[3]))
            continue
        if line and not line.startswith(" "):
            section = line.strip()
            continue
        found = LINE.match(line)
        if found and section == "by field":
            result["fields"][found[1]] = (float(found[2]), int(found[3]), int(found[4]))
    if result["overall"] is None:
        sys.exit(f"could not read the scorer's output for '{label}'")
    (folder / "scores.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def compare(new_label, new, old_label, old):
    print(f"\n{'field':<26}{old_label[:18]:>20}{new_label[:18]:>20}{'change':>9}")
    for field in sorted(set(new["fields"]) | set(old["fields"])):
        a, b = old["fields"].get(field), new["fields"].get(field)
        change = f"{b[0] - a[0]:+.1f}" if a and b else ""
        mark = "  <- worse" if a and b and b[1] < a[1] else ""
        print(f"{field:<26}{(f'{a[0]:.1f}%' if a else '-'):>20}{(f'{b[0]:.1f}%' if b else '-'):>20}{change:>9}{mark}")
    a, b = old["overall"], new["overall"]
    print(f"{'OVERALL':<26}{f'{a[0]:.1f}% ({a[1]}/{a[2]})':>20}{f'{b[0]:.1f}% ({b[1]}/{b[2]})':>20}{b[0] - a[0]:+9.1f}")
    print("\nverdict:", "not worse -- fine to switch" if b[1] >= a[1] else "WORSE -- keep the model in use")
    print("Treat a move of a few fields as noise: the same model scored 76.7-77.3% across four runs (CLAUDE.md).")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--reader", choices=("company", "gemini", "local"), help="who reads the pages")
    parser.add_argument("--label", required=True, help="name for this run's results folder")
    parser.add_argument("--against", help="label of an earlier run to compare with")
    parser.add_argument("--workers", type=int, default=1, help="cases at once (company holds one request: keep 1)")
    parser.add_argument("--score-only", action="store_true", help="re-score an existing run, read nothing")
    args = parser.parse_args()

    if not args.score_only:
        if not args.reader:
            parser.error("--reader is required unless --score-only")
        sys.path.insert(0, str(ROOT / "serving"))
        import config
        unready = {"company": config.company_unready, "gemini": config.gemini_unready}.get(args.reader, lambda: None)()
        if unready:
            sys.exit(f"{args.reader} reader is not ready: {unready}")
        responses = harness.run_served(reader=args.reader, reference_date=REFERENCE_DATE, workers=args.workers)
        harness.build_inputs(responses, out_dir=results_dir(args.label))
        harness.check_response(responses)

    new = score(args.label)
    print(f"\n{args.label}: overall {new['overall'][0]:.1f}% ({new['overall'][1]}/{new['overall'][2]})")
    if args.against:
        compare(args.label, new, args.against, score(args.against))


if __name__ == "__main__":
    main()
