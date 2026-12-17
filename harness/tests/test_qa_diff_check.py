"""The QA diff check for test-generator PRs (S-QA-040), on temporary git repos with the real
diet-companion test map and code map."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import FIXTURES, STAFF, run_cli

from code_map import load_code_map
from common import HarnessError
from contract import load_operators
from qa_diff_check import FLAG_ID_RE, MARKER, mask, run_check, summary
from test_map import load_test_map

CODE_PATH = os.path.join(FIXTURES, "developer", "code-map-diet-companion.yml")
TEST_PATH = os.path.join(FIXTURES, "qa", "tests.yml")
OPS_PATH = os.path.join(FIXTURES, "operators.yml")
CODE_MAP = load_code_map(CODE_PATH, os.path.join(STAFF, "plugins", "staff-engineering", "schemas", "code-map.schema.json"))
TEST_MAP = load_test_map(TEST_PATH, os.path.join(STAFF, "plugins", "staff-qa", "schemas", "test-map.schema.json"))
OPERATORS = load_operators(OPS_PATH)
GIT = ["git", "-c", "user.email=t@e", "-c", "user.name=t", "-c", "commit.gpgsign=false"]

TRUTH = {
    "reqs": {"REQ-001": {"id": "REQ-001", "status": "ready", "acceptance_criteria": [
                 {"id": "REQ-001/AC-001"}, {"id": "REQ-001/AC-002"}, {"id": "REQ-001/AC-003", "status": "retired"}]},
             "REQ-002": {"id": "REQ-002", "status": "draft", "acceptance_criteria": [{"id": "REQ-002/AC-001"}]}},
    "rules": {"R-001": {"id": "R-001", "status": "active"}},
    "arch": {"IF-001": {"id": "IF-001", "versions": [{"version": "1.0.0", "status": "retired"},
                                                     {"version": "2.0.0", "status": "deprecated"},
                                                     {"version": "2.1.0", "status": "approved"},
                                                     {"version": "0.1.0", "status": "replaced", "replacement": "IF-001@0.2.0"},
                                                     {"version": "0.2.0", "status": "replaced", "replacement": "IF-001@2.1.0"},
                                                     {"version": "0.3.0", "status": "replaced", "replacement": "IF-001@1.0.0"}]}},
}
FILE = "tests/api/meals.api.test.ts"
SUPPORT = "tests/api/support/api.ts"
TESTS = """import { describe, expect, it } from "vitest";
import { startApi } from "./support/api.js";

const LIMIT = 95;

describe("meals", () => {
  // cites: REQ-001/AC-001, IF-001@2.1.0#addMeal
  it("adds a meal", async () => {
    const res = await (await startApi()).request("POST", "/meals");
    expect(res.statusCode).toBe(201);
    expect(res.json()).toEqual({
      id: 1,
      kcal: 100, // (not 10)
    });
    expect(res.json().limit).toBe(LIMIT);
  });

  // characterization
  it("lists meals", async () => {
    const list = await (await startApi()).request("GET", "/meals");
    expect(list.json()).toHaveLength(2);
    expect(list.json()[0].name).toBeDefined();
  });

  // cites: REQ-001/AC-003
  it("covers a retired AC", async () => {
    expect(1).toBe(1);
  });

  // cites: IF-001@2.0.0#oldMeal
  it("covers a deprecated version", async () => {
    expect(2).toBe(2);
  });
});
"""
BASE = {FILE: TESTS, SUPPORT: "export const KCAL = 100;\nexport const startApi = async () => api;\n",
        "backend/src/meals.ts": "export const a = 1;\n", "README.md": "# x\n"}
NEW = """import { expect, it } from "vitest";

