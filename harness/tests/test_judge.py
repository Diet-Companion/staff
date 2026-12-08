"""LLM judge (judge.py, S-GEN-042): items, output checks, and agreement with the operator's labels."""
import json
import os
import tempfile
import unittest

from helpers import STAFF, run_cli
from common import HarnessError
from judge import agreement, build_item, kappa, load_labels, load_rubric, judge_result, render_summary
from prepare_agent import build_prompt

RUBRIC = os.path.join(STAFF, "plugins", "staff-meta", "skills", "rubric-dev-maintainability", "SKILL.md")
AGENT = os.path.join(STAFF, "plugins", "staff-meta", "agents", "judge.md")
SCHEMA_PATH = os.path.join(STAFF, "plugins", "staff-meta", "schemas", "judge-output.schema.json")
with open(SCHEMA_PATH, encoding="utf-8") as _fh:
    SCHEMA = json.load(_fh)
SHA = "a" * 40
SCALE = ("hold", "merge")
SCALE3 = ("poor", "acceptable", "good")

DIFF = (
    "diff --git a/backend/src/dish.ts b/backend/src/dish.ts\n"
    "index 1111111..2222222 100644\n--- a/backend/src/dish.ts\n+++ b/backend/src/dish.ts\n"
    "@@ -1,3 +1,4 @@\n line\n-old\n+new\n+added\n"
    "diff --git a/package-lock.json b/package-lock.json\n"
    "index 3333333..4444444 100644\n--- a/package-lock.json\n+++ b/package-lock.json\n"
    "@@ -1 +1 @@\n-\"a\"\n+\"b\"\n"
    "diff --git a/client/icon.png b/client/icon.png\nnew file mode 100644\nindex 0000000..5555555\n"
    "Binary files /dev/null and b/client/icon.png differ\n"
)


def envelope(out, cost=0.1, **kw):
    env = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": cost, "num_turns": 3,
           "structured_output": out}
    env.update(kw)
    return env


def good_out(criteria, level="merge"):
    return {"criteria": [{"id": c, "level": level} for c in criteria], "reason": "Clean change."}


