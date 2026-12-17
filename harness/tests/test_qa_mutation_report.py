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
UNIT_TESTS = """import { expect, it } from "vitest";
// cites: REQ-001/AC-002
it("mine", () => {
  expect(1).toBe(1);
});
// cites: REQ-001/AC-001
it("another one", () => {
  expect(2).toBe(2);
});
"""
TICKET = {"version": 2, "operations": ["addMeal"], "reason": None, "interfaces": ["IF-001@2.1.0"], "acs": []}


def key(line, n=1, file=SOURCE):
    return (file, line, n, line, n + 5, "BooleanLiteral", "false")


class ReportCase(QaDiffCase):
    def setUp(self):
        super().setUp()
        self.base = self.commit(REPO_FILES)
        self.entry = CODE_MAP["areas"]["system"]

    def measure(self, files, runs, build=True, passed=None, made=None, graph=GRAPH, ticket=TICKET, plumbing=("sendError",), took=1):
        """measure() with the static analysis and the containers faked. runs: {"new": mutants, "existing": mutants}, each
        None for a run that didn't end. passed: {test file: whether it passes} in the PR's container."""
        case, head, self.calls, self.order = self, self.commit(files), {}, []
        passed = {f: True for f in files} if passed is None else passed
        test_map, code_map = copy.deepcopy(TEST_MAP), copy.deepcopy(CODE_MAP)
        test_map["areas"]["system"]["api"]["mutation"] = {"plumbing": {"functions": list(plumbing)}}
        code_map["areas"]["system"]["work_commands"] = {"image": "node@sha256:" + "0" * 64, "mirror": "registry.npmjs.org"}
        clock = [0.0]

        class Box:
            def __init__(self, image, mirror, layer, log, tool):
                case.image = (image, mirror)

            def build(self, folder):
                case.order.append("build")
                was = os.path.join(folder, FILE)
                if os.path.exists(was):
                    with open(was, encoding="utf-8") as fh:
                        case.built = (fh.read(), os.path.exists(os.path.join(folder, NEW)))
                return build

            def discover(self, patterns):
                case.order.append("discover")
                case.listed = patterns
                return list(runs["new"] or {}) if made is None else made or (None if made is False else [])

            def run(self, name, patterns, chosen, include, timeout, add=None, drop=()):
                case.order.append(name)
                case.calls[name] = {"mutate": patterns, "chosen": chosen, "include": include, "timeout": timeout, "add": add, "drop": drop}
                clock[0] += took
                if name == "unit":
                    return (dict.fromkeys(include, True), runs["unit"]) if "unit" in runs and runs["unit"] is not None else (dict.fromkeys(include, "unit" in runs), None)
                return (None, None) if runs[name] is None else (passed if name == "new" else {}, runs[name])

            def close(self):
                case.order.append("close")
        with mock.patch.object(Q.sandbox, "Sandbox", Box), mock.patch.object(scope, "call_graph", return_value=graph), \
                mock.patch.object(Q.time, "monotonic", lambda: clock[0]), tempfile.TemporaryDirectory() as work:
            return Q.measure(self.repo, self.base, head, code_map, test_map, work, ticket=ticket)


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
        # Both runs make the chosen mutants.
        self.assertEqual(self.calls["new"]["mutate"], [f"{SOURCE}:3:0-3:5", f"{SOURCE}:4:0-4:5", f"{SOURCE}:5:0-5:5", f"{SOURCE}:5:8-5:13"])
        self.assertEqual(self.calls["existing"]["mutate"], self.calls["new"]["mutate"])
        self.assertLess(self.calls["new"]["timeout"], self.calls["existing"]["timeout"])     # one limit for both
        self.assertEqual((r["seconds"], r["timeouts"]), ({"unit": 0, "existing": 1, "new": 1}, {"unit": 0, "existing": 0, "new": 1}))

    def test_the_pr_reaches_its_own_container_only(self):
        changed, helper = TESTS.replace("toHaveLength(2)", "toHaveLength(3)"), "tests/api/support/x.ts"
        self.measure({NEW: NEW_TEST, FILE: changed, helper: "1;\n"}, {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}})
        # The choice and the existing tests' result come before any file of the PR is in a container.
        self.assertEqual(self.order, ["build", "discover", "existing", "new", "close"])
        self.assertEqual(self.built, (TESTS, False))
        self.assertEqual((self.calls["existing"]["add"], self.calls["existing"]["drop"]), (None, ()))
        self.assertEqual(self.calls["new"]["add"], {NEW: NEW_TEST.encode(), FILE: changed.encode(), helper: b"1;\n"})

    def test_a_file_the_pr_removes_is_gone_for_its_own_tests(self):
        self.git("mv", FILE, "tests/api/moved.api.test.ts")
        self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}})
        self.assertEqual((self.calls["new"]["drop"], sorted(self.calls["new"]["add"])), ([FILE], ["tests/api/moved.api.test.ts", NEW]))

    def test_a_change_outside_the_tests_is_refused(self):
        with self.assertRaises(HarnessError):
            self.measure({NEW: NEW_TEST, SOURCE: "2;\n"}, {"new": {}, "existing": {}})
        self.assertEqual(self.order, [])                   # nothing was built or run
        with self.assertRaises(HarnessError):              # also when the PR has no test
            self.measure({SOURCE: "3;\n"}, {"new": {}, "existing": {}})

    def test_the_prs_run_cannot_raise_its_share_by_leaving_mutants_out(self):
        existing = {key(4): "Killed", key(5): "Survived", key(6): "Survived"}
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed"}, "existing": existing}, made=[*existing, key(3)])
        self.assertEqual(counts(r), [0, 1, 0, 2, 4, 4])     # 5 and 6 count as missed; 3 couldn't run for the existing tests

    def test_a_layer_without_tests_on_the_base(self):
        self.git("rm", "-q", FILE)
        self.git("commit", "-q", "-m", "no tests")
        self.base = self.git("rev-parse", "HEAD").strip()
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed"}, "existing": None}, made=[key(4), key(5)])
        self.assertNotIn("existing", self.order)
        self.assertEqual((r["status"], counts(r)), ("measured", [1, 0, 0, 1, 2, 2]))

    def test_containers_that_do_not_work(self):
        with self.assertRaisesRegex(HarnessError, "sandbox_failed"), mock.patch.object(Q.scope, "assign", side_effect=Q.sandbox.SetupError("docker")):
            self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed"}, "existing": {}})
        self.assertEqual(self.order[-1], "close")

    def test_no_time_left_for_the_prs_tests(self):
        r = self.measure({NEW: NEW_TEST}, {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}}, took=Q.GATE_CAP)
        self.assertEqual((r["reason"], self.order), ("unfinished", ["build", "discover", "existing", "close"]))

    def test_the_groups(self):
        new = {key(4): "Killed", key(2, file=HELPERS): "Survived", key(12, file=HELPERS): "Survived"}
        r = self.measure({NEW: NEW_TEST}, {"new": new, "existing": {k: "Killed" for k in new}}, made=[*new, key(11), key(22, file=HELPERS)])
        self.assertEqual([counts(r, g) for g in scope.GROUPS], [[0, 1, 0, 0, 1, 1], [0, 0, 1, 0, 1, 1], [0, 0, 1, 0, 1, 1], [0] * 6])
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

    def built(self):
        """The base gets a merged change for REQ-001/AC-002: line 11 of the source and a unit test that cites it."""
        lines = REPO_FILES[SOURCE].split("\n")
        lines[10] = "2;"
        self.base = self.commit({SOURCE: "\n".join(lines), "backend/src/meals.test.ts": UNIT_TESTS})
        return {**TICKET, "operations": [], "reason": "missing", "acs": ["REQ-001/AC-002", "REQ-001/AC-009"]}

    def test_without_a_line_the_scope_is_the_code_built_for_the_ticket(self):
        ticket, runs = self.built(), {"unit": {key(11): "Killed", key(11, 9): "Survived"}, "new": {key(11): "Killed"}, "existing": {key(11): "Killed"}}
        r = self.measure({NEW: NEW_TEST}, runs, ticket=ticket, made=[key(11), key(11, 9), key(11, 20)])
        self.assertEqual([r[k] for k in ("status", "source", "why", "operations", "changes", "acs_without_change", "unreadable")],
                         ["measured", "changes", None, [], [self.base], ["REQ-001/AC-009"], []])
        self.assertEqual((self.listed, counts(r, "changed"), counts(r)), ([f"{SOURCE}:11-11"], [0, 1, 0, 0, 1, 1], [0] * 6))
        # The unit tests choose what is scored, before the PR's code runs, and without the test of another AC.
        self.assertEqual((self.order, self.calls["existing"]["chosen"]), (["build", "discover", "unit", "existing", "new", "close"], {key(11)}))
        self.assertEqual(list(self.calls["unit"]["add"]), ["backend/src/meals.test.ts"])
        self.assertEqual(r["unit"], {"tests": 1, "failed": 0, "untied": 2})
        text = render(r)
        for part in ("the Developer's 1 unit tests for these criteria catch are scored; 2 others were left out.", f"wrote for the ticket's criteria, from git: {self.base}.", "| **Code that was built for this ticket** | 1 of 1 (100%) |",
                     "| Changed code | 0 | 1 | 0 | 0 | 1 | 1 |", "so their code isn't measured: `REQ-001/AC-009`."):
            self.assertIn(part, text)
        self.assertNotIn("| Handlers |", text)
        self.assertNotIn("wasn't used", text)
        for line, unknown in (({"reason": "malformed"}, []), ({"reason": None, "operations": ["nope"]}, ["nope"])):       # a line with a mistake
            self.git("reset", "-q", "--hard", self.base)
            r = self.measure({NEW: NEW_TEST}, runs, ticket={**ticket, **line}, made=[key(11)])
            self.assertEqual((r["source"], r["why"], r["unknown"]), ("changes", line["reason"] or "unknown", unknown))
            self.assertIn(f"line wasn't used: {scope.LINE_REASONS[r['why']]}.", render(r))
        self.git("reset", "-q", "--hard", self.base)                                       # an operator's line still wins
        self.assertEqual(self.measure({NEW: NEW_TEST}, runs, ticket={**ticket, "operations": ["listMeals"], "reason": None})["source"], "ticket")

    def test_no_change_for_the_ticket_falls_back_to_the_citations(self):
        runs = {"unit": {}, "new": {key(4): "Killed"}, "existing": {key(4): "Killed"}}
        r = self.measure({NEW: NEW_TEST}, runs, ticket={**self.built(), "acs": ["REQ-001/AC-009"]})
        self.assertNotIn("unit", self.order)
        self.assertEqual((r["source"], r["why"], r["operations"], r["changes"]), ("citations", "no_change", ["addMeal"], []))
        self.assertIn("no merged change with a unit test for its criteria was found", render(r))

    def test_unit_tests_that_tie_nothing_fall_back_and_a_run_that_fails_does_not(self):
        ticket, rest = self.built(), {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}}
        for unit, failed in (({"unit": {key(4): "Survived"}}, 0), ({}, 1)):          # they catch nothing, or fail on the unbroken code
            self.git("reset", "-q", "--hard", self.base)
            r = self.measure({NEW: NEW_TEST}, {**unit, **rest}, ticket=ticket)
            self.assertEqual((r["status"], r["source"], r["why"], r["operations"], r["unit"]["failed"]), ("measured", "citations", "no_change", ["addMeal"], failed))
        self.git("reset", "-q", "--hard", self.base)
        r = self.measure({NEW: NEW_TEST}, {"unit": None, **rest}, ticket=ticket)                                  # they pass, and the mutation run ends early
        self.assertEqual((r["reason"], self.order[-2:]), ("unfinished", ["unit", "close"]))

    def test_the_unit_tests_of_the_tickets_acs(self):
        pats = {k: [Q.rx(p) for p in self.entry["guard_patterns"][0][k]] for k in ("test_decl", "assertion", "skip", "expected_failure")}

        def linked(files):
            return Q.linked_tests(self.repo, self.commit(files), ["REQ-001/AC-002"], self.entry, {"routes": [{"file": SOURCE}]}, pats)
        files, kept = linked({"backend/src/a.test.ts": UNIT_TESTS, "backend/src/a.int.test.ts": UNIT_TESTS, "client/src/a.test.ts": UNIT_TESTS,
                              "backend/src/b.test.ts": UNIT_TESTS.replace("AC-002", "AC-003")})
        self.assertEqual((list(files), kept), (["backend/src/a.test.ts"], 1))
        text = files["backend/src/a.test.ts"].decode()
        self.assertIn('it("mine"', text)
        self.assertNotIn("expect(2)", text)
        self.assertIn('it("left out 7", () => {});', text)
        self.assertEqual(len(text.split("\n")), len(UNIT_TESTS.rstrip("\n").split("\n")))
        # A test to empty that has no clear end: the file ties nothing.
        self.assertEqual(linked({"backend/src/a.test.ts": UNIT_TESTS.replace("  expect(2).toBe(2);\n});", "  expect(2).toBe(2); });")}), ({}, 0))

    def test_the_prs_own_tests_cannot_choose_the_code(self):
        # The PR's test cites an AC that no merged change built. The ticket's ACs and the base's history decide.
        ticket = self.built()
        r = self.measure({NEW: NEW_TEST.replace("AC-002", "AC-009")}, {"unit": {key(11): "Killed"}, "new": {key(11): "Killed"}, "existing": {key(11): "Killed"}}, ticket=ticket)
        self.assertEqual((r["changes"], r["acs_without_change"]), ([self.base], ["REQ-001/AC-009"]))

    def test_a_file_the_tool_cannot_read_is_left_out(self):
        def box(bad):
            return mock.Mock(discover=lambda patterns: None if any(p.startswith(bad) for p in patterns) else [tuple(patterns)])
        ranges = {SOURCE: [(1, 2)], HELPERS: [(3, 4)]}
        self.assertEqual(Q.discover_each(box(("none",)), ranges), ([(f"{HELPERS}:3-4", f"{SOURCE}:1-2")], []))
        self.assertEqual(Q.discover_each(box((SOURCE,)), ranges), ([(f"{HELPERS}:3-4",)], [SOURCE]))
        self.assertEqual(Q.discover_each(box((SOURCE, HELPERS)), ranges), (None, []))
        self.assertEqual(Q.discover_each(box((SOURCE,)), {SOURCE: [(1, 2)]}), (None, []))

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
        existing = {k: "Killed" for k in chosen[1:]}
        r = self.measure({NEW: NEW_TEST}, {"new": {**existing, chosen[0]: "Killed"}, "existing": existing}, made=made)
        self.assertEqual(counts(r), [0, 49, 0, 0, 80, 50])
        text = render(r)
        self.assertIn("30 left out by the cap of 50, and 1 chosen but couldn't run.", text)

    def test_files_with_a_failing_test_are_left_out(self):
        r = self.measure({NEW: NEW_TEST, FILE: TESTS.replace("toHaveLength(2)", "toHaveLength(3)")},
                         {"new": {key(4): "Killed"}, "existing": {key(4): "Killed"}}, passed={NEW: True, FILE: False, "tests/api/not-mine.ts": True})
        self.assertEqual((r["status"], r["files_left_out"]), ("measured", 1))

    def test_every_reason_it_is_not_measured(self):
        test, ok = {NEW: NEW_TEST}, {"new": {key(4): "Survived"}, "existing": {key(4): "Survived"}}
        cases = [("no_tests", {"tests/api/support/x.ts": "1;\n"}, ok, {}), ("no_operation", test, ok, {"graph": {"routes": [], "functions": []}}),
                 ("no_operation", {NEW: NEW_TEST.replace(", IF-001@2.1.0#addMeal", "")}, ok, {"ticket": scope.NO_TICKET}),
                 ("build_failed", test, ok, {"build": False}), ("no_green_tests", test, ok, {"passed": {}}),
                 ("unfinished", test, {**ok, "new": None}, {"made": [key(4)]}), ("unfinished", test, {**ok, "existing": None}, {}),
                 ("no_mutants", test, ok, {"made": []}), ("no_mutants", test, {"new": {}, "existing": {}}, {"made": [key(4)]})]
        self.assertEqual({c[0] for c in cases}, set(Q.REASONS))
        for reason, files, runs, kw in cases:
            with self.subTest(reason=reason):
                r = self.measure(files, runs, **kw)
                self.assertEqual((r["status"], r["reason"]), ("not_measured", reason))
                self.assertIn(Q.REASONS[reason], render(r))
                self.git("reset", "-q", "--hard", self.base)

    def test_a_failed_listing_stops_the_report(self):
        with mock.patch.object(Q.scope, "assign", side_effect=AssertionError):
            r = self.measure({NEW: NEW_TEST}, {"new": None, "existing": None}, made=False)
        self.assertEqual((r["reason"], self.order), ("unfinished", ["build", "discover", "close"]))


