"""Where the tickets of a feature's list stand, for the ticket writer's next run (S-GEN-084, Output and Taken tickets). No model.

Over every list on the feature's ticket:
  merged   the ticket's build merged. It is done, and no later list names it;
  taken    its build has an open PR. Nobody edits it, and the next list carries its step over as it is.
Over the latest list the operator didn't reject, for after a rejection the split starts afresh:
  open     the rest that are still open. The ticket writer may keep, edit, split or drop one. Each comes with what there is
           to fix: the open blockers of its latest review that counts, with the review's own text, a too-big report of the
           Developer, and whether its last PR was closed without merging;
  closed   somebody closed it. Its ACs go to a new ticket.
And `items`: the problems (`D-n`, `DR-n`) earlier runs sent to the Analyst or the Architect, with the operator's verdict on
each, so that a later run doesn't raise one twice, or hold an AC for one the operator rejected.

Only tickets the staff-planning app opened are listed. A review, an approval and a report count only from their own account,
in a comment nobody edited. Open blockers are those the start gate would hold the ticket for, so a rejected one is gone.

A build that runs at this moment has no PR yet, so its ticket reads as open. The operator starts the ticket writer by hand
and doesn't do that while a build of the feature runs.
"""
import re

import start_gate as gate
from common import HarnessError
from review_selection import ticket_version
from ticket_plan import judged, plans
from ticket_review import counting_review, review_blocks

ITEM = re.compile(r"^\*\*(DR?-[1-9]\d{0,5})\*\* · (.*?) · Holds: (.*?)\n\n(.*?)\n\nEvidence: ", re.S | re.M)          # post_tickets.render_items
FINDINGS = re.compile(r"^#### Findings\n(.*?)(?=^<details>|^---$|\Z)", re.S | re.M)          # render_ticket_review.render_findings
TOO_BIG = re.compile(r"^#### Too big for one PR \(S-DEV-008\)\n(.*?)(?=^#### |^---$|\Z)", re.S | re.M)     # render_developer.render_too_big
GROUP = re.compile(r"^\| ((?:REQ-\d{3,}/AC-\d{3,}(?:, )?)+) \| (\d{1,7}) \|$", re.M)


def build_of(number, pulls, engineering_ids):
    """(merged, open, closed without merging) for the Developer's PRs of one ticket."""
    mine = [p for p in pulls if (p.get("head") or {}).get("ref") == f"agent/developer/{number}"
            and (p.get("user") or {}).get("id") in engineering_ids]
    merged, still_open = any(p.get("merged_at") for p in mine), any(p.get("state") == "open" for p in mine)
    return merged, still_open, bool(mine) and not merged and not still_open


def too_big(comments, engineering_ids, since):
    """The groups of the latest too-big report on the ticket's present text: [{"acs", "changed_lines"}], or []."""
    for c in reversed(comments):
        if (c.get("user") or {}).get("id") not in engineering_ids or c["created_at"] != c["updated_at"] or (since and c["created_at"] <= since):
            continue
        section = TOO_BIG.search((c.get("body") or "").replace("\r", ""))
        if section:
            return [{"acs": acs.split(", "), "changed_lines": int(lines)} for acs, lines in GROUP.findall(section.group(1))]
    return []


def review_of(issue, comments, *, product_dir, areas, reviewer_ids, operator_ids, changed_at):
    """{"reviewed", "open_blockers", "text"}: what the latest review that counts still objects to."""
    title, body = issue.get("title") or "", issue.get("body") or ""
    version = ticket_version(title, body)
    scope, known = gate.sources(product_dir, title, body, areas)
    current = counting_review(comments, reviewer_ids, version, scope)
    if current is None:
        return {"reviewed": False, "open_blockers": [], "text": ""}
    _, blockers, _ = gate.review_holds(version, scope, known, comments, reviewer_ids, operator_ids, changed_at,
                                       gate.scope_before(product_dir, title, body, areas))
    said = next(c["body"] for c in comments if c["created_at"] == c["updated_at"] and current in [b for _, b in review_blocks([c], reviewer_ids)])
    found = FINDINGS.search(said.replace("\r", ""))
    return {"reviewed": True, "open_blockers": blockers, "text": found.group(1).strip() if found else ""}


def items(comments, app_ids, lines):
    out = []
    for c in comments:
        if (c.get("user") or {}).get("id") in app_ids and c["created_at"] == c["updated_at"]:
            for item, about, holds, text in ITEM.findall((c.get("body") or "").replace("\r", "")):
                out.append({"id": item, "about": about, "holds": holds, "text": text, "verdict": judged(item, c["created_at"], lines)[0]})
    return out


def state(feature_comments, pulls, *, app_ids, operator_ids, reviewer_ids, engineering_ids, product_dir, areas, fetch_issue, fetch_comments,
          fetch_changed_at):
    """None without a list, else {"plan", "open", "taken", "merged", "closed", "items"}. `plan` is None when every list was
    rejected. `taken` holds steps as their list has them; `merged` and `closed` hold numbers. `fetch_changed_at(n)`: when the ticket's text last changed, or None."""
    lists, lines = plans(feature_comments, app_ids), gate.operator_lines(feature_comments, operator_ids)
    found = items(feature_comments, app_ids, lines)
    if not lists and not found:
        return None
    base = next((b for n, c, b in reversed(lists) if judged(f"PL-{n}", c["created_at"], lines)[0] != "rejected"), {"id": None, "steps": []})
    out = {"plan": base["id"], "open": [], "taken": [], "merged": [], "closed": [], "items": found}
    steps = {s["ticket"]: s for _, _, b in lists for s in b["steps"]}                         # as the latest list that names it has it
    builds = {n: build_of(n, pulls, engineering_ids) for n in sorted(steps)}
    out["merged"] = [n for n, (merged, _, _) in builds.items() if merged]
    out["taken"] = [steps[n] for n, (merged, building, _) in builds.items() if building and not merged]
    for step in base["steps"]:
        number = step["ticket"]
        merged, building, turned_down = builds[number]
        if merged or building:
            continue
        issue = fetch_issue(number)
        if "pull_request" in issue or (issue.get("user") or {}).get("id") not in app_ids:
            raise HarnessError("input_invalid", f"#{number} is in the list, but the ticket writer didn't open it")
        if issue.get("state") != "open":
            out["closed"].append(number)
            continue
        comments, changed_at = fetch_comments(number), fetch_changed_at(number)
        out["open"].append({
            "ticket": number, **step["fields"], "acs": step["acs"], "after": step["after"],
            "version": ticket_version(issue.get("title"), issue.get("body")),
            "edited_text": "" if ticket_version(issue.get("title"), issue.get("body")) == step["version"] else f"{issue.get('title')}\n\n{issue.get('body')}",
            "review": review_of(issue, comments, product_dir=product_dir, areas=areas, reviewer_ids=reviewer_ids,
                                operator_ids=operator_ids, changed_at=changed_at),
            "too_big": too_big(comments, engineering_ids, changed_at), "turned_down": turned_down})
    return out


def to_fix(ticket):
    """Whether an open ticket has something the ticket writer has to fix."""
    return bool(ticket["review"]["open_blockers"] or ticket["too_big"] or ticket["edited_text"])
