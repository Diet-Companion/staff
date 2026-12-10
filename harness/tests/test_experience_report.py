"""Experience report (S-GEN-075) on synthetic ledger entries: one count per key, the as-of date,
verdict gating, sign-off codes, the recurring-class threshold and window, the refusal recurrence
unit, the eval_set drop, recommendation overrides, class rates per skill version and the CLI.
Every entry goes through a JSONL file, checked against the run-log schema first; one refusal goes
end to end, from run_record.py through the ledger entry to the report."""
import datetime
import json
import os
import tempfile
import unittest

from helpers import STAFF, fixture, run_cli

import experience_report as er
from append_run_log import append_jsonl, check, entry_from_record, schema_error

DAY = datetime.date(2026, 12, 6)
REPO = "example/shop"
LISTS = {
    "plugin": "staff-engineering", "version": 1, "decisions": ["S-DEV-046"], "agents": ["developer", "dev-upkeep"],
    "checks": {"staff/diff-check": {"role": "DEV", "built": True, "refs": ["S-DEV-046"], "codes": {
        "flag_dependency": {"signoff": True}, "diff_failed": {}}}},
    "refusals": {"developer": {"agents": ["developer"], "refs": ["S-DEV-046"], "codes": {
        "path_out_of_scope": {"scope": "output"}, "parse_failed": {"scope": "output"}}}},
}


def ts(day, hour=9):
    return f"{day.isoformat()}T{hour:02d}:00:00Z"


def run(run_id, agent="developer", plugin="staff-engineering", day=DAY, version="1.0.0", trigger=("label", 1),
        status="completed", **extra):
    entry = {
        "log_version": 1, "logged_at": ts(day, 10), "record_kind": "agent_run", "run_id": run_id, "run_attempt": 1,
        "identity": plugin, "plugin": plugin, "agent": agent, "stage": 2, "area": None, "status": status,
        "outcome": "proposed", "validation": {"ok": True, "reason": None}, "read_schema_version": "1",
        "plugin_versions": {"staff-core": "0.1.0", plugin: version}, "model": "claude-x", "staff_sha": "unknown",
        "product_sha": "unknown", "trigger": {"type": trigger[0], "ref": f"{REPO}#{trigger[1]}"}, "input_refs": [],
        "input_sha256": None, "output_refs": [], "comment_urls": [], "cost_usd": 0.1, "num_turns": 3,
        "duration_s": 10.0, "created_at": ts(day, 9), "role": {},
    }
    entry.update(extra)
    return entry


def exp(source, item_ref, class_code, drafting="r1", agent="developer", day=DAY, harvest="h1", source_run=None,
        event="same day"):
    """An experience entry appended on `day`. Its event_at is 02:00 that day by default, a given
    timestamp, or absent (None), as in records the harvest wrote before event_at existed."""
    entry = {"log_version": 1, "logged_at": ts(day, 3), "record_kind": "experience", "run_id": harvest,
             "check": {"name": "experience-harvest", "version": "2"}, "drafting_run_id": drafting,
             "source_run_id": source_run, "source": source, "agent": agent, "area": None,
             "class_code": list(class_code), "item_ref": list(item_ref)}
    if event is not None:
        entry["event_at"] = ts(day, 2) if event == "same day" else event
    return entry


def review(pr, rid, code="review_round.tests", **kw):
    return exp("changes_requested", [f"{REPO}#{pr} review {rid}"], [code], **kw)


def comment(pr, cid):
    return f"{REPO}#{pr} comment {cid}"


def verdict(run_id, human_verdict, day=DAY, items=None, n=1):
    return {"log_version": 1, "logged_at": ts(day, 12), "record_kind": "verdict_update", "run_id": run_id,
            "target_ref": f"{REPO}#1", "human_verdict": human_verdict, "items": items or {}, "review_minutes": 5,
            "verdict_by": "operator", "verdict_at": ts(day, 11),
            "source": {"type": "comment", "ref": f"https://github.com/{REPO}/issues/1#issuecomment-{run_id}{n}"}}


def recorded(kind, pr, run_id, value, hour, ref, **extra):
    return {"log_version": 1, "logged_at": ts(DAY, 23), "record_kind": "verdict_update", "run_id": run_id,
            "target_ref": f"{REPO}#{pr}", "human_verdict": value, "items": {}, "verdict_by": "operator",
            "verdict_by_id": 1001, "verdict_at": ts(DAY, hour), "source": {"type": kind, "ref": ref}, **extra}


