"""Post the ticket writer's checked list (S-GEN-084, S-GEN-080): its tickets, then one comment on the feature's ticket. No model.

It runs in the write job, with the staff-planning app's token, on ticket_list.py's validated output only.

  1. Each ticket is opened in the list's order, so a ticket can name the ones it comes after by number. One that continues
     a ticket of the latest list edits that ticket instead, or leaves it alone when its text is the same. Before anything is
     written, each of those must still read as the ticket writer saw it, and nobody may have started to build it. A
     ticket's version is the hash of the title and body GitHub gives back: that is the text the start gate will read
     (S-GEN-085), so an edited ticket waits for a new approval.
  2. The comment shows the list and holds it as a `staff-plan:v1` block: per step the ticket, its version, its ACs and the
     tickets it waits for. Tickets being built come first, with the step they had. Its `PL-n` is the next after the highest on the feature's ticket. Defect items (`D-n`) and
     design requests (`DR-n`) are in the `staff-items:v1` block every agent uses. An answer with every AC held has no list.
  3. Open tickets of this feature that the app opened and that neither this list nor the approved one names are closed:
     leftovers of a failed run or of a list that was turned down. A run that posts no list closes nothing.

A run that stops between 1 and 3 leaves tickets that no list names. They can't be built (S-GEN-085), and the next run
closes them. Model text is escaped as in render_comment.py (S-SEC-002).
"""
import argparse
import json
import os
import subprocess

from common import REASONS, HarnessError, load_json, run_main, write_json
from item_ids import highest
from render_comment import FOOTER_FORMATS, MAX_COMMENT_CHARS, attribution, esc, footer, hidden_block, ids, items_block, quote
from render_review import UNQUALIFIED
from review_selection import ticket_version
from start_gate import operator_lines
from ticket_list import ticket_body
from ticket_plan import PLAN_TAG, TICKET_BLOCK, approved, blocks, next_plan

AGENT = "ticket-writer"


def gh(method, path, payload=None):
    cmd = ["gh", "api", "-X", method, path, *(["--input", "-"] if payload is not None else [])]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120,
                             input=None if payload is None else json.dumps(payload)).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HarnessError("render_failed", f"gh api {method} {path.split('?')[0]} failed") from None


def pages(api, path):
    out, n = [], 1
    while True:
        page = api("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={n}")
        out += page
        if len(page) < 100:
            return out
        n += 1


def numbers_of(data, opened=()):
    """{key: ticket number}: the tickets being built, and those opened so far."""
    return {**{f"#{s['ticket']}": s["ticket"] for s in data.get("taken", [])}, **{t["key"]: n for t, n, _ in opened}}


def check_unchanged(data, api, repo):
    for t in data["tickets"]:
        if t.get("ticket"):
            number = t["ticket"]
            issue = api("GET", f"repos/{repo}/issues/{number}")
            head = f"{repo.split('/')[0]}:agent/developer/{number}"
            pulls = pages(api, f"repos/{repo}/pulls?state=all&head={head}")
            if issue["state"] != "open" or ticket_version(issue["title"], issue["body"]) != data["versions"][str(number)] \
                    or any(p["state"] == "open" or p.get("merged_at") for p in pulls):
                raise HarnessError("ticket_changed", f"#{number} changed, or its build started, while the list was made")


def open_tickets(data, api, repo):
    """[(ticket, number, version)], opened or edited in order."""
    out = []
    for t in data["tickets"]:
        numbers = numbers_of(data, out)
        body = ticket_body(t, area=data["area"], feature=data["feature"], after=[numbers[k] for k in t["after"]])
        text = {"title": " ".join(t["title"].split()), "body": body}
        if t.get("ticket") and ticket_version(text["title"], body) == data["versions"][str(t["ticket"])]:
            issue = {"number": t["ticket"], **text}
        elif t.get("ticket"):
            issue = api("PATCH", f"repos/{repo}/issues/{t['ticket']}", text)
        else:
            issue = api("POST", f"repos/{repo}/issues", text)
        out.append((t, issue["number"], ticket_version(issue["title"], issue["body"])))
    return out


def numbered(data, comments):
    """({the answer's item key: its D-n or DR-n}, the defect items and design requests for the block)."""
    seen, real, lists = highest(c.get("body") for c in comments), {}, {}
    for name, prefix, field in (("defect_items", "D", "kind"), ("design_requests", "DR", "need")):
        for n, item in enumerate(data[name], start=seen[prefix] + 1):
            real[item["key"]] = f"{prefix}-{n}"
            lists.setdefault(name, []).append({"id": f"{prefix}-{n}", "target": item["target"], field: item[field]})
    return real, lists


