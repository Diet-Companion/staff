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


def approved(comments, app_ids, lines):
    """(block, whether its comment was edited, approval time) of the latest approved list, or (None, False, None).
    `lines`: start_gate.operator_lines.

    The last verdict after a list was posted stands. An edit before the approval makes the approval void. After one, the list
    still counts, so no older list takes its place, but nothing may start from it (S-GEN-080, Edited plan comments)."""
    for n, c, block in reversed(plans(comments, app_ids)):
        said = [(at, m.group(2)) for at, line in lines for m in [VERDICT_LINE.match(line)]
                if m and m.group(1) == f"PL-{n}" and at >= c["created_at"]]
        edited = c["updated_at"] != c["created_at"]
        if said and said[-1][1] == "confirmed" and not (edited and c["updated_at"] <= said[-1][0]):
            return block, edited, said[-1][0]
    return None, False, None
