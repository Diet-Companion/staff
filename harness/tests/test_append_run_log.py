import contextlib
import copy
import io
import json
import os
import re
import tempfile
import unittest

from helpers import STAFF, fixture, run_cli

import append_run_log as arl
from common import HarnessError

LOG = fixture("run-log.jsonl")
BOT = "example-ledger-writer[bot]"  # the writer app's login is a parameter, never a constant


def fixture_entries():
    with open(LOG) as fh:
        return [json.loads(line) for line in fh]


def first(kind):
    return copy.deepcopy(next(e for e in fixture_entries() if e["record_kind"] == kind))


class FakeGh:
    """Just enough of `gh api` for the issue transport: list, create, comment, list comments."""

    def __init__(self, label_applies=True):
        self.issues, self.comments, self.label_applies, self.calls = [], {}, label_applies, []
        self.clock = 0

    def __call__(self, args):
        self.calls.append(args)
        path = next(a for a in args if a.startswith("repos/"))
        if "-X" not in args:
            if path.endswith("comments?per_page=100"):
                n = int(re.search(r"issues/(\d+)/comments", path).group(1))
                return "".join(json.dumps(c) + "\n" for c in self.comments.get(n, []))
            return "".join(json.dumps(dict(i, comments=i.get("comments", len(self.comments.get(i["number"], [])))))
                           + "\n" for i in self.issues)
        fields = dict(a.split("=", 1) for a in args if "=" in a and not a.startswith("repos/"))
        if path.endswith("/issues"):
            number = 100 + len(self.issues)
            issue = {"number": number, "title": fields["title"], "user": {"login": BOT, "type": "Bot"},
                     "labels": [{"name": arl.LOG_LABEL}] if self.label_applies else []}
            self.issues.append(issue)
            return json.dumps(issue)
        n = int(re.search(r"issues/(\d+)/comments", path).group(1))
        with open(fields["body"][1:]) as fh:
            body = fh.read()
        cid = 5000 + sum(len(v) for v in self.comments.values())
        self.clock += 1
        stamp = f"2026-11-20T10:{self.clock // 60:02d}:{self.clock % 60:02d}Z"
        self.comments.setdefault(n, []).append({"id": cid, "user": {"login": BOT, "type": "Bot"}, "body": body,
                                                "created_at": stamp, "updated_at": stamp})
        return f"https://github.com/example/shop/issues/{n}#issuecomment-{cid}\n"


