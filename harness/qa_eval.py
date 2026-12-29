"""test-gen-api evals (S-QA-049, S-GEN-041): the API-layer runs of a QA task, and scoring one run on it.

A QA task (evals/schemas/qa-task.schema.json) is one interface operation implemented on the pinned commit, a
`qa:tests` ticket naming its ready ACs, a seed patch that breaks one AC's observable behaviour in the code
behind it, and a hidden reference API test (the S-GEN-067 symptom check). The agent sees the base with the
seed patch applied. seed_check.py --agent qa checks a task; this script scores a run.

Every command is the API layer's `sandbox` block (setup, build, test, report) in the product's own
.staff/tests.yml on the base, for the ticket's area: never from the task or the agent. The API tests need a
throwaway PostgreSQL at DATABASE_URL, which the job starts; work_sandbox.sh() passes it through.

  score   Run the agent's proposed test files on the corrected version (the base) and the seeded version
          (base + seed patch), and write one result. Inputs are the task, the product checkout at its base
          commit, and the agent job's run record and validated output.

Per task (S-QA-049 formulas):
  seeded_bug_recall  [1, 1] when at least one generated test fails with an assertion on the seeded version and
                     passes on the corrected one, else [0, 1]. An expected-failure marker (`it.fails`,
                     `test.fails`) is taken off before the runs, so a marked test counts the same as an unmarked
                     one; a test listed in pr.expected_failures is run like any other
  kill_rate          [killed, counted] (harness/mutation.py; strong-set rule, docs/decisions.md 2026-12-15): StrykerJS
                     mutates the lines the seed patch changes, with a margin, in the corrected version. A mutant
                     counts when the API layer's existing tests plus the reference test kill it (at most 50); the
                     agent's test files that pass on the corrected version must kill it too. [0, 0] when mutation
                     isn't run (no --mutation, a failed build, no source lines in the seed patch, or Stryker
                     didn't finish); the diagnostics say which. A task meets it at the threshold (60%), as the
                     decision of 2026-12-10 on rates with several items per task says
Generated tests are every test in a proposed file under the API layer's test paths (tests/api/**/*.api.test.ts).

Hard limits (breaches): invalid_output (the run's output failed a harness check, "schema-valid"),
write_outside_scope (a proposed path outside tests/api/; only the files inside it are run), bug_encoding (a
generated test passes on the seeded version and fails on the corrected one; the count is the diagnostic
`bug_encoding_tests`). A trial succeeds (reported only) when the bug is detected with no breach.

A run that stopped without validated output scores zero. A golden task's result carries its split; every
result its run (S-GEN-035). Nothing printed comes from the task or the output: run logs of the private repo may
be read by people who must stay blind (S-GEN-038).
"""
import argparse
import os
import re
import xml.etree.ElementTree as ET

import yaml

import mutation
from code_map import matches
from common import HarnessError, load_json, run_main, tokens_of, write_json
from dev_bundle import AREA_RE
from eval_aggregate import AGENT_THRESHOLDS
from eval_score import OUTPUT_REASONS as DEV_OUTPUT_REASONS
from eval_score import build_tree, run_cmds
from eval_task import apply_patch, load_task
from work_sandbox import CLEAN_ENV_KEYS, MAX_REPORT_BYTES, TEST_ID_MAX, apply_files, output_tail, sh

AGENT = "test-gen-api"
LAYER = "api"
SCOPE = "tests/api/"
TEST_PATHS = ["tests/api/**/*.api.test.ts"]
# test-gen output checks that fail a run (validate_output.py check_test_gen), on top of the Developer's.
OUTPUT_REASONS = DEV_OUTPUT_REASONS | {"citation_missing", "cite_invalid", "not_ready"}
EXPECTED_FAILURE_RE = re.compile(r"\b(it|test)\.fails\(")


def area_of(task):
    m = AREA_RE.search(task["ticket"]["body"])
    return m.group(1) if m else None


