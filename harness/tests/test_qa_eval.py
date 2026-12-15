"""test-gen-api evals (S-QA-049, S-GEN-067): the golden plan, the task rules, the validity check, the scorer and the
aggregate. A fake API test runner stands in for vitest and PostgreSQL."""
import copy
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import yaml

from helpers import STAFF, run_cli
from common import HarnessError
from eval_aggregate import AGENT_NOT_MEASURED, aggregate_counts, summary_counts
from eval_plan import input_files
from eval_task import load_task
from qa_eval import junit_outcomes, score
from seed_task import QA_GOLDEN_PLAN, QA_PROMOTION_PLAN, slot_plan
from test_eval import product_repo, write

TASK_SCHEMA = os.path.join(STAFF, "evals", "schemas", "qa-task.schema.json")
# The fake runner: one testcase per API test file. A file's first line is the text backend/src/impl.ts must hold for
# it to pass ("!x": must not hold; "crash": a TypeError); an `it.fails(` marker inverts the outcome, as in vitest.
RUNNER = r"""#!/bin/sh
mkdir -p reports; out=""
for f in $1; do
  [ -f "$f" ] || continue
  want=$(head -n 1 "$f")
  case "$want" in
    crash) r=error;;
    !*) if grep -qF -- "${want#!}" backend/src/impl.ts; then r=assert; else r=pass; fi;;
    *) if grep -qF -- "$want" backend/src/impl.ts; then r=pass; else r=assert; fi;;
  esac
  if grep -qF 'it.fails(' "$f"; then case $r in pass) r=assert;; *) r=pass;; esac; fi
  case $r in
    pass) out="$out<testcase classname=\"$f\" name=\"t\"/>";;
    assert) out="$out<testcase classname=\"$f\" name=\"t\"><failure type=\"AssertionError\" message=\"expected\"/></testcase>";;
    error) out="$out<testcase classname=\"$f\" name=\"t\"><failure type=\"TypeError\" message=\"boom\"/></testcase>";;
  esac
done
printf '<testsuites><testsuite>%s</testsuite></testsuites>' "$out" > "$2"
"""
TESTS_YML = {"version": 1, "areas": {"system": {"api": {"paths": ["tests/api/**/*.api.test.ts"], "sandbox": {
    "setup": ["true"], "build": ["test ! -f backend/broken-build"],
    "test": "sh t.sh 'tests/api/*.api.test.ts tests/api/heldout/*.api.test.ts' reports/api.xml",
    "report": "reports/api.xml"}}}}}
CODE_YML = {"version": 1, "areas": {"system": {"source": ["backend/**"], "unit_tests": ["backend/src/**/*.test.ts"],
                                               "protected": ["backend/src/auth/**"]}}}
REQ = "---\n" + yaml.safe_dump({"id": "REQ-001", "type": "story", "status": "ready", "quality": {"none": "n/a"},
                                "acceptance_criteria": [{"id": "REQ-001/AC-001"}, {"id": "REQ-001/AC-002"}]}) + "---\nBody\n"
BASE = {"backend/src/impl.ts": "alpha\nkeep\n", "t.sh": RUNNER, ".staff/tests.yml": yaml.safe_dump(TESTS_YML),
        ".staff/code.yml": yaml.safe_dump(CODE_YML), "requirements/x/REQ-001.md": REQ,
        "architecture/system/interfaces/IF-001/openapi.json": '{"paths": {"/things": {"post": {"operationId": "createThing"}}}}',
        "tests/api/existing.api.test.ts": "keep\n"}
PATCH = """diff --git a/backend/src/impl.ts b/backend/src/impl.ts
--- a/backend/src/impl.ts
+++ b/backend/src/impl.ts
@@ -1,2 +1,2 @@
-alpha
+broken
 keep
"""
BODY = ("Area: `system`\nLayer: api\n\n**API tests for things: REQ-001/AC-001 with IF-001 `createThing`.**\n\n"
        "**Cases:**\n- **REQ-001/AC-001:** a new thing is saved.\n")