class SchemaTest(unittest.TestCase):
    def test_fixture_entries_are_valid(self):
        for e in fixture_entries():
            with self.subTest(e["record_kind"], run=e["run_id"]):
                self.assertIsNone(arl.schema_error(e))

    def test_run_record_output_is_a_valid_entry(self):
        # Cross-check: every field run_record.py writes is in the log schema.
        d = tempfile.mkdtemp()
        result = os.path.join(d, "result.json")
        with open(result, "w") as fh:
            json.dump({"ok": True, "cost_usd": 0.4, "num_turns": 6, "duration_ms": 42000}, fh)
        for extra in (["--result", result, "--validated", fixture("output-drafts.json"), "--input", fixture("comments.json")],
                      ["--reason", "cost_cap"]):
            out = os.path.join(d, "rec.json")
            proc = run_cli("run_record.py", "write", "--out", out, "--run-id", "100-1", "--attempt", "1",
                           "--identity", "example-analyst", "--plugin", "staff-product", "--agent", "analyst",
                           "--model", "claude-sonnet-5-5", "--staff-sha", "a" * 40, "--product-sha", "b" * 40,
                           "--trigger-type", "comment", "--trigger-ref", "example/shop#7",
                           "--plugins-root", os.path.join(STAFF, "plugins"), *extra)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(out) as fh:
                entry = arl.entry_from_record(json.load(fh))
            self.assertIsNone(arl.schema_error(entry), extra)

    def test_refusal_codes_skill_version_and_eval_set_are_optional(self):
        # Records from older harness pins carry none of the three and still pass.
        old = first("agent_run")
        for field in ("refusal_codes", "skill_version", "eval_set"):
            self.assertNotIn(field, old)
        self.assertIsNone(arl.schema_error(old))
        good = {"refusal_codes": [["schema_invalid"], ["ba.turn_schema", "build_failed"], []],
                "skill_version": [None, "1.2.0"], "eval_set": [None, "visible", "hidden", "promotion"]}
        for field, values in good.items():
            for value in values:
                with self.subTest(field, value=value):
                    e = first("agent_run")
                    e[field] = value
                    self.assertIsNone(arl.schema_error(e))
        bad = {"refusal_codes": [["schema invalid"], ["Schema_invalid"], ["a", "a"], "schema_invalid",
                                 ["a.b.c"], [f"c{n}" for n in range(51)], ["x" * 81]],
               "skill_version": ["the latest one"], "eval_set": ["golden", "live"]}
        for field, values in bad.items():
            for value in values:
                with self.subTest(field, value=str(value)[:30]):
                    e = first("agent_run")
                    e[field] = value
                    self.assertIsNotNone(arl.schema_error(e))

    def test_refused_run_record_is_a_valid_entry(self):
        d = tempfile.mkdtemp()
        result = os.path.join(d, "result.json")
        with open(result, "w") as fh:
            json.dump({"ok": False, "reason": "schema_invalid", "refusal_codes": ["ba.turn_schema"]}, fh)
        out = os.path.join(d, "rec.json")
        proc = run_cli("run_record.py", "write", "--out", out, "--run-id", "100-1", "--attempt", "1",
                       "--identity", "example-analyst", "--plugin", "staff-product", "--agent", "analyst",
                       "--model", "claude-sonnet-5-5", "--staff-sha", "a" * 40, "--product-sha", "b" * 40,
                       "--trigger-type", "comment", "--trigger-ref", "example/shop#7", "--result", result,
                       "--reason", "schema_invalid")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(out) as fh:
            entry = arl.entry_from_record(json.load(fh))
        self.assertEqual((entry["status"], entry["refusal_codes"]), ("crashed", ["ba.turn_schema", "schema_invalid"]))
        self.assertIsNone(arl.schema_error(entry))

    def test_rejects_free_text_and_unknown_fields(self):
        cases = {
            "prose in role": ("agent_run", lambda e: e["role"].__setitem__("note", "The model said hello")),
            "unknown field": ("agent_run", lambda e: e.__setitem__("transcript", "x")),
            "bad status": ("agent_run", lambda e: e.__setitem__("status", "fine")),
            "reason with spaces": ("agent_run", lambda e: e["validation"].__setitem__("reason", "schema invalid")),
            "verdict outside set": ("verdict_update", lambda e: e.__setitem__("human_verdict", "duplicate")),
            "minutes over a day": ("verdict_update", lambda e: e.__setitem__("review_minutes", 481)),
            "zero minutes": ("verdict_update", lambda e: e.__setitem__("review_minutes", 0)),
            "note field": ("verdict_update", lambda e: e.__setitem__("note", "looks fine")),
            "bad item id": ("verdict_update", lambda e: e["items"].__setitem__("first draft", "accepted")),
        }
        for name, (kind, mutate) in cases.items():
            with self.subTest(name):
                e = first(kind)
                mutate(e)
                self.assertIsNotNone(arl.schema_error(e))
        self.assertEqual(arl.schema_error({"record_kind": "timing"}),
                         "record_kind is not one of agent_run, verdict_update, experience, ops_event")

    def test_role_shapes_the_agents_write(self):
        # The role fields run_record.py writes for the architect, developer, test-gen and reviewer.
        shapes = {
            "architect maps": {"options_count": {"ADR-021": 3}, "recommended_option": {"ADR-021": "a"},
                               "if_versions": ["IF-002@1.1.0"], "compat_class": None},
            "versioned cited ids": {"cited_ids": ["IF-002@1.0.0#createOrder", "REQ-004/AC-001"]},
            "reviewer findings": {"findings": [{"id": "F-1", "severity": "major", "classification": "issue"}],
                                  "readiness_verdict": "not_ready"},
        }
        for name, role in shapes.items():
            with self.subTest(name):
                e = first("agent_run")
                e["role"] = role
                self.assertIsNone(arl.schema_error(e))

    def test_role_still_rejects_free_text_and_nesting(self):
        cases = {
            "prose in a map": {"recommended_option": {"ADR-021": "the second one"}},
            "prose map key": {"options_count": {"which ADR": 3}},
            "map in a map": {"options_count": {"ADR-021": {"x": 1}}},
            "prose in a record": {"findings": [{"id": "F-1", "note": "looks wrong to me"}]},
            "list in a record": {"findings": [{"id": "F-1", "ids": ["a"]}]},
            "camelCase record key": {"findings": [{"findingId": "F-1"}]},
        }
        for name, role in cases.items():
            with self.subTest(name):
                e = first("agent_run")
                e["role"] = role
                self.assertIsNotNone(arl.schema_error(e))

    def test_check_fails_closed_on_redaction(self):
        e = first("agent_run")
        e["role"]["req_ids"] = ["sk-ant-abcdefghij123456"]  # passes the token pattern, fails redaction
        self.assertIsNone(arl.schema_error(e))
        with self.assertRaises(HarnessError) as ctx:
            arl.check(e)
        self.assertEqual(ctx.exception.reason, "redaction_hit")
        self.assertNotIn("sk-ant", str(ctx.exception))


