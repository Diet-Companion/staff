"""The start gate (S-DEV-051, S-GEN-085): which ticket a Developer build may start on."""
import base64
import copy
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import render_ticket_review as V
import start_gate as G
import ticket_review as T
from common import HarnessError
from ticket_list import TICKET_TAG
from ticket_plan import PLAN_TAG
from render_comment import hidden_block
from test_review_selection import BODY
from test_ticket_review import ARGS, Reviewed, finding

OPERATOR, REVIEWER, APP = 7, 9, 900
T0, T1, T2, T3, T4, T5 = (f"2026-01-01T0{n}:00:00Z" for n in range(6))


def label(at=T1, actor=OPERATOR, name=G.LABEL):
    return {"event": "labeled", "created_at": at, "actor": {"id": actor}, "label": {"name": name}}


def says(text, at=T3, user=OPERATOR, **kw):
    return {"user": {"id": user, "type": "User"}, "created_at": at, "updated_at": at, "body": text, **kw}


class Gate(Reviewed):
    def setUp(self):
        super().setUp()
        self.issue = {"number": 5, "title": "Plan", "body": BODY, "state": "open", "labels": [{"name": G.LABEL}]}
        self.meta["ticket_version"] = T.ticket_version("Plan", BODY)
        self.blocker = finding()
        self.fid = self.check(self.blocker)[0]["findings"][0]["finding_id"]
        self.reject = f"verdict {self.fid}: rejected"

    def review(self, *findings, at=T2, meta=None):
        keep, self.meta = self.meta, meta or self.meta
        text = V.render_review(self.check(*findings)[0], ARGS)
        self.meta = keep
        return {"user": {"id": REVIEWER, "type": "Bot"}, "created_at": at, "updated_at": at, "body": text}

    def old_meta(self, **changed):
        """A review of an earlier version, whose sources read differently where `changed` says so."""
        meta = copy.deepcopy(self.meta)
        meta["ticket_version"] = "0" * 64
        meta["scope"].update({k.replace("__", "/"): v for k, v in changed.items()})
        return meta

    def gate(self, *comments, events=None, edited=None, stages=None, scope_at=None, lists=None, **issue):
        return G.decide({**self.issue, **issue}, [label()] if events is None else events, list(comments), edited,
                        product_dir=self.dir, areas=["plans"], stages=stages or {}, operator_ids={OPERATOR}, reviewer_ids={REVIEWER},
                        scope_at=scope_at or (lambda at: self.meta["scope"]), **(lists or {}))

    def holds(self, *reasons, on=(), **kw):
        result = self.gate(*on, **kw)
        self.assertEqual((result["start"], result["reasons"]), (not reasons, list(reasons)))
        return result


class Approval(Gate):
    def test_a_labelled_and_reviewed_ticket_starts(self):
        self.assertFalse(self.holds(on=[self.review()])["go_ahead"])

    def test_the_label_must_be_an_operators_and_still_there(self):
        for kw in ({"events": []}, {"events": [label(actor=8)]}, {"events": [label(name="dev:fix")]}, {"labels": []},
                   {"events": [label(), label(at=T2, actor=8)]}):
            with self.subTest(kw):
                self.holds("not_approved", on=[self.review()], **kw)

    def test_an_edit_after_the_label(self):
        renamed = {"event": "renamed", "created_at": T2}
        self.holds("edited_after_approval", on=[self.review()], edited=T2)
        self.holds("edited_after_approval", on=[self.review()], edited=T1)          # the same second: unknown order
        self.holds("edited_after_approval", on=[self.review()], events=[label(), renamed])
        self.holds(on=[self.review()], edited=T0)
        self.holds(on=[self.review()], events=[label(), renamed, label(at=T3)])     # applied again

    def test_only_the_areas_own_stage_switches_list_mode_on(self):
        self.holds("not_listed", on=[self.review()], stages={"ticket-writer": {"plans": 1}})
        self.holds(on=[self.review()], stages={"ticket-writer": {"other": 1}, "developer": {"plans": 2}})

    def test_an_approval_from_before_the_area_left_list_mode(self):
        self.holds("approval_lapsed", on=[self.review()], lists={"switched_at": lambda area: T1})
        self.holds(on=[self.review()], lists={"switched_at": lambda area: T0})

    def test_only_an_open_ticket(self):
        for kw in ({"state": "closed"}, {"pull_request": {}}):
            with self.assertRaises(HarnessError):
                self.gate(self.review(), **kw)


