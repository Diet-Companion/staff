import json
import os
import tempfile
import unittest

from helpers import fixture, load, run_cli

import state_comment
from build_input import build, state_view
from render_comment import hidden_block

OPERATORS = {"test-operator", "second-op"}
BOT = "example-analyst[bot]"
TICKET = "example/shop#7"
SHA = "b" * 40


def bot(cid, body):
    return {"id": cid, "user": {"login": BOT, "type": "Bot", "id": 77}, "body": body,
            "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}


def human(cid, body, login="test-operator"):
    return {"id": cid, "user": {"login": login, "type": "User"}, "body": body}


def items(run_id, questions):
    return hidden_block("staff-items:v1", {"schema": "staff-items:v1", "agent": "analyst", "run_id": run_id,
                                           "questions": [{"id": q} for q in questions]})


def state_post(cid, run_id, questions):
    f = {"questions": questions, "answers": [], "drafts": [], "question_batches": 1}
    state, _ = state_comment.build({}, f, None, "analyst", TICKET, run_id, SHA)
    return bot(cid, "### Analyst: state\n\n" + hidden_block("staff-state:v1", state))


def thread():
    return [
        bot(1, "batch 1 with long drafts " + "x" * 5000 + items("100-1", ["Q-001", "Q-002"])),
        human(2, "Q-001: a"),
        state_post(3, "100-1", ["Q-001", "Q-002"]),
        human(4, "Q-002: b"),
        human(5, "/analyst"),
    ]


class StateInputTest(unittest.TestCase):
    def view_and_build(self, comments):
        event = load("event-comment.json")
        facts, state, obj = state_view(event, comments, OPERATORS, BOT, "analyst")
        data = build(event, comments, OPERATORS, ["orders"], BOT, "200-1", "k.md", True, "analyst",
                     True, state, obj)
        return facts, data

    def test_reads_the_state_and_the_comments_after_it_only(self):
        facts, data = self.view_and_build(thread())
        self.assertEqual(data["run"]["thread"], "state")
        self.assertEqual(data["untrusted"]["state"]["ref"], f"{TICKET} comment 3")
        self.assertEqual(data["untrusted"]["state"]["block"]["run_id"], "100-1")
        self.assertEqual([c["ref"] for c in data["untrusted"]["comments"]], [f"{TICKET} comment 4"])
        # the facts still cover the whole thread: both questions and both answers
        self.assertEqual(facts["questions"], ["Q-001", "Q-002"])
        self.assertEqual([a["question"] for a in facts["answers"]], ["Q-001", "Q-002"])

    def test_without_a_valid_state_the_whole_thread_is_read(self):
        comments = [c for c in thread() if c["id"] != 3]
        _, data = self.view_and_build(comments)
        self.assertEqual(data["run"]["thread"], "whole")
        self.assertNotIn("state", data["untrusted"])
        self.assertEqual(len(data["untrusted"]["comments"]), 3)

    def test_an_edited_state_falls_back_to_the_whole_thread(self):
        comments = thread()
        comments[2]["updated_at"] = "2026-12-02T09:00:00Z"
        _, data = self.view_and_build(comments)
        self.assertEqual(data["run"]["thread"], "whole")

    def test_without_state_mode_the_input_is_unchanged(self):
        event = load("event-comment.json")
        data = build(event, thread(), OPERATORS, ["orders"], BOT, "200-1", "k.md", True, "analyst")
        self.assertNotIn("thread", data["run"])
        self.assertNotIn("state", data["untrusted"])

    def test_cli_writes_the_facts_file_and_a_smaller_input(self):
        d = tempfile.mkdtemp()
        comments = os.path.join(d, "comments.json")
        with open(comments, "w", encoding="utf-8") as fh:
            json.dump(thread(), fh)

        def cli(*extra):
            out = os.path.join(d, f"input{len(extra)}.json")
            proc = run_cli("build_input.py", "--event", fixture("event-comment.json"),
                           "--operators", fixture("operators.yml"), "--areas", fixture("areas.yml"),
                           "--bot-login", BOT, "--run-id", "200-1", "--out", out, "--comments-file", comments, *extra)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return os.path.getsize(out)

        facts = os.path.join(d, "facts.json")
        whole = cli()
        trimmed = cli("--state", "--facts-out", facts)
        self.assertLess(trimmed, whole - 4000)
        with open(facts, encoding="utf-8") as fh:
            given = json.load(fh)
        self.assertEqual(given["state_ref"], f"{TICKET} comment 3")
        self.assertEqual(given["prior_state"]["run_id"], "100-1")
        self.assertEqual(given["facts"]["questions"], ["Q-001", "Q-002"])

    def test_cli_writes_the_whole_thread_fallback_beside_a_state_input(self):
        d = tempfile.mkdtemp()
        comments = os.path.join(d, "comments.json")
        with open(comments, "w", encoding="utf-8") as fh:
            json.dump(thread(), fh)
        out, whole = os.path.join(d, "input.json"), os.path.join(d, "whole.json")
        proc = run_cli("build_input.py", "--event", fixture("event-comment.json"),
                       "--operators", fixture("operators.yml"), "--areas", fixture("areas.yml"),
                       "--bot-login", BOT, "--run-id", "200-1", "--out", out, "--comments-file", comments,
                       "--state", "--whole-out", whole)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(whole, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["run"]["thread"], "whole")
        self.assertEqual(data["run"]["thread_fallback"], "artifact_missing")
        self.assertEqual(len(data["untrusted"]["comments"]), 4)

    def test_cli_refuses_state_mode_for_an_agent_that_keeps_none(self):
        out = os.path.join(tempfile.mkdtemp(), "input.json")
        proc = run_cli("build_input.py", "--event", fixture("event-comment.json"),
                       "--operators", fixture("operators.yml"), "--areas", fixture("areas.yml"),
                       "--bot-login", BOT, "--run-id", "1-1", "--out", out,
                       "--comments-file", fixture("comments.json"), "--agent", "developer", "--state")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("input_invalid", proc.stderr)


if __name__ == "__main__":
    unittest.main()


class ArchitectAnswersTest(unittest.TestCase):
    """The Architect gets each bare answer line after the state resolved to the option key it picked."""

    def test_answers_are_resolved_for_the_architect_only(self):
        state = {"questions": [{"id": "Q-171", "blocks": ["ADR-052"], "blocking": True, "status": "open",
                                "adr": "ADR-052", "options": {"a": "c", "b": "a", "c": "b", "d": "d"}}]}
        obj = bot(3, "### Architect: state")
        comments = [obj, human(4, "Q-171: a"), human(5, "/architect")]
        event = load("event-comment.json")
        data = build(event, comments, OPERATORS, ["orders"], BOT, "200-1", "k.md", True, "architect", True, state, obj)
        self.assertEqual(data["answers"]["lines"], [{"question": "Q-171", "label": "a", "option": "c", "adr": "ADR-052",
                                                     "comment": f"{TICKET} comment 4"}])
        self.assertIn("not an option key", data["answers"]["note"])
        data = build(event, comments, OPERATORS, ["orders"], BOT, "200-1", "k.md", True, "analyst", True, state, obj)
        self.assertNotIn("answers", data)
        no_lines = [obj, human(4, "Q-171: option c, please")]
        data = build(event, no_lines, OPERATORS, ["orders"], BOT, "200-1", "k.md", True, "architect", True, state, obj)
        self.assertNotIn("answers", data)
