"""Experience harvest (S-GEN-074, S-DEVOPS-061) on synthetic fixtures: window math, each source,
author and attribution drops, question outcomes, key stability, `other` mapping, the last
covered day, and the code-host client's pagination and backoff. Fixture text is synthetic."""
import datetime as dt
import io
import json
import os
import tempfile
import unittest
import zipfile
from types import SimpleNamespace

from helpers import FIXTURES, load

import append_run_log as arl
import experience_harvest as eh
from common import HarnessError
from contract import load_identities, load_operator_ids

HARVEST = os.path.join(FIXTURES, "harvest")
D = dt.date


class FakeGh:
    """Serves fixture responses to GhApi as `gh api` would, page by page."""

    def __init__(self, responses, raw=None, failures=None):
        self.responses, self.raw, self.failures = responses, raw or {}, list(failures or [])
        self.paths = []

    def __call__(self, args):
        if self.failures:
            return 1, b"", self.failures.pop(0)
        path = args[3]
        params = dict(a.split("=", 1) for a in args[args.index(path) + 1:] if "=" in a and not a.startswith("Accept"))
        self.paths.append(path)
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


def harvest(ready=None, run_id="900-1", fixture=None):
    fx = fixture or load("harvest/github.json")
    api = eh.GhApi(run=FakeGh(fx["responses"]), sleep=lambda s: None)
    h = eh.Harvest(eh.Reader(api, fx["repo"]), load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                   load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(),
                   run_id, ready=set(eh.SOURCES) - {"failed_check"} if ready is None else ready)
    return h


def by_source(records, source):
    return [r for r in records if r["source"] == source]


class WindowTest(unittest.TestCase):
    TODAY = D(2026, 12, 6)

    def test_schedule_starts_after_last_covered_day(self):
        self.assertEqual(eh.compute_window("schedule", self.TODAY, D(2026, 12, 3)),
                         (D(2026, 12, 4), D(2026, 12, 5), D(2026, 12, 5)))

    def test_schedule_caps_at_seven_days(self):
        self.assertEqual(eh.compute_window("schedule", self.TODAY, D(2026, 11, 1)),
                         (D(2026, 11, 2), D(2026, 11, 8), D(2026, 11, 8)))

    def test_schedule_never_past_yesterday(self):
        self.assertEqual(eh.compute_window("schedule", self.TODAY, D(2026, 12, 5)), (None, None, D(2026, 12, 5)))

    def test_first_run_covers_yesterday(self):
        self.assertEqual(eh.compute_window("schedule", self.TODAY, "none"),
                         (D(2026, 12, 5), D(2026, 12, 5), D(2026, 12, 5)))

    def test_missing_artifact_fails_closed_on_schedule(self):
        with self.assertRaises(HarnessError) as ctx:
            eh.compute_window("schedule", self.TODAY, "missing")
        self.assertEqual(ctx.exception.reason, "artifact_missing")

    def test_dispatch_cut_to_seven_days_and_yesterday(self):
        self.assertEqual(eh.compute_window("dispatch", self.TODAY, "missing", D(2026, 10, 1), D(2026, 10, 31)),
                         (D(2026, 10, 1), D(2026, 10, 7), D(2026, 10, 7)))
        self.assertEqual(eh.compute_window("dispatch", self.TODAY, "none", D(2026, 12, 3), D(2026, 12, 9)),
                         (D(2026, 12, 3), D(2026, 12, 5), D(2026, 12, 5)))

    def test_dispatch_never_moves_last_covered_day_back(self):
        self.assertEqual(eh.compute_window("dispatch", self.TODAY, D(2026, 12, 4), D(2026, 11, 1), D(2026, 11, 3)),
                         (D(2026, 11, 1), D(2026, 11, 3), D(2026, 12, 4)))

    def test_dispatch_rejects_bad_ranges(self):
        for first, last in ((D(2026, 12, 3), D(2026, 12, 2)), (D(2026, 12, 6), D(2026, 12, 7)), (None, D(2026, 12, 1))):
            with self.assertRaises(HarnessError) as ctx:
                eh.compute_window("dispatch", self.TODAY, "none", first, last)
            self.assertEqual(ctx.exception.reason, "window_invalid")

    def test_parse_day_is_strict(self):
        for text in ("2026-2-01", "2026-02-30", "yesterday", None):
            with self.assertRaises(HarnessError):
                eh.parse_day(text)