class Lists(Gate):
    """List mode (S-GEN-084): the approved list on the feature's ticket, #3, decides."""
    def setUp(self):
        super().setUp()
        self.issue.update(user={"id": APP, "type": "Bot"}, body=BODY + "\n" + hidden_block(TICKET_TAG, {"schema": TICKET_TAG, "feature": "org/app#3"}))
        self.version = self.meta["ticket_version"] = T.ticket_version("Plan", self.issue["body"])

    def plan(self, n=1, at=T1, user=APP, edited=None, ticket=5, version=None, after=()):
        block = hidden_block(PLAN_TAG, {"schema": PLAN_TAG, "id": f"PL-{n}", "steps": [{"ticket": ticket, "version": version or self.version, "after": list(after)}]})
        return {"user": {"id": user, "type": "Bot"}, "created_at": at, "updated_at": edited or at, "body": block}

    def listed(self, *reasons, thread=None, switched=None, done=(), **kw):
        thread = [self.plan(), says("verdict PL-1: confirmed", at=T2)] if thread is None else thread
        lists = {"repo": "org/app", "app_ids": {APP}, "switched_at": lambda area: switched, "comments_of": {3: thread}.__getitem__,
                 "merged": lambda n: n in done}
        # No `dev:implement` event: in list mode the label approves nothing.
        self.holds(*reasons, on=[self.review()], events=[], stages={"ticket-writer": {"plans": 1}}, lists=lists, **kw)

    def test_an_approved_list_starts_its_ticket(self):
        self.listed()

    def test_without_an_approval(self):
        for thread in ([], [self.plan()], [self.plan(), says("verdict PL-1: rejected")], [self.plan(), says("verdict PL-1: confirmed", user=8)],
                       [self.plan(user=8), says("verdict PL-1: confirmed")], [self.plan(), says("verdict PL-1: confirmed", at=T0)],
                       [self.plan(), says("verdict PL-1: confirmed", updated_at=T4)]):
            self.listed("not_approved", thread=thread)

    def test_the_latest_approved_list_decides(self):
        first = [self.plan(), says("verdict PL-1: confirmed", at=T2)]
        self.listed(thread=[*first, self.plan(2, at=T3, ticket=6)])                      # PL-2 waits for its approval
        self.listed("not_listed", thread=[*first, self.plan(2, at=T3, ticket=6), says("verdict PL-2: confirmed", at=T4)])
        self.listed(thread=[*first, self.plan(2, at=T3, ticket=6), says("verdict PL-2: rejected", at=T4)])

    def test_an_edited_list_or_ticket(self):
        confirm = says("verdict PL-1: confirmed", at=T2)
        self.listed("list_edited", thread=[self.plan(edited=T4), confirm])
        self.listed("not_approved", thread=[self.plan(edited=T2), confirm])
        self.listed("edited_after_approval", thread=[self.plan(version="0" * 64), confirm])
        self.listed("edited_after_approval", "no_review", title="Another plan")

    def test_its_order(self):
        thread = [self.plan(after=[4, 6]), says("verdict PL-1: confirmed", at=T2)]
        self.listed("not_in_order", thread=thread, done=[4])
        self.listed(thread=thread, done=[4, 6])

    def test_an_approval_from_before_list_mode_was_switched_on(self):
        self.listed("approval_lapsed", switched=T2)
        self.listed(switched=T1)

    def test_a_ticket_nobody_listed(self):
        self.listed("not_listed", user={"id": 8, "type": "User"})
        for body in (BODY, self.issue["body"].replace("org/app#3", "eve/app#3"), self.issue["body"] * 2):
            self.meta["ticket_version"] = T.ticket_version("Plan", body)
            self.listed("not_listed", body=body)


