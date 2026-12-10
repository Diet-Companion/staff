"""Render validated Developer output into issue comments and, at stage 2, the PR. No model involved.

Deterministic: the same inputs and arguments give the same bytes. Stage-1 output is
comments only (S-DEV-022):
- one comment on the ticket per drafted change: the decision summary first, then the
  PR block, the changed files, the work-sandbox result (S-DEV-042) and what goes back
  (questions, design requests). The full patch is a CI artifact, not comment text;
- on dev:bootstrap, the drafted code-map entry in a code block, for the human to commit;
- one comment per requirement-defect item, on the requirement's own ticket when
  --req-tickets names it (S-DEV-008), else on this ticket.
Private reports are never rendered (S-DEV-019): the comment says only that some were withheld.

At stage 2 (S-GEN-052) the harness pushes the change to an `agent/developer/*` branch and
opens the PR: `pr` writes its title and body (the decision summary first, then the PR block,
files and sandbox result), and the ticket comment links the PR instead of the patch note.

Model text outside code blocks is escaped as in render_comment.py (S-SEC-002).

CLI:
  render_developer.py render  --in validated.json --meta dev-meta.json --out-dir D
                              [--applied applied.json] [--sandbox sandbox.json] [--req-tickets F]
                              [--patch-artifact NAME] <footer args>
  render_developer.py failure --reason CODE --out-dir D <footer args>
  render_developer.py pr      --in validated.json --meta dev-meta.json --issue N --out-dir D
                              [--applied applied.json] [--sandbox sandbox.json] <footer args>
                              writes pr-title.txt and pr-body.md (stage 2)
Writes NN-*.md files to D in posting order, plus routing.json as render_architect.py does.
"""
import argparse
import base64
import json
import os

import yaml

from common import REASONS, HarnessError, load_json, run_main, write_json
from render_architect import fenced
from item_ids import Numbering
from render_comment import (FOOTER_FORMATS, MAX_COMMENT_CHARS, VERDICT_HINT, defect_block, esc, footer, ids, items_block,
                            question_entries, quote, render_questions)
from work_sandbox import check_result

AGENT = "developer"
TITLES = {"proposed": "draft change", "code_map": "code-map draft", "no_code": "no change proposed"}
ANSWER_HINT = ("Answer in a comment as `Q-001: b` (or free text); then comment `/developer` to continue. "
               "Choosing an option is your decision (S-DEV-001); the recommendation never applies by itself.")
STAGE_NOTE = ("Stage-1 draft: nothing is committed (S-DEV-022). To take it, apply the patch artifact "
              "on a branch and open the PR yourself.")
PR_NOTE = "Stage 2: the change is in {pr}. Review and merge it there; every PR gets your full review (S-GEN-052)."
PR_NOT_UPDATED_NOTE = ("Stage 2: {pr} isn't updated, because this round's change didn't pass the work sandbox "
                       "(S-DEV-020). The PR still holds the previous round's change.")
PR_MISSING_NOTE = ("Stage 2: the change passed the work sandbox, but publishing the PR failed. See the run's logs; "
                   "the patch artifact is attached to the run.")
MAX_TITLE = 120
# The validated PR block, machine-readable for the code diff check (S-DEV-018: not_unit_observable).
# Base64, so no model text can close the HTML comment or render.
PR_BLOCK_MARKER = "<!-- staff-pr-block:v1 {} -->"


def outcome(data):
    return "proposed" if data["pr"] else "code_map" if data["code_map"] else "no_code"


