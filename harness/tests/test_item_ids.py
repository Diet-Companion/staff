"""Item IDs the write stage numbers (S-GEN-071 Item IDs; docs/decisions.md, 2026-12-10): the scan of
earlier blocks, the numbering per ticket and prefix, the Developer's block (S-GEN-074, S-DEV-039), and
each write stage's P-n, D-n, DR-n and SI-n items, read back by the recorder and the harvest.
Fixture text is synthetic."""
import copy
import datetime as dt
import json
import os
import tempfile
import unittest

from helpers import FIXTURES, load, run_cli

import experience_harvest as eh
import item_ids
import render_architect
import render_comment
import render_developer
import render_qa
import verdict_record as vr
from common import HarnessError
from contract import load_identities, load_operator_ids
from test_developer_harness import APPLIED, META
from test_qa_harness import qa_input
from test_question_blocks import Reader

HARVEST = os.path.join(FIXTURES, "harvest")
UTC = dt.timezone.utc


class Args:
    run_id, run_url, stage, model, staff_sha = "123-1", "", 1, "claude-sonnet-5-5", "c" * 40
    patch_artifact, issue = None, 30


def block(text):
    blocks = [json.loads(m) for m in eh.ITEMS_BLOCK.findall(text)]
    assert len(blocks) == 1, blocks
    return blocks[0]


def ids_in(b, field):
    return [e["id"] for e in b.get(field, [])]


class ScanTest(unittest.TestCase):
    def test_highest_per_prefix_over_every_block(self):
        a = render_comment.items_block("analyst", "orders", [], Args, drafts=[{"id": "P-2"}, {"id": "P-7"}])
        b = render_comment.items_block("developer", None, [], Args, design_requests=[{"id": "DR-3"}],
                                       defect_items=[{"id": "D-4"}], suspected_issues=[{"id": "SI-12"}])
        junk = "<!-- staff-items:v1\n{not json}\n-->"
        odd = render_comment.hidden_block("staff-items:v1", {"drafts": [{"id": "P-0"}, {"id": "P-1x"}, "P-99", {"id": 5}]})
        self.assertEqual(item_ids.highest([a, b, junk, odd, None, "no block"]), {"P": 7, "D": 4, "DR": 3, "SI": 12})
        self.assertEqual(item_ids.highest([]), {"P": 0, "D": 0, "DR": 0, "SI": 0})

    def test_scan_reads_body_and_comments(self):
        body = render_comment.items_block("devops", None, [], Args, drafts=[{"id": "P-1"}])
        comment = render_comment.items_block("qa", None, [], Args, suspected_issues=[{"id": "SI-2"}])
        got = item_ids.scan("acme/shop", [30, 31, 30], fetch_issue=lambda p: {"body": body if p.endswith("/30") else None},
                            fetch_comments=lambda p: [{"body": comment}] if p.endswith("/30/comments") else [])
        self.assertEqual(got, {"30": {"P": 1, "D": 0, "DR": 0, "SI": 2}, "31": {"P": 0, "D": 0, "DR": 0, "SI": 0}})
        with self.assertRaises(HarnessError):
            item_ids.scan("not a repo", [1])

    def test_numbering_continues_per_issue_and_prefix(self):
        n = item_ids.Numbering({"30": {"P": 2, "D": 1}})
        self.assertEqual([n.next(30, "P"), n.next(30, "P"), n.next(30, "D"), n.next(16, "D"), n.next(None, "DR")],
                         ["P-3", "P-4", "D-2", "D-1", "DR-1"])
        with self.assertRaises(HarnessError):
            n.next(30, "Q")

    def test_load_checks_the_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ids.json")
            for bad in ([], {"30": {"X": 1}}, {"30": {"P": -1}}, {"30": {"P": True}}, {"30": 3}):
                with open(path, "w") as fh:
                    json.dump(bad, fh)
                with self.assertRaises(HarnessError):
                    item_ids.Numbering.load(path)
            self.assertEqual(item_ids.Numbering.load(None).next(1, "P"), "P-1")

    def test_cli_needs_an_issue(self):
        proc = run_cli("item_ids.py", "scan", "--repo", "acme/shop", "--out", os.devnull)
        self.assertEqual(proc.returncode, 2)

    def test_unknown_list_is_refused(self):
        with self.assertRaises(HarnessError):
            render_comment.items_block("analyst", None, [], Args, findings=[{"id": "x"}])


class AnalystTest(unittest.TestCase):
    def test_drafts_continue_after_earlier_items(self):
        doc = load("output-drafts.json")
        files = dict(render_comment.render(doc, Args, item_ids.Numbering({"30": {"P": 4}})))
        main = block(files["00-main.md"])
        self.assertEqual(main["drafts"], [{"id": f"P-{5 + i}", "ref": r["id"]} for i, r in enumerate(doc["requirements"])])
        self.assertIn("verdict P-5: confirmed", files["00-main.md"])
        self.assertTrue(files["01-REQ-001.md"].startswith("### Draft P-5, REQ-001"))

    def test_a_question_batch_lists_no_drafts(self):
        main = dict(render_comment.render(load("output-questions.json"), Args))["00-main.md"]
        self.assertNotIn("drafts", block(main))


