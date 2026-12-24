"""Eval planning (eval_plan.py): the agent-input fingerprint and the targeted re-run's reuse split."""
import json
import os
import shutil
import tempfile
import unittest

from helpers import HARNESS, STAFF, run_cli
from common import HarnessError
from eval_plan import AGENT_INPUTS, fingerprint, input_files, local_imports, plan_reuse, workflow_env

ENV = {"CLAUDE_CODE_VERSION": "2.1.329", "MAX_RUN_USD": "4", "MAX_TURNS": "30"}
WORKFLOW = "name: eval-architect\nenv:\n  CLAUDE_CODE_VERSION: 2.1.329\n  MAX_RUN_USD: \"4\"\n  MAX_TURNS: 30\n" \
           "  MODEL: ${{ vars.ARCHITECT_MODEL }}\njobs: {}\n"
SHA_A, SHA_B, SHA_C = "a" * 40, "b" * 40, "c" * 40
DEV_ENV = {"CLAUDE_CODE_VERSION": "2.1.329", "MAX_RUN_USD": "6", "MAX_TURNS": "40",
           "DEVELOPER_BOT_LOGIN": "diet-companion-engineering[bot]", "WORK_COMMANDS": "{}"}
DEV_WORKFLOW = "name: eval\nenv:\n  CLAUDE_CODE_VERSION: 2.1.329\n  MAX_RUN_USD: \"6\"\n  MAX_TURNS: \"40\"\n" \
               "  DEVELOPER_BOT_LOGIN: diet-companion-engineering[bot]\n  WORK_COMMANDS: \"{}\"\n  MODEL: ${{ vars.DEVELOPER_MODEL }}\njobs: {}\n"


def staff_copy():
    """A copy of this staff tree's plugins/ and harness/ (no tests), to change files in."""
    d = tempfile.mkdtemp()
    shutil.copytree(os.path.join(STAFF, "plugins"), os.path.join(d, "plugins"))
    shutil.copytree(HARNESS, os.path.join(d, "harness"), ignore=shutil.ignore_patterns("tests", "__pycache__"))
    return d


def append(staff, rel, text="\nchanged\n"):
    with open(os.path.join(staff, rel), "a", encoding="utf-8") as fh:
        fh.write(text)


class FingerprintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.staff = staff_copy()
        cls.base = fingerprint(cls.staff, "architect", "m", ENV)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.staff)

    def changed(self, rel):
        staff = staff_copy()
        try:
            append(staff, rel)
            return fingerprint(staff, "architect", "m", ENV) != self.base
        finally:
            shutil.rmtree(staff)

    def test_deterministic(self):
        self.assertRegex(self.base, r"^[0-9a-f]{64}$")
        self.assertEqual(fingerprint(self.staff, "architect", "m", ENV), self.base)
        self.assertEqual(fingerprint(STAFF, "architect", "m", ENV), self.base)    # caches and tests don't count

    def test_local_imports_are_transitive(self):
        mods = local_imports(HARNESS, "validate_output.py")
        self.assertTrue({"validate_output.py", "common.py", "contract.py", "code_map.py", "dev_bundle.py",
                         "test_map.py"} <= mods)
        self.assertNotIn("yaml.py", mods)
        files = input_files(self.staff, "architect")
        for script in AGENT_INPUTS["architect"]["entry_scripts"]:
            self.assertIn(f"harness/{script}", files)
        for scorer in ("harness/arch_eval.py", "harness/eval_aggregate.py", "harness/eval_plan.py"):
            self.assertNotIn(scorer, files)

    def test_preloaded_skills_from_the_front_matter(self):
        files = input_files(self.staff, "architect")
        for skill in ("staff-core/skills/strategy-shared", "staff-engineering/skills/architecture-model",
                      "staff-engineering/skills/architecture-design", "staff-engineering/skills/architecture-reference"):
            self.assertIn(f"plugins/{skill}/SKILL.md", files)
        self.assertFalse([f for f in files if "/skills/developer-" in f])
        self.assertEqual(files, sorted(files))

    def test_agent_inputs_change_it(self):
        for rel in ("plugins/staff-engineering/agents/architect.md",
                    "plugins/staff-engineering/skills/architecture-design/SKILL.md",
                    "plugins/staff-core/skills/strategy-shared/SKILL.md",
                    "plugins/staff-engineering/schemas/architect-output.schema.json",
                    "plugins/staff-engineering/.claude-plugin/plugin.json",
                    "harness/validate_output.py", "harness/dev_bundle.py", "harness/common.py",
                    "harness/requirements.txt"):
            self.assertTrue(self.changed(rel), rel)

    def test_other_files_do_not(self):
        for rel in ("harness/arch_eval.py", "harness/eval_aggregate.py", "harness/eval_score.py",
                    "plugins/staff-engineering/agents/developer.md",
                    "plugins/staff-engineering/skills/developer-implementation/SKILL.md",
                    "plugins/staff-product/agents/analyst.md"):
            self.assertFalse(self.changed(rel), rel)

    def test_params_change_it(self):
        self.assertNotEqual(fingerprint(self.staff, "architect", "m2", ENV), self.base)
        for key in ENV:
            self.assertNotEqual(fingerprint(self.staff, "architect", "m", dict(ENV, **{key: "9"})), self.base, key)

    def test_refusals(self):
        with self.assertRaises(HarnessError):
            fingerprint(self.staff, "reviewer", "m", ENV)                       # not in the table
        staff = staff_copy()
        try:
            os.remove(os.path.join(staff, "harness", "run_record.py"))    # an entry script
            with self.assertRaises(HarnessError):
                fingerprint(staff, "architect", "m", ENV)
        finally:
            shutil.rmtree(staff)

    def test_workflow_env(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "w.yml")
        with open(path, "w") as fh:
            fh.write(WORKFLOW)
        self.assertEqual(workflow_env(path, "architect"), ENV)
        with open(path, "w") as fh:
            fh.write("env:\n  MAX_TURNS: 30\n")
        with self.assertRaises(HarnessError):
            workflow_env(path, "architect")

    def test_cli(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "w.yml")
        with open(path, "w") as fh:
            fh.write(WORKFLOW)
        res = run_cli("eval_plan.py", "fingerprint", "--staff", self.staff, "--agent", "architect", "--model", "m",
                      "--workflow", path)
        self.assertEqual((res.returncode, res.stdout.strip()), (0, self.base), res.stderr)


