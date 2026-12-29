import base64
import json
import os
import pathlib
import tempfile
import unittest

from helpers import STAFF, fixture, run_cli

import handoff
from nacl.public import PrivateKey

BASE = ["--run-id", "100-1", "--attempt", "1", "--identity", "example-analyst", "--plugin", "staff-product",
        "--agent", "analyst", "--model", "claude-sonnet-5-5", "--staff-sha", "a" * 40, "--product-sha", "b" * 40,
        "--trigger-type", "comment", "--trigger-ref", "example/shop#7",
        "--plugins-root", os.path.join(STAFF, "plugins")]


class RunRecordTest(unittest.TestCase):
    def write(self, *extra):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "run-record.json")
        proc = run_cli("run_record.py", "write", "--out", out, *BASE, *extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(out) as fh:
            return out, json.load(fh)

    def test_completed_run(self):
        d = tempfile.mkdtemp()
        result = os.path.join(d, "result.json")
        with open(result, "w") as fh:
            json.dump({"ok": True, "cost_usd": 0.4, "num_turns": 6, "duration_ms": 42000}, fh)
        _, rec = self.write("--input", fixture("comments.json"), "--result", result,
                            "--validated", fixture("output-drafts.json"))
        self.assertEqual((rec["status"], rec["outcome"], rec["validation"]), ("completed", "drafts_and_questions",
                                                                             {"ok": True, "reason": None}))
        self.assertEqual(len(rec["input_sha256"]), 64)
        self.assertEqual((rec["cost_usd"], rec["num_turns"], rec["duration_s"]), (0.4, 6, 42.0))
        manifests = pathlib.Path(STAFF, "plugins").glob("*/.claude-plugin/plugin.json")
        expected = {m["name"]: m["version"] for m in (json.loads(f.read_text()) for f in manifests)}
        self.assertEqual(rec["plugin_versions"], expected)
        self.assertIn("staff-product", expected)
        self.assertEqual(rec["role"]["req_ids"], ["REQ-001", "REQ-002", "REQ-003"])
        self.assertEqual(rec["role"]["rule_ids_changed"], ["new"])
        self.assertEqual((rec["staff_sha"], rec["product_sha"], rec["model"]), ("a" * 40, "b" * 40, "claude-sonnet-5-5"))

    def test_failed_runs_map_to_status(self):
        for reason, status in (("cost_cap", "cap_hit"), ("redaction_hit", "redaction_dropped"),
                               ("claude_timeout", "timeout"), ("schema_invalid", "crashed")):
            with self.subTest(reason):
                _, rec = self.write("--reason", reason, "--validated", fixture("output-drafts.json"))
                self.assertEqual((rec["status"], rec["outcome"], rec["validation"]["reason"]), (status, "failed", reason))
                self.assertEqual(rec["role"], {})

    def result_file(self, **fields):
        path = os.path.join(tempfile.mkdtemp(), "validation.json")
        with open(path, "w") as fh:
            json.dump({"cost_usd": 0.4, "num_turns": 6, "duration_ms": 42000, **fields}, fh)
        return path

    def test_whole_output_refusal_crashes_with_its_code(self):
        # validate_output.py refused the output: its result names the reason, and the job's reason file too.
        for reason in ("schema_invalid", "path_out_of_scope", "output_not_json"):
            with self.subTest(reason):
                result = self.result_file(ok=False, reason=reason, detail="/pr (type)")
                _, rec = self.write("--result", result, "--reason", reason)
                self.assertEqual((rec["status"], rec["outcome"], rec["refusal_codes"]), ("crashed", "failed", [reason]))
                self.assertEqual(rec["validation"], {"ok": False, "reason": reason})

    def test_refusal_takes_the_code_list_name(self):
        # refusal_map.py: a role's list may name the harness reason differently; the reviewer's list is per type.
        for agent, review_type, reason, code in (
                ("analyst", None, "multiple_epics", "ba.over_limit"),
                ("architect", None, "duplicate_id", "id_duplicate"),
                ("developer", None, "duplicate_id", "duplicate_id"),
                ("test-gen-api", None, "cite_invalid", "qa.output_rule"),
                ("reviewer", "pipeline", "finding_id_invalid", "finding_id_not_derived"),
                ("reviewer", "code", "finding_id_invalid", "finding_id_invalid"),
                ("reviewer", None, "finding_id_invalid", "finding_id_invalid")):
            with self.subTest(agent=agent, review_type=review_type, reason=reason):
                extra = []
                if agent == "reviewer":
                    path = os.path.join(tempfile.mkdtemp(), "input.json")
                    with open(path, "w") as fh:
                        json.dump({"artifact_type": review_type} if review_type else {}, fh)
                    extra = ["--input", path]
                result = self.result_file(ok=False, reason=reason, detail="x")
                _, rec = self.write("--agent", agent, "--result", result, "--reason", reason, *extra)
                self.assertEqual((rec["status"], rec["refusal_codes"]), ("crashed", [code]))
                self.assertEqual(rec["validation"]["reason"], reason)

    def test_infrastructure_outcomes_set_no_refusal_code(self):
        # S-GEN-029: usage limit, timeout and cap hit are not refusals, and neither is a redaction drop.
        for reason, status in (("cost_cap", "cap_hit"), ("max_turns", "cap_hit"), ("usage_limit", "crashed"),
                               ("model_error", "crashed"), ("envelope_invalid", "crashed"),
                               ("redaction_hit", "redaction_dropped"), ("input_invalid", "crashed")):
            with self.subTest(reason):
                result = self.result_file(ok=False, reason=reason)
                _, rec = self.write("--result", result, "--reason", reason)
                self.assertEqual((rec["status"], rec["refusal_codes"]), (status, []))
        _, rec = self.write("--reason", "claude_timeout")
        self.assertEqual((rec["status"], rec["refusal_codes"]), ("timeout", []))

    def test_item_refusals_keep_the_status(self):
        # A role fallback dropped items: the harness lists the codes in its result and the run goes on.
        result = self.result_file(ok=True, refusal_codes=["build_failed", "healer.row_contradicts_facts",
                                                          "build_failed", "Not a code", 7, "x" * 90])
        _, rec = self.write("--result", result, "--validated", fixture("output-drafts.json"))
        self.assertEqual((rec["status"], rec["outcome"]), ("completed", "drafts_and_questions"))
        self.assertEqual(rec["refusal_codes"], ["build_failed", "healer.row_contradicts_facts"])
        # A later failure keeps them and sets no code of its own unless it is an output refusal.
        _, rec = self.write("--result", result, "--reason", "redaction_hit")
        self.assertEqual((rec["status"], rec["refusal_codes"]), ("redaction_dropped", ["build_failed",
                                                                                     "healer.row_contradicts_facts"]))

    def test_codes_never_come_from_the_output_or_another_step(self):
        d = tempfile.mkdtemp()
        with open(fixture("output-drafts.json")) as fh:
            out = json.load(fh)
        out["refusal_codes"] = ["schema_invalid"]
        validated = os.path.join(d, "validated.json")
        with open(validated, "w") as fh:
            json.dump(out, fh)
        _, rec = self.write("--result", self.result_file(ok=True), "--validated", validated)
        self.assertEqual((rec["status"], rec["refusal_codes"]), ("completed", []))
        # A reason with no validation result behind it (another step's reason file) is not a refusal.
        _, rec = self.write("--reason", "schema_invalid")
        self.assertEqual((rec["status"], rec["refusal_codes"]), ("crashed", []))
        # Nor is a validation reason the run didn't fail with.
        _, rec = self.write("--result", self.result_file(ok=False, reason="schema_invalid"), "--reason", "claude_failed")
        self.assertEqual(rec["refusal_codes"], [])

    def test_token_counts_fit_the_ledger_schema(self):
        import append_run_log
        keys = ("tokens_in", "tokens_out", "tokens_cache_read", "tokens_cache_write")
        for given, want in ((dict(zip(keys, (3410, 200, 3000, 400))), (3410, 200, 3000, 400)), ({}, (None,) * 4)):
            with self.subTest(given=given):
                result = os.path.join(tempfile.mkdtemp(), "result.json")
                with open(result, "w") as fh:
                    json.dump({"ok": True, "cost_usd": 0.4, "num_turns": 6, "duration_ms": 42000, **given}, fh)
                _, rec = self.write("--input", fixture("comments.json"), "--result", result,
                                    "--validated", fixture("output-drafts.json"))
                self.assertEqual(tuple(rec[k] for k in keys), want)
                entry = dict(rec, log_version=1, logged_at="2026-12-07T12:00:00Z")
                self.assertIsNone(append_run_log.schema_error(entry))
                self.assertIsNotNone(append_run_log.schema_error(dict(entry, tokens_in=-1)))
                older = {k: v for k, v in entry.items() if k not in keys}      # a record from an older harness pin
                self.assertIsNone(append_run_log.schema_error(older))

    def test_reviewer_findings_fit_the_ledger_schema(self):
        # A finding ID holds `|`, and an architecture location key holds `[` and `]`: neither fits a ledger role ID,
        # so the record keeps the checklist ID and a hash of the ID, and the record must pass the ledger schema.
        import hashlib
        import append_run_log
        for name in ("valid-requirements-not-ready.json", "valid-pipeline-not-ready.json"):
            with self.subTest(name):
                validated = fixture(os.path.join("review", name))
                with open(validated) as fh:
                    findings = json.load(fh)["findings"]
                result = os.path.join(tempfile.mkdtemp(), "result.json")
                with open(result, "w") as fh:
                    json.dump({"ok": True, "cost_usd": 0.2, "num_turns": 4, "duration_ms": 9000}, fh)
                _, rec = self.write("--agent", "reviewer", "--plugin", "staff-review", "--input", fixture("comments.json"),
                                    "--result", result, "--validated", validated)
                self.assertEqual(rec["role"]["findings"], [
                    {"checklist_id": f["checklist_id"],
                     "key": hashlib.sha256(f["finding_id"].encode()).hexdigest()[:16],
                     "severity": f["severity"], "classification": f["classification"]} for f in findings])
                entry = dict(rec, log_version=1, logged_at="2026-12-07T12:00:00Z")
                self.assertIsNone(append_run_log.schema_error(entry))
        bracketed = {"finding_id": "AR-3|ADR-004#options[b].constraints|ADR-002/C-1", "checklist_id": "AR-3"}
        self.assertRegex(__import__("run_record").finding_key(bracketed["finding_id"]), r"^[0-9a-f]{16}$")

    def test_no_skill_version_or_eval_set_on_live_runs(self):
        _, rec = self.write("--reason", "cost_cap")
        self.assertNotIn("skill_version", rec)
        self.assertNotIn("eval_set", rec)

    def test_ended_at_is_the_write_time_by_default(self):
        import run_record
        _, rec = self.write()
        self.assertRegex(rec["ended_at"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
        self.assertEqual(rec["ended_at"], rec["created_at"])
        import append_run_log as arl
        self.assertIsNone(arl.schema_error(arl.entry_from_record(rec, rec["created_at"])))

    def test_given_end_time_and_invalid_ones(self):
        _, rec = self.write("--ended-at", "2026-12-01T10:00:00Z")
        self.assertEqual(rec["ended_at"], "2026-12-01T10:00:00Z")
        for bad in ("2026-12-01", "2026-12-01T25:00:00Z", "2999-01-01T00:00:00Z", "yesterday"):
            with self.subTest(bad):
                _, rec = self.write("--ended-at", bad)
                self.assertNotIn("ended_at", rec)      # no valid end time: readers fall back (S-GEN-075)

    def test_ended_at_never_from_the_result_or_output(self):
        result = self.result_file(ok=True, ended_at="2020-01-01T00:00:00Z")
        _, rec = self.write("--result", result, "--validated", fixture("output-drafts.json"))
        self.assertNotEqual(rec["ended_at"], "2020-01-01T00:00:00Z")

    def test_update_adds_comment_urls(self):
        out, _ = self.write("--reason", "cost_cap")
        url = "https://github.com/example/shop/issues/7#issuecomment-1"
        proc = run_cli("run_record.py", "update", "--record", out, "--comment-url", url)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(out) as fh:
            rec = json.load(fh)
        self.assertEqual((rec["comment_urls"], rec["output_refs"]), ([url], [url]))


    def test_seal_writes_the_hand_off_outputs(self):
        out, rec = self.write("--reason", "cost_cap")
        key = PrivateKey.generate()
        d = tempfile.mkdtemp()
        pub, gh_out = os.path.join(d, "pub.txt"), os.path.join(d, "github-output")
        with open(pub, "w") as fh:
            fh.write(base64.b64encode(bytes(key.public_key)).decode() + "\n")
        proc = run_cli("run_record.py", "seal", "--record", out, "--public-key", pub, "--github-output", gh_out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("100-1", proc.stdout)
        with open(gh_out) as fh:
            outputs = dict(line.rstrip("\n").split("=", 1) for line in fh)
        self.assertEqual(outputs["count"], "1")
        self.assertEqual(handoff.open_sealed(outputs["ciphertext"], outputs["count"], bytes(key)), [rec])
        # A placeholder key: seal fails closed and writes nothing.
        placeholder = os.path.join(d, "placeholder.txt")
        with open(placeholder, "w") as fh:
            fh.write("PLACEHOLDER\n")
        gh_out2 = os.path.join(d, "github-output-2")
        proc = run_cli("run_record.py", "seal", "--record", out, "--public-key", placeholder,
                       "--github-output", gh_out2)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("handoff_key_missing", proc.stderr)
        self.assertFalse(os.path.exists(gh_out2))
        # write and update are unchanged by seal.
        with open(out) as fh:
            self.assertEqual(json.load(fh), rec)

    def test_a_ticket_list(self):
        import run_record as R
        held = [{"ac": "REQ-001/AC-003", "items": ["R1"]}]
        data = {"agent": "ticket-writer", "area": "plans", "feature": "org/app#5", "held": held, "split_links": [], "defect_items": [],
                "design_requests": [{"key": "R1"}], "left_out_sources": [],
                "tickets": [{"acs": ["REQ-001/AC-001", "REQ-001/AC-002"], "goal": "Some text."}]}
        role = R.role_fields(data)
        self.assertEqual((role["acs_per_ticket"], role["ac_ids_held"], role["design_requests_raised"]), ([2], ["REQ-001/AC-003"], 1))
        self.assertNotIn("Some text.", str(role))                    # no model text (S-SEC-004)
        self.assertEqual((R.run_area(data), R.dev_outcome(data), R.dev_outcome({**data, "tickets": []})), ("plans", "list", "hand_offs"))


if __name__ == "__main__":
    unittest.main()
