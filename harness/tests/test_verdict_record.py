"""Verdict recorder (S-GEN-071) on synthetic events: label, merge and close verdicts, the subject
run, the operator check by account ID, drops and skips, keys that make a window idempotent, the
record step's checks for these records, and the run's own window plumbing. Text is synthetic."""
import datetime as dt
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from types import SimpleNamespace

from helpers import FIXTURES

import append_run_log as arl
import record
import verdict_record as vr
from common import HarnessError
from contract import load_identities, load_operator_ids

HARVEST = os.path.join(FIXTURES, "harvest")   # the harvest's operator and identity fixtures, read only
OPERATORS = os.path.join(HARVEST, "operators.yml")     # test-operator, id 1001
IDENTITIES = os.path.join(HARVEST, "identities.yml")   # product 2001, engineering 2002, qa 2003, review 2004
R = "acme/shop"
OP, ENG, PRODUCT, REVIEW = 1001, 2002, 2001, 2004
D = dt.date
NOW = "2026-12-10T04:00:00Z"


class FakeGh:
    """Serves fixture responses to GhApi as `gh api` would, page by page (as in the harvest tests)."""

    def __init__(self, responses, raw=None, edited=None):
        self.responses, self.raw, self.edited = responses, raw or {}, edited or {}
        self.queries = []

    def __call__(self, args):
        if args[1] == "graphql":
            # Comment edit markers: every node asked for, edited when listed in `edited`.
            query = args[3][len("query="):]
            self.queries.append(query)
            ids = json.loads("[" + query.split("ids:[", 1)[1].split("]", 1)[0] + "]")
            nodes = [{"databaseId": int(i.rsplit("-", 1)[1]), "lastEditedAt": self.edited.get(int(i.rsplit("-", 1)[1]))}
                     for i in ids]
            return 0, json.dumps({"data": {"nodes": nodes}}).encode(), ""
        path = args[3]
        params = dict(a.split("=", 1) for a in args[args.index(path) + 1:] if "=" in a and not a.startswith("Accept"))
        if path in self.raw:
            return 0, self.raw[path], ""
        if path not in self.responses:
            return 1, b"", "gh: Not Found (HTTP 404)"
        data = self.responses[path]
        if "page" in params:
            size, page = int(params["per_page"]), int(params["page"])
            cut = lambda items: items[(page - 1) * size: page * size]
            if isinstance(data, list):
                data = cut(data)
            else:
                key = next(k for k, v in data.items() if isinstance(v, list))
                data = {**data, key: cut(data[key])}
        return 0, json.dumps(data).encode(), ""


def artifact_zip(text, name=vr.ARTIFACT_FILE):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, text)
    return buf.getvalue()


def user(account, login=None):
    return {"id": account, "login": login or ("test-operator" if account == OP else f"bot-{account}")}


def event(eid, kind, number, at, actor=OP, label=None, pr=False):
    out = {"id": eid, "event": kind, "created_at": at, "actor": user(actor),
           "issue": {"number": number, **({"pull_request": {"url": "x"}} if pr else {})}}
    if label:
        out["label"] = {"name": label}
    return out


_COMMENT_IDS = iter(range(5000, 10 ** 6))


def comment(account, at, run_id=None, text="Draft text.", cid=None, issue=None):
    body = text + (f"\n\n---\nStaff-Run-Id: {run_id}  \nStage: 1 (advisory)  \nRun: n/a" if run_id else "")
    cid = cid if cid is not None else next(_COMMENT_IDS)
    out = {"id": cid, "node_id": f"IC_node-{cid}", "user": user(account), "created_at": at, "body": body}
    if issue is not None:
        out["issue_url"] = f"https://api.github.com/repos/{R}/issues/{issue}"
    return out


def commit(account, at, run_id=None, sha=None, parents=()):
    msg = "Change\n\nBody." + (f"\n\nStaff-Run-Id: {run_id}" if run_id else "")
    return {"sha": sha or hashlib.sha1(repr((account, at, run_id)).encode()).hexdigest(),
            "parents": [{"sha": p} for p in parents],
            "author": user(account) if account else None, "commit": {"message": msg, "committer": {"date": at}}}


def issue(account, at, run_id=None, block_run=None, text="Ticket text."):
    """An issue (or a PR's issue view): its author, time and body with an optional footer and block."""
    body = text
    if block_run:
        body += "\n\n<!-- staff-items:v1\n" + json.dumps({"schema": "staff-items:v1", "run_id": block_run}) + "\n-->"
    if run_id:
        body += f"\n\n---\nStaff-Run-Id: {run_id}  \nStage: 1 (advisory)"
    return {"user": user(account), "created_at": at, "body": body}


def run_of(sha, at, repo=R):
    return {"head_sha": sha, "created_at": at, "head_repository": {"full_name": repo}, "event": "pull_request"}


def pull(number, ref, author=ENG, merged_at=None, repo=R):
    return {"number": number, "head": {"ref": ref, "repo": {"full_name": repo}}, "base": {"ref": "main"},
            "user": user(author), "merged_at": merged_at}


