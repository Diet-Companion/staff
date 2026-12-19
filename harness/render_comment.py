"""Render validated Analyst output into Markdown issue comments. No model involved.

Deterministic: the same input and arguments give the same bytes. One main
comment (decision summary first, then the question batch, interview guide or
escalation), plus one comment per drafted requirement, so the human gives one
verdict per draft (S-BA-037, S-BA-042, S-BA-049).

All model text is quoted data (S-SEC-002): Markdown and HTML are escaped, and
@mentions and #references are broken, so a comment can't ping people, embed
images or links, or cross-reference other issues.

CLI:
  render_comment.py render  --in validated.json --out-dir D <footer args>
  render_comment.py failure --reason CODE --out-dir D <footer args>
Each writes NN-*.md files to D, in posting order.

The main comment ends with a `staff-items:v1` block, an HTML comment GitHub doesn't
display, for the experience harvest (S-GEN-074): the write stage's `agent` and
`area`, the run, and each question in S-BA-014's common form. It also lists each draft as an item
`P-n` (S-BA-042), numbered by the write stage after the highest `P-n` on the intake ticket
(item_ids.py; --issue and --item-ids), so a verdict line can judge one draft (S-GEN-071).
"""
import argparse
import json
import os
import re

from common import REASONS, HarnessError, load_json, run_main
from item_ids import Numbering

MAX_COMMENT_CHARS = 60_000  # GitHub's limit is 65,536
WJ = "\u2060"  # word joiner: breaks @mentions and #refs without visible change
_ESCAPE = re.compile(r"([\\`*_\[\]<>!|~&])")  # links, images, HTML, emphasis, code, tables
_LINE_START = re.compile(r"^(\d*)([-+=.)])")  # list, setext and ordered-list starts
_STRIP = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
OUTCOME_TITLES = {
    "questions": "question batch",
    "drafts": "draft requirements",
    "drafts_and_questions": "draft requirements and questions",
    "interview_guide": "kickoff interview guide",
    "escalation": "escalation",
}
FOOTER_FORMATS = {
    "run_id": re.compile(r"[0-9]+-[0-9]+"),
    "model": re.compile(r"[A-Za-z0-9._:\[\]-]{1,100}"),
    "staff_sha": re.compile(r"[0-9a-f]{40}"),
    "run_url": re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/actions/runs/[0-9]+(/attempts/[0-9]+)?"),
}
ANSWER_HINT = "Answer in a comment as `Q-001: b` (or free text); then comment `/analyst` to continue."
ITEMS_TAG = "staff-items:v1"
AGENT = "analyst"
_AGENT_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}(/[a-z0-9][a-z0-9-]{0,63})?")
_AREA_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def esc(text):
    """One line of model text, safe as inline Markdown."""
    text = _STRIP.sub("", str(text)).replace("\r", "")
    text = " ".join(text.split())
    text = _LINE_START.sub(r"\1\\\2", _ESCAPE.sub(r"\\\1", text))
    return text.replace("@", "@" + WJ).replace("#", "#" + WJ)


def quote(text):
    """A block of model text as a Markdown blockquote, keeping its line breaks."""
    lines = _STRIP.sub("", str(text)).replace("\r", "").split("\n")
    return "\n".join("> " + esc(line) if line.strip() else ">" for line in lines)


def ids(values):
    return ", ".join(esc(v) for v in values) if values else "none"


def key_text(key):
    """v1 `entity / target / attribute`; v2 (S-BA-064) `entity / aspect`, then target and rule when set."""
    if "attribute" not in key:
        parts = [key["entity"], key.get("aspect") or "no aspect"] + [key[k] for k in ("target_id", "rule") if key.get(k)]
        return " / ".join(esc(p) for p in parts)
    target = esc(key["target_id"]) if key.get("target_id") else "no target"
    return f"{esc(key['entity'])} / {target} / {esc(key['attribute'])}"


STAGE_LABELS = {1: "advisory: comments only", 2: "proposing: opens PRs, each fully reviewed"}


def footer(args):
    label = STAGE_LABELS.get(args.stage, STAGE_LABELS[1])
    return "\n".join([
        "---",
        f"Staff-Run-Id: {args.run_id}  ",
        f"Stage: {args.stage} ({label}) · Model: {args.model} · Staff commit: {args.staff_sha}  ",
        f"Run: {args.run_url}" if args.run_url else "Run: n/a",
    ])


