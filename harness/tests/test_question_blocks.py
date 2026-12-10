"""Write-stage blocks for the experience harvest (S-GEN-074, S-BA-014): every write stage that posts
questions or reviewer findings puts its `agent` and `area` in its comment block, and each question in
the common form {id, kind, options[] {label, code?}, recommended}. The round-trip tests feed rendered
comments to the harvest itself. Fixture text is synthetic."""
import copy
import datetime as dt
import json
import os
import re
import unittest

from helpers import FIXTURES, load

import experience_harvest as eh
import render_architect
import render_comment
import render_qa
import render_review
from contract import load_identities, load_operator_ids
from test_qa_harness import qa_input

HARVEST = os.path.join(FIXTURES, "harvest")
UTC = dt.timezone.utc


class Args:
    run_id, run_url, stage, model, staff_sha = "123-1", "", 1, "claude-sonnet-5-5", "c" * 40
    patch_artifact = None


def blocks(text, tag):
    """Every block of a kind in a comment, parsed as the harvest parses them."""
    rx = {"staff-items:v1": eh.ITEMS_BLOCK, "staff-review:v1": eh.REVIEW_BLOCK}[tag]
    return [json.loads(m) for m in rx.findall(text)]


def only_block(text, tag):
    found = blocks(text, tag)
    assert len(found) == 1, found
    return found[0]