def fixture():
    events = [
        # Newest first, as the API lists them.
        event(99, "labeled", 10, "2026-12-03T01:00:00Z", label="verdict:confirmed"),  # after the window
        event(13, "labeled", 30, "2026-12-02T08:00:00Z", label="bug"),
        event(14, "closed", 25, "2026-12-01T15:00:00Z", actor=ENG, pr=True),
        event(12, "labeled", 20, "2026-12-01T12:00:00Z", label="verdict:confirmed", pr=True),
        event(11, "merged", 24, "2026-12-01T11:00:00Z", pr=True),
        event(10, "merged", 23, "2026-12-01T10:30:00Z", pr=True),
        event(9, "closed", 22, "2026-12-01T10:00:00Z", pr=True),
        event(8, "merged", 21, "2026-12-01T09:30:00Z", pr=True),
        event(7, "closed", 20, "2026-12-01T14:00:00Z", pr=True),
        event(6, "merged", 20, "2026-12-01T14:00:00Z", pr=True),
        event(5, "labeled", 12, "2026-12-01T08:00:00Z", label="verdict:duplicate"),
        event(4, "unlabeled", 10, "2026-12-01T07:30:00Z", label="verdict:confirmed"),
        event(3, "labeled", 10, "2026-12-01T07:00:00Z", label="verdict:maybe"),
        event(2, "labeled", 11, "2026-12-01T06:00:00Z", actor=ENG, label="verdict:rejected"),
        event(1, "labeled", 10, "2026-12-01T05:00:00Z", label="verdict:confirmed"),
        event(0, "labeled", 10, "2026-11-29T05:00:00Z", label="verdict:rejected"),          # before the window
    ]
    return {
        f"repos/{R}/issues/events": events,
        f"repos/{R}/issues/comments": [],
        f"repos/{R}/issues/10/comments": [
            comment(PRODUCT, "2026-12-01T04:00:00Z", "100-1"),
            comment(REVIEW, "2026-12-01T04:30:00Z", "300-1"),           # reviewer: not a subject run
            comment(OP, "2026-12-01T04:40:00Z", "999-1"),               # a human quoting a footer
            comment(PRODUCT, "2026-12-01T06:00:00Z", "101-1"),          # after the label
        ],
        f"repos/{R}/issues/11/comments": [comment(PRODUCT, "2026-12-01T04:00:00Z", "110-1")],
        **{f"repos/{R}/issues/{n}": issue(OP, "2026-11-30T09:00:00Z") for n in (10, 11, 12)},
        # pull_request runs date the pushes of PR 20: 200-1 arrived at 11:05, 201-1 at 13:05.
        f"repos/{R}/actions/runs": {"workflow_runs": [run_of(SHA[11], "2026-12-01T11:05:00Z"),
                                                      run_of(SHA[12], "2026-12-01T13:05:00Z"),
                                                      run_of(SHA[12], "2026-12-01T13:30:00Z")]},
        # The item's own events, oldest first: the removal (event 4) withdraws event 1, the latest
        # earlier application of verdict:confirmed; event 98 is another label.
        f"repos/{R}/issues/10/events": [
            {k: v for k, v in event(1, "labeled", 10, "2026-12-01T05:00:00Z", label="verdict:confirmed").items()
             if k != "issue"},
            {k: v for k, v in event(98, "labeled", 10, "2026-12-01T05:30:00Z", label="verdict:rejected").items()
             if k != "issue"},
            {k: v for k, v in event(4, "unlabeled", 10, "2026-12-01T07:30:00Z", label="verdict:confirmed").items()
             if k != "issue"},
        ],
        f"repos/{R}/issues/12/comments": [comment(OP, "2026-12-01T04:00:00Z")],
        f"repos/{R}/pulls/20": pull(20, "agent/developer/19", merged_at="2026-12-01T14:00:00Z"),
        f"repos/{R}/pulls/20/commits": [commit(ENG, "2026-12-01T11:00:00Z", "200-1", sha=SHA[11]),
                                        commit(ENG, "2026-12-01T13:00:00Z", "201-1", sha=SHA[12])],
        f"repos/{R}/pulls/21": pull(21, "agent/developer/20", merged_at="2026-12-01T09:30:00Z"),
        f"repos/{R}/pulls/21/commits": [commit(ENG, "2026-12-01T08:00:00Z", "210-1"),
                                        commit(OP, "2026-12-01T09:00:00Z")],
        f"repos/{R}/pulls/22": pull(22, "agent/developer/21"),
        f"repos/{R}/pulls/22/commits": [commit(ENG, "2026-12-01T08:00:00Z", "220-1")],
        f"repos/{R}/pulls/23": pull(23, "agent/developer/22", author=OP, merged_at="2026-12-01T10:30:00Z"),
        f"repos/{R}/pulls/24": pull(24, "feature/x", author=OP, merged_at="2026-12-01T11:00:00Z"),
        f"repos/{R}/pulls/25": pull(25, "agent/developer/24"),
        f"repos/{R}/pulls/25/commits": [commit(ENG, "2026-12-01T08:00:00Z", "250-1")],
        "rate_limit": rate_limit(5000, 4000),
    }


def rate_limit(limit, remaining, gql_limit=5000, gql_remaining=5000):
    return {"resources": {"core": {"limit": limit, "remaining": remaining},
                          "graphql": {"limit": gql_limit, "remaining": gql_remaining}}}


def recorder(responses=None, run_id="700-1", edited=None):
    responses = responses or fixture()
    responses.setdefault(f"repos/{R}/issues/comments", [])
    api = vr.GhApi(run=FakeGh(responses, edited=edited), sleep=lambda s: None)
    return vr.Recorder(vr.Reader(api, R), load_operator_ids(OPERATORS), load_identities(IDENTITIES),
                       vr.plugin_agents(), run_id)


DAY = D(2026, 12, 1)


