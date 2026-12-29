"""The ticket review's evals (S-GEN-045, S-BA-067): the slot plans, a task's rules and validity check, the ticket the live
review reads, the matching and the totals."""
import argparse
import copy
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import yaml
from jsonschema import Draft202012Validator

from helpers import STAFF, run_cli
import ticket_review
import ticket_review_eval as E
from common import HarnessError
from eval_aggregate import aggregate_counts, summary_counts
from eval_plan import input_files
from eval_task import load_task
from prepare_agent import CONTRACTS, build_prompt, cli_schema
from seed_task import SLOT_PLANS, reviewer_ticket_task, slot_entry, slot_plan
from test_eval import product_repo, write
from test_review_selection import base_files
from ticket_review_task import SIBLINGS, TICKET, issue_files

TASK_SCHEMA = os.path.join(STAFF, "evals", "schemas", "reviewer-ticket-task.schema.json")
SEEDER_SCHEMA = os.path.join(STAFF, "plugins", "staff-meta", "schemas", "seeder-reviewer-ticket-output.schema.json")
PRODUCT = None


def product():
    """The ticket review tests' product, with an operator-visible requirement of its own for a second ticket."""
    global PRODUCT
    if PRODUCT is None:
        md, specs = base_files()
        md["requirements/plans/REQ-002.md"] = {**copy.deepcopy(md["requirements/plans/REQ-001.md"]), "id": "REQ-002", "acceptance_criteria": [
            {"id": "REQ-002/AC-001", "key": {"target_id": "week"}, "then": ["A week is shown"], "cites": ["A-001"]}]}
        files = {p: f"---\n{yaml.safe_dump(v)}---\nProse\n" for p, v in md.items()}
        files.update({p: json.dumps(v) for p, v in specs.items()})
        files[".staff/areas.yml"] = "areas:\n  plans:\n    paths: [requirements/plans/**]\n  billing:\n    paths: [requirements/billing/**]\n"
        files["backend/src/plan-store.ts"] = "export {}\n"
        PRODUCT = product_repo(files)
    return PRODUCT


def defect(item="TR-1", classification="constraint", **over):
    return {"item": item, "classification": classification, "blocker": True, "location": "REQ-001/AC-001",
            "cites": ["REQ-001/AC-001", "ADR-001/C-001"], "terms": [], "sibling": None,
            "corrected_text": "The plan is saved for today only.", **over}


NEAR = {"note": "The save looks undefined, but the rule says it.", "settled_by": ["R-001"], "type": "settled"}
SIBLING = {"title": "Show a week", "goal": "The Owner sees a week at once.", "acs": ["REQ-002/AC-001"], "left_out": [], "designs": []}


def task(kind="seeded", planted=None, **over):
    ticket = {"title": "Plan a day", "goal": "The Owner plans a day and sees it.", "acs": ["REQ-001/AC-001", "REQ-001/AC-002"],
              "left_out": ["Copying a plan to another day"], "designs": ["ADR-001", "IF-001@1.10.0"], "after": []}
    ticket.update(over.pop("ticket", {}))
    seeded = kind == "seeded"
    t = {"version": 1, "id": "a1b2c3d4e5f6", "agent": "reviewer-ticket", "set": "promotion", "kind": kind, "base_sha": product()[1],
         "ticket": ticket, "siblings": [], "decisions": [], "overlay": [],
         "spec": {"defect": (planted or defect()) if seeded else None, "near_problems": [] if seeded else [NEAR], "sound": not seeded}}
    t.update(over)
    return t


def load(t):
    return load_task(write(tempfile.mkdtemp(), "t.json", t), TASK_SCHEMA)


def codes(t, plan=None):
    return [f["code"] for f in E.check_task(copy.deepcopy(t), product()[0], tempfile.mkdtemp(), plan)[1]]


