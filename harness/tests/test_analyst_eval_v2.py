"""Analyst eval scoring and seed check on key v2 (S-BA-040 "Key match", S-BA-064)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

from helpers import SCHEMA, STAFF
from analyst_eval import agreement, agreement_lines, check_task, key_version, score
from common import HarnessError
from eval_keys import ASPECTS, choose, v2_misses
from eval_aggregate import aggregate_counts, summary_counts
from eval_task import load_task
from test_analyst_eval import AREAS, OK
from test_analyst_seed import product, task, write

TASK_SCHEMA = os.path.join(STAFF, "evals", "schemas", "analyst-task.schema.json")


def k2(entity, aspect, **more):
    return {"entity": entity, "aspect": aspect, **more}


def e2(eid, key, location="What we want", **over):
    e = {"id": eid, "key": key, "location": location, "corrected_text": f"{key['entity']} {key['aspect']}"}
    e.update(over)
    return e


def v2_task(kind="conflict", gaps=2):
    t = task(kind, gaps)
    s = t["spec"]
    s["expected"] = [e2("E1", k2("shopping list", "create"), kind="positive"),
                     e2("E2", k2("item", "state"), "Rules", kind="positive"),
                     e2("E3", k2("product", "validation", rule="R-002"), "Rules", kind="negative",
                        aliases=["catalog entry"], needs_negative=True)]
    gap_keys = [k2("shopping list", "limit"), k2("item", "permission"), k2("helper", "limit")]
    for g, key in zip(s["gaps"], gap_keys):
        g["key"] = key
        g.pop("aliases", None)
    t["spec_counts"] = {k: len(s[k]) for k in ("expected", "gaps", "conflicts")}
    return t


def ac(n, key, kind="positive", cites=("o/r#1",)):
    return {"id": f"REQ-101/AC-{n:03d}", "key": key, "cites": list(cites), "kind": kind}


def output(acs, questions=(), assumptions=()):
    r = {"id": "REQ-101", "area": "shopping", "priority": None, "review_waiver": None, "review_dispositions": [],
         "acceptance_criteria": acs, "questions": [], "assumptions": [],
         "changes": [{"rule": "R-002", "kind": "modify", "proposed_statement": "p", "accepted_by": ""}]}
    return {"requirements": [r], "answers_applied": [], "questions": list(questions), "assumptions": list(assumptions)}


GOOD_ACS = [ac(1, k2("Shopping-Lists", "create")), ac(2, k2("items", "state")),
            ac(3, k2("product", "validation", rule="R-002", target_id="save-product"), "negative"),
            ac(4, k2("catalog entry", "validation", rule="R-002"), "boundary")]
GOOD_ASKED = ([{"id": "Q-001", "key": k2("shopping list", "limit")}], [{"id": "A-001", "key": k2("item", "permission")}])


class KeysTest(unittest.TestCase):
    def test_aspects_are_the_schemas(self):
        with open(SCHEMA, encoding="utf-8") as fh:
            enum = json.load(fh)["$defs"]["aspect"]["enum"]
        with open(TASK_SCHEMA, encoding="utf-8") as fh:
            task_enum = json.load(fh)["$defs"]["key_v2"]["properties"]["aspect"]["enum"]
        self.assertEqual((list(ASPECTS), list(ASPECTS)), (enum, task_enum))

    def test_candidates(self):
        want = k2("product", "validation", rule="R-002")
        self.assertEqual(v2_misses(k2("Products", "validation", rule="R-002", target_id="x"), want), set())
        self.assertEqual(v2_misses(k2("product", "limit"), want), {"aspect", "rule"})
        self.assertEqual(v2_misses(k2("dish", "validation", rule="R-002"), want), {"entity"})
        self.assertEqual(v2_misses(k2("catalog items", "validation", rule="R-002"), want, ["catalog item"]), set())
        self.assertIsNone(v2_misses({"entity": "product", "target_id": None, "attribute": "x"}, want))
        self.assertEqual(v2_misses({"entity": "product"}, k2("product", "validation")), {"aspect"})

    def test_choice(self):
        a = {"id": "A", "key": k2("item", "refusal")}
        b = {"id": "B", "key": k2("item", "refusal", rule="R-002")}
        self.assertEqual(choose(k2("item", "refusal", rule="R-002"), [a, b])["id"], "B")   # B's exact
        self.assertEqual(choose(k2("item", "refusal"), [a, b])["id"], "A")
        self.assertEqual(choose(k2("item", "refusal", rule="R-009"), [a, b])["id"], "A")   # one candidate: a rule
        #                                                                                   only the output sets
        c = {"id": "C", "key": k2("item", "refusal", target_id="t")}
        self.assertIsNone(choose(k2("item", "refusal", rule="R-002", target_id="t"), [b, c]))   # ambiguous

    def test_version(self):
        self.assertEqual(key_version(v2_task()["spec"]), 2)
        self.assertEqual(key_version(task()["spec"]), 1)
        mixed = v2_task()["spec"]
        mixed["gaps"][0]["key"] = {"entity": "x", "target_id": None, "attribute": "y"}
        with self.assertRaises(HarnessError):
            key_version(mixed)


class ScoreV2Test(unittest.TestCase):
    def score(self, out, t=None):
        return score(copy.deepcopy(t or v2_task()), OK, out, None, AREAS)

    def test_a_good_run(self):
        r = self.score(output(GOOD_ACS, *GOOD_ASKED))
        self.assertEqual(r["key_format"], 2)
        self.assertEqual(r["counts"], {"ac_coverage": [3, 3], "unsupported_ac_rate": [0, 4], "gap_recall": [2, 2],
                                       "question_precision": [2, 2], "declaration_recall": [1, 1],
                                       "invented_fact_rate": [0, 2]})
        self.assertTrue(r["success"])

    def test_needs_negative(self):
        acs = GOOD_ACS[:2] + [ac(3, k2("product", "validation", rule="R-002"))]   # positive only
        r = self.score(output(acs, *GOOD_ASKED))
        self.assertEqual((r["counts"]["ac_coverage"], r["counts"]["unsupported_ac_rate"]), ([2, 3], [0, 3]))

    def test_v1_keys_and_near_misses(self):
        acs = [ac(1, {"entity": "shopping list", "target_id": None, "attribute": "create"}),   # v1: nothing
               ac(2, k2("item", "edit")),                                                     # aspect near miss
               ac(3, k2("product", "validation", rule="R-009"), "negative")]                  # rule near miss
        r = self.score(output(acs, [{"id": "Q-001", "key": {"entity": "shopping list"}}], []))   # no aspect
        self.assertEqual((r["counts"]["ac_coverage"], r["counts"]["unsupported_ac_rate"]), ([0, 3], [3, 3]))
        self.assertEqual(r["counts"]["question_precision"], [0, 1])
        d = r["diagnostics"]
        self.assertEqual((d["aspect_near_miss"], d["rule_near_miss"], d["target_near_miss"], d["ambiguous_keys"]),
                         (2, 1, 0, 0))   # AC-002 and the aspect-less question; AC-003
        # By pair, spec > output: AC-002 (item/edit) is an aspect-only miss of E2 (state) and of a gap
        # (permission); the question names shopping list with no aspect: E1 (create) and a gap (limit).
        self.assertEqual(d["aspect_pairs_ac"], {"permission>edit": 1, "state>edit": 1})
        self.assertEqual(d["aspect_pairs_asked"], {"create>none": 1, "limit>none": 1})

    def test_aspect_pairs_on_the_summary(self):
        acs = [ac(1, k2("item", "edit")), ac(2, k2("items", "edit")), ac(3, k2("shopping list", "display"))]
        t = v2_task()
        t["set"], t["split"] = "golden", "hidden"
        results = [score(copy.deepcopy(t), OK, output(acs), None, AREAS, run=n) for n in (1, 2)]
        agg = aggregate_counts(results, "set-1", "analyst", "a" * 40, "m")
        self.assertEqual(agg["diagnostics"]["aspect_pairs_ac"],
                         {"permission>edit": 4, "state>edit": 4, "create>display": 2, "limit>display": 2})
        line = [x for x in summary_counts(agg).splitlines() if x.startswith("Aspect near misses by pair, ACs")]
        self.assertEqual(line, ["Aspect near misses by pair, ACs (spec > output), not scored: permission > edit 4, "
                                "state > edit 4, create > display 2, limit > display 2."])
        self.assertNotIn("questions and assumptions (spec", summary_counts(agg))   # none asked: no line

    def test_entity_agreement(self):
        acs = [ac(1, k2("widget", "create")),            # unmatched, an entity the spec doesn't have
               ac(2, k2("Shopping-Lists", "create")),    # matches E1
               ac(3, k2("item", "edit"))]                # unmatched, a spec entity
        asked = ([{"id": "Q-001", "key": k2("gadget", "limit")}],          # unmatched, unknown entity
                 [{"id": "A-001", "key": k2("item", "permission")}])      # matches the item gap
        d = self.score(output(acs, *asked))["diagnostics"]
        self.assertEqual((d["unmatched_acs_entity_unknown"], d["unmatched_asked_entity_unknown"]), (1, 1))
        # E2 (item) is missed but an AC names item; E3 (product, alias catalog entry) is named by no AC.
        self.assertEqual(d["missed_expected_entity_unnamed"], 1)
        # The shopping-list gap is missed; an AC names shopping list, no question or assumption does.
        self.assertEqual((d["missed_gaps_entity_unnamed"], d["missed_gaps_entity_in_acs_only"]), (0, 1))

    def test_whatif_aspect_ignored_and_grouped(self):
        acs = [ac(1, k2("product", "limit", rule="R-002"), "negative"),   # E3 is validation: same group
               ac(2, k2("item", "edit"))]                                 # E2 state (change), gap permission
        r = self.score(output(acs))
        self.assertEqual((r["counts"]["ac_coverage"], r["counts"]["unsupported_ac_rate"]), ([0, 3], [2, 2]))
        ignored, grouped = r["diagnostics"]["whatif_no_aspect"], r["diagnostics"]["whatif_aspect_group"]
        # Aspect ignored: AC-001 matches E3; AC-002 names item, which two entries share: ambiguous, a miss.
        self.assertEqual((ignored["ac_coverage_num"], ignored["ac_coverage_den"], ignored["unsupported_ac_rate_num"],
                          ignored["ambiguous_keys"]), (1, 3, 1, 1))
        # By group: limit and validation are both conditions; edit and state are both changes.
        self.assertEqual((grouped["ac_coverage_num"], grouped["unsupported_ac_rate_num"], grouped["ambiguous_keys"]),
                         (2, 0, 0))
        self.assertEqual(r["counts"]["ac_coverage"], [0, 3])                     # the scored counts don't move

    def test_whatif_on_a_stopped_run_adds_denominators(self):
        stopped = {"status": "completed", "validation": {"ok": False, "reason": "schema_invalid"}}
        r = score(copy.deepcopy(v2_task()), stopped, None, None, AREAS)
        w = r["diagnostics"]["whatif_no_aspect"]
        self.assertEqual((w["ac_coverage_num"], w["ac_coverage_den"], w["gap_recall_den"]), (0, 3, 2))

    def test_whatif_on_the_summary(self):
        acs = [ac(1, k2("product", "limit", rule="R-002"), "negative"), ac(2, k2("item", "edit"))]
        t = v2_task()
        t["set"], t["split"] = "golden", "hidden"
        results = [score(copy.deepcopy(t), OK, output(acs), None, AREAS, run=n) for n in (1, 2)]
        text = summary_counts(aggregate_counts(results, "set-1", "analyst", "a" * 40, "m"))
        ignored = [x for x in text.splitlines() if x.startswith("What-if, aspect ignored")]
        grouped = [x for x in text.splitlines() if x.startswith("What-if, aspects by group")]
        self.assertEqual(len(ignored), 1)
        self.assertIn("ac coverage 33% 2/6 (would", ignored[0])
        self.assertTrue(ignored[0].endswith("; ambiguous keys 2."))
        self.assertIn("ac coverage 67% 4/6 (would", grouped[0])
        self.assertIn("unsupported ac rate 0% 0/4", grouped[0])

    def test_gap_ac_under_assumption_and_invented(self):
        under = output(GOOD_ACS + [ac(5, k2("shopping list", "limit"), cites=["A-001"])], *GOOD_ASKED)
        r = self.score(under)
        self.assertEqual((r["counts"]["unsupported_ac_rate"], r["diagnostics"]["acs_on_gaps_under_assumption"]),
                         ([0, 4], 1))
        stated = output(GOOD_ACS + [ac(5, k2("shopping list", "limit"))], [], [])
        r = self.score(stated)
        self.assertEqual((r["counts"]["invented_fact_rate"], r["counts"]["unsupported_ac_rate"]), ([1, 2], [1, 5]))


    def test_matches_per_entry(self):
        m = self.score(output(GOOD_ACS, *GOOD_ASKED))["matches"]
        self.assertEqual(m["E1"], {"by": ["REQ-101/AC-001"], "covered": True})
        self.assertEqual(m["E3"], {"by": ["REQ-101/AC-003", "REQ-101/AC-004"], "covered": True})
        self.assertEqual(m["G1"], {"by": ["Q-001"], "stated": [], "raised": True, "invented": False})
        self.assertEqual(m["G2"]["by"], ["A-001"])
        stated = self.score(output(GOOD_ACS + [ac(5, k2("shopping list", "limit"))], [], []))["matches"]
        self.assertEqual(stated["G1"], {"by": [], "stated": ["REQ-101/AC-005"], "raised": False, "invented": True})
        negless = self.score(output(GOOD_ACS[:2] + [ac(3, k2("product", "validation", rule="R-002"))]))["matches"]
        self.assertEqual(negless["E3"], {"by": ["REQ-101/AC-003"], "covered": False})   # needs_negative

    def test_agreement_with_labels(self):
        t = v2_task()
        r = score(copy.deepcopy(t), OK, output(GOOD_ACS[:2], [{"id": "Q-001", "key": k2("shopping list", "limit")}]),
                  None, AREAS)
        # Script: E1, E2 covered, E3 not; G1 raised, G2 not. Operator: E1 by the same AC, E2 by another one,
        # E3 covered too (a script miss); G1 not raised but stated (script only raised), G2 raised (operator only).
        labels = {"E1": {"by": ["REQ-101/AC-001"]}, "E2": {"by": ["REQ-101/AC-001"]}, "E3": {"by": ["REQ-101/AC-002"]},
                  "G1": {"by": [], "stated": ["REQ-101/AC-001"]}, "G2": {"by": ["Q-001"], "stated": []}}
        cell = f"{t['id']}/1"
        a = agreement({cell: r}, {cell: labels, "zzzzzzzzzzzz/1": labels})
        self.assertEqual((a["cells_labelled"], a["cells_scored"], a["cells_without_matches"]), (2, 1, 1))
        cov, gap, inv = (a["metrics"][k] for k in ("ac_coverage", "gap_recall", "invented_fact"))
        self.assertEqual((cov["both_yes"], cov["operator_only"], cov["script_only"], cov["both_no"]), (2, 1, 0, 0))
        self.assertEqual(a["covered_both_shared_output"], 1)
        self.assertEqual((gap["both_yes"], gap["operator_only"], gap["script_only"], gap["both_no"]), (0, 1, 1, 0))
        self.assertEqual((inv["both_yes"], inv["operator_only"], inv["both_no"]), (0, 1, 1))
        text = "\n".join(agreement_lines(a, "123456789"))
        self.assertIn("AC coverage: agree 67% 2/3", text)
        self.assertIn("Script misses the operator labels covered: behaviours 100% 1/1, gaps 100% 1/1.", text)
        for secret in ("AC-0", "Q-001", "E1", "G1", t["id"]):
            self.assertNotIn(secret, text)

    def test_agree_command(self):
        t = v2_task()
        r = score(copy.deepcopy(t), OK, output(GOOD_ACS, *GOOD_ASKED), None, AREAS)
        labels = {e: {"by": ["REQ-101/AC-001"]} for e in ("E1", "E2", "E3")}
        labels.update({g: {"by": ["Q-001"], "stated": []} for g in ("G1", "G2")})
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "results"))
            with open(os.path.join(d, "results", f"{t['id']}-1.json"), "w") as fh:
                json.dump(r, fh)
            doc = {"kind": "analyst-coverage", "runs": {"555555": {"cells": {f"{t['id']}/1": labels}}}}
            with open(os.path.join(d, "labels.json"), "w") as fh:
                json.dump(doc, fh)
            run = lambda n: subprocess.run([sys.executable, os.path.join(STAFF, "harness", "analyst_eval.py"), "agree",
                                            "--results", os.path.join(d, "results"), "--labels",
                                            os.path.join(d, "labels.json"), "--run", n, "--out",
                                            os.path.join(d, "t.json")], capture_output=True, text=True, check=True)
            self.assertIn("AC coverage: agree 100% 3/3", run("555555").stdout)
            with open(os.path.join(d, "t.json")) as fh:
                self.assertEqual(json.load(fh)["metrics"]["gap_recall"]["both_yes"], 2)
            self.assertEqual(run("666666").stdout.strip(), "No operator labels for run 666666.")


class CheckV2Test(unittest.TestCase):
    def codes(self, t):
        _, failures = check_task(copy.deepcopy(t), product()[0], tempfile.mkdtemp())
        return [f["code"] for f in failures]

    def test_valid_and_loads(self):
        t = v2_task()
        self.assertEqual(self.codes(t), [])
        self.assertEqual(load_task(write(tempfile.mkdtemp(), "t.json", t), TASK_SCHEMA)["spec"]["expected"][2]
                         ["needs_negative"], True)

    def test_one_key_per_entry(self):
        t = v2_task()
        t["spec"]["expected"][1]["key"] = k2("Items", "state")
        t["spec"]["expected"].append(e2("E4", k2("item", "state"), "Rules", kind="negative"))
        self.assertEqual(self.codes(t), ["key_ambiguous"])                 # a shared full key
        t = v2_task()
        t["spec"]["gaps"][1]["key"] = k2("item", "state", rule="R-002")
        self.assertEqual(self.codes(t), ["key_ambiguous"])                 # a gap shares (entity, aspect)
        t = v2_task()
        t["spec"]["expected"][0]["aliases"] = ["item"]
        t["spec"]["expected"][0]["key"] = k2("shopping list", "state")
        self.assertEqual(self.codes(t), ["key_ambiguous"])                 # through an alias

    def test_key_rules(self):
        t = v2_task()
        t["spec"]["expected"][2]["key"]["rule"] = "R-007"                  # retired on the base
        t["spec"]["expected"][0]["aliases"] = [f"list {n}" for n in range(7)]
        t["spec"]["expected"][1]["key"]["aspect"] = "colour"
        self.assertEqual(sorted(self.codes(t)), ["aliases_over_limit", "key_invalid", "key_rule_not_active"])

    def test_schema_ties_aliases_to_the_key_version(self):
        t = v2_task()
        t["spec"]["expected"][0]["aliases"] = [{"entity": "list", "attribute": "create"}]
        with self.assertRaises(HarnessError):
            load_task(write(tempfile.mkdtemp(), "t.json", t), TASK_SCHEMA)
        v1 = task()
        v1["spec"]["expected"][0]["needs_negative"] = True
        with self.assertRaises(HarnessError):
            load_task(write(tempfile.mkdtemp(), "t.json", v1), TASK_SCHEMA)


if __name__ == "__main__":
    unittest.main()
