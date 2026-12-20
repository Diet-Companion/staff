"""The ticket writer's input (S-GEN-084): what it gets, what it never gets, and when there is nothing to split."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ticket_writer as W
from common import HarnessError
from test_review_selection import Selection
from test_ticket_measures import APP, pull
from test_ticket_review import REPO, comment, question

BOTH = [{"ac": f"REQ-001/AC-00{n}", "part": "full"} for n in (1, 2)]
BOSS = {"login": "Boss", "type": "User", "id": 2}
FEATURE = "Area: `plans`\n\n**ACs:** REQ-001\n"


class Input(Selection):
    def build(self, body=FEATURE, comments=(), pulls=(), **kw):
        self.select()                                                      # writes the product files
        issue = {"number": 5, "title": "Plan a day", "body": body, "state": "open", "user": BOSS, **kw.pop("issue", {})}
        by_id = {c["id"]: c for c in comments}
        return W.build(issue, self.dir, repo=REPO, operators={"boss"}, areas=["plans", "billing"], run_id="1-1",
                       trigger="dispatch", product_sha="a" * 40, pulls=pulls, engineering_ids={APP}, operator_ids={2},
                       fetch_issue_comments=lambda n: [c for c in comments if c["issue_url"].endswith(f"/{n}")],
                       fetch_comment=lambda cid: by_id[int(cid)], **kw)

    def test_a_whole_requirement_gives_its_live_acs_and_their_sources(self):
        data = self.build()["input"]
        self.assertEqual([i["id"] for i in data["sources"]["acs"]], ["REQ-001/AC-001", "REQ-001/AC-002"])
        self.assertEqual([i["id"] for i in data["sources"]["adrs"]], ["ADR-001", "ADR-006"])
        self.assertEqual([i["id"] for i in data["sources"]["interfaces"]], ["IF-001@1.10.0"])
        self.assertEqual(data["untrusted"]["feature"]["ref"], "org/app#5")

    def test_what_is_built_is_left_out(self):
        result = self.build(pulls=[pull()])
        self.assertEqual([i["id"] for i in result["input"]["sources"]["acs"]], ["REQ-001/AC-002"])
        self.assertEqual(result["meta"]["measures"]["built"], ["REQ-001/AC-001"])

    def test_nothing_left_to_build(self):
        result = self.build(pulls=[pull(BOTH)])
        self.assertEqual((result["skip"], result["input"]), ("nothing_to_build", None))
        # The skip is said on the feature, with the ACs that count as built.
        text = W.skip_comment(result)
        self.assertIn("Nothing to split into tickets", text)
        self.assertIn("- REQ-001/AC-001", text)
        self.assertIn("- REQ-001/AC-002", text)

    def current(self, acs=("REQ-001/AC-001", "REQ-001/AC-002"), blockers=(), taken=(), items=(), **kw):
        ticket = {"ticket": 12, "title": "T", "acs": list(acs), "after": [], "version": "v" * 64, "edited_text": "", "too_big": [], "turned_down": False,
                  "review": {"reviewed": True, "open_blockers": list(blockers), "text": ""}, **kw}
        return {"plan": "PL-1", "open": [ticket] if acs else [], "merged": [], "closed": [], "items": list(items),
                "taken": [{"ticket": n, "acs": a, "after": [], "version": "v", "fields": {"title": "Being built"}} for n, a in taken]}

    def test_a_list_that_still_stands_needs_no_run(self):
        stands = self.build(current=self.current())
        self.assertEqual(stands["skip"], "nothing_to_fix")
        self.assertIn("the latest ticket list still stands", W.skip_comment(stands))
        for current in (self.current(blockers=["x"]), self.current(too_big=[{}]), self.current(edited_text="x"), self.current(acs=["REQ-001/AC-001"]),
                        self.current(acs=[])):
            self.assertIsNone(self.build(current=current)["skip"])

    def test_the_tickets_there_are(self):
        item = {"id": "D-1", "about": "x", "holds": "", "text": "", "verdict": "rejected"}
        found = self.build(current=self.current(acs=["REQ-001/AC-002"], blockers=["x"], taken=[(11, ["REQ-001/AC-001"])], items=[item]))
        self.assertEqual([a["id"] for a in found["meta"]["measures"]["acs"]], ["REQ-001/AC-002"])           # not the one being built
        given = found["input"]["untrusted"]
        self.assertEqual((given["current_tickets"][0]["ticket"], given["tickets_being_built"]), (12, [{"ticket": 11, "title": "Being built", "acs": ["REQ-001/AC-001"]}]))
        self.assertEqual((found["meta"]["current"]["open"]["12"]["acs"], found["meta"]["current"]["items"]), (["REQ-001/AC-002"], {"D-1": "rejected"}))
        self.assertNotIn("current_tickets", self.build()["input"]["untrusted"])

    def test_a_feature_that_isnt_ready_waits(self):
        self.md["requirements/plans/REQ-001.md"]["status"] = "draft"
        result = self.build()
        self.assertEqual((result["skip"], result["input"]), ("waiting", None))
        self.assertIn("REQ-001 is draft, not ready", W.waiting_comment(result["blockers"]))
        self.assertEqual(W.skip_comment(result), W.waiting_comment(result["blockers"]))

    def test_only_an_operators_ticket(self):
        for user in ({"login": "other", "type": "User"}, {"login": "boss", "type": "Bot"}):
            with self.subTest(user=user):
                self.assertEqual(self.build(issue={"user": user})["skip"], "waiting")

    def test_only_an_open_ticket(self):
        for issue in ({"state": "closed"}, {"pull_request": {}}):
            with self.subTest(issue=issue), self.assertRaises(HarnessError) as err:
                self.build(issue=issue)
            self.assertEqual(err.exception.reason, "input_invalid")

    def test_the_features_own_operator_comments(self):
        comments = [comment(1, "Lunch first", issue=5), comment(2, "me too", {"login": "other", "type": "User"}, issue=5)]
        found = self.build(comments=comments)
        self.assertEqual([c["body"] for c in found["input"]["untrusted"]["feature"]["operator_comments"]], ["Lunch first"])
        self.assertEqual(found["meta"]["decisions"], ["org/app#5 comment 1"])

    def test_the_decisions_that_acs_and_designs_cite(self):
        self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"][0]["cites"] = ["R-001", "org/app#7 comment 2"]
        self.md["architecture/plans/adr/ADR-001.md"]["decision"]["decided_by"] = "org/app#8 comment 4"
        self.md["architecture/plans/adr/ADR-001.md"]["context"] = {"text": "see org/app#8 comment 5"}     # not its decision
        comments = [question(1, "Keep it"), comment(2, "Q-001: a"), comment(3, "unrelated"), comment(4, "Yes", issue=8),
                    comment(5, "old", issue=8)]
        data = self.build(comments=comments)["input"]["untrusted"]
        self.assertEqual([(d["ref"], d.get("answers")) for d in data["operator_decisions"]],
                         [("org/app#7 comment 2", {"Q-001": "Keep it"}), ("org/app#8 comment 4", None)])
        self.assertEqual(data["decisions_not_found"], [])

    def test_a_cited_decision_that_isnt_an_operators_is_named(self):
        self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"][0]["cites"] = ["org/app#7 comment 2", "other/app#7 comment 3"]
        data = self.build(comments=[comment(2, "x", {"login": "other", "type": "User"})])["input"]["untrusted"]
        self.assertEqual((data["operator_decisions"], data["decisions_not_found"]), ([], ["org/app#7 comment 2"]))

    def test_no_code_and_no_code_paths(self):
        self.md["architecture/plans/components/CMP-001.md"]["code_paths"] = ["backend/src/plan.ts"]
        self.assertNotIn("backend/src", json.dumps(self.build()["input"]))

    def test_the_cap(self):
        self.specs["architecture/new.json"]["paths"]["/all"]["get"]["description"] = "y" * 3000
        whole = self.build()["input"]
        result = self.build(max_bytes=W.size(whole) - 1)
        self.assertLess(W.size(result["input"]), W.size(whole))
        self.assertTrue(result["meta"]["left_out"])
        with self.assertRaises(HarnessError) as err:
            self.build(max_bytes=2000)
        self.assertEqual(err.exception.reason, "input_too_large")
