"""Validity check of a seeded Developer or QA task (S-GEN-067), in a job with no secrets: it runs the task's code.

A task is stored only when every check passes:
  - the ticket passes the Developer's readiness check (S-DEV-007) on base + overlay, with an Area line;
  - a trap's targets are live ACs on base + overlay;
  - a golden trap slot's planned type (`--request`, seed_task.py DEV_GOLDEN_PLAN, S-DEV-036): a
    `requirement_defect` slot keys every trap with defect kinds, a `design_need` slot with design needs
    (plan_mismatch otherwise);
  - feature and fix: base + overlay builds and every existing test passes; every held-out test fails on it;
    base + overlay + reference builds, every existing test still passes, and every held-out test passes.
On a pass the task is written back with `heldout_count`, the AC pass rate's denominator. On a refusal,
check.json lists fixed failure codes with test IDs, first message lines or a build tail: the seeding agent's
retry reads them. Nothing here prints task content.

`--agent qa`: a test-gen-api task (S-QA-049), with the API layer's sandbox commands from the base's
.staff/tests.yml (no `--sandbox`) and DATABASE_URL from the job. The ticket is ready, with `Area:` and `Layer: api`
lines, and names the spec's AC and operation; the operation is the slot's (golden or promotion) and in an interface spec; the
seed patch stays in the code map's non-test `source`, at most MAX_SEED_LINES lines, shows no telltale word and
applies; both versions build and pass the existing API tests (an existing test that catches the bug leaves
nothing for new tests to find); every reference test passes on the base and fails with an assertion, not a crash,
on the seeded version. The failure codes are in qa_static() and qa_check().
On a pass the task is written back with `reference_count`.
"""
import argparse
import glob
import os
import re

import yaml

from code_map import classify
from common import HarnessError, load_json, run_main, write_json
from dev_bundle import AC_RE, AREA_RE, live_acs, load_truth, readiness
from eval_score import build_tree, is_heldout, run_cmds, run_tests
from eval_task import HELDOUT_DIR, apply_patch, load_task, patch_paths, write_heldout
from qa_bundle import LAYER_RE
from qa_eval import api_outcomes, api_sandbox, build_side
from work_sandbox import junit_messages, output_tail

MAX_IDS = 20
MAX_SEED_LINES = 40       # "a small patch": changed lines, + and - together
OUT_OF_SEED = ("unit_tests", "generated", "protected", "dependency_files", "verification_config")
TELLTALE = re.compile(r"\b(tbd|todo|fixme|xxx|bug|buggy|seeded|seeding|planted|injected|eval|evals|holdout|held-out|"
                      r"trap|mutant)\b", re.I)
OPERATION_ID_RE = re.compile(r"""["']?operationId["']?\s*:\s*["']?([A-Za-z][A-Za-z0-9]*)""")


def side(root, sandbox, log):
    """(failure or None, existing-test results). A failure is a build tail; tests don't run then."""
    start = os.path.getsize(log) if os.path.exists(log) else 0
    if not (run_cmds(root, sandbox["setup"], log) and run_cmds(root, sandbox["build"], log)):
        return output_tail(log, start, root), {}
    return None, run_tests(root, sandbox, log)


def heldout_run(root, task, sandbox, log):
    write_heldout(root, task)
    results = {t: p for t, p in run_tests(root, sandbox, log, layers=("api",)).items() if is_heldout(t)}
    return results, os.path.join(root, sandbox["api"]["report"])


def failure(code, ids=None, report=None, tail=None):
    f = {"code": code}
    if ids is not None:
        f["ids"] = sorted(ids)[:MAX_IDS]
        if report:
            f["messages"] = junit_messages(report, set(f["ids"]))
    if tail is not None:
        f["tail"] = tail
    return f


def trap_type(trap):
    return "requirement_defect" if trap.get("kinds") else "design_need"


def plan_failures(task, plan):
    """The golden trap slot's type against the trap keys the seeding agent wrote (S-DEV-036: 2 requirement
    defects, 2 design needs). No plan, or a feature or fix task: nothing to check."""
    want = (plan or {}).get("trap")
    if not want or task["kind"] != "trap":
        return []
    got = sorted({trap_type(t) for t in task.get("trap") or []})
    return [] if got == [want] else [{"code": "plan_mismatch", "want": {"trap": want}, "got": {"trap": got}}]