class HelpersTest(unittest.TestCase):
    def test_hidden_block_cannot_close_early(self):
        text = render_comment.hidden_block("staff-items:v1", {"x": "a --> <b> --- <!--"})
        self.assertEqual(text.count("-->"), 1)
        self.assertTrue(text.endswith("\n-->"))
        self.assertEqual(only_block(text, "staff-items:v1"), {"x": "a --> <b> --- <!--"})

    def test_attribution(self):
        self.assertEqual(render_comment.attribution("reviewer/code", "orders"), {"agent": "reviewer/code", "area": "orders"})
        for area in (None, "Orders", "a b", "", 7):
            self.assertIsNone(render_comment.attribution("analyst", area)["area"])
        for agent in ("Analyst", "", None, "a/b/c"):
            with self.assertRaises(render_comment.HarnessError):
                render_comment.attribution(agent, None)

    def test_question_entries_relabel_the_recommended_option_as_a(self):
        # S-BA-014: labels run a to d and a is always the recommended option; the block keeps option text.
        qs = [{"id": "Q-004", "recommended": "b", "options": [{"id": "a", "text": "One"}, {"id": "b", "text": "Two"},
                                                              {"id": "c", "text": "Three"}]}]
        self.assertEqual(render_comment.question_entries(qs), [{"id": "Q-004", "kind": None, "recommended": "a", "options": [
            {"label": "a", "text": "Two"}, {"label": "b", "text": "One"}, {"label": "c", "text": "Three"}]}])
        got = render_comment.question_entries(qs, lambda q: "k", lambda q, o: None if o["id"] == "a" else "c")
        self.assertEqual(got[0]["kind"], "k")
        self.assertEqual([o.get("code") for o in got[0]["options"]], ["c", None, "c"])   # codes follow their option

    def test_shown_labels_match_the_block(self):
        qs = [{"id": "Q-004", "blocking": False, "blocks": ["REQ-001"], "text": "Which?", "recommended": "c",
               "options": [{"id": "a", "text": "One"}, {"id": "b", "text": "Two"}, {"id": "c", "text": "Three"}]}]
        shown = "\n".join(render_comment.render_questions(qs))
        self.assertIn("- a) Three **(recommended)**\n- b) One\n- c) Two", shown)
        self.assertIn("Recommended: **a**", shown)

    def test_own_kind_passes_through_when_it_has_a_codes_form(self):
        q = {"id": "Q-001", "recommended": "a", "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "y"}]}
        for kind, want in (("scope", "scope"), ("oracle", "oracle"), ("Not A Code", None), (7, None), (None, None)):
            self.assertEqual(render_comment.question_entries([{**q, "kind": kind}])[0]["kind"], want, kind)


class AnalystTest(unittest.TestCase):
    def test_main_comment_block(self):
        doc = load("output-questions.json")
        main = dict(render_comment.render(doc, Args))["00-main.md"]
        block = only_block(main, "staff-items:v1")
        self.assertEqual((block["schema"], block["agent"], block["area"], block["run_id"], block["staff_sha"]),
                         ("staff-items:v1", "analyst", doc["intake"]["area"], "123-1", "c" * 40))
        self.assertEqual([q["id"] for q in block["questions"]], [q["id"] for q in doc["questions"]])
        self.assertEqual([q["recommended"] for q in block["questions"]], ["a"] * len(doc["questions"]))
        # The read-stage output's own kind passes through (docs/decisions.md, 2026-12-10).
        self.assertEqual([q["kind"] for q in block["questions"]], [q["kind"] for q in doc["questions"]])
        self.assertTrue(main.endswith("-->\n"))

    def test_draft_comments_have_no_block(self):
        files = render_comment.render(load("output-drafts.json"), Args)
        for name, text in files[1:]:
            self.assertEqual(blocks(text, "staff-items:v1"), [], name)


class ArchitectTest(unittest.TestCase):
    def test_design_blocks(self):
        doc = load("architect/architect-design.json")
        files = dict(render_architect.render(doc, Args, {})[0])
        main = only_block(files["00-main.md"], "staff-items:v1")
        self.assertEqual((main["agent"], main["area"], main["run_id"]), ("architect", "orders", "123-1"))
        strip = lambda qs: [{**q, "options": [{k: v for k, v in o.items() if k != "text"} for o in q["options"]]} for q in qs]
        self.assertEqual(strip(main["questions"]), [{"id": "Q-002", "kind": "clarification", "recommended": "a", "options": [
            {"label": "a", "code": "recommended"}, {"label": "b", "code": "alternative"}]}])
        adr = only_block(next(t for n, t in files.items() if "ADR-004" in n), "staff-items:v1")
        # The ADR's recommended option is b in the output: the write stage labels it a (S-ARCH-055).
        self.assertEqual(strip(adr["questions"]), [{"id": "Q-001", "kind": "adr", "recommended": "a", "options": [
            {"label": "a", "code": "recommended"}, {"label": "b", "code": "alternative"}]}])
        q = next(q for q in doc["questions"] if q["id"] == "Q-001")
        self.assertEqual(adr["questions"][0]["options"][0]["text"],
                         next(o["text"] for o in q["options"] if o["id"] == q["recommended"]))
        for name, text in files.items():
            if name != "00-main.md" and "ADR-" not in name:
                self.assertEqual(blocks(text, "staff-items:v1"), [], name)

    def test_drift_codes_are_the_actions(self):
        files = dict(render_architect.render(load("architect/architect-drift.json"), Args, {})[0])
        q = only_block(files["00-main.md"], "staff-items:v1")["questions"][0]
        self.assertEqual((q["kind"], [o["code"] for o in q["options"]]), ("drift", ["fix_code", "change_design", "exception"]))

    def test_no_questions_still_attributes(self):
        doc = load("architect/architect-design.json")
        doc["questions"] = []
        files = dict(render_architect.render(doc, Args, {})[0])
        self.assertEqual(only_block(files["00-main.md"], "staff-items:v1")["questions"], [])
        self.assertEqual(blocks(next(t for n, t in files.items() if "ADR-004" in n), "staff-items:v1"), [])


class ReviewerTest(unittest.TestCase):
    def review(self, name):
        return load(os.path.join("review", name))

    def test_block_attribution_and_questions(self):
        doc = self.review("valid-requirements-not-ready.json")
        block = only_block(render_review.render_review(doc, Args), "staff-review:v1")
        self.assertEqual((block["agent"], block["area"]), ("reviewer/requirements", None))
        q = block["questions"][0]
        self.assertEqual(set(q), {"id", "kind", "options", "recommended", "blocking"})
        self.assertEqual((q["kind"], q["recommended"], q["blocking"]), ("scope", "a", doc["questions"][0]["blocking"]))
        # What the ready gate reads is unchanged.
        for key in ("schema", "artifact_type", "target", "reviewed_sha", "verdict", "findings"):
            self.assertIn(key, block)

    def test_area_argument(self):
        class WithArea(Args):
            area = "journal"
        doc = self.review("valid-requirements-not-ready.json")
        self.assertEqual(only_block(render_review.render_review(doc, WithArea), "staff-review:v1")["area"], "journal")
        WithArea.area = "Not An Area"
        self.assertIsNone(only_block(render_review.render_review(doc, WithArea), "staff-review:v1")["area"])

    def test_architecture_kind_and_codes(self):
        doc = self.review("valid-architecture-ready-with-questions.json")
        block = only_block(render_review.render_review(doc, Args), "staff-review:v1")
        self.assertEqual(block["agent"], "reviewer/architecture")
        q = block["questions"][0]
        self.assertEqual((q["kind"], [(o["label"], o["code"]) for o in q["options"]]),
                         ("clarification", [("a", "recommended"), ("b", "alternative")]))


class QaTest(unittest.TestCase):
    def test_main_comment_block(self):
        out = load("qa/output-tests.json")
        out["questions"] = [{"id": "Q-001", "key": None, "blocks": ["REQ-012/AC-001"], "blocking": False, "text": "Which?",
                             "options": [{"id": "a", "text": "One"}, {"id": "b", "text": "Two"}], "recommended": "a",
                             "priority": 1}]
        meta = qa_input()["qa"]
        files, _ = render_qa.render(out, meta, None, None, Args, {})
        block = only_block(files[0][1], "staff-items:v1")
        self.assertEqual((block["agent"], block["area"]), ("test-gen-api", meta["area"]))
        self.assertEqual(block["questions"], [{"id": "Q-001", "kind": None, "recommended": "a",
                                               "options": [{"label": "a", "text": "One"}, {"label": "b", "text": "Two"}]}])


class Reader:
    """The harvest's reader over rendered comments: issue 30 is a ticket, PR 40 a Developer PR, PR 41 the
    human's own PR."""
    repo = "acme/shop"

    def __init__(self, comments):
        self.comments = comments

    def comments_since(self, since):
        return [{"id": cid, "issue": issue, "author": author, "created_at": at, "updated_at": at,
                 "review_block": eh._json_block(eh.REVIEW_BLOCK, body), "items_block": eh._json_block(eh.ITEMS_BLOCK, body),
                 "answers": eh.answer_lines(body)} for cid, issue, author, at, body in self.comments]

    def is_pr(self, number):
        return number in (40, 41)

    def pull(self, number):
        if number == 41:
            return {"number": 41, "head_ref": "requirements/x", "head_repo": self.repo, "author": 1001, "updated_at": None}
        return {"number": 40, "head_ref": "agent/developer/39", "head_repo": self.repo, "author": 2002, "updated_at": None}

    def subject_run(self, sha, pr=None):
        return "400-1"


class RoundTripTest(unittest.TestCase):
    """Rendered comments, then operator answers, through the harvest: one record per question."""

    def harvest(self, comments):
        h = eh.Harvest(Reader(comments), load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                       load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(), "900-1",
                       ready={"question", "reviewer_finding"})
        day = dt.date(2026, 12, 1)
        return h, h.run(day, day)

    def test_analyst_architect_and_reviewer(self):
        t = lambda hour: dt.datetime(2026, 12, 1, hour, tzinfo=UTC)
        analyst = dict(render_comment.render(load("output-questions.json"), Args))["00-main.md"]
        arch = dict(render_architect.render(load("architect/architect-design.json"), Args, {})[0])
        adr = next(text for name, text in arch.items() if "ADR-004" in name)
        review = self.review_on_agent_pr()
        h, recs = self.harvest([
            (1, 30, 2001, t(1), analyst),
            (2, 31, 2002, t(2), arch["00-main.md"]),
            (3, 31, 2002, t(2), adr),
            (4, 40, 2004, t(3), review),
            (5, 30, 1001, t(5), "My answers:\nQ-001: b\nQ-002 a"),
            (6, 31, 1001, t(5), "Q-001: a\n- Q-002: a, as recommended"),   # a list item is no answer line
            (7, 40, 1001, t(5), "Q-001 a"),
        ])
        got = {(r["agent"], r["item_ref"][0], r["item_ref"][1], tuple(r["class_code"]), r["drafting_run_id"])
               for r in by_source(recs, "question")}
        self.assertEqual(got, {
            ("analyst", "acme/shop#30 comment 5", "Q-001", ("rules", "alternative"), "123-1"),
            # The output recommends b; the comment shows it as a, which the human picked.
            ("analyst", "acme/shop#30 comment 5", "Q-002", ("rules", "recommended"), "123-1"),
            ("architect", "acme/shop#31 comment 6", "Q-001", ("adr", "recommended", "recommended"), "123-1"),
            ("reviewer/code", "acme/shop#40 comment 7", "Q-001", ("clarification", "recommended"), "123-1"),
        })
        findings = by_source(recs, "reviewer_finding")
        self.assertTrue(findings)
        self.assertEqual({(r["agent"], r["drafting_run_id"], r["source_run_id"]) for r in findings},
                         {("reviewer/code", "400-1", "123-1")})
        self.assertEqual(h.counts.as_dict()["question"]["dropped"], {})

    def test_review_on_a_ticket_is_dropped(self):
        # Staff-review blocks count on PRs only (S-GEN-074): on a ticket its findings and question drop.
        doc = load(os.path.join("review", "valid-requirements-not-ready.json"))
        text = render_review.render_review(doc, Args)
        t = lambda hour: dt.datetime(2026, 12, 1, hour, tzinfo=UTC)
        h, recs = self.harvest([(1, 30, 2004, t(1), text), (2, 30, 1001, t(2), "Q-001: a")])
        self.assertEqual(recs, [])
        counts = h.counts.as_dict()
        self.assertEqual(counts["reviewer_finding"]["dropped"], {"not_pr": len(doc["findings"])})
        self.assertEqual(counts["question"]["dropped"], {"not_pr": 1})

    def test_review_on_the_humans_own_pr_is_the_reviewers_own(self):
        # S-GEN-074 Reviewer findings on human PRs: the subject run is the block's own run.
        doc = load(os.path.join("review", "valid-requirements-not-ready.json"))
        text = render_review.render_review(doc, Args)
        t = lambda hour: dt.datetime(2026, 12, 1, hour, tzinfo=UTC)
        h, recs = self.harvest([(1, 41, 2004, t(1), text), (2, 41, 1001, t(2), "Q-001: a")])
        findings = by_source(recs, "reviewer_finding")
        self.assertEqual(len(findings), len(doc["findings"]))
        self.assertEqual({(r["agent"], r["drafting_run_id"], r["source_run_id"]) for r in findings},
                         {("reviewer/requirements", Args.run_id, Args.run_id)})
        self.assertEqual([(r["drafting_run_id"], r["item_ref"][1]) for r in by_source(recs, "question")],
                         [(Args.run_id, "Q-001")])
        counts = h.counts.as_dict()
        self.assertEqual((counts["reviewer_finding"]["dropped"], counts["question"]["dropped"]), ({}, {}))

    def review_on_agent_pr(self):
        doc = copy.deepcopy(load(os.path.join("review", "valid-code-not-ready.json")))
        doc["questions"] = [{"id": "Q-001", "blocks": ["src/x.ts"], "blocking": True, "text": "Which?",
                             "options": [{"id": "a", "text": "One"}, {"id": "b", "text": "Two"}],
                             "recommended": "a", "priority": 1}]
        return render_review.render_review(doc, Args)


def by_source(records, source):
    return [r for r in records if r["source"] == source]


if __name__ == "__main__":
    unittest.main()