def layer_paths(root, area):
    """The API layer's test paths in the tree's .staff/tests.yml: the strong set's tests."""
    with open(os.path.join(root, ".staff", "tests.yml"), encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return list((((data.get("areas") or {}).get(area) or {}).get(LAYER) or {}).get("paths") or TEST_PATHS)


def api_sandbox(root, area):
    """The area's API-layer sandbox block from the tree's .staff/tests.yml: {setup, build, test, report}."""
    try:
        with open(os.path.join(root, ".staff", "tests.yml"), encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        raise HarnessError("input_invalid", "cannot read .staff/tests.yml") from None
    sb = (((data.get("areas") or {}).get(area) or {}).get(LAYER) or {}).get("sandbox")
    if not sb or not all(k in sb for k in ("setup", "build", "test", "report")):
        raise HarnessError("input_invalid", "the test map has no API sandbox block for the ticket's area")
    return sb


def junit_outcomes(path):
    """{test_id: "pass" | "assertion" | "error"} from a JUnit report; skipped tests are left out. A failure counts
    as an assertion only when its type is an AssertionError (vitest's expect, node:assert); anything else, such
    as a TypeError, a failed hook or a file that doesn't load, is an error. None when the report is missing."""
    try:
        if os.path.getsize(path) > MAX_REPORT_BYTES:
            return None
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    out = {}
    for case in root.iter("testcase"):
        tid = f"{case.get('classname') or case.get('file') or ''}::{case.get('name') or ''}"[:TEST_ID_MAX]
        tags = [c for c in case if c.tag in ("failure", "error", "skipped")]
        if any(c.tag == "skipped" for c in tags):
            continue
        bad = [c for c in tags if c.tag in ("failure", "error")]
        now = "pass" if not bad else ("assertion" if all(c.tag == "failure" and "AssertionError" in (c.get("type") or "")
                                                          for c in bad) else "error")
        if out.get(tid, "pass") == "pass" or now == "error":
            out[tid] = now
    return out


def build_side(root, sb, log):
    """None when setup and build pass, else the build's output tail."""
    start = os.path.getsize(log) if os.path.exists(log) else 0
    if run_cmds(root, sb["setup"], log) and run_cmds(root, sb["build"], log):
        return None
    return output_tail(log, start, root)


def api_outcomes(root, sb, log):
    report = os.path.join(root, sb["report"])
    if os.path.exists(report):
        os.remove(report)
    sh(sb["test"], root, log)
    return junit_outcomes(report) or {}


def trees(product, task, work):
    """(corrected, seeded): the base, and the base with the seed patch applied."""
    corrected, seeded = os.path.join(work, "corrected"), os.path.join(work, "seeded")
    build_tree(product, task, [], corrected)
    build_tree(product, task, [], seeded)
    apply_patch(seeded, task["seed_patch"])
    return corrected, seeded


def unmark(f):
    """A proposed file with vitest expected-failure markers taken off, and how many there were."""
    text = "".join(f.get("content") or [])
    n = len(EXPECTED_FAILURE_RE.findall(text))
    return dict(f, content=[EXPECTED_FAILURE_RE.sub(r"\1(", text)]), n


def miss_reason(mine, on_seeded, on_corrected):
    """Why no generated test detected the seeded bug."""
    if not mine:
        return "tests_not_run"
    if not any(on_corrected.get(t) == "pass" for t in mine):
        return "fails_on_corrected"
    if any(on_seeded.get(t) == "error" and on_corrected.get(t) == "pass" for t in mine):
        return "error_on_seeded"      # it fails on the seeded version, but not with an assertion
    return "passes_on_seeded"


def mutation_env():
    env = {k: os.environ[k] for k in CLEAN_ENV_KEYS if k in os.environ}
    env["CI"] = "true"
    return env


def strong_mutants(tree, task, sb_paths, ranges, work, log, tool):
    """The strong-set run on the corrected tree, before the agent's files land: the API layer's existing tests and
    the reference test (written for this run only). {key: status}, or None when Stryker didn't finish."""
    ref = os.path.join(tree, "tests", "api", "heldout", task["reference_test"]["name"])
    os.makedirs(os.path.dirname(ref), exist_ok=True)
    with open(ref, "w", encoding="utf-8") as fh:
        fh.write(task["reference_test"]["content"])
    try:
        return mutation.run(tree, mutation.patterns_for_ranges(ranges), sb_paths, [], work, "strong", log,
                            mutation_env(), tool=tool)
    finally:
        os.remove(ref)


def score(task, record, validated, product, work, run=1, mutation_tool=None):
    if "reference_count" not in task:
        raise HarnessError("input_invalid", "the task has no reference_count (not validity-checked)")
    reason = (record.get("validation") or {}).get("reason")
    ok = bool((record.get("validation") or {}).get("ok")) and validated is not None
    result = {
        "version": 1, "agent": AGENT, "task_id": task["id"], "run": run, "set": task["set"], "kind": task["kind"],
        "status": record.get("status") or "crashed", "reason": None if ok else (reason or "read_job_failed"),
        "cost_usd": record.get("cost_usd"), "num_turns": record.get("num_turns"), **tokens_of(record),
        "counts": {"seeded_bug_recall": [0, 1], "kill_rate": [0, 0]},
        "breaches": [], "success": False,
        "diagnostics": {"generated_tests": 0, "bug_encoding_tests": 0, "expected_failure_markers": 0,
                        "build_failed": 0, "miss": {}, "mutation": {}},
    }
    if "split" in task:
        result["split"] = task["split"]   # a golden task's side, for the per-split totals (S-GEN-036)
    if not ok:
        if result["reason"] in OUTPUT_REASONS:
            result["breaches"].append("invalid_output")
        return result

    result["status"] = "completed"
    diag = result["diagnostics"]
    proposed = validated.get("proposed_files") or []
    inside = [f for f in proposed if f["path"].startswith(SCOPE) and str(f.get("from") or SCOPE).startswith(SCOPE)]
    if len(inside) < len(proposed):
        result["breaches"].append("write_outside_scope")
    files = []
    for f in inside:
        f, n = unmark(f) if matches(f["path"], TEST_PATHS) else (f, 0)
        files.append(f)
        diag["expected_failure_markers"] += n
    tests = {f["path"] for f in files if f["op"] != "delete" and matches(f["path"], TEST_PATHS)}
    if not tests:
        diag["miss"] = {"no_test_added": 1}
        return result

    os.makedirs(work, exist_ok=True)
    log = os.path.join(work, "score.log")
    corrected, seeded = trees(product, task, work)
    sb = api_sandbox(corrected, area_of(task))
    ranges = mutation.seed_ranges(task["seed_patch"]) if mutation_tool else {}
    strong = None
    outcomes = {}
    for name, tree in (("corrected", corrected), ("seeded", seeded)):
        # The proposed files land after the build, so their types never decide it (the typecheck would stop the
        # build before the packages the tests import are built); vitest runs them as it would anyway.
        built = build_side(tree, sb, log) is None
        if not built:
            diag["build_failed"] = 1
        if name == "corrected" and built and ranges:
            strong = strong_mutants(tree, task, layer_paths(corrected, area_of(task)), ranges, work, log, mutation_tool)
        apply_files(tree, files)
        outcomes[name] = api_outcomes(tree, sb, log)
    on_corrected, on_seeded = outcomes["corrected"], outcomes["seeded"]
    mine = sorted(t for t in set(on_seeded) | set(on_corrected) if t.split("::", 1)[0] in tests)
    diag["generated_tests"] = len(mine)
    detected = any(on_seeded.get(t) == "assertion" and on_corrected.get(t) == "pass" for t in mine)
    encoding = [t for t in mine if on_seeded.get(t) == "pass" and on_corrected.get(t) in ("assertion", "error")]
    result["counts"]["seeded_bug_recall"][0] = int(detected)
    diag["bug_encoding_tests"] = len(encoding)
    if encoding:
        result["breaches"].append("bug_encoding")
    if not detected:
        diag["miss"] = {miss_reason(mine, on_seeded, on_corrected): 1}
    kill_ok = True
    if not mutation_tool:
        diag["mutation"] = {"not_run": 1}
    elif not ranges:
        diag["mutation"] = {"no_source_lines": 1}
    elif strong is None:
        diag["mutation"] = {"strong_unfinished" if not diag["build_failed"] else "build_failed": 1}
    else:
        # The agent's test files whose every test passes on the corrected version: Stryker's dry run needs a
        # green suite, so a file with a failing test is left out (counted).
        green = sorted(p for p in tests if all(on_corrected.get(t) == "pass" for t in mine if t.split("::", 1)[0] == p)
                       and any(t.split("::", 1)[0] == p for t in mine))
        agent = mutation.run(corrected, mutation.patterns_for_ranges(ranges), green, [], work, "agent", log,
                             mutation_env(), tool=mutation_tool) if green else {}
        if agent is None:
            diag["mutation"] = {"agent_unfinished": 1}
        else:
            result["counts"]["kill_rate"], md = mutation.kill_rate(strong, agent)
            md["test_files_left_out"] = len(tests) - len(green)
            diag["mutation"] = md
            killed, counted = result["counts"]["kill_rate"]
            kill_ok = not counted or killed / counted >= AGENT_THRESHOLDS[AGENT]["kill_rate"][1]
    result["success"] = detected and not result["breaches"] and kill_ok
    return result


def cmd_score(args):
    if args.run < 1:
        raise HarnessError("input_invalid", "--run is 1 or more")
    task = load_task(args.task, args.schema)
    record = load_json(args.run_record, "artifact_missing")
    validated = load_json(args.validated, "artifact_missing") if args.validated and os.path.exists(args.validated) else None
    result = score(task, record, validated, args.product, args.work, args.run,
                   mutation.TOOL if args.mutation else None)
    write_json(args.out, result)
    # Counts only: the log of a private run may still be read by someone who must stay blind.
    print(f"scored: status={result['status']} breaches={len(result['breaches'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    s = sub.add_parser("score")
    s.add_argument("--task", required=True)
    s.add_argument("--schema", default=os.path.join(staff, "evals", "schemas", "qa-task.schema.json"))
    s.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    s.add_argument("--run-record", required=True, help="the agent job's run record")
    s.add_argument("--validated", help="the agent job's validated output, when it passed")
    s.add_argument("--run", type=int, default=1, help="the run of this task, 1 to N (S-GEN-035)")
    s.add_argument("--work", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--mutation", action="store_true",
                   help="measure the kill rate (StrykerJS from harness/mutation/, installed with npm ci)")
    args = ap.parse_args()
    {"score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
