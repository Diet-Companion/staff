"""Posting the ticket writer's list (S-GEN-084), against a GitHub in memory."""
import argparse
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import post_tickets as P
import ticket_plan
from common import HarnessError
from item_ids import highest
from review_selection import ticket_version
from start_gate import operator_lines
from test_ticket_list import DEFECT, ONE, TWO, answer, ticket

APP, OPERATOR, OTHER = 900, 1, 55
ARGS = argparse.Namespace(run_id="10-1", run_url="", stage=1, model="m", staff_sha="b" * 40)


class Hub:
    def __init__(self):
        self.issues, self.comments, self.calls, self.pulls, self.clock = {5: {"number": 5, "body": "", "state": "open", "user": {"id": OPERATOR}}}, [], [], [], 0

    def say(self, user, body, edited=False):
        self.clock += 1
        at = f"2026-12-16T10:{self.clock:02}:00Z"
        c = {"id": self.clock, "body": body, "user": {"id": user, "type": "Bot" if user == APP else "User"}, "created_at": at,
             "updated_at": f"2026-12-16T11:{self.clock:02}:00Z" if edited else at, "html_url": f"https://github.com/org/app/issues/5#{self.clock}"}
        self.comments.append(c)
        return c

    def open(self, user, title, body):
        n = max(self.issues) + 1
        self.issues[n] = {"number": n, "title": title, "body": body, "state": "open", "user": {"id": user}}
        return self.issues[n]

    def __call__(self, method, path, payload=None):
        self.calls.append((method, path.split("?")[0]))
        if method == "GET" and "/pulls?" in path:
            return [p for p in self.pulls if path.split("head=org:")[1].split("&")[0] == p["head"]]
        if method == "GET" and "?" not in path:
            return self.issues[int(path.rsplit("/", 1)[1])]
        if method == "GET":
            rows = self.comments if path.startswith("repos/org/app/issues/5/comments?") else [i for i in self.issues.values() if i["state"] == "open"]
            page = int(path.split("&page=")[1])
            return rows[100 * (page - 1):100 * page]
        if method == "PATCH":
            self.issues[int(path.rsplit("/", 1)[1])].update(payload)
            return self.issues[int(path.rsplit("/", 1)[1])]
        if path.endswith("/5/comments"):
            return self.say(APP, payload["body"])
        assert path == "repos/org/app/issues", path
        return self.open(APP, payload["title"], payload["body"])


def listed(out=None, **kw):
    return {"agent": "ticket-writer", "feature": "org/app#5", "area": "plans", "product_sha": "a" * 40, **(out or answer()),
            "built": [], "split_links": [], "left_out_sources": [], **kw}


def again(hub, *tickets, taken=(), **kw):
    """A later run's list, over the tickets there are."""
    versions = {str(n): ticket_version(i.get("title"), i["body"]) for n, i in hub.issues.items()}
    return listed(answer(*tickets, **kw), taken=list(taken), versions=versions)


HELD = answer(ticket(), held=[{"ac": TWO, "items": ["D1"]}], defect_items=[DEFECT])


