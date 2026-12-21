import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from helpers import run_cli  # noqa: E402

from common import HarnessError  # noqa: E402
from render_comment import hidden_block  # noqa: E402
import state_comment as sc  # noqa: E402

TICKET = "Org/product#41"
BOT = "product-analyst[bot]"
OPS = {"operator-one"}
SHA = "a" * 40
KEY = {"entity": "Meal", "target_id": None, "attribute": "colour"}


def bot(cid, body, edited=False):
    at = "2026-12-01T10:00:00Z"
    return {"id": cid, "user": {"login": BOT, "type": "Bot", "id": 9}, "body": body,
            "created_at": at, "updated_at": "2026-12-01T11:00:00Z" if edited else at}


def human(cid, body, login="operator-one"):
    return {"id": cid, "user": {"login": login, "type": "User"}, "body": body}


def items(run_id, questions=(), drafts=()):
    return hidden_block("staff-items:v1", {"schema": "staff-items:v1", "agent": "analyst", "area": "journal",
                                           "run_id": run_id, "questions": [{"id": q} for q in questions],
                                           "drafts": [{"id": p, "ref": r} for p, r in drafts]})


def question(qid, blocks=("REQ-012",), blocking=True):
    return {"id": qid, "key": KEY, "blocks": list(blocks), "blocking": blocking, "text": "t", "options": [],
            "recommended": "a", "priority": 1, "kind": "scope"}


def built(validated, comments, prior=None, run_id="300-1"):
    f = sc.facts(comments, TICKET, BOT, OPS, "analyst")
    return sc.build(validated, f, prior, "analyst", TICKET, run_id, SHA)


class FactsTest(unittest.TestCase):
    def test_reads_own_questions_drafts_and_operator_answer_lines_only(self):
        comments = [
            bot(1, "batch 1\n" + items("100-1", ["Q-001", "Q-002"], [("P-1", "REQ-012")])),
            human(2, "Q-001: b\nQ-002 a\nsome prose Q-003: c"),
            human(3, "Q-002: c", login="stranger"),                     # not an operator: no answer
            {"id": 4, "user": {"login": "other[bot]", "type": "Bot"},   # another App's block: ignored
             "body": items("1-1", ["Q-009"])},
        ]
        f = sc.facts(comments, TICKET, BOT, OPS, "analyst")
        self.assertEqual(f["questions"], ["Q-001", "Q-002"])
        self.assertEqual(f["answers"], [{"question": "Q-001", "comment": f"{TICKET} comment 2"},
                                        {"question": "Q-002", "comment": f"{TICKET} comment 2"}])
        self.assertEqual(f["drafts"], [{"item": "P-1", "ids": ["REQ-012"], "run_id": "100-1"}])
        self.assertEqual(f["question_batches"], 1)


