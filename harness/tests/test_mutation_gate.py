"""The mutation gate's result table (S-QA-060), its check run and its comment."""
import copy
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plugins", "staff-qa", "checks"))
from helpers import STAFF
from test_qa_mutation_report import Render, outcomes
import subprocess

import mutation_gate as G
import qa_mutation_scope as scope

SCRIPT = os.path.join(STAFF, "plugins", "staff-qa", "checks", "mutation_gate.py")
NONE = outcomes(0, 0, 0, 0, 0, 0)


def result(handlers=NONE, own=NONE, shared=NONE, changed=NONE, **kw):
    return {**copy.deepcopy(Render.RESULT), "groups": {"handlers": handlers, "own": own, "shared": shared, "changed": changed}, "missed": [], **kw}


def scored(new=0, both=0, existing=0, neither=0):
    n = new + both + existing + neither
    return outcomes(new, both, existing, neither, n, n)


class Table(unittest.TestCase):
    def row(self, r, **kw):
        v = G.decide(r, **kw)
        return v["passed"], v["code"], v["marked"]

    def test_a_run_that_could_not_complete_fails(self):
        self.assertEqual(self.row(None), (False, "check.error", False))
        for reason in G.ERRORS:
            for source, why in (("ticket", None), ("citations", "missing")):        # also for a fallback PR
                self.assertEqual(self.row(result(status="not_measured", reason=reason, source=source, why=why)), (False, "check.error", False))

    def test_nothing_to_measure_passes(self):
        for reason in G.NOTHING:
            self.assertEqual(self.row(result(status="not_measured", reason=reason)), (True, None, False))

    def test_a_pr_the_threshold_was_not_set_on_is_for_the_human(self):
        weak = result(handlers=scored(existing=10), own=scored(existing=1))
        self.assertEqual(self.row(weak), (False, "gate.below_threshold", False))
        for why in scope.LINE_REASONS:
            self.assertEqual(self.row({**weak, "source": "citations", "why": why}), (True, None, True))
        self.assertEqual(self.row(weak, based_on_product=True), (True, None, True))
        self.assertEqual(self.row(None, based_on_product=True), (True, None, True))

    def test_code_found_in_git_blocks_like_the_line(self):
        weak = result(changed=scored(both=1, existing=3), source="changes", changes=["c" * 40], functions=[])
        self.assertEqual(self.row(weak), (False, "gate.below_threshold", False))
        self.assertEqual(self.row({**weak, "groups": {**weak["groups"], "changed": scored(both=3, existing=2)}}), (True, None, False))
        for reason in G.ERRORS:
            self.assertEqual(self.row({**weak, "status": "not_measured", "reason": reason}), (False, "check.error", False))

    def test_gaps_count_only_for_code_found_in_git(self):
        for mine, existing, neither, passed in ((5, 0, 5, True), (49, 0, 51, False), (29, 0, 21, True), (9, 0, 41, False), (6, 4, 2, True), (6, 4, 3, False), (5, 4, 0, False)):
            with self.subTest(mine=mine, existing=existing, neither=neither):
                counts = scored(both=mine, existing=existing, neither=neither)
                self.assertEqual(self.row(result(changed=counts, source="changes", changes=["c" * 40], functions=[])),
                                 (True, None, False) if passed else (False, "gate.below_threshold", False))
                self.assertEqual(self.row(result(handlers=counts))[0], mine >= 1.5 * existing)                     # with a line they stay outside

    def test_shared_functions_only(self):
        self.assertEqual(self.row(result(handlers=scored(existing=5), shared=scored(existing=5))), (True, None, True))
        self.assertEqual(self.row(result(handlers=scored(existing=5), own=scored(both=1), shared=scored(existing=5))), (False, "gate.below_threshold", False))
        self.assertEqual(self.row(result(handlers=scored(existing=5))), (False, "gate.below_threshold", False))      # no function of either kind

    def test_the_threshold_compares_counts(self):
        for mine, existing, passed in ((6, 4, True), (59, 41, False), (60, 40, True), (3, 2, True), (2, 2, False), (1, 0, True), (25, 17, False)):
            with self.subTest(mine=mine, existing=existing):
                self.assertEqual(self.row(result(handlers=scored(both=mine, existing=existing)))[0], passed)     # 25 of 42 is 59.5%
        self.assertEqual(self.row(result(handlers=scored(new=2), own=scored(both=1, existing=2)))[0], True)       # both groups, 3 of 5
        self.assertEqual(self.row(result(handlers=scored(new=5, neither=45)))[0], True)                           # gaps are outside the share

    def test_nothing_caught_by_either_side_fails(self):
        self.assertEqual(self.row(result(handlers=scored(neither=9))), (False, "gate.below_threshold", False))