class Review(Gate):
    def test_no_review_or_an_outdated_one(self):
        self.holds("no_review")
        self.holds("no_review", on=[self.review(meta=self.old_meta())])
        self.holds("no_review", on=[self.review()], body=BODY + "More.")

    def test_a_blocker_holds_and_smaller_findings_do_not(self):
        self.assertEqual(self.holds("open_blocker", on=[self.review(self.blocker)])["open_blockers"], [self.fid])
        self.holds(on=[self.review(finding("TR-5", "missing", "minor", ()))])

    def test_the_latest_review_decides(self):
        self.holds(on=[self.review(self.blocker), self.review(at=T3)])
        self.holds("open_blocker", on=[self.review(), self.review(self.blocker, at=T3)])


class Verdicts(Gate):
    def test_a_rejected_blocker(self):
        found = self.review(self.blocker)
        self.holds(on=[found, says(self.reject)])
        self.holds(on=[found, says("Not so.\n" + self.reject + "\nIt is fine.")])

    def test_an_answered_blocker(self):
        answer = self.reject.replace("rejected", "answered")
        self.holds(on=[self.review(self.blocker), says("The limit is 500 characters.\n" + answer)])
        self.holds("open_blocker", on=[self.review(self.blocker), says(answer, user=8)])
        self.holds("open_blocker", on=[self.review(self.blocker), says(answer), says(self.reject.replace("rejected", "confirmed"), at=T4)])

    def test_who_and_how(self):
        found = self.review(self.blocker)
        for name, comment in {"not an operator": says(self.reject, user=8), "edited": says(self.reject, updated_at=T4),
                              "a bot": says(self.reject, user=REVIEWER), "quoted": says("> " + self.reject),
                              "confirmed": says(self.reject.replace("rejected", "confirmed")),
                              "before the review": says(self.reject, at=T1),
                              "another finding": says(self.reject.replace("TR-1", "TR-2"))}.items():
            with self.subTest(name):
                self.holds("open_blocker", on=[found, comment])

    def test_the_latest_verdict_stands(self):
        confirm = self.reject.replace("rejected", "confirmed")
        self.holds("open_blocker", on=[self.review(self.blocker), says(self.reject), says(confirm, at=T4)])
        self.holds(on=[self.review(self.blocker), says(confirm), says(self.reject, at=T4)])

    def test_it_holds_in_a_later_review_while_the_source_is_the_same(self):
        later = self.review(self.blocker, at=T4)
        self.holds(on=[self.review(self.blocker, meta=self.old_meta()), says(self.reject), later])
        cited = self.check(self.blocker)[0]["findings"][0]["cited_ids"][0]
        meta = self.old_meta()
        meta["scope"][cited.split("/C-")[0]] = "0" * 64
        self.holds("open_blocker", on=[self.review(self.blocker, meta=meta), says(self.reject), later])

    def test_a_replaced_interface_version_with_the_same_text(self):
        known = {"IF-001@1.11.0": "a", "REQ-001/AC-001": "b"}
        about = lambda v: {"id": f"TR-1|IF-001@{v}", "checklist_id": "TR-1", "severity": "blocker", "cited_ids": [f"IF-001@{v}"]}
        old = lambda rev: {"findings": [about("1.10.0")], "read": [{"id": "IF-001@1.10.0", "rev": rev}]}
        for rev, value in (("a", "rejected"), ("z", None)):
            lines = [(T3, "verdict TR-1|IF-001@1.10.0: rejected")]
            self.assertEqual(G.judged([(T2, old(rev))], lines, G.by_source(known), {}, about("1.11.0")), value)