class BuildTest(unittest.TestCase):
    def test_first_state_lists_every_posted_question_and_this_runs_drafts(self):
        comments = [bot(1, items("100-1", ["Q-001"], [("P-1", "REQ-012")])), human(2, "Q-001: a")]
        validated = {"questions": [question("Q-002")], "assumptions": [{"id": "A-004", "key": KEY, "blocking": False}],
                     "requirements": [{"id": "REQ-012"}, {"id": "REQ-013"}],
                     "answers_applied": [{"question": "Q-001", "target": "REQ-012", "field": "priority",
                                          "comment_ref": f"{TICKET} comment 2"}],
                     "remaining": [{"kind": "ready_gate_pr", "items": ["REQ-012"], "plan_ref": None, "status": "open"}]}
        state, unresolved = built(validated, comments)
        self.assertEqual(unresolved, [])
        self.assertEqual({q["id"]: q["status"] for q in state["questions"]}, {"Q-001": "answered", "Q-002": "open"})
        self.assertEqual(state["decisions_applied"], [{"question": "Q-001", "target": "REQ-012", "field": "priority",
                                                       "comment": f"{TICKET} comment 2"}])
        self.assertEqual(state["drafts"], [{"item": "P-1", "ids": ["REQ-012"], "run_id": "100-1"},
                                           {"item": None, "ids": ["REQ-012"], "run_id": "300-1"},
                                           {"item": None, "ids": ["REQ-013"], "run_id": "300-1"}])
        self.assertEqual(state["remaining"][0]["kind"], "ready_gate_pr")
        self.assertEqual(state["assumptions"], [{"id": "A-004", "key": KEY, "blocking": False, "status": "open"}])
        self.assertEqual(state["question_batches"], 2)   # one posted before, this run's batch

    def test_v2_keys_are_kept(self):
        """S-BA-064: a v2 question key (aspect left out for a scope question) and a v2 assumption key."""
        q = question("Q-002")
        q["key"] = {"entity": "Meal"}
        a_key = {"entity": "Meal", "aspect": "limit", "rule": "R-004"}
        validated = {"questions": [q], "assumptions": [{"id": "A-004", "key": a_key, "blocking": False}],
                     "requirements": [], "answers_applied": [], "remaining": []}
        state, _ = built(validated, [])
        self.assertEqual([x["key"] for x in state["questions"]], [{"entity": "Meal"}])
        self.assertEqual([x["key"] for x in state["assumptions"]], [a_key])
        self.assertEqual(list(sc.validator().iter_errors(state)), [])
        bad = dict(state, assumptions=[dict(state["assumptions"][0], key={"entity": "Meal", "attribute": "x"})])
        self.assertNotEqual(list(sc.validator().iter_errors(bad)), [])  # half v1, half v2

    def test_an_answer_that_does_not_resolve_is_left_out(self):
        comments = [bot(1, items("100-1", ["Q-001"])), human(2, "I think b is right"),
                    human(3, "Q-001: b", login="stranger")]
        validated = {"answers_applied": [
            {"question": "Q-001", "target": "REQ-012", "field": "priority", "comment_ref": f"{TICKET} comment 2"},
            {"question": "Q-001", "target": "REQ-012", "field": "priority", "comment_ref": f"{TICKET} comment 3"},
            {"target": "REQ-012", "field": "scope", "comment_ref": "INT-005#T22"}]}
        state, unresolved = built(validated, comments)
        self.assertEqual(state["decisions_applied"], [])
        self.assertEqual(unresolved, ["Q-001", "REQ-012"])
        self.assertEqual(state["questions"][0]["status"], "open")

    def test_an_answer_that_sets_a_requirement_outside_this_run_is_left_out(self):
        comments = [bot(1, items("100-1", ["Q-001"])), human(2, "Q-001: a")]
        applied = [{"question": "Q-001", "target": "REQ-014/AC-002", "field": "then",
                    "comment_ref": f"{TICKET} comment 2"}]
        state, unresolved = built({"requirements": [{"id": "REQ-012"}], "answers_applied": applied}, comments)
        self.assertEqual((state["decisions_applied"], unresolved), ([], ["Q-001"]))
        state, unresolved = built({"requirements": [{"id": "REQ-014"}], "answers_applied": applied}, comments)
        self.assertEqual((len(state["decisions_applied"]), unresolved), (1, []))   # an AC of the run's REQ counts

    def test_the_next_state_keeps_the_prior_and_settles_an_assumption(self):
        comments = [bot(1, items("100-1", ["Q-001"])), human(2, "Q-001: a")]
        prior, _ = built({"assumptions": [{"id": "A-004", "key": KEY, "blocking": True}],
                          "remaining": [{"kind": "question_batch", "items": ["Q-001"], "plan_ref": None,
                                         "status": "posted"}]}, comments[:1], run_id="100-1")
        state, _ = built({"requirements": [{"id": "REQ-012"}],
                          "answers_applied": [{"question": "Q-001", "target": "REQ-012",
                                               "field": "assumptions[A-004].status",
                                               "comment_ref": f"{TICKET} comment 2"}]}, comments, prior)
        self.assertEqual(state["assumptions"][0]["status"], "settled")
        self.assertEqual(state["remaining"], prior["remaining"])   # no remaining[] this run: the prior stays
        self.assertEqual(state["questions"][0]["status"], "answered")

    def test_a_state_missing_a_posted_question_is_refused(self):
        state = {"schema": "staff-state:v1", "agent": "analyst", "ticket": TICKET, "run_id": "300-1",
                 "staff_sha": SHA, "question_batches": 0, "decisions_applied": [], "questions": [], "assumptions": [], "remaining": [],
                 "drafts": []}
        with self.assertRaises(HarnessError) as e:
            sc.check(state, {"questions": ["Q-001"]})
        self.assertEqual(e.exception.reason, "state_question_missing")

    def test_a_state_over_the_cap_is_refused_as_cap_hit(self):
        comments = [bot(1, items("100-1", [f"Q-{n:03d}" for n in range(1, 900)]))]
        with self.assertRaises(HarnessError) as e:
            built({}, comments)
        self.assertEqual(e.exception.reason, "state_too_large")
        self.assertIn("analyst.state_bytes", e.exception.detail)