LABELS = "abcd"
KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def relabelled(q):
    """[(label, option)] with the recommended option first as `a`, the others after it in their own
    order (S-BA-014: labels run a to d, a is always the recommended option). The write stage sets the
    labels, never the model; the comment and its block show the same ones."""
    rec = [o for o in q["options"] if o["id"] == q["recommended"]]
    rest = [o for o in q["options"] if o["id"] != q["recommended"]]
    return list(zip(LABELS, rec + rest))


def render_questions(questions, hint=ANSWER_HINT, note=None):
    """The questions with their relabelled options. note(q, option) may add a short text after an option, such as
    the ADR option a label stands for."""
    out = ["#### Questions", ""]
    for q in questions:
        mark = "**blocking**" if q["blocking"] else "non-blocking"
        key = f" · key: {key_text(q['key'])}" if q.get("key") else ""  # optional for the reviewer
        out += [
            f"**{esc(q['id'])}** ({mark} · blocks {ids(q['blocks'])}{key})",
            "",
            quote(q["text"]),
            "",
        ]
        for label, o in relabelled(q):
            rec = " **(recommended)**" if label == LABELS[0] else ""
            extra = note(q, o) if note else None
            out.append(f"- {label}) {esc(o['text'])}{f' ({esc(extra)})' if extra else ''}{rec}")
        out += ["", f"Recommended: **{LABELS[0]}**", ""]
    out.append(hint)
    return out