class ArchitectTest(unittest.TestCase):
    def test_drafts_and_defects(self):
        doc = load("architect/architect-design.json")
        doc["defect_items"] = [{"target": "REQ-012/AC-001", "kind": "untestable", "text": "t", "evidence_refs": ["REQ-012"]},
                               {"target": "REQ-013", "kind": "infeasible", "text": "u", "evidence_refs": ["REQ-013"]}]
        files, routing = render_architect.render(doc, Args, {"REQ-012": 16}, item_ids.Numbering({"16": {"D": 2}}))
        files = dict(files)
        main = block(files["00-main.md"])
        self.assertEqual(ids_in(main, "drafts"), [f"P-{i}" for i in range(1, len(doc["artifacts"]) + 1)])
        defects = [(name, block(text)) for name, text in files.items() if "-defect-" in name]
        # D-3 on REQ-012's ticket 16 (after D-2 there); REQ-013 has no ticket, so it goes to the run's ticket.
        self.assertEqual([(routing[n], b["defect_items"]) for n, b in defects], [
            (16, [{"id": "D-3", "target": "REQ-012/AC-001", "kind": "untestable"}]),
            (None, [{"id": "D-1", "target": "REQ-013", "kind": "infeasible"}])])
        self.assertEqual({b["agent"] for _, b in defects}, {"architect"})


class DeveloperTest(unittest.TestCase):
    def render(self, out, numbering=None, tickets=None):
        files, routing = render_developer.render(out, META, APPLIED, None, Args, tickets or {}, numbering)
        return dict(files), routing

    def test_main_comment_has_the_block(self):
        out = load(os.path.join("developer", "developer-feature.json"))
        files, _ = self.render(out, item_ids.Numbering({"30": {"P": 1, "DR": 1}}))
        b = block(files["00-main.md"])
        self.assertEqual((b["agent"], b["area"], b["run_id"]), ("developer", "system", "123-1"))
        self.assertEqual(b["drafts"], [{"id": "P-2", "ref": "change"}])
        self.assertEqual(b["design_requests"], [{"id": f"DR-{2 + i}", "target": d["target"], "need": d["need"]}
                                                for i, d in enumerate(out["design_requests"])])
        self.assertEqual([q["id"] for q in b["questions"]], [q["id"] for q in out["questions"]])
        self.assertIn("**DR-2** · ", files["00-main.md"])

    def test_defect_items_get_their_own_block(self):
        out = load(os.path.join("developer", "developer-requirement-defect.json"))
        files, routing = self.render(out, item_ids.Numbering({"16": {"D": 5}}), {"REQ-012": 16})
        name = next(n for n in files if "-defect-" in n)
        self.assertEqual((routing[name], block(files[name])["defect_items"][0]["id"]), (16, "D-6"))
        self.assertNotIn("drafts", block(files["00-main.md"]))     # no change proposed


class QaTest(unittest.TestCase):
    def test_draft_suspected_issues_and_defects(self):
        out = copy.deepcopy(load(os.path.join("qa", "output-tests.json")))
        out["defect_items"] = [{"target": "REQ-012/AC-002", "kind": "ambiguous", "evidence_refs": ["REQ-012"], "text": "t"}]
        files, routing = render_qa.render(out, qa_input()["qa"], None, None, Args, {"REQ-012": 16},
                                          item_ids.Numbering({"30": {"SI": 3, "P": 1}}))
        files = dict(files)
        b = block(files["00-main.md"])
        self.assertEqual(b["drafts"], [{"id": "P-2", "ref": "tests"}])
        s = out["suspected_issues"][0]
        self.assertEqual(b["suspected_issues"], [{"id": "SI-4", "ref": s["id"], "test_id": s["test_id"], "cites": s["cites"]}])
        self.assertIn(f"**SI-4** ({s['id']})", files["00-main.md"])
        name = next(n for n in files if "-defect-" in n)
        self.assertEqual((routing[name], block(files[name])["defect_items"][0]["id"]), (16, "D-1"))


class ReadBackTest(unittest.TestCase):
    """The recorder resolves a verdict line to the block that lists the ID; the harvest reads the items."""

    def test_recorder_sees_the_numbered_ids(self):
        out = load(os.path.join("developer", "developer-feature.json"))
        main = dict(render_developer.render(out, META, APPLIED, None, Args, {})[0])["00-main.md"]
        run_id, found = vr.block_items(main, vr.ITEMS_BLOCK, vr.ITEM_LISTS)
        self.assertEqual(run_id, "123-1")
        self.assertIn("P-1", found)
        self.assertTrue({f"DR-{i + 1}" for i in range(len(out["design_requests"]))} <= set(found))

    def test_harvest_reads_defect_items_and_design_requests(self):
        dev = load(os.path.join("developer", "developer-feature.json"))
        dev["defect_items"] = [{"target": "REQ-012/AC-002", "kind": "ambiguous", "evidence_refs": ["REQ-012"], "text": "t"}]
        files = render_developer.render(dev, META, APPLIED, None, Args, {"REQ-012": 31})[0]
        at = dt.datetime(2026, 12, 1, 9, tzinfo=UTC)
        comments = [(i + 1, 30 if name == "00-main.md" else 31, 2002, at, text) for i, (name, text) in enumerate(files)]
        h = eh.Harvest(Reader(comments), load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                       load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(), "900-1",
                       ready={"defect_item", "design_request"})
        recs = h.run(at.date(), at.date())
        got = sorted((r["source"], r["item_ref"][1], r["agent"], r["drafting_run_id"]) for r in recs)
        self.assertEqual(got, sorted([("defect_item", "D-1", "developer", "123-1")]
                                     + [("design_request", f"DR-{i + 1}", "developer", "123-1")
                                        for i in range(len(dev["design_requests"]))]))


if __name__ == "__main__":
    unittest.main()