class SourcesTest(unittest.TestCase):
    DAY = D(2026, 12, 1)

    @classmethod
    def setUpClass(cls):
        cls.h = harvest()
        cls.records = cls.h.run(cls.DAY, cls.DAY)
        cls.counts = cls.h.counts.as_dict()

    def test_records_validate_against_the_ledger_schema(self):
        self.assertTrue(self.records)
        for r in self.records:
            self.assertIsNone(arl.schema_error(arl.entry_from_record(r, "2026-12-06T03:00:00Z")), r)

    def test_reviewer_findings(self):
        got = {(tuple(r["item_ref"]), tuple(r["class_code"]), r["drafting_run_id"], r["source_run_id"], r["agent"], r["area"])
               for r in by_source(self.records, "reviewer_finding")}
        self.assertEqual(got, {
            (("acme/shop#20 comment 101", "CC-1|IF-001|x"), ("CC-1", "unrequested", "major"), "400-1", "500-1", "reviewer/code", "catalog"),
            (("acme/shop#20 comment 101", "CC-2|y"), ("other", "other", "major"), "400-1", "500-1", "reviewer/code", "catalog"),
        })
        c = self.counts["reviewer_finding"]
        self.assertEqual(c["dropped"], {"agent_not_reviewer": 1, "author_unexpected": 1})
        self.assertEqual(c["skipped"], {"no_subject_run": 1})   # human PR commit without a trailer

    def test_defect_items_and_attribution(self):
        got = {(tuple(r["item_ref"]), tuple(r["class_code"]), r["agent"]) for r in by_source(self.records, "defect_item")}
        self.assertEqual(got, {
            (("acme/shop#10 comment 201", "D-1"), ("ambiguous",), "developer"),
            (("acme/shop#10 comment 201", "D-2"), ("other",), "developer"),       # unlisted kind
            (("acme/shop#20 comment 205", "D-1"), ("missing",), "test-gen-api"),  # cross-plugin on a DEV PR
        })
        c = self.counts["defect_item"]
        self.assertEqual(c["dropped"], {"agent_not_in_plugin": 1, "agent_not_prefix_owner": 1})
        self.assertEqual(c["skipped"], {"code_list_missing": 1})                # arch-upkeep: no defect list yet

    def test_design_requests(self):
        recs = by_source(self.records, "design_request")
        self.assertEqual([(r["item_ref"], r["class_code"], r["drafting_run_id"], r["source_run_id"]) for r in recs],
                         [(["acme/shop#10 comment 201", "DR-1"], ["interface"], "600-1", None)])

    def test_question_outcomes(self):
        got = {(tuple(r["item_ref"]), tuple(r["class_code"]), r["drafting_run_id"]) for r in by_source(self.records, "question")}
        self.assertEqual(got, {
            # A reused Q-1 resolves to the latest Q-1 before the answer (comment 303), so 301's Q-1 is free.
            (("acme/shop#11 comment 311", "Q-1"), ("rules", "recommended"), "701-1"),
            (("acme/shop#11 comment 301", "Q-1"), ("scope", "free"), "700-1"),
            # Only a non-operator answered Q-2: free.
            (("acme/shop#11 comment 301", "Q-2"), ("intent", "free"), "700-1"),
            # Q-3's only answer came after day 7: free, the late line is ignored.
            (("acme/shop#11 comment 301", "Q-3"), ("priority", "free"), "700-1"),
            # Option codes; an unlisted one becomes `other`.
            (("acme/shop#12 comment 402", "Q-30"), ("drift", "alternative", "other"), "800-1"),
            (("acme/shop#12 comment 402", "Q-31"), ("adr", "recommended", "recommended"), "800-1"),
        })
        c = self.counts["question"]
        self.assertEqual(c["skipped"], {"ignored_answer": 3})   # repeat in the same comment, later repeat, late line
        self.assertEqual(c["dropped"], {"answer_author_unexpected": 1})

    def test_free_outcome_belongs_to_question_day_plus_seven(self):
        h = harvest(ready={"question"})
        self.assertEqual(by_source(h.run(D(2026, 11, 30), D(2026, 11, 30)), "question"), [])
        h = harvest(ready={"question"})
        recs = h.run(D(2026, 12, 7), D(2026, 12, 7))   # 303's Q-1 was answered, so nothing free on day 7
        self.assertEqual(recs, [])

    def test_changes_requested(self):
        recs = by_source(self.records, "changes_requested")
        self.assertEqual([(r["item_ref"], r["class_code"], r["drafting_run_id"], r["agent"], r["area"]) for r in recs],
                         [(["acme/shop#20 review 2"], ["round_2"], "401-1", "developer", None)])
        c = self.counts["changes_requested"]
        self.assertEqual(c["dropped"], {"author_unexpected": 1, "pr_author_unexpected": 1})
        self.assertEqual(c["skipped"], {"no_subject_run": 1})   # commit no longer on the PR, no trailer

    def test_counts_hold_no_text(self):
        text = json.dumps(self.counts)
        self.assertNotIn("Synthetic", text)
        self.assertNotIn("option", text)
        for v in self.counts.values():
            self.assertTrue(all(isinstance(n, int) for n in (*v["dropped"].values(), *v["skipped"].values())))

    def test_keys_stable_across_reruns(self):
        again = harvest(run_id="901-1").run(self.DAY, self.DAY)
        key = lambda r: (r["source"], r["item_ref"], r["class_code"])
        self.assertEqual([key(r) for r in again], [key(r) for r in self.records])
        self.assertEqual({r["run_id"] for r in again}, {"901-1"})

    def test_not_ready_sources_are_skipped_and_counted(self):
        h = harvest(ready={"changes_requested"})
        recs = h.run(self.DAY, self.DAY)
        self.assertEqual({r["source"] for r in recs}, {"changes_requested"})
        counts = h.counts.as_dict()
        for source, reason in eh.SOURCE_STATUS.items():
            if source != "changes_requested":
                self.assertEqual((counts[source]["status"], counts[source]["reason"]), ("source_not_ready", reason or "not_enabled"))
        self.assertFalse(any("comments" in p for p in h.reader.api.run.paths))   # no comment reads at all

    def test_default_readiness(self):
        self.assertEqual({s for s, r in eh.SOURCE_STATUS.items() if r is None}, {"changes_requested"})
        self.assertEqual(set(eh.SOURCE_STATUS), set(eh.SOURCES))