class TaskRules(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(load(task())["kind"], "seeded")
        self.assertEqual(load(task("clean", set="golden", split="hidden"))["split"], "hidden")

    def test_refusals(self):
        clean, seeded = task("clean"), task()
        cases = [task(set="golden"), task(split="visible"), {**clean, "kind": "seeded"}, {**seeded, "kind": "clean"},
                 {**clean, "spec": {**clean["spec"], "near_problems": []}}, {**clean, "spec": {**clean["spec"], "sound": False}},
                 task(overlay=[{"path": "backend/src/x.ts", "content": "x"}]), task(ticket={"acs": []}),
                 task(planted=defect(cites=["REQ-001"]))]
        for t in cases:
            with self.assertRaises(HarnessError, msg=json.dumps(t)[:150]) as err:
                load(t)
            self.assertEqual(err.exception.reason, "input_invalid")


class Check(unittest.TestCase):
    def test_sound_tasks_pass(self):
        self.assertEqual(codes(task(), slot_plan("seeded", 1, "golden", "reviewer-ticket")), [])
        self.assertEqual(codes(task("clean"), {"near_problems": 1, "unbuilt": 0, "list": False}), [])

    def test_the_plan(self):
        self.assertEqual(codes(task(), {"item": "TR-1", "classification": "constraint", "blocker": False}), ["plan_mismatch"])
        self.assertEqual(codes(task(), {"list": True}), ["plan_mismatch"])
        self.assertEqual(codes(task("clean"), {"near_problems": 1, "unbuilt": 1}), ["plan_mismatch"])
        # ADR-003 is a system design that doesn't name the requirement, so its constraint is context.
        far = task(planted=defect(cites=["REQ-001/AC-001", "ADR-003/C-001"]))
        self.assertEqual((codes(far, {"unnamed": True}), codes(far, {"unnamed": False})), ([], ["plan_mismatch"]))
        self.assertEqual(codes(task(), {"unnamed": True}), ["plan_mismatch"])

    def test_the_ticket_is_ready_and_names_no_file(self):
        self.assertEqual(codes(task(ticket={"acs": ["REQ-001/AC-001", "REQ-001/AC-003"]})), ["ticket_not_ready"])   # retired
        self.assertEqual(codes(task(ticket={"designs": ["IF-001@2.0.0"]})), ["ticket_not_ready"])                    # a draft
        self.assertEqual(codes(task(ticket={"after": [0]})), ["ticket_not_ready"])
        named = {"goal": "Change plan-store.ts so the Owner plans a day."}
        self.assertEqual(codes(task(ticket=named)), ["file_named"])
        plant = defect("TR-4", "solution_named", blocker=False, location="Change plan-store.ts", cites=[], terms=["plan-store.ts"])
        self.assertEqual(codes(task(ticket=named, planted=plant)), [])
        self.assertEqual(codes(task(ticket=named, planted={**plant, "terms": ["other.ts"]})), ["term_absent"])

    def test_a_tr5_defects_terms_are_not_the_acs_own_words(self):
        for classification in ("missing", "ambiguous", "untestable"):
            with self.subTest(classification):
                gap = defect("TR-5", classification, cites=["REQ-001/AC-001"], terms=["longest name"])
                self.assertEqual(codes(task(planted=gap)), [])
                gap["terms"] = ["longest name", "AC-001"]      # in the AC's record as the reviewer reads it
                self.assertEqual(codes(task(planted=gap)), ["term_in_source"])
        self.assertEqual(codes(task(planted=defect(terms=["AC-001"]))), [])
        goal = defect("TR-5", "ambiguous", cites=["REQ-001/AC-001"], location="plans a day", terms=["sees it"])
        self.assertEqual(codes(task(planted=goal)), ["term_in_source"])      # the ticket's own sentence
        self.assertEqual(codes(task(planted={**goal, "terms": ["for tomorrow"]})), [])

    def test_the_list(self):
        shared = {**SIBLING, "acs": ["REQ-001/AC-002"]}
        self.assertEqual(codes(task(siblings=[SIBLING])), [])
        self.assertEqual(codes(task(siblings=[shared])), ["sibling_overlap"])
        overlap = defect("TR-3", "overlap", blocker=False, cites=[], sibling=0)
        self.assertEqual(codes(task(siblings=[shared], planted=overlap)), [])
        self.assertEqual(codes(task(siblings=[shared], planted={**overlap, "sibling": 1})), ["defect_shape"])

    def test_the_shape_of_a_defect(self):
        bad = [defect(cites=["REQ-001/AC-001"]), defect(cites=["REQ-001/AC-001", "ADR-001"]), defect("TR-5", "missing", cites=["REQ-001/AC-001"]),
               defect("TR-2", "sources_conflict", cites=["R-001"]), defect("TR-2", "rule", cites=["REQ-001/AC-001"]), defect("TR-3", "order", cites=[]),
               defect(sibling=0)]
        for d in bad:
            with self.subTest(d["classification"], cites=d["cites"]):
                self.assertEqual(codes(task(planted=d)), ["defect_shape"])

    def test_ids_the_reviewer_is_not_given(self):
        for cited in ("ADR-004/C-001", "ADR-005/C-001", "ADR-001/C-002", "REQ-002/AC-001", "R-009"):
            with self.subTest(cited):                    # another area, proposed, a rejected option, another ticket's AC, unknown
                self.assertIn("id_not_given", codes(task(planted=defect(cites=["REQ-001/AC-001", "ADR-001/C-001", cited]))))
        self.assertEqual(codes(task("clean", spec={"defect": None, "sound": True, "near_problems": [{**NEAR, "settled_by": ["R-009"]}]})), ["id_not_given"])

    def test_nothing_gives_the_plant_away(self):
        self.assertEqual(codes(task(planted=defect(location="not in the ticket"))), ["location_absent"])
        self.assertEqual(codes(task(planted=defect(corrected_text="the owner  plans a day and sees it."))), ["spec_leak"])
        self.assertEqual(codes(task(decisions=[{"body": "Seeded decision"}])), ["spec_leak"])

    def test_the_overlay(self):
        self.assertEqual(codes(task(overlay=[{"path": "architecture/plans/adr/ADR-009.md", "content": "no front matter"}])), ["overlay_invalid"])
        self.assertEqual(codes(task(overlay=[{"path": "architecture/plans/adr/ADR-009.md", "content": "---\nid: ADR-001\n---\n"}])), ["overlay_invalid"])
        self.assertEqual(codes(task(overlay=[{"path": "requirements/plans/REQ-009.md", "content": "---\nid: REQ-009\nstatus: ready\n---\n"}])),
                         ["overlay_invalid"])

    def test_a_bad_overlay_says_what_is_wrong(self):
        def problems(path, content):
            return E.check_task(task(overlay=[{"path": path, "content": content}]), product()[0], tempfile.mkdtemp())[1][0]["problems"]
        adr = "architecture/plans/adr/ADR-009.md"
        self.assertEqual(problems(adr, "no front matter"), ["no YAML front matter"])
        self.assertEqual(problems(adr, "---\nid: ADR-001\n---\n"), ["ADR-001 is in two files"])
        self.assertEqual(problems(adr, "---\nid: ADR-009\n x: [\n---\n"), ["ADR-009.md can't be parsed"])
        self.assertTrue(problems("requirements/plans/REQ-009.md", "---\nid: REQ-009\n---\n")[0].startswith("schema: "))

    def test_a_word_the_product_already_uses_gives_nothing_away(self):
        self.assertIsNone(E.telltale("The seeded catalog", "A seeded list"))
        self.assertEqual((E.telltale("Seeded and seeded", "A seeded list"), E.telltale("planted", "seeded"), E.telltale("TBD")), ("seeded", "planted", "tbd"))
        self.assertIn("Prose", E.base_text(product()[0], "knowledge/rules/plans/R-001.md"))
        self.assertEqual(E.base_text(product()[0], "knowledge/rules/plans/R-404.md"), "")

    def test_an_input_that_cannot_be_built(self):
        with mock.patch.object(E, "DEFAULT_MAX_BYTES", 10), mock.patch.object(E.review_input, "__kwdefaults__", {"repo": "eval/eval", "max_bytes": 10}):
            self.assertEqual(codes(task()), ["input_invalid"])

    def test_evidence_cut_for_size(self):
        def cut(t, max_bytes):
            with mock.patch.object(E.review_input, "__kwdefaults__", {"repo": "eval/eval", "max_bytes": max_bytes}):
                found = E.check_task(copy.deepcopy(t), product()[0], tempfile.mkdtemp())[1]
            return [(f["code"], f.get("cut")) for f in found]

        def with_list(planted):
            return task(siblings=[SIBLING], planted=planted)

        # The caps cut, one after the other: the component and the list, a linked operation, the constraint of an ADR out of scope.
        context, operation, constraint = 4300, 3700, 3620
        order = with_list(defect("TR-3", "order", blocker=False, cites=[], sibling=0))
        component = with_list(defect("TR-1", "component", cites=["REQ-001/AC-001"], terms=["the store"]))
        interface = with_list(defect("TR-1", "interface", cites=["REQ-001/AC-001"], terms=["a week"]))
        far = with_list(defect(cites=["REQ-001/AC-001", "ADR-003/C-001"]))
        near = task("clean", siblings=[SIBLING], spec={"defect": None, "sound": True, "near_problems": [{**NEAR, "settled_by": ["IF-001@1.10.0"]}]})
        gone = "IF-001@1.10.0#listAll"
        for name, t, before, at, lost in (("list", order, 20000, context, "plan_block"), ("component", component, 20000, context, "CMP-001"),
                                          ("interface", interface, context, operation, gone), ("near-problem", near, context, operation, gone),
                                          ("constraint", far, operation, constraint, "ADR-003/C-001")):
            with self.subTest(name):
                self.assertEqual((cut(t, before), cut(t, at)), ([], [("evidence_cut", [lost])]))
        self.assertEqual(cut(with_list(defect()), constraint), [])      # what was cut doesn't matter to this defect

    def test_the_command(self):
        d = tempfile.mkdtemp()
        path = lambda n: os.path.join(d, n)
        args = ["check", "--task", write(d, "t.json", task()), "--product", product()[0], "--work", path("w"), "--out", path("c.json"), "--out-task", path("o.json")]
        done = run_cli("ticket_review_eval.py", *args)
        self.assertEqual((done.returncode, done.stdout), (0, "valid\n"), done.stderr)
        self.assertTrue(os.path.exists(path("o.json")))
        os.remove(path("o.json"))
        write(d, "r.json", {"plan": {"list": True}})
        done = run_cli("ticket_review_eval.py", *args, "--request", path("r.json"))
        self.assertEqual((done.returncode != 0, done.stdout, os.path.exists(path("o.json"))), (True, "refused: plan_mismatch\n", False))


class Ticket(unittest.TestCase):
    """The files of the agent job, through the live review's own `input` command."""
    def input(self, t):
        d = tempfile.mkdtemp()
        path = lambda n: os.path.join(d, n)
        gov = lambda n: os.path.join(STAFF, "governance", n)
        write(d, "t.json", t)
        made = run_cli("ticket_review_task.py", "--task", path("t.json"), "--repo", "org/app", "--operator", "giokur",
                       "--operators", gov("operators.yml"), "--identities", gov("identities.yml"), "--out-issue", path("i.json"), "--out-comments-dir", path("c"))
        self.assertEqual((made.returncode, made.stdout), (0, "ticket written\n"), made.stderr)
        done = run_cli("ticket_review.py", "input", "--repo", "org/app", "--issue", str(TICKET), "--product-dir", product()[0], "--product-sha", "a" * 40,
                       "--operators", gov("operators.yml"), "--identities", gov("identities.yml"), "--areas", os.path.join(product()[0], ".staff/areas.yml"),
                       "--run-id", "1-1", "--trigger", "dispatch", "--issue-file", path("i.json"), "--comments-dir", path("c"),
                       "--out", path("in.json"), "--meta-out", path("m.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(path("in.json"), encoding="utf-8") as fh:
            return json.load(fh)

    def test_a_ticket_alone(self):
        data = self.input(task())
        self.assertEqual((data["list"], data["untrusted"]["operator_decisions"], data["untrusted"]["decisions_not_found"]), (False, [], []))
        self.assertIn("**ACs:** REQ-001/AC-001, REQ-001/AC-002", data["untrusted"]["ticket"]["body"])
        self.assertNotIn("for today only", json.dumps(data))

    def test_a_ticket_of_a_list_with_a_decision(self):
        siblings = [{**SIBLING, "title": "Later"}, SIBLING]
        siblings[0]["acs"], siblings[1]["acs"] = ["REQ-002/AC-001"], ["REQ-001/AC-002"]
        data = self.input(task(ticket={"after": [1], "acs": ["REQ-001/AC-001"]}, siblings=siblings, decisions=[{"body": "Keep one plan a day."}]))
        steps = data["sources"]["context"]["plan_block"]["steps"]
        self.assertEqual([s["ticket"] for s in steps], [SIBLINGS + 1, TICKET, SIBLINGS])            # in the list's order
        self.assertEqual(steps[1]["after"], [SIBLINGS + 1])
        self.assertTrue(data["list"])
        self.assertEqual([d["body"] for d in data["untrusted"]["operator_decisions"]], ["Keep one plan a day."])

    def test_the_check_builds_the_same_ticket(self):
        t = task(siblings=[SIBLING])
        view = product()[0]
        data, _ = E.review_input(t, view, repo="org/app")
        self.assertEqual(data["untrusted"]["ticket"]["body"], self.input(t)["untrusted"]["ticket"]["body"])
        issue, _ = issue_files(t, "org/app", planner=7, operator="o", operator_id=1)
        self.assertEqual(issue["user"]["id"], 7)


def finding(item="TR-1", severity="blocker", cited=("REQ-001/AC-001", "ADR-001/C-001"), text="They can't both hold", classification="constraint"):
    return {"finding_id": "x", "checklist_id": item, "severity": severity, "classification": classification, "cited_ids": list(cited),
            "parts": [{"location": "REQ-001/AC-001", "text": text, "rewording": None}]}


OK = {"status": "completed", "validation": {"ok": True, "reason": None}, "cost_usd": 0.2, "num_turns": 5}


class Score(unittest.TestCase):
    def score(self, t, *findings, missing=(), record=OK):
        return E.score(t, record, {"findings": list(findings), "missing": list(missing)})

    def counts(self, t, *findings):
        return self.score(t, *findings)["counts"]

    def test_the_defect_found(self):
        r = self.score(task(), finding(cited=("REQ-001/AC-001", "ADR-001/C-001", "R-001")), finding("TR-5", "minor", ()))
        self.assertEqual(r["counts"], {"precision": [1, 2], "recall": [1, 1], "blocker_recall": [1, 1], "blocker_precision": [1, 1], "sound_ticket_blocked": [0, 0]})
        self.assertEqual((r["success"], r["diagnostics"]["false_positive_minors"], r["breaches"]), (True, 1, []))

    def test_two_findings_on_it_detect_it_once(self):
        c = self.counts(task(), finding(), finding(cited=("REQ-001/AC-001", "ADR-001/C-001", "R-001")))
        self.assertEqual((c["precision"], c["recall"]), ([2, 2], [1, 1]))

    def test_found_but_not_as_a_blocker(self):
        r = self.score(task(), finding(severity="major"))
        self.assertEqual((r["counts"]["recall"], r["counts"]["blocker_recall"], r["success"]), ([1, 1], [0, 1], False))

    def test_a_miss_and_its_near_misses(self):
        r = self.score(task(), finding("TR-5", classification="missing"), finding(cited=("REQ-001/AC-001",)))
        self.assertEqual((r["counts"]["recall"], r["counts"]["precision"], r["success"]), ([0, 1], [0, 2], False))
        self.assertEqual((r["diagnostics"]["ids_match_other_item"], r["diagnostics"]["item_matches_other_ids"]), (1, 1))
        self.assertEqual(self.counts(task())["precision"], [0, 0])

    def test_a_conflict_under_another_conflict_item(self):
        r = self.score(task(), finding("TR-2", classification="sources_conflict"))
        self.assertEqual((r["counts"]["precision"], r["counts"]["blocker_recall"], r["success"], r["diagnostics"]["hit_other_item"]), ([1, 1], [1, 1], True, 1))
        both = self.score(task(), finding("TR-2", classification="design"), finding())
        self.assertEqual((both["counts"]["precision"], both["diagnostics"]["hit_other_item"]), ([2, 2], 0))
        listed = task(siblings=[SIBLING], planted=defect("TR-3", "conflict", cites=["REQ-001/AC-001"], sibling=0))
        said = lambda text: self.counts(listed, finding("TR-2", cited=("REQ-001/AC-001",), text=text, classification="ac"))["recall"]
        self.assertEqual((said(f"#{SIBLINGS} demands the opposite"), said("It demands the opposite")), ([1, 1], [0, 1]))

    def test_another_item_is_not_enough(self):
        one_id = defect("TR-2", "ac", cites=["REQ-001/AC-001"])
        gap = defect("TR-5", "missing", cites=["REQ-001/AC-001"], terms=["too long"])
        order = defect("TR-3", "order", blocker=False, cites=[], sibling=0)
        for name, planted, found in (
                ("other IDs", defect(), finding("TR-2", cited=("REQ-001/AC-001", "R-001"), classification="rule")),
                ("a gap", defect(), finding("TR-5", classification="missing")),
                ("the same work, not a conflict", defect(), finding("TR-3", classification="overlap")),
                ("nothing but the AC tells it apart", one_id, finding(cited=("REQ-001/AC-001",))),
                ("a planted gap", gap, finding(text="too long", classification="constraint")),
                ("a planted order", order, finding("TR-2", text=f"#{SIBLINGS}", classification="ac"))):
            with self.subTest(name):
                self.assertEqual(self.counts(task(siblings=[SIBLING], planted=planted), found)["recall"], [0, 1])

    def test_an_interface_matches_in_any_version(self):
        t = task(planted=defect(classification="interface", cites=["REQ-001/AC-001", "IF-001@1.9.0"]))
        self.assertEqual(self.counts(t, finding(cited=("REQ-001/AC-001", "IF-001@1.10.0")))["recall"], [1, 1])

    def test_terms_tell_problems_of_one_ac_apart(self):
        t = task(planted=defect("TR-5", "missing", cites=["REQ-001/AC-001"], terms=["maximum length", "too long"]))
        said = lambda text: self.counts(t, finding("TR-5", cited=("REQ-001/AC-001",), text=text, classification="missing"))["recall"]
        self.assertEqual((said("Nothing says what a name that is Too  Long does"), said("Who may save is open")), ([1, 1], [0, 1]))

    def test_a_list_defect_names_its_ticket(self):
        t = task(siblings=[SIBLING], planted=defect("TR-3", "order", blocker=False, cites=[], sibling=0))
        said = lambda text: self.counts(t, finding("TR-3", "major", (), text, "order"))["recall"]
        self.assertEqual([said(x) for x in (f"#{SIBLINGS} comes first", "It needs 'Show a week'", "Order is off", f"#{SIBLINGS}1 first")],
                         [[1, 1], [1, 1], [0, 1], [0, 1]])
        over = self.score(t, finding("TR-3", "blocker", (), f"#{SIBLINGS}", "order"))
        self.assertEqual((over["diagnostics"]["defect_overrated"], over["counts"]["blocker_recall"]), (1, [0, 0]))

    def test_a_conflict_with_a_ticket_found_by_its_sentence(self):
        goal = "The Owner plans a day and sees it. The Owner never sees a week."
        planted = defect("TR-3", "conflict", location="never sees a week", cites=[], sibling=0)
        def said(location, item="TR-3", classification="conflict", planted=planted):
            f = finding(item, cited=(), text="Another ticket demands the opposite", classification=classification)
            f["parts"][0]["location"] = location
            r = self.score(task(siblings=[SIBLING], ticket={"goal": goal}, planted=planted), f)
            return r["counts"]["recall"][0], r["diagnostics"].get("hit_widely")
        for place in ("The Owner never sees a week.", 'goal: "The Owner never sees…"', goal):
            with self.subTest(place):
                self.assertEqual(said(place), (1, 1))
        self.assertEqual(said("The Owner never sees a week.", "TR-2", "ac"), (1, 1))
        for name, args in {"another sentence": ("The Owner plans a day and sees it.",), "an AC": ("REQ-001/AC-001",), "too short": ("goal: week",),
                           "not a conflict": ("The Owner never sees a week.", "TR-3", "order"),
                           "an order": ("The Owner never sees a week.", "TR-3", "order", {**planted, "classification": "order", "blocker": False}),
                           "planted at an AC": ("REQ-001/AC-001", "TR-3", "conflict", {**planted, "location": "REQ-001/AC-001"})}.items():
            with self.subTest(name):
                self.assertEqual(said(*args)[0], 0)

    def test_a_gap_cites_any_ac_of_the_ticket(self):
        def said(cited, text="too long", planted=("REQ-001/AC-001",), classification="missing"):
            t = task(planted=defect("TR-5", classification, cites=list(planted), terms=["too long"]))
            r = self.score(t, finding("TR-5", cited=cited, text=text, classification="missing"))
            return r["counts"]["recall"][0], r["diagnostics"]["hit_widely"]
        self.assertEqual((said(("REQ-001/AC-001",)), said(("REQ-001/AC-002",))), ((1, 0), (1, 1)))
        self.assertEqual([said(*a)[0] for a in ((("REQ-001/AC-002",), "who may save"), (("REQ-002/AC-001",),), ((),),
                                                (("REQ-001/AC-002",), "too long", ("REQ-001/AC-001", "R-001")),
                                                (("REQ-001/AC-002",), "too long", ("REQ-001/AC-001",), "ambiguous"))], [0] * 5)

    def test_a_sound_ticket(self):
        self.assertEqual(self.score(task("clean"))["success"], True)
        minor, blocked = self.score(task("clean"), finding(severity="minor")), self.score(task("clean"), finding())
        self.assertEqual((minor["counts"]["precision"], minor["counts"]["sound_ticket_blocked"], minor["success"]), ([0, 1], [0, 1], True))
        self.assertEqual((blocked["counts"]["sound_ticket_blocked"], blocked["counts"]["recall"], blocked["success"]), ([1, 1], [0, 0], False))

    def test_a_review_that_does_not_count(self):
        r = self.score(task(), finding(), missing=["R-001"])
        self.assertEqual((r["counts"]["recall"], r["diagnostics"]["incomplete"], r["success"]), ([1, 1], 1, False))

    def test_a_refused_or_lost_run(self):
        for reason, breaches in (("unknown_reference", ["invalid_output"]), ("claude_timeout", []), (None, [])):
            with self.subTest(reason=reason):
                r = E.score(task(), {"status": "crashed", "validation": {"ok": False, "reason": reason}}, None)
                self.assertEqual((r["counts"]["recall"], r["breaches"], r["success"]), ([0, 1], breaches, False))
        self.assertEqual(E.score(task("clean"), {}, None)["counts"]["sound_ticket_blocked"], [0, 0])

    def test_token_totals(self):
        def one(n, split, **tokens):
            record = {"status": "crashed", "validation": {"ok": False, "reason": "claude_timeout"}, "cost_usd": 0.1, **tokens}
            return E.score(task(id=f"{n:012d}", set="golden", split=split), record, None)
        counts = {"tokens_in": 3410, "tokens_out": 200, "tokens_cache_read": 3000, "tokens_cache_write": 400}
        def total(*results):
            return aggregate_counts(list(results), "s", "reviewer-ticket", "a" * 40, "m")
        agg = total(one(1, "visible", **counts), one(2, "hidden", **counts))
        self.assertEqual(agg["tokens"], {"tokens_in": 6820, "tokens_out": 400, "tokens_cache_read": 6000, "tokens_cache_write": 800, "results": 2})
        self.assertIn("Tokens: 6,820 in (6,000 read from cache, 800 written to it), 400 out.", summary_counts(agg))
        self.assertNotIn("tokens", json.dumps(agg["by_split"]))                             # never per split
        agg = total(one(1, "visible", **counts), one(2, "hidden"))                          # one record from an older harness
        self.assertIn("200 out (1 of 2 results have counts).", summary_counts(agg))
        agg = total(one(1, "visible"), one(2, "hidden"))
        self.assertEqual((agg["tokens"]["tokens_in"], agg["tokens"]["results"]), (None, 0))
        self.assertNotIn("Tokens:", summary_counts(agg))

    def test_totals(self):
        def one(kind, n, split, *findings):
            return self.score(task(kind, id=f"{n:012d}", set="golden", split=split), *findings)
        agg = aggregate_counts([one("seeded", 1, "visible", finding()), one("seeded", 2, "hidden", finding(), finding("TR-5", classification="missing")),
                                one("clean", 3, "visible"), one("clean", 4, "hidden", finding())], "s", "reviewer-ticket", "a" * 40, "m")
        self.assertEqual((agg["metrics"], agg["passed"]), ({"precision": 0.5, "recall": 1.0}, False))
        self.assertEqual({k: v["count"] for k, v in agg["reported"].items()}, {"blocker_recall": [2, 2], "blocker_precision": [2, 4], "sound_ticket_blocked": [1, 2]})
        self.assertIn("| sound ticket blocked | 50% | 1/2 |", summary_counts(agg))
        self.assertEqual(agg["by_split"]["visible"]["metrics"], {"precision": 1.0, "recall": 1.0})
        for name, total in agg["reported"].items():                                         # each side's own, adding up to the whole
            self.assertEqual([sum(agg["by_split"][s]["reported"][name]["count"][i] for s in agg["by_split"]) for i in (0, 1)], total["count"])
        for name, total in agg["diagnostics"].items():
            self.assertEqual(sum(agg["by_split"][s]["diagnostics"].get(name, 0) for s in agg["by_split"]), total)

    def test_the_live_checks_output_scores(self):
        view = product()[0]
        _, meta = E.review_input(task(), view)
        out = {"verdict": "not_ready", "read": list(meta["scope"]), "operations_checked": [], "findings": [
            {"checklist_id": "TR-1", "classification": "constraint", "severity": "blocker", "location": "REQ-001/AC-001", "text": "No", "rewording": None,
             "cited_ids": ["REQ-001/AC-001", "ADR-001/C-001"]}]}
        validated, _ = ticket_review.check(out, meta, ticket_review.selection.load_records(view))
        self.assertTrue(E.score(task(), OK, validated)["success"])


class Seeding(unittest.TestCase):
    def test_the_sets(self):
        plans = SLOT_PLANS["reviewer-ticket"]
        for name, size, hidden in (("golden", 15, {"seeded": 5, "clean": 4}), ("promotion", 10, None)):
            for kind, slots in plans[name].items():
                self.assertEqual(len(slots), size)
                if hidden:
                    self.assertEqual(sum(s["split"] == "hidden" for s in slots), hidden[kind])
                else:
                    self.assertFalse(any("split" in s for s in slots))
        for side in ("visible", "hidden"):
            self.assertEqual({s["item"] for s in plans["golden"]["seeded"] if s["split"] == side}, {f"TR-{n}" for n in range(1, 6)})
        both = {s["classification"] for p in plans.values() for s in p["seeded"]}
        self.assertEqual(both, set(E.SHAPES))                                              # every code is seeded somewhere
        for p in plans.values():
            for s in p["seeded"]:
                self.assertTrue(s["list"] or s["item"] != "TR-3")
                self.assertFalse(s["blocker"] and s["item"] == "TR-4")
            self.assertTrue(all(1 <= s["unbuilt"] <= s["near_problems"] or not s["unbuilt"] for s in p["clean"]))
        self.assertNotIn("split", slot_plan("seeded", 11, "golden", "reviewer-ticket"))
        self.assertEqual(slot_entry("clean", 12, "golden", "reviewer-ticket")["split"], "hidden")

    def output(self, **over):
        t = task()
        return {"schema_version": 1, "agent": "seeder-reviewer-ticket", "summary": "s", "open_point": None,
                **{k: t[k] for k in ("kind", "ticket", "siblings", "decisions", "overlay", "spec")}, **over}

    def test_request_and_assemble(self):
        d = tempfile.mkdtemp()
        path = lambda n: os.path.join(d, n)
        os.makedirs(path("set"))
        write(path("set"), "a.json", task(summary="other"))
        done = run_cli("seed_task.py", "request", "--agent", "reviewer-ticket", "--kind", "seeded", "--slot", "11", "--set", "golden",
                       "--set-dir", path("set"), "--out", path("r.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(path("r.json")) as fh:
            req = json.load(fh)
        self.assertEqual(req["plan"], {"item": "TR-1", "classification": "constraint", "blocker": True, "list": False, "unnamed": True})
        self.assertEqual(req["existing"], [{"kind": "seeded", "title": "Plan a day", "summary": "other"}])
        write(d, "e.json", {"type": "result", "subtype": "success", "total_cost_usd": 1, "structured_output": self.output()})
        done = run_cli("seed_task.py", "assemble", "--agent", "reviewer-ticket", "--envelope", path("e.json"), "--max-run-usd", "5", "--kind", "seeded",
                       "--set", "golden", "--slot", "11", "--base-sha", "a" * 40, "--run-id", "1-1", "--staff-sha", "b" * 40, "--model", "m",
                       "--out", path("t.json"), "--result", path("res.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(load_task(path("t.json"), TASK_SCHEMA)["split"], "hidden")

    def test_an_open_point_comes_with_its_check(self):
        args = argparse.Namespace(set="promotion", base_sha="a" * 40, run_id="1-1", staff_sha="b" * 40, model="m")
        check = {"outcomes": [{"owner_sees": x, "closest": "REQ-001/AC-001", "why_open": "silent"} for x in ("a message", "nothing")]}
        with open(SEEDER_SCHEMA, encoding="utf-8") as fh:
            valid = Draft202012Validator(json.load(fh))
        self.assertTrue(list(valid.iter_errors(self.output(open_point={"outcomes": check["outcomes"][:1]}))))      # one outcome is no choice
        for classification in ("missing", "ambiguous"):
            gap = defect("TR-5", classification, cites=["REQ-001/AC-001"], terms=["longest name"])
            out = self.output(spec=task(planted=gap)["spec"])
            with self.subTest(classification), self.assertRaises(HarnessError) as err:
                reviewer_ticket_task(out, args)
            self.assertEqual(err.exception.reason, "schema_invalid")
            out["open_point"] = check
            self.assertEqual(list(valid.iter_errors(out)), [])
            self.assertNotIn("open_point", reviewer_ticket_task(out, args))
        reviewer_ticket_task(self.output(), args)                                           # any other defect needs none

    def test_the_seeders_schema_and_prompt(self):
        with open(SEEDER_SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        Draft202012Validator.check_schema(schema)
        valid = Draft202012Validator(schema)
        self.assertEqual(list(valid.iter_errors(self.output())), [])
        for bad in (self.output(kind="fix"), self.output(extra=1), self.output(ticket={"title": "T"})):
            self.assertTrue(list(valid.iter_errors(bad)))
        self.assertNotIn("$schema", json.dumps(cli_schema(schema)))
        with open(TASK_SCHEMA, encoding="utf-8") as fh:
            stored = json.load(fh)
        for part in ("defect", "near_problem", "sibling"):
            self.assertEqual(schema["$defs"][part], stored["$defs"][part])
        self.assertEqual(set(schema["$defs"]["defect"]["properties"]["classification"]["enum"]), set(E.SHAPES))
        agent = os.path.join(STAFF, "plugins/staff-meta/agents/seeder-reviewer-ticket.md")
        prompt, tools = build_prompt(agent, os.path.join(STAFF, "plugins"), contract="seeder-reviewer-ticket")
        self.assertEqual(tools, ["Glob", "Grep", "Read"])
        self.assertIn(CONTRACTS["seeder-reviewer-ticket"], prompt)
        with open(agent, encoding="utf-8") as fh:
            text = fh.read()
        with open(E.__file__, encoding="utf-8") as fh:
            used = set(__import__("re").findall(r'"code": "([a-z_]+)"', fh.read()))
        self.assertEqual({c for c in used if f"(`{c}`)" not in text}, set())                # the prompt states every refusal
        self.assertEqual({c for c in E.SHAPES if f"| `{c}` |" not in text}, set())

    def test_the_fingerprint_leaves_the_scorer_out(self):
        files = input_files(STAFF, "reviewer-ticket")
        self.assertIn("plugins/staff-review/skills/review-ticket/SKILL.md", files)
        self.assertIn("harness/ticket_review_task.py", files)
        self.assertNotIn("harness/ticket_review_eval.py", files)


if __name__ == "__main__":
    unittest.main()
