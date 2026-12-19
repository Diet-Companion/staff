"""reviewer/ticket (S-BA-065 to -069, S-GEN-085). Input: the ticket's version, the decisions it cites, the meta file and
the size cap. Output: what base code sets itself, what it refuses, and the comment with its block."""
import argparse
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import append_run_log
import prepare_agent
import render_ticket_review as V
import run_record
import ticket_plan as P
import ticket_review as T
from experience_report import CodeLists
from validate_output import check_schema
from verdict_record import ITEM_ID, REVIEW_BLOCK, verdict_lines
from common import HarnessError, load_json
from contract import load_identities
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


STAFF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCHEMA = load_json(os.path.join(STAFF, "plugins/staff-review/schemas/ticket-review-output.schema.json"), "agent_invalid")
ARGS = argparse.Namespace(run_id="1-1", run_url="", stage=1, model="m", staff_sha="b" * 40)


def finding(item="TR-1", classification="constraint", severity="blocker", cited=("ADR-001/C-001",), text="It can't be met", **kw):
    return {"checklist_id": item, "classification": classification, "severity": severity, "location": "REQ-001/AC-001",
            "text": text, "rewording": None, "cited_ids": list(cited), **kw}


class Reviewed(Selection):
    def setUp(self):
        super().setUp()
        self.select()
        issue = {"number": 5, "title": "Plan", "body": BODY, "state": "open"}
        _, self.meta = T.build(issue, self.dir, repo=REPO, operators={"boss"}, areas=["plans"], run_id="1-1", trigger="dispatch",
                               product_sha="a" * 40, fetch_issue_comments=None, fetch_comment=None)

    def check(self, *findings, verdict="ready", **kw):
        out = {"verdict": verdict, "findings": list(findings), "read": sorted(self.meta["scope"]),
               "operations_checked": [{"ac": "REQ-001/AC-001", "names": ["savePlan"]}, {"ac": "REQ-001/AC-002", "names": []}], **kw}
        check_schema(out, SCHEMA)
        return T.check(out, self.meta, T.selection.load_records(self.dir))

    def refused(self, *findings):
        with self.assertRaises(HarnessError) as err:
            self.check(*findings)
        return err.exception.reason