class ParsingTest(unittest.TestCase):
    def test_answer_lines(self):
        body = "Q-1 a\nQ-2: b\n  Q-3: c  \nQ-4 e\nQ-5: a, reasons\n> Q-6 a\nq-7 a\nQ-8:a"
        self.assertEqual(eh.answer_lines(body), [("Q-1", "a"), ("Q-2", "b"), ("Q-3", "c")])

    def test_trailer(self):
        self.assertEqual(eh.trailer_run_id("Subject\n\nBody\n\nStaff-Run-Id: 1-2\nOther: x"), "1-2")
        self.assertIsNone(eh.trailer_run_id("Subject\n\nStaff-Run-Id: 1-2\n\nSigned-off-by: x"))
        self.assertIsNone(eh.trailer_run_id("Subject\n\nStaff-Run-Id: 1-2\nStaff-Run-Id: 3-4"))
        self.assertIsNone(eh.trailer_run_id("Staff-Run-Id: $(bad)"))
        self.assertIsNone(eh.trailer_run_id(None))

    def test_code_lists_map_unknown_values_to_other(self):
        cl = eh.CodeLists()
        self.assertEqual(cl.finding("reviewer/requirements", "RC-4", "duplicate", "blocker"), ["RC-4", "duplicate", "blocker"])
        self.assertEqual(cl.finding("reviewer/requirements", "RC-4", "Duplicate", "critical"), ["RC-4", "other", "other"])
        self.assertEqual(cl.finding("reviewer/unknown", "RC-4", "duplicate", "major"), ["other", "other", "other"])
        self.assertEqual(cl.question("staff-product", "analyst", "scope", "free", None), ["scope", "free"])
        self.assertEqual(cl.question("staff-product", "analyst", "nope", "recommended", "x"), ["other", "recommended", "other"])
        self.assertEqual(cl.defect_kind("staff-product", "analyst", "untestable"), ["untestable"])   # the "*" group
        self.assertEqual(cl.design_need("staff-engineering", "devops", "interface"), ["other"])     # not a devops need

    def test_invalid_blocks_are_dropped(self):
        fx = load("harvest/github.json")
        comments = fx["responses"]["repos/acme/shop/issues/comments"]
        comments.append({"id": 990, "issue_url": "https://api.github.com/repos/acme/shop/issues/10",
                         "user": {"id": 2002}, "created_at": "2026-12-01T09:50:00Z", "updated_at": "2026-12-01T09:50:00Z",
                         "body": "<!-- staff-items:v1\n{not json}\n-->\n<!-- staff-review:v1\n{\"findings\": 3}\n-->"})
        h = harvest(fixture=fx)
        h.run(D(2026, 12, 1), D(2026, 12, 1))
        counts = h.counts.as_dict()
        self.assertEqual(counts["defect_item"]["dropped"].get("block_invalid"), 1)
        self.assertEqual(counts["reviewer_finding"]["dropped"].get("block_invalid"), 1)
        self.assertEqual(counts["question"]["dropped"].get("block_invalid"), 1)