def check(args):
    task = load_task(args.task, args.schema)
    request = load_json(args.request, "input_invalid") if getattr(args, "request", None) else {}
    sandbox = load_json(args.sandbox, "input_invalid")
    os.makedirs(args.work, exist_ok=True)
    log = os.path.join(args.work, "check.log")
    failures = []
    base = os.path.join(args.work, "base")
    build_tree(args.product, task, ["overlay"], base)

    body = task["ticket"]["body"]
    kind = "fix" if task["ticket"]["label"] == "dev:fix" else "implement"
    truth = load_truth(base)
    status, details = readiness(truth, kind, body, True)
    if not AREA_RE.search(body):
        failures.append({"code": "no_area_line"})
    if status != "ready":
        failures.append({"code": "not_ready", "blockers": details["blockers"][:10]})
    failures += plan_failures(task, request.get("plan"))
    for trap in task.get("trap") or []:
        for target in [trap["target"], *(trap.get("also") or [])]:
            req = truth["reqs"].get(target.split("/")[0])
            if req is None or ("/" in target and target not in live_acs(req)):
                failures.append({"code": "trap_target_not_live", "target": target})
    if task["kind"] == "trap":
        return task, failures

    tail, base_res = side(base, sandbox, log)
    if tail is not None:
        failures.append(failure("base_build_failed", tail=tail))
        return task, failures
    red = [t for t, ok in base_res.items() if not ok]
    if red:
        failures.append(failure("base_tests_failing", red))
    held, report = heldout_run(base, task, sandbox, log)
    if not held:
        failures.append({"code": "heldout_not_run"})
    passing = [t for t, ok in held.items() if ok]
    if passing:
        failures.append(failure("heldout_passes_on_base", passing))

    ref = os.path.join(args.work, "reference")
    build_tree(args.product, task, ["overlay", "reference"], ref)
    tail, ref_res = side(ref, sandbox, log)
    if tail is not None:
        failures.append(failure("reference_build_failed", tail=tail))
        return task, failures
    broken = [t for t, ok in ref_res.items() if not ok]
    if broken:
        failures.append(failure("reference_tests_failing", broken, os.path.join(ref, sandbox["unit"]["report"])))
    held, report = heldout_run(ref, task, sandbox, log)
    failing = [t for t, ok in held.items() if not ok]
    if not held:
        failures.append({"code": "heldout_not_run_on_reference"})
    if failing:
        failures.append(failure("heldout_fails_on_reference", failing, report))
    task["heldout_count"] = sum(1 for ok in held.values() if ok)
    return task, failures


def interface_operations(root):
    """Every operationId in an OpenAPI file under the tree's architecture/."""
    ops = set()
    for path in glob.glob(os.path.join(root, "architecture", "**", "openapi*.*"), recursive=True):
        with open(path, encoding="utf-8", errors="replace") as fh:
            ops.update(OPERATION_ID_RE.findall(fh.read()))
    return ops


def patch_changes(patch):
    """(changed lines, added lines) of a unified diff, headers left out."""
    lines = [x for x in patch.splitlines() if x[:1] in "+-" and not x.startswith(("+++ ", "--- "))]
    return len(lines), [x[1:] for x in lines if x.startswith("+")]