SHA, STAFF = "a" * 40, "b" * 40


def render(r, run_url=""):
    return Q.render(r, "12", SHA, STAFF, run_url)


def outcomes(*n):
    return dict(zip(Q.COUNTS, n))


class Render(unittest.TestCase):
    RESULT = {"version": 4, "changes": [], "acs_without_change": [], "unreadable": [], "unit": {"tests": 0, "failed": 0, "untied": 0},
              "status": "measured", "reason": None, "source": "ticket", "why": None, "operations": ["addMeal"],
              "not_found": ["lost"], "unknown": ["nope"], "not_cited": ["listMeals"], "setup": ["login"],
              "groups": {"handlers": outcomes(1, 1, 1, 1, 9, 4), "own": outcomes(1, 0, 0, 0, 1, 1), "shared": outcomes(0, 0, 2, 0, 3, 3),
                         "changed": outcomes(0, 0, 0, 0, 0, 0)},
              "missed": [{"file": SOURCE, "line": 5, "mutator": "StringLiteral", "replacement": "[x](http://evil) | @you", "group": "own", "caught_by_existing": True}],
              "functions": [{"name": "Store.#sum", "file": HELPERS, "line": 3, "group": "shared", "routes": 7}],
              "left_out": [{"name": "sendError", "file": HELPERS, "line": 9, "reason": "plumbing"}],
              "unresolved": [{"file": SOURCE, "line": 20}], "files_left_out": 1, "seconds": {"unit": 0, "existing": 125, "new": 59},
              "timeouts": {"unit": 0, "existing": 0, "new": 0}}

    def test_the_comment(self):
        text = render(self.RESULT, "https://github.com/o/r/actions/runs/1")
        self.assertTrue(text.startswith(Q.MARKER))
        for part in ("handlers and own functions | 3 of 4 (75%) |", "shared functions too | 3 of 6 (50%) |", "| Handlers | 1 | 1 | 1 | 1 | 4 | 9 |",
                     "| Shared functions | 0 | 0 | 2 | 0 | 2 | 3 |", "5 left out by the cap of 50, and 1 chosen but couldn't run.", "blocks nothing",
                     "from the ticket's line: `addMeal`.", "No single route handler found: `lost`", "not a known operation; skipped: `nope`",
                     "cited by no new or changed test: `listMeals`", "counted as setup and not broken: `login`", f"`{SOURCE}:5` | Own functions",
                     f"| `Store.#sum` | `{HELPERS}:3` | Shared functions | 7 |", f"| `sendError` | `{HELPERS}:9` | listed as plumbing |",
                     "at most 3 steps", f"couldn't resolve: `{SOURCE}:20`", "1 test file(s) left out", "2 min 5 s for the existing tests and 0 min 59 s for this PR's, of 40 minutes for all runs.", "PR 12 · head aaaaaaa · script staff@bbbbbbb · [run]("):
            self.assertIn(part, text)
        self.assertNotIn("[x](http", text)
        self.assertNotIn("@you", text)

    def test_timeouts_show_when_there_are_any(self):
        self.assertNotIn("Timed out", render(self.RESULT))
        self.assertIn("**Timed out:** 3 of the broken versions with the existing tests and 0 with this PR's.",
                      render({**self.RESULT, "timeouts": {"unit": 0, "existing": 3, "new": 0}}))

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
                  bad(source="citations"), bad(source="citations", why=["missing"]), bad(files_left_out=True), bad(seconds={"new": 1}), bad(seconds={"unit": 0, "new": 1, "existing": "1"}), bad(unit={}),
                  bad(unit={"tests": -1, "failed": 0, "untied": 0}),
                  *(bad(**{k: v}) for k in ("operations", "not_found", "unknown", "not_cited", "setup") for v in (["a b"], "x", ["a"] * 51, [1], ["a\n"])),
                  bad(changes=["c" * 40]), bad(source="changes"), bad(source="changes", changes=["main"]), bad(source="changes", changes=["c" * 40], why="missing"), bad(acs_without_change=["REQ-001/AC-001"]),
                  bad(unreadable=[SOURCE]), bad(source="changes", changes=["c" * 40], unreadable=["a`b"]),
                  bad(source="changes", changes=["c" * 40], acs_without_change=["AC-001"]), bad(groups={}), bad(groups={**groups, "own": outcomes(1, 0, 0, 0, 1)}), bad(groups={**groups, "own": outcomes(-1, 0, 0, 0, 1, 1)}),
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
        head = self.commit({FILE: TESTS.replace("(not 10)", "(not 11)")})          # a comment only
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