def plan_block(plan, data, opened, real, args):
    number = numbers_of(data, opened)
    return hidden_block(PLAN_TAG, {
        "schema": PLAN_TAG, **attribution(AGENT, data["area"]), "id": plan, "phase": "build", "feature": data["feature"],
        "steps": data.get("taken", []) + [{"ticket": n, "version": v, "acs": t["acs"], "after": [number[k] for k in t["after"]],
                   "fields": {k: t[k] for k in ("title", "goal", "left_out", "designs", "decisions")}} for t, n, v in opened],
        "held": [{"ac": h["ac"], "items": [real.get(k, k) for k in h["items"]]} for h in data["held"]],
        "product_sha": data["product_sha"], "run_id": args.run_id, "staff_sha": args.staff_sha})


def render_items(data, real):
    out = []
    for name, title, kind, text, who in (("defect_items", "Requirement problems", "kind", "text", "the Analyst"),
                                         ("design_requests", "Design problems", "need", "missing", "the Architect")):
        if data[name]:
            out += [f"#### {title}, for {who}", ""]
        for item in data[name]:
            holds = [h["ac"] for h in data["held"] if item["key"] in h["items"]]
            out += [f"**{real[item['key']]}** · {esc(item[kind])} · {esc(item['target'])} · Holds: {ids(holds)}", "", quote(item[text]), "",
                    f"Evidence: {ids(item['evidence_refs'])}", ""]
    if out:
        first = next(iter(real.values()))
        out += [f"To accept or reject a problem, comment a line like `verdict {first}: confirmed` or `verdict {first}: rejected`.", ""]
    return out


def since(number, version, counts, first):
    """What happened to a ticket since the approved list. The first list has nothing to compare with."""
    was = {s["ticket"]: s["version"] for s in (counts or {"steps": []})["steps"]}
    return "" if first else " (new)" if number not in was else "" if was[number] == version else " (**changed**)"


def render(plan, data, opened, real, lists, args, counts=None, first=True):
    number = numbers_of(data, opened)
    title = f"ticket list {plan}, {len(opened)} tickets" if opened else "no tickets, every criterion is held"
    out = [f"### Ticket writer: {title}", "", UNQUALIFIED, "", "#### Decide first", "", quote(data["decision_summary"]), ""]
    if opened:
        out += ["#### Tickets, in order", "", "| Ticket | Builds | ACs | Comes after |", "| --- | --- | --- | --- |"]
        out += [f"| #{s['ticket']} (being built) | {esc(s['fields']['title'])} | {ids(s['acs'])} | {', '.join(f'#{a}' for a in s['after']) or 'nothing'} |" for s in data.get("taken", [])]
        out += [f"| #{n}{since(n, v, counts, first)} | {esc(t['title'])} | {ids(t['acs'])} | {', '.join(f'#{number[k]}' for k in t['after']) or 'nothing'} |" for t, n, v in opened]
        if not first:
            out += ["", "New and changed are against the list you approved last." if counts else "No earlier list is approved."]
        out += ["", f"To approve the whole list, comment this line: `verdict {plan}: confirmed`", "",
                "Nothing is built before that. A ticket edited after this comment needs a new list.", ""]
    out += render_items(data, real)
    waiting = [(h["ac"], [k for k in h["items"] if k not in real]) for h in data["held"]]
    if any(k for _, k in waiting):
        out += ["#### Still held by a problem sent on earlier", "", *(f"- {esc(ac)}: {ids(k)}" for ac, k in waiting if k), ""]
    if data["split_links"]:
        key = lambda s: ", ".join(f"#{number[k]}" for k in s["tickets"])
        out += ["<details><summary>Rules that more than one ticket builds on</summary>", "",
                *(f"- {esc(s['rule'])}: {key(s)}" for s in data["split_links"]), "", "</details>", ""]
    if data["built"]:
        out += [f"Built already, so in no ticket: {ids(data['built'])}.", ""]
    if data["left_out_sources"]:
        out += [f"The input was too big, so the ticket writer didn't see: {ids(data['left_out_sources'])}.", ""]
    out += [footer(args), ""] + ([plan_block(plan, data, opened, real, args), ""] if opened else [])
    if lists:
        out += [items_block(AGENT, data["area"], [], args, **lists), ""]
    return "\n".join(out)