def hidden_block(tag, block):
    """A machine-readable block as an HTML comment, which GitHub doesn't display. Its JSON can't
    close the comment: inside a JSON string these escapes decode to the same text, and outside
    one they never occur."""
    text = json.dumps(block, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("--", "-\\u002d")
    return f"<!-- {tag}\n{text}\n-->"


def attribution(agent, area):
    """The block's `agent` and `area` (S-GEN-074), set by the write stage, never the model. The
    agent is the write stage's own name; an area that isn't an area key is left out (null)."""
    if not isinstance(agent, str) or not _AGENT_RE.fullmatch(agent):
        raise HarnessError("render_failed", "the block's agent is not an agent name")
    return {"agent": agent, "area": area if isinstance(area, str) and _AREA_RE.fullmatch(area) else None}


def question_entries(questions, kind=None, code=None):
    """Questions in S-BA-014's common form: {id, kind, options[] {label, text, code?}, recommended}.
    Labels are the write stage's (relabelled: `a` is the recommended option), as the comment shows
    them, so an answer line matches what the human read; `recommended` is therefore always `a`.
    Option text is the model's, kept as the decision requires (docs/decisions.md, 2026-12-05); the
    harvest never reads it. kind(q) and code(q, option) come from the posting role's rules
    (S-GEN-074). Without kind(), the question's own `kind` from the read-stage output is used when it
    has a code's form (the harvest maps a value not on the role's list to `other`), else null."""
    out = []
    for q in questions:
        options = []
        for label, o in relabelled(q):
            option = {"label": label, "text": o["text"]}
            value = code(q, o) if code else None
            if value is not None:
                option["code"] = value
            options.append(option)
        own = q.get("kind")
        out.append({"id": q["id"], "kind": kind(q) if kind else (own if isinstance(own, str) and KIND_RE.match(own) else None),
                    "options": options, "recommended": LABELS[0]})
    return out


ITEM_LISTS = ("drafts", "defect_items", "design_requests", "suspected_issues")
VERDICT_HINT = ("To judge one item, comment a line `verdict {id}: confirmed` (or `rejected`, `duplicate`, "
                "`unclear`) (S-GEN-071).")


def items_block(agent, area, questions, args, **lists):
    """The working agent's `staff-items:v1` block: attribution, run, questions, and the items the write
    stage numbered (S-GEN-071 Item IDs): `drafts` (P-n), `defect_items` (D-n), `design_requests` (DR-n),
    `suspected_issues` (SI-n), each entry with its `id`. Empty lists are left out."""
    unknown = set(lists) - set(ITEM_LISTS)
    if unknown:
        raise HarnessError("render_failed", f"unknown item list {sorted(unknown)}")
    return hidden_block(ITEMS_TAG, {"schema": ITEMS_TAG, **attribution(agent, area), "questions": questions,
                                    "run_id": args.run_id, "staff_sha": args.staff_sha,
                                    **{k: v for k, v in lists.items() if v}})


def defect_block(agent, area, item_id, d, args):
    """The block of a requirement-defect comment, posted on the requirement's ticket: one `D-n` item
    {id, target, kind} (S-BA-048), so a verdict line there resolves to this comment."""
    return items_block(agent, area, [], args, defect_items=[{"id": item_id, "target": d["target"], "kind": d["kind"]}])


def render_main(data, args, drafts=()):
    intake = data["intake"]
    out = [
        f"### Analyst: {OUTCOME_TITLES[data['outcome']]}",
        "",
        f"Intake {esc(intake['ref'])} · area **{esc(intake['area'])}** · batch {intake['batch_number']}"
        f"{' · kickoff' if intake['is_kickoff'] else ''}",
        "",
        "#### Decisions for you",
        "",
        quote(data["decision_summary"]),
        "",
    ]
    if data.get("escalation"):
        e = data["escalation"]
        out += ["#### Escalation", "", f"Open blocking questions: {ids(e['open_blocking_questions'])}",
                "", quote(e["reason"]), ""]
    if data.get("interview_guide"):
        out += ["#### Interview guide", ""]
        for t in data["interview_guide"]["topics"]:
            mark = ", **blocking**" if t["blocking"] else ""
            out.append(f"- **{esc(t['topic_id'])}** ({esc(t['category'])}{mark}): {esc(t['text'])}")
        out += ["", "You run the interview and commit the transcript; the Analyst never starts one (S-BA-055).", ""]
    if data["questions"]:
        out += render_questions(data["questions"]) + [""]
    if data["requirements"]:
        out += ["#### Drafts", ""]
        for pid, r in drafts:
            parent = f", parent {esc(r['parent'])}" if r.get("parent") else ""
            out.append(f"- **{pid}** · **{esc(r['id'])}** ({esc(r['type'])}{parent}): {esc(r['title'])}")
        out += ["", "Each draft follows in its own comment. " + VERDICT_HINT.format(id=drafts[0][0]), ""]
    if data["assumptions"]:
        out += ["#### Open assumptions", ""]
        for a in data["assumptions"]:
            mark = " **blocking**" if a["blocking"] else ""
            out.append(f"- **{esc(a['id'])}**{mark} ({key_text(a['key'])}): {esc(a['text'])}")
        out.append("")
    if data.get("answers_applied"):
        out += ["#### Answers applied", ""]
        for a in data["answers_applied"]:
            out.append(f"- {esc(a['target'])} `{esc(a['field'])}` from {esc(a['comment_ref'])}")
        out.append("")
    # A BA kind is the S-BA-006 field the answer settles; the Analyst's output doesn't name it yet.
    out += [footer(args), "", items_block(AGENT, intake["area"], question_entries(data["questions"]), args,
                                          drafts=[{"id": pid, "ref": r["id"]} for pid, r in drafts])]
    return "\n".join(out) + "\n"


def cited(items):
    return [f"- {esc(i['text'])} (cites {ids(i['cites'])})" for i in items] or ["- none"]


def none_or(value, render):
    return [f"none: {esc(value['none'])}"] if isinstance(value, dict) else render(value)


def render_requirement(r, args, pid=None):
    i = r["intent"]
    out = [
        f"### Draft {pid + ', ' if pid else ''}{esc(r['id'])} ({esc(r['type'])}): {esc(r['title'])}",
        "",
        f"Status: {esc(r['status'])} · area {esc(r['area'])} · parent {esc(r.get('parent') or 'none')}"
        f" · priority {esc(r['priority'] or 'not set')}",
        "",
        "#### Intent",
        "",
        f"- Actor: {esc(i['actor'])}",
        f"- Need: {esc(i['need'])}",
        f"- Business value: {esc(i['business_value'])}",
        f"- Cites: {ids(i['cites'])}",
        "",
        "#### Scope",
        "",
        "In:",
        *cited(r["scope"]["in"]),
        "",
        "Out:",
        *cited(r["scope"]["out"]),
        "",
    ]
    if r["acceptance_criteria"]:
        out += ["#### Acceptance criteria", ""]
        for ac in r["acceptance_criteria"]:
            out += [f"- **{esc(ac['id'])}** ({esc(ac['kind'])}; key: {key_text(ac['key'])})"]
            out += [f"  - Given: {esc(g)}" for g in ac["given"]]
            out += [f"  - When: {esc(ac['when'])}"]
            out += [f"  - Then: {esc(t)}" for t in ac["then"]]
            out += [f"  - Cites: {ids(ac['cites'])}"]
        out.append("")
    out += [f"Rules relied on: {ids(r['rules'])}", ""]
    if r["changes"]:
        out += ["#### Rule changes (need your acceptance)", ""]
        out += [f"- {esc(c['rule'])} ({esc(c['kind'])}): {esc(c['proposed_statement'])}" for c in r["changes"]]
        out.append("")
    out += ["Quality: " + " ".join(none_or(r["quality"], lambda v: [ids(v)])), ""]
    out += ["#### Permissions", ""]
    out += none_or(r["permissions"], lambda v: [
        f"- {esc(p['role'])}: may {ids(p['may'])}; may not {ids(p['may_not'])}" for p in v])
    out.append("")
    if r.get("terms"):
        out += ["#### New terms", ""]
        out += [f"- **{esc(t['term'])}**: {esc(t['definition'])} (cites {ids(t['cites'])})" for t in r["terms"]]
        out.append("")
    if r["assumptions"] or r["questions"]:
        out += ["#### Open points", ""]
        out += [f"- {esc(a['id'])} ({esc(a['status'])}{', blocking' if a['blocking'] else ''}): {esc(a['text'])}"
                for a in r["assumptions"]]
        out += [f"- {esc(q['id'])} ({esc(q['status'])}{', blocking' if q['blocking'] else ''}): {key_text(q['key'])}"
                for q in r["questions"]]
        out.append("")
    out += [f"Sources: {ids(r['sources'])}", ""]
    out += ["Stage-1 draft: nothing is committed. To accept it, apply it in your own commit (S-BA-042).", ""]
    out.append(footer(args))
    return "\n".join(out) + "\n"


def render(data, args, numbering=None):
    """[(filename, markdown)] in posting order. Each draft is one item `P-n` on the intake ticket
    (S-BA-042), numbered from `numbering` (item_ids.Numbering; none: no earlier items there)."""
    numbering = numbering or Numbering()
    drafts = [(numbering.next(getattr(args, "issue", None), "P"), r) for r in data["requirements"]]
    files = [("00-main.md", render_main(data, args, drafts))]
    for n, (pid, r) in enumerate(drafts, start=1):
        files.append((f"{n:02d}-{r['id']}.md", render_requirement(r, args, pid)))
    return files


def render_failure(reason, args):
    code = reason if reason in REASONS else "read_job_failed"
    logs = f"[the run's logs]({args.run_url})" if args.run_url else "the run's logs"
    text = f"Analyst run {args.run_id} failed: `{code}`. See {logs}.\n\n{footer(args)}\n"
    return [("00-failure.md", text)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["render", "failure"])
    ap.add_argument("--in", dest="path", help="validated output (render mode)")
    ap.add_argument("--reason", help="reason code (failure mode)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--stage", type=int, default=1)
    ap.add_argument("--model", required=True)
    ap.add_argument("--staff-sha", required=True)
    ap.add_argument("--issue", type=int, help="the intake ticket's number, for item IDs")
    ap.add_argument("--item-ids", help="item_ids.py scan output: the highest item IDs on each ticket")
    args = ap.parse_args()
    # Footer values come from the harness, not the model; they must match these shapes.
    for name, rx in FOOTER_FORMATS.items():
        if getattr(args, name) and not rx.fullmatch(getattr(args, name)):
            raise HarnessError("render_failed", f"--{name.replace('_', '-')} has an unexpected format")
    if args.mode == "render":
        files = render(load_json(args.path, "artifact_missing"), args, Numbering.load(args.item_ids))
    else:
        files = render_failure(args.reason or "", args)
    os.makedirs(args.out_dir, exist_ok=True)
    for name, text in files:
        if len(text) > MAX_COMMENT_CHARS:
            raise HarnessError("render_too_large", f"{name} has {len(text)} chars > {MAX_COMMENT_CHARS}")
    for name, text in files:
        with open(os.path.join(args.out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        print(name)


if __name__ == "__main__":
    run_main(main)
