import json
import os
import tempfile
import unittest

from helpers import run_cli

from common import HarnessError
from previous_draft import attach_state, state_runs


def facts(*drafts):
    return {"facts": {}, "prior_state": {"drafts": [{"item": p, "ids": [e], "run_id": r} for p, e, r in drafts]}}


class StateDraftsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.facts = facts(("P-1", "REQ-012", "100-1"), ("P-2", "REQ-013", "100-1"), ("P-3", "REQ-012", "200-1"))

    def put(self, run_id, *ids):
        os.makedirs(os.path.join(self.dir, run_id), exist_ok=True)
        with open(os.path.join(self.dir, run_id, "validated.json"), "w", encoding="utf-8") as fh:
            json.dump({"requirements": [{"id": i, "title": f"{i} as of {run_id}"} for i in ids]}, fh)

    def test_the_newest_draft_of_each_element(self):
        self.assertEqual(state_runs(self.facts), {"REQ-012": "200-1", "REQ-013": "100-1"})
        self.assertEqual(state_runs({"prior_state": None}), {})
        self.assertEqual(state_runs(facts(("P-1", "REQ-012", "../../x"))), {})   # not a run id: ignored

    def test_attaches_each_newest_draft_as_untrusted_data(self):
        self.put("100-1", "REQ-012", "REQ-013")
        self.put("200-1", "REQ-012")
        data, attached = attach_state({"untrusted": {"comments": []}}, self.facts, self.dir)
        self.assertTrue(attached)
        self.assertEqual([(d["id"], d["run_id"], d["draft"]["title"]) for d in data["untrusted"]["previous_drafts"]],
                         [("REQ-012", "200-1", "REQ-012 as of 200-1"), ("REQ-013", "100-1", "REQ-013 as of 100-1")])

    def test_a_missing_artifact_falls_back_to_the_whole_thread(self):
        self.put("200-1", "REQ-012")
        whole = {"run": {"thread": "whole", "thread_fallback": "artifact_missing"}, "untrusted": {"comments": [1, 2]}}
        data, attached = attach_state({"untrusted": {}}, self.facts, self.dir, whole)
        self.assertFalse(attached)
        self.assertIs(data, whole)
        with self.assertRaises(HarnessError) as e:
            attach_state({"untrusted": {}}, self.facts, self.dir)
        self.assertEqual(e.exception.reason, "artifact_missing")

    def test_fails_closed_over_the_input_cap(self):
        self.put("100-1", "REQ-012", "REQ-013")
        self.put("200-1", "REQ-012")
        with self.assertRaises(HarnessError) as e:
            attach_state({"untrusted": {}}, self.facts, self.dir, limit=100)
        self.assertEqual(e.exception.reason, "input_too_large")

    def test_a_draft_already_merged_on_main_is_left_out(self):
        rev1 = {"date": "2026-12-01", "change": "first", "reason": "r1", "source_ref": "x"}
        rev2 = {"date": "2026-12-02", "change": "second", "reason": "r2", "source_ref": "y"}
        os.makedirs(os.path.join(self.dir, "100-1"))
        with open(os.path.join(self.dir, "100-1", "validated.json"), "w", encoding="utf-8") as fh:
            json.dump({"requirements": [{"id": "REQ-012", "revision": [rev1, rev2]},
                                        {"id": "REQ-013", "revision": [rev1, rev2]}]}, fh)
        product = tempfile.mkdtemp()
        os.makedirs(os.path.join(product, "requirements", "journal"))
        # REQ-012 merged with its change text edited in review; REQ-013 on main has only the first entry.
        with open(os.path.join(product, "requirements", "journal", "REQ-012.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nid: REQ-012\nrevision:\n- date: '2026-12-01'\n  change: first\n  reason: r1\n  source_ref: x\n"
                     "- date: '2026-12-02'\n  change: second, edited\n  reason: r2\n  source_ref: y\n---\n\n# REQ-012\n")
        with open(os.path.join(product, "requirements", "journal", "REQ-013.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nid: REQ-013\nrevision:\n- date: '2026-12-01'\n  change: first\n  reason: r1\n  source_ref: x\n"
                     "---\n\n# REQ-013\n")
        f = facts(("P-1", "REQ-012", "100-1"), ("P-2", "REQ-013", "100-1"))
        data, attached = attach_state({"untrusted": {}}, f, self.dir, product_dir=product)
        self.assertTrue(attached)
        self.assertEqual([d["id"] for d in data["untrusted"]["previous_drafts"]], ["REQ-013"])
        data, _ = attach_state({"untrusted": {}}, f, self.dir)          # without the product checkout: both
        self.assertEqual(len(data["untrusted"]["previous_drafts"]), 2)

    def test_architect_artifacts_are_drafts_too(self):
        rev = {"date": "2026-12-02", "change": "Drafted.", "reason": "Design need.", "source_ref": "o/p#9"}
        os.makedirs(os.path.join(self.dir, "100-1"))
        with open(os.path.join(self.dir, "100-1", "validated.json"), "w", encoding="utf-8") as fh:
            json.dump({"artifacts": [{"type": "adr", "id": "ADR-045", "revision": [rev]},
                                     {"type": "component", "id": "CMP-002", "revision": [rev]}]}, fh)
        product = tempfile.mkdtemp()
        os.makedirs(os.path.join(product, "architecture", "system", "adr"))
        with open(os.path.join(product, "architecture", "system", "adr", "ADR-045.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nid: ADR-045\nrevision:\n- date: '2026-12-02'\n  change: Drafted, edited.\n"
                     "  reason: Design need.\n  source_ref: o/p#9\n---\n")
        f = facts(("P-1", "ADR-045", "100-1"), ("P-2", "CMP-002", "100-1"))
        data, attached = attach_state({"untrusted": {}}, f, self.dir, product_dir=product)
        self.assertTrue(attached)
        self.assertEqual([(d["id"], d["draft"]["type"]) for d in data["untrusted"]["previous_drafts"]],
                         [("CMP-002", "component")])   # ADR-045 is merged; CMP-002 has no file on main here

    def test_cli(self):
        self.put("100-1", "REQ-012", "REQ-013")
        self.put("200-1", "REQ-012")
        f = os.path.join(self.dir, "facts.json")
        i = os.path.join(self.dir, "input.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(self.facts, fh)
        with open(i, "w", encoding="utf-8") as fh:
            json.dump({"untrusted": {"comments": []}}, fh)
        r = run_cli("previous_draft.py", "state-runs", "--facts", f)
        self.assertEqual(r.stdout.split(), ["200-1", "100-1"])
        r = run_cli("previous_draft.py", "attach-state", "--input", i, "--facts", f, "--dir", self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(i, encoding="utf-8") as fh:
            self.assertEqual(len(json.load(fh)["untrusted"]["previous_drafts"]), 2)


if __name__ == "__main__":
    unittest.main()