class Output(Reviewed):
    def test_a_clean_review(self):
        data, corrected = self.check()
        self.assertEqual((data["verdict"], data["findings"], data["missing"], data["not_checked"]), ("ready", [], [], []))
        self.assertEqual(data["ticket_version"], T.ticket_version("Plan", BODY))
        self.assertEqual({r["id"]: r["rev"] for r in data["read"]}, self.meta["scope"])
        self.assertFalse(any(corrected.values()))

    def test_the_verdict_follows_the_findings(self):
        self.assertEqual(self.check(finding())[0]["verdict"], "not_ready")
        data, corrected = self.check(finding(severity="major"), verdict="not_ready")
        self.assertEqual((data["verdict"], corrected["verdict_corrected"]), ("ready", True))

    def test_what_was_not_read_is_listed(self):
        data, corrected = self.check(read=["REQ-001/AC-001", "ADR-999", "ADR-002/C-001"])
        self.assertEqual(data["missing"], ["ADR-001", "ADR-006", "IF-001@1.10.0", "R-001", "REQ-001/AC-002"])
        self.assertEqual([r["id"] for r in data["read"]], ["ADR-002/C-001", "REQ-001/AC-001"])
        self.assertEqual(corrected["read_unverified"], 1)

    def test_a_blocker_rests_on_a_live_source(self):
        self.assertEqual(self.refused(finding(cited=())), "schema_invalid")
        for cited in ("ADR-999", "ADR-001/C-009", "ADR-001/C-002", "ADR-005", "REQ-001/AC-003", "R-009", "IF-001@9.0.0", "IF-001@2.0.0"):
            with self.subTest(cited=cited):  # C-002 belongs to a rejected option; 2.0.0 is a draft
                self.assertEqual(self.refused(finding(cited=(cited,))), "unknown_reference")
        data, corrected = self.check(finding(cited=("ADR-999", "ADR-001")), finding(severity="minor", cited=("ADR-999",)))
        self.assertEqual([f["cited_ids"] for f in data["findings"]], [["ADR-001"], []])
        self.assertEqual(corrected["cited_ids_dropped"], 2)

    def test_the_schema_holds_the_items_to_their_codes(self):
        self.assertEqual(self.refused(finding(classification="missing")), "schema_invalid")
        self.assertEqual(self.refused(finding("TR-4", "solution_named")), "schema_invalid")  # never a blocker by itself
        lists = CodeLists(os.path.join(STAFF, "plugins"))
        listed = next(d for d in lists.lists if d["plugin"] == "staff-review")["checklists"]["reviewer/ticket"]["items"]
        codes = {b["if"]["properties"]["checklist_id"]["const"]: b["then"]["properties"]["classification"]
                 for b in SCHEMA["$defs"]["finding"]["allOf"][1:]}
        self.assertEqual({k: v.get("enum") or [v["const"]] for k, v in codes.items()}, {k: list(v["classifications"]) for k, v in listed.items()})

    def test_the_same_finding_is_joined(self):
        data, corrected = self.check(
            finding(severity="minor", classification="interface", cited=("IF-001@1.0.0", "R-001"), text="one"),
            finding("TR-2", "rule", "major", ("R-001",), "two"),
            finding(cited=("R-001", "IF-001@1.9.0"), text="three"))             # 1.0.0 reads as 1.9.0
        self.assertEqual([(f["finding_id"], f["severity"], [p["text"] for p in f["parts"]]) for f in data["findings"]],
                         [("TR-1|IF-001@1.9.0,R-001", "blocker", ["one", "three"]), ("TR-2|R-001", "major", ["two"])])
        self.assertEqual((data["findings"][0]["classification"], corrected["findings_joined"]), ("constraint", 1))

    def test_finding_ids(self):
        self.assertEqual(self.check(finding(cited=("ADR-001", "ADR-001/C-001")))[0]["findings"][0]["finding_id"], "TR-1|ADR-001/C-001")
        uncited = [finding("TR-5", "missing", "minor", (), location=loc) for loc in ("The  Save line", "the save line", "Other")]
        got = [f["finding_id"] for f in self.check(*uncited)[0]["findings"]]
        self.assertEqual(len(got), 2)
        long = finding(cited=[f"REQ-{n}/AC-100" for n in range(100, 108)])["cited_ids"]
        for fid in [*got, T.finding_id("TR-1", long, "")]:
            self.assertTrue(ITEM_ID.match(fid), fid)

    def test_operations(self):
        data, corrected = self.check(operations_checked=[{"ac": "REQ-001/AC-001", "names": ["savePlan", "gone"]},
                                                         {"ac": "REQ-009/AC-001", "names": ["ping"]}])
        self.assertEqual(data["operations_checked"], [{"ac": "REQ-001/AC-001", "names": ["savePlan"]}])
        self.assertEqual((data["not_checked"], corrected["operations_unknown"]), (["REQ-001/AC-002"], 1))

    def test_the_command(self):
        def run(out):
            with open(os.path.join(self.dir, "e.json"), "w", encoding="utf-8") as fh:
                json.dump({"type": "result", "subtype": "success", "total_cost_usd": 0.1, "structured_output": out}, fh)
            T.check_output(argparse.Namespace(**{k: os.path.join(self.dir, f"{k[0]}.json") for k in ("envelope", "out", "result")},
                                              schema=os.path.join(STAFF, "plugins/staff-review/schemas/ticket-review-output.schema.json"),
                                              meta=os.path.join(self.dir, "m.json"), product_dir=self.dir, max_run_usd=1.0))
        with open(os.path.join(self.dir, "m.json"), "w", encoding="utf-8") as fh:
            json.dump(self.meta, fh)
        run({"verdict": "ready", "findings": [], "read": ["R-001", "R-999"], "operations_checked": []})
        result, data = (load_json(os.path.join(self.dir, f), "input_invalid") for f in ("r.json", "o.json"))
        self.assertEqual((result["ok"], result["complete"], result["refusal_codes"]), (True, False, ["ba.read_unverified"]))
        fields = run_record.role_fields(data)
        self.assertEqual((fields["artifact_type"], fields["complete"], fields["findings"]), ("ticket", False, []))
        os.remove(os.path.join(self.dir, "o.json"))
        with self.assertRaises(HarnessError):
            run({"verdict": "ready"})
        self.assertFalse(os.path.exists(os.path.join(self.dir, "o.json")))
        self.assertEqual(load_json(os.path.join(self.dir, "r.json"), "input_invalid")["reason"], "schema_invalid")