class RubricTest(unittest.TestCase):
    def test_the_maintainability_rubric_loads(self):
        name, version, criteria, scale = load_rubric(RUBRIC)
        self.assertEqual(name, "rubric-dev-maintainability")
        self.assertRegex(version, r"^[0-9a-f]{12}$")
        self.assertEqual(criteria, ["M1", "M2", "M3", "M4", "M5", "M6"])
        self.assertEqual(scale, SCALE)

    def test_the_version_follows_the_text(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "SKILL.md")
            text = open(RUBRIC, encoding="utf-8").read()
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text + "\nOne more line.\n")
            self.assertNotEqual(load_rubric(path)[1], load_rubric(RUBRIC)[1])

    def test_a_rubric_needs_distinct_criteria(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "SKILL.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("---\nname: rubric-x\ncriteria: [M1, M1]\nlevels: [hold, merge]\n---\nbody\n")
            with self.assertRaises(HarnessError) as ctx:
                load_rubric(path)
            self.assertEqual(ctx.exception.reason, "agent_invalid")

    def test_a_rubric_must_declare_its_levels(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "SKILL.md")
            for levels in ("", "levels: [merge]\n", "levels: [hold, hold]\n", "levels: [Hold, merge]\n"):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(f"---\nname: rubric-x\ncriteria: [M1]\n{levels}---\nbody\n")
                with self.assertRaises(HarnessError, msg=levels):
                    load_rubric(path)

    def test_the_judge_prompt_preloads_the_rubric_and_contract(self):
        prompt, tools = build_prompt(AGENT, os.path.join(STAFF, "plugins"),
                                     ["staff-meta:rubric-dev-maintainability"], "judge")
        self.assertEqual(tools, ["Read"])
        self.assertIn("# Preloaded skill `staff-meta:rubric-dev-maintainability`", prompt)
        self.assertIn("**M6 Test maintainability.**", prompt)
        self.assertIn("# Harness contract (staff harness, judge run)", prompt)


class ItemTest(unittest.TestCase):
    def test_lockfiles_and_binaries_are_left_out(self):
        meta, diff = build_item(DIFF, "# AGENTS.md\n", "o/r", 7, SHA)
        self.assertEqual([f["path"] for f in meta["files"]], ["backend/src/dish.ts"])
        self.assertEqual(meta["files"][0], {"path": "backend/src/dish.ts", "added": 2, "deleted": 1})
        self.assertEqual(meta["changed_lines"], 3)
        self.assertNotIn("package-lock", diff)
        self.assertNotIn("Binary files", diff)

    def test_an_item_with_nothing_to_judge_is_refused(self):
        only_lock = DIFF[DIFF.index("diff --git a/package-lock.json"):]
        with self.assertRaises(HarnessError) as ctx:
            build_item(only_lock, "", "o/r", 7, SHA)
        self.assertEqual(ctx.exception.reason, "input_invalid")

    def test_an_item_too_large_to_read_whole_is_refused(self):
        with self.assertRaises(HarnessError) as ctx:
            build_item(DIFF, "x" * 200_001, "o/r", 7, SHA)
        self.assertEqual(ctx.exception.reason, "input_too_large")

    def test_the_cli_writes_the_item_directory(self):
        with tempfile.TemporaryDirectory() as d:
            diff, agents, out = (os.path.join(d, n) for n in ("pr.diff", "AGENTS.md", "item"))
            open(diff, "w").write(DIFF)
            open(agents, "w").write("# AGENTS.md\n")
            p = run_cli("judge.py", "item", "--diff", diff, "--agents-md", agents, "--repo", "o/r", "--pr", "7",
                        "--base-sha", SHA, "--out", out)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(sorted(os.listdir(out)), ["AGENTS.md", "diff.patch", "item.json"])
            self.assertEqual(json.load(open(os.path.join(out, "item.json")))["pr"], 7)

    def test_the_cli_refuses_a_bad_pr_number(self):
        with tempfile.TemporaryDirectory() as d:
            p = run_cli("judge.py", "item", "--diff", "x", "--agents-md", "x", "--repo", "o/r", "--pr", "7; rm",
                        "--base-sha", SHA, "--out", d)
            self.assertEqual(p.returncode, 2)
            self.assertIn("input_invalid", p.stderr)


class ValidateTest(unittest.TestCase):
    RUB = ("rubric-dev-maintainability", "abc123abc123", ["M1", "M2", "M3"], SCALE)
    PROV = {"model": "m", "staff_sha": SHA}

    def result(self, env):
        return judge_result(env, SCHEMA, self.RUB, {"pr": 7}, 1, 0.2, self.PROV)

    def test_one_hold_criterion_holds_the_change(self):
        out = {"criteria": [{"id": "M1", "level": "merge"}, {"id": "M2", "level": "hold"},
                            {"id": "M3", "level": "merge"}], "reason": "M2: a copied mapping in dish.ts."}
        r = self.result(envelope(out))
        self.assertTrue(r["ok"])
        self.assertEqual(r["level"], "hold")
        self.assertEqual(r["criteria"], {"M1": "merge", "M2": "hold", "M3": "merge"})
        self.assertEqual(r["rubric"], {"name": "rubric-dev-maintainability", "version": "abc123abc123"})
        self.assertEqual(self.result(envelope(good_out(["M1", "M2", "M3"])))["level"], "merge")

    def test_the_lowest_level_wins_on_a_longer_scale(self):
        rub = ("rubric-x", "abc123abc123", ["M1", "M2"], SCALE3)
        out = {"criteria": [{"id": "M1", "level": "good"}, {"id": "M2", "level": "acceptable"}], "reason": "r"}
        r = judge_result(envelope(out), SCHEMA, rub, {"pr": 7}, 1, 0.2, self.PROV)
        self.assertEqual(r["level"], "acceptable")

    def test_every_criterion_must_be_scored_once(self):
        out = {"criteria": [{"id": "M1", "level": "merge"}, {"id": "M1", "level": "hold"},
                            {"id": "M3", "level": "merge"}], "reason": "r"}
        r = self.result(envelope(out))
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "schema_invalid")

    def test_a_level_outside_the_rubric_scale_fails(self):
        for bad in ("good", "Merge", "x" * 17):
            out = good_out(["M1", "M2", "M3"])
            out["criteria"][0]["level"] = bad
            self.assertEqual(self.result(envelope(out))["reason"], "schema_invalid", bad)

    def test_a_run_over_its_cap_fails(self):
        r = self.result(envelope(good_out(["M1", "M2", "M3"]), cost=0.5))
        self.assertEqual(r["reason"], "cost_cap")
        self.assertNotIn("level", r)

    def test_a_missing_envelope_still_writes_a_result(self):
        r = self.result(None)
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "envelope_invalid")
        self.assertEqual(r["item"], 7)