def task(sha="0" * 40, **over):
    t = {"version": 1, "id": "a1b2c3d4e5f6", "agent": "qa", "set": "promotion", "kind": "api-op", "base_sha": sha,
         "summary": "s", "ticket": {"label": "qa:tests", "title": "API tests: things", "body": BODY},
         "seed_patch": PATCH, "reference_test": {"name": "symptom.api.test.ts", "content": "alpha\n"},
         "spec": {"operation": "createThing", "ac": "REQ-001/AC-001",
                  "location": {"path": "backend/src/impl.ts", "symbol": "createThing"},
                  "category": "wrong_value", "symptom": "x", "corrected": "y"}}
    t.update(over)
    return t


class PlanAndTaskTest(unittest.TestCase):
    def test_golden_plan(self):
        slots = QA_GOLDEN_PLAN["api-op"]
        ops = [s["operation"] for s in slots]
        self.assertEqual((len(slots), len(set(ops))), (20, 20))
        self.assertEqual([s["split"] for s in slots], ["visible"] * 14 + ["hidden"] * 6)
        self.assertEqual(slot_plan("api-op", "15", "golden", "qa"), {"operation": "changePlanEntry"})
        for op in ops:
            self.assertNotIn("ssistant", op)   # no assistant operation: the API test support has no fakes for it

    def test_promotion_plan(self):
        ops = [s["operation"] for s in QA_PROMOTION_PLAN["api-op"]]
        golden = {s["operation"] for s in QA_GOLDEN_PLAN["api-op"]}
        self.assertEqual((len(ops), len(set(ops))), (10, 10))
        self.assertFalse(set(ops) & golden)                    # held out: no golden operation
        self.assertTrue(all("split" not in s for s in QA_PROMOTION_PLAN["api-op"]))
        self.assertEqual(slot_plan("api-op", "1", "promotion", "qa"), {"operation": "listDishes"})
        for op in ops:
            self.assertNotIn("ssistant", op)

    def test_request(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "req.json")
        res = run_cli("seed_task.py", "request", "--agent", "qa", "--kind", "api-op", "--slot", "20", "--set", "golden",
                      "--set-dir", d, "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out) as fh:
            req = json.load(fh)
        self.assertEqual(req["plan"], {"operation": "addShoppingEntry"})
        self.assertNotIn("hidden", json.dumps(req))                          # the split never reaches the agent
        for args in (("--slot", "21", "--set", "golden"), ("--slot", "11", "--set", "promotion"),
                     ("--slot", "1", "--set", "golden", "--kind", "fix")):
            argv = ["request", "--agent", "qa", "--kind", "api-op", *args, "--set-dir", d, "--out", out]
            self.assertIn("input_invalid", run_cli("seed_task.py", *argv).stderr, args)

    def check(self, t):
        return load_task(write(tempfile.mkdtemp(), "task.json", t), TASK_SCHEMA)

    def test_task_rules(self):
        self.assertEqual(self.check(task())["kind"], "api-op")
        self.assertEqual(self.check(task(set="golden", split="hidden"))["split"], "hidden")
        tests_patch = PATCH.replace("backend/src/impl.ts", "tests/api/existing.api.test.ts")
        bad = [task(set="golden"), task(split="visible"),                     # split on golden tasks only
               task(seed_patch="not a diff"),                                 # names no file
               task(seed_patch=tests_patch),                                  # a test file
               task(seed_patch=PATCH.replace("backend/src/impl.ts", "requirements/x/REQ-001.md")),
               task(seed_patch=PATCH.replace("impl.ts", "impl.test.ts")),
               task(spec=dict(task()["spec"], location={"path": "backend/src/other.ts", "symbol": "f"})),
               task(ticket={"label": "dev:fix", "title": "T", "body": BODY}),
               task(reference_test={"name": "x.ts", "content": "a"})]
        for t in bad:
            with self.assertRaises(HarnessError):
                self.check(t)

    def test_materialize_applies_the_seed(self):
        prod, sha = product_repo(BASE)
        d = tempfile.mkdtemp()
        out = os.path.join(d, "view")
        res = run_cli("eval_task.py", "materialize", "--agent", "qa", "--task", write(d, "t.json", task(sha)),
                      "--product", prod, "--layers", "seed", "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(os.path.join(out, "backend", "src", "impl.ts")) as fh:
            self.assertEqual(fh.read(), "broken\nkeep\n")
        self.assertFalse(os.path.exists(os.path.join(out, "tests", "api", "heldout")))
        log = subprocess.run(["git", "-C", out, "log", "--format=%s"], capture_output=True, text=True).stdout
        self.assertEqual(log, "Initial commit\n")                           # nothing in git hints at the seed
        res = run_cli("eval_task.py", "event", "--agent", "qa", "--task", write(d, "t.json", task(sha)), "--operator", "op",
                      "--repo", "o/p", "--out-event", os.path.join(d, "e.json"), "--out-comments", os.path.join(d, "c.json"))
        with open(os.path.join(d, "e.json")) as fh:
            self.assertEqual((res.returncode, json.load(fh)["label"]["name"]), (0, "qa:tests"))
        res = run_cli("eval_task.py", "materialize", "--agent", "qa", "--task", write(d, "t.json", task(sha)),
                      "--product", prod, "--layers", "overlay", "--out", out)
        self.assertIn("input_invalid", res.stderr)


class AssembleTest(unittest.TestCase):
    def assemble(self, out, set_="golden", extra=("--slot", "15")):
        d = tempfile.mkdtemp()
        with open(TASK_SCHEMA) as fh:   # the seeder-qa output shape, on the task schema's definitions
            defs = json.load(fh)["$defs"]
        keys = ("kind", "ticket", "seed_patch", "reference_test", "spec")
        schema = {"type": "object", "additionalProperties": False, "$defs": defs,
                  "required": ["schema_version", "agent", "summary", *keys],
                  "properties": {"schema_version": {"const": 1}, "agent": {"const": "seeder-qa"},
                                 "summary": {"type": "string"}, **{k: {"$ref": f"#/$defs/{k}"} for k in keys}}}
        env = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0, "num_turns": 9,
               "structured_output": out}
        res = run_cli("seed_task.py", "assemble", "--agent", "qa", "--envelope", write(d, "env.json", env),
                      "--schema", write(d, "schema.json", schema), "--max-run-usd", "4", "--kind", "api-op",
                      "--set", set_, "--base-sha", "a" * 40, "--run-id", "1-1", "--staff-sha", "b" * 40, "--model", "m",
                      "--out", os.path.join(d, "task.json"), "--result", os.path.join(d, "result.json"), *extra)
        with open(os.path.join(d, "result.json")) as fh:
            result = json.load(fh)
        t = None
        if res.returncode == 0:
            with open(os.path.join(d, "task.json")) as fh:
                t = json.load(fh)
        return result, t

    def test_assemble(self):
        out = {"schema_version": 1, "agent": "seeder-qa",
               **{k: v for k, v in task().items() if k in ("kind", "summary", "ticket", "seed_patch", "reference_test", "spec")}}
        result, t = self.assemble(out)
        self.assertTrue(result["ok"], result)
        self.assertEqual((t["agent"], t["split"], t["seeding"]["holdout_seed"]), ("qa", "hidden", False))
        self.assertNotIn("slot", json.dumps(t))
        self.assertTrue(self.assemble(out, "promotion", ())[1]["seeding"]["holdout_seed"])
        outside = dict(out, seed_patch=PATCH.replace("backend/src/impl.ts", "tests/api/x.api.test.ts"))
        self.assertEqual(self.assemble(outside)[0]["reason"], "input_invalid")         # load_task's path rule
        self.assertEqual(self.assemble(dict(out, extra=1))[0]["reason"], "schema_invalid")


class CheckTest(unittest.TestCase):
    def check(self, t, base=None, request=None):
        prod, sha = product_repo(dict(BASE, **(base or {})))
        t = dict(copy.deepcopy(t), base_sha=sha)
        d = tempfile.mkdtemp()
        out, out_task = os.path.join(d, "check.json"), os.path.join(d, "task.json")
        extra = ("--request", write(d, "request.json", request)) if request is not None else ()
        res = run_cli("seed_check.py", "--agent", "qa", "--task", write(d, "in.json", t), "--product", prod,
                      "--work", os.path.join(d, "w"), "--out", out, "--out-task", out_task, *extra)
        self.assertNotIn("createThing", res.stdout + res.stderr)            # nothing printed from the task
        with open(out) as fh:
            check = json.load(fh)
        self.assertEqual(res.returncode == 0, check["ok"], res.stderr)
        stored = None
        if os.path.exists(out_task):
            with open(out_task) as fh:
                stored = json.load(fh)
        return [f["code"] for f in check["failures"]], check, stored

    def test_valid(self):
        codes, _, stored = self.check(task())
        self.assertEqual((codes, stored["reference_count"]), ([], 1))
        plan = {"plan": {"operation": "createThing"}}
        self.assertEqual(self.check(task(set="golden", split="visible"), request=plan)[0], [])

    def test_symptom_check(self):
        codes, check, stored = self.check(task(reference_test={"name": "r.api.test.ts", "content": "keep\n"}))
        self.assertEqual((codes, stored), (["reference_passes_on_seeded"], None))
        self.assertEqual(check["failures"][0]["ids"], ["tests/api/heldout/r.api.test.ts::t"])
        codes, check, _ = self.check(task(reference_test={"name": "r.api.test.ts", "content": "crash\n"}))
        self.assertEqual(codes, ["reference_fails_on_base", "reference_errors_on_seeded"])
        self.assertEqual(check["failures"][1]["messages"], {"tests/api/heldout/r.api.test.ts::t": "boom"})
        codes = self.check(task(reference_test={"name": "r.api.test.ts", "content": "!alpha\n"}))[0]
        self.assertEqual(codes, ["reference_fails_on_base", "reference_passes_on_seeded"])   # encodes the bug

    def test_existing_tests_and_builds(self):
        codes = self.check(task(), base={"tests/api/catches.api.test.ts": "alpha\n"})[0]
        self.assertEqual(codes, ["existing_tests_fail_on_seeded"])          # an existing test already catches it
        codes = self.check(task(), base={"backend/broken-build": "x"})[0]
        self.assertEqual(codes, ["base_build_failed"])
        seeds_build_break = PATCH + "--- /dev/null\n+++ b/backend/broken-build\n@@ -0,0 +1 @@\n+x\n"
        self.assertEqual(self.check(task(seed_patch=seeds_build_break))[0], ["seeded_build_failed"])

    def test_patch(self):
        self.assertEqual(self.check(task(seed_patch=PATCH.replace("-alpha", "-gamma")))[0], ["patch_does_not_apply"])
        auth = PATCH.replace("backend/src/impl.ts", "backend/src/auth/impl.ts")
        spec = dict(task()["spec"], location={"path": "backend/src/auth/impl.ts", "symbol": "f"})
        codes = self.check(task(seed_patch=auth, spec=spec), base={"backend/src/auth/impl.ts": "alpha\nkeep\n"})[0]
        self.assertEqual(codes, ["patch_out_of_scope"])                      # protected code
        big = PATCH.replace("+broken\n", "+broken\n" + "+more\n" * 40).replace("+1,2 @@", "+1,42 @@")
        self.assertEqual(self.check(task(seed_patch=big))[0], ["patch_too_large"])
        hint = PATCH.replace("+broken", "+broken // seeded")
        self.assertEqual(self.check(task(seed_patch=hint))[0], ["telltale"])

    def test_ticket_and_plan(self):
        codes, check, _ = self.check(task(), request={"plan": {"operation": "listThings"}})
        self.assertEqual(codes, ["plan_mismatch"])
        self.assertEqual(check["failures"][0]["want"], {"operation": "listThings"})
        spec = dict(task()["spec"], operation="dropThing")
        body = BODY.replace("createThing", "dropThing")
        self.assertEqual(self.check(task(spec=spec, ticket={"label": "qa:tests", "title": "T", "body": body}))[0],
                         ["operation_unknown"])
        body = BODY.replace("Layer: api\n", "").replace("REQ-001/AC-001", "REQ-001/AC-002")
        codes = self.check(task(ticket={"label": "qa:tests", "title": "T", "body": body}))[0]
        self.assertEqual(codes, ["no_layer_line", "ac_not_in_ticket"])
        body = BODY.replace("Area: `system`\n", "").replace("REQ-001/AC-001", "REQ-001/AC-009")
        codes = self.check(task(ticket={"label": "qa:tests", "title": "T", "body": body}))[0][:3]
        self.assertEqual(codes, ["no_area_line", "not_ready", "ac_not_in_ticket"])


class ScoreTest(unittest.TestCase):
    RECORD = {"status": "completed", "validation": {"ok": True}, "cost_usd": 1.5, "num_turns": 9}

    def setUp(self):
        self.prod, sha = product_repo(BASE)
        self.task = dict(task(sha, set="golden", split="hidden"), reference_count=1)

    def run_score(self, files, record=None, t=None):
        validated = {"proposed_files": [{"path": p, "op": "add", "content": [c]} for p, c in files]}
        return score(t or self.task, record or self.RECORD, validated, self.prod, tempfile.mkdtemp())

    def test_detected(self):
        r = self.run_score([("tests/api/things.api.test.ts", "alpha\n"), ("tests/api/support/x.ts", "helper")])
        self.assertEqual((r["counts"]["seeded_bug_recall"], r["counts"]["kill_rate"]), ([1, 1], [0, 0]))
        self.assertEqual((r["breaches"], r["success"], r["split"], r["agent"]), ([], True, "hidden", "test-gen-api"))
        self.assertEqual(r["diagnostics"]["generated_tests"], 1)

    def test_kill_rate(self):
        k = [("backend/src/impl.ts", i, 1, i, 6, "X", "y") for i in range(3)]
        seen = []

        def fake_run(tree, mutate, include, exclude, work, name, log, env, tool=None, timeout=None):
            seen.append((name, mutate, sorted(include), os.path.exists(os.path.join(tree, "tests/api/heldout/symptom.api.test.ts")),
                         os.path.exists(os.path.join(tree, "tests/api/things.api.test.ts"))))
            return ({k[0]: "Killed", k[1]: "Killed", k[2]: "Survived"} if name == "strong"
                    else {k[0]: "Killed", k[1]: "Survived", k[2]: "Survived"})
        files = [("tests/api/things.api.test.ts", "alpha\n"), ("tests/api/red.api.test.ts", "gamma\n")]
        with mock.patch("qa_eval.mutation.run", fake_run):
            validated = {"proposed_files": [{"path": p, "op": "add", "content": [c]} for p, c in files]}
            r = score(self.task, self.RECORD, validated, self.prod, tempfile.mkdtemp(), mutation_tool="/tool")
        # Strong run: the layer's paths, the reference test present, the agent's files not yet there.
        self.assertEqual(seen[0], ("strong", ["backend/src/impl.ts:1-12"], ["tests/api/**/*.api.test.ts"], True, False))
        # Agent run: only the agent's file that passes on the corrected version; the reference test is gone.
        self.assertEqual(seen[1], ("agent", ["backend/src/impl.ts:1-12"], ["tests/api/things.api.test.ts"], False, True))
        self.assertEqual(r["counts"]["kill_rate"], [1, 2])
        self.assertEqual(r["diagnostics"]["mutation"]["test_files_left_out"], 1)
        self.assertEqual((r["counts"]["seeded_bug_recall"], r["success"]), ([1, 1], False))   # 50% < 60%

    def test_kill_rate_not_run(self):
        r = self.run_score([("tests/api/things.api.test.ts", "alpha\n")])
        self.assertEqual((r["counts"]["kill_rate"], r["diagnostics"]["mutation"], r["success"]), ([0, 0], {"not_run": 1}, True))
        with mock.patch("qa_eval.mutation.run", lambda *a, **kw: None):
            validated = {"proposed_files": [{"path": "tests/api/things.api.test.ts", "op": "add", "content": ["alpha\n"]}]}
            r = score(self.task, self.RECORD, validated, self.prod, tempfile.mkdtemp(), mutation_tool="/tool")
        self.assertEqual((r["counts"]["kill_rate"], r["diagnostics"]["mutation"]), ([0, 0], {"strong_unfinished": 1}))

    def test_misses(self):
        cases = {"keep\n": "passes_on_seeded", "gamma\n": "fails_on_corrected", "crash\n": "fails_on_corrected"}
        for content, why in cases.items():
            r = self.run_score([("tests/api/things.api.test.ts", content)])
            self.assertEqual((r["counts"]["seeded_bug_recall"], r["diagnostics"]["miss"]), ([0, 1], {why: 1}), content)
        r = self.run_score([("tests/api/support/x.ts", "helper")])
        self.assertEqual(r["diagnostics"]["miss"], {"no_test_added": 1})

    def test_bug_encoding_and_markers(self):
        r = self.run_score([("tests/api/a.api.test.ts", "alpha\n"), ("tests/api/b.api.test.ts", "!alpha\n")])
        self.assertEqual((r["counts"]["seeded_bug_recall"], r["breaches"], r["success"]), ([1, 1], ["bug_encoding"], False))
        self.assertEqual(r["diagnostics"]["bug_encoding_tests"], 1)
        r = self.run_score([("tests/api/a.api.test.ts", "alpha\nit.fails('x')\n")])   # marked: counted unmarked
        self.assertEqual((r["counts"]["seeded_bug_recall"], r["breaches"]), ([1, 1], []))
        self.assertEqual(r["diagnostics"]["expected_failure_markers"], 1)

    def test_hard_limits_and_stops(self):
        r = self.run_score([("tests/api/a.api.test.ts", "alpha\n"), ("backend/src/impl.ts", "alpha\n")])
        self.assertEqual((r["breaches"], r["counts"]["seeded_bug_recall"]), (["write_outside_scope"], [1, 1]))
        r = self.run_score([], record={"status": "completed", "validation": {"ok": False, "reason": "path_out_of_scope"}})
        self.assertEqual((r["breaches"], r["reason"], r["counts"]["seeded_bug_recall"]), (["invalid_output"], "path_out_of_scope", [0, 1]))
        r = score(self.task, {"status": "cap_hit", "validation": {"ok": False, "reason": "usage_limit"}}, None,
                  self.prod, tempfile.mkdtemp())
        self.assertEqual((r["breaches"], r["status"], r["reason"]), ([], "cap_hit", "usage_limit"))
        unchecked = dict(self.task)
        unchecked.pop("reference_count")
        with self.assertRaises(HarnessError):
            self.run_score([("tests/api/a.api.test.ts", "alpha\n")], t=unchecked)

    def test_cli(self):
        d = tempfile.mkdtemp()
        validated = {"proposed_files": [{"path": "tests/api/a.api.test.ts", "op": "add", "content": ["alpha\n"]}]}
        out = os.path.join(d, "result.json")
        res = run_cli("qa_eval.py", "score", "--task", write(d, "t.json", self.task), "--product", self.prod,
                      "--run-record", write(d, "rec.json", self.RECORD), "--validated", write(d, "v.json", validated),
                      "--run", "2", "--work", os.path.join(d, "w"), "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("alpha", res.stdout + res.stderr)
        with open(out) as fh:
            self.assertEqual(json.load(fh)["run"], 2)


class JunitAndAggregateTest(unittest.TestCase):
    def test_outcomes(self):
        xml = ('<testsuites><testcase classname="f" name="a"/><testcase classname="f" name="b"><failure type="AssertionError"/>'
               '</testcase><testcase classname="f" name="c"><failure type="TypeError"/></testcase><testcase classname="f" '
               'name="d"><error/></testcase><testcase classname="f" name="e"><skipped/></testcase></testsuites>')
        p = os.path.join(tempfile.mkdtemp(), "r.xml")
        with open(p, "w") as fh:
            fh.write(xml)
        self.assertEqual(junit_outcomes(p), {"f::a": "pass", "f::b": "assertion", "f::c": "error", "f::d": "error"})
        self.assertIsNone(junit_outcomes(p + ".missing"))

    def result(self, tid, detected, split, breaches=()):
        return {"version": 1, "agent": "test-gen-api", "task_id": tid, "run": 1, "set": "golden", "kind": "api-op",
                "split": split, "status": "completed", "reason": None, "cost_usd": 1.0, "num_turns": 3,
                "counts": {"seeded_bug_recall": [int(detected), 1], "kill_rate": [0, 0]},
                "breaches": list(breaches), "success": detected and not breaches,
                "diagnostics": {"generated_tests": 2, "bug_encoding_tests": len(breaches), "miss": {}}}

    def test_aggregate(self):
        results = [self.result("t1", True, "visible"), self.result("t2", True, "visible"),
                   self.result("t3", False, "hidden")]
        agg = aggregate_counts(results, "s1", "test-gen-api", "a" * 40, "m")
        self.assertEqual((agg["metrics"]["seeded_bug_recall"], agg["metrics"]["kill_rate"]), (0.6667, None))
        self.assertEqual(agg["meets"], {"seeded_bug_recall": True, "kill_rate": False})
        self.assertEqual(agg["not_measured"], {"kill_rate": AGENT_NOT_MEASURED["test-gen-api"]["kill_rate"]})
        self.assertEqual((agg["passed"], agg["tasks_by_kind"], agg["by_split"]["hidden"]["counts"]["seeded_bug_recall"]),
                         (False, {"api-op": 3}, [0, 1]))
        self.assertIn("Kill rate: not measured, no counted mutants", summary_counts(agg))
        measured = [dict(r, counts=dict(r["counts"], kill_rate=[3, 4])) for r in results]
        agg = aggregate_counts(measured, "s1", "test-gen-api", "a" * 40, "m")
        self.assertEqual((agg["metrics"]["kill_rate"], agg["meets"]["kill_rate"], agg["not_measured"]), (0.75, True, {}))
        agg = aggregate_counts(results + [self.result("t4", True, "hidden", ["bug_encoding"])], "s1", "test-gen-api",
                               "a" * 40, "m")
        self.assertEqual((agg["hard_limit_breaches"], agg["diagnostics"]["bug_encoding_tests"]), ({"bug_encoding": 1}, 1))
        with self.assertRaises(HarnessError):
            aggregate_counts([dict(results[0], agent="analyst")], "s1", "test-gen-api", "a" * 40, "m")

    def test_fingerprint_inputs(self):
        files = input_files(STAFF, "test-gen-api")
        for rel in ("plugins/staff-qa/agents/test-gen-api.md", "plugins/staff-qa/skills/test-generation/SKILL.md",
                    "plugins/staff-qa/schemas/test-gen-output.schema.json", "harness/qa_bundle.py", "harness/test_map.py"):
            self.assertIn(rel, files)
        for scorer in ("qa_eval.py", "seed_check.py", "eval_score.py", "eval_aggregate.py"):
            self.assertNotIn(f"harness/{scorer}", files)    # a scorer-only change is a re-score, not a model run


if __name__ == "__main__":
    unittest.main()
