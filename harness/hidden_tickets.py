"""Are the hidden tickets of the Developer's golden set sound? (S-DEV-036, S-GEN-037)

A needless stop on a hidden task has two possible causes: the Developer, or a ticket that can't be built as written.
The ticket reviewer tells them apart without anybody reading a hidden task. eval-tickets.yml runs it on each one.

  list     Writes the hidden feature tasks to a file, one line each: ID and product commit. A fix ticket is a bug report, and the
           ticket reviewer reads build tickets only.
  issue    A task's ticket as ticket_review.py `input` reads it: the issue, and its empty thread.
  answer   From the reviews and an eval run's results, two answers: does a ticket the Developer stopped on have a
           blocker, and does any hidden ticket? A missing or incomplete review makes a `no` `unknown`. Then totals over
           all the reviews, to show they were done in full: how many are valid, the sources they read, turns, minutes
           and cost.

Nothing here prints task content, and nothing names a task or gives one review's figure: only sums (S-GEN-065).
"""
import argparse
import glob
import os
import re

from common import HarnessError, load_json, run_main, write_json
from eval_task import AGENT_SCHEMAS, load_task, synthetic_event

SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "schemas", AGENT_SCHEMAS["developer"])
ID_RE = re.compile(r"[a-z0-9]{12}")


def hidden_features(set_dir, schema=SCHEMA):
    """The feature tasks in this directory, by ID. A task of another split there is an error, not a skip."""
    tasks = [load_task(path, schema) for path in sorted(glob.glob(os.path.join(set_dir, "*.json")))]
    if any(t.get("split") != "hidden" for t in tasks):
        raise HarnessError("input_invalid", "a task in the hidden directory isn't a hidden task")
    found = [t for t in tasks if t["kind"] == "feature"]
    if not found:
        raise HarnessError("input_invalid", "the set holds no hidden feature task")
    if any(not ID_RE.fullmatch(t["id"]) for t in found):
        raise HarnessError("input_invalid", "a task ID is malformed")
    return sorted(found, key=lambda t: t["id"])


def review_of(reviews_dir, task_id):
    """True when the ticket has a blocker, False when it has none, None when the review is missing or incomplete."""
    path = os.path.join(reviews_dir, task_id, "validated.json")
    if not os.path.isfile(path):
        return None
    review = load_json(path, "input_invalid")
    if any(f["severity"] == "blocker" for f in review["findings"]):
        return True
    return None if review["missing"] else False


def stopped_on(results_dir, task_id):
    """Whether the Developer stopped on the task in any run of that eval."""
    results = [load_json(p, "input_invalid") for p in glob.glob(os.path.join(results_dir, "**", "*.json"), recursive=True)]
    mine = [r for r in results if r.get("task_id") == task_id]
    if not mine:
        raise HarnessError("input_invalid", "the eval run has no result for a hidden task: it ran on another set")
    return any(r["stopped"] for r in mine)


def word(values):
    if not values:
        return "none"
    return "yes" if True in values else "unknown" if None in values else "no"


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def totals(task_ids, reviews_dir):
    """Sums over all the reviews, a failed one's included where it is known, and never one review's figure."""
    def found(name):
        paths = (os.path.join(reviews_dir, i, name) for i in task_ids)
        return [load_json(p, "input_invalid") for p in paths if os.path.isfile(p)]
    results = found("result.json")
    return {"valid_reviews": f"{len(found('validated.json'))} of {len(task_ids)}",
            "sources_read": sum(len(v["read"]) for v in found("validated.json")),
            "turns": sum(number(r.get("num_turns")) for r in results),
            "minutes": f"{sum(number(r.get('duration_ms')) for r in results) / 60000:.1f}",
            "cost": f"${sum(number(r.get('cost_usd')) for r in results):.2f}"}


def answer(task_ids, reviews_dir, results_dir):
    reviews = {i: review_of(reviews_dir, i) for i in task_ids}
    return {"stopped_ticket_has_blocker": word([reviews[i] for i in task_ids if stopped_on(results_dir, i)]),
            "any_ticket_has_blocker": word(list(reviews.values()))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("list")
    p.add_argument("--set-dir", required=True, help="golden/developer of staff-evals-private")
    p.add_argument("--out", required=True)
    p = sub.add_parser("issue")
    p.add_argument("--task", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--operator", required=True)
    p.add_argument("--out-issue", required=True)
    p.add_argument("--out-comments-dir", required=True)
    p = sub.add_parser("answer")
    p.add_argument("--tasks", required=True, help="the file `list` wrote")
    p.add_argument("--reviews", required=True, help="a directory per task ID, with its validated.json and result.json")
    p.add_argument("--results", required=True, help="the result-* artifacts of one golden eval run")
    args = ap.parse_args()
    if args.mode == "list":
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.writelines(f"{t['id']} {t['base_sha']}\n" for t in hidden_features(args.set_dir))
    elif args.mode == "issue":
        event, comments = synthetic_event(load_task(args.task, SCHEMA), args.repo, args.operator)
        write_json(args.out_issue, event["issue"])
        os.makedirs(args.out_comments_dir, exist_ok=True)
        write_json(os.path.join(args.out_comments_dir, f"{event['issue']['number']}.json"), comments)
    else:
        with open(args.tasks, encoding="utf-8") as fh:
            ids = [line.split()[0] for line in fh if line.strip()]
        if not ids:
            raise HarnessError("input_invalid", "the task list is empty")
        for name, value in {**answer(ids, args.reviews, args.results), **totals(ids, args.reviews)}.items():
            print(f"{name}: {value}")


if __name__ == "__main__":
    run_main(main)