// cites: REQ-001/AC-002, R-001
it("rejects an empty meal", async () => {
  expect(400).toBe(400);
});
"""


# A helper below the last test, with two assertions, and a test added above it.
HELPER = """
function expectMeal(m) {
  expect(m.kcal).toBe(100);
  expect(m.name).toBe("x");
}
"""
ADDED = """
// cites: R-001
it("is new", async () => {
  expect(400).toBe(400);
});
"""


class QaDiffCase(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        self.base = self.commit(BASE)

    def git(self, *args):
        return subprocess.run([*GIT, "-C", self.repo, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, moves=None):
        for old, new in (moves or {}).items():
            os.makedirs(os.path.dirname(os.path.join(self.repo, new)), exist_ok=True)
            os.rename(os.path.join(self.repo, old), os.path.join(self.repo, new))
        for rel, text in files.items():
            path = os.path.join(self.repo, rel)
            if text is None:
                os.remove(path)
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "change", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def check(self, files=None, moves=None, comments=(), base_ref="main"):
        head = self.commit(files or {}, moves)
        return run_check(self.repo, self.base, head, TEST_MAP, CODE_MAP, TRUTH, OPERATORS, list(comments), base_ref=base_ref)

    def edited(self, *pairs, **kw):
        """The check on the test file with each (old, new) replaced."""
        text = TESTS
        for old, new in pairs:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        return self.check({FILE: text}, **kw)

    def codes(self, result):
        self.assertEqual(result["passed"], not result["blocked"] and not result["flags"])
        return sorted({f["check"] for f in result["flags"]}), sorted({b["check"] for b in result["blocked"]})

    def assertClean(self, result):
        self.assertEqual(result, {"passed": True, "blocked": [], "flags": []})


class AddedTests(QaDiffCase):
    def test_a_new_file_with_cited_tests_passes(self):
        self.assertClean(self.check({"tests/api/empty.api.test.ts": NEW}))

    def test_a_test_added_to_an_existing_file_passes(self):
        self.assertClean(self.edited(("  // characterization\n", '  // cites: R-001\n  it("new", () => {\n    expect(3).toBe(3);\n  });\n\n  // characterization\n')))

    def test_an_uncited_new_test_is_blocked_in_every_form(self):
        for form in ('it("x", () => {', 'it.only("x", () => {', 'test.concurrent("x", () => {', 'it(\n  "x", () => {',
                     'it.each([\n  [1],\n])("x %s", () => {', 'it.skip("x", () => {', 'it.fails("x", () => {'):
            with self.subTest(form=form):
                result = self.check({"tests/api/new.api.test.ts": f"\n\n\n\n{form}\n  expect(1).toBe(1);\n}});\n"})
                self.assertIn("conventions.cites_missing", self.codes(result)[1])

    def test_a_citation_that_is_not_live_is_blocked(self):
        for cid in ("REQ-002/AC-001", "REQ-001/AC-003", "REQ-001/AC-099", "R-009", "IF-001@1.0.0#x", "IF-001@0.3.0#x", "nonsense"):
            with self.subTest(cid=cid):
                result = self.check({"tests/api/new.api.test.ts": NEW.replace("R-001", cid)})
                self.assertEqual(self.codes(result), ([], ["conventions.cite_not_ready"]))

    def test_a_replaced_version_may_be_cited(self):
        self.assertClean(self.check({"tests/api/new.api.test.ts": NEW.replace("R-001", "IF-001@0.1.0#x")}))

    def test_a_deprecated_version_may_be_cited(self):
        self.assertClean(self.check({"tests/api/new.api.test.ts": NEW.replace("R-001", "IF-001@2.0.0#x")}))


class Assertions(QaDiffCase):
    def test_formatting_comments_and_new_assertions_pass(self):
        self.assertClean(self.edited(("{\n      id: 1,\n      kcal: 100, // (not 10)\n    }", "{ id: 1,\n kcal: 100, }"),
                                     ("    expect(res.statusCode)", "    // status\n    expect(res.headers).toBeDefined();\n    expect(res.statusCode)")))

    def test_a_removed_assertion_is_flagged(self):
        for new in ("", "    // expect(res.statusCode).toBe(201);\n", "    /* expect(res.statusCode).toBe(201); */\n",
                    '    const s = "expect(res.statusCode).toBe(201);";\n', "    expect(1).toBe(201);\n",
                    "    const r = /`/; // expect(res.statusCode).toBe(201);\n"):
            with self.subTest(new=new):
                self.assertEqual(self.codes(self.edited(("    expect(res.statusCode).toBe(201);\n", new))), (["assertion.line_removed"], []))

    def test_a_negated_assertion_is_flagged(self):
        self.assertEqual(self.codes(self.edited(("toBe(201)", "not.toBe(201)")))[0], ["assertion.line_removed"])

    def test_a_weaker_matcher_is_flagged_and_a_stronger_one_is_not(self):
        self.assertIn("assertion.matcher_weaker", self.codes(self.edited(("toEqual({", "toMatchObject({")))[0])
        self.assertClean(self.edited(("toEqual({", "toStrictEqual({")))

    def test_a_changed_cited_value_is_flagged(self):
        self.assertEqual(self.codes(self.edited(("toBe(201)", "toBe(200)")))[0], ["cited_value.changed"])

    def test_a_changed_value_inside_a_multi_line_assertion_is_flagged(self):
        self.assertEqual(self.codes(self.edited(("kcal: 100", "kcal: 90")))[0], ["cited_value.changed"])

    def test_a_changed_constant_an_assertion_uses_is_flagged(self):
        self.assertEqual(self.codes(self.edited(("LIMIT = 95", "LIMIT = 96")))[0], ["cited_value.not_isolated"])
        self.assertEqual(self.codes(self.edited(("LIMIT = 95", "LIMIT =\n  96")))[0], ["cited_value.not_isolated"])

    def test_a_changed_assertion_in_an_uncited_test_is_flagged(self):
        self.assertEqual(self.codes(self.edited(("toHaveLength(2)", "toHaveLength(3)")))[0], ["assertion.uncited_changed"])

    def test_a_test_added_above_a_helper_is_not_a_removal(self):
        for cites in ("  // cites: IF-001@2.0.0#oldMeal\n", "  // characterization\n"):
            with self.subTest(cites=cites):
                self.setUp()
                tests = TESTS.replace("  // cites: IF-001@2.0.0#oldMeal\n", cites)
                self.base = self.commit({FILE: tests + HELPER})
                self.assertClean(self.check({FILE: tests + ADDED + HELPER}))

    def test_a_real_loss_is_flagged_when_a_test_is_added_above_a_helper(self):
        own, name = "    expect(2).toBe(2);\n", '  expect(m.name).toBe("x");\n'
        with_name = ADDED.replace("  expect(400).toBe(400);\n", name)
        multi = HELPER.replace("expect(m.kcal).toBe(100);", "expect(m).toEqual({\n    kcal: 100,\n  });")
        cases = {
            "the test loses its assertion": (HELPER, TESTS.replace(own, "") + ADDED + HELPER, "assertion.line_removed"),
            "its assertion moves to the new test":
                (HELPER, TESTS.replace(own, "") + ADDED.replace("  expect(400).toBe(400);\n", own) + HELPER, "assertion.line_removed"),
            "a new test splits the test":
                (HELPER, TESTS.replace(own, '  });\n\n  // cites: R-001\n  it("is new", async () => {\n' + own) + HELPER, "assertion.line_removed"),
            "the helper loses an assertion": (HELPER, TESTS + ADDED + HELPER.replace(name, ""), "assertion.line_removed"),
            "the new test holds the line the helper loses": (HELPER, TESTS + with_name + HELPER.replace(name, ""), "assertion.line_removed"),
            "a value inside the helper's assertion changes":
                (multi, TESTS + ADDED + multi.replace("kcal: 100", "kcal: 90"), "assertion.line_removed"),
        }
        for case, (helper, head, code) in cases.items():
            with self.subTest(case):
                self.setUp()
                self.base = self.commit({FILE: TESTS + helper})
                self.assertIn(code, self.codes(self.check({FILE: head}))[0])

    def test_a_bracket_in_a_string_does_not_close_a_test(self):
        text = TESTS.replace("    expect(2).toBe(2);\n", "    const s = `\n  });\n`;\n    expect(s).toBe(2);\n")
        self.base = self.commit({FILE: text + HELPER})
        self.assertClean(self.check({FILE: text + ADDED + HELPER}))
        moved = text.replace("    expect(s).toBe(2);\n  });\n", '  });\n\n  // cites: R-001\n  it("is new", async () => {\n    expect(s).toBe(2);\n  });\n')
        self.assertIn("assertion.line_removed", self.codes(self.check({FILE: moved + HELPER}))[0])

    def test_a_second_identical_removal_needs_its_own_sign_off(self):
        twice = TESTS.replace("    expect(1).toBe(1);\n", "    expect(1).toBe(1);\n" * 3)
        self.base = self.commit({FILE: twice})
        one = self.check({FILE: twice.replace("    expect(1).toBe(1);\n" * 3, "    expect(1).toBe(1);\n" * 2)})
        two = self.check({FILE: TESTS})
        self.assertEqual((len(one["flags"]), len(two["flags"])), (1, 2))

    def test_without_test_ids_the_file_is_compared_as_one_block(self):
        table = '// cites: R-001\nit.each([[1], [2]])("n %s", (n) => {\n  expect(n).toBe(1);\n  expect(n).toBeDefined();\n});\n'
        self.base = self.commit({"tests/api/table.api.test.ts": table})
        result = self.check({"tests/api/table.api.test.ts": table.replace("  expect(n).toBe(1);\n", "")})
        self.assertEqual(self.codes(result)[0], ["assertion.line_removed", "assertion.net_decrease"])


class RemovedAndMarkedTests(QaDiffCase):
    def test_a_removed_or_renamed_test_is_flagged(self):
        self.assertIn("assertion.test_removed", self.codes(self.edited(('"adds a meal"', '"adds one meal"')))[0])
        self.assertIn("assertion.test_removed", self.codes(self.check({FILE: None}))[0])

    def test_a_test_whose_ids_are_all_retired_may_go(self):
        self.assertClean(self.edited(('  // cites: REQ-001/AC-003\n  it("covers a retired AC", async () => {\n    expect(1).toBe(1);\n  });\n', "")))

    def test_a_deprecated_versions_test_may_not_go(self):
        result = self.edited(('  // cites: IF-001@2.0.0#oldMeal\n  it("covers a deprecated version", async () => {\n    expect(2).toBe(2);\n  });\n', ""))
        self.assertEqual(self.codes(result)[1], ["deletion.deprecated_version"])

    def test_changed_citations_are_flagged(self):
        self.assertEqual(self.codes(self.edited(("REQ-001/AC-001", "REQ-001/AC-002")))[0], ["assertion.test_removed"])

    def test_a_moved_file_is_clean(self):
        self.assertClean(self.check(moves={FILE: "tests/api/food/meals.api.test.ts"}))

    def test_a_file_the_runner_no_longer_matches_counts_as_removed(self):
        self.assertIn("assertion.test_removed", self.codes(self.check(moves={FILE: "tests/api/support/meals.ts"}))[0])

    def test_skips_are_flagged_in_every_form(self):
        for pair in (('it("adds', 'it.skip("adds'), ('it("adds', 'it.only("adds'), ('it("adds', 'it.skipIf(true)("adds'),
                     ('"adds a meal", async', '"adds a meal", { skip: true }, async'), ('describe("meals"', 'describe.skip("meals"'),
                     ("async () => {\n    const res", "async (ctx) => {\n    ctx.skip();\n    const res")):
            with self.subTest(pair=pair):
                flags, _ = self.codes(self.edited(pair))
                self.assertTrue({"assertion.test_skipped", "assertion.test_removed"} & set(flags), flags)

    def test_an_expected_failure_needs_a_citation_and_a_defect_ticket(self):
        mark = ('it("adds', 'it.fails("adds')
        self.assertEqual(self.codes(self.edited(mark)), (["assertion.xfail_added"], ["xfail.no_ticket"]))
        self.assertEqual(self.codes(self.edited(('"adds a meal", async', '"adds a meal", { fails: true }, async')))[1], ["xfail.no_ticket"])
        linked = self.edited(mark, ("#addMeal\n", "#addMeal\n  // defect: #12\n"))
        self.assertEqual(self.codes(linked), (["assertion.xfail_added"], []))
        self.assertEqual(self.codes(self.edited(('it("lists', 'it.fails("lists')))[1], ["xfail.no_ticket", "xfail.uncited"])

    def test_removing_an_expected_failure_marker_is_blocked(self):
        self.base = self.commit({FILE: TESTS.replace('it("adds', 'it.fails("adds')})
        self.assertEqual(self.codes(self.check({FILE: TESTS}))[1], ["xfail.removed_outside_x"])


class SupportAndScope(QaDiffCase):
    def test_support_files_may_grow_but_a_changed_value_is_flagged(self):
        self.assertClean(self.check({SUPPORT: BASE[SUPPORT] + "export const b = 2;\n", "tests/api/support/new.ts": "export {};\n"}))
        self.assertEqual(self.codes(self.check({SUPPORT: BASE[SUPPORT].replace("100", "90")}))[0], ["fixture.fixture_value"])
        self.assertEqual(self.codes(self.check({SUPPORT: None}))[0], ["fixture.fixture_value"])

    def test_any_other_path_is_blocked(self):
        for path in ("backend/src/meals.ts", "README.md", ".staff/tests.yml", ".github/workflows/x.yml", "tests/e2e/a.spec.ts",
                     "vitest.config.ts", "qa/quarantine.yml"):
            with self.subTest(path=path):
                result = self.check({path: "changed\n"})
                self.assertEqual(self.codes(result)[1], ["path_out_of_scope"])
                self.git("reset", "-q", "--hard", self.base)

    def test_moving_a_file_into_scope_is_blocked(self):
        result = self.check(moves={"backend/src/meals.ts": "tests/api/support/meals.ts"})
        self.assertEqual(self.codes(result)[1], ["path_out_of_scope"])

    def test_a_symlink_is_blocked(self):
        os.symlink("../../README.md", os.path.join(self.repo, "tests/api/link.api.test.ts"))
        self.assertEqual(self.codes(self.check())[1], ["path_out_of_scope"])

    def test_the_base_must_be_main(self):
        self.assertEqual(self.codes(self.check(base_ref="agent/developer/12"))[1], ["base.not_allowed"])

    def test_a_layer_the_maps_do_not_hold_fails_closed(self):
        with self.assertRaises(HarnessError):
            run_check(self.repo, self.base, self.base, TEST_MAP, CODE_MAP, TRUTH, OPERATORS, [], layer="ui")


class SignOffs(QaDiffCase):
    def comment(self, body, login="test-operator", kind="User"):
        return {"user": {"login": login, "type": kind}, "body": body}

    def test_only_an_operators_sign_off_of_the_same_element_counts(self):
        change = ("toBe(201)", "toBe(200)")
        fid = self.edited(change)["flags"][0]["id"]
        self.assertTrue(FLAG_ID_RE.fullmatch(fid))
        self.assertTrue(self.edited(change, comments=[self.comment(f"/signoff {fid}")])["passed"])
        self.assertFalse(self.edited(change, comments=[self.comment(f"/signoff {fid}", login="stranger")])["passed"])
        self.assertFalse(self.edited(change, comments=[self.comment(f"/signoff {fid}", kind="Bot")])["passed"])
        self.assertFalse(self.edited(("toBe(201)", "toBe(202)"), comments=[self.comment(f"/signoff {fid}")])["passed"])

    def test_no_sign_off_clears_a_block(self):
        result = self.edited(('it("adds', 'it.fails("adds'))
        fid = result["flags"][0]["id"]
        again = self.edited(('it("adds', 'it.fails("adds'), comments=[self.comment(f"/signoff {fid}")])
        self.assertTrue(all(f["signed_off_by"] for f in again["flags"]))
        self.assertFalse(again["passed"])

    def test_the_summary_escapes_what_the_pr_wrote(self):
        text = summary(self.check({"tests/api/new.api.test.ts": '\n\n\n\nit("[x](http://evil) | @someone", () => {});\n'}))
        self.assertTrue(text.startswith(MARKER))
        self.assertNotIn("[x](http", text)
        self.assertNotIn("@someone", text)


class Cli(QaDiffCase):
    def run_it(self, head, **over):
        truth = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, truth, True)
        for rel, fm in (("requirements/system/REQ-001.md", TRUTH["reqs"]["REQ-001"]), ("knowledge/rules/system/R-001.md", TRUTH["rules"]["R-001"])):
            os.makedirs(os.path.dirname(os.path.join(truth, rel)), exist_ok=True)
            with open(os.path.join(truth, rel), "w", encoding="utf-8") as fh:
                fh.write("---\n" + json.dumps(fm) + "\n---\n")
        comments, self.out = os.path.join(truth, "comments.json"), os.path.join(truth, "out.json")
        with open(comments, "w", encoding="utf-8") as fh:
            fh.write("[[]]")
        args = {"--repo": self.repo, "--base": self.base, "--head": head, "--base-ref": "main", "--truth": truth,
                "--test-map": TEST_PATH, "--code-map": CODE_PATH, "--operators": OPS_PATH, "--comments": comments,
                "--out": self.out, "--summary": os.path.join(truth, "summary.md"), **over}
        return run_cli("qa_diff_check.py", *[x for pair in args.items() for x in pair])

    def test_exit_codes(self):
        clean = self.run_it(self.commit({"tests/api/new.api.test.ts": NEW}))
        self.assertEqual((clean.returncode, clean.stdout.strip()), (0, "test diff check: passed, nothing flagged"), clean.stderr)
        self.assertEqual(self.run_it(self.commit({FILE: None})).returncode, 1)
        self.assertEqual(self.run_it("0" * 40).returncode, 2)
        self.assertEqual(self.run_it(self.base, **{"--test-map": "/nonexistent"}).returncode, 2)


class Mask(unittest.TestCase):
    def test_comments_strings_and_regular_expressions(self):
        code, skel = mask(['a("x // y"); // z', "b(`one", "// two`) /* c", "d */ e(/[/`]'/g, 4 / 2)"])
        self.assertEqual(code, ['a("x // y");     ', "b(`one", "// two`)     ", "     e(/[/`]'/g, 4 / 2)"])
        self.assertEqual(skel, ['a("      ");     ', "b(`   ", "      `)     ", "     e(        , 4 / 2)"])
        self.assertTrue(all(len(a) == len(b) for a, b in zip(code, skel)))


if __name__ == "__main__":
    unittest.main()
