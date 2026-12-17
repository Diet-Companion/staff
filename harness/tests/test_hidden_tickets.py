"""The check of the Developer's hidden eval tickets (hidden_tickets.py)."""
import json
import os
import tempfile
import unittest

from helpers import run_cli
from test_eval import task, write

import hidden_tickets as H
from common import HarnessError

IDS = ("aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc")


def golden(kind, task_id, split="hidden"):
    return task(kind, "0" * 40, id=task_id, set="golden", split=split)


def set_dir(*tasks):
    d = tempfile.mkdtemp()
    for t in tasks:
        write(d, f"{t['id']}.json", t)
    return d


def files(stops, findings, missing=()):
    """(reviews, results): each task's finding severities, None for no review, and whether the Developer stopped."""
    reviews, results = tempfile.mkdtemp(), tempfile.mkdtemp()
    for i, stop, found in zip(IDS, stops, findings):
        os.makedirs(os.path.join(results, f"result-{i}-1"))
        write(os.path.join(results, f"result-{i}-1"), f"{i}-1.json", {"task_id": i, "stopped": stop})
        if found is not None:
            os.makedirs(os.path.join(reviews, i))
            write(os.path.join(reviews, i), "validated.json",
                  {"findings": [{"severity": s} for s in found], "missing": ["R-001"] if i in missing else []})
    return reviews, results


def answers(*args, **kw):
    found = H.answer(IDS, *files(*args, **kw))
    return found["stopped_ticket_has_blocker"], found["any_ticket_has_blocker"]


class AnswerTest(unittest.TestCase):
    def test_the_two_answers(self):
        self.assertEqual(answers((False, True, False), (["major"], ["blocker", "minor"], [])), ("yes", "yes"))
        self.assertEqual(answers((False, True, False), (["blocker"], ["major"], [])), ("no", "yes"))
        self.assertEqual(answers((False, True, False), ([], [], [])), ("no", "no"))
        self.assertEqual(answers((False, False, False), ([], [], [])), ("none", "no"))

    def test_a_missing_or_incomplete_review_is_never_a_no(self):
        self.assertEqual(answers((False, True, False), ([], None, [])), ("unknown", "unknown"))
        self.assertEqual(answers((False, True, False), ([], [], []), missing=(IDS[1],)), ("unknown", "unknown"))
        self.assertEqual(answers((False, True, False), (None, [], [])), ("no", "unknown"))
        self.assertEqual(answers((True, True, False), (None, ["blocker"], [])), ("yes", "yes"))

    def test_the_run_must_cover_the_same_tasks(self):
        reviews, results = files((True,), ([],))
        with self.assertRaises(HarnessError):
            H.answer(IDS, reviews, results)

    def test_a_task_stopped_on_in_one_of_two_runs_counts(self):
        reviews, results = files((False, False, False), ([], ["blocker"], []))
        write(results, "second.json", {"task_id": IDS[1], "stopped": True})
        self.assertEqual(H.answer(IDS, reviews, results)["stopped_ticket_has_blocker"], "yes")


class SetTest(unittest.TestCase):
    def test_only_hidden_feature_tasks(self):
        d = set_dir(golden("feature", IDS[1]), golden("feature", IDS[0]), golden("fix", IDS[2]))
        self.assertEqual([t["id"] for t in H.hidden_features(d)], list(IDS[:2]))
        with self.assertRaises(HarnessError):
            H.hidden_features(set_dir(golden("feature", IDS[0], split="visible")))
        with self.assertRaises(HarnessError):
            H.hidden_features(set_dir(golden("fix", IDS[2])))


class CliTest(unittest.TestCase):
    def test_the_whole_run_prints_no_content(self):
        secret = golden("feature", IDS[0])
        secret["ticket"].update(title="Secret title", body="Secret body, REQ-001")
        d, out = set_dir(secret, golden("feature", IDS[1]), golden("feature", IDS[2])), tempfile.mkdtemp()
        tasks = os.path.join(out, "tasks.txt")
        listed = run_cli("hidden_tickets.py", "list", "--set-dir", d, "--out", tasks)
        self.assertEqual((listed.returncode, listed.stdout), (0, ""), listed.stderr)
        with open(tasks, encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), [w for i in IDS for w in (i, "0" * 40)])
        issue = run_cli("hidden_tickets.py", "issue", "--task", os.path.join(d, f"{IDS[0]}.json"), "--repo", "o/r",
                        "--operator", "boss", "--out-issue", os.path.join(out, "issue.json"), "--out-comments-dir", os.path.join(out, "c"))
        self.assertEqual((issue.returncode, issue.stdout), (0, ""), issue.stderr)
        with open(os.path.join(out, "issue.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["body"], "Secret body, REQ-001")
        with open(os.path.join(out, "c", "1.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), [])
        reviews, results = files((False, True, False), ([], ["blocker"], []))
        write(os.path.join(reviews, IDS[0]), "result.json", {"cost_usd": 0.5})
        write(os.path.join(reviews, IDS[1]), "result.json", {"cost_usd": None})
        found = run_cli("hidden_tickets.py", "answer", "--tasks", tasks, "--reviews", reviews, "--results", results)
        self.assertEqual(found.stdout, "stopped_ticket_has_blocker: yes\nany_ticket_has_blocker: yes\ncost: $0.50\n")


if __name__ == "__main__":
    unittest.main()
