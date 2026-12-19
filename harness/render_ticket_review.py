"""Render a validated ticket review (ticket_review.py check) into one comment on the ticket. No model involved.

Deterministic, and stdlib only: it runs in the write job. Model text is quoted data, escaped as in render_comment.py
(S-SEC-002). The review sets no label and posts no item of its own (S-BA-065).

The hidden block is what base code reads: the start gate compares `ticket_version` and `read` with the ticket and the
sources as they are then (S-GEN-085), and a verdict line names a finding by its ID. `read` holds the items in scope and
the constraints a finding cites.

CLI:
  render_ticket_review.py render  --in validated.json --out-dir D <footer args>
  render_ticket_review.py failure --reason CODE --out-dir D <footer args>
"""
import argparse
import os

from common import REASONS, HarnessError, load_json, run_main
from render_comment import FOOTER_FORMATS, MAX_COMMENT_CHARS, attribution, esc, footer, hidden_block, ids, quote
from render_review import BLOCK_TAG, UNQUALIFIED, counts

AGENT = "reviewer/ticket"
TITLES = {"ready": "ready", "not_ready": "not ready"}


def machine_block(data, args):
    cited = {c for f in data["findings"] for c in f["cited_ids"]}
    context = lambda i: "/C-" in i
    return hidden_block(BLOCK_TAG, {
        "schema": BLOCK_TAG, **attribution(AGENT, data["area"]), "artifact_type": "ticket",
        "target": data["target"]["ref"], "ticket_version": data["ticket_version"], "product_sha": data["product_sha"],
        "verdict": data["verdict"],
        "findings": [{"id": f["finding_id"], **{k: f[k] for k in ("checklist_id", "severity", "classification", "cited_ids")}}
                     for f in data["findings"]],
        "read": [r for r in data["read"] if not context(r["id"]) or r["id"] in cited],
        "not_compared": data["not_compared"], "questions": [],
        "run_id": args.run_id, "staff_sha": args.staff_sha,
    })


def render_findings(findings):
    out = ["#### Findings", ""]
    if not findings:
        return out + ["None.", ""]
    for n, f in enumerate(findings, start=1):
        out += [f"**{n}. {esc(f['severity'])} · {esc(f['checklist_id'])} · {esc(f['classification'])}** · Cites: {ids(f['cited_ids'])}", ""]
        for part in f["parts"]:
            out += [f"Location: {esc(part['location'])}", "", quote(part["text"]), ""]
            if part["rewording"]:
                out += ["Suggested ticket text:", "", quote(part["rewording"]), ""]
        if f["severity"] == "blocker":          # the ID is made of IDs and hex digits only, so it is safe as code
            out += [f"If this blocker is wrong, comment this line: `verdict {f['finding_id']}: rejected`", "",
                    f"If it waits for your decision, comment your decision with this line: `verdict {f['finding_id']}: answered`", ""]
        else:
            out += [f"ID: `{f['finding_id']}`", ""]
    return out


def not_compared_text(values):
    """Constraints shortened to their ADRs, everything else by ID."""
    adrs = list(dict.fromkeys(v.split("/")[0] for v in values if "/C-" in v))
    rest = [v for v in values if "/C-" not in v]
    return ids(rest + [f"the constraints of {a}" for a in adrs])


def render_review(data, args):
    checked = {e["ac"]: e["names"] for e in data["operations_checked"]}
    out = [f"### Reviewer (ticket): {TITLES[data['verdict']]}", "", UNQUALIFIED, "",
           f"**Verdict:** {TITLES[data['verdict']]} · **Ticket version:** `{data['ticket_version'][:12]}`  ",
           f"Findings: {counts(data['findings'])} · Sources read: {len(data['read'])}", ""]
    if data["missing"]:
        out += [f"**This review is incomplete and doesn't count.** It didn't cover: {ids(data['missing'])}.", ""]
    out += render_findings(data["findings"])
    out += ["<details><summary>What was checked</summary>", "", "Interface operations per AC:", ""]
    out += [f"- {esc(ac)}: {ids(names)}" for ac, names in checked.items()]
    out += [f"- {esc(ac)}: not checked" for ac in data["not_checked"]]
    if data["not_compared"]:
        out += ["", f"Not compared, because the input was too big: {not_compared_text(data['not_compared'])}."]
    if not data["list"]:
        out += ["", "The ticket is in no list, so it wasn't compared with other tickets."]
    out += ["", "</details>", "", footer(args), "", machine_block(data, args)]
    return "\n".join(out) + "\n"


def render_failure(reason, args):
    code = reason if reason in REASONS else "read_job_failed"
    logs = f"[the run's logs]({args.run_url})" if args.run_url else "the run's logs"
    return f"Ticket review {args.run_id} failed: `{code}`. See {logs}. No verdict was given.\n\n{footer(args)}\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["render", "failure"])
    ap.add_argument("--in", dest="path", help="validated review (render mode)")
    ap.add_argument("--reason", help="reason code (failure mode)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--stage", type=int, default=1)
    ap.add_argument("--model", required=True)
    ap.add_argument("--staff-sha", required=True)
    args = ap.parse_args()
    for name, rx in FOOTER_FORMATS.items():
        if getattr(args, name) and not rx.fullmatch(getattr(args, name)):
            raise HarnessError("render_failed", f"--{name.replace('_', '-')} has an unexpected format")
    os.makedirs(args.out_dir, exist_ok=True)
    if args.mode == "render":
        data = load_json(args.path, "artifact_missing")
        if data.get("agent") != "reviewer" or data.get("artifact_type") != "ticket":
            raise HarnessError("render_failed", "not a ticket review")
        name, text = "00-review.md", render_review(data, args)
    else:
        name, text = "00-failure.md", render_failure(args.reason or "", args)
    if len(text) > MAX_COMMENT_CHARS:
        raise HarnessError("render_too_large", f"{name} has {len(text)} chars > {MAX_COMMENT_CHARS}")
    with open(os.path.join(args.out_dir, name), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(name)


if __name__ == "__main__":
    run_main(main)
