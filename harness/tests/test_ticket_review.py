"""reviewer/ticket's input (S-BA-067, -068; S-GEN-085): the ticket's version, the decisions it cites, what the meta
file holds, and the size cap."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import review_selection as R
import ticket_review as T
from common import HarnessError
from test_review_selection import BODY, Selection

REPO = "org/app"
OPERATOR = {"login": "boss", "type": "User"}


def comment(cid, body, user=OPERATOR, issue=7):
    return {"id": cid, "body": body, "user": user, "created_at": "2026-01-01T00:00:00Z",
            "issue_url": f"https://api.github.com/repos/{REPO}/issues/{issue}"}


def question(cid, label_text):
    block = {"questions": [{"id": "Q-001", "options": [{"label": "a", "text": label_text}, {"label": "b", "text": "No"}]}]}
    return comment(cid, f"Which?\n<!-- staff-items:v1\n{json.dumps(block)}\n-->", {"login": "dev[bot]", "type": "Bot"})


class Input(Selection):
    def build(self, body=BODY, comments=(), **kw):
        self.select()                                                      # writes the product files
        issue = {"number": 5, "title": "Plan", "body": body, "state": "open", **kw.pop("issue", {})}
        by_id = {c["id"]: c for c in comments}
        self.fetched = []

        def of_issue(n):
            self.fetched.append(int(n))
            return [c for c in comments if c["issue_url"].endswith(f"/{n}")]
        return T.build(issue, self.dir, repo=REPO, operators={"boss"}, areas=["plans", "billing"], run_id="1-1",
                       trigger="dispatch", product_sha="a" * 40, fetch_issue_comments=of_issue,
                       fetch_comment=lambda cid: by_id[int(cid)], **kw)

    def decisions(self, body, comments):
        return self.build(f"{BODY}\n{body}", comments)[0]["untrusted"]["operator_decisions"]

    def test_the_input_and_the_meta_file(self):
        data, meta = self.build()
        self.assertEqual((data["artifact_type"], data["target"]), ("ticket", {"kind": "ticket", "ref": "org/app#5"}))
        self.assertEqual((data["list"], data["product"]["area"]), (False, "plans"))
        self.assertEqual(meta["ticket_version"], T.ticket_version("Plan", BODY))
        self.assertEqual(sorted(meta["scope"]), ["ADR-001", "ADR-006", "IF-001@1.10.0", "R-001", "REQ-001/AC-001", "REQ-001/AC-002"])
        self.assertEqual(sorted(meta["context"]), ["ADR-002/C-001", "ADR-003/C-001"])
        self.assertEqual(meta["operations"], ["listAll", "ping", "savePlan", "showPlan"])
        given = [i["id"] for group in data["sources"]["scope"].values() for i in group]
        self.assertEqual(sorted(given), sorted(meta["scope"]))
        self.assertFalse(any(h in json.dumps(data) for h in meta["scope"].values()))  # the reviewer gets no hashes

    def test_a_version_is_title_and_body(self):
        self.assertNotEqual(T.ticket_version("a", "b"), T.ticket_version("a", "b "))
        self.assertNotEqual(T.ticket_version("a", "b"), T.ticket_version("ab", ""))
        self.assertEqual(T.ticket_version("a", None), T.ticket_version("a", ""))

    def test_the_area_falls_back_on_the_requirements(self):
        self.md["requirements/plans/REQ-001.md"]["area"] = "plans"
        self.assertEqual(self.build("Area: nowhere\nACs: REQ-001/AC-001")[1]["area"], "plans")

    def test_only_an_open_ticket(self):
        for issue in ({"state": "closed"}, {"pull_request": {}}):
            with self.subTest(issue=issue), self.assertRaises(HarnessError) as err:
                self.build(issue=issue)
            self.assertEqual(err.exception.reason, "input_invalid")

    def test_a_cited_issue_gives_its_operator_comments(self):
        comments = [question(1, "Keep it"), comment(2, "Q-001: a"), comment(3, "/developer"),
                    comment(4, "Operator decision: no limit"), comment(5, "me too", {"login": "other", "type": "User"}),
                    comment(6, "elsewhere", issue=8)]
        found = self.decisions("As decided by the operator on #7, and see #8.\nUnrelated: #9.", comments)
        self.assertEqual([(d["ref"], d.get("answers")) for d in found],
                         [("org/app#7 comment 2", {"Q-001": "Keep it"}), ("org/app#7 comment 4", None), ("org/app#8 comment 6", None)])
        self.assertEqual(self.fetched, [7, 8])

    def test_an_answer_takes_the_question_posted_before_it(self):
        comments = [question(1, "First"), comment(2, "Q-001: a"), question(3, "Second"), comment(4, "Q-001: a")]
        self.assertEqual([d["answers"]["Q-001"] for d in self.decisions("Operator decision on #7", comments)], ["First", "Second"])

    def test_a_comment_link_gives_that_comment_only(self):
        comments = [comment(2, "One"), comment(3, "Two")]
        self.assertEqual([d["body"] for d in self.decisions("see https://github.com/org/app/issues/7#issuecomment-3", comments)], ["Two"])

    def test_a_decision_nobody_made_is_named(self):
        comments = [comment(2, "I decided", {"login": "other", "type": "User"})]
        data, _ = self.build(BODY + "\nOperator decision on #7, https://x/issues/7#issuecomment-2", comments)
        self.assertEqual((data["untrusted"]["operator_decisions"], data["untrusted"]["decisions_not_found"]), ([], ["org/app#7", "comment 2"]))

    def test_too_many_cited_issues(self):
        with self.assertRaises(HarnessError) as err:
            self.build(BODY + "\nOperator decisions: #11 #12 #13 #14 #15 #16")
        self.assertEqual(err.exception.reason, "input_too_large")

    def test_the_cap_holds_and_what_was_left_out_is_listed(self):
        self.specs["architecture/new.json"]["paths"]["/all"]["get"]["description"] = "y" * 3000
        whole, meta = self.build()
        limit = T.size(whole) - 1
        data, cut = self.build(max_bytes=limit)
        self.assertLessEqual(T.size(data), limit)
        self.assertEqual(cut["not_compared"], data["sources"]["not_compared"])
        self.assertTrue(cut["not_compared"])
        self.assertEqual(cut["scope"], meta["scope"])
        for step in range(1, 40):                                   # every cap below gives a file under it, or refuses
            try:
                data, _ = self.build(max_bytes=limit - step * 150)
            except HarnessError as err:
                self.assertEqual(err.reason, "input_too_large")
                break
            self.assertLessEqual(T.size(data), limit - step * 150)

    def test_a_list_gives_its_plan_block(self):
        data, meta = self.build(plan_block={"id": "PL-1", "steps": [1]})
        self.assertEqual((data["list"], meta["list"], data["sources"]["context"]["plan_block"]["id"]), (True, True, "PL-1"))


del Selection  # only a base class here; its own tests run in test_review_selection.py

if __name__ == "__main__":
    unittest.main()
