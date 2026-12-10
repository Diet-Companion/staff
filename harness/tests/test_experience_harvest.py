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
        if args[1] == "graphql":
            params = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a in ("-f", "-F"))
            path = f"graphql:{params['number']}" + (f":{params['after']}" if "after" in params else "")
            self.paths.append(path)
            if path not in self.responses:
                return 1, b"", "gh: Could not resolve to a PullRequest"
            return 0, json.dumps(self.responses[path]).encode(), ""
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
            # The human's own PR #22: no run drafted it, so the subject run is the reviewer's own (S-GEN-074).
            (("acme/shop#22 comment 104", "RC-1|REQ-001|S-BA-007"),
             tuple(self.h.code_lists.finding("reviewer/requirements", "RC-1", "none", "minor")), "503-1", "503-1",
             "reviewer/requirements", None),
        })
        c = self.counts["reviewer_finding"]
        # Staff-review blocks count on any PR (S-GEN-074): the ticket #10 is dropped, and so is #23,
        # whose agent/* branch isn't the prefix owner's.
        self.assertEqual(c["dropped"], {"agent_not_reviewer": 1, "author_unexpected": 1, "not_pr": 1,
                                        "pr_author_unexpected": 1})
        self.assertEqual(c["skipped"], {})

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
            # The outcome follows the block's `recommended`, here b.
            (("acme/shop#12 comment 404", "Q-32"), ("clarification", "recommended", "recommended"), "801-1"),
            # A staff-review block's question on an agent PR; the reviewer's run asked it.
            (("acme/shop#20 comment 107", "Q-5"), ("clarification", "alternative"), "505-1"),
        })
        c = self.counts["question"]
        self.assertEqual(c["skipped"], {"ignored_answer": 3})   # repeat in the same comment, later repeat, late line
        # Q-6 sits in a staff-review block on a ticket; Q-33's `recommended` is no option label.
        self.assertEqual(c["dropped"], {"answer_author_unexpected": 1, "block_invalid": 1, "not_pr": 1})

    def test_reviewer_question_on_a_human_pr_is_asked_by_the_reviewer(self):
        fx = load("harvest/github.json")
        comments = fx["responses"]["repos/acme/shop/issues/comments"]
        block = {"schema": "staff-review:v1", "agent": "reviewer/requirements", "area": None, "run_id": "509-1",
                 "reviewed_sha": "c" * 40, "verdict": "ready_with_questions", "findings": [],
                 "questions": [{"id": "Q-9", "kind": "scope", "options": [{"label": "a"}, {"label": "b"}],
                                "recommended": "a"}]}
        comments.append({"id": 120, "issue_url": "https://api.github.com/repos/acme/shop/issues/22",
                         "user": {"id": 2004}, "created_at": "2026-11-20T10:00:00Z",
                         "updated_at": "2026-11-20T10:00:00Z",
                         "body": "Review.\n\n<!-- staff-review:v1\n" + json.dumps(block) + "\n-->"})
        recs = by_source(harvest(ready={"question"}, fixture=fx).run(D(2026, 11, 27), D(2026, 11, 27)), "question")
        self.assertEqual([(r["item_ref"], r["drafting_run_id"], r["agent"], r["class_code"][1]) for r in recs],
                         [(["acme/shop#22 comment 120", "Q-9"], "509-1", "reviewer/requirements", "free")])

    def test_question_attribution(self):
        got = {r["item_ref"][1]: (r["agent"], r["area"]) for r in by_source(self.records, "question")}
        self.assertEqual(got["Q-5"], ("reviewer/code", "catalog"))
        self.assertEqual(got["Q-32"], ("architect", "catalog"))

    def test_free_outcome_belongs_to_question_day_plus_seven(self):
        h = harvest(ready={"question"})
        self.assertEqual(by_source(h.run(D(2026, 11, 30), D(2026, 11, 30)), "question"), [])
        h = harvest(ready={"question"})
        recs = h.run(D(2026, 12, 7), D(2026, 12, 7))   # 303's Q-1 was answered, so nothing free on day 7
        self.assertEqual(recs, [])

    def test_changes_requested(self):
        recs = by_source(self.records, "changes_requested")
        got = sorted((r["item_ref"][0], r["class_code"][0]) for r in recs)
        self.assertEqual(got, [
            ("acme/shop#20 review 10", "review_round.none"),       # no reason line
            ("acme/shop#20 review 2", "review_round.design"),      # `reason: design`
            ("acme/shop#20 review 2", "review_round.tests"),       # `reason tests`, twice: one item
            ("acme/shop#20 review 8", "review_round.none"),        # body edited after submission
            ("acme/shop#20 review 9", "review_round.other"),       # unknown code; edited before submission
        ])
        for r in recs:
            self.assertEqual((r["drafting_run_id"], r["agent"], r["area"], r["reason_list_version"]),
                             ("401-1", "developer", None, 1))
        self.assertEqual({r["item_ref"][0]: r["event_at"] for r in recs}["acme/shop#20 review 2"], "2026-12-01T10:00:00Z")
        c = self.counts["changes_requested"]
        self.assertEqual(c["dropped"], {"author_unexpected": 1, "pr_author_unexpected": 1})
        # Commit no longer on the PR (no trailer); review 8's two reason lines were ignored.
        self.assertEqual(c["skipped"], {"ignored_reason_line": 2, "no_subject_run": 1})

    def test_every_item_carries_its_event_time(self):
        for r in self.records:
            self.assertRegex(r["event_at"], r"^2026-1[12]-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")

    def test_counts_record_is_counts_only_and_valid(self):
        import record
        rec = self.h.counts_record()
        self.assertEqual((rec["record_kind"], rec["event"], rec["run_id"]), ("ops_event", "harvest_counts", "900-1"))
        self.assertNotIn("failed_check", rec["sources"])   # not harvested: not counted here
        self.assertEqual(rec["sources"]["changes_requested"]["skipped"], {"ignored_reason_line": 2, "no_subject_run": 1})
        entry = arl.entry_from_record(record.with_duplicate_key_skips(rec, {}), "2026-12-06T03:00:00Z")
        self.assertIsNone(arl.schema_error(entry))
        self.assertNotIn("acme/shop", json.dumps(rec))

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
        self.assertEqual({s for s, r in eh.SOURCE_STATUS.items() if r is None},
                         {"changes_requested", "reviewer_finding", "question"})
        self.assertEqual(set(eh.SOURCE_STATUS), set(eh.SOURCES))

    def test_default_run_harvests_the_ready_sources(self):
        fx = load("harvest/github.json")
        h = eh.Harvest(eh.Reader(eh.GhApi(run=FakeGh(fx["responses"]), sleep=lambda s: None), fx["repo"]),
                       load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                       load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(), "900-1")
        recs = h.run(self.DAY, self.DAY)
        self.assertEqual({r["source"] for r in recs}, {"changes_requested", "reviewer_finding", "question"})
        key = lambda r: json.dumps([r["source"], r["item_ref"], r["class_code"]])
        self.assertEqual({key(r) for r in recs},
                         {key(r) for r in self.records if r["source"] in ("changes_requested", "reviewer_finding", "question")})
        counts = h.counts.as_dict()
        for source in ("failed_check", "defect_item", "design_request"):
            self.assertEqual(counts[source]["status"], "source_not_ready")
        self.assertEqual(h.counts_record()["check"], {"name": "experience-harvest", "version": "4"})

    def test_overlapping_windows_give_the_same_keys(self):
        key = lambda r: json.dumps([r["source"], r["item_ref"], r["class_code"]])
        one = {key(r) for r in self.records if r["source"] in ("reviewer_finding", "question")}
        wide = {key(r) for r in harvest(run_id="902-1").run(D(2026, 11, 30), D(2026, 12, 2))
                if r["source"] in ("reviewer_finding", "question")}
        self.assertTrue(one < wide)   # the wider window adds other days' items, never a second key for day 1's
        self.assertIn(key({"source": "reviewer_finding", "item_ref": ["acme/shop#20 comment 105", "CC-1|late"],
                           "class_code": ["CC-1", "unrequested", "minor"]}), wide)