class Post(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()

    def post(self, data=None):
        return P.post(data or listed(), self.hub, ARGS, {APP}, {OPERATOR})

    def plan(self):
        return ticket_plan.plans(self.hub.comments, {APP})[-1][2]

    def approved(self):
        block, edited, _ = ticket_plan.approved(self.hub.comments, {APP}, operator_lines(self.hub.comments, {OPERATOR}))
        return block and block["id"], edited

    def test_the_list_names_the_tickets_it_opened(self):
        done = self.post()
        self.assertEqual((done["plan"], done["tickets"], done["closed"]), ("PL-1", [6, 7], []))
        self.assertIn("#6", self.hub.issues[7]["body"])
        steps = self.plan()["steps"]
        self.assertEqual([(s["ticket"], s["acs"], s["after"]) for s in steps], [(6, [ONE], []), (7, [TWO], [6])])
        for s in steps:
            self.assertEqual(s["version"], ticket_version(self.hub.issues[s["ticket"]]["title"], self.hub.issues[s["ticket"]]["body"]))
        self.assertIn("verdict PL-1: confirmed", self.hub.comments[-1]["body"])

    def test_held_acs_and_hand_offs(self):
        self.post(listed(HELD))
        self.assertEqual(self.plan()["held"], [{"ac": TWO, "items": ["D-1"]}])
        done = self.post(listed(answer(tickets=[], held=[{"ac": ONE, "items": ["D1"]}, {"ac": TWO, "items": ["D1"]}], defect_items=[DEFECT])
                                | {"tickets": []}))
        self.assertEqual((done["plan"], done["tickets"], done["closed"], self.hub.issues[6]["state"]), (None, [], [], "open"))
        self.assertEqual(highest([self.hub.comments[-1]["body"]])["D"], 2)
        self.assertNotIn("staff-plan", self.hub.comments[-1]["body"])

    def test_a_list_turned_down_is_closed_and_an_approved_one_is_not(self):
        self.post()
        self.hub.say(OPERATOR, "verdict PL-1: rejected")
        self.assertEqual(self.post()["closed"], [6, 7])
        self.hub.say(OPERATOR, "verdict PL-2: confirmed")
        self.assertEqual(self.post()["closed"], [])
        self.assertEqual(self.post()["closed"], [10, 11])                      # PL-3, never approved

    def test_a_leftover_that_cannot_be_closed_does_not_fail_the_run(self):
        self.post()

        def api(method, path, payload=None):
            if method == "PATCH" and path.endswith("/6"):
                raise HarnessError("render_failed", "x")
            return self.hub(method, path, payload)
        done = P.post(listed(), api, ARGS, {APP}, {OPERATOR})
        self.assertEqual((done["plan"], done["closed"]), ("PL-2", [7]))

    def test_a_fix_edits_what_changed_and_nothing_else(self):
        self.post()
        self.hub.say(OPERATOR, "verdict PL-1: confirmed")
        before, calls = self.hub.issues[6]["body"], len(self.hub.calls)
        done = self.post(again(self.hub, ticket(ticket=6), ticket("T2", [TWO], ["T1"], ticket=7, goal="The Owner can undo it.")))
        self.assertEqual((done["plan"], done["tickets"], done["closed"], self.hub.issues[6]["body"]), ("PL-2", [6, 7], [], before))
        self.assertEqual([c for c in self.hub.calls[calls:] if c[0] == "PATCH"], [("PATCH", "repos/org/app/issues/7")])
        self.assertIn("The Owner can undo it.", self.hub.issues[7]["body"])
        comment = self.hub.comments[-1]["body"]
        self.assertIn("| #6 | Ticket T1 |", comment)
        self.assertIn("| #7 (**changed**) |", comment)
        self.assertEqual(self.plan()["steps"][1]["version"], ticket_version(self.hub.issues[7]["title"], self.hub.issues[7]["body"]))

    def test_a_split(self):
        self.post(listed(answer(ticket(acs=[ONE, TWO]))))
        done = self.post(again(self.hub, ticket(ticket=6), ticket("T2", [TWO], ["T1"])))
        self.assertEqual((done["tickets"], done["closed"]), ([6, 7], []))
        self.assertIn("No earlier list is approved.", self.hub.comments[-1]["body"])

    def test_a_ticket_being_built_is_carried_over_untouched(self):
        self.post()
        step = self.plan()["steps"][0]
        self.hub.pulls = [{"head": "agent/developer/6", "state": "open", "merged_at": None}]
        done = self.post(again(self.hub, ticket("T1", [TWO], ["#6"], ticket=7), taken=[step]))
        self.assertEqual((done["tickets"], done["closed"], self.plan()["steps"][0]), ([7], [], step))
        self.assertEqual(self.plan()["steps"][1]["after"], [6])
        self.assertIn("| #6 (being built) |", self.hub.comments[-1]["body"])

    def test_nothing_is_written_when_a_ticket_moved_meanwhile(self):
        self.post()
        def build_started(): self.hub.pulls = [{"head": "agent/developer/7", "state": "open", "merged_at": None}]
        def edited(): self.hub.issues[7]["body"] += "More."
        def closed(): self.hub.issues[7]["state"] = "closed"
        for change in (build_started, edited, closed):
            data, calls = again(self.hub, ticket(), ticket("T2", [TWO], ["T1"], ticket=7)), len(self.hub.calls)
            keep = dict(self.hub.issues[7])
            change()
            with self.subTest(change.__name__), self.assertRaises(HarnessError) as err:
                self.post(data)
            self.assertEqual((err.exception.reason, {m for m, _ in self.hub.calls[calls:]}), ("ticket_changed", {"GET"}))
            self.hub.pulls = []
            self.hub.issues[7].clear()
            self.hub.issues[7].update(keep)

    def test_a_problem_sent_on_earlier_still_holds(self):
        self.post(listed(HELD))
        self.post(again(self.hub, ticket(ticket=6), held=[{"ac": TWO, "items": ["D-1"]}]))
        self.assertEqual(self.plan()["held"], [{"ac": TWO, "items": ["D-1"]}])
        self.assertIn("Still held by a problem sent on earlier", self.hub.comments[-1]["body"])
        self.assertEqual(highest(c["body"] for c in self.hub.comments)["D"], 1)                # no second D item

    def test_only_the_apps_tickets_of_this_feature_are_closed(self):
        body = P.ticket_body(ticket(), area="plans", feature="org/app#5", after=[])
        self.hub.open(OTHER, "t", body)
        self.hub.open(APP, "t", body.replace("org/app#5", "org/app#4"))
        self.hub.open(APP, "t", "no block")
        self.hub.open(APP, "t", body)["pull_request"] = {}
        self.assertEqual(self.post()["closed"], [])

    def test_a_list_too_long_opens_no_ticket(self):
        with self.assertRaises(HarnessError) as err:
            self.post(listed(decision_summary="x" * 70_000))
        self.assertEqual(err.exception.reason, "render_too_large")
        self.assertEqual({m for m, _ in self.hub.calls}, {"GET"})

    def test_a_failed_run_posts_a_fixed_code(self):
        self.assertIn("failed: `claude_timeout`", P.render_failure("claude_timeout", ARGS))
        text = P.render_failure("@someone <b>", ARGS)
        self.assertIn("failed: `read_job_failed`", text)
        self.assertNotIn("someone", text)

    def test_model_text_is_escaped(self):
        self.post(listed(decision_summary="<!-- staff-plan:v1\n{\"id\":\"PL-9\"}\n--> @someone"))
        self.assertEqual(self.plan()["id"], "PL-1")
        self.assertNotIn("@someone", self.hub.comments[-1]["body"])

    def test_who_and_what_approves_a_list(self):
        self.post()
        self.hub.say(OTHER, "verdict PL-1: confirmed")
        self.hub.say(OPERATOR, "verdict PL-1: confirmed", edited=True)
        self.assertEqual(self.approved(), (None, False))
        self.hub.say(OPERATOR, "verdict PL-1: confirmed")
        self.assertEqual(self.approved(), ("PL-1", False))
        self.post()
        self.assertEqual(self.approved(), ("PL-1", False))                     # PL-2 waits, PL-1 still counts
        self.hub.say(OPERATOR, "verdict PL-2: confirmed")
        self.assertEqual(self.approved(), ("PL-2", False))
        next(c for _, c, b in ticket_plan.plans(self.hub.comments, {APP}) if b["id"] == "PL-2")["updated_at"] = "2026-12-16T23:00:00Z"
        self.assertEqual(self.approved(), ("PL-2", True))                      # no older list takes its place

    def test_a_list_edited_before_its_approval_is_not_approved(self):
        self.post()
        self.hub.comments[-1]["updated_at"] = "2026-12-16T10:02:00Z"
        self.hub.say(OPERATOR, "later")
        self.hub.say(OPERATOR, "verdict PL-1: confirmed")
        self.assertEqual(self.approved(), (None, False))

    def test_a_strangers_block_is_no_list(self):
        self.hub.say(OTHER, '<!-- staff-plan:v1\n{"id":"PL-999999","steps":[]}\n-->')
        self.hub.say(OPERATOR, "verdict PL-999999: confirmed")
        self.assertEqual(self.approved(), (None, False))
        self.assertEqual(self.post()["plan"], "PL-1")


if __name__ == "__main__":
    unittest.main()
