import datetime
import os
import tempfile
import unittest
import zoneinfo

from helpers import fixture, run_cli

import report as rp
from append_run_log import dedupe, load_logs

LOG = fixture("run-log.jsonl")
UTC = zoneinfo.ZoneInfo("UTC")
DAY = datetime.date(2026, 11, 20)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.entries = load_logs([LOG])
        self.data = rp.Data(self.entries, UTC)

    def test_s_gen_032_estimates(self):
        est = {r["source"]["ref"][-4:]: self.data.estimates[id(r)] for r in self.data.reviews}
        self.assertEqual(est, {
            "9001": 20.0,  # 20 min after the run: counted as elapsed
            "9002": 30,    # 2 h after a run that was ready after the previous review: C
            "9003": 15.0,
            "9004": 10,    # 75 min, but the run was ready before the previous review: idle, F
            "9005": None,  # unmatched: no item-ready time
        })

    def test_minutes_per_day(self):
        self.assertEqual(self.data.minutes({DAY}), (67, 25.0, 1))
        self.assertEqual(self.data.minutes({datetime.date(2026, 11, 17)}), (25, 30, 0))

    def test_text_report(self):
        text = rp.report(self.entries, DAY, UTC, "text")
        for expected in (
            "Runs: 3, passed 2, failed 1. Cost: $1.10 (1 run(s) with unknown cost).",
            "Review minutes: 67 logged, over the 60-minute gate. S-GEN-032 estimate: 25 (1 unmatched",
            "Runs: 7, passed 5, failed 2. Cost: $6.16",
            "analyst  cost_cap              1",
            "2026-11-20 Fri  3     1       $1.10  67          25              OVER",
            "2026-11-16 Mon  1     0       $0.31  8           20              ok",
            "last 10 working days (2026-11-09 to 2026-11-20, days without reviews count as 0): 10 (met",
            "analyst  5/20 (short)  60%                        0%         0%       short",
            "1 review(s) this week matched no run in the log",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("|", text)

    def test_verdict_mix_per_agent(self):
        text = rp.report(self.entries, DAY, UTC, "markdown")
        week = text.split("## Week")[1].split("## Rollout")[0]
        # accepted, edited, rejected, time only, awaiting review (205-1)
        self.assertIn("| analyst | 1 | 1 | 1 | 1 | 1 |", week)
        self.assertIn("| (unmatched) | 0 | 0 | 0 | 1 | 0 |", week)

    def test_markdown_report(self):
        text = rp.report(self.entries, DAY, UTC, "markdown")
        self.assertTrue(text.startswith("# Staff report: 2026-11-20 (UTC)\n"))
        self.assertIn("## Day 2026-11-20", text)
        self.assertIn("| Agent | Result (reason code) | Runs |\n| --- | --- | --- |", text)
        self.assertIn("| analyst | schema_invalid | 1 |", text)
        self.assertIn("| analyst | 5/20 (short) | 60% | 0% | 0% | short |", text)

    def test_time_zone_moves_day_boundaries(self):
        # In Honolulu (UTC-10) the 08:00Z and 09:00Z runs fall on 2026-11-19; only 205-1 (13:00Z) stays.
        text = rp.report(self.entries, DAY, zoneinfo.ZoneInfo("Pacific/Honolulu"), "text")
        self.assertIn("Runs: 1, passed 1, failed 0. Cost: $0.00 (1 run(s) with unknown cost).", text)

    def test_promotion_condition_met(self):
        entries = list(self.entries)
        base = next(e for e in entries if e["record_kind"] == "verdict_update" and e["human_verdict"] == "accepted")
        for i in range(20):
            entries.append(dict(base, verdict_at=f"2026-11-20T11:{i:02d}:00Z",
                                source={"type": "comment", "ref": f"https://github.com/example/shop/issues/9#c{i}"}))
        text = rp.report(dedupe(entries), DAY, UTC, "markdown")
        self.assertIn("| analyst | 25/20 | 100% | 0% | 0% | met |", text)

    def test_withdrawals_are_not_outputs(self):
        entries = list(self.entries)
        base = next(e for e in entries if e["record_kind"] == "verdict_update" and e["human_verdict"] == "accepted")
        for i, value in enumerate(("label_removed", "reopened", "tick_removed")):
            entries.append(dict(base, human_verdict=value, items={}, verdict_at=f"2026-11-20T12:{i:02d}:00Z",
                                source={"type": "unlabel", "ref": f"https://github.com/example/shop/issues/9#event-{i}"}))
        text = rp.report(dedupe(entries), DAY, UTC, "markdown")
        self.assertIn("| analyst | 5/20 (short) | 60% | 0% | 0% | short |", text)

    def test_empty_log_and_cli(self):
        d = tempfile.mkdtemp()
        empty = os.path.join(d, "empty.jsonl")
        open(empty, "w").close()
        proc = run_cli("report.py", "--log", empty, "--date", "2026-11-20")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Runs: 0, passed 0, failed 0. Cost: $0.00.", proc.stdout)
        proc = run_cli("report.py", "--log", LOG, "--log", empty, "--date", "2026-11-20", "--format", "markdown")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("| analyst | 5/20 (short) | 60% | 0% | 0% | short |", proc.stdout)
        proc = run_cli("report.py", "--log", LOG, "--tz", "Mars/Olympus")
        self.assertEqual(proc.returncode, 2)


def verdict(kind, value, run_id, target, at, n, **extra):
    """A recorder verdict_update entry (verdict_record.py) with its event URL as source.ref."""
    ref = f"https://github.com/example/shop/issues/{target}#event-{n}"
    if kind == "verdict_line":
        ref = f"https://github.com/example/shop/issues/{target}#issuecomment-{n}"
    return {"log_version": 1, "logged_at": "2026-11-20T23:00:00Z", "record_kind": "verdict_update",
            "run_id": run_id, "target_ref": f"example/shop#{target}", "human_verdict": value, "items": {},
            "verdict_by": "test-operator", "verdict_by_id": 1001, "verdict_at": at,
            "source": {"type": kind, "ref": ref, **({"item": extra.pop("item")} if "item" in extra else {})}, **extra}


class JudgedPrecisionTest(unittest.TestCase):
    """S-GEN-032 Verdict values in precision, S-GEN-071 Readers: judged items only, withdrawals,
    labels per (item, run), draft lines before labels, PR verdicts apart."""

    def setUp(self):
        self.base = [e for e in load_logs([LOG]) if e["record_kind"] == "agent_run"]   # no /review records

    def condition(self, extra, day=DAY):
        text = rp.report(self.base + extra, day, UTC, "markdown")
        stage = text.split("## Stage 1 to 2")[1].split("## PR verdicts")[0]
        prs = text.split("## PR verdicts")[1]
        return stage, prs

    def test_duplicate_and_unclear_are_shares_not_judged(self):
        extra = [verdict("label", "accepted", "203-1", 9, "2026-11-20T09:00:00Z", 1),
                 verdict("label", "duplicate", "206-1", 12, "2026-11-20T09:10:00Z", 2),
                 verdict("label", "unclear", "205-1", 13, "2026-11-20T09:20:00Z", 3)]
        stage, _ = self.condition(extra)
        self.assertIn("| analyst | 1/20 (short) | 100% | 33% | 33% | short |", stage)

    def test_label_per_item_and_run_latest_not_withdrawn(self):
        extra = [verdict("label", "rejected", "203-1", 9, "2026-11-20T09:00:00Z", 1),
                 verdict("label", "accepted", "203-1", 9, "2026-11-20T09:05:00Z", 2),       # latest on (9, 203-1)
                 verdict("unlabel", "label_removed", "203-1", 9, "2026-11-20T09:06:00Z", 3,
                         label="verdict:confirmed", withdraws="https://github.com/example/shop/issues/9#event-2"),
                 verdict("label", "rejected", "206-1", 12, "2026-11-20T09:10:00Z", 4)]
        stage, _ = self.condition(extra)
        # (9, 203-1): the accepted label is withdrawn, the earlier rejected one stands; (12, 206-1): rejected.
        self.assertIn("| analyst | 2/20 (short) | 0% | 0% | 0% | short |", stage)

    def test_a_draft_line_beats_the_label_on_its_run(self):
        extra = [verdict("label", "rejected", "203-1", 9, "2026-11-20T09:00:00Z", 1),
                 verdict("verdict_line", "accepted", "203-1", 9, "2026-11-20T09:30:00Z", 50, item="P-1",
                         item_ref=["example/shop#9", "P-1"]),
                 verdict("verdict_line", "rejected", "203-1", 9, "2026-11-20T09:20:00Z", 49, item="P-1",
                         item_ref=["example/shop#9", "P-1"]),
                 verdict("verdict_line", "accepted", "203-1", 9, "2026-11-20T09:40:00Z", 51, item="P-2",
                         item_ref=["example/shop#9", "P-2"]),
                 verdict("verdict_line", "rejected", "203-1", 9, "2026-11-20T09:45:00Z", 52, item="RC-1|x|REQ-001",
                         item_ref=["example/shop#9", "RC-1|x|REQ-001"])]       # a finding: review precision
        stage, _ = self.condition(extra)
        self.assertIn("| analyst | 2/20 (short) | 100% | 0% | 0% | short |", stage)

    def test_defect_and_design_request_lines_are_no_outputs(self):
        # D-n and DR-n are judged by their own line, else the label on the posting run (docs/decisions.md,
        # 2026-12-10), in the experience report. Here they are no stage-1 output and leave the run's label alone.
        extra = [verdict("label", "accepted", "203-1", 9, "2026-11-20T09:00:00Z", 1),
                 verdict("verdict_line", "rejected", "203-1", 9, "2026-11-20T09:30:00Z", 50, item="D-1",
                         item_ref=["example/shop#9", "D-1"]),
                 verdict("verdict_line", "rejected", "203-1", 9, "2026-11-20T09:31:00Z", 51, item="DR-2",
                         item_ref=["example/shop#9", "DR-2"])]
        stage, _ = self.condition(extra)
        self.assertIn("| analyst | 1/20 (short) | 100% | 0% | 0% | short |", stage)

    def test_merges_and_closes_are_pr_verdicts_only(self):
        extra = [verdict("merge", "edited", "203-1", 30, "2026-11-20T09:00:00Z", 1),
                 verdict("merge", "accepted", "206-1", 31, "2026-11-20T09:00:00Z", 2),
                 verdict("close", "rejected", "205-1", 32, "2026-11-20T09:00:00Z", 3),
                 verdict("close", "rejected", "205-1", 33, "2026-11-20T09:00:00Z", 4),
                 verdict("reopen", "reopened", "205-1", 33, "2026-11-20T10:00:00Z", 5)]   # withdraws the close
        stage, prs = self.condition(extra)
        self.assertNotIn("| analyst |", stage)
        self.assertIn("| analyst | 3/20 (short) | 67% | 50% |", prs)

    def test_event_keyed_verdicts_keep_the_first_logged_record(self):
        first = verdict("label", "accepted", "203-1", 9, "2026-11-20T09:00:00Z", 1)
        again = dict(first, logged_at="2026-11-21T03:00:00Z")
        self.assertIs(dedupe([first, again])[0], first)
        review = next(e for e in load_logs([LOG]) if e["record_kind"] == "verdict_update")
        later = dict(review, logged_at="2026-11-21T03:00:00Z")
        self.assertIs(dedupe([review, later])[0], later)                  # /review keeps the latest


if __name__ == "__main__":
    unittest.main()