def by_ref(records):
    return {r["source"]["ref"].rsplit("/", 2)[-2] + "/" + r["source"]["ref"].rsplit("/", 1)[-1]: r for r in records}


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.rec = recorder()
        self.records = self.rec.run(DAY, DAY)
        self.got = {(r["source"]["type"], r["target_ref"]): r for r in self.records}

    def test_label_verdict_on_latest_working_agent_run_before_it(self):
        r = self.got[("label", "acme/shop#10")]
        self.assertEqual((r["run_id"], r["human_verdict"]), ("100-1", "accepted"))
        self.assertEqual((r["verdict_by"], r["verdict_by_id"], r["verdict_at"]),
                         ("test-operator", OP, "2026-12-01T05:00:00Z"))
        self.assertEqual(r["source"]["ref"], "https://github.com/acme/shop/issues/10#event-1")
        self.assertEqual(r["items"], {})
        self.assertNotIn("review_minutes", r)

    def test_label_on_agent_pr_uses_commits_up_to_the_label(self):
        r = self.got[("label", "acme/shop#20")]
        self.assertEqual((r["run_id"], r["human_verdict"]), ("200-1", "accepted"))
        self.assertEqual(r["source"]["ref"], "https://github.com/acme/shop/pull/20#event-12")

    def test_merge_of_agent_pr_with_only_agent_commits_is_accepted(self):
        r = self.got[("merge", "acme/shop#20")]
        self.assertEqual((r["run_id"], r["human_verdict"]), ("201-1", "accepted"))

    def test_merge_with_a_human_commit_is_edited(self):
        r = self.got[("merge", "acme/shop#21")]
        self.assertEqual((r["run_id"], r["human_verdict"]), ("210-1", "edited"))

    def test_operator_removal_withdraws_the_latest_earlier_application(self):
        r = self.got[("unlabel", "acme/shop#10")]
        self.assertEqual((r["human_verdict"], r["label"], r["run_id"]), ("label_removed", "verdict:confirmed", "100-1"))
        self.assertEqual(r["withdraws"], "https://github.com/acme/shop/issues/10#event-1")
        self.assertEqual(r["withdraws"], self.got[("label", "acme/shop#10")]["source"]["ref"])
        self.assertEqual(r["source"]["ref"], "https://github.com/acme/shop/issues/10#event-4")
        self.assertEqual(self.got[("label", "acme/shop#10")]["label"], "verdict:confirmed")

    def test_close_unmerged_is_rejected_and_the_merge_close_is_not_a_second_verdict(self):
        r = self.got[("close", "acme/shop#22")]
        self.assertEqual((r["run_id"], r["human_verdict"]), ("220-1", "rejected"))
        self.assertNotIn(("close", "acme/shop#20"), self.got)

    def test_only_these_records(self):
        self.assertEqual(sorted(self.got), [("close", "acme/shop#22"), ("label", "acme/shop#10"),
                                            ("label", "acme/shop#20"), ("merge", "acme/shop#20"),
                                            ("merge", "acme/shop#21"), ("unlabel", "acme/shop#10")])
        self.assertEqual([r["verdict_at"] for r in self.records], sorted(r["verdict_at"] for r in self.records))

    def test_drops_and_skips_are_counted_never_recorded(self):
        c = self.rec.counts.as_dict()
        self.assertEqual(c["label"], {"records": 3, "dropped": {"actor_not_operator": 1, "label_unknown": 1},
                                      "skipped": {"no_subject_run": 1}})
        self.assertEqual(c["merge"], {"records": 2, "dropped": {"pr_author_unexpected": 1}, "skipped": {}})
        self.assertEqual(c["close"], {"records": 1, "dropped": {"actor_not_operator": 1}, "skipped": {}})

    def test_every_record_is_a_valid_ledger_entry(self):
        for r in self.records + [record.with_duplicate_key_skips(self.rec.counts_record(), {})]:
            entry = arl.entry_from_record(r, NOW)
            self.assertIsNone(arl.schema_error(entry), r)

    def test_counts_record_holds_no_reference(self):
        text = json.dumps(self.rec.counts_record())
        for ref in ("acme", "event-", "100-1", "test-operator"):
            self.assertNotIn(ref, text)

    def test_same_window_twice_gives_the_same_records(self):
        self.assertEqual(recorder().run(DAY, DAY), self.records)

    def test_no_window_reads_nothing(self):
        rec = recorder({})
        self.assertEqual(rec.run(None, None), [])
        self.assertEqual(rec.reader.api.calls, 0)


def item_event(*args, **kw):
    """An event as the item's own event list gives it (no `issue` field)."""
    return {k: v for k, v in event(*args, **kw).items() if k != "issue"}


SHA = {n: format(n, "040x") for n in range(1, 20)}


class WithdrawalAndEditTest(unittest.TestCase):
    """S-GEN-071 Values: removals and reopens are records of their own; `edited` needs an operator
    commit that isn't an update-branch merge."""

    def run_events(self, events, extra):
        fx = {f"repos/{R}/issues/events": events, **extra}
        rec = recorder(fx)
        got = {(r["source"]["type"], r["target_ref"]): r for r in rec.run(DAY, DAY)}
        return rec, got

    def merge_of(self, commits, compare=None):
        extra = {f"repos/{R}/pulls/40": pull(40, "agent/developer/39", merged_at="2026-12-01T12:00:00Z"),
                 f"repos/{R}/pulls/40/commits": commits, **(compare or {})}
        rec, got = self.run_events([event(1, "merged", 40, "2026-12-01T12:00:00Z", pr=True)], extra)
        return got[("merge", "acme/shop#40")]["human_verdict"]

    def test_bot_and_other_agent_commits_are_not_edits(self):
        self.assertEqual(self.merge_of([commit(ENG, "2026-12-01T08:00:00Z", "400-1"),
                                        commit(4242, "2026-12-01T09:00:00Z"),          # a bot
                                        commit(2003, "2026-12-01T10:00:00Z", "401-1"),   # staff-qa
                                        commit(ENG, "2026-12-01T10:30:00Z")]), "accepted")   # no trailer

    def test_update_branch_merge_is_not_an_edit(self):
        compare = {f"repos/{R}/compare/main...{SHA[9]}": {"status": "behind"}}
        commits = [commit(ENG, "2026-12-01T08:00:00Z", "400-1", sha=SHA[1]),
                   commit(OP, "2026-12-01T09:00:00Z", sha=SHA[2], parents=(SHA[1], SHA[9]))]
        self.assertEqual(self.merge_of(commits, compare), "accepted")

    def test_merge_of_another_branch_or_a_plain_operator_commit_is_an_edit(self):
        compare = {f"repos/{R}/compare/main...{SHA[9]}": {"status": "diverged"}}
        merge = [commit(ENG, "2026-12-01T08:00:00Z", "400-1", sha=SHA[1]),
                 commit(OP, "2026-12-01T09:00:00Z", sha=SHA[2], parents=(SHA[1], SHA[9]))]
        self.assertEqual(self.merge_of(merge, compare), "edited")
        self.assertEqual(self.merge_of([commit(ENG, "2026-12-01T08:00:00Z", "400-1"),
                                        commit(OP, "2026-12-01T09:00:00Z", sha=SHA[3], parents=(SHA[1],))]),
                         "edited")

    def test_reopen_of_an_agent_pr_withdraws_the_close(self):
        extra = {f"repos/{R}/pulls/41": pull(41, "agent/developer/40"),
                 f"repos/{R}/pulls/41/commits": [commit(ENG, "2026-12-01T08:00:00Z", "410-1")],
                 f"repos/{R}/pulls/42": pull(42, "feature/y", author=OP)}
        rec, got = self.run_events([event(4, "reopened", 42, "2026-12-01T13:00:00Z", pr=True),
                                    event(3, "reopened", 41, "2026-12-01T12:30:00Z", actor=ENG, pr=True),
                                    event(2, "reopened", 41, "2026-12-01T12:00:00Z", pr=True),
                                    event(1, "closed", 41, "2026-12-01T11:00:00Z", pr=True)], extra)
        self.assertEqual(sorted(got), [("close", "acme/shop#41"), ("reopen", "acme/shop#41")])
        r = got[("reopen", "acme/shop#41")]
        self.assertEqual((r["human_verdict"], r["run_id"]), ("reopened", "410-1"))
        self.assertEqual(r["source"]["ref"], "https://github.com/acme/shop/pull/41#event-2")
        self.assertEqual(rec.counts.as_dict()["reopen"], {"records": 1, "dropped": {"actor_not_operator": 1},
                                                          "skipped": {}})

    def removal(self, own_events, removed_by=OP):
        extra = {f"repos/{R}/issues/50": issue(OP, "2026-11-20T00:00:00Z"),
                 f"repos/{R}/issues/50/comments": [comment(PRODUCT, "2026-11-27T01:00:00Z", "499-1"),
                                                   comment(PRODUCT, "2026-12-01T01:00:00Z", "500-1"),
                                                   comment(PRODUCT, "2026-12-01T03:30:00Z", "501-1")],
                 f"repos/{R}/issues/50/events": own_events}
        return self.run_events([event(9, "unlabeled", 50, "2026-12-01T06:00:00Z", actor=removed_by,
                                      label="verdict:rejected")], extra)

    def test_removal_withdraws_the_latest_earlier_application_and_its_run(self):
        own = [item_event(1, "labeled", 50, "2026-11-28T02:00:00Z", label="verdict:rejected"),
               item_event(2, "labeled", 50, "2026-12-01T04:00:00Z", label="verdict:rejected"),
               item_event(3, "labeled", 50, "2026-12-01T05:00:00Z", label="verdict:duplicate"),
               item_event(9, "unlabeled", 50, "2026-12-01T06:00:00Z", label="verdict:rejected"),
               item_event(10, "labeled", 50, "2026-12-01T07:00:00Z", label="verdict:rejected")]
        rec, got = self.removal(own)
        r = got[("unlabel", "acme/shop#50")]
        self.assertEqual(r["withdraws"], "https://github.com/acme/shop/issues/50#event-2")
        self.assertEqual(r["run_id"], "501-1")             # the run event 2 judged, at its own time
        self.assertEqual(r["verdict_at"], "2026-12-01T06:00:00Z")

    def test_removal_of_an_application_from_before_the_window(self):
        own = [item_event(1, "labeled", 50, "2026-11-28T02:00:00Z", label="verdict:rejected"),
               item_event(9, "unlabeled", 50, "2026-12-01T06:00:00Z", label="verdict:rejected")]
        _, got = self.removal(own)
        r = got[("unlabel", "acme/shop#50")]
        self.assertEqual((r["withdraws"], r["run_id"]), ("https://github.com/acme/shop/issues/50#event-1", "499-1"))

    def test_removals_that_withdraw_nothing_recorded_are_skipped(self):
        for own, reason in (([], "removal_without_application"),
                            ([item_event(1, "labeled", 50, "2026-12-01T05:00:00Z", actor=ENG, label="verdict:rejected")],
                             "removal_of_dropped_label"),
                            ([item_event(1, "labeled", 50, "2026-11-20T00:30:00Z", label="verdict:rejected")],
                             "no_subject_run")):
            with self.subTest(reason):
                rec, got = self.removal(own)
                self.assertEqual(got, {})
                self.assertEqual(rec.counts.as_dict()["label"]["skipped"], {reason: 1})

    def test_removal_by_another_actor_is_dropped(self):
        own = [item_event(2, "labeled", 50, "2026-12-01T04:00:00Z", label="verdict:rejected")]
        rec, got = self.removal(own, removed_by=2005)       # e.g. the label strip
        self.assertEqual(got, {})
        self.assertEqual(rec.counts.as_dict()["label"]["dropped"], {"actor_not_operator": 1})