class GoAhead(Gate):
    def test_it_releases_the_review(self):
        for on in ([], [self.review(self.blocker)], [self.review(meta=self.old_meta())]):
            self.assertTrue(self.holds(on=[*on, says("Looks fine.\nGo ahead")])["go_ahead"])

    def test_it_releases_nothing_else(self):
        self.holds("not_approved", on=[says("go ahead")], events=[])
        self.holds("not_listed", on=[says("go ahead")], stages={"ticket-writer": {"plans": 1}})

    def test_who_and_how(self):
        for name, comment in {"not an operator": says("go ahead", user=8), "edited": says("go ahead", updated_at=T4),
                              "part of a line": says("go ahead with the rest"), "quoted": says("> go ahead")}.items():
            with self.subTest(name):
                self.holds("no_review", on=[comment])

    def test_a_change_after_it(self):
        scope = self.meta["scope"]
        self.holds("no_review", on=[says("go ahead")], edited=T4, events=[label(at=T5)])
        for name, then in {"changed": {**scope, "R-001": "0" * 64}, "added": {k: v for k, v in scope.items() if k != "ADR-001"}}.items():
            with self.subTest(name):
                self.holds("no_review", on=[says("go ahead")], scope_at=lambda at: then)
        self.holds(on=[says("go ahead")], scope_at=lambda at: {**scope, "ADR-009": "x"})    # one that went away since

    def test_a_blocker_posted_after_it(self):
        self.holds("open_blocker", on=[says("go ahead"), self.review(self.blocker, at=T4)])
        self.holds(on=[self.review(self.blocker), says("go ahead"), self.review(self.blocker, at=T4)])


class Fixup(Gate):
    """A fix-up keeps the approved text (S-DEV-047)."""
    def fixup(self, version, blocks=1, **issue):
        raw = base64.b64encode(json.dumps({"ticket_version": version}).encode()).decode()
        return G.fixup({**self.issue, **issue}, "Change.\n" + f"<!-- staff-pr-block:v1 {raw} -->\n" * blocks)

    def test_the_same_text_starts(self):
        version = T.ticket_version("Plan", BODY)
        self.assertEqual(self.fixup(version)["reasons"], [])
        for changed in ({"title": "Plans"}, {"body": BODY + "\nMore."}):
            result = self.fixup(version, **changed)
            self.assertEqual((result["start"], result["reasons"]), (False, ["ticket_changed"]))
        self.assertEqual(self.fixup(None)["reasons"], ["ticket_changed"])

    def test_what_it_cannot_read(self):
        version = T.ticket_version("Plan", BODY)
        for kw in ({"blocks": 0}, {"blocks": 2}, {"state": "closed"}):
            with self.assertRaises(HarnessError):
                self.fixup(version, **kw)


class Sorting(Gate):
    """Which runs need the gate at all (S-DEV-047)."""
    def sort(self, *pulls, **issue):
        return G.sort_run({**self.issue, "user": {"login": "boss"}, **issue}, list(pulls), {"boss"})

    def test_other_work_has_no_gate(self):
        for issue in ({"labels": [{"name": "dev:fix"}]}, {"labels": [{"name": "dev:bootstrap"}]},
                      {"body": "Area: plans\nKind: refactor\n"}):
            self.assertTrue(self.sort(**issue)["start"])
        # Someone else's ticket can't call itself a refactor to skip the gate.
        self.assertIsNone(self.sort(body="Kind: refactor\n", user={"login": "eve"}))

    def test_the_ticket_writers_ticket_is_always_a_gated_build(self):
        app, entry = {"id": APP, "login": "planner[bot]"}, {"areas": {"plans": {}}}
        blockers = lambda **kw: G.readiness_of({**self.issue, "user": app, **kw}, {"boss"}, self.dir, ["plans"], entry, {APP})["readiness"]["blockers"]
        self.assertEqual(blockers(), [])
        self.assertEqual(blockers(body=BODY + "\nKind: refactor\n"), ["a ticket from the ticket writer can only be a build, with no kind line"])
        self.assertIsNone(self.sort(body=BODY + "\nKind: refactor\n", user=app))
        self.assertIn("the ticket was not opened by an operator (S-BA-015)", G.readiness_of({**self.issue, "user": app}, {"boss"}, self.dir, ["plans"], entry)["readiness"]["blockers"])

    def test_a_build_with_a_pr(self):
        raw = base64.b64encode(json.dumps({"ticket_version": T.ticket_version("Plan", BODY)}).encode()).decode()
        still_open = {"state": "open", "merged_at": None, "body": f"<!-- staff-pr-block:v1 {raw} -->"}
        merged, closed = {"state": "closed", "merged_at": T1}, {"state": "closed", "merged_at": None}
        self.assertTrue(self.sort(still_open, closed)["start"])
        self.assertEqual(self.sort(still_open, title="Other")["reasons"], ["ticket_changed"])
        self.assertEqual(self.sort(merged)["reasons"], ["taken"])
        self.assertIsNone(self.sort(closed))
        self.assertIsNone(self.sort())

    def test_readiness(self):
        issue = {**self.issue, "user": {"login": "boss"}}
        entry = {"areas": {"plans": {}}}
        ready = G.readiness_of(issue, {"boss"}, self.dir, ["plans"], entry)["readiness"]
        self.assertEqual(ready["blockers"], [])
        blockers = G.readiness_of({**issue, "body": BODY.replace("AC-002", "AC-999")}, {"boss"}, self.dir, ["plans"], entry)["readiness"]["blockers"]
        self.assertEqual(blockers, ["REQ-001/AC-999 is retired or does not exist"])
        self.assertIn("- REQ-001/AC-999 is retired", G.waiting_comment(blockers))
        self.assertNotIn("@boss", G.waiting_comment(["@boss"]))


