"""The ticket writer's list (S-GEN-084, S-GEN-080): the text of a ticket, and the check of the model's answer. No model.

The model gives fields, never a ticket's text. ticket_body() writes the text from them: the goal, the AC IDs, what is
left out, the designs and operator decisions that apply, and the tickets that come first. The readiness check, the
ticket review and the start gate read that text like any other ticket's.

`check` refuses the whole answer, with one fixed reason, when:
  ac_unplanned     an AC to build is in no ticket and isn't held;
  duplicate_id     an AC is in two tickets, or both in a ticket and held, or a key is used twice;
  unknown_reference  a ticket names an AC, a design, an interface version, a decision, a ticket or an item that isn't one
                   the input gave, isn't accepted or approved now, or isn't in the answer;
  hold_invalid     a held AC names no defect item or design request of this answer;
  ticket_too_big   a ticket has more ACs than the limit;
  order_invalid    a ticket comes before one it waits for;
  file_named       a ticket's text holds a path or file name of the product's repo;
  ac_id_mismatch   the finished text links other ACs than the ticket's, or isn't ready: prose that reads as a field;
  review_too_big   what the ticket's review has to read is over the reviewer's limit.

An answer with no ticket is accepted only when every AC is held. Linked ACs in two tickets aren't refused: the operator
sees them at approval (S-DEV-048), so they are listed as `split_links`.
"""
import argparse
import os
import re
import subprocess

import review_selection as selection
from common import HarnessError, load_json, run_main, write_json
from dev_bundle import readiness
from render_comment import esc, hidden_block

TICKET_TAG = "staff-ticket:v1"
DECISION = re.compile(r"([\w.-]+/[\w.-]+)#(\d{1,9}) comment (\d{1,20})")
IF_REF = re.compile(r"(IF-\d{3,})@(\d+\.\d+\.\d+)")
WORD = re.compile(r"[\w@.+-]+(?:/[\w@.+\[\]-]+)*/?")
FRAME_BYTES = 20_000                           # a review's own frame, and the list it gets beside the ticket


def decision_link(ref):
    repo, number, comment = DECISION.fullmatch(ref).groups()
    return f"https://github.com/{repo}/issues/{number}#issuecomment-{comment}"


def ticket_body(ticket, *, area, feature, after):
    """The ticket's text. `after`: the numbers of the tickets that come first, in the list's order."""
    bullets = lambda values: [f"- {v}" for v in values] or ["- nothing"]
    return "\n".join([
        f"Area: `{area}`", "",
        "**Goal**", "", esc(ticket["goal"]), "",
        f"**ACs:** {', '.join(ticket['acs'])}", "",
        "**Left out**", "", *bullets(map(esc, ticket["left_out"])), "",
        f"**Designs that apply:** {', '.join(ticket['designs']) or 'none'}", "",
        "**Decisions that apply**", "", *bullets(map(decision_link, ticket["decisions"])), "",
        f"**Comes after:** {', '.join(f'#{n}' for n in after) or 'nothing'}", "",
        f"Part of {feature}.", "", hidden_block(TICKET_TAG, {"schema": TICKET_TAG, "feature": feature})]) + "\n"