def render_pr(pr):
    acs = ", ".join(f"{esc(a['ac'])} ({esc(a['part'])})" for a in pr["implements_acs"]) or "none"
    out = ["#### Proposed change", "",
           f"- **Kind:** {esc(pr['kind'])} · **ACs:** {acs}",
           f"- **Implements:** {ids(pr['implements']) or 'no interface version'}"]
    if pr["fixes"]:
        out.append(f"- **Fixes:** {esc(pr['fixes']['target'])} ({esc(pr['fixes']['ticket'])})")
    for c in pr["constraints"]:
        out.append(f"- **Constraint {esc(c['id'])}:** {esc(c['disposition'])}. {esc(c['reason'])}")
    if pr["untested_acs"]:
        out.append("- **Untested ACs:** " + "; ".join(esc(json_text(u)) for u in pr["untested_acs"]))
    for f in pr["flags"]:
        out.append(f"- **Flag** {esc(f['flag_id'])}: {esc(f['reason'])}")
    for d in pr["dependencies"]:
        change = f"{esc(d['from'] or 'none')} → {esc(d['to'] or 'removed')}"
        out.append(f"- **Dependency** {esc(d['name'])}: {change}. {esc(d['reason'])}")
    return out + [""]


def json_text(v):
    return v if isinstance(v, str) else yaml.safe_dump(v, default_flow_style=True, sort_keys=True).strip()


def render_files(applied, proposed):
    if applied is None:
        out = ["#### Files", ""] + [f"- `{esc(f['path'])}` ({esc(f['op'])})" for f in proposed]
        return out + ["", "The work sandbox did not apply the change, so there is no patch.", ""]
    out = ["#### Files", "", "| File | + | − |", "| --- | --- | --- |"]
    for f in applied["files"]:
        gen = " (generated)" if f["generated"] else ""
        out.append(f"| `{esc(f['path'])}`{gen} | {int(f['added'])} | {int(f['removed'])} |")
    cap = int(applied["max_lines"])
    lines = int(applied["lines_changed"])
    out += ["", f"{lines} changed lines, generated files excepted (cap {cap}, S-DEV-010)."
            + (" **Over the cap: split the ticket.**" if applied["over_cap"] else "")]
    for g in applied.get("generators") or []:
        out.append(f"Generator `{esc(g['generator_id'])}`: {'ran' if g['ok'] else '**failed**'}.")
    return out + [""]


def render_sandbox(result, sandbox_cmds):
    out = ["#### Work sandbox (S-DEV-042)", ""]
    if result is None:
        return out + ["No result: the sandbox job didn't finish. See the run's logs.", ""]
    if not check_result(result, sandbox_cmds):
        return out + ["The sandbox result failed the harness's shape check, so it isn't shown.", ""]
    if result["status"] == "untested":
        return out + ["Not tested: `.staff/code.yml` has no `sandbox` commands for this area.", ""]
    t, b = result["tests"], result["build"]
    verdict = "**pass**" if result["status"] == "pass" else "**fail**"
    out += [f"Result: {verdict}. Build: base {'passes' if b['base'] else 'fails'}, change "
            f"{'passes' if b['head'] else '**fails**'}. Unit tests: {t['head_total']} on the change "
            f"({t['added']} added), {t['base_total']} on the base."]
    if b["head"] and not result["report"]["head"]:
        out.append("No JUnit report was written on the change.")
    messages = result.get("messages") or {}
    for key, label in (("added_failing", "Added tests that fail"), ("regressions", "Tests that pass on the base and fail on the change"),
                       ("flaky", "Failed, then passed on a re-run (flaky)"), ("base_failing", "Already failing on the base")):
        if t[key]:
            out += ["", f"{label}:", ""] + [f"- `{esc(x)}`" + (f": {esc(messages[x])}" if x in messages else "")
                                            for x in t[key]]
    f = result.get("failure")
    if f:
        step = {"setup": "Setup", "build": "The build", "report": "The test run"}[f["step"]]
        what = "wrote no JUnit report" if f["step"] == "report" else "failed"
        out += ["", f"{step} {what} on the change: `{esc(f['command'])}`. Its last output lines:", "",
                fenced("\n".join(f["tail"]) or "(no output)")]
    return out + ["", "The tests ran the proposed code on the sandbox runner, so treat this result as advisory.", ""]