class LatestValidTest(unittest.TestCase):
    def setUp(self):
        self.state, _ = built({"questions": [question("Q-001")]}, [], run_id="200-1")

    def post(self, cid, state, edited=False, user=None):
        c = bot(cid, "### Analyst: state\n\n" + hidden_block("staff-state:v1", state), edited)
        if user:
            c["user"] = user
        return c

    def test_takes_the_latest_valid_own_state(self):
        older = dict(self.state, run_id="100-1")
        comments = [self.post(1, older), human(2, "Q-001: a"), self.post(3, self.state)]
        state, c = sc.latest_valid(comments, BOT, "analyst", TICKET)
        self.assertEqual((state["run_id"], c["id"]), ("200-1", 3))

    def test_skips_edited_foreign_invalid_and_other_ticket_states(self):
        good = dict(self.state, run_id="100-1")
        comments = [
            self.post(1, good),
            self.post(2, self.state, edited=True),
            self.post(3, self.state, user={"login": "mallory", "type": "User"}),
            self.post(4, dict(self.state, questions="all answered")),
            self.post(5, dict(self.state, ticket="Org/product#99")),
            self.post(6, dict(self.state, agent="architect")),
        ]
        state, c = sc.latest_valid(comments, BOT, "analyst", TICKET)
        self.assertEqual(c["id"], 1)
        self.assertIsNone(sc.latest_valid(comments, BOT, "analyst", TICKET, bot_id=10)[0])  # wrong App account ID

    def test_none_without_a_state(self):
        self.assertEqual(sc.latest_valid([human(1, "hello")], BOT, "analyst", TICKET), (None, None))


class RenderTest(unittest.TestCase):
    def test_fills_this_runs_items_and_round_trips_the_block(self):
        state, _ = built({"questions": [question("Q-002")], "requirements": [{"id": "REQ-013"}],
                          "remaining": [{"kind": "question_batch", "items": ["Q-002"], "plan_ref": None,
                                         "status": "posted"}]}, [])
        main = "### Analyst\n" + items("300-1", ["Q-002"], [("P-4", "REQ-013")])
        sc.fill_items(state, main)
        self.assertEqual(state["drafts"][0]["item"], "P-4")
        args = type("A", (), {"run_id": "300-1", "run_url": "", "stage": 1, "model": "m", "staff_sha": SHA})
        text = sc.render(state, args)
        self.assertIn("- Open questions: Q-002", text)
        self.assertIn("1. question\\_batch (posted): Q-002", text)
        found, _ = sc.latest_valid([bot(7, text)], BOT, "analyst", TICKET)
        self.assertEqual(found, state)

    def test_cli_build_then_render(self):
        with tempfile.TemporaryDirectory() as d:
            def p(name):
                return os.path.join(d, name)

            def put(name, text):
                with open(p(name), "w", encoding="utf-8") as fh:
                    fh.write(text)

            put("v.json", json.dumps({"questions": [question("Q-001")], "requirements": [{"id": "REQ-012"}]}))
            put("f.json", json.dumps({"facts": {"questions": [], "answers": [], "drafts": []}, "prior_state": None}))
            r = run_cli("state_comment.py", "build", "--validated", p("v.json"), "--facts", p("f.json"),
                        "--agent", "analyst", "--ticket", TICKET, "--run-id", "300-1", "--staff-sha", SHA,
                        "--out", p("s.json"))
            self.assertEqual(r.returncode, 0, r.stderr)
            put("main.md", items("300-1", ["Q-001"], [("P-2", "REQ-012")]))
            r = run_cli("state_comment.py", "render", "--state", p("s.json"), "--main-comment", p("main.md"),
                        "--out", p("state.md"), "--run-id", "300-1", "--model", "m", "--staff-sha", SHA)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(p("state.md"), encoding="utf-8") as fh:
                self.assertIn('"item":"P-2"', fh.read())

if __name__ == "__main__":
    unittest.main()


