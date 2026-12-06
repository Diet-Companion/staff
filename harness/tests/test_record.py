import base64
import copy
import os
import tempfile
import unittest

from helpers import fixture, run_cli
from test_append_run_log import BOT, FakeGh, first

import append_run_log as arl
import handoff
import record
from common import HarnessError
from contract import load_operators
from nacl.public import PrivateKey

OPERATORS = load_operators(fixture("operators.yml"))
NOW = "2026-11-20T12:00:00Z"
LIVE = "example/shop"


def run_record():
    """A run record as run_record.py writes it: no log_version or logged_at yet."""
    rec = first("agent_run")
    rec.pop("log_version")
    rec.pop("logged_at")
    return rec


def verdict(by="test-operator"):
    return dict(first("verdict_update"), verdict_by=by)


def experience(item="F-1", **over):
    rec = {"record_kind": "experience", "run_id": "500-1", "check": {"name": "experience-harvest", "version": "1"},
           "drafting_run_id": "100-1", "source_run_id": "200-1", "source": "reviewer_finding", "agent": "analyst",
           "area": "orders", "class_code": ["RC-4", "contradicts", "major"],
           "item_ref": ["https://github.com/example/shop/issues/7#issuecomment-9100", item]}
    rec.update(over)
    return rec


def harvest_counts(**sources):
    """The harvest's counts as it hands them off: no duplicate-key skips yet."""
    return {"record_kind": "ops_event", "event": "harvest_counts", "run_id": "500-1",
            "check": {"name": "experience-harvest", "version": "1"},
            "sources": sources or {"reviewer_finding": {"records": 2, "dropped": {"author_unexpected": 1},
                                                        "skipped": {"no_subject_run": 1}}}}


class ListTarget:
    def __init__(self, existing=(), fail_after=None):
        self.existing, self.appended, self.fail_after = list(existing), [], fail_after
        self.reads = []

    def month_entries(self, month):
        self.reads.append(month)
        return [e for e in self.existing if e["logged_at"][:7] == month]

    def append(self, entry):
        if self.fail_after is not None and len(self.appended) >= self.fail_after:
            raise HarnessError("log_store_failed", "rate limited")
        self.appended.append(entry)


def process(records, producer="agent", source_repo=LIVE, target=None):
    target = target or ListTarget()
    counts = record.Counts(len(records))
    record.process(records, producer, source_repo, OPERATORS, target, counts, logged_at=NOW)
    return counts, target


class SchemaTest(unittest.TestCase):
    def test_experience_entry_is_valid_and_strict(self):
        entry = arl.entry_from_record(experience(), NOW)
        self.assertIsNone(arl.schema_error(entry))
        for name, mutate in (("unknown source", lambda e: e.__setitem__("source", "harness_refusal")),
                             ("prose", lambda e: e.__setitem__("note", "x")),
                             ("empty class code", lambda e: e.__setitem__("class_code", [])),
                             ("newline in key part", lambda e: e["item_ref"].__setitem__(1, "F-1\nmore"))):
            with self.subTest(name):
                e = copy.deepcopy(entry)
                mutate(e)
                self.assertIsNotNone(arl.schema_error(e))

    def test_experience_key_and_dedupe(self):
        a = arl.entry_from_record(experience(), NOW)
        b = arl.entry_from_record(experience(run_id="501-1"), "2026-11-21T00:00:00Z")
        self.assertEqual(arl.experience_key(a), arl.experience_key(b))  # the harvest run doesn't change the key
        self.assertEqual(len(arl.dedupe([a, b])), 1)
        c = arl.entry_from_record(experience(class_code=["RC-4", "contradicts", "minor"]), NOW)
        self.assertEqual(len(arl.dedupe([a, b, c])), 2)