class ReviewReasonTest(unittest.TestCase):
    def write(self, data):
        path = os.path.join(tempfile.mkdtemp(), "reasons.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        return path

    def test_reason_lines(self):
        body = "Text.\nreason tests\nreason: design\n  reason scope  \nReason security\nreason tests twice\nreasons fact"
        self.assertEqual(eh.reason_lines(body), ["tests", "design", "scope"])
        self.assertEqual(eh.reason_lines(None), [])

    def test_shipped_list_is_the_decided_starting_list(self):
        r = eh.ReviewReasons()
        self.assertEqual(r.version, 1)
        self.assertEqual(r.active, {"requirement", "defect", "tests", "design", "fact", "scope", "split",
                                    "convention", "security", "other"})   # docs/decisions.md 2026-12-06

    def test_retired_and_unknown_codes_are_other(self):
        r = eh.ReviewReasons(self.write({"version": 3, "codes": {"tests": {"status": "active"},
                                                                 "fact": {"status": "retired"}}}))
        self.assertEqual(r.classes(["fact", "tests", "flaky", "tests"]), ["review_round.other", "review_round.tests"])
        self.assertEqual(r.classes([]), ["review_round.none"])

    def test_malformed_list_fails_closed(self):
        for data in ({"version": 0, "codes": {"tests": {"status": "active"}}},
                     {"version": 1, "codes": {}},
                     {"version": 1, "codes": {"Tests": {"status": "active"}}},
                     {"version": 1, "codes": {"tests": {"status": "maybe"}}}):
            with self.subTest(data=data), self.assertRaises(HarnessError):
                eh.ReviewReasons(self.write(data))


class EditMarkerTest(unittest.TestCase):
    DAY = D(2026, 12, 1)

    def run_with(self, mutate):
        fx = load("harvest/github.json")
        mutate(fx["responses"])
        return harvest(ready={"changes_requested"}, fixture=fx).run(self.DAY, self.DAY)

    def test_markers_are_read_once_per_pr_and_paged(self):
        fx = load("harvest/github.json")
        fake = FakeGh(fx["responses"])
        h = eh.Harvest(eh.Reader(eh.GhApi(run=fake, sleep=lambda s: None), fx["repo"]),
                       load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                       load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(), "900-1",
                       ready={"changes_requested"})
        h.run(self.DAY, self.DAY)
        self.assertEqual([p for p in fake.paths if p.startswith("graphql")], ["graphql:20", "graphql:20:c1"])

    def test_a_review_missing_from_the_markers_fails_closed(self):
        def drop_review_10(r):
            r["graphql:20:c1"]["data"]["repository"]["pullRequest"]["reviews"]["nodes"].pop()
        with self.assertRaises(HarnessError) as ctx:
            self.run_with(drop_review_10)
        self.assertEqual(ctx.exception.reason, "input_fetch_failed")

    def test_graphql_errors_and_bad_markers_fail_closed(self):
        for name, mutate in (
                ("errors", lambda r: r.__setitem__("graphql:20", {"errors": [{"type": "NOT_FOUND"}], "data": None})),
                ("no pull request", lambda r: r.__setitem__("graphql:20", {"data": {"repository": {"pullRequest": None}}})),
                ("bad time", lambda r: r["graphql:20:c1"]["data"]["repository"]["pullRequest"]["reviews"]["nodes"][0]
                 .__setitem__("lastEditedAt", "yesterday")),
                ("no request served", lambda r: r.pop("graphql:20"))):
            with self.subTest(name), self.assertRaises(HarnessError):
                self.run_with(mutate)

    def test_no_marker_read_without_an_in_window_operator_review(self):
        fx = load("harvest/github.json")
        fake = FakeGh(fx["responses"])
        h = eh.Harvest(eh.Reader(eh.GhApi(run=fake, sleep=lambda s: None), fx["repo"]),
                       load_operator_ids(os.path.join(HARVEST, "operators.yml")),
                       load_identities(os.path.join(HARVEST, "identities.yml")), eh.CodeLists(), "900-1",
                       ready={"changes_requested"})
        h.run(D(2026, 11, 29), D(2026, 11, 29))
        self.assertFalse([p for p in fake.paths if p.startswith("graphql")])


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

    def test_escaped_block_parses(self):
        # The write stages escape <, > and -- inside the JSON (render_review.py), so a block can't close early.
        body = 'Text\n<!-- staff-items:v1\n{"agent":"analyst","x":"\\u003c!-\\u002d \\u003e"}\n-->\nmore'
        self.assertEqual(eh._json_block(eh.ITEMS_BLOCK, body), {"agent": "analyst", "x": "<!-- >"})
        self.assertIsNone(eh._json_block(eh.REVIEW_BLOCK, body))

    def test_question_entries(self):
        h = harvest(ready={"question"})
        c = {"created_at": dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)}
        who = ("staff-engineering", "architect", "catalog")
        q = {"id": "Q-7", "kind": "adr", "recommended": "a", "blocking": True,
             "options": [{"label": "a", "code": "recommended"}, {"label": "b"}, {"label": "z"}, "x"]}
        got = h._question(c, {"run_id": "1-1"}, q, who)
        self.assertEqual((got["id"], got["kind"], got["labels"], got["codes"], got["recommended"], got["error"]),
                         ("Q-7", "adr", {"a", "b"}, {"a": "recommended"}, "a", None))
        for name, change in (("no recommended", {"recommended": None}), ("list", {"recommended": ["a"]}),
                             ("not a label", {"recommended": "c"}), ("options", {"options": {"a": 1}}),
                             ("id", {"id": "Q-x"}), ("no labels", {"options": [{"label": "A"}]})):
            with self.subTest(name):
                self.assertEqual(h._question(c, {"run_id": "1-1"}, {**q, **change}, who)["error"], "block_invalid")
        self.assertEqual(h._question(c, {}, q, who)["error"], "no_subject_run")
        self.assertEqual(h._question(c, {"run_id": "1-1"}, q, "not_pr")["error"], "not_pr")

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
        self.assertEqual(counts["question"]["dropped"].get("block_invalid"), 2)   # and the fixture's Q-33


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
        self.assertEqual([r.get("source", r["record_kind"]) for r in records],
                         ["changes_requested"] * 5 + ["question"] * 8 + ["reviewer_finding"] * 3
                         + ["ops_event"])   # sorted by key; the counts record goes last
        self.assertEqual((counts["records"], counts["handoff"]), (16, 17))
        self.assertNotIn("acme/shop", summary)   # no refs, no content: counts only
        self.assertIn("source_not_ready (no_check_registry)", summary)
        self.assertIn("| question | harvested | 8 |", summary)