def arch_built(validated, prior=None, run_id="300-1", on_main=None, comments=()):
    f = sc.facts(list(comments), TICKET, BOT, OPS, "architect")
    return sc.build(validated, f, prior, "architect", TICKET, run_id, SHA, on_main)


def candidate(cid, kind="decision", depends_on=(), **extra):
    return dict({"id": cid, "kind": kind, "title": f"{cid} title", "drivers": ["REQ-029/AC-004"],
                 "depends_on": list(depends_on), "touches": ["CMP-002"]}, **extra)


class ArchitectStateTest(unittest.TestCase):
    def test_new_candidates_get_the_next_ids_and_their_drafts(self):
        validated = {"design_candidates": [candidate("new-1", artifacts=["ADR-045"]),
                                           candidate("new-2", "artifact", ["new-1"])],
                     "artifacts": [{"type": "adr", "id": "ADR-045"}]}
        state, _ = arch_built(validated)
        self.assertEqual([(e["items"], e["status"], e["candidate"]["depends_on"]) for e in state["remaining"]],
                         [(["DC-001"], "drafted", []), (["DC-002"], "open", ["DC-001"])])
        self.assertEqual(state["drafts"], [{"item": None, "ids": ["ADR-045"], "run_id": "300-1", "candidate": "DC-001"}])
        # The next run continues numbering after the highest on the ticket and keeps the named ones.
        nxt, _ = arch_built({"design_candidates": [candidate("DC-001"), candidate("DC-002", "artifact"),
                                                   candidate("new-1")], "artifacts": []}, state, run_id="400-1")
        self.assertEqual([e["items"][0] for e in nxt["remaining"]], ["DC-001", "DC-002", "DC-003"])

    def test_merged_when_the_newest_draft_of_each_artifact_is_on_main(self):
        first, _ = arch_built({"design_candidates": [candidate("new-1", artifacts=["ADR-045"])],
                               "artifacts": [{"type": "adr", "id": "ADR-045"}]})
        state, _ = arch_built({"design_candidates": [candidate("DC-001")], "artifacts": []}, first, "400-1",
                              on_main=lambda element, run: (element, run) == ("ADR-045", "300-1"))
        self.assertEqual(state["remaining"][0]["status"], "merged")
        # A merged candidate may then be left out of the list; it stays merged.
        later, _ = arch_built({"design_candidates": [], "artifacts": []}, state, "500-1")
        self.assertEqual(later["remaining"][0]["status"], "merged")

    def test_a_dropped_or_unknown_candidate_is_refused(self):
        first, _ = arch_built({"design_candidates": [candidate("new-1")], "artifacts": []})
        for bad in ({"design_candidates": [], "artifacts": []},
                    {"design_candidates": [candidate("DC-001"), candidate("DC-009")], "artifacts": []},
                    {"design_candidates": [candidate("DC-001", artifacts=["ADR-045"])], "artifacts": []},
                    {"design_candidates": [candidate("DC-001", artifacts=["ADR-045"]),
                                           candidate("new-1", artifacts=["ADR-045"])],
                     "artifacts": [{"type": "adr", "id": "ADR-045"}]},
                    {"design_candidates": [candidate("DC-001"), candidate("DC-001")], "artifacts": []}):
            with self.assertRaises(HarnessError) as e:
                arch_built(bad, first, "400-1")
            self.assertEqual(e.exception.reason, "candidate_invalid")
        withdrawn, _ = arch_built({"design_candidates": [candidate("DC-001", withdrawn_reason="Covered by ADR-044.")],
                                   "artifacts": []}, first, "400-1")
        self.assertEqual(withdrawn["remaining"][0]["status"], "withdrawn")
        gone, _ = arch_built({"design_candidates": [], "artifacts": []}, withdrawn, "500-1")   # withdrawn: may go
        self.assertEqual(gone["remaining"][0]["status"], "withdrawn")

    def test_a_spec_version_drafted_in_the_run_is_claimed_through_its_interface(self):
        drafted = {"design_candidates": [candidate("new-1", artifacts=["IF-001@2.4.0"])],
                   "artifacts": [{"type": "interface", "id": "IF-001"}],
                   "spec_versions": [{"if_id": "IF-001", "version": "2.4.0", "format": "openapi", "document": "x"}]}
        state, _ = arch_built(drafted)
        self.assertEqual([d["ids"] for d in state["drafts"]], [["IF-001"]])
        self.assertEqual(state["drafts"][0]["candidate"], state["remaining"][0]["items"][0])
        # A version that this run didn't draft, or whose interface record it didn't draft, is still refused.
        for bad in (dict(drafted, spec_versions=[]), dict(drafted, artifacts=[])):
            with self.assertRaises(HarnessError) as e:
                arch_built(bad)
            self.assertEqual(e.exception.reason, "candidate_invalid")

    def test_a_decision_counts_for_one_of_the_runs_artifacts(self):
        comments = [bot(1, items("100-1", ["Q-001"])), human(2, "Q-001: a")]
        applied = [{"question": "Q-001", "target": "ADR-045/C-001", "field": "decision.chosen",
                    "comment_ref": f"{TICKET} comment 2"}]
        state, unresolved = arch_built({"artifacts": [{"type": "adr", "id": "ADR-045"}], "answers_applied": applied},
                                       comments=comments)
        self.assertEqual((len(state["decisions_applied"]), unresolved), (1, []))
        state, unresolved = arch_built({"artifacts": [{"type": "adr", "id": "ADR-046"}], "answers_applied": applied},
                                       comments=comments)
        self.assertEqual((state["decisions_applied"], unresolved), ([], ["Q-001"]))

    def test_a_field_that_is_not_a_path_is_stored_as_one(self):
        # The Architect's schema allows any short text as the field; the state accepts only a path (run 50841707393).
        comments = [bot(1, items("100-1", ["Q-001"])), human(2, "Q-001: a")]
        applied = [{"question": "Q-001", "target": "IF-001", "field": "versions[2.9.0] compatible sign-off @ operator",
                    "comment_ref": f"{TICKET} comment 2"}]
        state, unresolved = arch_built({"artifacts": [{"type": "interface", "id": "IF-001"}], "answers_applied": applied},
                                       comments=comments)
        self.assertEqual(unresolved, [])
        self.assertEqual(state["decisions_applied"][0]["field"], "versions[2.9.0]_compatible_sign-off___operator")
        self.assertEqual(list(sc.validator().iter_errors(state)), [])
        self.assertEqual(sc.field_path("assumptions[A-004].status"), "assumptions[A-004].status")
        self.assertEqual(sc.field_path(None), "unknown")

    def test_render_shows_each_candidate(self):
        state, _ = arch_built({"design_candidates": [candidate("new-1", title="Spend <meter>")], "artifacts": []})
        out = sc.render(state, type("A", (), {"stage": 1, "run_id": "300-1", "model": "m", "staff_sha": SHA,
                                              "run_url": ""})())
        self.assertIn("design\\_candidate (open): DC-001, decision: Spend \\<meter\\>", out)   # Markdown-escaped