def repo_names(product_dir):
    """The paths, folders and file names of the product's repo that a ticket may not name."""
    try:
        out = subprocess.run(["git", "-C", product_dir, "ls-files", "-z"], check=True, capture_output=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        raise HarnessError("input_fetch_failed", "the product's file list could not be read") from None
    names = set()
    for path in filter(None, out.decode("utf-8", "replace").split("\0")):
        parts = path.split("/")
        names |= {"/".join(parts[:n]) for n in range(2, len(parts) + 1)}
        if "." in parts[-1].lstrip("."):
            names.add(parts[-1])
    return names


def prose(ticket):
    return " ".join([ticket["title"], ticket["goal"], *ticket["left_out"]])


def named_file(ticket, names):
    """Whether any of the ticket's prose holds one of them, with or without a slash or a full stop after it."""
    words = WORD.findall(prose(ticket))
    return any(w.strip("./") in names or w.rstrip(".") in names for w in words)


def accepted(records, ref):
    m = IF_REF.fullmatch(ref)
    if not m:
        return (records["arch"].get(ref) or {}).get("status") == "accepted"
    return any(isinstance(v, dict) and v.get("version") == m.group(2) and v.get("status") in ("approved", "deprecated")
               for v in (records["arch"].get(m.group(1)) or {}).get("versions") or [])


def check_current(out, current):
    """A ticket with a number keeps, edits or narrows that open ticket of the latest list (S-GEN-084)."""
    used = [t["ticket"] for t in out["tickets"] if t.get("ticket")]
    if len(set(used)) != len(used):
        raise HarnessError("duplicate_id", "two tickets continue the same ticket")
    for n, t in enumerate(out["tickets"]):
        if not t.get("ticket"):
            continue
        was = current["open"].get(str(t["ticket"]))
        if was is None:
            raise HarnessError("unknown_reference", f"/tickets/{n} continues a ticket that isn't one to change")
        if was["too_big"] and len(was["acs"]) > 1 and set(was["acs"]) <= set(t["acs"]):
            raise HarnessError("ticket_too_big", f"/tickets/{n} was reported too big and still has all its ACs")


def check_cover(out, acs, earlier_items=None):
    tickets, held = out["tickets"], out["held"]
    keys = [t["key"] for t in tickets] + [i["key"] for i in out["defect_items"] + out["design_requests"]]
    placed = [a for t in tickets for a in t["acs"]] + [h["ac"] for h in held]
    if len(set(keys)) != len(keys) or len(set(placed)) != len(placed):
        raise HarnessError("duplicate_id", "a key, or an AC, is used twice")
    if set(placed) - set(acs):
        raise HarnessError("unknown_reference", "a ticket or a hold names an AC that isn't one to build")
    if set(acs) - set(placed):
        raise HarnessError("ac_unplanned", f"{len(set(acs) - set(placed))} AC(s) are in no ticket and not held")
    # An item an earlier run sent on holds an AC as long as the operator didn't reject it.
    items = set(keys[len(tickets):]) | {i for i, verdict in (earlier_items or {}).items() if verdict != "rejected"}
    if any(not h["items"] or set(h["items"]) - items for h in held):
        raise HarnessError("hold_invalid", "a held AC names no item of this answer")


def check_ticket(ticket, n, earlier, *, meta, records, names, product_dir):
    where = f"/tickets/{n}"
    if len(ticket["acs"]) > meta["measures"]["limits"]["developer.acs_per_slice"]:
        raise HarnessError("ticket_too_big", f"{where} has {len(ticket['acs'])} ACs")
    # In the finished text prose is escaped, so a version named there is read by nobody: check it here.
    if not all(accepted(records, d) for d in [*ticket["designs"], *(m.group() for m in IF_REF.finditer(prose(ticket)))]):
        raise HarnessError("unknown_reference", f"{where} names a design that isn't accepted or approved")
    if set(ticket["decisions"]) - set(meta["decisions"]):
        raise HarnessError("unknown_reference", f"{where} names a decision the input didn't give")
    if named_file(ticket, names):
        raise HarnessError("file_named", f"{where} names a file of the product")
    body = ticket_body(ticket, area=meta["area"], feature=meta["feature"], after=[earlier[k] for k in ticket["after"]])
    status, found = readiness(records, "implement", body, True)
    if status != "ready" or found["work"] != "feature" or sorted(found["acs"]) != sorted(ticket["acs"]):
        raise HarnessError("ac_id_mismatch", f"{where}: its text doesn't read as a ready ticket for its ACs")
    limit = meta["measures"]["limits"]["reviewer/ticket.input_bytes"] - FRAME_BYTES - len(body.encode("utf-8"))
    try:
        selection.fit(selection.select(product_dir, meta["area"], ticket["title"], body, records), limit)
    except HarnessError as e:
        raise HarnessError("review_too_big", where) if e.reason == "input_too_large" else e from None


def check(out, meta, product_dir):
    """(the validated list, {counts for the run record}). `meta` is ticket_writer.py's --meta-out."""
    records = selection.load_records(product_dir)
    current = meta.get("current") or {"open": {}, "taken": [], "items": {}}
    check_cover(out, [a["id"] for a in meta["measures"]["acs"]], current["items"])
    check_current(out, current)
    being_built = {f"#{s['ticket']}": s["ticket"] for s in current["taken"]}
    order = {t["key"]: n for n, t in enumerate(out["tickets"])}
    names, numbers = repo_names(product_dir), {**being_built, **{k: n + 1 for k, n in order.items()}}        # real numbers come at posting
    for n, ticket in enumerate(out["tickets"]):
        if set(ticket["after"]) - set(order) - set(being_built):
            raise HarnessError("unknown_reference", f"/tickets/{n} waits for a ticket that isn't in the list")
        if any(order.get(k, -1) >= n for k in ticket["after"]):
            raise HarnessError("order_invalid", f"/tickets/{n} comes before a ticket it waits for")
        check_ticket(ticket, n, numbers, meta=meta, records=records, names=names, product_dir=product_dir)
    home = {a: t["key"] for t in out["tickets"] for a in t["acs"]}
    split = [{"rule": link["rule"], "tickets": sorted({home[a] for a in link["acs"] if a in home}, key=order.get)}
             for link in meta["measures"]["links"]]
    validated = {
        "schema_version": "1.0.0", "agent": "ticket-writer", "feature": meta["feature"], "area": meta["area"],
        "product_sha": meta["product_sha"], **{k: out[k] for k in ("decision_summary", "tickets", "held", "defect_items", "design_requests")},
        "built": meta["measures"]["built"], "split_links": [s for s in split if len(s["tickets"]) > 1],
        "left_out_sources": meta["left_out"],
        "taken": current["taken"], "versions": {n: t["version"] for n, t in current["open"].items()},
    }
    return validated, {"tickets": len(out["tickets"]), "acs_held": len(out["held"])}


def check_output(args):
    from validate_output import check_run, check_schema, extract, metrics
    result = {"ok": False, "reason": None, "detail": None}
    try:
        env = load_json(args.envelope, "envelope_invalid")
        if isinstance(env, dict):
            result.update(metrics(env))
        check_run(env, args.max_run_usd)
        out = extract(env)
        check_schema(out, load_json(args.schema, "agent_invalid"))
        validated, counts = check(out, load_json(args.meta, "input_invalid"), args.product_dir)
    except HarnessError as err:
        result.update(reason=err.reason, detail=err.detail)
        write_json(args.result, result)
        raise
    result.update(ok=True, outcome="list" if validated["tickets"] else "hand_offs", **counts)
    write_json(args.result, result)
    write_json(args.out, validated)
    print(f"output valid: {counts['tickets']} tickets, {counts['acs_held']} ACs held, {len(validated['split_links'])} shared "
          f"rules split, cost {result['cost_usd']} USD")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("check")
    p.add_argument("--envelope", required=True, help="stdout of claude -p --output-format json")
    p.add_argument("--schema", required=True, help="staff-planning schemas/ticket-list-output.schema.json")
    p.add_argument("--meta", required=True, help="the --meta-out file of ticket_writer.py input")
    p.add_argument("--product-dir", required=True, help="the product checkout that `input` read")
    p.add_argument("--max-run-usd", type=float, required=True)
    p.add_argument("--out", required=True, help="the validated list, written only on success")
    p.add_argument("--result", required=True, help="validation result for the run record")
    p.set_defaults(run=check_output)
    args = ap.parse_args()
    args.run(args)


if __name__ == "__main__":
    run_main(main)