def leftovers(api, repo, feature, app_ids, keep):
    """The app's open tickets for this feature that no list to keep names."""
    return [i["number"] for i in pages(api, f"repos/{repo}/issues?state=open")
            if "pull_request" not in i and (i.get("user") or {}).get("id") in app_ids and i["number"] not in keep
            and any(b.get("feature") == feature for b in blocks(TICKET_BLOCK, i.get("body")))]


def post(data, api, args, app_ids, operator_ids):
    """{"comment_url", "plan", "tickets", "closed"}."""
    repo, _, issue = data["feature"].partition("#")
    thread = f"repos/{repo}/issues/{int(issue)}/comments"
    comments = pages(api, thread)
    plan = next_plan(comments, app_ids) if data["tickets"] else None
    real, lists = numbered(data, comments)
    counts, _, _ = approved(comments, app_ids, operator_lines(comments, operator_ids))

    def text(opened):
        out = render(plan, data, opened, real, lists, args, counts, plan == "PL-1")
        if len(out) > MAX_COMMENT_CHARS:
            raise HarnessError("render_too_large", f"the list has {len(out)} chars > {MAX_COMMENT_CHARS}")
        return out

    text([(t, 9_999_999, "0" * 64) for t in data["tickets"]])           # too long, or not renderable: before any ticket is opened
    check_unchanged(data, api, repo)
    opened = open_tickets(data, api, repo)
    url = api("POST", thread, {"body": text(opened)})["html_url"]
    closed = []
    if opened:
        keep = {n for _, n, _ in opened} | {s["ticket"] for s in data.get("taken", [])} | {s["ticket"] for s in (counts or {"steps": []})["steps"]}
        closed = leftovers(api, repo, data["feature"], app_ids, keep)
    done = []
    for n in closed:
        try:
            api("PATCH", f"repos/{repo}/issues/{n}", {"state": "closed", "state_reason": "not_planned"})
            done.append(n)
        except HarnessError:
            print(f"::warning::#{n} could not be closed; the next list closes it")     # the list is posted, so the run is fine
    return {"comment_url": url, "plan": plan, "tickets": [n for _, n, _ in opened], "closed": done}


def render_failure(reason, args):
    code = reason if reason in REASONS else "read_job_failed"
    logs = f"[the run's logs]({args.run_url})" if args.run_url else "the run's logs"
    return (f"Ticket writer {args.run_id} failed: `{code}`. See {logs}. No ticket list was posted. Tickets it may have opened "
            f"are in no list, so they can't be built, and the next list closes them.\n\n{footer(args)}\n")


def main():
    from contract import load_identities, load_operator_ids
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["list", "failure"])
    ap.add_argument("--in", dest="path", help="list: ticket_list.py check's validated list")
    ap.add_argument("--identities", help="list: staff governance/identities.yml")
    ap.add_argument("--operators", help="list: staff governance/operators.yml")
    ap.add_argument("--reason", help="failure: the reason code")
    ap.add_argument("--out", required=True, help="list: what was posted, as JSON; failure: the comment's text, which the caller posts")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--stage", type=int, default=1)
    ap.add_argument("--model", required=True)
    ap.add_argument("--staff-sha", required=True)
    args = ap.parse_args()
    for name, rx in FOOTER_FORMATS.items():
        if getattr(args, name) and not rx.fullmatch(getattr(args, name)):
            raise HarnessError("render_failed", f"--{name.replace('_', '-')} has an unexpected format")
    if args.mode == "failure":
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(render_failure(args.reason, args))
        return
    if not (args.path and args.identities and args.operators):
        raise HarnessError("render_failed", "list needs --in, --identities and --operators")
    data = load_json(args.path, "artifact_missing")
    if data.get("agent") != AGENT:
        raise HarnessError("render_failed", "not a ticket list")
    app_ids = load_identities(args.identities).get("staff-planning")
    if not app_ids:
        raise HarnessError("contract_invalid", "identities.yml names no staff-planning account")
    done = post(data, gh, args, app_ids, load_operator_ids(args.operators))
    write_json(args.out, done)
    print(f"posted {done['plan'] or 'hand-offs only'}: {len(done['tickets'])} tickets opened, {len(done['closed'])} closed")


if __name__ == "__main__":
    run_main(main)