class Counting(Reviewed):
    """Which review the Developer may start on (S-GEN-085)."""
    def comment(self, *findings, block=None, **kw):
        text = V.render_review(self.check(*findings)[0], ARGS)
        for old, new in (block or {}).items():
            self.assertIn(old, text)
            text = text.replace(old, new)
        return {"user": {"id": 9}, "created_at": "t1", "updated_at": "t1", "body": text, **kw}

    def counts(self, *comments, version=None, scope=None):
        return T.counting_review(comments, {9}, version or self.meta["ticket_version"], scope or self.meta["scope"])

    def test_a_complete_review_of_this_version_counts(self):
        self.assertEqual(self.counts(self.comment())["verdict"], "ready")
        self.assertEqual(self.counts(self.comment(finding()))["verdict"], "not_ready")  # its blocker holds the start, not this

    def test_the_latest_one_is_taken(self):
        self.assertEqual(self.counts(self.comment(), self.comment(finding()))["verdict"], "not_ready")

    def test_what_does_not_count(self):
        cases = {"another account": self.comment(user={"id": 8}), "an edited comment": self.comment(updated_at="t2"),
                 "a broken block": self.comment(block={'{"agent"': '{{"agent"'}),
                 "another checklist": self.comment(block={'"agent":"reviewer/ticket"': '"agent":"reviewer/tests"'})}
        for name, comment in cases.items():
            with self.subTest(name):
                self.assertIsNone(self.counts(comment))
        self.assertIsNone(self.counts(self.comment(), version="0" * 64))
        self.assertIsNone(self.counts())

    def test_a_changed_or_added_source_outdates_it(self):
        scope = self.meta["scope"]
        self.assertIsNone(self.counts(self.comment(), scope={**scope, "ADR-001": "0" * 64}))
        self.assertIsNone(self.counts(self.comment(), scope={**scope, "ADR-007": "0" * 64}))   # a design accepted later
        fewer = {k: v for k, v in scope.items() if k != "R-001"}
        self.assertIsNotNone(self.counts(self.comment(), scope=fewer))

    def test_a_replaced_version_with_the_same_text_still_counts(self):
        scope = dict(self.meta["scope"])
        scope["IF-001@1.11.0"] = rev = scope.pop("IF-001@1.10.0")
        self.assertIsNotNone(self.counts(self.comment(), scope=scope))
        self.assertIsNone(self.counts(self.comment(), scope={**scope, "IF-001@1.11.0": rev[::-1]}))


class RunLog(Reviewed):
    def test_a_review_fits_the_ledger(self):
        args = argparse.Namespace(
            run_id="1-11", attempt=1, identity="app-reviewer", plugin="staff-review", agent="reviewer", stage=1, model="m",
            staff_sha="b" * 40, product_sha="a" * 40, trigger_type="dispatch", trigger_ref="org/app#5", input=None, reason=None,
            plugins_root=None, result=os.path.join(self.dir, "r.json"), validated=os.path.join(self.dir, "v.json"))
        for path, data in ((args.result, {"ok": True, "cost_usd": 0.1, "num_turns": 3, "duration_ms": 1000}),
                           (args.validated, self.check(finding(), finding("TR-5", "missing", "minor", ()))[0])):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
        record = run_record.build(args)
        self.assertEqual((record["area"], record["outcome"], record["role"]["complete"]), ("plans", "not_ready", True))
        self.assertIsNone(append_run_log.schema_error(dict(record, log_version=1, logged_at="2026-01-01T00:00:00Z")))