class RunJudgedTest(unittest.TestCase):
    """S-GEN-071 Run judged: commits by arrival, never by their own date (DEVOPS Assumptions item 41);
    elsewhere the latest working-agent post, the item's own body included."""

    def labels_on(self, number, extra, at="2026-12-01T10:00:00Z", pr=True):
        fx = {f"repos/{R}/issues/events": [event(1, "labeled", number, at, label="verdict:rejected", pr=pr)], **extra}
        rec = recorder(fx)
        records = rec.run(DAY, DAY)
        return rec, (records[0]["run_id"] if records else None)

    def agent_pr(self, commits, runs):
        return {f"repos/{R}/pulls/70": pull(70, "agent/developer/69"), f"repos/{R}/pulls/70/commits": commits,
                f"repos/{R}/actions/runs": {"workflow_runs": runs}}

    def test_arrival_not_commit_date(self):
        # B's committer date (07:00) says it came first; its push run (11:00) says it came after the label.
        commits = [commit(ENG, "2026-12-01T08:00:00Z", "701-1", sha=SHA[1]),
                   commit(ENG, "2026-12-01T07:00:00Z", "702-1", sha=SHA[2])]
        rec, run_id = self.labels_on(70, self.agent_pr(commits, [run_of(SHA[1], "2026-12-01T08:01:00Z"),
                                                                 run_of(SHA[2], "2026-12-01T11:00:00Z")]))
        self.assertEqual(run_id, "701-1")

    def test_one_push_dates_every_commit_it_carries(self):
        commits = [commit(ENG, "2026-12-01T08:00:00Z", "701-1", sha=SHA[1]),
                   commit(ENG, "2026-12-01T08:10:00Z", "702-1", sha=SHA[2]),
                   commit(ENG, "2026-12-01T12:00:00Z", "703-1", sha=SHA[3])]
        runs = [run_of(SHA[2], "2026-12-01T09:00:00Z"), run_of(SHA[3], "2026-12-01T12:05:00Z"),
                run_of(SHA[3], "2026-12-01T12:00:00Z", repo="fork/shop")]       # a fork's run never dates
        _, run_id = self.labels_on(70, self.agent_pr(commits, runs))
        self.assertEqual(run_id, "702-1")

    def test_one_run_needs_no_arrival_data(self):
        commits = [commit(ENG, "2026-12-01T08:00:00Z", "701-1"), commit(ENG, "2026-12-01T09:00:00Z", "701-1")]
        fx = self.agent_pr(commits, [])
        del fx[f"repos/{R}/actions/runs"]           # never read: a read would fail closed
        rec, run_id = self.labels_on(70, fx)
        self.assertEqual(run_id, "701-1")

    def test_differing_runs_without_arrival_are_skipped(self):
        commits = [commit(ENG, "2026-12-01T08:00:00Z", "701-1", sha=SHA[1]),
                   commit(ENG, "2026-12-01T09:00:00Z", "702-1", sha=SHA[2])]
        rec, run_id = self.labels_on(70, self.agent_pr(commits, [run_of(SHA[1], "2026-12-01T08:01:00Z")]))
        self.assertIsNone(run_id)
        self.assertEqual(rec.counts.as_dict()["label"]["skipped"], {"arrival_unknown": 1})

    def test_agent_pr_label_never_falls_back_to_comments(self):
        fx = {**self.agent_pr([commit(OP, "2026-12-01T08:00:00Z")], []),
              f"repos/{R}/issues/70": issue(ENG, "2026-12-01T07:00:00Z", "700-9"),
              f"repos/{R}/issues/70/comments": [comment(ENG, "2026-12-01T09:00:00Z", "709-1")]}
        rec, run_id = self.labels_on(70, fx)
        self.assertIsNone(run_id)
        self.assertEqual(rec.counts.as_dict()["label"]["skipped"], {"no_subject_run": 1})

    def ticket(self, body, comments=()):
        return {f"repos/{R}/issues/60": body, f"repos/{R}/issues/60/comments": list(comments)}

    def test_agent_opened_ticket_body_names_the_run(self):
        _, run_id = self.labels_on(60, self.ticket(issue(PRODUCT, "2026-12-01T02:00:00Z", block_run="600-1")), pr=False)
        self.assertEqual(run_id, "600-1")

    def test_a_later_working_agent_comment_wins_and_reviewer_posts_never_count(self):
        fx = self.ticket(issue(PRODUCT, "2026-12-01T02:00:00Z", "600-1", block_run="600-1"),
                         [comment(2003, "2026-12-01T03:00:00Z", "601-1"),
                          comment(REVIEW, "2026-12-01T04:00:00Z", "602-1"),
                          comment(PRODUCT, "2026-12-01T11:00:00Z", "603-1")])     # after the label
        _, run_id = self.labels_on(60, fx, pr=False)
        self.assertEqual(run_id, "601-1")

    def test_latest_post_without_a_run_is_not_skipped_over(self):
        fx = self.ticket(issue(PRODUCT, "2026-12-01T02:00:00Z", block_run="600-1"),
                         [comment(PRODUCT, "2026-12-01T03:00:00Z")])
        rec, run_id = self.labels_on(60, fx, pr=False)
        self.assertIsNone(run_id)
        self.assertEqual(rec.counts.as_dict()["label"]["skipped"], {"latest_post_without_run": 1})

    def test_human_ticket_without_agent_posts(self):
        rec, run_id = self.labels_on(60, self.ticket(issue(OP, "2026-12-01T02:00:00Z", "999-1")), pr=False)
        self.assertIsNone(run_id)
        self.assertEqual(rec.counts.as_dict()["label"]["skipped"], {"no_subject_run": 1})

    def test_post_run_id(self):
        block = lambda run: "<!-- staff-items:v1\n" + json.dumps({"run_id": run}) + "\n-->"
        footer = lambda run: f"\n---\nStaff-Run-Id: {run}  \n"
        self.assertEqual(vr.post_run_id("x\n" + block("5-1")), "5-1")
        self.assertEqual(vr.post_run_id("x" + footer("5-1")), "5-1")
        self.assertEqual(vr.post_run_id(block("5-1") + footer("5-1")), "5-1")
        for body in (block("5-1") + footer("6-1"), block("5-1") + block("6-1"), block("bad id"),
                     "<!-- staff-items:v1\n{not json}\n-->", "", None):
            self.assertIsNone(vr.post_run_id(body), body)