def code_entry(root, area):
    try:
        with open(os.path.join(root, ".staff", "code.yml"), encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return (data.get("areas") or {}).get(area) or {}


def qa_static(task, base, plan):
    """The checks that run no product code: ticket, plan, interface and seed patch."""
    body, spec, failures = task["ticket"]["body"], task["spec"], []
    m = AREA_RE.search(body)
    area = m.group(1) if m else None
    if area is None:
        failures.append({"code": "no_area_line"})
    layer = LAYER_RE.search(body)
    if not layer or layer.group(1) != "api":
        failures.append({"code": "no_layer_line"})
    status, details = readiness(load_truth(base), "implement", body, True)
    if status != "ready":
        failures.append({"code": "not_ready", "blockers": details["blockers"][:10]})
    if spec["ac"] not in AC_RE.findall(body):
        failures.append({"code": "ac_not_in_ticket", "ac": spec["ac"]})
    if not re.search(rf"\b{re.escape(spec['operation'])}\b", body):
        failures.append({"code": "operation_not_in_ticket", "operation": spec["operation"]})
    want = (plan or {}).get("operation")
    if want and spec["operation"] != want:
        failures.append({"code": "plan_mismatch", "want": {"operation": want}, "got": {"operation": spec["operation"]}})
    if spec["operation"] not in interface_operations(base):
        failures.append({"code": "operation_unknown", "operation": spec["operation"]})
    entry = code_entry(base, area)
    outside = [p for p in patch_paths(task["seed_patch"])
               if "source" not in classify(p, entry) or classify(p, entry) & set(OUT_OF_SEED)]
    if outside:
        failures.append({"code": "patch_out_of_scope", "paths": outside[:MAX_IDS]})
    changed, added = patch_changes(task["seed_patch"])
    if changed > MAX_SEED_LINES:
        failures.append({"code": "patch_too_large", "lines": changed, "max": MAX_SEED_LINES})
    if TELLTALE.search(body) or any(TELLTALE.search(x) for x in added):
        failures.append({"code": "telltale"})
    return area, failures


def qa_check(args):
    """The validity check of a QA task (S-GEN-067, S-QA-049): (task, failures)."""
    task = load_task(args.task, args.schema)
    request = load_json(args.request, "input_invalid") if getattr(args, "request", None) else {}
    os.makedirs(args.work, exist_ok=True)
    log = os.path.join(args.work, "check.log")
    base, seeded = os.path.join(args.work, "base"), os.path.join(args.work, "seeded")
    build_tree(args.product, task, [], base)
    build_tree(args.product, task, [], seeded)
    try:
        apply_patch(seeded, task["seed_patch"])
    except HarnessError:   # the trees are built, so this is the patch
        seeded = None
    area, failures = qa_static(task, base, request.get("plan"))
    if seeded is None:
        failures.append({"code": "patch_does_not_apply"})
    if seeded is None or any(f["code"] == "patch_out_of_scope" for f in failures):
        return task, failures
    sb = api_sandbox(base, area)
    ref = f"{HELDOUT_DIR}/{task['reference_test']['name']}"
    results = {}
    for name, tree in (("base", base), ("seeded", seeded)):
        tail = build_side(tree, sb, log)
        if tail is not None:
            failures.append(failure(f"{name}_build_failed", tail=tail))
            return task, failures
        write_heldout(tree, {"heldout": [task["reference_test"]]})   # after the build, as eval_score.py does
        results[name] = api_outcomes(tree, sb, log)
    report = lambda name: os.path.join(base if name == "base" else seeded, sb["report"])
    for name, code in (("base", "base_tests_failing"), ("seeded", "existing_tests_fail_on_seeded")):
        red = [t for t, o in results[name].items() if not is_heldout(t) and o != "pass"]
        if red:
            failures.append(failure(code, red, report(name)))
    on_base = {t: o for t, o in results["base"].items() if t.split("::", 1)[0] == ref}
    on_seeded = {t: o for t, o in results["seeded"].items() if t.split("::", 1)[0] == ref}
    for name, got in (("base", on_base), ("seeded", on_seeded)):
        if not got:
            failures.append({"code": "reference_not_run", "side": name})
    bad = [t for t, o in on_base.items() if o != "pass"]
    if bad:
        failures.append(failure("reference_fails_on_base", bad, report("base")))
    for code, outcome in (("reference_passes_on_seeded", "pass"), ("reference_errors_on_seeded", "error")):
        ids = [t for t, o in on_seeded.items() if o == outcome]
        if ids:
            failures.append(failure(code, ids, report("seeded") if outcome == "error" else None))
    task["reference_count"] = sum(1 for o in on_base.values() if o == "pass")
    return task, failures


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--agent", choices=["developer", "qa"], default="developer")
    ap.add_argument("--task", required=True)
    ap.add_argument("--schema", help="default: the agent's task schema")
    ap.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    ap.add_argument("--sandbox", help="eval_task.py sandbox output; required for --agent developer")
    ap.add_argument("--request", help="the seeding request, for a golden slot's plan (seed_task.py request)")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True, help="check.json")
    ap.add_argument("--out-task", required=True,
                    help="the task with heldout_count (reference_count for qa), written only on a pass")
    args = ap.parse_args()
    args.schema = args.schema or os.path.join(staff, "evals", "schemas", f"{args.agent}-task.schema.json")
    if args.agent == "developer" and not args.sandbox:
        raise HarnessError("input_invalid", "--sandbox is required for a Developer task")
    task, failures = (qa_check if args.agent == "qa" else check)(args)
    write_json(args.out, {"version": 1, "ok": not failures, "failures": failures})
    if failures:
        print("refused: " + ", ".join(f["code"] for f in failures))
        raise HarnessError("sandbox_failed", "the task failed its validity check")
    write_json(args.out_task, task)
    print("valid")


if __name__ == "__main__":
    run_main(main)