def line(pr, cid, item, value, run_id="rv1", hour=13, n=900):
    """A verdict line in operator comment `n` on `pr`, resolved to staff comment `cid` there."""
    r = recorded("verdict_line", pr, run_id, value, hour, f"https://github.com/{REPO}/pull/{pr}#issuecomment-{n}",
                 item_ref=[f"{REPO}#{pr}", item], resolved_ref=f"https://github.com/{REPO}/pull/{pr}#issuecomment-{cid}")
    r["source"]["item"] = item
    return r


def label(pr, run_id, value, hour=13, n=1):
    return recorded("label", pr, run_id, value, hour, f"https://github.com/{REPO}/issues/{pr}#event-{n}",
                    label="verdict:confirmed" if value == "accepted" else f"verdict:{value}")


def unlabel(pr, run_id, n, hour=14):
    return recorded("unlabel", pr, run_id, "label_removed", hour, f"https://github.com/{REPO}/issues/{pr}#event-{n}0",
                    label="verdict:confirmed", withdraws=f"https://github.com/{REPO}/issues/{pr}#event-{n}")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.tmp.name, "plugins", "staff-engineering", "schemas"))
        with open(os.path.join(self.tmp.name, "plugins", "staff-engineering", "schemas", "code-lists.json"), "w") as fh:
            json.dump(LISTS, fh)
        self.lists = er.CodeLists(os.path.join(self.tmp.name, "plugins"))

    def tearDown(self):
        self.tmp.cleanup()

    def jsonl(self, entries, name="log.jsonl"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            for e in entries:
                self.assertIsNone(schema_error(e), e)
                fh.write(json.dumps(e) + "\n")
        return path

    def report(self, entries, day=DAY):
        loaded, repeats = er.load([self.jsonl(entries)], day)
        return er.Report(loaded, day, self.lists, repeats)


class KeysAndDates(Base):
    def test_one_count_per_key(self):
        rep = self.report([run("r1"), review(1, 11), review(1, 11, harvest="h2", day=DAY - datetime.timedelta(days=1)),
                           review(1, 11, harvest="h3")])
        self.assertEqual(len(rep.items), 1)
        self.assertEqual(rep.repeats, 2)
        self.assertEqual(rep.items[0]["date"], DAY - datetime.timedelta(days=1))   # the first logged record

    def test_as_of_date_ignores_later_entries(self):
        later = DAY + datetime.timedelta(days=1)
        confirm = dict(line(3, 5, "DEF-001", "accepted", run_id="r1"), logged_at=ts(later, 12), verdict_at=ts(later, 11))
        entries = [run("r1"), review(1, 11), review(2, 12, day=later), run("r2", day=later),
                   exp("defect_item", [comment(3, 5), "DEF-001"], ["kind_a"]), confirm]
        before = self.report(entries)
        self.assertEqual(sorted(i["unit"] for i in before.items), [f"{REPO}#1", f"{REPO}#3"])
        self.assertEqual(set(before.runs), {"r1"})
        self.assertFalse(next(i for i in before.items if i["source"] == "defect_item")["counting"])
        after = self.report(entries, day=later)
        self.assertEqual(len(after.items), 3)
        self.assertTrue(next(i for i in after.items if i["source"] == "defect_item")["counting"])
        # Same date, same report, whatever was appended since.
        self.assertEqual(er.full(self.report(entries), "text"), er.full(self.report(
            [e for e in entries if e["logged_at"] <= er.end_of(DAY)]), "text"))


class Dating(Base):
    """Items are placed by their event, runs by their end (S-GEN-075 Dating)."""
    key = ("developer", "changes_requested", "review_round.tests")

    def test_a_later_duplicate_never_moves_the_item(self):
        early, late = DAY - datetime.timedelta(days=40), DAY - datetime.timedelta(days=1)
        rep = self.report([review(1, 1, day=late, event=ts(early)), review(1, 1, harvest="h2", event=ts(late))])
        self.assertEqual([(i["date"], i["dated"]) for i in rep.items], [(early, True)])

    def test_window_by_event_not_append_time(self):
        old = DAY - datetime.timedelta(days=er.RECURRING_DAYS)
        # Appended today, but their events are outside the window.
        stale = [review(1, 1), review(1, 2, event=ts(old)), review(2, 3, event=ts(old))]
        self.assertNotIn(self.key, self.report(stale).recurring())
        # Backfilled long after: joins the window of its event from the first report that sees it.
        inside = DAY - datetime.timedelta(days=10)
        back = [review(1, 1, day=inside), review(1, 2, day=DAY + datetime.timedelta(days=5), event=ts(inside)),
                review(2, 3)]
        self.assertNotIn(self.key, self.report(back).recurring())
        self.assertIn(self.key, self.report(back, day=DAY + datetime.timedelta(days=5)).recurring())

    def test_experience_without_event_at_is_undated(self):
        rep = self.report([run("r1"), review(1, 1, event=None), review(1, 2, event=None), review(2, 3)])
        self.assertNotIn(self.key, rep.recurring())
        self.assertIn(self.key, rep.classes())          # still a class, with its rate
        self.assertEqual(rep.undated(), {"developer": (2, 0)})
        md = er.full(rep, "markdown").split("## Undated items")[1].split("##")[0]
        self.assertIn("| developer | 2 | 0 |", md)
        self.assertIn("No move end set", md)

    def test_refusals_by_run_end_and_move_end(self):
        move_end = ts(DAY - datetime.timedelta(days=2), 12)
        before, after = DAY - datetime.timedelta(days=3), DAY - datetime.timedelta(days=1)
        runs = [run("moved", day=before, trigger=("label", 1), refusal_codes=["parse_failed"]),
                run("ended", day=before, trigger=("label", 2), refusal_codes=["parse_failed"],
                    ended_at=ts(before, 9)),
                run("later", day=after, trigger=("label", 3), refusal_codes=["parse_failed"])]
        key = ("developer", er.REFUSAL, "parse_failed")
        loaded, _ = er.load([self.jsonl(runs)], DAY)
        rep = er.Report(loaded, DAY, self.lists, move_end=move_end)
        self.assertEqual({i["ref"][0]: i["dated"] for i in rep.items}, {"moved": False, "ended": True, "later": True})
        self.assertEqual(rep.undated(), {"developer": (0, 1)})
        self.assertNotIn(key, rep.recurring())          # two dated items left
        self.assertIn(key, er.Report(loaded, DAY, self.lists).recurring())   # no move: all three count

    def test_run_end_places_the_refusal(self):
        late_end = ts(DAY - datetime.timedelta(days=er.RECURRING_DAYS), 9)
        rep = self.report([run("r1", refusal_codes=["parse_failed"], ended_at=late_end)])
        self.assertEqual(rep.items[0]["date"], DAY - datetime.timedelta(days=er.RECURRING_DAYS))


class ReviewRounds(Base):
    def test_uncoded_rounds_count_only_toward_the_round_rate(self):
        entries = [run("r1"), run("r2")]
        for n, pr in enumerate((1, 1, 2, 3)):
            entries += [review(pr, 10 + n, code="review_round.none"), review(pr, 20 + n, code="review_round.other"),
                        review(pr, 30 + n, code="round_1")]
        rep = self.report(entries)
        self.assertTrue(all(i["round_only"] and i["counting"] for i in rep.items))
        self.assertEqual((rep.classes(), rep.recurring()), ({}, {}))
        md = er.full(rep, "markdown").split("## Review rounds")[1].split("##")[0]
        self.assertIn("| developer | 12 | 0 | 8 | 4 | 0 | 2 | 6.00 |", md)

    def test_each_review_once_whatever_its_codes(self):
        # One review: its earlier round_1 item, a re-harvest's `none`, and two coded reasons on another.
        entries = [run("r1"), review(1, 1, code="round_1", event=None), review(1, 1, code="review_round.none"),
                   review(1, 2, code="review_round.tests"), review(1, 2, code="review_round.design"),
                   review(2, 3, code="review_round.tests", drafting="gone")]
        rep = self.report(entries)
        self.assertEqual({a: dict(r) for a, r in rep.rounds().items()},
                         {"developer": {f"{REPO}#1 review 1": ("uncoded", True), f"{REPO}#1 review 2": ("coded", True),
                                        f"{REPO}#2 review 3": ("coded", False)}})
        self.assertEqual(sorted(k[2] for k in rep.classes()), ["review_round.design", "review_round.tests"])
        md = er.full(rep, "markdown").split("## Review rounds")[1].split("##")[0]
        self.assertIn("| developer | 3 | 2 | 1 | 0 | 1 | 1 | 2.00 |", md)

    def test_coded_round_is_a_class_and_can_recur(self):
        rep = self.report([review(1, 1), review(1, 2), review(2, 3)])
        self.assertIn(("developer", "changes_requested", "review_round.tests"), rep.recurring())


class VerdictGating(Base):
    def entries(self):
        finding = lambda fid, code: exp("reviewer_finding", [comment(1, 50), fid], code, drafting="r1",
                                        agent="reviewer/code", source_run="rv1")
        return [run("r1"), run("rv1", agent="reviewer/code", plugin="staff-review"),
                finding("CC-1|a", ["CC-1", "logic", "major"]), finding("CC-2|b", ["CC-2", "style", "minor"]),
                exp("defect_item", [comment(2, 60), "DEF-001"], ["kind_a"], drafting="r2"),
                exp("defect_item", [comment(2, 60), "DEF-002"], ["kind_a"], drafting="r2"),
                exp("design_request", [comment(2, 61), "DR-001"], ["need_a"], drafting="r3"),
                review(4, 70)]

    def test_no_verdicts_yet(self):
        rep = self.report(self.entries())
        gated = [i for i in rep.items if i["source"] in er.GATED]
        self.assertTrue(gated and all(i["state"] == "no verdict yet" and not i["counting"] for i in gated))
        # Review rounds count when they happen.
        self.assertTrue(next(i for i in rep.items if i["source"] == "changes_requested")["counting"])
        text = er.full(rep, "text")
        self.assertIn("No verdicts yet", text)
        self.assertIn("5 item(s) have no verdict yet", text)

    def test_review_line_applies_to_every_finding_of_its_comment(self):
        rep = self.report(self.entries() + [line(1, 50, "review", "accepted")])
        self.assertTrue(all(i["counting"] for i in rep.items if i["source"] == "reviewer_finding"))
        # A line resolved to another comment judges nothing here.
        rep = self.report(self.entries() + [line(1, 51, "review", "accepted")])
        self.assertFalse(any(i["counting"] for i in rep.items if i["source"] == "reviewer_finding"))

    def test_labels_never_judge_findings(self):
        # S-GEN-071: a label on the reviewer's run or the drafting run, or a /review verdict, judges no finding.
        for v in (label(1, "rv1", "accepted"), label(1, "r1", "accepted"), verdict("rv1", "accepted"),
                  verdict("r1", "accepted")):
            rep = self.report(self.entries() + [v])
            self.assertEqual({i["state"] for i in rep.items if i["source"] == "reviewer_finding"}, {"no verdict yet"})

    def test_a_line_naming_the_finding_beats_the_review_line(self):
        rep = self.report(self.entries() + [line(1, 50, "review", "accepted", hour=15),
                                            line(1, 50, "CC-2|b", "rejected", hour=13, n=901)])
        state = {i["ref"][-1]: i["state"] for i in rep.items if i["source"] == "reviewer_finding"}
        self.assertEqual(state, {"CC-1|a": "confirmed", "CC-2|b": "rejected"})

    def test_the_latest_line_wins(self):
        rep = self.report(self.entries() + [line(1, 50, "CC-1|a", "accepted"),
                                            line(1, 50, "CC-1|a", "rejected", hour=15, n=901)])
        self.assertEqual(next(i["state"] for i in rep.items if i["ref"][-1] == "CC-1|a"), "rejected")

    def test_content_derived_finding_id_joins_every_earlier_finding_with_it(self):
        # S-GEN-071 Resolution: the same finding_id posted again in a later review names the same finding.
        again = exp("reviewer_finding", [comment(1, 55), "CC-1|a"], ["CC-1", "logic", "major"], drafting="r1",
                    agent="reviewer/code", source_run="rv2", event=ts(DAY, 5))
        late = exp("reviewer_finding", [comment(1, 58), "CC-1|a"], ["CC-1", "logic", "major"], drafting="r1",
                   agent="reviewer/code", source_run="rv3", event=ts(DAY, 20))
        rep = self.report(self.entries() + [again, late, line(1, 55, "CC-1|a", "accepted")])
        state = {i["ref"]: i["state"] for i in rep.items if i["ref"][-1] == "CC-1|a"}
        self.assertEqual(state, {(comment(1, 50), "CC-1|a"): "confirmed", (comment(1, 55), "CC-1|a"): "confirmed",
                                 (comment(1, 58), "CC-1|a"): "no verdict yet"})    # posted after the line
        # Another PR's finding with that ID is not joined.
        other = exp("reviewer_finding", [comment(9, 90), "CC-1|a"], ["CC-1", "logic", "major"], drafting="r1",
                    agent="reviewer/code", source_run="rv1")
        rep = self.report(self.entries() + [other, line(1, 50, "CC-1|a", "accepted")])
        self.assertEqual(next(i["state"] for i in rep.items if i["unit"] == f"{REPO}#9"), "no verdict yet")

    def test_numbered_ids_are_judged_only_in_the_resolved_comment(self):
        # Two write stages that raced to D-1 never share a verdict (S-GEN-071 Resolution).
        entries = [run("r2"), run("r4"),
                   exp("defect_item", [comment(2, 60), "D-1"], ["kind_a"], drafting="r2"),
                   exp("defect_item", [comment(2, 62), "D-1"], ["kind_a"], drafting="r4")]
        rep = self.report(entries + [line(2, 62, "D-1", "accepted", run_id="r4")])
        self.assertEqual({i["ref"][0]: i["state"] for i in rep.items},
                         {comment(2, 60): "no verdict yet", comment(2, 62): "confirmed"})

    def test_defect_items_and_design_requests_by_their_own_lines_only(self):
        # docs/decisions.md, 2026-12-10, revisited: only an item's own verdict line judges it.
        rep = self.report(self.entries() + [line(2, 60, "DEF-001", "accepted", run_id="r2"),
                                            line(2, 60, "DEF-002", "rejected", run_id="r2", n=901),
                                            line(2, 61, "DR-001", "accepted", run_id="r3", n=902)])
        state = {i["ref"][-1]: (i["state"], i["counting"]) for i in rep.items if i["source"] in er.GATED}
        self.assertEqual((state["DEF-001"], state["DEF-002"], state["DR-001"]),
                         (("confirmed", True), ("rejected", False), ("confirmed", True)))
        # A line on a sibling item, or resolved to another comment, doesn't judge them.
        rep = self.report(self.entries() + [line(2, 61, "DEF-001", "accepted", run_id="r3"),
                                            line(2, 60, "DR-001", "accepted", run_id="r2", n=901)])
        self.assertFalse(any(i["counting"] for i in rep.items if i["source"] in ("defect_item", "design_request")))

    def test_labels_never_judge_items(self):
        # A label judges a whole run: on the posting run, another run or another PR, it judges no item.
        for v in (label(2, "r2", "accepted"), label(2, "r3", "rejected", n=2), label(3, "r2", "accepted"),
                  label(2, "r1", "accepted")):
            rep = self.report(self.entries() + [v])
            self.assertEqual({i["state"] for i in rep.items if i["source"] in ("defect_item", "design_request")},
                             {"no verdict yet"})
        # A removed label changes nothing either, and the item's own line stands beside any label.
        rep = self.report(self.entries() + [label(2, "r2", "rejected"), unlabel(2, "r2", 1),
                                            line(2, 60, "DEF-001", "accepted", run_id="r2")])
        state = {i["ref"][-1]: i["state"] for i in rep.items if i["source"] == "defect_item"}
        self.assertEqual(state, {"DEF-001": "confirmed", "DEF-002": "no verdict yet"})

    def test_merges_and_closes_judge_no_item(self):
        merge = recorded("merge", 2, "r2", "accepted", 13, f"https://github.com/{REPO}/pull/2#event-7")
        rep = self.report(self.entries() + [merge])
        self.assertFalse(any(i["counting"] for i in rep.items if i["source"] in er.GATED))

    def test_review_command_verdicts_judge_no_item(self):
        # A /review comment is no verdict line: neither its run verdict nor its per-item verdicts judge an item.
        rep = self.report(self.entries() + [verdict("r2", "accepted", items={"DEF-001": "accepted", "DEF-002": "rejected"}),
                                            verdict("r3", "accepted")])
        self.assertEqual({i["state"] for i in rep.items if i["source"] in ("defect_item", "design_request")},
                         {"no verdict yet"})
        # Beside a line, the line decides.
        rep = self.report(self.entries() + [verdict("r2", "accepted", items={"DEF-002": "accepted"}),
                                            line(2, 60, "DEF-002", "rejected", run_id="r2")])
        self.assertEqual(next(i["state"] for i in rep.items if i["ref"][-1] == "DEF-002"), "rejected")

    def test_subject_agent_and_checklist(self):
        rep = self.report(self.entries() + [line(1, 50, "review", "accepted")])
        keys = {rep.class_key(i) for i in rep.items if i["source"] == "reviewer_finding"}
        self.assertEqual(keys, {("developer", "reviewer_finding", "reviewer/code: CC-1 / logic / major"),
                                ("developer", "reviewer_finding", "reviewer/code: CC-2 / style / minor")})

    def test_reviewer_false_positive_classes(self):
        rep = self.report(self.entries() + [line(1, 50, "review", "rejected")])
        text = er.full(rep, "markdown")
        section = text.split("## Reviewer findings by verdict")[1]
        self.assertIn("| reviewer/code | CC-1 / logic / major | 0 | 0 | 1 | 0 | 0 | 0 |", section)

    def test_findings_on_human_prs_count_only_in_the_reviewers_own_counts(self):
        # S-GEN-074/075: the subject run is the reviewer's own; a confirmed one is never a class.
        entries = [run("rv1", agent="reviewer/code", plugin="staff-review")]
        for pr in (1, 2, 3):
            entries.append(exp("reviewer_finding", [comment(pr, pr), "CC-1|x"], ["CC-1", "logic", "major"],
                               drafting="rv1", agent="reviewer/code", source_run="rv1"))
            entries.append(line(pr, pr, "CC-1|x", "accepted", n=900 + pr))
        rep = self.report(entries)
        self.assertTrue(all(i["own_review"] and i["counting"] for i in rep.items))
        self.assertEqual((rep.classes(), rep.recurring()), ({}, {}))
        section = er.full(rep, "markdown").split("## Reviewer findings by verdict")[1]
        self.assertIn("| reviewer/code | CC-1 / logic / major | 3 | 0 | 0 | 0 | 0 | 0 |", section)
        self.assertIn("3 finding(s) on human PRs count only here", section)


class SignOff(Base):
    def test_signoff_codes_count_only_toward_the_flag_rate(self):
        entries = [run("r1"), run("r2")]
        for n, pr in enumerate((1, 1, 2, 3)):
            entries.append(exp("failed_check", [f"{REPO}#{pr}", f"{n:040d}", "staff/diff-check"],
                               ["staff/diff-check", "flag_dependency"], drafting="r1"))
        entries.append(exp("failed_check", [f"{REPO}#9", "a" * 40, "staff/diff-check"],
                           ["staff/diff-check", "flag_dependency"], drafting="gone"))
        rep = self.report(entries)
        self.assertTrue(all(i["signoff"] for i in rep.items))
        self.assertEqual(rep.classes(), {})
        self.assertEqual(rep.recurring(), {})
        md = er.full(rep, "markdown")
        self.assertIn("| developer | 4 | 1 | 2 | 2.00 |", md.split("## Flag rates")[1])

    def test_non_signoff_check_code_is_a_class(self):
        rep = self.report([run("r1"), exp("failed_check", [f"{REPO}#1", "b" * 40, "staff/diff-check"],
                                          ["staff/diff-check", "diff_failed"], drafting="r1")])
        self.assertEqual(list(rep.classes()), [("developer", "failed_check", "staff/diff-check / diff_failed")])

    def test_real_code_lists_mark_signoff(self):
        lists = er.CodeLists(os.path.join(STAFF, "plugins"))
        self.assertTrue(lists.signoff("staff/diff-check", "flag_dependency"))
        self.assertTrue(lists.signoff("BA: AC diff", "ac.removed"))
        self.assertFalse(lists.signoff("staff/diff-check", "not_a_code"))
        self.assertEqual(lists.refusal_code("developer", "path_out_of_scope"), "path_out_of_scope")
        self.assertEqual(lists.refusal_code("analyst", "path_out_of_scope"), "other")


class Recurring(Base):
    def test_threshold_needs_three_items_across_two_prs(self):
        key = ("developer", "changes_requested", "review_round.tests")
        self.assertNotIn(key, self.report([review(1, 1), review(1, 2), review(1, 3)]).recurring())  # one PR
        self.assertNotIn(key, self.report([review(1, 1), review(2, 2)]).recurring())                # two items
        rec = self.report([review(1, 1), review(1, 2), review(2, 3)]).recurring()
        self.assertEqual(rec[key], (3, [f"{REPO}#1", f"{REPO}#2"]))

    def test_thirty_day_window(self):
        edge = DAY - datetime.timedelta(days=er.RECURRING_DAYS - 1)
        out = DAY - datetime.timedelta(days=er.RECURRING_DAYS)
        key = ("developer", "changes_requested", "review_round.tests")
        self.assertIn(key, self.report([review(1, 1, day=edge), review(1, 2), review(2, 3)]).recurring())
        rep = self.report([review(1, 1, day=out), review(1, 2), review(2, 3)])
        self.assertNotIn(key, rep.recurring())
        self.assertIn(key, rep.classes())       # still a class, just not recurring

    def test_unconfirmed_findings_are_not_recurring(self):
        entries = [run("r1"), run("rv1", agent="reviewer/code", plugin="staff-review")]
        for pr in (1, 2, 3):
            entries.append(exp("reviewer_finding", [comment(pr, pr), "CC-1|x"], ["CC-1", "logic", "major"],
                               agent="reviewer/code", source_run="rv1"))
        self.assertEqual(self.report(entries).recurring(), {})
        lines = [line(pr, pr, "review", "accepted", n=900 + pr) for pr in (1, 2, 3)]
        self.assertEqual(len(self.report(entries + lines).recurring()), 1)


class Refusals(Base):
    def test_each_code_once_per_run_and_unknown_codes_are_other(self):
        # The schema keeps a run's codes unique; two unknown codes are still one `other` for the run.
        rep = self.report([run("r1", refusal_codes=["path_out_of_scope", "made_up", "also_made_up"])])
        self.assertEqual(sorted(i["code"] for i in rep.items if i["source"] == er.REFUSAL),
                         [("other",), ("path_out_of_scope",)])

    def test_recurrence_unit_for_scheduled_runs_is_the_utc_day(self):
        d1, d2 = DAY - datetime.timedelta(days=1), DAY
        same_day = [run(f"s{n}", trigger=("schedule", 1), day=d2, refusal_codes=["parse_failed"]) for n in range(3)]
        key = ("developer", er.REFUSAL, "parse_failed")
        self.assertNotIn(key, self.report(same_day).recurring())
        two_days = same_day[:2] + [run("s9", trigger=("dispatch", 1), day=d1, refusal_codes=["parse_failed"])]
        self.assertEqual(self.report(two_days).recurring()[key], (3, [d1.isoformat(), d2.isoformat()]))

    def test_recurrence_unit_for_triggered_runs_is_the_ref(self):
        runs = [run("c1", trigger=("comment", 5), refusal_codes=["parse_failed"]),
                run("c2", trigger=("label", 5), refusal_codes=["parse_failed"]),
                run("c3", trigger=("pull_request", 6), refusal_codes=["parse_failed"])]
        rec = self.report(runs).recurring()
        self.assertEqual(rec[("developer", er.REFUSAL, "parse_failed")], (3, [f"{REPO}#5", f"{REPO}#6"]))

    def test_refusal_from_run_record_to_report(self):
        # The harness refused a developer output: run_record.py writes the code, the ledger entry
        # carries it, and the report counts it from the JSONL export.
        result = os.path.join(self.tmp.name, "validation.json")
        with open(result, "w") as fh:
            json.dump({"ok": False, "reason": "path_out_of_scope", "detail": "/proposed_files/0"}, fh)
        record = os.path.join(self.tmp.name, "run-record.json")
        proc = run_cli("run_record.py", "write", "--out", record, "--run-id", "200-1", "--attempt", "1",
                       "--identity", "example-engineering", "--plugin", "staff-engineering", "--agent", "developer",
                       "--model", "claude-x", "--staff-sha", "a" * 40, "--product-sha", "b" * 40,
                       "--trigger-type", "label", "--trigger-ref", f"{REPO}#9", "--result", result,
                       "--reason", "path_out_of_scope", "--input", fixture("comments.json"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(record) as fh:
            entry = check(entry_from_record(json.load(fh), logged_at=ts(DAY, 10)))
        log = os.path.join(self.tmp.name, "ledger.jsonl")
        append_jsonl(log, entry)
        rep = er.Report(er.load([log], DAY)[0], DAY, self.lists)
        self.assertEqual([(i["agent"], i["code"], i["ref"], i["unit"]) for i in rep.items],
                         [("developer", ("path_out_of_scope",), ("200-1",), f"{REPO}#9")])
        md = er.full(rep, "markdown").split("## Harness refusals")[1].split("##")[0]
        self.assertIn("| developer | path_out_of_scope | 1 |", md)


class EvalDrop(Base):
    def test_items_of_eval_runs_are_dropped(self):
        entries = [run("live"), run("ev", eval_set="hidden", refusal_codes=["parse_failed"]),
                   review(1, 1, drafting="ev"), review(2, 2, drafting="live")]
        rep = self.report(entries)
        self.assertEqual([i["ref"] for i in rep.items], [(f"{REPO}#2 review 2",)])
        self.assertEqual(rep.dropped_eval, {"changes_requested": 1, er.REFUSAL: 1})
        per_version, per_agent = rep.subject_runs()
        self.assertEqual(per_agent, {"developer": 1})
        self.assertNotIn("ev", {i["ref"][0] for i in rep.items})


class Overrides(Base):
    def test_share_not_recommended_per_agent_and_kind(self):
        q = lambda cid, kind, outcome, agent="developer": exp(
            "question", [comment(1, cid), "Q-1"], [kind, outcome], agent=agent)
        entries = [q(1, "scope", "recommended"), q(2, "scope", "alternative"), q(3, "scope", "free"),
                   q(4, "scope", "recommended"), q(5, "data", "recommended"), q(6, "scope", "alternative", "architect")]
        md = er.full(self.report(entries), "markdown").split("## Recommendation overrides")[1]
        self.assertIn("| developer | scope | 4 | 2 | 1 | 1 | 50% |", md)
        self.assertIn("| developer | data | 1 | 1 | 0 | 0 | 0% |", md)
        self.assertIn("| architect | scope | 1 | 0 | 1 | 0 | 100% |", md)


class Rates(Base):
    def test_class_rate_per_skill_version(self):
        entries = [run("a1", version="1.0.0"), run("a2", version="1.0.0"), run("b1", version="1.1.0"),
                   run("sk", version="1.1.0", status="skipped_by_switch"),
                   review(1, 1, drafting="a1"), review(2, 2, drafting="b1"), review(3, 3, drafting="pre")]
        md = er.full(self.report(entries), "markdown").split("## Class rates")[1].split("## Flag")[0]
        self.assertIn("| developer | changes_requested | review_round.tests | 1.0.0 | 1 | 2 | 0.50 |", md)
        self.assertIn("| developer | changes_requested | review_round.tests | 1.1.0 | 1 | 1 | 1.00 |", md)
        self.assertIn("| developer | changes_requested | review_round.tests | (run not in ledger) | 1 | n/a | n/a |", md)
        self.assertIn("1 counting item(s) have a subject run that isn't in the ledger", md)


class Output(Base):
    def entries(self):
        return [run("r1"), review(1, 1), review(1, 2), review(2, 3),
                run("rv", agent="reviewer/code", plugin="staff-review")]

    def test_counts_only(self):
        text = er.counts_only(self.report(self.entries()), "markdown")
        self.assertIn("| developer | 1 | 0 | 0 | 0 |", text)
        self.assertIn("| reviewer/code | 0 | 0 | 0 | 0 |", text)
        self.assertNotIn("review_round", text)          # the digest shows counts, never class codes

    def test_lesson_follow_up_is_empty(self):
        text = er.full(self.report(self.entries()), "text")
        self.assertIn("Lesson follow-up\n----------------\n\n(none) No lessons source yet", text)

    def test_cli(self):
        log = self.jsonl(self.entries())
        root = os.path.join(self.tmp.name, "plugins")
        proc = run_cli("experience_report.py", "--log", log, "--date", DAY.isoformat(), "--format", "markdown",
                       "--code-lists-root", root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith("# Experience report as of 2026-12-06\n"))
        self.assertIn(f"| developer | changes_requested | review_round.tests | 3 | {REPO}#1, {REPO}#2 |", proc.stdout)
        proc = run_cli("experience_report.py", "--log", log, "--date", DAY.isoformat(), "--counts-only",
                       "--code-lists-root", root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("developer      1", proc.stdout)
        self.assertNotIn("Recurring classes (", proc.stdout)

    def test_cli_bad_date_fails_closed(self):
        proc = run_cli("experience_report.py", "--log", self.jsonl(self.entries()), "--date", "06.12.2026")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("log_invalid", proc.stderr)

    def test_cli_move_end(self):
        log = self.jsonl([run("m1", refusal_codes=["parse_failed"])])
        root = os.path.join(self.tmp.name, "plugins")
        proc = run_cli("experience_report.py", "--log", log, "--date", DAY.isoformat(), "--format", "markdown",
                       "--code-lists-root", root, "--move-end", ts(DAY, 23))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("| developer | 0 | 1 |", proc.stdout.split("## Undated items")[1])
        proc = run_cli("experience_report.py", "--log", log, "--date", DAY.isoformat(), "--move-end", "2026-12-06")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("log_invalid", proc.stderr)


if __name__ == "__main__":
    unittest.main()