class History(Gate):
    """`go ahead` against a real clone."""
    def git(self, *args, at=None):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@example.invalid", **({"GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": at} if at else {})}
        subprocess.run(["git", "-C", self.dir, *args], check=True, capture_output=True, env=env)

    def test_the_sources_of_that_time(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "one", at=T1)
        path = os.path.join(self.dir, "knowledge/rules/plans/R-001.md")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace("Only today", "Any day"))
        self.git("commit", "-qam", "two", at=T3)
        at = G.scope_before(self.dir, "Plan", BODY, ["plans"])
        now = G.sources(self.dir, "Plan", BODY, ["plans"])[0]
        self.assertEqual(at(T0), {})
        self.assertEqual({k for k in now if at(T2)[k] != now[k]}, {"R-001"})
        self.assertEqual(at(T3), at(T2))                                # the same second: not yet seen, so a hold
        self.assertEqual(at(T4), now)
        self.holds("no_review", on=[says("go ahead", at=T2)], scope_at=at)
        self.holds(on=[says("go ahead", at=T4)], scope_at=at)


    def test_when_list_mode_was_switched(self):
        path, switched = os.path.join(self.dir, ".staff/stages.yml"), G.list_mode_switch(self.dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)

        def commit(text, at):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.git("add", "-A")
            self.git("commit", "-qm", "stages", at=at)

        self.git("init", "-q")
        commit("stages:\n  developer:\n    plans: 1\n", T0)
        self.assertIsNone(switched("plans"))
        commit("stages:\n  developer:\n    plans: 1\n  ticket-writer:\n    plans: 1\n", T1)
        commit("stages:\n  developer:\n    plans: 2\n  ticket-writer:\n    plans: 1\n", T2)
        self.assertEqual((switched("plans"), switched("other")), (T1, None))
        commit("stages:\n  developer:\n    plans: 2\n", T3)
        self.assertEqual(switched("plans"), T3)


class Command(Gate):
    def test_what_it_cannot_read_is_a_hold(self):
        out = os.path.join(self.dir, "gate.json")
        env = {**os.environ, "PATH": "/nonexistent", "GITHUB_OUTPUT": os.path.join(self.dir, "gh")}
        harness = os.path.dirname(os.path.abspath(G.__file__))
        p = subprocess.run([sys.executable, os.path.join(harness, "start_gate.py"), "--repo", "org/app", "--issue", "5", "--product-dir", self.dir,
                            "--operators", "x", "--identities", "x", "--areas", "x", "--stages", "x", "--code-map-schema", "x", "--out", out], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(env["GITHUB_OUTPUT"], encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "start=false\nreasons=check_error\nticket_version=\n")


del Reviewed
if __name__ == "__main__":
    unittest.main()