class EventTimeSchemaTest(unittest.TestCase):
    def test_ended_at_is_optional_and_never_on_an_open_record(self):
        entry = arl.entry_from_record(dict(run_record(), ended_at="2026-11-20T11:59:00Z"), NOW)
        self.assertIsNone(arl.schema_error(entry))
        older = arl.entry_from_record(run_record(), NOW)
        self.assertIsNone(arl.schema_error(older))
        self.assertIsNotNone(arl.schema_error(dict(entry, status="open")))
        self.assertIsNone(arl.schema_error(dict(older, status="open")))
        self.assertIsNotNone(arl.schema_error(dict(entry, ended_at="yesterday")))

    def test_event_at_and_reason_list_version(self):
        review = experience(source="changes_requested", source_run_id=None, class_code=["review_round.tests"],
                            item_ref=["example/shop#12 review 801"])
        for rec in (experience(event_at="2026-11-19T08:00:00Z"),
                    dict(review, event_at="2026-11-19T08:00:00Z", reason_list_version=1), review):
            with self.subTest(rec["source"]):
                self.assertIsNone(arl.schema_error(arl.entry_from_record(rec, NOW)))
        for name, rec in (("version on another source", experience(reason_list_version=1)),
                          ("version zero", dict(review, reason_list_version=0)),
                          ("event_at not a timestamp", experience(event_at="2026-11-19"))):
            with self.subTest(name):
                self.assertIsNotNone(arl.schema_error(arl.entry_from_record(rec, NOW)))
        # event_at is not part of the key: a later harvest with another event_at is the same item.
        a = arl.entry_from_record(experience(event_at="2026-11-19T08:00:00Z"), NOW)
        self.assertEqual(arl.experience_key(a), arl.experience_key(arl.entry_from_record(experience(), NOW)))

    def test_harvest_counts_shape_is_counts_only(self):
        rec = record.with_duplicate_key_skips(harvest_counts(), {})
        entry = arl.entry_from_record(rec, NOW)
        self.assertIsNone(arl.schema_error(entry))
        self.assertEqual(arl.record_key(entry), "ops_event|harvest_counts|500-1")
        for name, mutate in (("item ref", lambda e: e.__setitem__("item_ref", ["x"])),
                             ("other event", lambda e: e.__setitem__("event", "label_dropped")),
                             ("unknown source", lambda e: e["sources"].__setitem__("harness_refusal", {})),
                             ("free-text reason", lambda e: e["sources"]["reviewer_finding"]["dropped"].__setitem__("Bad reason", 1)),
                             ("no duplicate-key skips", lambda e: e["sources"]["reviewer_finding"].pop("duplicate_key_skips")),
                             ("negative count", lambda e: e["sources"]["reviewer_finding"].__setitem__("records", -1))):
            with self.subTest(name):
                e = copy.deepcopy(entry)
                mutate(e)
                self.assertIsNotNone(arl.schema_error(e))


class HarvestCountsTest(unittest.TestCase):
    def test_counts_go_last_and_carry_the_duplicate_key_skips(self):
        old = [arl.entry_from_record(experience("F-1"), "2026-11-02T00:00:00Z")]
        forged = harvest_counts(reviewer_finding={"records": 3, "dropped": {}, "skipped": {},
                                                  "duplicate_key_skips": 99})
        target = ListTarget(old)
        counts, _ = process([forged, experience("F-1"), experience("F-2"), experience("F-2"),
                             experience("Q-1", source="question", source_run_id=None, class_code=["intent", "a"])],
                            producer="check", target=target)
        self.assertEqual((counts.appended, counts.skipped, counts.dropped), (3, 2, {}))
        stored = target.appended[-1]
        self.assertEqual(stored["record_kind"], "ops_event")
        self.assertEqual(stored["sources"]["reviewer_finding"]["duplicate_key_skips"], 2)  # never the sender's 99
        self.assertNotIn("question", stored["sources"])  # nothing skipped there, and the harvest sent no counts

    def test_a_skipped_source_the_harvest_did_not_count_gets_its_own_entry(self):
        old = [arl.entry_from_record(experience("Q-1", source="question", source_run_id=None,
                                                class_code=["intent", "a"]), "2026-11-02T00:00:00Z")]
        target = ListTarget(old)
        counts, _ = process([experience("Q-1", source="question", source_run_id=None, class_code=["intent", "a"]),
                             harvest_counts()], producer="check", target=target)
        self.assertEqual(counts.dropped, {})
        self.assertEqual(target.appended[-1]["sources"]["question"],
                         {"records": 0, "dropped": {}, "skipped": {}, "duplicate_key_skips": 1})

    def test_only_the_harvest_sends_its_counts(self):
        for producer in ("agent", "router", "ops", "interview"):
            with self.subTest(producer):
                counts, target = process([harvest_counts()], producer=producer)
                self.assertEqual((counts.appended, counts.dropped), (0, {"kind_not_allowed": 1}))
                self.assertEqual(target.appended, [])