class Command(Selection):
    def test_no_input_when_a_review_counts(self):
        self.select()
        path = lambda name: os.path.join(self.dir, name)
        os.makedirs(path("c"))
        os.makedirs(path(".staff"), exist_ok=True)
        with open(path(".staff/areas.yml"), "w", encoding="utf-8") as fh:
            fh.write("areas:\n  plans:\n    paths: [x]\n")
        with open(path("i.json"), "w", encoding="utf-8") as fh:
            json.dump({"number": 5, "title": "Plan", "body": BODY, "state": "open"}, fh)
        args = argparse.Namespace(
            repo=REPO, issue=5, product_dir=self.dir, product_sha="a" * 40, operators=os.path.join(STAFF, "governance/operators.yml"),
            identities=os.path.join(STAFF, "governance/identities.yml"), areas=path(".staff/areas.yml"), run_id="1-1", trigger="dispatch",
            out=path("in.json"), meta_out=path("meta.json"), max_bytes=150_000, issue_file=path("i.json"), comments_dir=path("c"))

        def run(comments):
            with open(path("c/5.json"), "w", encoding="utf-8") as fh:
                json.dump(comments, fh)
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": path("gh")}):
                T.write_input(args)
            with open(path("gh"), encoding="utf-8") as fh:
                return fh.read().splitlines()[-2:]
        version = T.ticket_version("Plan", BODY)
        self.assertEqual(run([]), ["skip=false", f"version={version[:12]}"])
        meta = load_json(args.meta_out, "input_invalid")
        out = {"verdict": "ready", "findings": [], "read": list(meta["scope"]), "operations_checked": []}
        text = V.render_review(T.check(out, meta, T.selection.load_records(self.dir))[0], ARGS)
        reviewer = next(iter(load_identities(args.identities)["staff-review"]))
        self.assertIs(load_json(args.out, "input_invalid")["list"], False)
        os.remove(args.out)
        self.assertEqual(run([{"id": 1, "user": {"id": reviewer, "type": "Bot"}, "created_at": "t", "updated_at": "t", "body": text}])[0], "skip=true")
        self.assertFalse(os.path.exists(args.out))

        # the same ticket, opened by the ticket writer: its list comes with it
        app = next(iter(load_identities(args.identities)["staff-planning"]))
        body = f'{BODY}\n<!-- staff-ticket:v1\n{{"feature": "{REPO}#12"}}\n-->'
        with open(path("i.json"), "w", encoding="utf-8") as fh:
            json.dump({"number": 5, "title": "Plan", "body": body, "state": "open", "user": {"id": app, "type": "Bot"}}, fh)
        plan = {"id": "PL-1", "steps": [{"ticket": 5, "acs": ["REQ-001/AC-001"], "after": []}]}
        with open(path("c/12.json"), "w", encoding="utf-8") as fh:
            json.dump([{"id": 2, "user": {"id": app, "type": "Bot"}, "created_at": "t", "updated_at": "t",
                        "body": f"<!-- staff-plan:v1\n{json.dumps(plan)}\n-->"}], fh)
        self.assertEqual(run([])[0], "skip=false")
        given = load_json(args.out, "input_invalid")
        self.assertEqual((given["list"], given["sources"]["context"]["plan_block"]), (True, plan))


class ItsList(unittest.TestCase):
    """The list that a ticket of the ticket writer is compared with (TR-3)."""
    APP, BOSS = 9, 1

    def plan(self, n, *tickets, user=APP, at="t2", edited=None):
        block = {"id": f"PL-{n}", "steps": [{"ticket": t} for t in tickets]}
        return {"user": {"id": user, "type": "Bot"}, "created_at": at, "updated_at": edited or at,
                "body": f"<!-- staff-plan:v1\n{json.dumps(block)}\n-->"}

    def verdict(self, text, at):
        return {"user": {"id": self.BOSS, "type": "User"}, "created_at": at, "updated_at": at, "body": text}

    def named(self, *comments, ticket=5):
        found = P.list_naming(ticket, list(comments), {self.APP}, P.operator_lines(comments, {self.BOSS}))
        return found and found["id"]

    def test_the_approved_list_then_the_newest(self):
        approved = (self.plan(1, 5, 6), self.verdict("verdict PL-1: confirmed", "t3"))
        self.assertEqual(self.named(*approved, self.plan(2, 5, at="t4")), "PL-1")
        self.assertEqual(self.named(*approved, self.plan(2, 7, at="t4"), ticket=7), "PL-2")     # new, not approved yet
        self.assertEqual(self.named(self.plan(1, 5), self.plan(2, 5, at="t4")), "PL-2")
        self.assertIsNone(self.named(*approved, ticket=8))

    def test_lists_that_do_not_count(self):
        self.assertIsNone(self.named(self.plan(1, 5, user=3)))                       # somebody else's comment
        self.assertIsNone(self.named(self.plan(1, 5, edited="t3")))

    def test_the_feature_a_ticket_names(self):
        def feature(body, user=self.APP):
            return P.feature_of({"user": {"id": user}, "body": body}, REPO, {self.APP})
        block = '<!-- staff-ticket:v1\n{"feature": "%s"}\n-->'
        self.assertEqual(feature(block % "org/app#12"), 12)
        for body in (None, "text", block % "other/app#12", block % "org/app#x", block % "org/app#1" + block % "org/app#2"):
            self.assertIsNone(feature(body))
        self.assertIsNone(feature(block % "org/app#12", user=3))