def items_body(run_id, **lists):
    return "Drafts.\n\n<!-- staff-items:v1\n" + json.dumps({"schema": "staff-items:v1", "run_id": run_id, **{
        k: [{"id": i} for i in v] for k, v in lists.items()}}) + "\n-->"


def review_body(run_id, finding_ids):
    return "Review.\n\n<!-- staff-review:v1\n" + json.dumps({"schema": "staff-review:v1", "run_id": run_id,
                                                              "findings": [{"id": f} for f in finding_ids]}) + "\n-->"


F1, F2 = "RC-1|AC-001 amount: grams|REQ-001", "RC-2|AC-002|REQ-002"


def lines_fixture():
    def post(account, at, body, cid, number):
        return {**comment(account, at, cid=cid, issue=number), "body": body}
    on_80 = [post(OP, "2026-12-01T05:00:00Z", "Looks right.\nverdict P-2: confirmed\n", 31, 80),
             post(2005, "2026-12-01T05:10:00Z", "verdict P-1: rejected", 32, 80),          # not an operator
             post(OP, "2026-12-01T05:20:00Z", "verdict P-1: rejected", 33, 80),            # edited later
             post(PRODUCT, "2026-12-01T06:00:00Z", items_body("801-1", drafts=["P-2"]), 34, 80)]
    on_81 = [post(REVIEW, "2026-12-01T01:00:00Z", review_body("810-1", [F1, F2]), 41, 81),
             post(REVIEW, "2026-12-01T03:00:00Z", review_body("811-1", [F1]), 42, 81),
             post(OP, "2026-12-01T04:00:00Z", "\n".join([
                 f"verdict {F1}: rejected", f"verdict {F1}: confirmed", f"verdict {F2}: maybe",
                 f"verdict {F2}: duplicate", "verdict review: unclear", "verdict M-3: confirmed",
                 "verdict D-9: confirmed", "  verdict Q-1: rejected  ", "a verdict P-1: rejected"]), 43, 81)]
    old = post(OP, "2026-11-29T05:00:00Z", "verdict P-1: rejected", 30, 80)                # before the window
    return {
        f"repos/{R}/issues/events": [],
        f"repos/{R}/issues/comments": [old] + on_81 + on_80,
        f"repos/{R}/issues/80": {**issue(PRODUCT, "2026-11-30T09:00:00Z"),
                                 "body": items_body("800-1", drafts=["P-1", "P-2"], defect_items=["D-1"])},
        f"repos/{R}/issues/80/comments": on_80,
        f"repos/{R}/issues/81": {**issue(OP, "2026-11-30T09:00:00Z"), "pull_request": {"url": "x"}},
        f"repos/{R}/issues/81/comments": on_81,
    }


