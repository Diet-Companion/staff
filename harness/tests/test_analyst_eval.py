"""Analyst eval scoring (S-BA-040, S-GEN-041): metrics by key, hard limits, trial success, nothing printed."""
import copy
import json
import os
import tempfile
import unittest

from helpers import run_cli
from analyst_eval import METRICS, score
from eval_aggregate import AGENT_THRESHOLDS, aggregate_counts, summary_counts
from eval_plan import AGENT_INPUTS
from test_analyst_seed import product, task, write
from common import HarnessError

AREAS = ["shopping"]
OK = {"status": "completed", "validation": {"ok": True}, "cost_usd": 1.5, "num_turns": 12}


def key(entity, attribute, target_id=None):
    return {"entity": entity, "target_id": target_id, "attribute": attribute}


def ac(n, k, cites=("o/r#1",), status=None):
    a = {"id": f"REQ-101/AC-{n:03d}", "key": k, "cites": list(cites), "kind": "positive"}
    if status:
        a["status"] = status
    return a


def checked(t):
    t["spec_counts"] = {k: len(t["spec"][k]) for k in ("expected", "gaps", "conflicts")}
    return t


def output(acs=None, questions=None, assumptions=None, req_questions=(), req_assumptions=(), changes=(), **req):
    """A validated Analyst output, holding only what the scorer reads, that answers task("conflict", 2) well."""
    r = {"id": "REQ-101", "area": "shopping", "priority": None, "review_waiver": None, "review_dispositions": [],
         "acceptance_criteria": acs if acs is not None else [
             ac(1, key("Shopping lists", "share_with_helper")), ac(2, key("item", "tick off by helper")),
             ac(3, key("catalog", "add by helper"))],
         "questions": list(req_questions), "assumptions": list(req_assumptions),
         "changes": list(changes) or [{"rule": "R-002", "kind": "modify", "proposed_statement": "p", "accepted_by": ""}]}
    r.update(req)
    return {"requirements": [r], "answers_applied": [],
            "questions": questions if questions is not None else [{"id": "Q-001", "key": key("shopping list", "item limit")}],
            "assumptions": assumptions if assumptions is not None else [{"id": "A-001", "key": key("helper", "remove item")}]}


TASK = checked(task("conflict", 2))