class Files(unittest.TestCase):
    def run_gate(self, r, **kw):
        with tempfile.TemporaryDirectory() as d:
            path, out, comment = (os.path.join(d, n) for n in ("r.json", "c.json", "c.md"))
            if r is not None:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(r if isinstance(r, str) else json.dumps(r))
            args = {"--result": path, "--based-on-product": "false", "--pr": "12", "--head": "a" * 40, "--staff": "b" * 40, "--run-id": "77-2",
                    "--run-url": "https://github.com/o/r/actions/runs/77", "--out": out, "--comment": comment, **kw}
            done = subprocess.run([sys.executable, SCRIPT, *(x for pair in args.items() for x in pair)], capture_output=True, text=True)
            if done.returncode:
                return done.returncode, None
            with open(out, encoding="utf-8") as a, open(comment, encoding="utf-8") as b:
                return json.load(a), b.read()

    def block(self, check):
        return json.loads(re.search(r"<!-- staff-check:v1\n(.*)\n-->", check["output"]["text"]).group(1))

    def test_a_weak_pr(self):
        check, text = self.run_gate(result(handlers=scored(both=1, existing=3)))
        self.assertEqual((check["name"], check["head_sha"], check["conclusion"], check["external_id"]), ("staff/mutation-gate", "a" * 40, "failure", "77-2"))
        self.assertEqual(self.block(check), {"schema": "staff-check:v1", "check": "staff/mutation-gate", "run_id": "77-2", "pr": 12, "passed": False,
                                            "marked": False, "codes": ["gate.below_threshold"]})
        self.assertIn("**Failed.** These tests catch 1 of 4 broken versions (25%), and at least 60% are needed.", text)
        self.assertIn(G.LIMIT, text)
        self.assertIn("| **Narrow:** handlers and own functions | 1 of 4 (25%) |", text)
        self.assertNotIn("blocks nothing", text)

    def test_a_pr_with_many_gaps(self):
        kw = {"source": "changes", "changes": ["c" * 40], "functions": [], "operations": [], "not_found": [], "unknown": [], "not_cited": [], "setup": []}
        check, text = self.run_gate(result(changed=scored(both=9, neither=41), **kw))
        self.assertEqual((check["conclusion"], self.block(check)["codes"]), ("failure", ["gate.below_threshold"]))
        self.assertIn("**Failed.** These tests catch 9 of 9 broken versions (100%) that any API test catches, and 9 of all 50 (18%). At least 50% of all are needed.", text)
        self.assertIn("| **The same, with the gaps counted** | 9 of 50 (18%) |", text)
        self.assertIn("**Passed.** These tests catch 29 of 29 broken versions (100%) that any API test catches, and 29 of all 50 (58%). At least 60% and 50% are needed.",
                      self.run_gate(result(changed=scored(both=29, neither=21), **kw))[1])

    def test_a_marked_pr_says_so_first(self):
        check, text = self.run_gate(result(handlers=scored(both=4), source="citations", why="missing"))
        self.assertEqual((check["conclusion"], check["output"]["title"], self.block(check)["marked"]), ("success", "Passed, a human must judge the tests", True))
        self.assertTrue(text.split("\n")[3].startswith(G.MARKED))

    def test_a_missing_or_broken_result_fails(self):
        for bad in (None, "{", "[]", {**result(), "version": 1}, {**result(), "extra": 1}):
            check, text = self.run_gate(bad)
            self.assertEqual((check["conclusion"], self.block(check)["codes"]), ("failure", ["check.error"]))
            self.assertIn("left no result", text)

    def test_arguments_of_another_shape(self):
        for kw in ({"--head": "main"}, {"--pr": "0"}, {"--run-id": "77"}, {"--run-url": "http://x"}):
            self.assertEqual(self.run_gate(result(), **kw), (2, None))


if __name__ == "__main__":
    unittest.main()
