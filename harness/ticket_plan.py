"""The ticket list on a feature's ticket (S-GEN-080, S-GEN-084): its `staff-plan:v1` blocks, and which one the operator approved."""
import json
import re

from verdict_record import VERDICT_LINE

PLAN_TAG = "staff-plan:v1"
PLAN_BLOCK = re.compile(r"<!-- staff-plan:v1\n(\{.*?\})\n-->", re.S)
TICKET_BLOCK = re.compile(r"<!-- staff-ticket:v1\n(\{.*?\})\n-->", re.S)       # ticket_list.ticket_body
PLAN_ID = re.compile(r"PL-([1-9][0-9]{0,5})")


def blocks(rx, text):
    """The JSON objects in a body's hidden blocks. One that doesn't parse is skipped."""
    out = []
    for raw in rx.findall((text or "").replace("\r", "")):
        try:
            block = json.loads(raw)
        except ValueError:
            continue
        if isinstance(block, dict):
            out.append(block)
    return out


def plans(comments, app_ids):
    """[(number, comment, block)] of every list the staff-planning app posted, oldest first. Anyone may write such a block
    in a comment on a public repo, so only the app's own comments count."""
    out = []
    for c in comments:
        found = blocks(PLAN_BLOCK, c.get("body")) if (c.get("user") or {}).get("id") in app_ids else []
        m = PLAN_ID.fullmatch(str(found[0].get("id"))) if len(found) == 1 else None
        if m:
            out.append((int(m.group(1)), c, found[0]))
    return sorted(out, key=lambda p: p[0])


def next_plan(comments, app_ids):
    return f"PL-{max((n for n, _, _ in plans(comments, app_ids)), default=0) + 1}"


def judged(prefix_id, posted, lines):
    """(value, time) of the last verdict on an item since it was posted, or (None, None). `lines`: operator_lines()."""
    said = [(m.group(2), at) for at, line in lines for m in [VERDICT_LINE.match(line)] if m and m.group(1) == prefix_id and at >= posted]
    return said[-1] if said else (None, None)


def operator_lines(comments, operator_ids):
    """[(posted at, line)] of every unedited comment by an operator, oldest first."""
    return [(c["created_at"], line.strip()) for c in comments
            if (c.get("user") or {}).get("id") in operator_ids and (c.get("user") or {}).get("type") == "User"
            and c["created_at"] == c["updated_at"]
            for line in (c.get("body") or "").splitlines()]


def feature_of(issue, repo, app_ids):
    """The number of the feature's ticket that a build ticket names, or None. Only the app's own tickets count."""
    named = [str(b.get("feature")).rpartition("#") for b in blocks(TICKET_BLOCK, issue.get("body"))]
    if (issue.get("user") or {}).get("id") not in app_ids or len(named) != 1 or named[0][0] != repo or not named[0][2].isdecimal():
        return None
    return int(named[0][2])


def list_naming(number, comments, app_ids, lines):
    """The list a review compares this ticket with (S-BA-066, TR-3): the approved one when it names the ticket, else the
    newest that does, or None. An edited list doesn't count."""
    plan, edited, _ = approved(comments, app_ids, lines)
    newest = [block for _, c, block in reversed(plans(comments, app_ids)) if c["updated_at"] == c["created_at"]]
    for block in ([plan] if plan and not edited else []) + newest:
        if any(s["ticket"] == number for s in block["steps"]):
            return block
    return None


def approved(comments, app_ids, lines):
    """(block, whether its comment was edited, approval time) of the latest approved list, or (None, False, None).
    `lines`: operator_lines().

    The last verdict after a list was posted stands. An edit before the approval makes the approval void. After one, the list
    still counts, so no older list takes its place, but nothing may start from it (S-GEN-080, Edited plan comments)."""
    for n, c, block in reversed(plans(comments, app_ids)):
        value, at = judged(f"PL-{n}", c["created_at"], lines)
        edited = c["updated_at"] != c["created_at"]
        if value == "confirmed" and not (edited and c["updated_at"] <= at):
            return block, edited, at
    return None, False, None