class CommentStoreTest(unittest.TestCase):
    def test_body_round_trip(self):
        e = first("verdict_update")
        body = arl.render_body(e)
        self.assertTrue(body.startswith(arl.MARKER))
        self.assertEqual(arl.parse_body(body), e)
        self.assertEqual(arl.parse_body(body.replace("\n", "\r\n")), e)
        self.assertIsNone(arl.parse_body("just a comment"))
        self.assertIsNone(arl.parse_body(arl.MARKER + "\nx\n```json\n{not json}\n```\n"))

    def test_export_trusts_only_the_recorder(self):
        good, other = first("agent_run"), first("verdict_update")
        invalid = dict(good, status="fine")
        comments = [
            {"user": {"login": BOT}, "body": arl.render_body(good), "created_at": "t", "updated_at": "t"},
            {"user": {"login": "test-operator"}, "body": arl.render_body(other)},   # spoofed by a human
            {"user": {"login": "example-analyst[bot]"}, "body": arl.render_body(other)},  # another bot
            {"user": {"login": BOT}, "body": "Outcome store notice"},
            {"user": {"login": BOT}, "body": arl.render_body(invalid)},
            {"user": {"login": BOT}, "body": arl.render_body(other), "created_at": "t", "updated_at": "u"},
        ]
        entries, counts = arl.entries_from_comments(comments, BOT)
        self.assertEqual(entries, [good, other])
        self.assertEqual(counts, {"kept": 2, "other_author": 2, "not_entry": 1, "invalid": 1, "edited": 1})

    def test_dedupe_keeps_latest_run_entry_and_one_per_review(self):
        run, review = first("agent_run"), first("verdict_update")
        later = dict(run, logged_at="2026-12-01T00:00:00Z", comment_urls=[])
        out = arl.dedupe([run, review, later, copy.deepcopy(review)])
        self.assertEqual(len(out), 2)
        self.assertIn(later, out)

    def test_issue_transport_creates_monthly_issue_once(self):
        gh = FakeGh()
        d = tempfile.mkdtemp()
        e1, e2 = first("agent_run"), first("verdict_update")
        url1 = arl.append_issue("example/shop", e1, BOT, run=gh, workdir=d)
        url2 = arl.append_issue("example/shop", e2, BOT, run=gh, workdir=d)
        self.assertEqual([i["title"] for i in gh.issues], ["Staff outcome store 2026-11"])
        self.assertTrue(url1.endswith("issues/100#issuecomment-5000"))
        self.assertTrue(url2.endswith("issues/100#issuecomment-5001"))
        self.assertEqual(os.listdir(d), [])  # temp body files removed
        dec = dict(e1, logged_at="2026-12-01T00:00:00Z", run_id="300-1")
        arl.append_issue("example/shop", dec, BOT, run=gh, workdir=d)
        self.assertEqual(len(gh.issues), 2)
        entries, counts = arl.entries_from_comments(arl.fetch_comments("example/shop", BOT, run=gh), BOT)
        self.assertEqual([e["run_id"] for e in entries], [e1["run_id"], e2["run_id"], "300-1"])
        entries, _ = arl.entries_from_comments(arl.fetch_comments("example/shop", BOT, run=gh, since="2026-12"), BOT)
        self.assertEqual([e["run_id"] for e in entries], ["300-1"])

    def test_issues_from_other_authors_are_not_the_store(self):
        gh = FakeGh()
        gh.issues.append({"number": 7, "title": "Staff outcome store 2026-11", "user": {"login": "someone"}})
        arl.append_issue("example/shop", first("agent_run"), BOT, run=gh, workdir=tempfile.mkdtemp())
        self.assertEqual([i["number"] for i in gh.issues], [7, 101])
        self.assertNotIn(7, gh.comments)

    def test_missing_label_fails_closed(self):
        with self.assertRaises(HarnessError) as ctx:
            arl.append_issue("example/shop", first("agent_run"), BOT, run=FakeGh(label_applies=False),
                             workdir=tempfile.mkdtemp())
        self.assertEqual(ctx.exception.reason, "log_store_failed")