class Comment(Reviewed):
    def render(self, *findings, **kw):
        self.data = self.check(*findings, **kw)[0]
        text = V.render_review(self.data, ARGS)
        return text, json.loads(REVIEW_BLOCK.search(text).group(1))

    def test_the_block(self):
        text, block = self.render(finding(cited=("ADR-002/C-001",)), read=[*self.meta["scope"], "ADR-002/C-001", "ADR-003/C-001"])
        self.assertEqual((block["agent"], block["target"], block["area"]), ("reviewer/ticket", "org/app#5", "plans"))
        self.assertEqual(block["ticket_version"], self.meta["ticket_version"])
        self.assertEqual({r["id"] for r in block["read"]}, {*self.meta["scope"], "ADR-002/C-001"})  # no uncited context
        self.assertEqual(block["findings"][0]["id"], "TR-1|ADR-002/C-001")
        self.assertIn("Not yet qualified", text)
        self.assertIn("in no list", text)

    def test_the_line_that_rejects_a_blocker_parses(self):
        text, block = self.render(finding(), finding("TR-5", "missing", "minor", ()))
        line = next(l for l in text.splitlines() if "comment this line" in l).split("`")[1]
        self.assertEqual([(v[0], v[1]) for v in verdict_lines(line)], [(block["findings"][0]["id"], "rejected")])
        self.assertEqual(text.count("comment this line"), 1)
        answer = next(l for l in text.splitlines() if "comment your decision" in l).split("`")[1]
        self.assertEqual([(v[0], v[1]) for v in verdict_lines(answer)], [(block["findings"][0]["id"], "answered")])
        self.assertEqual(text.count("comment your decision"), 1)

    def test_an_incomplete_review_says_so(self):
        text, _ = self.render(read=["R-001"])
        self.assertIn("doesn't count", text)
        self.assertNotIn("doesn't count", self.render()[0])

    def test_model_text_is_quoted(self):
        text, _ = self.render(finding(text="@boss <!-- x --> #7\n# Head", rewording="![a](b)"))
        for raw in ("@boss", "<!-- x", "\n# Head", "![a]"):
            self.assertNotIn(raw, text)

    def test_what_was_left_out(self):
        self.check()
        self.meta["not_compared"] = ["CMP-001", "ADR-002/C-001", "ADR-002/C-002"]
        text, block = self.render()
        self.assertIn("CMP-001, the constraints of ADR-002", text)
        self.assertEqual(block["not_compared"], self.meta["not_compared"])


class Prompt(unittest.TestCase):
    def test_the_checklist_and_the_schema_agree(self):
        prompt, tools = prepare_agent.build_prompt(
            os.path.join(STAFF, "plugins/staff-review/agents/reviewer.md"), os.path.join(STAFF, "plugins"),
            ["staff-review:review-ticket"], contract="reviewer-ticket")
        self.assertEqual(tools, ["Glob", "Grep", "Read"])
        self.assertNotIn("head_dir", prompt.split("# Preloaded skill `staff-review:review-ticket`")[1])
        rows = {cells[1]: set(re.findall(r"`([a-z_]+)`", cells[-2])) for cells in
                ([c.strip() for c in l.split("|")] for l in prompt.splitlines() if l.startswith("| TR-"))}
        codes = {b["if"]["properties"]["checklist_id"]["const"]: b["then"]["properties"]["classification"]
                 for b in SCHEMA["$defs"]["finding"]["allOf"][1:]}
        self.assertEqual(rows, {k: set(v.get("enum") or [v["const"]]) for k, v in codes.items()})

    def test_the_cli_schema_keeps_the_rules_on_findings(self):
        cli = prepare_agent.cli_schema(SCHEMA)
        self.assertEqual(cli["required"], ["verdict", "findings", "read", "operations_checked"])
        self.assertEqual(len(cli["$defs"]["finding"]["allOf"]), 6)


del Selection  # only a base class here; its own tests run in test_review_selection.py

if __name__ == "__main__":
    unittest.main()