class DeveloperFingerprintTest(unittest.TestCase):
    """The Developer's row (S-DEV-036 golden set): its agent job's inputs, not the Architect's or the scorer's."""

    @classmethod
    def setUpClass(cls):
        cls.staff = staff_copy()
        cls.base = fingerprint(cls.staff, "developer", "m", DEV_ENV)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.staff)

    def changed(self, rel):
        staff = staff_copy()
        try:
            append(staff, rel)
            return fingerprint(staff, "developer", "m", DEV_ENV) != self.base
        finally:
            shutil.rmtree(staff)

    def test_inputs(self):
        self.assertEqual(fingerprint(STAFF, "developer", "m", DEV_ENV), self.base)
        self.assertNotEqual(fingerprint(self.staff, "architect", "m", ENV), self.base)
        files = input_files(self.staff, "developer")
        for skill in ("staff-core/skills/strategy-shared", "staff-engineering/skills/developer-change-contract",
                      "staff-engineering/skills/developer-implementation", "staff-engineering/skills/developer-reference"):
            self.assertIn(f"plugins/{skill}/SKILL.md", files)
        for script in AGENT_INPUTS["developer"]["entry_scripts"] + ("common.py", "code_map.py", "contract.py", "test_map.py", "command_runner.py", "model_container.py",
                                                                      "egress_proxy.py"):
            self.assertIn(f"harness/{script}", files)
        self.assertFalse([f for f in files if "/skills/architecture-" in f])
        for scorer in ("eval_score.py", "work_sandbox.py", "seed_check.py", "eval_aggregate.py", "arch_eval.py"):
            self.assertNotIn(f"harness/{scorer}", files)

    def test_agent_inputs_change_it(self):
        for rel in ("plugins/staff-engineering/agents/developer.md",
                    "plugins/staff-engineering/skills/developer-implementation/SKILL.md",
                    "plugins/staff-engineering/skills/developer-reference/SKILL.md",
                    "plugins/staff-core/skills/strategy-shared/SKILL.md",
                    "plugins/staff-engineering/schemas/developer-output.schema.json",
                    "plugins/staff-engineering/schemas/code-map.schema.json",
                    "plugins/staff-engineering/.claude-plugin/plugin.json",
                    "harness/dev_bundle.py", "harness/build_input.py", "harness/eval_task.py", "harness/common.py",
                    "harness/requirements.txt"):
            self.assertTrue(self.changed(rel), rel)

    def test_other_files_do_not(self):
        for rel in ("harness/eval_score.py", "harness/work_sandbox.py", "harness/seed_check.py",
                    "harness/eval_aggregate.py", "plugins/staff-engineering/agents/architect.md",
                    "plugins/staff-engineering/skills/architecture-design/SKILL.md",
                    "plugins/staff-engineering/schemas/architect-output.schema.json",
                    "plugins/staff-meta/agents/seeder-developer.md"):
            self.assertFalse(self.changed(rel), rel)

    def test_params_change_it(self):
        for key in DEV_ENV:
            self.assertNotEqual(fingerprint(self.staff, "developer", "m", dict(DEV_ENV, **{key: "9"})), self.base, key)
        d = tempfile.mkdtemp()
        path = os.path.join(d, "eval.yml")
        with open(path, "w") as fh:
            fh.write(DEV_WORKFLOW)
        self.assertEqual(workflow_env(path, "developer"), DEV_ENV)
        with self.assertRaises(HarnessError):
            workflow_env(path.replace("eval.yml", "missing.yml"), "developer")
        with open(path, "w") as fh:
            fh.write(WORKFLOW)                                                  # eval-architect.yml has no bot login
        with self.assertRaises(HarnessError):
            workflow_env(path, "developer")

    def test_reuse(self):
        d = tempfile.mkdtemp()
        cells = [{"id": f"{n:012d}", "base_sha": "0" * 40, "run": 1} for n in range(3)]
        for cell, rec in zip(cells, (dict(record(), agent="developer"), dict(record(reason="usage_limit"), agent="developer"),
                                     record())):
            os.makedirs(os.path.join(d, f"agent-{cell['id']}-1"))
            with open(os.path.join(d, f"agent-{cell['id']}-1", "run-record.json"), "w") as fh:
                json.dump(rec, fh)
        plan = plan_reuse({"include": cells}, d, "developer", self.base, "m", {SHA_A: self.staff}, DEV_ENV)
        self.assertEqual(([c["id"] for c in plan["reuse"]["include"]], plan["counts"]["infra"], plan["counts"]["other_cell"]),
                         ([cells[0]["id"]], 1, 1))                              # an Architect record is another cell