class LedgerTest(unittest.TestCase):
    def test_month_rolls_over_to_a_new_issue_near_the_cap(self):
        gh = FakeGh()
        gh.issues.append({"number": 50, "title": "Staff outcome store 2026-11", "user": {"login": BOT},
                          "labels": [{"name": arl.LOG_LABEL}], "comments": arl.ROLLOVER_AT - 1})
        ledger = arl.Ledger("example/ledger", BOT, run=gh, workdir=tempfile.mkdtemp())
        e = first("agent_run")
        ledger.append(e)                                   # the last slot in issue 50
        ledger.append(dict(e, run_id="101-1"))             # opens the month's second issue
        ledger.append(dict(e, run_id="102-1"))
        self.assertEqual([(i["number"], i["title"]) for i in gh.issues],
                         [(50, "Staff outcome store 2026-11"), (101, "Staff outcome store 2026-11")])
        self.assertEqual((len(gh.comments[50]), len(gh.comments[101])), (1, 2))
        lists = [c for c in gh.calls if "-X" not in c and "comments?per_page=100" not in c[-1]]
        self.assertEqual(len(lists), 1)                    # the issue list is read once per job
        self.assertLess(arl.ROLLOVER_AT, arl.COMMENT_CAP)
        # Readers treat both issues as one log, ordered by creation time, then record key.
        entries, _ = arl.entries_from_comments(arl.Ledger("example/ledger", BOT, run=gh).comments(month="2026-11"), BOT)
        self.assertEqual([x["run_id"] for x in entries], [e["run_id"], "101-1", "102-1"])

    def test_same_second_entries_order_by_record_key(self):
        a, b = first("agent_run"), dict(first("agent_run"), run_id="000-1")
        comments = [{"user": {"login": BOT}, "body": arl.render_body(x), "created_at": "2026-11-20T10:00:00Z"}
                    for x in (a, b)]
        entries, _ = arl.entries_from_comments(comments, BOT)
        self.assertEqual([x["run_id"] for x in entries], ["000-1", a["run_id"]])

    def test_writer_filter_on_issues_and_comments(self):
        gh = FakeGh()
        arl.append_issue("example/ledger", first("agent_run"), BOT, run=gh, workdir=tempfile.mkdtemp())
        # Another writer login sees no store issue and opens its own; the first writer never reads it.
        other = "github-actions[bot]"
        self.assertEqual(arl.log_issues("example/ledger", other, gh), [])
        self.assertEqual(len(arl.entries_from_comments(arl.fetch_comments("example/ledger", BOT, run=gh), other)[0]), 0)
        for bad in (None, "", "not a login!"):
            with self.subTest(writer=bad), self.assertRaises(HarnessError) as ctx:
                arl.Ledger("example/ledger", bad, run=gh)
            self.assertEqual(ctx.exception.reason, "log_store_failed")