def render_main(data, meta, applied, sandbox, args, items=None):
    """items: {"drafts": [(P-n, ref)], "design_requests": [DR-n]} from render(); none numbered when absent."""
    items = items or {"drafts": [], "design_requests": []}
    r = meta["readiness"]
    out = [f"### Developer (stage {args.stage}): {TITLES[outcome(data)]}", "",
           f"Ticket kind: {esc(meta['ticket_kind'])} ({esc(meta['work'])}) · Area: {esc(meta['area'] or 'none')}"
           f" · Readiness: {esc(r['status'])}", "",
           "#### Decide first", "", quote(data["decision_summary"]), ""] + turn_limit_note(data)
    if r["blockers"]:
        out += ["#### Blockers (S-DEV-007)", ""] + [f"- {esc(b)}" for b in r["blockers"]] + [""]
    if data["pr"]:
        out += render_pr(data["pr"]) + render_files(applied, data["proposed_files"])
        out += render_sandbox(sandbox, (meta.get("code_map_entry") or {}).get("sandbox"))
        if args.patch_artifact and args.run_url:
            out += [f"Patch: the `{esc(args.patch_artifact)}` artifact of [this run]({args.run_url}).", ""]
    if data["code_map"]:
        cm = data["code_map"]
        out += [f"#### Draft `.staff/code.yml` entry for `{esc(cm['area'])}`", "",
                "Human-owned (S-DEV-004): review it and commit it under `areas:` yourself.", "",
                fenced(yaml.safe_dump({cm["area"]: cm["entry"]}, allow_unicode=True, sort_keys=False, width=120), "yaml"), ""]
        out += ["Evidence: " + "; ".join(f"{esc(e['pattern_class'])} ({esc(e['stack'])}): {int(e['match_count'])} matches"
                                         for e in cm["evidence"]), ""]
    if data["classification"]:
        c = data["classification"]
        out += ["#### Classification (S-DEV-017)", "", f"- **Kind:** {esc(c['kind'])} · **Target:** {esc(c['defect']['target'])}",
                f"- **Expected:** {esc(c['defect']['expected'])}", f"- **Actual:** {esc(c['defect']['actual'])}", ""]
    if data["questions"]:
        out += render_questions(data["questions"], ANSWER_HINT) + [""]
    if data["design_requests"]:
        drs = items["design_requests"] or [None] * len(data["design_requests"])
        out += ["#### Design requests (S-DEV-008)", ""]
        out += [f"- {f'**{dr}** · ' if dr else ''}**{esc(d['target'])}** ({esc(d['need'])}): {esc(d['missing'])} "
                f"Evidence: {ids(d['evidence_refs'])}" for dr, d in zip(drs, data["design_requests"])]
        out += ["", "To act on one, open a design-need ticket with `arch:design`."
                + (" " + VERDICT_HINT.format(id=drs[0]) if drs[0] else ""), ""]
    if data["assumptions"]:
        out += ["#### Assumptions", ""] + [f"- **{esc(a['id'])}**: {esc(a['text'])}" for a in data["assumptions"]] + [""]
    if data["defect_items"]:
        out += ["#### Requirement-defect items", "",
                f"{len(data['defect_items'])} item(s) posted on the requirements' tickets (S-DEV-008).", ""]
    withheld = data.get("private_reports_withheld") or []
    if withheld:
        out += [f"{len(withheld)} private report(s) withheld from this public comment (S-DEV-019): "
                + ", ".join(f"{esc(w['id'])} ({esc(w['kind'])})" for w in withheld)
                + ". Re-run the ticket privately to read them.", ""]
    if data["pr"]:
        out += [stage_note(args, sandbox), ""]
    if items["drafts"]:
        out += [f"Draft item{'s' if len(items['drafts']) > 1 else ''}: "
                + ", ".join(f"**{pid}** ({ref})" for pid, ref in items["drafts"]) + ". "
                + VERDICT_HINT.format(id=items["drafts"][0][0]), ""]
    # S-GEN-074 Agent attribution, S-DEV-039: the write stage's block names the run, the agent and the area.
    block = items_block(AGENT, meta["area"], question_entries(data["questions"]), args,
                        drafts=[{"id": pid, "ref": ref} for pid, ref in items["drafts"]],
                        design_requests=[{"id": dr, "target": d["target"], "need": d["need"]}
                                         for dr, d in zip(items["design_requests"], data["design_requests"])])
    out += [f"Sources: {ids(data['source_refs'])}", "", footer(args), "", block]
    return "\n".join(out) + "\n"


