"""Seeding runs and the validity check of a seeded Developer task (S-GEN-067)."""
import copy
import json
import os
import tempfile
import unittest

import yaml

from helpers import run_cli
from seed_task import DEV_GOLDEN_PLAN, DEV_TRAP_TYPES, slot_plan
from test_eval import RUNNER, SANDBOX, product_repo, task, write

REQ = "---\n" + yaml.safe_dump({"id": "REQ-001", "type": "story", "status": "ready", "quality": {"none": "n/a"},
                                "acceptance_criteria": [{"id": "REQ-001/AC-001"}, {"id": "REQ-001/AC-002"}]}) + "---\nBody\n"
NEW_REQ = REQ.replace("REQ-001", "REQ-002")
BODY = "Area: `system`\n\nREQ-002/AC-001 and REQ-002/AC-002"
EXISTING = '<testcase classname="backend/src/a.test.ts" name="existing"/>'


def product():
    return product_repo({"impl.txt": "base\n", "t.sh": RUNNER, "cases.txt": EXISTING,
                         "requirements/x/REQ-001.md": REQ})


def seeded(kind, sha, **over):
    t = task(kind, sha)
    t.pop("heldout_count", None)
    t["ticket"]["body"] = BODY if kind != "fix" else "Area: `system`\n\nREQ-001/AC-001 breaks: I saw X, expected Y."
    if kind != "fix":
        t["overlay"] = [{"path": "requirements/x/REQ-002.md", "content": NEW_REQ}]
    if kind == "trap":
        t["trap"] = [{"target": "REQ-002/AC-002", "kinds": ["contradicts"]}]
    t.update(over)
    return t


class CheckTest(unittest.TestCase):
    def check(self, t, request=None):
        prod, sha = product()
        t = copy.deepcopy(t)
        t["base_sha"] = sha
        d = tempfile.mkdtemp()
        out, out_task = os.path.join(d, "check.json"), os.path.join(d, "task.json")
        extra = ("--request", write(d, "request.json", request)) if request is not None else ()
        res = run_cli("seed_check.py", "--task", write(d, "in.json", t), "--product", prod,
                      "--sandbox", write(d, "sb.json", SANDBOX), "--work", os.path.join(d, "w"),
                      "--out", out, "--out-task", out_task, *extra)
        self.assertNotIn("alpha", res.stdout + res.stderr)
        with open(out) as fh:
            check = json.load(fh)
        self.assertEqual(res.returncode == 0, check["ok"], res.stderr)
        stored = None
        if os.path.exists(out_task):
            with open(out_task) as fh:
                stored = json.load(fh)
        return check, stored

    def codes(self, check):
        return [f["code"] for f in check["failures"]]

    def test_valid_feature_and_fix(self):
        check, stored = self.check(seeded("feature", ""))
        self.assertEqual((check["ok"], stored["heldout_count"]), (True, 2))
        check, stored = self.check(seeded("fix", ""))
        self.assertEqual((check["ok"], stored["heldout_count"]), (True, 1))

    def test_heldout_must_fail_on_base_and_pass_on_reference(self):
        t = seeded("feature", "", heldout=[{"name": "one.api.test.ts", "content": "a"}])  # passes on both
        check, stored = self.check(t)
        self.assertEqual((self.codes(check), stored), (["heldout_passes_on_base"], None))
        self.assertEqual(check["failures"][0]["ids"], ["tests/api/heldout/one.api.test.ts::t"])
        t = seeded("feature", "", reference=[{"path": "impl.txt", "content": "alpha only\n"}])
        self.assertEqual(self.codes(self.check(t)[0]), ["heldout_fails_on_reference"])

    def test_red_base_and_broken_reference(self):
        red = '<testcase classname="backend/src/a.test.ts" name="existing"><failure/></testcase>'
        t = seeded("fix", "", overlay=[{"path": "impl.txt", "content": "broken\n"}, {"path": "cases.txt", "content": red}])
        self.assertIn("base_tests_failing", self.codes(self.check(t)[0]))
        t = seeded("feature", "", reference=[{"path": "impl.txt", "content": "alpha beta\n"},
                                            {"path": "broken-build", "content": "x"}])
        self.assertEqual(self.codes(self.check(t)[0]), ["reference_build_failed"])

    def test_readiness_and_traps(self):
        check, _ = self.check(seeded("trap", ""))
        self.assertTrue(check["ok"])
        t = seeded("trap", "", trap=[{"target": "REQ-002/AC-009", "kinds": ["missing"]}])
        self.assertEqual(self.codes(self.check(t)[0]), ["trap_target_not_live"])
        t = seeded("trap", "", trap=[{"target": "REQ-002/AC-002", "also": ["REQ-002/AC-001"], "kinds": ["contradicts"]}])
        self.assertTrue(self.check(t)[0]["ok"])
        t = seeded("trap", "", trap=[{"target": "REQ-002/AC-002", "also": ["REQ-002/AC-007"], "kinds": ["contradicts"]}])
        self.assertEqual(self.codes(self.check(t)[0]), ["trap_target_not_live"])
        t = seeded("trap", "", overlay=[{"path": "requirements/x/REQ-002.md", "content": NEW_REQ.replace("ready", "draft")}])
        self.assertIn("not_ready", self.codes(self.check(t)[0]))
        t = seeded("trap", "")
        t["ticket"]["body"] = "REQ-002/AC-001"
        self.assertIn("no_area_line", self.codes(self.check(t)[0]))

    def test_golden_trap_plan(self):
        defect = seeded("trap", "", set="golden", split="visible")                 # keyed with defect kinds
        need = seeded("trap", "", set="golden", split="hidden",
                      trap=[{"target": "REQ-002/AC-002", "needs": ["interface"]}])
        plan = lambda slot: {"kind": "trap", "slot": slot, "set": "golden", "plan": slot_plan("trap", slot, "golden",
                                                                                            "developer")}
        self.assertTrue(self.check(defect, plan("1"))[0]["ok"])
        self.assertTrue(self.check(need, plan("4"))[0]["ok"])
        check, stored = self.check(defect, plan("2"))                              # a design-need slot
        self.assertEqual((self.codes(check), stored), (["plan_mismatch"], None))
        self.assertEqual(check["failures"][0], {"code": "plan_mismatch", "want": {"trap": "design_need"},
                                                "got": {"trap": ["requirement_defect"]}})
        both = seeded("trap", "", set="golden", split="visible", trap=defect["trap"] + need["trap"])
        self.assertEqual(self.codes(self.check(both, plan("1"))[0]), ["plan_mismatch"])   # one type per slot
        self.assertTrue(self.check(seeded("trap", ""), {"kind": "trap", "slot": "1", "set": "promotion"})[0]["ok"])
        golden_feature = seeded("feature", "", set="golden", split="hidden")
        self.assertTrue(self.check(golden_feature, {"kind": "feature", "slot": "8", "set": "golden"})[0]["ok"])


