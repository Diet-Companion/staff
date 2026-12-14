"""Spec format versions (S-GEN-036, S-GEN-022): the format list, the manifest's declaration, the set's version,
and the aggregate's refusal to compare across formats."""
import copy
import json
import os
import tempfile
import unittest

from helpers import STAFF, run_cli
from common import HarnessError
from eval_aggregate import aggregate_counts, compare, summary_counts
from eval_format import check, declared, load_formats, set_version
from test_analyst_eval import OK, TASK, output
from test_analyst_eval_v2 import v2_task
from analyst_eval import score

FORMATS = """version: 1
agents:
  analyst:
    - {version: 1, decision: "docs/decisions.md, 2026-12-12, Analyst eval build"}
    - {version: 2, decision: "docs/decisions.md, 2026-12-13, key vocabulary"}
"""


def write(d, name, text):
    path = os.path.join(d, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


class FormatListTest(unittest.TestCase):
    def test_load(self):
        d = tempfile.mkdtemp()
        self.assertEqual(sorted(load_formats(write(d, "f.yml", FORMATS))["analyst"]), [1, 2])
        self.assertEqual(load_formats(os.path.join(d, "missing.yml")), {})
        for bad in ("version: 2\nagents: {}\n", "version: 1\nagents:\n  analyst: []\n",
                    "version: 1\nagents:\n  analyst:\n    - {version: 1, decision: a}\n    - {version: 1, decision: b}\n",
                    "version: 1\nagents:\n  analyst:\n    - {version: 1}\n"):
            with self.subTest(bad), self.assertRaises(HarnessError):
                load_formats(write(d, "bad.yml", bad))

    def test_the_analyst_manifest_declares_v2_with_its_v2_skill(self):
        self.assertEqual(declared(STAFF, "analyst"), 2)
        self.assertIsNone(declared(STAFF, "architect"))

    def test_check(self):
        formats = {"analyst": {1: "a", 2: "b"}}
        check(formats, 1, 1, "analyst")
        check(formats, None, None, "architect")                     # not listed: one implicit format
        for decl, ver, agent in ((2, 1, "analyst"), (1, 2, "analyst"), (3, 3, "analyst"), (1, None, "architect")):
            with self.subTest((decl, ver, agent)), self.assertRaises(HarnessError) as ctx:
                check(formats, decl, ver, agent)
            self.assertEqual(ctx.exception.reason, "format_mismatch")

    def test_set_version_from_the_tasks(self):
        d = tempfile.mkdtemp()
        v1, v2 = write(d, "a.json", json.dumps(TASK)), write(d, "b.json", json.dumps(v2_task()))
        self.assertEqual((set_version([v1], "analyst"), set_version([v2], "analyst")), (1, 2))
        self.assertIsNone(set_version([v1], "architect"))
        with self.assertRaises(HarnessError):
            set_version([v1, v2], "analyst")

    def test_cli(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "tasks"))
        write(os.path.join(d, "tasks"), "t.json", json.dumps(v2_task()))
        args = ["check", "--formats", write(d, "f.yml", FORMATS), "--staff", STAFF, "--agent", "analyst",
                "--tasks", os.path.join(d, "tasks")]
        res = run_cli("eval_format.py", *args)
        self.assertEqual((res.returncode, json.loads(res.stdout)), (0, {"agent": "analyst", "spec_format": 2}))
        write(os.path.join(d, "tasks"), "t.json", json.dumps(TASK))         # a v1 set against the v2 skill
        res = run_cli("eval_format.py", *args)
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn("shopping", res.stdout + res.stderr)          # nothing from the task is printed


class AggregateFormatTest(unittest.TestCase):
    def agg(self, task, out):
        t = copy.deepcopy(task)
        t["set"], t["split"] = "golden", "hidden"
        results = [score(copy.deepcopy(t), OK, out, None, ["shopping"], run=n) for n in (1, 2)]
        return aggregate_counts(results, "set-1", "analyst", "a" * 40, "m")

    def test_named_and_never_compared_across_formats(self):
        v1 = self.agg(TASK, output())
        v2 = self.agg(v2_task(), output())
        self.assertEqual((v1["spec_format"], v2["spec_format"]), (1, 2))
        self.assertIn("Spec format: v2. No baseline given", summary_counts(v2))
        with self.assertRaises(HarnessError):
            compare(v2, v1)
        old = dict(v1)
        old.pop("spec_format")                                         # an aggregate from before formats
        with self.assertRaises(HarnessError):
            compare(v2, old)
        compare(v1, old)


if __name__ == "__main__":
    unittest.main()