def turn_limit_note(data):
    """A harness-made warning (numbers only): the run used every allowed turn, so its output may be cut short."""
    limit = data.get("turn_limit_reached")
    if not isinstance(limit, dict):
        return []
    turns, cap = limit.get("num_turns"), limit.get("max_turns")
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in (turns, cap)):
        return []
    return [f"> **Turn limit reached:** this run used {turns} of {cap} turns (MAX_TURNS), so its output may be cut "
            "short. Check that the files match the summary before review.", ""]


def pr_block_marker(pr):
    raw = json.dumps(pr, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return PR_BLOCK_MARKER.format(base64.b64encode(raw).decode("ascii"))


def stage_note(args, sandbox):
    """Where the change is: the patch artifact (stage 1) or the PR (stage 2, a passing sandbox only)."""
    if args.stage < 2:
        return STAGE_NOTE
    if args.pr_number:
        return PR_NOTE.format(pr=f"#{args.pr_number}")
    if sandbox is not None and sandbox.get("status") == "pass":
        return PR_MISSING_NOTE
    if getattr(args, "open_pr", None):  # a PR round (review or check) whose draft failed
        return PR_NOT_UPDATED_NOTE.format(pr=f"#{args.open_pr}")
    return "Stage 2: no PR, because the change didn't pass the work sandbox (S-DEV-020)."


def pr_title(pr, issue):
    """Deterministic, from validated fields only: never tracker or model free text (S-SEC-002)."""
    what = pr["fixes"]["target"] if pr["fixes"] else ", ".join(a["ac"] for a in pr["implements_acs"])
    title = f"Developer #{issue}: {pr['kind']} {what}".rstrip()
    return title if len(title) <= MAX_TITLE else title[:MAX_TITLE - 1] + "…"


def render_pr_body(data, meta, applied, sandbox, args):
    out = [f"Developer change for #{args.issue} (stage 2, S-GEN-052). Ticket kind: {esc(meta['ticket_kind'])}"
           f" ({esc(meta['work'])}) · Area: {esc(meta['area'] or 'none')}", "",
           "#### Decide first", "", quote(data["decision_summary"]), ""] + turn_limit_note(data)
    out += render_pr(data["pr"]) + render_files(applied, data["proposed_files"])
    out += render_sandbox(sandbox, (meta.get("code_map_entry") or {}).get("sandbox"))
    if data["assumptions"]:
        out += ["#### Assumptions", ""] + [f"- **{esc(a['id'])}**: {esc(a['text'])}" for a in data["assumptions"]] + [""]
    out += [f"Sources: {ids(data['source_refs'])}", "", footer(args), "", pr_block_marker(data["pr"])]
    return "\n".join(out) + "\n"


def render_defect(d, ticket, args, did, area=None):
    out = [f"### Requirement-defect item {did}: {esc(d['target'])} ({esc(d['kind'])})", "",
           f"From the Developer's run on {esc(ticket)} (S-DEV-008).", "",
           quote(d["text"]), "", f"Evidence: {ids(d['evidence_refs'])}", "",
           "The Developer never edits requirements. Fix it through the Analyst or your own commit. "
           + VERDICT_HINT.format(id=did), "", footer(args), "", defect_block(AGENT, area, did, d, args)]
    return "\n".join(out) + "\n"


def render(data, meta, applied, sandbox, args, req_tickets, numbering=None):
    """Files and their routing. Item IDs (S-GEN-071): the run's drafts (`P-n`: the change, the code-map
    draft) and design requests (`DR-n`) on the run's ticket, each defect item (`D-n`) on the ticket it is
    posted to, from `numbering` (item_ids.Numbering)."""
    numbering = numbering or Numbering()
    issue = getattr(args, "issue", None)
    drafts = [(numbering.next(issue, "P"), ref) for ref, present in (("change", data["pr"]), ("code_map", data["code_map"]))
              if present]
    items = {"drafts": drafts, "design_requests": [numbering.next(issue, "DR") for _ in data["design_requests"]]}
    files, routing = [("00-main.md", render_main(data, meta, applied, sandbox, args, items))], {"00-main.md": None}
    ticket = data["pr"]["ticket"] if data["pr"] else "this ticket"
    for n, d in enumerate(data["defect_items"], start=1):
        name = f"{n:02d}-defect-{d['target'].replace('/', '-')}.md"
        routing[name] = req_tickets.get(d["target"].split("/")[0])
        did = numbering.next(routing[name] if routing[name] is not None else issue, "D")
        files.append((name, render_defect(d, ticket, args, did, meta["area"])))
    return files, routing


def render_failure(reason, args):
    code = reason if reason in REASONS else "read_job_failed"
    logs = f"[the run's logs]({args.run_url})" if args.run_url else "the run's logs"
    return [("00-failure.md", f"Developer run {args.run_id} failed: `{code}`. See {logs}.\n\n{footer(args)}\n")]


def load_optional(path):
    return load_json(path, "render_failed") if path and os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["render", "failure", "pr"])
    ap.add_argument("--in", dest="path")
    ap.add_argument("--meta", help="dev-meta.json: the bundle's harness-made developer section")
    ap.add_argument("--applied", help="applied.json from work_sandbox.py apply")
    ap.add_argument("--sandbox", help="sandbox.json from work_sandbox.py test")
    ap.add_argument("--req-tickets")
    ap.add_argument("--patch-artifact", default="")
    ap.add_argument("--reason")
    ap.add_argument("--issue", type=int, help="the ticket's issue number (pr; render: for item IDs)")
    ap.add_argument("--item-ids", help="item_ids.py scan output: the highest item IDs on each ticket")
    ap.add_argument("--pr-number", type=int, help="render, stage 2: the PR the change was pushed to")
    ap.add_argument("--open-pr", type=int, help="render, stage 2: the agent PR a review or check round works on")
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
    if args.mode == "pr":
        data = load_json(args.path, "artifact_missing")
        meta = load_json(args.meta, "artifact_missing")
        if data.get("agent") != "developer" or not data.get("pr") or not args.issue:
            raise HarnessError("render_failed", "pr needs Developer output with a PR block and --issue")
        body = render_pr_body(data, meta, load_optional(args.applied), load_optional(args.sandbox), args)
        if len(body) > MAX_COMMENT_CHARS:
            raise HarnessError("render_too_large", f"pr-body.md has {len(body)} chars > {MAX_COMMENT_CHARS}")
        os.makedirs(args.out_dir, exist_ok=True)
        with open(os.path.join(args.out_dir, "pr-title.txt"), "w", encoding="utf-8") as fh:
            fh.write(pr_title(data["pr"], args.issue) + "\n")
        with open(os.path.join(args.out_dir, "pr-body.md"), "w", encoding="utf-8") as fh:
            fh.write(body)
        print("pr-title.txt\npr-body.md")
        return
    if args.mode == "render":
        data = load_json(args.path, "artifact_missing")
        meta = load_json(args.meta, "artifact_missing")
        if data.get("agent") != "developer":
            raise HarnessError("render_failed", "not Developer output")
        tickets = load_json(args.req_tickets, "render_failed") if args.req_tickets else {}
        if not all(isinstance(v, int) for v in tickets.values()):
            raise HarnessError("render_failed", "--req-tickets values must be issue numbers")
        files, routing = render(data, meta, load_optional(args.applied), load_optional(args.sandbox), args, tickets,
                                Numbering.load(args.item_ids))
    else:
        files, routing = render_failure(args.reason or "", args), {"00-failure.md": None}
    for name, text in files:
        if len(text) > MAX_COMMENT_CHARS:
            raise HarnessError("render_too_large", f"{name} has {len(text)} chars > {MAX_COMMENT_CHARS}")
    os.makedirs(args.out_dir, exist_ok=True)
    for name, text in files:
        with open(os.path.join(args.out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        print(name)
    write_json(os.path.join(args.out_dir, "routing.json"), routing)


if __name__ == "__main__":
    run_main(main)