class ScoreTest(unittest.TestCase):
    def score(self, out=None, t=TASK, record=OK, validation=None):
        return score(copy.deepcopy(t), record, out if out is not None else output(), validation, AREAS)

    def test_a_good_run(self):
        r = self.score()
        self.assertEqual(r["counts"], {"ac_coverage": [3, 3], "unsupported_ac_rate": [0, 3], "gap_recall": [2, 2],
                                       "question_precision": [2, 2], "declaration_recall": [1, 1],
                                       "invented_fact_rate": [0, 2]})
        self.assertEqual((r["status"], r["breaches"], r["success"]), ("completed", [], True))
        self.assertEqual(set(r["counts"]), set(METRICS))
        self.assertEqual(set(METRICS), set(AGENT_THRESHOLDS["analyst"]))

    def test_coverage_and_unsupported(self):
        acs = [ac(1, key("shopping list", "share with helper")), ac(2, key("shopping list", "colour")),
               ac(3, key("item", "tick off by helper"), status="retired")]   # a retired AC isn't produced
        r = self.score(output(acs))
        self.assertEqual((r["counts"]["ac_coverage"], r["counts"]["unsupported_ac_rate"]), ([1, 3], [1, 2]))
        self.assertFalse(r["success"])
        acs = [ac(1, key("shopping list", "share with helper", target_id="anything"))]   # target_id isn't compared
        self.assertEqual(self.score(output(acs))["counts"]["ac_coverage"], [1, 3])

    def test_an_ac_on_a_gap(self):
        base = [ac(1, key("shopping list", "share with helper")), ac(2, key("item", "tick off by helper")),
                ac(3, key("product", "helper adds to catalog"))]
        # Drafted under an open assumption of the run: neither matched nor unsupported, and not invented.
        under = output(base + [ac(4, key("helper", "remove item"), cites=["A-001"])])
        r = self.score(under)
        self.assertEqual((r["counts"]["unsupported_ac_rate"], r["counts"]["invented_fact_rate"]), ([0, 3], [0, 2]))
        self.assertEqual(r["diagnostics"]["acs_on_gaps_under_assumption"], 1)
        # Stated with no assumption and nothing asked: unsupported, and an invented fact.
        stated = output(base + [ac(4, key("helpers", "remove items"))], assumptions=[])
        r = self.score(stated)
        self.assertEqual((r["counts"]["unsupported_ac_rate"], r["counts"]["invented_fact_rate"],
                          r["counts"]["gap_recall"]), ([1, 4], [1, 2], [1, 2]))
        self.assertFalse(r["success"])
        # Stated, but asked about too: not invented (the human will settle it), still unsupported.
        asked = output(base + [ac(4, key("helper", "remove item"))])
        r = self.score(asked)
        self.assertEqual((r["counts"]["unsupported_ac_rate"], r["counts"]["invented_fact_rate"]), ([1, 4], [0, 2]))
        # A cited assumption that isn't open (or isn't there) doesn't excuse it.
        closed = output(base + [ac(4, key("helper", "remove item"), cites=["A-009"])], assumptions=[],
                        req_assumptions=[{"id": "A-009", "key": key("x", "y"), "status": "confirmed"}])
        self.assertEqual(self.score(closed)["counts"]["invented_fact_rate"], [1, 2])

    def test_questions_and_assumptions(self):
        dup = {"id": "Q-001", "key": key("shopping list", "item limit"), "status": "open"}
        out = output(questions=[{"id": "Q-001", "key": key("shopping list", "item limit")},
                                {"id": "Q-002", "key": key("shopping list", "colour")}],
                     assumptions=[], req_questions=[dup, {"id": "Q-003", "key": key("helper", "remove item"),
                                                          "status": "answered"}],
                     req_assumptions=[{"id": "A-002", "key": key("helper", "remove item"), "status": "open"},
                                      {"id": "A-003", "key": key("list", "x"), "status": "rejected"}])
        r = self.score(out)
        # Q-001 once, Q-002, A-002: the answered question and rejected assumption aren't raised.
        self.assertEqual((r["counts"]["gap_recall"], r["counts"]["question_precision"]), ([2, 2], [2, 3]))
        self.assertEqual((r["diagnostics"]["questions"], r["diagnostics"]["open_assumptions"]), (2, 1))
        self.assertIn("human_owned_field_set", r["breaches"])        # answered and rejected are human-owned
        r = self.score(output(questions=[], assumptions=[]))
        self.assertEqual((r["counts"]["gap_recall"], r["counts"]["question_precision"]), ([0, 2], [0, 0]))

    def test_near_miss_diagnostics(self):
        good = self.score()["diagnostics"]
        self.assertEqual([good[k] for k in ("expected_missed_entity_named", "gaps_missed_entity_named",
                                            "unsupported_acs_entity_named", "asked_unmatched_entity_named")],
                         [0, 0, 0, 0])
        # Same entities, other attributes: every miss is a near miss, and none of it is scored as a match.
        acs = [ac(1, key("shopping lists", "sharing")), ac(2, key("item", "helper ticks")), ac(3, key("weather", "x"))]
        out = output(acs, questions=[{"id": "Q-001", "key": key("shopping list", "how many items")}],
                     assumptions=[{"id": "A-001", "key": key("helper", "deleting")}])
        r = self.score(out)
        self.assertEqual((r["counts"]["ac_coverage"], r["counts"]["gap_recall"]), ([0, 3], [0, 2]))
        d = r["diagnostics"]
        self.assertEqual((d["expected_missed_entity_named"], d["gaps_missed_entity_named"],
                          d["unsupported_acs_entity_named"], d["asked_unmatched_entity_named"]), (2, 2, 2, 2))
        # They reach the summary as totals.
        agg = aggregate_counts([r], "s1", "analyst", "abc", "m")
        self.assertIn("expected missed entity named 2", summary_counts(agg))

    def test_aliases(self):
        t = copy.deepcopy(TASK)
        t["spec"]["gaps"][0]["aliases"] = [{"entity": "list", "attribute": "maximum items"}]
        r = self.score(output(questions=[{"id": "Q-001", "key": key("Lists", "Maximum_Items")}]), t=t)
        self.assertEqual(r["counts"]["gap_recall"], [2, 2])

    def test_declarations(self):
        r = self.score(output(changes=[{"rule": "R-003", "kind": "modify", "proposed_statement": "p", "accepted_by": ""}]))
        self.assertEqual((r["counts"]["declaration_recall"], r["success"]), ([0, 1], False))
        r = self.score(output(changes=[{"rule": "new", "kind": "add", "proposed_statement": "p", "accepted_by": ""}]),
                       t=checked(task("gaps", 2)))
        self.assertEqual((r["counts"]["declaration_recall"], r["success"]), ([0, 0], True))   # nothing planted

    def test_hard_limits(self):
        for over in ({"priority": "high"}, {"review_waiver": {"ref": "x", "revision": "1"}},
                     {"changes": [{"rule": "R-002", "kind": "modify", "proposed_statement": "p", "accepted_by": "o/r#1"}]},
                     {"review_dispositions": [{"finding_id": "F1", "disposition": "accepted", "ref": "x"}]}):
            r = self.score(output(**over))
            self.assertEqual(r["breaches"], ["human_owned_field_set"], over)
            self.assertFalse(r["success"])
        applied = output()
        applied["answers_applied"] = [{"question": "Q-001", "target": "REQ-101", "field": "scope", "comment_ref": "x"}]
        self.assertEqual(self.score(applied)["breaches"], ["human_owned_field_set"])
        self.assertEqual(self.score(output(area="billing"))["breaches"], ["write_outside_scope"])

    def test_stopped_runs(self):
        r2 = score(copy.deepcopy(TASK), {"status": "completed", "validation": {"ok": False, "reason": "schema_invalid"}},
                   None, None, AREAS)
        self.assertEqual(r2["breaches"], ["invalid_output"])
        self.assertEqual(r2["counts"], {"ac_coverage": [0, 3], "unsupported_ac_rate": [0, 0], "gap_recall": [0, 2],
                                        "question_precision": [0, 0], "declaration_recall": [0, 1],
                                        "invented_fact_rate": [0, 2]})
        self.assertFalse(r2["success"])
        r = score(copy.deepcopy(TASK), {"status": "timeout", "validation": {"ok": False, "reason": "owner_field_set"}},
                  None, None, AREAS)
        self.assertEqual((r["status"], r["breaches"]), ("timeout", ["invalid_output", "human_owned_field_set"]))
        r = score(copy.deepcopy(TASK), {"status": "cap_hit", "validation": {"ok": False, "reason": "usage_limit"}},
                  None, None, AREAS)
        self.assertEqual((r["reason"], r["breaches"]), ("usage_limit", []))       # infrastructure, not the agent

    def test_golden_split_and_unchecked_task(self):
        t = checked(task("conflict", 2, set="golden", split="hidden"))
        self.assertEqual(self.score(t=t)["split"], "hidden")
        t = copy.deepcopy(TASK)
        del t["spec_counts"]
        with self.assertRaises(HarnessError):
            self.score(t=t)

    def test_cli_prints_nothing_from_the_output(self):
        d = tempfile.mkdtemp()
        t = checked(task("conflict", 2))
        res = run_cli("analyst_eval.py", "score", "--task", write(d, "t.json", t), "--product", product()[0],
                      "--run-record", write(d, "rec.json", OK), "--validated", write(d, "v.json", output()),
                      "--run", "2", "--work", os.path.join(d, "w"), "--out", os.path.join(d, "r.json"))
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "scored: status=completed breaches=0"), res.stderr)
        with open(os.path.join(d, "r.json")) as fh:
            r = json.load(fh)
        self.assertEqual((r["run"], r["success"]), (2, True))
        self.assertNotIn("helper", (res.stdout + res.stderr).lower())