class EmptyWindowTest(unittest.TestCase):
    def test_nothing_to_cover_seals_nothing(self):
        fx = load("harvest/github.json")
        with tempfile.TemporaryDirectory() as tmp:
            p = lambda name: os.path.join(tmp, name)
            args = SimpleNamespace(today="2026-12-02", last_covered="2026-12-01", mode="schedule", first_day=None,
                                   last_day=None, repo=fx["repo"], run_id="900-1",
                                   operators=os.path.join(HARVEST, "operators.yml"),
                                   identities=os.path.join(HARVEST, "identities.yml"), staff_root=eh.STAFF_ROOT,
                                   out_records=p("r.json"), out_counts=p("c.json"), out_last_covered=p("d.txt"),
                                   summary=None)
            counts = eh.cmd_run(args, api=eh.GhApi(run=FakeGh(fx["responses"])))
            with open(p("r.json")) as fh:
                self.assertEqual(json.load(fh), [])
        self.assertEqual((counts["records"], counts["handoff"]), (0, 0))


class GovernanceTest(unittest.TestCase):
    def test_staff_identity_list_and_operator_ids_load(self):
        staff = os.path.dirname(eh.HERE)
        ids = load_identities(os.path.join(staff, "governance", "identities.yml"))
        for identity in ("staff-product", "staff-engineering", "staff-qa", "staff-review"):
            self.assertTrue(ids[identity], identity)
        self.assertTrue(load_operator_ids(os.path.join(staff, "governance", "operators.yml")))


if __name__ == "__main__":
    unittest.main()
