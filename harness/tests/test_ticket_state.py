"""Where a list's tickets stand (S-GEN-084)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import render_developer as D
import ticket_state as S
from common import HarnessError
from render_comment import hidden_block
from test_review_selection import BODY
import post_tickets as P
from test_start_gate import APP, OPERATOR, REVIEWER, T1, T2, T3, T4, Gate, says
from ticket_plan import PLAN_TAG

ENGINEER = 12
ONE, TWO = "REQ-001/AC-001", "REQ-001/AC-002"


def pull(number, state="open", merged=None, user=ENGINEER, ref=None):
    return {"user": {"id": user}, "state": state, "merged_at": merged, "head": {"ref": ref or f"agent/developer/{number}"}}


class Case(Gate):
    def setUp(self):
        super().setUp()
        self.issue["user"] = {"id": APP}
        self.comments, self.changed = {5: []}, None

    def step(self, number=5, version=None, after=()):
        fields = {"title": "Plan", "goal": "A goal.", "left_out": [], "designs": [], "decisions": []}
        return {"ticket": number, "version": version or self.meta["ticket_version"], "acs": [ONE, TWO], "after": list(after), "fields": fields}

    def list(self, *steps, n=1, at=T1):
        body = hidden_block(PLAN_TAG, {"schema": PLAN_TAG, "id": f"PL-{n}", "steps": list(steps)})
        return {"user": {"id": APP, "type": "Bot"}, "created_at": at, "updated_at": at, "body": body}

    def state(self, *feature, pulls=()):
        return S.state(list(feature) or [self.list(self.step())], list(pulls), app_ids={APP}, operator_ids={OPERATOR}, reviewer_ids={REVIEWER},
                       engineering_ids={ENGINEER}, product_dir=self.dir, areas=["plans"], fetch_issue=lambda n: {**self.issue, "number": n},
                       fetch_comments=lambda n: self.comments.get(n, []), fetch_changed_at=lambda n: self.changed)

    def only(self, **kw):
        return self.state(**kw)["open"][0]


class Sorting(Case):
    def test_no_list(self):
        self.assertIsNone(self.state(says("hello")))

    def test_merged_taken_open_and_closed(self):
        steps = [self.step(n) for n in (5, 6, 7)]
        found = self.state(self.list(*steps), pulls=[pull(6), pull(7, "closed", T2)])
        self.assertEqual(([t["ticket"] for t in found["open"]], found["taken"], found["merged"]), ([5], [steps[1]], [7]))
        self.issue["state"] = "closed"
        self.assertEqual(self.state()["closed"], [5])

    def test_whose_pr_takes_a_ticket(self):
        self.assertEqual(self.state(pulls=[pull(5, user=99), pull(5, ref="agent/developer/55")])["taken"], [])

    def test_a_pr_closed_without_merging_frees_the_ticket(self):
        self.assertTrue(self.only(pulls=[pull(5, "closed")])["turned_down"])
        self.assertFalse(self.only()["turned_down"])

    def test_several_lists(self):
        lists = [self.list(self.step(5), self.step(6)), self.list(self.step(7), n=2, at=T3)]
        numbers = lambda found: (found["plan"], [t["ticket"] for t in found["open"]], [t["ticket"] for t in found["taken"]])
        self.assertEqual(numbers(self.state(*lists, pulls=[pull(6)])), ("PL-2", [7], [6]))
        rejected = says("verdict PL-2: rejected", at=T4)
        self.assertEqual(numbers(self.state(*lists, rejected, pulls=[pull(6)])), ("PL-1", [5], [6]))
        self.assertEqual(numbers(self.state(*lists, rejected, says("verdict PL-1: rejected", at=T4), pulls=[pull(6)])), (None, [], [6]))

    def test_the_problems_earlier_runs_sent_on(self):
        data = {"defect_items": [], "held": [{"ac": ONE, "items": ["R1"]}], "design_requests": [
            {"key": "R1", "target": "ADR-001", "need": "data", "missing": "No place\nfor it.", "evidence_refs": ["ADR-001"]}]}
        post = lambda n, at, **kw: {"user": {"id": APP}, "created_at": at, "updated_at": at, "body": "\n".join(P.render_items(data, {"R1": f"DR-{n}"})), **kw}
        found = self.state(post(1, T1), post(2, T3), says("verdict DR-1: rejected", at=T2), post(3, T4, user={"id": 8}))
        self.assertEqual([(i["id"], i["holds"], i["verdict"]) for i in found["items"]], [("DR-1", ONE, "rejected"), ("DR-2", ONE, None)])
        self.assertEqual(found["items"][0]["text"], "> No place\n> for it.")

    def test_a_ticket_the_app_did_not_open(self):
        self.issue["user"] = {"id": OPERATOR}
        with self.assertRaises(HarnessError):
            self.state()


class Fixing(Case):
    def test_nothing_to_fix(self):
        self.assertFalse(S.to_fix(self.only()))
        self.comments[5] = [self.review()]
        ticket = self.only()
        self.assertEqual((ticket["review"]["reviewed"], S.to_fix(ticket)), (True, False))

    def test_an_open_blocker_comes_with_the_reviews_text(self):
        self.comments[5] = [self.review(self.blocker)]
        ticket = self.only()
        self.assertEqual(ticket["review"]["open_blockers"], [self.fid])
        self.assertIn("blocker", ticket["review"]["text"])
        self.assertNotIn("<!--", ticket["review"]["text"])
        self.assertTrue(S.to_fix(ticket))

    def test_a_rejected_blocker_is_gone(self):
        self.comments[5] = [self.review(self.blocker), says(self.reject)]
        self.assertFalse(S.to_fix(self.only()))

    def test_a_review_of_an_earlier_text(self):
        self.comments[5] = [self.review(self.blocker, meta=self.old_meta())]
        self.assertEqual(self.only()["review"], {"reviewed": False, "open_blockers": [], "text": ""})

    def test_an_edited_ticket(self):
        self.assertTrue(S.to_fix(self.state(self.list(self.step(version="0" * 64)))["open"][0]))

    def test_a_too_big_report(self):
        groups = [{"acs": [ONE], "changed_lines": 700}, {"acs": [TWO], "changed_lines": 600}]
        report = lambda **kw: {**says("\n".join(["Intro", *D.render_too_big({"groups": groups}), "#### Assumptions", "| REQ-009/AC-001 | 3 |"]), at=T3, user=ENGINEER), **kw}
        self.comments[5] = [report()]
        self.assertEqual(self.only()["too_big"], groups)
        self.assertTrue(S.to_fix(self.only()))
        self.changed = T4                                              # it was about an earlier text
        self.assertEqual(self.only()["too_big"], [])
        self.changed = None
        for c in (report(user={"id": 99}), report(updated_at=T4)):
            self.comments[5] = [c]
            self.assertEqual(self.only()["too_big"], [])


del Gate
if __name__ == "__main__":
    unittest.main()