def artifact_zip(text, name=eh.ARTIFACT_FILE):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, text)
    return buf.getvalue()


class LastCoveredTest(unittest.TestCase):
    R = "acme/shop"

    def runs(self, *runs):
        base = {"path": eh.WORKFLOW_PATH, "head_branch": "main", "event": "schedule"}
        return {f"repos/{self.R}/actions/workflows/{eh.WORKFLOW_FILE}/runs": {"total_count": len(runs),
                "workflow_runs": [{**base, **r} for r in runs]}}

    def jobs(self, run_id, harvest="success", record="success"):
        return {f"repos/{self.R}/actions/runs/{run_id}/jobs": {"jobs": [
            {"name": "harvest", "conclusion": harvest}, {"name": "record", "conclusion": record}]}}

    def arts(self, run_id, art_id=None, expired=False):
        items = [] if art_id is None else [{"id": art_id, "name": eh.ARTIFACT_NAME, "expired": expired, "size_in_bytes": 150}]
        return {f"repos/{self.R}/actions/runs/{run_id}/artifacts": {"artifacts": items}}

    def api(self, responses, raw=None):
        return eh.GhApi(run=FakeGh(responses, raw), sleep=lambda s: None)

    def test_reads_last_fully_successful_run(self):
        responses = {**self.runs({"id": 3, "created_at": "2026-12-05T03:00:00Z"}, {"id": 2, "created_at": "2026-12-04T03:00:00Z"},
                                 {"id": 4, "created_at": "2026-12-06T03:00:00Z", "head_branch": "agent/x"}),
                     **self.jobs(3, record="skipped"), **self.jobs(2), **self.arts(2, 77)}
        raw = {f"repos/{self.R}/actions/artifacts/77/zip": artifact_zip("2026-12-03\n")}
        self.assertEqual(eh.last_covered(self.api(responses, raw), self.R, exclude_run=9), "2026-12-03")

    def test_none_without_a_fully_successful_run(self):
        responses = {**self.runs({"id": 3, "created_at": "2026-12-05T03:00:00Z"}), **self.jobs(3, harvest="failure")}
        self.assertEqual(eh.last_covered(self.api(responses), self.R), "none")
        self.assertEqual(eh.last_covered(self.api(self.runs()), self.R), "none")

    def test_missing_when_artifact_expired_or_odd(self):
        base = {**self.runs({"id": 2, "created_at": "2026-12-04T03:00:00Z"}), **self.jobs(2)}
        self.assertEqual(eh.last_covered(self.api({**base, **self.arts(2, 77, expired=True)}), self.R), "missing")
        self.assertEqual(eh.last_covered(self.api({**base, **self.arts(2)}), self.R), "missing")
        for blob in (artifact_zip("not a date"), artifact_zip("2026-12-03", "other.txt"), b"not a zip"):
            raw = {f"repos/{self.R}/actions/artifacts/77/zip": blob}
            self.assertEqual(eh.last_covered(self.api({**base, **self.arts(2, 77)}, raw), self.R), "missing")