def labels_file(d, labels, version=None, name="rubric-dev-maintainability"):
    path = os.path.join(d, "labels.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"rubric": name, "rubric_version": version or load_rubric(RUBRIC)[1], "labeller": "operator",
                   "labels": labels}, fh)
    return path


def res(item, level, run=1, ok=True, reason=None):
    r = {"item": item, "run": run, "ok": ok, "reason": reason, "cost_usd": 0.1}
    if ok:
        r.update(level=level, criteria={"M1": level}, reason_text="x")
    return r


class AgreeTest(unittest.TestCase):
    def test_labels_must_match_the_rubric_version(self):
        rubric = load_rubric(RUBRIC)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(HarnessError) as ctx:
                load_labels(labels_file(d, {"7": "merge"}, version="0" * 12), rubric)
            self.assertEqual(ctx.exception.reason, "input_invalid")
            self.assertEqual(load_labels(labels_file(d, {"7": "merge"}), rubric), {7: "merge"})

    def test_labels_take_only_the_rubric_levels(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("fine", "good"):
                with self.assertRaises(HarnessError):
                    load_labels(labels_file(d, {"7": bad}), load_rubric(RUBRIC))

    def test_exact_agreement_kappa_and_the_bar(self):
        labels = {n: ("hold" if n <= 10 else "merge") for n in range(1, 31)}
        # 9 of 10 holds and 15 of 20 merges agree: 24/30 = 80%.
        results = ([res(n, "hold") for n in range(1, 10)] + [res(10, "merge")]
                   + [res(n, "merge") for n in range(11, 26)] + [res(n, "hold") for n in range(26, 31)])
        agg, _ = agreement(labels, results, 1, SCALE)
        self.assertEqual(agg["agreement"], 0.8)
        self.assertTrue(agg["labels_cover_scale"])
        self.assertGreaterEqual(agg["kappa"], 0.40)
        self.assertTrue(agg["passed"])
        self.assertEqual(agg["confusion"]["hold"], {"hold": 9, "merge": 1})
        results[0] = res(1, "merge")
        self.assertFalse(agreement(labels, results, 1, SCALE)[0]["passed"])

    def test_agreement_by_chance_fails_on_kappa(self):
        # 26 merge and 4 hold labels (each level >= min_per_level 4 here); a judge that always says merge
        # agrees 87% of the time and has kappa 0.
        labels = {n: ("hold" if n <= 4 else "merge") for n in range(1, 31)}
        agg, _ = agreement(labels, [res(n, "merge") for n in range(1, 31)], 1, SCALE, min_per_level=4)
        self.assertEqual(agg["agreement"], round(26 / 30, 3))
        self.assertEqual(agg["kappa"], 0.0)
        self.assertFalse(agg["passed"])

    def test_labels_missing_a_level_withhold_every_label_figure(self):
        labels = {n: "merge" for n in range(1, 31)}
        agg, detail = agreement(labels, [res(n, "hold") for n in range(1, 31)], 2, SCALE)
        self.assertFalse(agg["labels_cover_scale"])
        self.assertFalse(agg["passed"])
        for key in ("agreement", "kappa", "weighted_kappa", "confusion", "human_levels"):
            self.assertIsNone(agg[key], key)
        self.assertEqual(agg["judge_levels"], {"hold": 30, "merge": 0})
        text = render_summary(agg, "rubric-dev-maintainability", "abc", SCALE)
        self.assertIn("NOT CALIBRATED", text)
        self.assertNotIn("merge 30", text)
        self.assertNotIn("Human", text)
        self.assertEqual(detail[0]["human"], "merge")      # the operator's own audit file keeps them

    def test_a_failed_or_missing_cell_counts_as_a_disagreement(self):
        labels = {1: "merge", 2: "hold", 3: "merge"}
        results = [res(1, "merge"), res(2, None, ok=False, reason="cost_cap")]
        agg, _ = agreement(labels, results, 1, SCALE, min_items=1, min_per_level=1)
        self.assertEqual(agg["cells"], 3)
        self.assertEqual(agg["scored_cells"], 1)
        self.assertEqual(agg["agreement"], round(1 / 3, 3))
        self.assertEqual(agg["failures"], {"cost_cap": 1, "missing": 1})

    def test_too_few_items_never_pass(self):
        labels = {1: "merge", 2: "hold"}
        agg, _ = agreement(labels, [res(1, "merge"), res(2, "hold")], 1, SCALE, min_per_level=1)
        self.assertEqual(agg["agreement"], 1.0)
        self.assertEqual(agg["kappa"], 1.0)
        self.assertFalse(agg["passed"])

    def test_runs_pool_and_self_consistency(self):
        labels = {1: "merge", 2: "hold"}
        results = [res(1, "merge", 1), res(1, "merge", 2), res(2, "hold", 1), res(2, "merge", 2)]
        agg, detail = agreement(labels, results, 2, SCALE, min_items=1, min_per_level=1)
        self.assertEqual(agg["cells"], 4)
        self.assertEqual(agg["agreement"], 0.75)
        self.assertEqual(agg["self_consistency"], 0.5)
        self.assertEqual(detail[1]["judge"], ["hold", "merge"])

    def test_kappa(self):
        self.assertEqual(kappa([("merge", "merge"), ("hold", "hold")], SCALE), 1.0)
        self.assertEqual(kappa([("merge", "hold"), ("hold", "merge")], SCALE), -1.0)
        self.assertIsNone(kappa([], SCALE))
        self.assertIsNone(kappa([("merge", "merge")] * 3, SCALE))     # one level only: chance agreement is total
        near = [("good", "acceptable"), ("acceptable", "acceptable"), ("poor", "poor"), ("good", "good")]
        far = [("good", "poor"), ("acceptable", "acceptable"), ("poor", "poor"), ("good", "good")]
        self.assertGreater(kappa(near, SCALE3, weighted=True), kappa(far, SCALE3, weighted=True))

    def test_the_summary_holds_totals_only(self):
        labels = {101: "merge", 102: "hold"}
        results = [res(101, "merge"), res(102, "merge")]
        agg, _ = agreement(labels, results, 1, SCALE, min_per_level=1)
        text = render_summary(agg, "rubric-dev-maintainability", "abc", SCALE)
        self.assertIn("FAIL", text)
        self.assertIn("50.0%", text)
        self.assertNotIn("101", text)
        self.assertNotIn("102", text)
        for lv in SCALE:
            self.assertIn(f"| {lv} |", text)

    def test_the_cli_writes_aggregate_detail_and_summary(self):
        version = load_rubric(RUBRIC)[1]
        rubric = {"name": "rubric-dev-maintainability", "version": version}
        with tempfile.TemporaryDirectory() as d:
            rdir = os.path.join(d, "results")
            os.makedirs(os.path.join(rdir, "judge-7-1"))
            os.makedirs(os.path.join(rdir, "judge-8-1"))
            json.dump(dict(res(7, "merge"), rubric=rubric), open(os.path.join(rdir, "judge-7-1", "result.json"), "w"))
            json.dump(dict(res(8, "hold"), rubric=rubric), open(os.path.join(rdir, "judge-8-1", "result.json"), "w"))
            out, summary, detail = (os.path.join(d, n) for n in ("agg.json", "summary.md", "detail.json"))
            p = run_cli("judge.py", "agree", "--results", rdir,
                        "--labels", labels_file(d, {"7": "merge", "8": "hold"}),
                        "--rubric", RUBRIC, "--min-items", "1", "--min-per-level", "1", "--out", out,
                        "--summary", summary, "--detail", detail)
            self.assertEqual(p.returncode, 0, p.stderr)
            agg = json.load(open(out))
            self.assertTrue(agg["passed"])
            self.assertEqual(agg["rubric"], rubric)
            self.assertEqual(json.load(open(detail))[0]["human"], "merge")

    def test_a_result_for_another_rubric_version_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            rdir = os.path.join(d, "results")
            os.makedirs(rdir)
            r = dict(res(7, "merge"), rubric={"name": "rubric-dev-maintainability", "version": "0" * 12})
            json.dump(r, open(os.path.join(rdir, "r.json"), "w"))
            p = run_cli("judge.py", "agree", "--results", rdir, "--labels", labels_file(d, {"7": "merge"}),
                        "--rubric", RUBRIC, "--out", os.path.join(d, "a.json"),
                        "--summary", os.path.join(d, "s.md"))
            self.assertEqual(p.returncode, 2)
            self.assertIn("input_invalid", p.stderr)


if __name__ == "__main__":
    unittest.main()