class RouteTest(unittest.TestCase):
    def test_live_records_are_appended_with_log_fields(self):
        counts, target = process([run_record()])
        self.assertEqual((counts.appended, counts.dropped), (1, {}))
        self.assertEqual(target.appended[0]["log_version"], 1)
        self.assertEqual(target.appended[0]["logged_at"], NOW)
        counts, target = process([verdict(), experience()], producer="router")
        self.assertEqual(counts.dropped, {"kind_not_allowed": 1})  # the router doesn't send experience
        counts, target = process([verdict()], producer="router")
        self.assertEqual(target.appended[0]["logged_at"], first("verdict_update")["logged_at"])  # kept

    def test_eval_and_unclassifiable_records_never_reach_the_ledger(self):
        cases = {
            "eval producer": ([run_record()], "eval", LIVE),
            "evals repo": ([run_record()], "agent", "example/staff-evals-private"),
            "eval_set": ([dict(run_record(), eval_set="visible")], "agent", LIVE),
            "seeded bug set": ([dict(run_record(), seeded_bug_set="SB-1")], "agent", LIVE),
            "verdict on an eval item": ([dict(verdict(), target_ref="example/staff-evals-private#3")], "router", LIVE),
            "unknown producer": ([run_record()], "improver", LIVE),
            "eval kind from an eval producer": ([{"record_kind": "eval_aggregate"}], "eval", LIVE),
        }
        for name, (records, producer, repo) in cases.items():
            with self.subTest(name):
                counts, target = process(records, producer, repo)
                self.assertEqual(target.appended, [])
                self.assertEqual(counts.dropped, {"route_unavailable": 1})

    def test_validation_actor_and_redaction_drops(self):
        leaky = run_record()
        leaky["role"]["req_ids"] = ["sk-ant-abcdefghij123456"]
        cases = {
            "not an object": (["x"], "agent", "not_object"),
            "kind not allowed": ([verdict()], "agent", "kind_not_allowed"),
            "kind without a schema": ([{"record_kind": "timing"}], "router", "kind_unsupported"),
            "kind missing": ([{"run_id": "1"}], "agent", "kind_not_allowed"),
            "free text": ([dict(run_record(), note="hello")], "agent", "schema_invalid"),
            "non-operator verdict": ([verdict("someone-else")], "router", "actor_not_operator"),
            "secret": ([leaky], "agent", "redaction_hit"),
        }
        for name, (records, producer, reason) in cases.items():
            with self.subTest(name):
                counts, target = process(records, producer)
                self.assertEqual((target.appended, counts.dropped), ([], {reason: 1}))
        counts, target = process([verdict("Second-Op")], "router")  # account match ignores case
        self.assertEqual(counts.appended, 1)

    def test_store_failure_counts_the_rest_and_stops(self):
        target = ListTarget(fail_after=1)
        records = [run_record(), dict(run_record(), run_id="101-1"), dict(run_record(), run_id="102-1")]
        counts = record.Counts(3)
        with self.assertRaises(HarnessError):
            record.process(records, "agent", LIVE, OPERATORS, target, counts, logged_at=NOW)
        self.assertEqual((counts.appended, counts.dropped), (1, {"store_failed": 2}))


class ExperienceSkipTest(unittest.TestCase):
    def test_keys_in_this_months_ledger_and_in_the_hand_off_are_skipped(self):
        old = [arl.entry_from_record(experience("F-1"), "2026-11-02T00:00:00Z"),
               arl.entry_from_record(experience("F-9"), "2026-10-30T00:00:00Z")]  # last month: not checked
        target = ListTarget(old)
        counts, _ = process([experience("F-1"), experience("F-2"), experience("F-2"), experience("F-9")],
                            producer="check", target=target)
        self.assertEqual((counts.appended, counts.skipped, counts.dropped), (2, 2, {}))
        self.assertEqual([e["item_ref"][1] for e in target.appended], ["F-2", "F-9"])
        self.assertEqual(target.reads, ["2026-11"])  # the month is read once

    def test_no_ledger_read_without_experience_records(self):
        target = ListTarget()
        process([run_record()], target=target)
        self.assertEqual(target.reads, [])

    def test_ledger_target_reads_only_the_writers_entries_of_the_month(self):
        gh = FakeGh()
        ledger = arl.Ledger("example/ledger", BOT, run=gh, workdir=tempfile.mkdtemp())
        ledger.append(arl.entry_from_record(experience("F-1"), NOW))
        # A spoofed comment by another account with key F-2 is not trusted, so F-2 is appended.
        spoof = arl.entry_from_record(experience("F-2"), NOW)
        gh.comments[100].append({"user": {"login": "someone"}, "body": arl.render_body(spoof),
                                 "created_at": NOW, "updated_at": NOW})
        target = record.LedgerTarget(arl.Ledger("example/ledger", BOT, run=gh, workdir=tempfile.mkdtemp()))
        counts, _ = process([experience("F-1"), experience("F-2")], producer="check", target=target)
        self.assertEqual((counts.appended, counts.skipped), (1, 1))
        mine = [c for c in gh.comments[100] if c["user"]["login"] == BOT]
        self.assertEqual(len(mine), 2)