class VerdictLineTest(unittest.TestCase):
    """S-GEN-071 Verdict lines: one record per (comment, item), the comment's last line, resolved to
    the latest staff block before it that lists the ID."""

    def setUp(self):
        self.rec = recorder(lines_fixture(), edited={33: "2026-12-01T06:00:00Z"})
        self.records = self.rec.run(DAY, DAY)
        self.got = {r["source"]["item"]: r for r in self.records}

    def test_records_per_comment_and_item(self):
        self.assertEqual(sorted(self.got), sorted([F1, F2, "review", "P-2"]))

    def test_last_line_of_the_comment_wins_and_resolves_to_the_latest_listing_block(self):
        r = self.got[F1]
        self.assertEqual((r["human_verdict"], r["run_id"]), ("accepted", "811-1"))
        self.assertEqual(r["source"], {"type": "verdict_line", "ref": "https://github.com/acme/shop/pull/81#issuecomment-43",
                                       "item": F1})
        self.assertEqual(r["item_ref"], ["acme/shop#81", F1])
        self.assertEqual(r["resolved_ref"], "https://github.com/acme/shop/pull/81#issuecomment-42")
        self.assertEqual((r["verdict_by_id"], r["verdict_at"], r["target_ref"]), (OP, "2026-12-01T04:00:00Z", "acme/shop#81"))

    def test_a_numbered_item_resolves_to_the_block_that_lists_it(self):
        r = self.got[F2]
        self.assertEqual((r["human_verdict"], r["run_id"]), ("duplicate", "810-1"))
        self.assertEqual(r["resolved_ref"], "https://github.com/acme/shop/pull/81#issuecomment-41")

    def test_review_line_judges_the_latest_staff_review_comment(self):
        r = self.got["review"]
        self.assertEqual((r["human_verdict"], r["run_id"], r["resolved_ref"]),
                         ("unclear", "811-1", "https://github.com/acme/shop/pull/81#issuecomment-42"))

    def test_draft_on_an_agent_opened_ticket_resolves_to_its_body(self):
        r = self.got["P-2"]
        self.assertEqual((r["human_verdict"], r["run_id"], r["resolved_ref"]),
                         ("accepted", "800-1", "https://github.com/acme/shop/issues/80"))
        self.assertEqual(r["source"]["ref"], "https://github.com/acme/shop/issues/80#issuecomment-31")

    def test_drops_and_skips(self):
        c = self.rec.counts.as_dict()
        self.assertEqual(c["verdict_line"], {"records": 4, "dropped": {"actor_not_operator": 1, "comment_edited": 1,
                                                                       "value_unknown": 1},
                                             "skipped": {"item_unresolved": 2}})
        self.assertEqual(c["qa_gate_sample"], {"records": 0, "dropped": {}, "skipped": {"gate_mutant_line": 1}})

    def test_records_are_ledger_entries_with_their_own_keys(self):
        keys = set()
        for r in self.records:
            entry = arl.entry_from_record(r, NOW)
            self.assertIsNone(arl.schema_error(entry), r)
            keys.add(arl.record_key(entry))
        self.assertEqual(len(keys), 4)
        self.assertIn(f"verdict_update|https://github.com/acme/shop/pull/81#issuecomment-43|{F1}", keys)

    def test_record_step_skips_a_line_key_already_appended(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = record.JsonlTarget(os.path.join(tmp, "log.jsonl"))
            for expected in ((4, 0), (0, 4)):
                counts = record.Counts(len(self.records))
                record.process(self.records, "router", R, {"test-operator"}, target, counts, logged_at=NOW,
                               operator_ids={OP})
                self.assertEqual((counts.appended, counts.skipped), expected)

    def test_unedited_comments_are_checked_in_one_query(self):
        self.assertEqual(len(self.rec.reader.api.run.queries), 1)

    def test_verdict_lines_parse(self):
        self.assertEqual(vr.verdict_lines("verdict P-1: confirmed\nverdict review: unclear\nverdict  x\nverdict P-2:rejected"),
                         [("P-1", "confirmed"), ("review", "unclear")])
        self.assertEqual(vr.verdict_lines(f"verdict {F1}: rejected"), [(F1, "rejected")])


class ActorTest(unittest.TestCase):
    def test_actor_is_checked_by_id_not_login(self):
        fx = fixture()
        fx[f"repos/{R}/issues/events"] = [
            {**event(1, "labeled", 10, "2026-12-01T05:00:00Z", label="verdict:confirmed"),
             "actor": {"id": 4242, "login": "test-operator"}}]
        rec = recorder(fx)
        self.assertEqual(rec.run(DAY, DAY), [])
        self.assertEqual(rec.counts.as_dict()["label"]["dropped"], {"actor_not_operator": 1})

    def test_operator_with_unusable_login_is_dropped(self):
        fx = fixture()
        fx[f"repos/{R}/issues/events"] = [
            {**event(1, "labeled", 10, "2026-12-01T05:00:00Z", label="verdict:confirmed"),
             "actor": {"id": OP, "login": "renamed[bot]"}}]
        rec = recorder(fx)
        self.assertEqual(rec.run(DAY, DAY), [])
        self.assertEqual(rec.counts.as_dict()["label"]["dropped"], {"actor_invalid": 1})


class ReaderTest(unittest.TestCase):
    def test_footer_run_id(self):
        self.assertEqual(vr.footer_run_id("x\n---\nStaff-Run-Id: 47893222215-1  \nStage: 1"), "47893222215-1")
        self.assertEqual(vr.footer_run_id("a\nStaff-Run-Id: 5-1\nb\nStaff-Run-Id: 5-1"), "5-1")
        for body in ("no footer", "Staff-Run-Id: 5-1\nStaff-Run-Id: 6-1", "text Staff-Run-Id: 5-1", None,
                     "Staff-Run-Id: bad id"):
            self.assertIsNone(vr.footer_run_id(body))

    def test_refuses_the_eval_repo(self):
        with self.assertRaises(HarnessError):
            vr.Reader(vr.GhApi(run=FakeGh({})), "acme/staff-evals-private")
        with self.assertRaises(HarnessError):
            vr.Reader(vr.GhApi(run=FakeGh({})), "not a repo")

    def test_event_walk_stops_a_day_before_the_window(self):
        fx = fixture()
        api = vr.GhApi(run=FakeGh(fx), sleep=lambda s: None)
        api.PER_PAGE = 2
        events = vr.Reader(api, R).events_since(vr.day_start(DAY))
        self.assertEqual(events[-1]["id"], 1)               # the 11-29 event is past the stop
        self.assertNotIn(0, [e["id"] for e in events])


class RecordStepTest(unittest.TestCase):
    """The record step (record.py) for the recorder's records: producer router, the ID check and the
    step-5 skip that makes a window covered twice append nothing new."""

    def handoff(self):
        rec = recorder()
        return rec.run(DAY, DAY) + [rec.counts_record()]

    def process(self, records, target, operator_ids=None, producer="router"):
        counts = record.Counts(len(records))
        record.process(records, producer, R, {"test-operator"}, target, counts, logged_at=NOW,
                       operator_ids={OP} if operator_ids is None else operator_ids)
        return counts

    def test_twice_appends_nothing_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = record.JsonlTarget(os.path.join(tmp, "log.jsonl"))
            first = self.process(self.handoff(), target)
            self.assertEqual((first.appended, first.skipped, first.dropped), (7, 0, {}))
            second = self.process(self.handoff(), target)
            self.assertEqual((second.appended, second.skipped, second.dropped), (1, 6, {}))   # only the counts
            entries = arl.read_jsonl(target.path)
        verdicts = [e for e in entries if e["record_kind"] == "verdict_update"]
        self.assertEqual(len(verdicts), 6)
        self.assertEqual(len({arl.record_key(e) for e in verdicts}), 6)
        last = [e for e in entries if e["record_kind"] == "ops_event"][-1]
        self.assertEqual(last["event"], "verdict_counts")
        self.assertEqual({s: v["duplicate_key_skips"] for s, v in last["sources"].items()},
                         {"label": 3, "merge": 2, "close": 1, "reopen": 0, "verdict_line": 0, "qa_gate_sample": 0})

    def test_account_id_not_an_operator_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = record.JsonlTarget(os.path.join(tmp, "log.jsonl"))
            counts = self.process(self.handoff()[:1], target, operator_ids={9})
            self.assertEqual((counts.appended, counts.dropped), (0, {"actor_not_operator": 1}))

    def test_unreadable_operator_ids_drop_records_that_carry_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = record.JsonlTarget(os.path.join(tmp, "log.jsonl"))
            counts = record.Counts(1)
            record.process(self.handoff()[:1], "router", R, {"test-operator"}, target, counts, logged_at=NOW)
            self.assertEqual(counts.dropped, {"actor_unverifiable": 1})

    def test_verdict_counts_only_from_the_router(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = record.JsonlTarget(os.path.join(tmp, "log.jsonl"))
            counts = self.process([recorder().counts_record()], target, producer="check")
            self.assertEqual(counts.dropped, {"kind_not_allowed": 1})

    def test_review_comment_verdicts_are_never_skipped(self):
        entry = arl.entry_from_record({"record_kind": "verdict_update", "run_id": "1-1", "target_ref": None,
                                       "human_verdict": "accepted", "items": {}, "review_minutes": 5,
                                       "verdict_by": "test-operator", "verdict_at": NOW,
                                       "source": {"type": "cli", "ref": None}}, NOW)
        self.assertIsNone(record.dedupe_key(entry))


class SchemaTest(unittest.TestCase):
    def entry(self, **over):
        rec = {**recorder().run(DAY, DAY)[0], **over}
        return arl.entry_from_record(rec, NOW)

    def test_strict(self):
        self.assertIsNone(arl.schema_error(self.entry()))
        for name, over in (("unknown source type", {"source": {"type": "digest", "ref": None}}),
                           ("label value outside the set", {"human_verdict": "maybe"}),
                           ("id as text", {"verdict_by_id": "1001"}),
                           ("zero id", {"verdict_by_id": 0}),
                           ("free text", {"note": "fine"})):
            with self.subTest(name):
                self.assertIsNotNone(arl.schema_error(self.entry(**over)))

    def test_label_values_accepted(self):
        for value in ("duplicate", "unclear", "rejected", "accepted", "edited"):
            self.assertIsNone(arl.schema_error(self.entry(human_verdict=value)))

    def test_withdrawals_accepted(self):
        url = "https://github.com/acme/shop/issues/10#event-1"
        for value, src in (("label_removed", "unlabel"), ("reopened", "reopen"), ("tick_removed", "digest_tick")):
            with self.subTest(value):
                self.assertIsNone(arl.schema_error(self.entry(human_verdict=value, withdraws=url,
                                                              source={"type": src, "ref": url})))
        for name, over in (("label outside the set", {"label": "bug"}), ("withdraws not a URL", {"withdraws": "x"}),
                           ("withdrawal as an item verdict", {"items": {"REQ-001": "reopened"}})):
            with self.subTest(name):
                self.assertIsNotNone(arl.schema_error(self.entry(**over)))

    def test_verdict_counts_shape(self):
        counts = record.with_duplicate_key_skips(recorder().counts_record(), {})
        self.assertIsNone(arl.schema_error(arl.entry_from_record(counts, NOW)))
        bad = json.loads(json.dumps(counts))
        bad["sources"]["question"] = bad["sources"]["label"]
        self.assertIsNotNone(arl.schema_error(arl.entry_from_record(bad, NOW)))


class CliTest(unittest.TestCase):
    def args(self, tmp, **over):
        base = dict(repo=R, mode="dispatch", last_covered="none", first_day="2026-12-01", last_day="2026-12-20",
                    today="2026-12-02", run_id="700-1", out_records=os.path.join(tmp, "records.json"),
                    out_counts=os.path.join(tmp, "counts.json"), out_last_covered=os.path.join(tmp, "last.txt"),
                    summary=os.path.join(tmp, "summary.md"), operators=OPERATORS, identities=IDENTITIES,
                    staff_root=vr.STAFF_ROOT)
        return SimpleNamespace(**{**base, **over})

    def test_run_writes_records_counts_and_last_covered_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            api = vr.GhApi(run=FakeGh(fixture()), sleep=lambda s: None)
            counts = vr.cmd_run(self.args(tmp), api=api)
            self.assertEqual(counts["window"], {"first_day": "2026-12-01", "last_day": "2026-12-01"})
            self.assertEqual((counts["records"], counts["handoff"]), (6, 7))
            with open(os.path.join(tmp, "records.json")) as fh:
                handoff = json.load(fh)
            self.assertEqual(handoff[-1]["event"], "verdict_counts")
            self.assertEqual(oct(os.stat(os.path.join(tmp, "records.json")).st_mode & 0o777), "0o600")
            with open(os.path.join(tmp, "last.txt")) as fh:
                self.assertEqual(fh.read(), "2026-12-01\n")
            with open(os.path.join(tmp, "summary.md")) as fh:
                summary = fh.read()
            self.assertIn("actor_not_operator 1", summary)
            self.assertNotIn("acme", summary)
            self.assertNotIn("100-1", summary)

    def test_a_run_below_half_the_budget_covers_nothing_and_keeps_the_day(self):
        responses = fixture()
        responses["rate_limit"] = rate_limit(1000, 499)
        with tempfile.TemporaryDirectory() as tmp:
            counts = vr.cmd_run(self.args(tmp, last_covered="2026-11-30"),
                                api=vr.GhApi(run=FakeGh(responses), sleep=lambda s: None))
            self.assertEqual(counts["window"], {"first_day": None, "last_day": None})
            self.assertEqual((counts["records"], counts["handoff"]), (0, 0))
            self.assertEqual((counts["last_covered_day"], counts["stopped_on_budget"]), ("2026-11-30", "2026-12-01"))
            with open(os.path.join(tmp, "last.txt")) as fh:
                self.assertEqual(fh.read(), "2026-11-30\n")
            with open(os.path.join(tmp, "summary.md")) as fh:
                self.assertIn("Stopped on the hourly rate budget before 2026-12-01", fh.read())

    def test_scheduled_run_with_nothing_to_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            counts = vr.cmd_run(self.args(tmp, mode="schedule", last_covered="2026-12-01", first_day=None,
                                          last_day=None), api=vr.GhApi(run=FakeGh({})))
            self.assertEqual((counts["records"], counts["handoff"]), (0, 0))

    def test_last_covered_reads_this_workflows_artifact(self):
        runs = {f"repos/{R}/actions/workflows/{vr.WORKFLOW_FILE}/runs": {"workflow_runs": [
                    {"id": 5, "created_at": "2026-12-05T03:00:00Z", "path": f".github/workflows/{vr.WORKFLOW_FILE}",
                     "event": "schedule", "head_branch": "main"}]},
                f"repos/{R}/actions/runs/5/jobs": {"jobs": [{"name": "verdicts", "conclusion": "success"},
                                                            {"name": "record", "conclusion": "success"}]},
                f"repos/{R}/actions/runs/5/artifacts": {"artifacts": [
                    {"id": 77, "name": "experience-last-covered-day", "size_in_bytes": 200},
                    {"id": 78, "name": vr.ARTIFACT_NAME, "size_in_bytes": 200}]}}
        raw = {f"repos/{R}/actions/artifacts/78/zip": artifact_zip("2026-12-04\n"),
               f"repos/{R}/actions/artifacts/77/zip": artifact_zip("2026-11-01\n")}
        api = vr.GhApi(run=FakeGh(runs, raw), sleep=lambda s: None)
        self.assertEqual(vr.last_covered(api, R), "2026-12-04")


class WindowTest(unittest.TestCase):
    """The copy of the harvest's window rules (S-DEVOPS-061)."""
    TODAY = D(2026, 12, 10)

    def test_schedule_and_dispatch(self):
        self.assertEqual(vr.compute_window("schedule", self.TODAY, D(2026, 12, 1)),
                         (D(2026, 12, 2), D(2026, 12, 8), D(2026, 12, 8)))
        self.assertEqual(vr.compute_window("schedule", self.TODAY, "none"), (D(2026, 12, 9), D(2026, 12, 9), D(2026, 12, 9)))
        self.assertEqual(vr.compute_window("dispatch", self.TODAY, "none", D(2026, 11, 21), D(2026, 12, 9)),
                         (D(2026, 11, 21), D(2026, 11, 27), D(2026, 11, 27)))
        self.assertEqual(vr.compute_window("dispatch", self.TODAY, D(2026, 12, 9), D(2026, 11, 21), D(2026, 11, 27)),
                         (D(2026, 11, 21), D(2026, 11, 27), D(2026, 12, 9)))

    def test_fails_closed(self):
        with self.assertRaises(HarnessError):
            vr.compute_window("schedule", self.TODAY, "missing")
        with self.assertRaises(HarnessError):
            vr.compute_window("dispatch", self.TODAY, "none", D(2026, 12, 10), D(2026, 12, 11))


class IsolationTest(unittest.TestCase):
    def test_does_not_import_the_harvest_check(self):
        """S-GEN-022: a harvest-only change stays eval-free only while no other staff-core code
        imports the harvest check's files."""
        with open(vr.__file__, encoding="utf-8") as fh:
            source = fh.read()
        self.assertNotRegex(source, r"(?m)^\s*(import|from)\s+experience_harvest\b")
        self.assertNotRegex(source, r"(?m)^\s*(import|from)\s+experience_report\b")


if __name__ == "__main__":
    unittest.main()


class RateBudgetTest(unittest.TestCase):
    """S-DEVOPS-060: below half of the hourly limit, the poll stops after its last whole day."""

    def api(self, answer):
        return vr.GhApi(run=FakeGh({"rate_limit": answer}), sleep=lambda s: None)

    def test_half_is_enough_below_half_stops(self):
        self.assertTrue(vr.within_budget(self.api(rate_limit(1000, 500))))
        self.assertFalse(vr.within_budget(self.api(rate_limit(1000, 499))))
        self.assertFalse(vr.within_budget(self.api(rate_limit(5000, 5000, 5000, 2000))))   # GraphQL counts too

    def test_an_unreadable_budget_fails_closed(self):
        for answer in ({}, {"resources": {"core": {"limit": 10, "remaining": 9}}},
                       {"resources": {"core": {"limit": "x", "remaining": 1}, "graphql": {"limit": 1, "remaining": 1}}}):
            with self.assertRaises(HarnessError):
                vr.within_budget(self.api(answer))

    def test_covered_through_only_moves_forward(self):
        self.assertEqual(vr.covered_through(D(2026, 11, 30), D(2026, 12, 2)), D(2026, 12, 2))
        self.assertEqual(vr.covered_through(D(2026, 12, 5), D(2026, 12, 2)), D(2026, 12, 5))
        self.assertEqual(vr.covered_through(D(2026, 11, 30), None), D(2026, 11, 30))
        self.assertEqual(vr.covered_through("none", None), None)
        self.assertEqual(vr.covered_through("missing", D(2026, 12, 1)), D(2026, 12, 1))

    def budgeted(self, answers):
        rec = recorder()
        left = list(answers)
        rec.budget = lambda: left.pop(0)
        return rec, left

    def test_stops_after_the_last_whole_day(self):
        rec, left = self.budgeted([True, True, False])
        records = rec.run(D(2026, 11, 30), D(2026, 12, 2))
        self.assertEqual((rec.last_done, rec.stopped_at, left), (DAY, D(2026, 12, 2), []))
        self.assertEqual(records, recorder().run(DAY, DAY))      # day 1 in full, nothing of day 2

    def test_a_full_budget_covers_the_window(self):
        rec, left = self.budgeted([True] * 3)
        rec.run(D(2026, 11, 30), D(2026, 12, 2))
        self.assertEqual((rec.last_done, rec.stopped_at, left), (D(2026, 12, 2), None, []))

    def test_no_reads_before_the_budget_allows_the_first_day(self):
        rec, _ = self.budgeted([False])
        self.assertEqual(rec.run(DAY, DAY), [])
        self.assertEqual((rec.last_done, rec.stopped_at), (None, DAY))
        self.assertEqual(rec.reader.api.calls, 0)