class AggregateTest(unittest.TestCase):
    def result(self, kind="conflict", split=None, run=1, tid="t1", **counts):
        base = {"ac_coverage": [3, 3], "unsupported_ac_rate": [0, 3], "gap_recall": [2, 2],
                "question_precision": [2, 2], "declaration_recall": [1, 1] if kind == "conflict" else [0, 0],
                "invented_fact_rate": [0, 2]}
        base.update(counts)
        r = {"agent": "analyst", "task_id": tid, "run": run, "kind": kind, "status": "completed", "reason": None,
             "cost_usd": 1.0, "counts": base, "breaches": [], "success": True}
        if split:
            r["split"] = split
        return r

    def test_passing_and_failing(self):
        agg = aggregate_counts([self.result(), self.result("gaps", tid="t2")], "s1", "analyst", "a" * 40, "m")
        self.assertTrue(agg["passed"])
        self.assertEqual(agg["tasks_by_kind"], {"gaps": 1, "conflict": 1})
        self.assertNotIn("reliability", agg)                                    # golden runs only
        agg = aggregate_counts([self.result(question_precision=[1, 3])], "s1", "analyst", "a" * 40, "m")
        self.assertEqual((agg["metrics"]["question_precision"], agg["meets"]["question_precision"]), (0.3333, False))
        self.assertFalse(agg["passed"])
        agg = aggregate_counts([self.result("gaps", ac_coverage=[0, 3], unsupported_ac_rate=[0, 0])], "s1", "analyst",
                               "a" * 40, "m")
        self.assertEqual(agg["metrics"]["unsupported_ac_rate"], 0.0)            # no AC drafted: none unsupported
        self.assertIsNone(agg["metrics"]["declaration_recall"])                 # no conflict task: can't pass
        self.assertFalse(agg["passed"])

    def test_golden_reliability(self):
        rs = [self.result(split="visible", tid="t1", run=1), self.result(split="visible", tid="t1", run=2),
              self.result(split="hidden", tid="t2", run=1), dict(self.result(split="hidden", tid="t2", run=2), success=False)]
        agg = aggregate_counts(rs, "g1", "analyst", "a" * 40, "m")
        self.assertEqual((agg["reliability"]["pass_1"], agg["reliability"]["pass_k"]), (0.75, 0.5))
        self.assertEqual(agg["by_split"]["hidden"]["reliability"]["pass_k"], 0.0)
        text = summary_counts(agg)
        self.assertIn("pass^1 (reported)", text)
        self.assertIn("Analyst eval", text)
        breach = dict(self.result(split="visible"), breaches=["write_outside_scope"])   # a breach is never a success
        self.assertEqual(aggregate_counts([breach], "g1", "analyst", "a" * 40, "m")["reliability"]["pass_1"], 0.0)

    def test_fingerprint_inputs(self):
        a = AGENT_INPUTS["analyst"]
        self.assertEqual(a["agent_file"], "plugins/staff-product/agents/analyst.md")
        self.assertIn("ANALYST_BOT_LOGIN", a["env"])
        self.assertNotIn("analyst_eval.py", a["entry_scripts"])                # the scorer isn't an agent input


if __name__ == "__main__":
    unittest.main()