class CliTest(unittest.TestCase):
    def setUp(self):
        key = PrivateKey.generate()
        self.private = base64.b64encode(bytes(key)).decode()
        self.public = bytes(key.public_key)
        self.dir = tempfile.mkdtemp()
        self.log = os.path.join(self.dir, "ledger.jsonl")
        self.summary = os.path.join(self.dir, "summary.md")

    def run_record_cli(self, records, count=None, producer="agent", ciphertext=None):
        if ciphertext is None:
            ciphertext, n = handoff.seal(records, self.public)
            count = n if count is None else count
        env = {handoff.ENV_CIPHERTEXT: ciphertext, handoff.ENV_COUNT: str(count),
               handoff.ENV_PRIVATE_KEY: self.private, "GITHUB_REPOSITORY": LIVE, "GITHUB_STEP_SUMMARY": self.summary}
        return run_cli("record.py", "--producer", producer, "--jsonl", self.log,
                       "--operators", fixture("operators.yml"), env=env)

    def output(self, proc):
        with open(self.summary) as fh:
            return proc.stdout + proc.stderr + fh.read()

    def test_appends_and_prints_counts_only(self):
        proc = self.run_record_cli([dict(run_record(), run_id="300-7"), dict(run_record(), run_id="301-7")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("received 2, appended 2", proc.stdout)
        out = self.output(proc)
        for secret in ("300-7", "301-7", "staff-product", "example-analyst", self.private):
            self.assertNotIn(secret, out)
        self.assertEqual([e["run_id"] for e in arl.read_jsonl(self.log)], ["300-7", "301-7"])

    def test_a_drop_fails_the_job_but_stores_the_rest(self):
        proc = self.run_record_cli([run_record(), dict(run_record(), eval_set="visible")])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("record_dropped", proc.stderr)
        self.assertIn("route_unavailable 1", proc.stdout)
        self.assertIn("| dropped: route_unavailable | 1 |", self.output(proc))
        self.assertEqual(len(arl.read_jsonl(self.log)), 1)

    def test_count_mismatch_and_bad_ciphertext_store_nothing(self):
        for name, kwargs in (("count", {"count": 3}), ("ciphertext", {"ciphertext": "AAAA", "count": 2}),
                             ("missing output", {"ciphertext": "", "count": ""})):
            with self.subTest(name):
                proc = self.run_record_cli([run_record(), run_record()], **kwargs)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("handoff_invalid", proc.stderr)
                self.assertIn("appended 0", proc.stdout)
                self.assertFalse(os.path.exists(self.log))

    def test_empty_hand_off(self):
        proc = self.run_record_cli([], ciphertext="", count=0)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("received 0", proc.stdout)

    def test_private_key_leaves_the_environment(self):
        env = {handoff.ENV_CIPHERTEXT: handoff.seal([], self.public)[0], handoff.ENV_COUNT: "0",
               handoff.ENV_PRIVATE_KEY: self.private}
        self.assertEqual(record.read_handoff(env), ([], 0))
        self.assertNotIn(handoff.ENV_PRIVATE_KEY, env)
        self.assertNotIn(handoff.ENV_CIPHERTEXT, env)

    def test_ledger_needs_a_writer(self):
        env = {handoff.ENV_COUNT: "0", handoff.ENV_PRIVATE_KEY: self.private, arl.WRITER_ENV: ""}
        proc = run_cli("record.py", "--producer", "agent", "--ledger", "example/ledger", env=env)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--writer", proc.stderr)


if __name__ == "__main__":
    unittest.main()
