"""The mutation report on QA test PRs (S-QA-060): the PR's tests, the two runs' arithmetic and the comment. Stryker and the
static analysis are faked; test_qa_mutation_scope.py covers what is broken."""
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
import qa_mutation_scope as scope
from common import HarnessError

SPEC = {"paths": {"/meals": {"post": {"operationId": "addMeal"}, "get": {"operationId": "listMeals"}}}}
SOURCE, HELPERS = "backend/src/meals.ts", "backend/src/helpers.ts"
REPO_FILES = {SOURCE: "1;\n" * 40, "architecture/system/interfaces/IF-001/openapi-2.1.0.json": json.dumps(SPEC),
              "architecture/system/interfaces/IF-001.md": "---\n" + json.dumps({"id": "IF-001", "versions": [
                  {"version": "2.1.0", "status": "approved", "spec": "architecture/system/interfaces/IF-001/openapi-2.1.0.json"}]}) + "\n---\n"}


def piece(file, first, last, calls=(), **kw):
    return {"file": file, "start": [first, 1], "end": [last, 99], "calls": list(calls), **kw}


# addMeal's handler is on lines 3 to 6. It calls `own` and, like listMeals, `shared` and `sendError`.
GRAPH = {"routes": [piece(SOURCE, 3, 6, [0, 1, 2], method="post", path="/meals", handler=None, resolved=True),
                    piece(SOURCE, 10, 12, [1, 2], method="get", path="/meals", handler=None, resolved=True),
                    piece(SOURCE, 20, 20, method="get", path=None, handler=None, resolved=False)],
         "functions": [piece(HELPERS, 1, 5, name="own"), piece(HELPERS, 11, 15, name="shared"), piece(HELPERS, 21, 25, name="sendError")]}
NEW = "tests/api/new.api.test.ts"
NEW_TEST = '// cites: REQ-001/AC-002, IF-001@2.1.0#addMeal\nit("new", async () => {\n  expect(1).toBe(1);\n});\n'
TICKET = {"version": 1, "operations": ["addMeal"], "reason": None, "interfaces": ["IF-001@2.1.0"]}


def key(line, n=1, file=SOURCE):
    return (file, line, n, line, n + 5, "BooleanLiteral", "false")


class ReportCase(QaDiffCase):
    def setUp(self):
        super().setUp()
        self.base = self.commit(REPO_FILES)
        self.entry = CODE_MAP["areas"]["system"]

    def measure(self, files, runs, build=None, outcomes=None, made=None, graph=GRAPH, ticket=TICKET, plumbing=("sendError",)):
        """measure() with the static analysis, Stryker, the build and the test run faked. runs: {"new": report, "existing": report}."""
        outcomes = {f"{f}::t": "pass" for f in files} if outcomes is None else outcomes
        head, self.calls = self.commit(files), {}
        test_map = copy.deepcopy(TEST_MAP)
        test_map["areas"]["system"]["api"]["mutation"] = {"plumbing": {"functions": list(plumbing)}}

        def discover(tree, mutate, work, log, env, tool=None):
            self.assertEqual(self.calls, {})         # the choice comes before any mutation run
            self.listed = mutate
            return list(runs["new"] or {}) if made is None else made

        def fake(tree, mutate, include, exclude, work, name, log, env, tool=None, timeout=None):
            with open(os.path.join(tree, FILE), encoding="utf-8") as fh:
                self.calls[name] = {"mutate": mutate, "include": include, "exclude": exclude, "timeout": timeout, "file": fh.read(), "new": os.path.exists(os.path.join(tree, NEW))}
            return runs[name]
        with mock.patch.object(mutation, "run", fake), mock.patch.object(mutation, "discover", discover), \
                mock.patch.object(Q, "build_side", return_value=build), mock.patch.object(Q, "api_outcomes", return_value=outcomes), \
                mock.patch.object(scope, "call_graph", return_value=graph), tempfile.TemporaryDirectory() as work:
            return Q.measure(self.repo, self.base, head, CODE_MAP, test_map, work, ticket=ticket)


def counts(r, group="handlers"):
    return [r["groups"][group][k] for k in Q.COUNTS]


