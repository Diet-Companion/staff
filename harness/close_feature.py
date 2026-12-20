"""Close a feature's ticket once every ticket of its approved list is done (S-GEN-084). No model.

Run when an issue closes. It acts only on a build ticket the staff-planning app opened, which names its feature in its
own hidden block (ticket_plan.feature_of). The feature closes, with one comment, when all of this holds:
  - the feature's ticket is open;
  - its latest approved list (ticket_plan.approved) names the closed ticket, and its comment was not edited;
  - every ticket that list names is closed as completed. A ticket closed as not planned leaves the feature open for the
    operator to judge, and so does any ticket still open.
Otherwise it changes nothing and says why in one fixed word (REASONS). The comment is harness text: ticket and PR numbers
only, no tracker text. Reading or writing that fails is a warning, never a failed run: the operator can still close the
feature by hand.

GH_TOKEN must be set for `gh`: a token that may read issues and pulls and close issues (the planning app's, in the
workflow). The result file: {"feature", "close", "reason", "tickets"}.
"""
import argparse
import json

from common import HarnessError, run_main, write_json
from contract import load_identities, load_operator_ids
from post_tickets import gh, pages
from ticket_plan import approved, feature_of, operator_lines

REASONS = ("closed", "not_a_listed_ticket", "feature_not_open", "no_approved_list", "list_edited", "not_in_list",
           "tickets_open", "tickets_not_planned", "check_error")
FOOTER = "_Closed by staff-feature-close (no model): every ticket of the approved list is closed._"


def built_by(api, repo, number):
    """The merged Developer PRs of a ticket, by number."""
    head = f"{repo.split('/')[0]}:agent/developer/{int(number)}"
    return sorted(p["number"] for p in pages(api, f"repos/{repo}/pulls?state=all&head={head}") if p.get("merged_at"))


def decide(api, repo, number, app_ids, operator_ids):
    """{"feature", "close", "reason", "tickets", "comment"} for the ticket `number` that just closed."""
    out = {"feature": None, "close": False, "reason": None, "tickets": [], "comment": None}
    ticket = api("GET", f"repos/{repo}/issues/{int(number)}")
    feature = feature_of(ticket, repo, app_ids) if ticket.get("state") == "closed" else None
    if feature is None:
        return {**out, "reason": "not_a_listed_ticket"}
    out["feature"] = feature
    if api("GET", f"repos/{repo}/issues/{feature}").get("state") != "open":
        return {**out, "reason": "feature_not_open"}
    comments = pages(api, f"repos/{repo}/issues/{feature}/comments")
    plan, edited, _ = approved(comments, app_ids, operator_lines(comments, operator_ids))
    if plan is None:
        return {**out, "reason": "no_approved_list"}
    if edited:
        return {**out, "reason": "list_edited"}
    tickets = [int(s["ticket"]) for s in plan["steps"]]
    out["tickets"] = tickets
    if int(number) not in tickets:
        return {**out, "reason": "not_in_list"}
    states = {n: api("GET", f"repos/{repo}/issues/{n}") for n in tickets}
    if any(i.get("state") != "closed" for i in states.values()):
        return {**out, "reason": "tickets_open"}
    if any(i.get("state_reason") != "completed" for i in states.values()):
        return {**out, "reason": "tickets_not_planned"}
    lines = []
    for n in tickets:
        prs = built_by(api, repo, n)
        lines.append(f"- #{n}, built by {', '.join(f'#{p}' for p in prs)}" if prs else f"- #{n}, closed with no merged Developer PR")
    comment = "\n".join([f"All tickets of the approved list {plan['id']} are closed, so this feature is done:", "", *lines, "",
                         FOOTER]) + "\n"
    return {**out, "close": True, "reason": "closed", "comment": comment}


def close(api, repo, decision):
    """Posts the comment, then closes the feature as completed."""
    api("POST", f"repos/{repo}/issues/{decision['feature']}/comments", {"body": decision["comment"]})
    api("PATCH", f"repos/{repo}/issues/{decision['feature']}", {"state": "closed", "state_reason": "completed"})


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--issue", type=int, required=True, help="the ticket that closed")
    p.add_argument("--operators", required=True, help="staff governance/operators.yml")
    p.add_argument("--identities", required=True, help="staff governance/identities.yml")
    p.add_argument("--out", required=True)
    args = p.parse_args()
    try:
        app_ids = load_identities(args.identities).get("staff-planning", set())
        decision = decide(gh, args.repo, args.issue, app_ids, load_operator_ids(args.operators))
        if decision["close"]:
            close(gh, args.repo, decision)
    except (HarnessError, KeyError, TypeError, ValueError, AttributeError, OSError) as e:
        print(f"::warning::the feature could not be checked: {e.reason if isinstance(e, HarnessError) else type(e).__name__}")
        decision = {"feature": None, "close": False, "reason": "check_error", "tickets": [], "comment": None}
    decision.pop("comment", None)
    print(f"feature close: {decision['reason']}" + (f" (#{decision['feature']})" if decision["feature"] else ""))
    write_json(args.out, decision)


if __name__ == "__main__":
    run_main(main)