class PacingTest(unittest.TestCase):
    class Clock:
        def __init__(self):
            self.t, self.sleeps = 0.0, []

        def sleep(self, s):
            self.sleeps.append(round(s, 3))
            self.t += s

        def __call__(self):
            return self.t

    def setUp(self):
        quiet = contextlib.redirect_stdout(io.StringIO())  # the ::warning:: lines on each retry
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def paced(self, run, clock):
        return arl.Paced(run=run, sleep=clock.sleep, clock=clock, interval=1.0, backoff=(60, 120))

    def test_writes_are_spaced_and_reads_are_not(self):
        clock, calls = self.Clock(), []
        paced = self.paced(lambda args: calls.append(args) or "ok", clock)
        paced(["-X", "POST", "repos/a/b/issues/1/comments"])
        paced(["-X", "POST", "repos/a/b/issues/1/comments"])
        paced(["repos/a/b/issues"])
        clock.t += 5
        paced(["-X", "POST", "repos/a/b/issues/1/comments"])
        self.assertEqual(clock.sleeps, [1.0])
        self.assertEqual(len(calls), 4)

    def test_backs_off_on_rate_limits_then_succeeds(self):
        clock, results = self.Clock(), [arl.RateLimited(), arl.RateLimited(), "url"]

        def run(args):
            r = results.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        paced = self.paced(run, clock)
        self.assertEqual(paced(["-X", "POST", "repos/a/b/issues/1/comments"]), "url")
        self.assertEqual([s for s in clock.sleeps if s >= 60], [60, 120])
        self.assertEqual(paced.retries, 2)

    def test_fails_closed_when_retries_run_out(self):
        clock, calls = self.Clock(), []

        def run(args):
            calls.append(args)
            raise arl.RateLimited()
        with self.assertRaises(HarnessError) as ctx:
            self.paced(run, clock)(["-X", "POST", "repos/a/b/issues"])
        self.assertEqual(ctx.exception.reason, "log_store_failed")
        self.assertEqual(len(calls), 3)

    def test_other_failures_are_not_retried(self):
        clock, calls = self.Clock(), []

        def run(args):
            calls.append(args)
            raise HarnessError("log_store_failed", "gh api failed")
        with self.assertRaises(HarnessError):
            self.paced(run, clock)(["-X", "POST", "repos/a/b/issues"])
        self.assertEqual((len(calls), clock.sleeps), (1, []))

    def test_rate_limit_detection(self):
        self.assertTrue(arl._rate_limited("gh: You have exceeded a secondary rate limit. (HTTP 403)"))
        self.assertTrue(arl._rate_limited("gh: API rate limit exceeded for installation (HTTP 403)"))
        self.assertTrue(arl._rate_limited("gh: Too Many Requests (HTTP 429)"))
        self.assertFalse(arl._rate_limited("gh: Resource not accessible by integration (HTTP 403)"))
        self.assertFalse(arl._rate_limited("gh: Not Found (HTTP 404)"))


class CliTest(unittest.TestCase):
    def test_append_jsonl_and_export(self):
        d = tempfile.mkdtemp()
        log = os.path.join(d, "runs.jsonl")
        rec = first("agent_run")
        for k in ("log_version", "logged_at"):
            rec.pop(k)
        rec_path = os.path.join(d, "run-record.json")
        with open(rec_path, "w") as fh:
            json.dump(rec, fh)
        proc = run_cli("append_run_log.py", "append", "--record", rec_path, "--jsonl", log)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entry_path = os.path.join(d, "entry.json")
        with open(entry_path, "w") as fh:
            json.dump(first("verdict_update"), fh)
        self.assertEqual(run_cli("append_run_log.py", "append", "--entry", entry_path, "--jsonl", log).returncode, 0)
        entries = arl.read_jsonl(log)
        self.assertEqual([e["record_kind"] for e in entries], ["agent_run", "verdict_update"])
        self.assertEqual(entries[0]["log_version"], 1)

        comments = [{"user": {"login": BOT}, "body": arl.render_body(e)} for e in entries]
        cpath, out = os.path.join(d, "comments.json"), os.path.join(d, "export.jsonl")
        with open(cpath, "w") as fh:
            json.dump(comments, fh)
        proc = run_cli("append_run_log.py", "export", "--comments-file", cpath, "--out", out)
        self.assertEqual(proc.returncode, 2)  # no writer named: fails closed
        self.assertIn("--writer", proc.stderr)
        proc = run_cli("append_run_log.py", "export", "--comments-file", cpath, "--writer", BOT, "--out", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("kept 2", proc.stdout)
        self.assertEqual(sorted(e["record_kind"] for e in arl.read_jsonl(out)), ["agent_run", "verdict_update"])

    def test_invalid_entry_is_not_appended(self):
        d = tempfile.mkdtemp()
        log, entry_path = os.path.join(d, "runs.jsonl"), os.path.join(d, "entry.json")
        with open(entry_path, "w") as fh:
            json.dump(dict(first("verdict_update"), note="free text"), fh)
        proc = run_cli("append_run_log.py", "append", "--entry", entry_path, "--jsonl", log)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("log_invalid", proc.stderr)
        self.assertFalse(os.path.exists(log))

    def test_bad_jsonl_line_fails_closed(self):
        d = tempfile.mkdtemp()
        log = os.path.join(d, "runs.jsonl")
        with open(LOG) as src, open(log, "w") as fh:
            fh.write(src.readline())
            fh.write('{"record_kind": "agent_run"}\n')
        with self.assertRaises(HarnessError) as ctx:
            arl.read_jsonl(log)
        self.assertEqual(ctx.exception.reason, "log_invalid")
        self.assertIn(":2", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
