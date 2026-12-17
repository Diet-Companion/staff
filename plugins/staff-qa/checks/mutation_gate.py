"""The mutation gate on QA test PRs, first version (S-QA-060): does the PR pass? No model.

harness/qa_mutation_report.py measures and writes result.json. This script applies the result table and the threshold
to it, in a job that runs no code of the PR, and writes two files:

  --out      the check run for the code host: name, head, conclusion, title and text. The text holds one machine-readable
             block, `staff-check:v1`, with the workflow run that set it (S-DEVOPS-020, Run stamp) and the code, if any.
  --comment  the PR comment: the verdict first, then the report's figures.

The first row that fits decides:
  the run couldn't complete, or left no readable result          fails    check.error
  there was nothing to measure                                   passes   "not measured"
  a fallback PR, or one that is or was based on a product PR      passes   marked: the human judges the tests
  mutants in shared functions and none in own functions          passes   marked
  narrow share of at least THRESHOLD percent, and for code found
  in git at least FLOOR percent of all scored mutants            passes
  anything else                                                  fails    gate.below_threshold

CLI: mutation_gate.py --result FILE --based-on-product true|false --pr N --head SHA --staff SHA --run-id ID --run-url URL
                      --out check.json --comment comment.md        (a missing --result file is a failed run)
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "harness"))
import qa_mutation_report as report  # noqa: E402
import qa_mutation_scope as scope  # noqa: E402
from common import HarnessError, load_json, run_main, write_json  # noqa: E402

CHECK = "staff/mutation-gate"
THRESHOLD = 60                      # percent of the narrow share (docs/decisions.md 2026-12-15, starting value)
FLOOR = 50                          # percent of all scored mutants, gaps included (docs/decisions.md 2026-12-17, starting value)
ERRORS = ("build_failed", "unfinished", "no_green_tests")
NOTHING = ("no_tests", "no_operation", "no_mutants")
assert {*ERRORS, *NOTHING} == set(report.REASONS)
MARKED = "**A human must judge these tests; the gate doesn't.**"
LIMIT = ("The gate finds tests that are weak by accident. It can't find tests written to fool it, so it doesn't replace the "
         "review of this PR.")


def caught(result):
    """(mutants of the narrow share the PR's tests catch, those that they or the existing tests catch)."""
    c = {o: sum(result["groups"][g][o] for g in scope.NARROW) for o in report.OUTCOMES}
    return c["new_only"] + c["both"], c["new_only"] + c["both"] + c["existing_only"]


def decide(result, based_on_product=False):
    """{passed, code, marked, text} for a checked result, or None for a run that left none."""
    def verdict(passed, text, code=None, marked=False):
        return {"passed": passed, "code": code, "marked": marked, "text": text}
    if based_on_product:
        # This version can't measure the product PR's own lines, and such a PR passes whatever its share.
        return verdict(True, "This PR is or was based on a product PR, which this version of the gate can't measure.", marked=True)
    if result is None:
        return verdict(False, "The run left no result, so nothing is known about these tests. Run it again.", "check.error")
    if result["status"] != "measured":
        why = report.REASONS[result["reason"]]
        if result["reason"] in ERRORS:
            return verdict(False, f"The run couldn't complete: {why}.", "check.error")
        return verdict(True, f"Not measured: {why}.")
    if result["source"] == "citations":
        return verdict(True, f"The code under test isn't known ({scope.LINE_REASONS[result['why']]}), so the tests' own citations "
                             "set what was measured.", marked=True)
    if result["groups"]["shared"]["chosen"] and not result["groups"]["own"]["chosen"]:
        return verdict(True, "The operations under test share all the functions behind them with others, so the share says little.", marked=True)
    mine, total = caught(result)
    if not total:
        return verdict(False, "Neither these tests nor the existing ones catch any broken version of the operations under test.", "gate.below_threshold")
    share = f"These tests catch {mine} of {total} broken versions ({100 * mine // total}%)"
    if 100 * mine < THRESHOLD * total:
        return verdict(False, f"{share}, and at least {THRESHOLD}% are needed.", "gate.below_threshold")
    if result["source"] != "changes":
        return verdict(True, f"{share}. At least {THRESHOLD}% are needed.")
    # Only here: the Developer's unit tests catch every one of these mutants, so a gap isn't one that no test can catch.
    every = total + sum(result["groups"][g]["neither"] for g in scope.NARROW)
    floor = f"{share} that any API test catches, and {mine} of all {every} ({100 * mine // every}%)"
    if 100 * mine >= FLOOR * every:
        return verdict(True, f"{floor}. At least {THRESHOLD}% and {FLOOR}% are needed.")
    return verdict(False, f"{floor}. At least {FLOOR}% of all are needed.", "gate.below_threshold")


def check_run(v, head, run_id, pr):
    """The body of the code host's check-run request."""
    title = ("Passed, a human must judge the tests" if v["marked"] else "Passed") if v["passed"] else "Failed"
    block = json.dumps({"schema": "staff-check:v1", "check": CHECK, "run_id": run_id, "pr": int(pr), "passed": v["passed"], "marked": v["marked"],
                        "codes": [v["code"]] if v["code"] else []}, sort_keys=True)
    return {"name": CHECK, "head_sha": head, "status": "completed", "conclusion": "success" if v["passed"] else "failure", "external_id": run_id,
            "output": {"title": title, "summary": v["text"], "text": f"{LIMIT}\n\n<!-- staff-check:v1\n{block}\n-->"}}


def comment(v, result, args):
    lines = [report.MARKER, "### Mutation gate (S-QA-060)", ""]
    if v["marked"]:
        lines += [f"{MARKED} {v['text']}", ""]
    else:
        lines += [f"**{'Passed' if v['passed'] else 'Failed'}.** {v['text']}", ""]
    if not v["passed"] and v["code"] == "gate.below_threshold":
        lines += ["What helps: review the gaps below and ask for stronger tests. If the code under test is wrong, an operator can write or correct the ticket's `Operations under test:` line and run the gate again.", ""]
    lines += [LIMIT, ""]
    if result is not None:
        lines += [report.body(result, args.pr, args.head, args.staff, args.run_url)]
    else:
        lines += [f"PR {args.pr} · head {args.head[:7]} · script staff@{args.staff[:7]} · [run]({args.run_url})"]
    return "\n".join(lines).rstrip("\n") + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--result", "--pr", "--head", "--staff", "--run-id", "--run-url", "--out", "--comment"):
        ap.add_argument(name, required=True)
    ap.add_argument("--based-on-product", required=True, choices=["true", "false"])
    args = ap.parse_args()
    report.check_names(args.pr, args.head, args.staff, args.run_url)
    if not re.fullmatch(r"[1-9][0-9]{0,19}-[1-9][0-9]{0,3}", args.run_id):
        raise HarnessError("input_invalid", "--run-id isn't RUN-ATTEMPT")
    try:
        result = report.checked(load_json(args.result, "artifact_missing"))
    except HarnessError as err:
        print(f"::warning::no usable result: {err}")
        result = None
    v = decide(result, args.based_on_product == "true")
    write_json(args.out, check_run(v, args.head, args.run_id, args.pr))
    with open(args.comment, "w", encoding="utf-8") as fh:
        fh.write(comment(v, None if args.based_on_product == "true" else result, args))
    print(f"mutation gate: {'passed' if v['passed'] else 'failed'} {v['code'] or ''}".rstrip())


if __name__ == "__main__":
    run_main(main)