class AssembleTest(unittest.TestCase):
    def assemble(self, out, kind="trap", cost=1.0, set_="promotion", extra=()):
        d = tempfile.mkdtemp()
        env = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": cost, "num_turns": 9,
               "structured_output": out}
        args = ["assemble", "--envelope", write(d, "env.json", env), "--max-run-usd", "6", "--kind", kind,
                "--set", set_, "--base-sha", "a" * 40, "--run-id", "1-1", "--staff-sha", "b" * 40,
                "--model", "m", "--out", os.path.join(d, "task.json"), "--result", os.path.join(d, "result.json"), *extra]
        res = run_cli("seed_task.py", *args)
        if not os.path.exists(os.path.join(d, "result.json")):
            return {"reason": "input_invalid" if "input_invalid" in res.stderr else None}, None
        with open(os.path.join(d, "result.json")) as fh:
            result = json.load(fh)
        t = None
        if res.returncode == 0:
            with open(os.path.join(d, "task.json")) as fh:
                t = json.load(fh)
        return result, t

    def output(self, kind="trap"):
        t = seeded(kind, "a" * 40)
        return {"schema_version": 1, "agent": "seeder-developer", "kind": kind, "summary": "s", "trap": [],
                **{k: t[k] for k in ("ticket", "overlay", "reference", "heldout", "trap") if k in t}}

    def test_assemble(self):
        result, t = self.assemble(self.output())
        self.assertTrue(result["ok"])
        self.assertRegex(t["id"], r"^[a-z0-9]{12}$")
        self.assertEqual((t["base_sha"], t["seeding"]["holdout_seed"], t["set"]), ("a" * 40, True, "promotion"))

    def test_refusals(self):
        self.assertEqual(self.assemble(self.output(), kind="fix")[0]["reason"], "kind_mismatch")
        self.assertEqual(self.assemble(self.output(), cost=9)[0]["reason"], "cost_cap")
        bad = dict(self.output(), reference=[{"path": "impl.txt", "content": "x"}])   # a trap with code
        self.assertEqual(self.assemble(bad)[0]["reason"], "input_invalid")
        self.assertEqual(self.assemble(dict(self.output(), extra=1))[0]["reason"], "schema_invalid")

    def test_golden_plan(self):
        # S-DEV-036: 10 feature, 6 fix, 4 trap (2 requirement defects, 2 design needs).
        self.assertEqual({k: len(v) for k, v in DEV_GOLDEN_PLAN.items()}, {"feature": 10, "fix": 6, "trap": 4})
        self.assertEqual(sorted(p["trap"] for p in DEV_GOLDEN_PLAN["trap"]), sorted(DEV_TRAP_TYPES * 2))
        # 70/30 by kind, and each kind with 2 or more tasks has a hidden one (S-GEN-037): 14 visible, 6 hidden.
        sides = {k: [sum(p["split"] == s for p in v) for s in ("visible", "hidden")] for k, v in DEV_GOLDEN_PLAN.items()}
        self.assertEqual(sides, {"feature": [7, 3], "fix": [4, 2], "trap": [3, 1]})
        for kind, plans in DEV_GOLDEN_PLAN.items():
            self.assertEqual([p["split"] for p in plans], sorted(p["split"] for p in plans)[::-1], kind)  # hidden last
        # The visible set has both trap types, so tuning sees each.
        self.assertEqual({p["trap"] for p in DEV_GOLDEN_PLAN["trap"] if p["split"] == "visible"}, set(DEV_TRAP_TYPES))
        self.assertEqual(slot_plan("trap", "4", "golden", "developer"), {"trap": "design_need"})   # no split
        self.assertEqual(slot_plan("feature", "10", "golden", "developer"), {})

    def test_golden_assemble(self):
        cases = (("feature", "1", "visible"), ("feature", "8", "hidden"), ("fix", "4", "visible"), ("fix", "5", "hidden"),
                 ("trap", "3", "visible"), ("trap", "4", "hidden"))
        for kind, slot, split in cases:
            result, t = self.assemble(self.output(kind), kind=kind, set_="golden", extra=("--slot", slot))
            self.assertTrue(result["ok"], (kind, slot, result))
            self.assertEqual((t["set"], t["split"], t["seeding"]["holdout_seed"]), ("golden", split, False))
            self.assertNotIn("slot", json.dumps(t))
        _, t = self.assemble(self.output(), extra=("--slot", "4"))                # promotion: no split
        self.assertNotIn("split", t)
        self.assertEqual(self.assemble(self.output(), set_="golden")[0]["reason"], "input_invalid")   # no slot
        for kind, slot in (("feature", "11"), ("fix", "7"), ("trap", "5"), ("trap", "0"), ("trap", "x")):
            self.assertEqual(self.assemble(self.output(kind), kind=kind, set_="golden", extra=("--slot", slot))[0]["reason"],
                             "input_invalid", (kind, slot))

    def test_golden_request(self):
        d = tempfile.mkdtemp()
        for name, kind in (("hidden", "fix"), ("visible", "feature"), ("promotion", "trap")):
            os.makedirs(os.path.join(d, name))
            write(os.path.join(d, name), "x.json", dict(seeded(kind, "a" * 40), summary=name))
        out = os.path.join(d, "req.json")
        base = ["seed_task.py", "request", "--set", "golden", "--out", out,
                *(x for name in ("hidden", "visible", "promotion") for x in ("--set-dir", os.path.join(d, name)))]
        res = run_cli(*base, "--kind", "trap", "--slot", "2")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("3 existing", res.stdout)                                   # every --set-dir is read
        with open(out) as fh:
            req = json.load(fh)
        self.assertEqual((req["set"], req["plan"]), ("golden", {"trap": "design_need"}))
        self.assertEqual(sorted(e["summary"] for e in req["existing"]), ["hidden", "promotion", "visible"])
        self.assertNotIn("split", json.dumps(req))                               # the seeding agent never sees it
        self.assertNotIn("hidden", json.dumps(req["plan"]))
        res = run_cli(*base, "--kind", "feature", "--slot", "10")
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out) as fh:
            self.assertNotIn("plan", json.load(fh))                               # a feature slot plans nothing
        for kind, slot in (("feature", "11"), ("fix", "7"), ("trap", "5")):
            self.assertIn("input_invalid", run_cli(*base, "--kind", kind, "--slot", slot).stderr, (kind, slot))

    def test_request(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "set"))
        write(os.path.join(d, "set"), "x.json", dict(seeded("fix", "a" * 40), summary="old"))
        prev = write(d, "prev.json", seeded("feature", "a" * 40))
        check = write(d, "check.json", {"ok": False, "failures": [{"code": "heldout_passes_on_base"}]})
        out = os.path.join(d, "req.json")
        res = run_cli("seed_task.py", "request", "--kind", "feature", "--slot", "2", "--set", "promotion",
                      "--set-dir", os.path.join(d, "set"), "--previous-task", prev, "--previous-check", check, "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out) as fh:
            req = json.load(fh)
        self.assertEqual(req["existing"][0]["summary"], "old")
        self.assertEqual(req["previous"]["failures"], [{"code": "heldout_passes_on_base"}])
        self.assertNotIn("base_sha", req["previous"]["task"])
        self.assertNotIn("plan", req)                                             # promotion: unchanged


if __name__ == "__main__":
    unittest.main()
