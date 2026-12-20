"""close_feature.py: a feature's ticket closes once every ticket of its approved list is closed as completed."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import close_feature as C
import post_tickets as P
from test_post_tickets import APP, ARGS, OPERATOR, OTHER, Hub, listed

REPO = "org/app"


class Hub2(Hub):
    def done(self, n, reason="completed"):
        self.issues[n].update(state="closed", state_reason=reason)


class CloseFeature(unittest.TestCase):
    def setUp(self):
        self.hub = Hub2()
        self.tickets = P.post(listed(), self.hub, ARGS, {APP}, {OPERATOR})["tickets"]
        self.assertEqual(len(self.tickets), 2)

    def decide(self, n):
        return C.decide(self.hub, REPO, n, {APP}, {OPERATOR})

    def approve(self):
        self.hub.say(OPERATOR, "verdict PL-1: confirmed\n\n_Relayed._")

    def test_the_feature_closes_when_its_last_listed_ticket_closes(self):
        self.approve()
        first, second = self.tickets
        self.hub.pulls.append({"head": f"agent/developer/{first}", "number": 77, "merged_at": "2026-12-16T12:00:00Z"})
        self.hub.pulls.append({"head": f"agent/developer/{first}", "number": 76, "merged_at": None})
        self.hub.done(first)
        self.assertEqual(self.decide(first)["reason"], "tickets_open")
        self.hub.done(second)
        decision = self.decide(second)
        self.assertEqual((decision["close"], decision["reason"], decision["feature"], decision["tickets"]),
                         (True, "closed", 5, [first, second]))
        self.assertIn(f"- #{first}, built by #77\n", decision["comment"])
        self.assertIn(f"- #{second}, closed with no merged Developer PR\n", decision["comment"])
        self.assertIn("approved list PL-1", decision["comment"])
        C.close(self.hub, REPO, decision)
        self.assertEqual((self.hub.issues[5]["state"], self.hub.issues[5]["state_reason"]), ("closed", "completed"))
        self.assertEqual(self.hub.comments[-1]["body"], decision["comment"])
        # A later close of another ticket finds the feature closed and does nothing.
        self.assertEqual(self.decide(first)["reason"], "feature_not_open")

    def test_a_ticket_closed_as_not_planned_leaves_the_feature_open(self):
        self.approve()
        self.hub.done(self.tickets[0], "not_planned")
        self.hub.done(self.tickets[1])
        self.assertEqual(self.decide(self.tickets[1])["reason"], "tickets_not_planned")

    def test_without_an_approved_list_nothing_closes(self):
        for n in self.tickets:
            self.hub.done(n)
        self.assertEqual(self.decide(self.tickets[1])["reason"], "no_approved_list")
        self.hub.say(OTHER, "verdict PL-1: confirmed")          # not an operator
        self.assertEqual(self.decide(self.tickets[1])["reason"], "no_approved_list")

    def test_an_edited_list_comment_holds(self):
        self.approve()
        listing = next(c for c in self.hub.comments if c["user"]["id"] == APP)
        listing["updated_at"] = "2026-12-16T12:59:00Z"
        for n in self.tickets:
            self.hub.done(n)
        self.assertEqual(self.decide(self.tickets[1])["reason"], "list_edited")

    def test_only_the_apps_own_closed_tickets_count(self):
        self.approve()
        for n in self.tickets:
            self.hub.done(n)
        forged = self.hub.open(OTHER, "Forged", self.hub.issues[self.tickets[0]]["body"])
        self.hub.done(forged["number"])
        self.assertEqual(self.decide(forged["number"])["reason"], "not_a_listed_ticket")
        self.assertEqual(self.decide(5)["reason"], "not_a_listed_ticket")         # the feature itself
        self.hub.issues[self.tickets[0]]["state"] = "open"                         # reopened since the event
        self.assertEqual(self.decide(self.tickets[0])["reason"], "not_a_listed_ticket")

    def test_a_ticket_not_in_the_approved_list_changes_nothing(self):
        self.approve()
        extra = self.hub.open(APP, "Extra", self.hub.issues[self.tickets[0]]["body"])
        for n in self.tickets + [extra["number"]]:
            self.hub.done(n)
        self.assertEqual(self.decide(extra["number"])["reason"], "not_in_list")


    def test_the_close_mode_acts_only_on_a_decision_to_close(self):
        self.approve()
        for n in self.tickets:
            self.hub.done(n)
        decision = self.decide(self.tickets[1])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "decision.json")
            for close, state in ((False, "open"), (True, "closed")):
                with open(path, "w") as fh:
                    json.dump({**decision, "close": close}, fh)
                argv = ["close_feature.py", "close", "--repo", REPO, "--decision", path]
                with mock.patch.object(C, "gh", self.hub), mock.patch.object(sys, "argv", argv):
                    C.main()
                self.assertEqual(self.hub.issues[5]["state"], state)

if __name__ == "__main__":
    unittest.main()
