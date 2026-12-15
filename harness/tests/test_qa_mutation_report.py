"""The mutation report on QA test PRs (S-QA-060): its scope, the two runs' arithmetic and the comment. Stryker is faked."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from helpers import run_cli
from test_qa_diff_check import CODE_MAP, CODE_PATH, FILE, QaDiffCase, TEST_MAP, TEST_PATH, TESTS

import mutation
import qa_mutation_report as Q
from common import HarnessError

SPEC = {"paths": {"/meals": {"post": {"operationId": "addMeal"}, "get": {"operationId": "listMeals"}},
                  "/meals/{id}": {"delete": {"operationId": "removeMeal"}}, "/twice": {"get": {"operationId": "twice"}}}}
ROUTES = """export function routes(app) {
  // app.post("/meals", old);
  app.post<{ Params: { id: string } }>("/meals", async (request, reply) => {
    if (!request.body) return reply.code(400).send();
    return save(request.body);
  });

  app.delete("/meals/:mealId", async (request, reply) => {
    return remove(request.params.mealId);
  });
  app.get("/twice", one);
  app.get("/twice", two);
  const meals = new Map(); meals.get("meals");
}
"""
SOURCE = "backend/src/meals.ts"
REPO_FILES = {SOURCE: ROUTES, "backend/src/meals.test.ts": 'app.get("/meals", x);\n',
              "architecture/system/interfaces/IF-001/openapi-2.1.0.json": json.dumps(SPEC),
              "architecture/system/interfaces/IF-001.md": "---\n" + json.dumps({"id": "IF-001", "versions": [
                  {"version": "2.1.0", "spec": "architecture/system/interfaces/IF-001/openapi-2.1.0.json"},
                  {"version": "9.0.0", "spec": "../secret"}]}) + "\n---\n"}
NEW = "tests/api/new.api.test.ts"
NEW_TEST = '// cites: REQ-001/AC-002, IF-001@2.1.0#addMeal\nit("new", async () => {\n  expect(1).toBe(1);\n});\n'


def key(line, n=0):
    return (SOURCE, line, n, line, n + 5, "BooleanLiteral", "false")


class ReportCase(QaDiffCase):
    def setUp(self):
        super().setUp()
        self.base = self.commit(REPO_FILES)
        self.entry = CODE_MAP["areas"]["system"]

    def scope(self, *cites):
        return Q.scope(self.repo, set(cites), self.entry)

    def measure(self, files, runs, build=None, outcomes=None):
        """measure() with Stryker, the build and the test run faked. runs: {"new": report, "existing": report}."""
        outcomes = {f"{f}::t": "pass" for f in files} if outcomes is None else outcomes
        head, self.calls = self.commit(files), {}

        def fake(tree, mutate, include, exclude, work, name, log, env, tool=None, timeout=None):
            with open(os.path.join(tree, FILE), encoding="utf-8") as fh:
                self.calls[name] = {"mutate": mutate, "include": include, "exclude": exclude, "timeout": timeout, "file": fh.read(), "new": os.path.exists(os.path.join(tree, NEW))}
            return runs[name]
        with mock.patch.object(mutation, "run", fake), mock.patch.object(Q, "build_side", return_value=build), \
                mock.patch.object(Q, "api_outcomes", return_value=outcomes), tempfile.TemporaryDirectory() as work:
            return Q.measure(self.repo, self.base, head, CODE_MAP, TEST_MAP, work)


class Scope(ReportCase):
    def test_a_cited_operation_is_its_whole_handler(self):
        self.assertEqual(self.scope("IF-001@2.1.0#addMeal", "R-001"), ({SOURCE: [(3, 6)]}, ["addMeal"], []))
        self.assertEqual(self.scope("IF-001@2.1.0#removeMeal")[0], {SOURCE: [(8, 10)]})

    def test_what_cannot_be_resolved_is_listed(self):
        for cid, name in (("IF-001@2.1.0#listMeals", "listMeals"), ("IF-001@2.1.0#twice", "twice"), ("IF-001@2.1.0#nope", "nope"),
                          ("IF-001@9.0.0#addMeal", "addMeal"), ("IF-002@2.1.0#addMeal", "addMeal")):
            self.assertEqual(self.scope(cid), ({}, [], [name]), cid)
        self.assertEqual(self.scope("IF-001@2.1.0#/components/x"), ({}, [], []))       # not an operation

    def test_only_new_and_changed_tests_count(self):
        entry = TEST_MAP["areas"]["system"]["api"]
        pats = {k: [Q.rx(p) for p in self.entry["guard_patterns"][0][k]] for k in ("test_decl", "assertion", "skip", "expected_failure")}

        def cites(files):
            head = self.commit(files)
            return Q.changed_tests(self.repo, self.base, head, entry, pats)
        self.assertEqual(cites({NEW: NEW_TEST}), ({NEW: None}, {"REQ-001/AC-002", "IF-001@2.1.0#addMeal"}))
        self.git("reset", "-q", "--hard", self.base)
        self.assertEqual(cites({FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")}), ({FILE: FILE}, set()))
        self.assertEqual(cites({FILE: TESTS.replace('("POST", "/meals")', '("PUT", "/meals")')})[1], {"REQ-001/AC-001", "IF-001@2.1.0#addMeal"})
        self.assertEqual(cites({FILE: TESTS.replace("(not 10)", "(not 11)")}), ({}, set()))           # a comment only


class Measure(ReportCase):
    def test_the_share_and_the_gaps(self):
        new = {key(4): "Killed", key(5): "Timeout", key(5, 9): "Survived", key(3): "NoCoverage"}
        r = self.measure({NEW: NEW_TEST, FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")},
                         {"new": new, "existing": {key(5, 9): "Killed", key(3): "Survived", key(4): "Survived", key(5): "Killed", key(5, 50): "Killed"}})
        self.assertEqual([r[k] for k in ("status", "caught_new_only", "caught_both", "caught_existing_only", "gaps", "generated")],
                         ["measured", 1, 1, 1, 1, 4])
        self.assertEqual([(m["line"], m["caught_by_existing"]) for m in r["missed"]], [(3, False), (5, True)])
        self.assertEqual(self.calls["new"]["mutate"], [f"{SOURCE}:3-6"])
        self.assertEqual(self.calls["new"]["include"], sorted([FILE, NEW]))
        # The existing tests run as they are on the base, against the lines of the chosen mutants only.
        self.assertEqual(self.calls["existing"]["mutate"], [f"{SOURCE}:{n}-{n}" for n in (3, 4, 5)])
        self.assertEqual((self.calls["existing"]["file"], self.calls["existing"]["new"]), (TESTS, False))
        self.assertLessEqual(self.calls["existing"]["timeout"], self.calls["new"]["timeout"])     # one cap for both
        self.assertEqual(self.git("status", "--porcelain"), "")      # and the PR's files are back after

    def test_nothing_caught_is_zero_percent(self):
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Survived"}, "existing": {key(4): "Survived"}})
        self.assertEqual((r["status"], r["gaps"]), ("measured", 1))
        self.assertIn("catch 0 of 0 (0%)", Q.render(r, "a" * 40))

    def test_a_mutant_only_one_run_made_is_not_scored(self):
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed", key(5): "Survived"}, "existing": {key(4): "Killed"}})
        self.assertEqual((r["caught_both"], r["gaps"], r["generated"]), (1, 0, 2))

    def test_files_with_a_failing_test_are_left_out(self):
        other = "tests/api/other.api.test.ts"
        r = self.measure({NEW: NEW_TEST, FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")},
                         {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}},
                         outcomes={f"{NEW}::a": "pass", f"{FILE}::b": "pass", f"{FILE}::c": "assertion", f"{other}::d": "error"})
        self.assertEqual((r["files_left_out"], self.calls["new"]["include"], self.calls["existing"]["exclude"]), (1, [NEW], [other]))

    def test_the_cap(self):
        new = {key(4, n): "Killed" for n in range(80)}
        r = self.measure({NEW: NEW_TEST}, {"new": new, "existing": new})
        self.assertEqual((r["caught_both"], r["generated"]), (Q.MAX_MUTANTS, 80))

    def test_every_reason_it_is_not_measured(self):
        test, ok = {NEW: NEW_TEST}, {"new": {key(4): "Survived"}, "existing": {}}
        cases = [("no_tests", {"tests/api/support/x.ts": "1;\n"}, ok, {}), ("no_operation", {NEW: NEW_TEST.replace("addMeal", "nope")}, ok, {}),
                 ("build_failed", test, ok, {"build": "tail"}), ("no_green_tests", test, ok, {"outcomes": {}}),
                 ("unfinished", test, {"new": None}, {}), ("unfinished", test, {**ok, "existing": None}, {}), ("no_mutants", test, {"new": {}}, {})]
        self.assertEqual({c[0] for c in cases}, set(Q.REASONS))
        for reason, files, runs, kw in cases:
            with self.subTest(reason=reason):
                r = self.measure(files, runs, **kw)
                self.assertEqual((r["status"], r["reason"]), ("not_measured", reason))
                self.assertIn(Q.REASONS[reason], Q.render(r, "a" * 40))
                self.git("reset", "-q", "--hard", self.base)


class Render(unittest.TestCase):
    RESULT = {"version": 1, "status": "measured", "reason": None, "operations": ["addMeal"], "not_found": ["listMeals"],
              "caught_new_only": 1, "caught_both": 1, "caught_existing_only": 1, "gaps": 1, "generated": 9, "files_left_out": 0,
              "missed": [{"file": SOURCE, "line": 5, "mutator": "StringLiteral", "replacement": "[x](http://evil) | @you", "caught_by_existing": True}]}

    def test_the_comment(self):
        text = Q.render(self.RESULT, "a" * 40, "https://github.com/o/r/actions/runs/1")
        self.assertTrue(text.startswith(Q.MARKER))
        for part in ("catch 2 of 3 (66%)", "4 of 9 possible", "`addMeal`", "`listMeals`", f"`{SOURCE}:5`", "(1 of 2 shown)", "blocks nothing"):
            self.assertIn(part, text)
        self.assertNotIn("[x](http", text)
        self.assertNotIn("@you", text)

    def test_a_result_of_another_shape_is_refused(self):
        def bad(**kw):
            r = copy.deepcopy(self.RESULT)
            r.update(kw)
            return r
        miss = self.RESULT["missed"][0]
        for r in ([], bad(version=2), bad(status="passed"), bad(reason="x"), bad(gaps=-1), bad(gaps=True), bad(caught_both="2"),
                  bad(operations=["a b"]), bad(not_found="x"), bad(missed=[miss] * 51),
                  bad(missed=[{**miss, "file": "a`b"}]), bad(missed=[{**miss, "mutator": "<b>"}]), bad(missed=[{**miss, "replacement": "x" * 121}]),
                  bad(missed=[{**miss, "extra": 1}]), bad(status="not_measured", reason="made up")):
            with self.subTest(r=r), self.assertRaises(HarnessError):
                Q.render(r, "a" * 40)


class Cli(ReportCase):
    def test_run_and_render(self):
        head = self.commit({"README.md": "y\n"})
        with tempfile.TemporaryDirectory() as d:
            out, comment = os.path.join(d, "r.json"), os.path.join(d, "c.md")
            r = run_cli("qa_mutation_report.py", "run", "--repo", self.repo, "--base", self.base, "--head", head, "--code-map", CODE_PATH,
                        "--test-map", TEST_PATH, "--work", d, "--out", out)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "mutation report: not_measured no_tests"), r.stderr)
            self.assertEqual(run_cli("qa_mutation_report.py", "render", "--in", out, "--out", comment, "--head", head).returncode, 0)
            self.assertTrue(os.path.getsize(comment))
            self.assertEqual(run_cli("qa_mutation_report.py", "render", "--in", out, "--out", comment, "--head", "x").returncode, 2)


if __name__ == "__main__":
    unittest.main()