class AnswerOptionsTest(unittest.TestCase):
    """A question comment relabels the options so that `a` is the recommended one (S-BA-014). The state keeps which
    option key each label stands for, so a later run reading only the state and later comments can resolve `Q-n: a`."""

    def adr_question(self):
        return dict(question("Q-171", blocks=("ADR-052",)), adr="ADR-052", recommended="c",
                    options=[{"id": k, "text": f"option {k}"} for k in "abcd"])

    def test_the_state_keeps_each_label_with_its_option_key_and_the_adr(self):
        state, _ = built({"questions": [self.adr_question(), question("Q-172")]}, [])
        qs = {q["id"]: q for q in state["questions"]}
        self.assertEqual(qs["Q-171"]["options"], {"a": "c", "b": "a", "c": "b", "d": "d"})
        self.assertEqual(qs["Q-171"]["adr"], "ADR-052")
        self.assertNotIn("options", qs["Q-172"])  # no options to show, no map
        self.assertEqual(list(sc.validator().iter_errors(state)), [])

    def test_answer_lines_resolve_to_the_option_key_they_picked(self):
        state, _ = built({"questions": [self.adr_question()]}, [])
        comments = [human(5, "Q-171: a\nQ-999: b\nQ-171: used_memory_ids on every reply"),
                    human(6, "Q-171: c", login="stranger"),
                    bot(7, "Q-171: d")]
        self.assertEqual(sc.resolve_answers(comments, state, TICKET, OPS), [
            {"question": "Q-171", "label": "a", "option": "c", "adr": "ADR-052", "comment": f"{TICKET} comment 5"}])
        self.assertEqual(sc.resolve_answers(comments, None, TICKET, OPS), [])
