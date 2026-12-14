"""Seeding Analyst intake tasks (S-GEN-067, S-BA-040): the slot plans, the request and the validity check."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

import yaml

from helpers import STAFF, run_cli
import analyst_eval
from analyst_eval import check_task, headings
from eval_task import load_task
from common import HarnessError
from prepare_agent import CONTRACTS
from seed_task import ANALYST_GOLDEN_PLAN, ANALYST_SLOT_PLAN, slot_plan
from test_eval import product_repo, write
from test_ready_gate import RULE

TASK_SCHEMA = os.path.join(STAFF, "evals", "schemas", "analyst-task.schema.json")
MISSING = "A shared shopping list holds at most 40 items."
FIXED = "Only the Owner may remove an item from a shared list."
BODY = """**Area:** `shopping`

**What we want.** The Owner shares a shopping list with a helper, who can tick items off in the shop.

**Who uses it.** The Owner and one helper per list.

**Rules.** A helper can tick an item off but can't add a product to the catalog.

**Limits.** A shared list holds only items, never prices."""


def md(front, body=""):
    return "---\n" + yaml.safe_dump(front, sort_keys=False, allow_unicode=True) + "---\n" + body


BASE = {
    ".staff/areas.yml": "areas:\n  shopping:\n    paths: [requirements/shopping/**]\n",
    "knowledge/product-core.md": "# Product core\n\nOwner, product, shopping list.\n",
    "knowledge/rules/catalog/R-002.md": md(RULE),
    "knowledge/rules/catalog/R-007.md": md(dict(RULE, id="R-007", status="retired")),
}
PRODUCT = None


def product():
    global PRODUCT
    if PRODUCT is None:
        PRODUCT = product_repo(BASE)
    return PRODUCT


def entry(eid, entity, attribute, location="What we want", **over):
    e = {"id": eid, "key": {"entity": entity, "target_id": None, "attribute": attribute}, "location": location,
         "corrected_text": f"{entity} {attribute}"}
    e.update(over)
    return e


def spec(kind="conflict", gaps=1):
    s = {"expected": [entry("E1", "shopping list", "share with helper", kind="positive"),
                      entry("E2", "item", "tick off by helper", "Rules", kind="positive"),
                      entry("E3", "product", "helper adds to catalog", "Rules", kind="negative",
                            aliases=[{"entity": "catalog", "attribute": "add by helper"}])],
         "gaps": [entry("G1", "shopping list", "item limit", "Limits", violates="scope", corrected_text=MISSING),
                  entry("G2", "helper", "remove item", "Who uses it", violates="acceptance_criteria",
                        corrected_text=FIXED),
                  entry("G3", "shopping list", "helper count", "Who uses it", violates="scope",
                        corrected_text="A list has one helper at a time, never two.")][:gaps],
         "conflicts": []}
    if kind == "conflict":
        s["conflicts"] = [{"id": "C1", "rule": "R-002", "location": "Rules", "violates": "R-002",
                           "corrected_text": "A helper's product needs every required field before it is saved."}]
    return s


def task(kind="conflict", gaps=1, **over):
    t = {"version": 1, "id": "a1b2c3d4e5f6", "agent": "analyst", "set": "promotion", "kind": kind,
         "base_sha": product()[1], "ticket": {"label": "ba:intake", "title": "Share a shopping list", "body": BODY},
         "overlay": [], "comments": [], "spec": spec(kind, gaps)}
    t.update(over)
    return t


def load(t):
    d = tempfile.mkdtemp()
    return load_task(write(d, "t.json", t), TASK_SCHEMA)


class TaskRulesTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(load(task())["kind"], "conflict")
        self.assertEqual(load(task("gaps", 3))["kind"], "gaps")
        self.assertEqual(load(task(set="golden", split="hidden"))["split"], "hidden")

    def test_refusals(self):
        cases = [task("gaps", spec=spec("conflict")),                    # a gaps task plants no conflict
                 task("conflict", spec=spec("gaps")),                    # a conflict task plants one
                 task(set="golden"), task(split="visible"),              # golden, and only golden, has a split
                 task(overlay=[{"path": "requirements/shopping/REQ-001.md", "content": "x"}]),
                 task(overlay=[{"path": "knowledge/product-core.md", "content": "x"}]),
                 task(ticket={"label": "arch:design", "title": "T", "body": "b"}),
                 task(comments=[{"body": "an answer"}])]
        bad_rule = task()
        bad_rule["spec"]["conflicts"][0]["violates"] = "R-003"
        cases.append(bad_rule)
        for t in cases:
            with self.assertRaises(HarnessError, msg=json.dumps(t)[:120]) as ctx:
                load(t)
            self.assertEqual(ctx.exception.reason, "input_invalid")


class CheckTest(unittest.TestCase):
    def codes(self, t, plan=None):
        _, failures = check_task(copy.deepcopy(t), product()[0], tempfile.mkdtemp(), plan)
        return [f["code"] for f in failures]

    def test_headings(self):
        self.assertEqual(headings(BODY), {"area", "what we want", "who uses it", "rules", "limits"})
        self.assertEqual(headings("## Scope ##\n### Out of scope:\n  **Notes** text"), {"scope", "out of scope", "notes"})

    def test_valid(self):
        t, failures = check_task(task(), product()[0], tempfile.mkdtemp(), {"gaps": 1, "conflicts": 1})
        self.assertEqual(failures, [])
        self.assertEqual(t["spec_counts"], {"expected": 3, "gaps": 1, "conflicts": 1})
        self.assertEqual(self.codes(task("gaps", 3), slot_plan("gaps", "3", "golden", "analyst")), [])

    def test_plan(self):
        self.assertEqual(self.codes(task(), {"gaps": 2, "conflicts": 1}), ["plan_mismatch"])
        self.assertEqual(self.codes(task("gaps", 2), {"gaps": 2, "conflicts": 1}), ["plan_mismatch"])

    def test_locations_and_entities(self):
        t = task()
        t["spec"]["gaps"][0]["location"] = "Pricing"
        t["spec"]["expected"][0]["key"]["entity"] = "pantry"
        self.assertEqual(self.codes(t), ["location_absent", "entity_absent"])
        t = task()
        t["spec"]["expected"][0]["key"]["entity"] = "pantry"            # an alias's entity is named instead
        t["spec"]["expected"][0]["aliases"] = [{"entity": "shopping lists", "attribute": "sharing"}]
        self.assertEqual(self.codes(t), [])
        t = task()
        t["spec"]["expected"][1]["key"]["entity"] = "ite"               # whole words only
        self.assertEqual(self.codes(t), ["entity_absent"])

    def test_ambiguous_keys(self):
        t = task()
        t["spec"]["gaps"][0]["key"] = {"entity": "Shopping_Lists", "target_id": "x", "attribute": "Share with helper"}
        self.assertEqual(self.codes(t), ["key_ambiguous"])
        t = task()
        t["spec"]["gaps"][0]["aliases"] = [{"entity": "catalog", "attribute": "add by helper"}]   # E3's alias
        self.assertEqual(self.codes(t), ["key_ambiguous"])

    def test_rules(self):
        t = task()
        t["spec"]["conflicts"][0].update(rule="R-007", violates="R-007")            # retired on the base
        self.assertEqual(self.codes(t), ["conflict_rule_not_active"])
        t["spec"]["conflicts"][0].update(rule="R-050", violates="R-050")            # not there at all
        self.assertEqual(self.codes(t), ["conflict_rule_not_active"])
        new = dict(RULE, id="R-050", entity="shopping list")
        t["overlay"] = [{"path": "knowledge/rules/shopping/R-050.md", "content": md(new)}]
        self.assertEqual(self.codes(t), [])                                         # the overlay adds it
        t["overlay"] = [{"path": "knowledge/rules/shopping/R-050.md", "content": md(dict(new, id="R-051"))}]
        self.assertEqual(self.codes(t), ["rule_invalid", "conflict_rule_not_active"])
        t["overlay"] = [{"path": "knowledge/rules/shopping/R-050.md", "content": "no front matter"}]
        self.assertEqual(self.codes(t), ["rule_invalid", "conflict_rule_not_active"])
        t = task(overlay=[{"path": "knowledge/rules/shopping/R-002.md", "content": md(RULE)}])
        self.assertEqual(self.codes(t), ["rule_id_clash"])                          # R-002 is on the base
        t = task(overlay=[{"path": "knowledge/rules/catalog/R-002.md", "content": md(RULE)}])
        self.assertEqual(self.codes(t), ["rule_id_clash"])

    def test_leaks_and_size(self):
        t = task("gaps", 2)
        t["ticket"]["body"] += "\n\n" + FIXED.upper()
        self.assertEqual(self.codes(t), ["spec_leak"])
        t = task()
        t["ticket"]["body"] += "\nThe list size is TBD."
        self.assertEqual(self.codes(t), ["spec_leak"])
        # The Analyst's input holds the ticket, which the schema caps far below 250,000 bytes; a lower cap shows
        # the check still measures what build_input.py would send.
        with mock.patch.dict(analyst_eval.MAX_BYTES_BY_AGENT, {"analyst": 1000}):
            self.assertEqual(self.codes(task()), ["bundle_too_large"])

    def test_cli(self):
        d = tempfile.mkdtemp()
        out, out_task = os.path.join(d, "check.json"), os.path.join(d, "task.json")
        args = ["check", "--product", product()[0], "--work", os.path.join(d, "w"), "--out", out, "--out-task", out_task]
        res = run_cli("analyst_eval.py", *args, "--task", write(d, "in.json", task()),
                      "--request", write(d, "req.json", {"kind": "conflict", "slot": "1", "plan": {"gaps": 1, "conflicts": 1}}))
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "valid"), res.stderr)
        with open(out_task) as fh:
            self.assertEqual(json.load(fh)["spec_counts"]["gaps"], 1)
        os.remove(out_task)
        res = run_cli("analyst_eval.py", *args, "--task", write(d, "in.json", task()),
                      "--request", write(d, "req.json", {"plan": {"gaps": 3, "conflicts": 1}}))
        self.assertEqual(res.stdout.strip(), "refused: plan_mismatch")
        self.assertIn("input_invalid", res.stderr)
        self.assertFalse(os.path.exists(out_task))
        self.assertNotIn("helper", (res.stdout + res.stderr).lower())                 # nothing from the task


class PlanTest(unittest.TestCase):
    def test_golden_plan(self):
        side = lambda kind, split: [p for p in ANALYST_GOLDEN_PLAN[kind] if p["split"] == split]
        self.assertEqual([len(side(k, s)) for k in ("gaps", "conflict") for s in ("visible", "hidden")], [7, 3, 7, 3])
        plans = ANALYST_GOLDEN_PLAN["gaps"] + ANALYST_GOLDEN_PLAN["conflict"]
        self.assertTrue(all(1 <= p["gaps"] <= 3 for p in plans))                       # S-BA-040: 1 to 3 gaps
        self.assertEqual(sum(p["conflicts"] for p in plans), 10)                       # 10 of 20 with a conflict
        hidden = side("gaps", "hidden") + side("conflict", "hidden")
        visible = side("gaps", "visible") + side("conflict", "visible")
        self.assertEqual((sum(p["gaps"] for p in visible), sum(p["conflicts"] for p in visible)), (26, 7))
        self.assertEqual((sum(p["gaps"] for p in hidden), sum(p["conflicts"] for p in hidden)), (12, 3))
        self.assertEqual({p["gaps"] for p in hidden}, {1, 2, 3})                       # each gap count hidden too
        self.assertEqual(slot_plan("conflict", "9", "golden", "analyst"), {"gaps": 1, "conflicts": 1})   # no split

    def test_promotion_plan(self):
        gaps, conflict = ANALYST_SLOT_PLAN["gaps"], ANALYST_SLOT_PLAN["conflict"]
        self.assertEqual((len(gaps), len(conflict)), (5, 5))                           # 10, the same mix
        self.assertEqual(({p["conflicts"] for p in gaps}, {p["conflicts"] for p in conflict}), ({0}, {1}))
        self.assertEqual(sorted({p["gaps"] for p in gaps + conflict}), [1, 2, 3])

    def test_request(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "set"))
        write(os.path.join(d, "set"), "x.json", dict(task(), summary="old"))
        prev = write(d, "prev.json", task())
        check = write(d, "check.json", {"ok": False, "failures": [{"code": "entity_absent", "id": "E2"}]})
        out = os.path.join(d, "req.json")
        base = ["seed_task.py", "request", "--agent", "analyst", "--set-dir", os.path.join(d, "set"), "--out", out]
        res = run_cli(*base, "--set", "golden", "--kind", "conflict", "--slot", "10",
                      "--previous-task", prev, "--previous-check", check)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out) as fh:
            req = json.load(fh)
        self.assertEqual(req["plan"], {"gaps": 3, "conflicts": 1})
        self.assertNotIn("split", json.dumps(req))                                     # never shown to the agent
        self.assertEqual(set(req["previous"]["task"]), {"ticket", "overlay", "spec", "summary"})
        self.assertEqual(req["existing"][0]["summary"], "old")
        res = run_cli(*base, "--set", "promotion", "--kind", "gaps", "--slot", "5")
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out) as fh:
            self.assertEqual(json.load(fh)["plan"], {"gaps": 1, "conflicts": 0})
        for set_, kind, slot in (("promotion", "gaps", "6"), ("golden", "conflict", "11"), ("golden", "seeded", "1")):
            res = run_cli(*base, "--set", set_, "--kind", kind, "--slot", slot)
            self.assertIn("input_invalid", res.stderr, (set_, kind, slot))


SEEDER_SCHEMA = os.path.join(STAFF, "plugins", "staff-meta", "schemas", "seeder-analyst-output.schema.json")


class AssembleTest(unittest.TestCase):
    def output(self, kind="conflict", gaps=1):
        t = task(kind, gaps)
        return {"schema_version": 1, "agent": "seeder-analyst", "kind": kind, "summary": "s",
                **{k: t[k] for k in ("ticket", "overlay", "spec")}}

    def assemble(self, out, kind="conflict", set_="promotion", extra=()):
        d = tempfile.mkdtemp()
        env = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0, "num_turns": 9,
               "structured_output": out}
        res = run_cli("seed_task.py", "assemble", "--agent", "analyst", "--envelope", write(d, "env.json", env),
                      "--max-run-usd", "4", "--kind", kind, "--set", set_, "--base-sha", "a" * 40, "--run-id", "1-1",
                      "--staff-sha", "b" * 40, "--model", "m", "--out", os.path.join(d, "task.json"),
                      "--result", os.path.join(d, "result.json"), *extra)
        if not os.path.exists(os.path.join(d, "result.json")):
            return {"reason": "input_invalid" if "input_invalid" in res.stderr else None}, None
        with open(os.path.join(d, "result.json")) as fh:
            result = json.load(fh)
        t = None
        if res.returncode == 0:
            with open(os.path.join(d, "task.json")) as fh:
                t = json.load(fh)
        return result, t

    def test_assemble(self):
        result, t = self.assemble(self.output())
        self.assertTrue(result["ok"], result)
        self.assertEqual((t["agent"], t["kind"], t["set"], t["comments"], t["seeding"]["holdout_seed"]),
                         ("analyst", "conflict", "promotion", [], True))       # promotion tasks are holdout seeds
        self.assertNotIn("split", t)
        self.assertNotIn("slot", json.dumps(t))
        for slot, split in (("1", "visible"), ("7", "visible"), ("8", "hidden"), ("10", "hidden")):
            result, t = self.assemble(self.output("gaps"), kind="gaps", set_="golden", extra=("--slot", slot))
            self.assertTrue(result["ok"], result)
            self.assertEqual((t["split"], t["seeding"]["holdout_seed"]), (split, False))

    def test_refusals(self):
        self.assertEqual(self.assemble(self.output(), kind="gaps")[0]["reason"], "kind_mismatch")
        self.assertEqual(self.assemble(dict(self.output(), extra=1))[0]["reason"], "schema_invalid")
        self.assertEqual(self.assemble(dict(self.output(), agent="seeder-architect"))[0]["reason"], "schema_invalid")
        outside = dict(self.output(), overlay=[{"path": "requirements/shopping/REQ-001.md", "content": "x"}])
        self.assertEqual(self.assemble(outside)[0]["reason"], "input_invalid")         # load_task's path rule
        two = self.output()
        two["spec"]["conflicts"].append(dict(two["spec"]["conflicts"][0], id="C2"))
        self.assertEqual(self.assemble(two)[0]["reason"], "schema_invalid")            # at most one conflict
        self.assertEqual(self.assemble(self.output(), set_="golden")[0]["reason"], "input_invalid")   # no slot
        self.assertEqual(self.assemble(self.output(), set_="golden", extra=("--slot", "11"))[0]["reason"],
                         "input_invalid")
        self.assertEqual(self.assemble(self.output(), kind="seeded")[0]["reason"], "input_invalid")

    def test_schemas_and_contract(self):
        with open(SEEDER_SCHEMA) as fh:
            seeder = json.load(fh)
        with open(TASK_SCHEMA) as fh:
            task_schema = json.load(fh)
        for name, d in seeder["$defs"].items():
            self.assertEqual(d, task_schema["$defs"][name], name)
        for key in ("kind", "ticket"):
            self.assertEqual(seeder["properties"][key], task_schema["properties"][key])
        self.assertIn("`plan`", CONTRACTS["seeder-analyst"])
        self.assertNotEqual(CONTRACTS["seeder-architect"], CONTRACTS["seeder-analyst"])
        with open(os.path.join(STAFF, "plugins", "staff-meta", "agents", "seeder-analyst.md")) as fh:
            agent = fh.read()
        for code in ("location", "entity", "One key per entry", "aspect", "6 aliases", "active", "corrected_text",
                     "size cap"):
            self.assertIn(code, agent)                     # the prompt states every point of the check

    def test_aspect_rules_are_the_analysts_word_for_word(self):
        """The seeder and the Analyst pick aspects from one text (S-BA-064): the `aspect` bullet, its table and
        its picking order are copied from the Analyst's requirements skill and must not drift."""
        def block(*path):
            with open(os.path.join(STAFF, *path), encoding="utf-8") as fh:
                text = fh.read()
            start = text.index("- **`aspect`:** one value of this list")
            end = "  3. otherwise the first row that fits, top to bottom.\n"
            return text[start:text.index(end, start) + len(end)]
        analyst = block("plugins", "staff-product", "skills", "requirements", "SKILL.md")
        seeder = block("plugins", "staff-meta", "agents", "seeder-analyst.md")
        self.assertEqual(seeder, analyst)
        for row in ("`refusal`", "`calculation`", "`state`", "`display`", "`persistence`"):
            self.assertIn(row, seeder)


if __name__ == "__main__":
    unittest.main()