def record(model="m", staff_sha=SHA_A, reason=None, base="0" * 40, status=None):
    return {"record_kind": "agent_run", "agent": "architect", "model": model, "staff_sha": staff_sha,
            "product_sha": base, "status": status or ("completed" if not reason else "crashed"),
            "validation": {"ok": not reason, "reason": reason}}


class RecordName(unittest.TestCase):
    def test_a_ticket_review_is_reused_under_the_live_agents_name(self):
        env = {k: "1" for k in AGENT_INPUTS["reviewer-ticket"]["env"]}
        fp = fingerprint(STAFF, "reviewer-ticket", "m", env)
        cell = {"id": "a1b2c3d4e5f6", "base_sha": "0" * 40, "run": 1}
        for name, reused in (("reviewer", 1), ("reviewer-ticket", 0), ("architect", 0)):
            d = tempfile.mkdtemp()
            os.makedirs(os.path.join(d, "agent-a1b2c3d4e5f6-1"))
            with open(os.path.join(d, "agent-a1b2c3d4e5f6-1", "run-record.json"), "w") as fh:
                json.dump(dict(record(), agent=name), fh)
            plan = plan_reuse({"include": [cell]}, d, "reviewer-ticket", fp, "m", {SHA_A: STAFF}, env)
            self.assertEqual(plan["counts"]["reuse"], reused, name)


class ReuseTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.agents = os.path.join(self.d, "agents")
        os.makedirs(self.agents)
        self.staff_a = staff_copy()
        self.staff_b = staff_copy()                                             # a re-pin with only scorer changes
        append(self.staff_b, "harness/arch_eval.py")
        self.staff_c = staff_copy()                                             # a re-pin that changed the Architect
        append(self.staff_c, "plugins/staff-engineering/agents/architect.md")
        self.fp = fingerprint(self.staff_a, "architect", "m", ENV)
        self.staff_at = {SHA_A: self.staff_a, SHA_B: self.staff_b, SHA_C: self.staff_c}

    def tearDown(self):
        for d in (self.d, self.staff_a, self.staff_b, self.staff_c):
            shutil.rmtree(d)

    def cell(self, n, run=1):
        return {"id": f"{n:012d}", "base_sha": "0" * 40, "run": run}

    def put(self, cell, rec):
        d = os.path.join(self.agents, f"agent-{cell['id']}-{cell['run']}")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "run-record.json"), "w") as fh:
            fh.write(rec if isinstance(rec, str) else json.dumps(rec))

    def test_split(self):
        cases = [  # (record or None, reused?)
            (record(), True),
            (record(reason="stage_violation"), True),                            # agent-caused: never re-run
            (record(reason="schema_invalid"), True),
            (record(reason="max_turns", status="cap_hit"), True),
            (record(reason="claude_timeout", status="timeout"), True),
            (record(staff_sha=SHA_B), True),                                    # re-pinned, same agent inputs
            (record(reason="usage_limit"), False),
            (record(reason="job_cancelled"), False),
            (record(reason="read_job_failed"), False),                          # failed before the model ran
            (dict(record(reason="read_job_failed"), num_turns=0, cost_usd=0), False),
            (dict(record(reason="read_job_failed"), num_turns=9, cost_usd=0.8), True),   # after: the agent's
            (None, False),                                                      # no artifact
            ("{not json", False),                                               # unreadable record
            (record(model="other"), False),
            (record(staff_sha=SHA_C), False),                                   # the Architect changed
            (record(staff_sha="d" * 40), False),                                # a commit not checked out
            (record(base="1" * 40), False),                                     # another product commit
            (dict(record(), agent="developer"), False),
        ]
        cells = [self.cell(n) for n in range(len(cases))]
        for cell, (rec, _) in zip(cells, cases):
            if rec is not None:
                self.put(cell, rec)
        plan = plan_reuse({"include": cells}, self.agents, "architect", self.fp, "m", self.staff_at, ENV)
        reused = {c["id"] for c in plan["reuse"]["include"]}
        for cell, (rec, want) in zip(cells, cases):
            self.assertEqual(cell["id"] in reused, want, rec)
        self.assertEqual(len(plan["run"]["include"]) + len(plan["reuse"]["include"]), len(cells))
        self.assertEqual(plan["counts"], {"cells": 18, "reuse": 7, "run": 11, "no_record": 2, "infra": 4,
                                          "other_model": 1, "other_cell": 2, "other_inputs": 2})

    def test_earlier_params(self):
        cell = self.cell(1)
        self.put(cell, record())
        plan = plan_reuse({"include": [cell]}, self.agents, "architect", self.fp, "m", self.staff_at,
                          dict(ENV, MAX_TURNS="40"))                            # the earlier run had other caps
        self.assertEqual(plan["counts"]["other_inputs"], 1)

    def test_runs_are_cells(self):
        cells = [self.cell(1, 1), self.cell(1, 2)]
        self.put(cells[0], record())
        plan = plan_reuse({"include": cells}, self.agents, "architect", self.fp, "m", self.staff_at, ENV)
        self.assertEqual((plan["reuse"]["include"], plan["run"]["include"]), ([cells[0]], [cells[1]]))

    def test_refusals(self):
        for matrix in ({"include": []}, {}, {"include": [{"id": "../x", "base_sha": "0" * 40, "run": 1}]}):
            with self.assertRaises(HarnessError):
                plan_reuse(matrix, self.agents, "architect", self.fp, "m", self.staff_at, ENV)

    def test_cli_prints_counts_only(self):
        cells = [self.cell(1), self.cell(2)]
        self.put(cells[0], record())
        self.put(cells[1], record(reason="usage_limit"))
        matrix, wf, out = (os.path.join(self.d, n) for n in ("matrix.json", "w.yml", "plan.json"))
        with open(matrix, "w") as fh:
            json.dump({"include": cells}, fh)
        with open(wf, "w") as fh:
            fh.write(WORKFLOW)
        base = ["eval_plan.py", "reuse", "--matrix", matrix, "--agents", self.agents, "--agent", "architect",
                "--model", "m", "--earlier-workflow", wf, "--out", out]
        res = run_cli(*base, "--fingerprint", self.fp, "--staff-at", f"{SHA_A}={self.staff_a}")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "reuse 1 of 2 cells, run 1 (no record 0, infrastructure failure 1, "
                                             "other model 0, other cell 0, other agent inputs 0)")
        for c in cells:
            self.assertNotIn(c["id"], res.stdout + res.stderr)
        with open(out) as fh:
            plan = json.load(fh)
        self.assertEqual((plan["run"], plan["reuse"]), ({"include": [cells[1]]}, {"include": [cells[0]]}))
        res = run_cli(*base, "--fingerprint", "x")
        self.assertIn("input_invalid", res.stderr)
        res = run_cli(*base, "--fingerprint", self.fp, "--staff-at", "nope")
        self.assertNotEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
