"""The build ticket of a ticket review eval task, as the live review reads it (S-BA-067).

A task (evals/schemas/reviewer-ticket-task.schema.json) holds the ticket writer's fields. This writes the ticket's text from
them with the writer's own ticket_body(), and the comments the review's input reads: the list on the feature's ticket, when
the task has other tickets, and one operator comment per decision the ticket cites. ticket_review.py `input` then builds the
input with --issue-file and --comments-dir, as for a live ticket.

It runs in the agent job, so it is an input of the agent's fingerprint (eval_plan.py). The scorer, ticket_review_eval.py, isn't.

Nothing here prints ticket or spec content (S-GEN-038).
"""
import argparse
import os

from common import HarnessError, run_main, write_json
from contract import load_identities, load_operators
from eval_task import GIT_ENV, load_task
from render_comment import hidden_block
from review_selection import ticket_version
from ticket_list import ticket_body
from ticket_plan import PLAN_TAG

# Synthetic numbers, far from the product's own issues: the feature's ticket, the ticket under review, the rest of its list
# and one issue per operator decision.
FEATURE, TICKET, SIBLINGS, DECISIONS = 9000, 9001, 9002, 9101
AREA = "system"                              # what every live build ticket names: all product code is in it (S-ARCH-013)


def decision_ref(repo, n):
    return f"{repo}#{DECISIONS + n} comment {DECISIONS + n}"


def bodies(task, repo):
    """[(number, fields, what comes first, title, body)] of the ticket and the rest of its list."""
    feature, own = f"{repo}#{FEATURE}", task["ticket"]
    refs = [decision_ref(repo, n) for n in range(len(task["decisions"]))]
    rows = [(TICKET, {**own, "decisions": refs}, [SIBLINGS + n for n in own["after"]])]
    rows += [(SIBLINGS + n, {**s, "decisions": []}, []) for n, s in enumerate(task["siblings"])]
    return [(n, f, after, f["title"], ticket_body(f, area=AREA, feature=feature, after=after)) for n, f, after in rows]


def issue_files(task, repo, *, planner, operator, operator_id):
    """(the issue, {file name: content of the comments directory}), as ticket_review.py reads them."""
    date = GIT_ENV["GIT_AUTHOR_DATE"]
    person = {"login": operator, "id": operator_id, "type": "User"}
    app = {"login": "staff-planning[bot]", "id": planner, "type": "Bot"}

    def comment(number, cid, body, user):
        return {"id": cid, "body": body, "user": user, "created_at": date, "updated_at": date,
                "issue_url": f"https://api.github.com/repos/{repo}/issues/{number}"}
    tickets = bodies(task, repo)
    number, _, _, title, body = tickets[0]
    issue = {"number": number, "title": title, "body": body, "state": "open", "user": app if task["siblings"] else person,
             "html_url": f"https://github.com/{repo}/issues/{number}", "labels": []}
    files = {f"{number}.json": [], f"{FEATURE}.json": []}
    if task["siblings"]:
        # The list's order: what comes first, the ticket, then the rest.
        first = set(tickets[0][2])
        ordered = [t for t in tickets if t[0] in first] + [tickets[0]] + [t for t in tickets[1:] if t[0] not in first]
        steps = [{"ticket": n, "version": ticket_version(name, text), "acs": f["acs"], "after": after,
                  "fields": {k: f[k] for k in ("title", "goal", "left_out", "designs", "decisions")}}
                 for n, f, after, name, text in ordered]
        block = {"schema": PLAN_TAG, "agent": "ticket-writer", "area": AREA, "id": "PL-1", "phase": "build",
                 "feature": f"{repo}#{FEATURE}", "steps": steps, "held": []}
        files[f"{FEATURE}.json"] = [comment(FEATURE, FEATURE, hidden_block(PLAN_TAG, block), app)]
    for n, d in enumerate(task["decisions"]):
        made = comment(DECISIONS + n, DECISIONS + n, d["body"], person)
        files[f"{DECISIONS + n}.json"], files[f"comment-{DECISIONS + n}.json"] = [made], made
    return issue, files


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--task", required=True)
    ap.add_argument("--schema", default=os.path.join(staff, "evals", "schemas", "reviewer-ticket-task.schema.json"))
    ap.add_argument("--repo", required=True)
    ap.add_argument("--operator", required=True, help="an operator login: who made the cited decisions")
    ap.add_argument("--operators", required=True, help="staff governance/operators.yml")
    ap.add_argument("--identities", required=True, help="staff governance/identities.yml")
    ap.add_argument("--out-issue", required=True)
    ap.add_argument("--out-comments-dir", required=True)
    args = ap.parse_args()
    if args.operator.lower() not in load_operators(args.operators):
        raise HarnessError("input_invalid", "--operator is not an operator")
    planner = next(iter(load_identities(args.identities)["staff-planning"]), None)
    if planner is None:
        raise HarnessError("contract_invalid", "the staff-planning identity has no account")
    task = load_task(args.task, args.schema)
    issue, files = issue_files(task, args.repo, planner=planner, operator=args.operator, operator_id=1)
    write_json(args.out_issue, issue)
    os.makedirs(args.out_comments_dir, exist_ok=True)
    for name, content in files.items():
        write_json(os.path.join(args.out_comments_dir, name), content)
    print("ticket written")


if __name__ == "__main__":
    run_main(main)