class GhApiTest(unittest.TestCase):
    def test_paginates(self):
        fake = FakeGh({"items": [{"n": i} for i in range(5)]})
        api = eh.GhApi(run=fake)
        api.PER_PAGE = 2
        self.assertEqual([x["n"] for x in api.pages("items")], [0, 1, 2, 3, 4])
        self.assertEqual(len(fake.paths), 3)

    def test_backs_off_on_rate_limit_then_succeeds(self):
        slept = []
        fake = FakeGh({"x": {"ok": True}}, failures=["gh: API rate limit exceeded (HTTP 403)", "HTTP 502"])
        self.assertEqual(eh.GhApi(run=fake, sleep=slept.append).get("x"), {"ok": True})
        self.assertEqual(slept, [2.0, 4.0])

    def test_fails_closed_on_other_errors_and_after_retries(self):
        with self.assertRaises(HarnessError) as ctx:
            eh.GhApi(run=FakeGh({}), sleep=lambda s: None).get("missing")
        self.assertEqual(ctx.exception.reason, "input_fetch_failed")
        fake = FakeGh({"x": {}}, failures=["rate limit"] * 10)
        with self.assertRaises(HarnessError):
            eh.GhApi(run=fake, sleep=lambda s: None, retries=3).get("x")


class CliTest(unittest.TestCase):
    def test_run_writes_records_counts_and_date_only(self):
        fx = load("harvest/github.json")
        with tempfile.TemporaryDirectory() as tmp:
            p = lambda name: os.path.join(tmp, name)
            args = SimpleNamespace(today="2026-12-02", last_covered="2026-11-30", mode="schedule", first_day=None,
                                   last_day=None, repo=fx["repo"], run_id="900-1",
                                   operators=os.path.join(HARVEST, "operators.yml"),
                                   identities=os.path.join(HARVEST, "identities.yml"), staff_root=eh.STAFF_ROOT,
                                   out_records=p("r.json"), out_counts=p("c.json"), out_last_covered=p("d.txt"),
                                   summary=p("s.md"))
            counts = eh.cmd_run(args, api=eh.GhApi(run=FakeGh(fx["responses"])))
            with open(p("r.json")) as fh:
                records = json.load(fh)
            with open(p("d.txt")) as fh:
                self.assertEqual(fh.read(), "2026-12-01\n")
            with open(p("s.md")) as fh:
                summary = fh.read()
        self.assertEqual(counts["window"], {"first_day": "2026-12-01", "last_day": "2026-12-01"})
        self.assertEqual([r["source"] for r in records], ["changes_requested"])
        self.assertEqual(counts["records"], 1)
        self.assertNotIn("acme/shop", summary)   # no refs, no content: counts only
        self.assertIn("source_not_ready (no_question_block)", summary)


class GovernanceTest(unittest.TestCase):
    def test_staff_identity_list_and_operator_ids_load(self):
        staff = os.path.dirname(eh.HERE)
        ids = load_identities(os.path.join(staff, "governance", "identities.yml"))
        for identity in ("staff-product", "staff-engineering", "staff-qa", "staff-review"):
            self.assertTrue(ids[identity], identity)
        self.assertTrue(load_operator_ids(os.path.join(staff, "governance", "operators.yml")))


if __name__ == "__main__":
    unittest.main()