class Tests(ReportCase):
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
    def test_the_counts_and_the_gaps(self):
        new = {key(4): "Killed", key(5): "Timeout", key(5, 9): "Survived", key(3): "NoCoverage"}
        r = self.measure({NEW: NEW_TEST, FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")},
                         {"new": new, "existing": {key(5, 9): "Killed", key(3): "Survived", key(4): "Survived", key(5): "Killed", key(5, 50): "Killed"}})
        self.assertEqual((r["status"], counts(r)), ("measured", [1, 1, 1, 1, 4, 4]))
        self.assertEqual([(m["line"], m["group"], m["caught_by_existing"]) for m in r["missed"]], [(3, "handlers", False), (5, "handlers", True)])
        self.assertEqual(self.listed, [f"{HELPERS}:1-5", f"{HELPERS}:11-15", f"{SOURCE}:3-6"])
        self.assertEqual(self.calls["new"]["include"], sorted([FILE, NEW]))
        # Both runs make the chosen mutants. The existing tests run as they are on the base.
        self.assertEqual(self.calls["new"]["mutate"], [f"{SOURCE}:3:0-3:5", f"{SOURCE}:4:0-4:5", f"{SOURCE}:5:0-5:5", f"{SOURCE}:5:8-5:13"])
        self.assertEqual(self.calls["existing"]["mutate"], self.calls["new"]["mutate"])
        self.assertEqual((self.calls["existing"]["file"], self.calls["existing"]["new"]), (TESTS, False))
        self.assertLessEqual(self.calls["existing"]["timeout"], self.calls["new"]["timeout"])     # one cap for both
        self.assertEqual(self.git("status", "--porcelain"), "")      # and the PR's files are back after

    def test_the_groups(self):
        new = {key(4): "Killed", key(2, file=HELPERS): "Survived", key(12, file=HELPERS): "Survived"}
        r = self.measure({NEW: NEW_TEST}, {"new": new, "existing": {k: "Killed" for k in new}}, made=[*new, key(11), key(22, file=HELPERS)])
        self.assertEqual([counts(r, g) for g in scope.GROUPS], [[0, 1, 0, 0, 1, 1], [0, 0, 1, 0, 1, 1], [0, 0, 1, 0, 1, 1]])
        self.assertEqual([(f["name"], f["group"], f["routes"]) for f in r["functions"]], [("own", "own", 1), ("shared", "shared", 2)])
        self.assertEqual([(f["name"], f["reason"]) for f in r["left_out"]], [("sendError", "plumbing")])
        self.assertEqual(r["unresolved"], [{"file": SOURCE, "line": 20}])
        self.assertEqual((Q.share(r, ("handlers", "own")), Q.share(r, scope.GROUPS)), ("1 of 2 (50%)", "1 of 3 (33%)"))

    def test_the_scope_comes_from_the_line_or_the_citations(self):
        runs = {"new": {key(11): "Killed", key(4): "Killed"}, "existing": {key(11): "Killed", key(4): "Killed"}}
        r = self.measure({NEW: NEW_TEST}, runs, ticket={**TICKET, "operations": ["listMeals", "nope"]})
        self.assertEqual([r[k] for k in ("source", "why", "operations", "unknown", "not_cited", "setup")],
                         ["ticket", None, ["listMeals"], ["nope"], ["listMeals"], ["addMeal"]])
        self.assertEqual(self.calls["new"]["mutate"], [f"{SOURCE}:11:0-11:5"])
        self.git("reset", "-q", "--hard", self.base)
        r = self.measure({NEW: NEW_TEST}, runs, ticket={**scope.NO_TICKET, "reason": "missing"})
        self.assertEqual([r[k] for k in ("source", "why", "operations", "setup")], ["citations", "missing", ["addMeal"], []])
        self.assertEqual(self.calls["new"]["mutate"], [f"{SOURCE}:4:0-4:5"])

    def test_only_shared_functions_leave_the_narrow_share_out(self):
        new = {key(12, file=HELPERS): "Killed"}
        r = self.measure({NEW: NEW_TEST}, {"new": new, "existing": new})
        text = render(r)
        self.assertIn("| not measured: no mutant in them ran |", text)
        self.assertIn("| 1 of 1 (100%) |", text)

    def test_nothing_caught_is_zero_percent(self):
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Survived"}, "existing": {key(4): "Survived"}})
        self.assertEqual((r["status"], counts(r)[3]), ("measured", 1))
        self.assertIn("| **Narrow:** handlers and own functions | 0 of 0 (0%) |", render(r))

    def test_a_mutant_that_did_not_run_is_not_scored_and_not_replaced(self):
        made = [key(4, n) for n in range(1, 81)]
        chosen = sorted(made, key=scope.hashed)[:50]
        new = {k: "Killed" for k in chosen[1:]}
        r = self.measure({NEW: NEW_TEST}, {"new": new, "existing": {**new, chosen[0]: "Killed"}}, made=made)
        self.assertEqual(counts(r), [0, 49, 0, 0, 80, 50])
        text = render(r)
        self.assertIn("30 left out by the cap of 50, and 1 chosen but couldn't run.", text)

    def test_files_with_a_failing_test_are_left_out(self):
        other = "tests/api/other.api.test.ts"
        r = self.measure({NEW: NEW_TEST, FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")},
                         {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}},
                         outcomes={f"{NEW}::a": "pass", f"{FILE}::b": "pass", f"{FILE}::c": "assertion", f"{other}::d": "error"})
        self.assertEqual((r["files_left_out"], self.calls["new"]["include"], self.calls["existing"]["exclude"]), (1, [NEW], [other]))

    def test_every_reason_it_is_not_measured(self):
        test, ok = {NEW: NEW_TEST}, {"new": {key(4): "Survived"}, "existing": {key(4): "Survived"}}
        cases = [("no_tests", {"tests/api/support/x.ts": "1;\n"}, ok, {}), ("no_operation", test, ok, {"graph": {"routes": [], "functions": []}}),
                 ("no_operation", {NEW: NEW_TEST.replace(", IF-001@2.1.0#addMeal", "")}, ok, {"ticket": scope.NO_TICKET}),
                 ("build_failed", test, ok, {"build": "tail"}), ("no_green_tests", test, ok, {"outcomes": {}}),
                 ("unfinished", test, {"new": None}, {"made": [key(4)]}), ("unfinished", test, {**ok, "existing": None}, {}),
                 ("no_mutants", test, ok, {"made": []}), ("no_mutants", test, {"new": {}, "existing": {}}, {"made": [key(4)]})]
        self.assertEqual({c[0] for c in cases}, set(Q.REASONS))
        for reason, files, runs, kw in cases:
            with self.subTest(reason=reason):
                r = self.measure(files, runs, **kw)
                self.assertEqual((r["status"], r["reason"]), ("not_measured", reason))
                self.assertIn(Q.REASONS[reason], render(r))
                self.git("reset", "-q", "--hard", self.base)

    def test_a_failed_listing_stops_the_report(self):
        with mock.patch.object(mutation, "discover", return_value=None), mock.patch.object(Q, "build_side", return_value=None), \
                mock.patch.object(Q, "api_outcomes", return_value={f"{NEW}::t": "pass"}), mock.patch.object(scope, "call_graph", return_value=GRAPH), \
                tempfile.TemporaryDirectory() as work:
            r = Q.measure(self.repo, self.base, self.commit({NEW: NEW_TEST}), CODE_MAP, TEST_MAP, work, ticket=TICKET)
        self.assertEqual(r["reason"], "unfinished")


SHA, STAFF = "a" * 40, "b" * 40


def render(r, run_url=""):
    return Q.render(r, "12", SHA, STAFF, run_url)


def outcomes(*n):
    return dict(zip(Q.COUNTS, n))


class Render(unittest.TestCase):
    RESULT = {"version": 2, "status": "measured", "reason": None, "source": "ticket", "why": None, "operations": ["addMeal"],
              "not_found": ["lost"], "unknown": ["nope"], "not_cited": ["listMeals"], "setup": ["login"],
              "groups": {"handlers": outcomes(1, 1, 1, 1, 9, 4), "own": outcomes(1, 0, 0, 0, 1, 1), "shared": outcomes(0, 0, 2, 0, 3, 3)},
              "missed": [{"file": SOURCE, "line": 5, "mutator": "StringLiteral", "replacement": "[x](http://evil) | @you", "group": "own", "caught_by_existing": True}],
              "functions": [{"name": "Store.#sum", "file": HELPERS, "line": 3, "group": "shared", "routes": 7}],
              "left_out": [{"name": "sendError", "file": HELPERS, "line": 9, "reason": "plumbing"}],
              "unresolved": [{"file": SOURCE, "line": 20}], "files_left_out": 1}

    def test_the_comment(self):
        text = render(self.RESULT, "https://github.com/o/r/actions/runs/1")
        self.assertTrue(text.startswith(Q.MARKER))
        for part in ("handlers and own functions | 3 of 4 (75%) |", "shared functions too | 3 of 6 (50%) |", "| Handlers | 1 | 1 | 1 | 1 | 4 | 9 |",
                     "| Shared functions | 0 | 0 | 2 | 0 | 2 | 3 |", "5 left out by the cap of 50, and 1 chosen but couldn't run.", "blocks nothing",
                     "from the ticket's line: `addMeal`.", "No single route handler found: `lost`", "not a known operation; skipped: `nope`",
                     "cited by no new or changed test: `listMeals`", "counted as setup and not broken: `login`", f"`{SOURCE}:5` | Own functions",
                     f"| `Store.#sum` | `{HELPERS}:3` | Shared functions | 7 |", f"| `sendError` | `{HELPERS}:9` | listed as plumbing |",
                     "at most 3 steps", f"couldn't resolve: `{SOURCE}:20`", "1 test file(s) left out", "PR 12 · head aaaaaaa · script staff@bbbbbbb · [run]("):
            self.assertIn(part, text)
        self.assertNotIn("[x](http", text)
        self.assertNotIn("@you", text)

    def test_a_fallback_says_why_and_that_it_does_not_count(self):
        for why, words in scope.LINE_REASONS.items():
            text = render({**self.RESULT, "source": "citations", "why": why})
            self.assertIn(f"from the tests' citations, because {words}: `addMeal`. These figures don't count toward the threshold.", text)

    def test_a_result_of_another_shape_is_refused(self):
        def bad(**kw):
            return {**copy.deepcopy(self.RESULT), **kw}

        def row(field, **kw):
            return bad(**{field: [{**self.RESULT[field][0], **kw}]})
        groups = self.RESULT["groups"]
        for r in ([], None, bad(version=1), bad(status="passed"), bad(reason="x"), bad(extra=1), bad(source="title"), bad(why="missing"),
                  bad(source="citations"), bad(source="citations", why=["missing"]), bad(files_left_out=True),
                  *(bad(**{k: v}) for k in ("operations", "not_found", "unknown", "not_cited", "setup") for v in (["a b"], "x", ["a"] * 51, [1], ["a\n"])),
                  bad(groups={}), bad(groups={**groups, "own": outcomes(1, 0, 0, 0, 1)}), bad(groups={**groups, "own": outcomes(-1, 0, 0, 0, 1, 1)}),
                  bad(groups={**groups, "own": outcomes(True, 0, 0, 0, 1, 1)}), bad(groups={**groups, "own": outcomes(2, 0, 0, 0, 1, 1)}),
                  bad(groups={**groups, "own": outcomes(1, 0, 0, 0, 1, 2)}), bad(missed=self.RESULT["missed"] * 51),
                  row("missed", file="a`b"), row("missed", mutator="<b>"), row("missed", replacement="x" * 121), row("missed", extra=1),
                  row("missed", group="all"), row("missed", line=0), row("missed", caught_by_existing=1), row("functions", name="a|b"),
                  row("functions", group="handlers"), row("functions", routes="7"), row("left_out", reason="why not"), row("left_out", reason=[]),
                  row("unresolved", line="3"), bad(unresolved=[3]), bad(status="not_measured", reason="made up")):
            with self.subTest(r=r), self.assertRaises(HarnessError):
                render(r)


class Cli(ReportCase):
    def test_run_and_render(self):
        head = self.commit({"README.md": "y\n"})
        with tempfile.TemporaryDirectory() as d:
            out, comment, ticket = os.path.join(d, "r.json"), os.path.join(d, "c.md"), os.path.join(d, "t.json")
            with open(ticket, "w", encoding="utf-8") as fh:
                json.dump(TICKET, fh)
            r = run_cli("qa_mutation_report.py", "run", "--repo", self.repo, "--base", self.base, "--head", head, "--code-map", CODE_PATH,
                        "--test-map", TEST_PATH, "--work", d, "--out", out, "--ticket", ticket)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "mutation report: not_measured no_tests"), r.stderr)

            def comments(pr="7", head=head, staff=STAFF):
                return run_cli("qa_mutation_report.py", "render", "--in", out, "--out", comment, "--pr", pr, "--head", head, "--staff", staff).returncode
            self.assertEqual(comments(), 0)
            self.assertTrue(os.path.getsize(comment))
            self.assertEqual([comments(head="x"), comments(staff="main"), comments(pr="0")], [2, 2, 2])

    def test_ticket(self):
        with tempfile.TemporaryDirectory() as d:
            operators, body, out = (os.path.join(d, n) for n in ("operators.yml", "body.md", "t.json"))
            with open(operators, "w", encoding="utf-8") as fh:
                fh.write("version: 1\noperators:\n  - github: someone\n    id: 42\n")
            with open(body, "w", encoding="utf-8") as fh:
                fh.write("Operations under test: addMeal\r\nIF-001@2.1.0\r\n")

            def ticket(*args):
                r = run_cli("qa_mutation_report.py", "ticket", "--operators", operators, "--out", out, *args)
                if r.returncode:
                    return r.returncode
                with open(out, encoding="utf-8") as fh:
                    return json.load(fh)
            self.assertEqual(ticket("--body", body, "--editor-id", "42"), TICKET)
            self.assertEqual(ticket("--body", body, "--editor-id", "43")["reason"], "other_account")
            self.assertEqual(ticket("--body", body)["reason"], "other_account")
            self.assertEqual(ticket(), scope.NO_TICKET)
            self.assertEqual(ticket("--body", body, "--editor-id", "x"), 2)


if __name__ == "__main__":
    unittest.main()
