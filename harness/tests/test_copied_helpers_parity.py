"""Copied-helpers parity test (S-GEN-022, ci/copied_helpers_parity.py): the copies on main match their
originals; a drifted copy is caught and named; the parity_counts ops_event validates and only the
`parity` producer may send it (S-DEVOPS-060)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from helpers import STAFF

sys.path.insert(0, os.path.join(STAFF, "ci"))

import append_run_log as arl                       # noqa: E402
import copied_helpers_parity as parity             # noqa: E402
import experience_harvest as eh                    # noqa: E402
import record                                      # noqa: E402
import verdict_record as vr                        # noqa: E402


class ParityTest(unittest.TestCase):
    def test_copies_match_their_originals(self):
        self.assertEqual(parity.compare(vr, eh), [])

    def test_every_copy_runs_its_fixtures(self):
        for name, check in parity.COPIES:
            for module, original in ((vr, False), (eh, True)):
                self.assertEqual(parity.outcome(check, module, original)[0], "ok", (name, module.__name__))

    def test_a_drifted_copy_is_named(self):
        cases = {
            "trailer_run_id": ("trailer_run_id", lambda message: None),
            "constants": ("ARTIFACT_FILE", "day.txt"),
            "compute_window": ("compute_window", lambda *a, **k: (None, None, None)),
            "agent PR owner": ("agent_pr_owner", lambda *a: None),
            "plugin agents": ("plugin_agents", lambda root: {}),
            "last_covered": ("last_covered", lambda *a, **k: "none"),
        }
        for name, (attr, value) in cases.items():
            with mock.patch.object(vr, attr, value):
                self.assertEqual(parity.compare(vr, eh), [name], name)

    def test_a_drifted_client_is_caught(self):
        with mock.patch.object(vr.GhApi, "PER_PAGE", 50):
            self.assertEqual(set(parity.compare(vr, eh)), {"constants", "GhApi"})
        with mock.patch.object(vr, "RETRYABLE", vr.re.compile(r"rate limit")):
            self.assertEqual(set(parity.compare(vr, eh)), {"constants", "GhApi"})

    def test_names_that_differ_by_design_are_not_drift(self):
        # The workflow, artifact and job names differ; each module's fixture uses its own.
        self.assertNotEqual((vr.WORKFLOW_FILE, vr.ARTIFACT_NAME, vr.JOB_NAMES),
                            (eh.WORKFLOW_FILE, eh.ARTIFACT_NAME, eh.JOB_NAMES))
        self.assertNotIn("last_covered", parity.compare(vr, eh))


class CliAndRecordTest(unittest.TestCase):
    def run_cli(self, *args, drift=False):
        with tempfile.TemporaryDirectory() as tmp:
            out, summary = os.path.join(tmp, "records.json"), os.path.join(tmp, "summary.md")
            patch = mock.patch.object(vr, "ARTIFACT_FILE", "day.txt" if drift else vr.ARTIFACT_FILE)
            with patch, mock.patch("builtins.print"):
                code = parity.main(["--run-id", "4242-1", "--out-records", out, "--summary", summary, *args])
            with open(out) as fh:
                records = json.load(fh)
            with open(summary) as fh:
                text = fh.read()
        return code, records, text

    def test_zero_is_recorded_too(self):
        code, records, text = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(records, [{"record_kind": "ops_event", "event": "parity_counts", "run_id": "4242-1",
                                    "differing": 0}])
        self.assertIn("differing from their originals: 0", text)

    def test_drift_fails_after_the_record_is_written(self):
        code, records, text = self.run_cli(drift=True)
        self.assertEqual((code, records[0]["differing"]), (1, 1))
        self.assertIn("- constants", text)

    def test_run_id_and_out_records_go_together(self):
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            parity.main(["--run-id", "1-1"])

    def test_record_validates_and_only_parity_sends_it(self):
        rec = parity.counts_record("4242-1", 2)
        self.assertIsNone(arl.schema_error(arl.entry_from_record(rec, "2026-12-10T03:00:00Z")))
        for bad in ({**rec, "differing": -1}, {**rec, "names": ["x"]}, {k: v for k, v in rec.items() if k != "run_id"}):
            self.assertIsNotNone(arl.schema_error(arl.entry_from_record(bad, "2026-12-10T03:00:00Z")))

        class Target:
            def __init__(self):
                self.entries = []

            def month_entries(self, month):
                return []

            def append(self, entry):
                self.entries.append(entry)

        for producer, appended in (("parity", 1), ("check", 0), ("router", 0), ("ops", 0)):
            target, counts = Target(), record.Counts(1)
            record.process([rec], producer, "Diet-Companion/staff", set(), target, counts,
                           logged_at="2026-12-10T03:00:00Z")
            self.assertEqual(counts.appended, appended, producer)
            if appended:
                self.assertEqual(target.entries[0]["differing"], 2)
            else:
                self.assertEqual(counts.dropped, {"kind_not_allowed": 1}, producer)
        # The parity producer may send nothing else.
        counts = record.Counts(1)
        record.process([{"record_kind": "agent_run"}], "parity", "Diet-Companion/staff", set(), Target(), counts)
        self.assertEqual(counts.dropped, {"kind_not_allowed": 1})


if __name__ == "__main__":
    unittest.main()
