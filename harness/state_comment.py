"""Agent state on tickets (S-GEN-082; the Analyst's form S-BA-060). No model involved.

An agent that works one ticket over several runs ends each run with one state comment: a readable
summary plus a `staff-state:v1` block (an HTML comment GitHub doesn't display). The next run reads the
latest valid state comment and the comments after it, not the whole thread (build_input.py).

The model supplies only `answers_applied[]`, `assumptions[]` and `remaining[]`; base code takes the rest
from the blocks on the ticket, so a run can't misstate them:

  facts(comments, ...)   what the ticket shows: every question the agent posted (its staff-items
                         blocks), every operator answer line, every draft item P-n with its run, and
                         how many question batches were posted (S-BA-016 counts them).
  latest_valid(...)      the state comment that counts: the latest one by the agent's own App that
                         carries the marker, names the agent, validates, fits the cap and was never
                         edited. An edit makes it invalid here; honouring an operator's edit
                         (S-GEN-082, Which comment counts) needs the editor's identity, which the REST
                         API doesn't give, so the run falls back to the whole thread instead.
  build(...)             the new state from the previous state, the facts and this run's validated
                         output. Refuses a state that misses a question the agent posted
                         (state_question_missing, the run ends crashed) or is over the cap
                         (state_too_large, the run ends cap_hit and posts nothing).
  render(...)            the comment, with this run's draft items P-n filled in from its main comment.

A decision applied counts only when its question resolves: the cited comment is an operator comment
holding an answer line for that `Q-n` (S-BA-015), and the element it set (the REQ part of `target`, or
for the Architect the artifact ID without `/C-n` or `@version`) is one of this run's requirements or
artifacts (S-BA-060, S-ARCH-058). Others are left out of the state and reported as `answer_unresolved`
(not a run failure: the owner-field check still verifies every answer at commit).

A question keeps the labels its comment showed, each with its option key (`options`), and for the Architect the ADR
it decides (`adr`). The comment relabels the options so that `a` is the recommended one (S-BA-014), and a later run
reads only the state and the comments after it, so without this map an answer `Q-n: a` could not be told from the
ADR's option a. resolve_answers() turns each bare answer line into the key it picked; build_input.py gives them to
the Architect, and validate_output.py refuses an ADR decided by that comment with another option.

The Architect (S-ARCH-058): its remaining work is its design candidates (S-ARCH-056), one entry each,
`{kind: design_candidate, items: [DC-n], plan_ref, status, candidate: {kind, title, drivers, depends_on,
touches}}`. The model lists them in `design_candidates[]`, each naming in `artifacts` the IDs this run
drafted for it (not on the artifact itself, whose fields all go into its file). A new one carries a
placeholder `new-k`, which base code replaces with the next DC-n after the highest on the ticket, in
`depends_on` too. An artifact claimed by two candidates, or not one of the run's, is refused. A candidate the output names that isn't on the ticket, or a listed
candidate (not merged, withdrawn or moved) the output drops, is refused with `candidate_invalid`. The
status comes from the drafts linked to the candidate: open without one, merged when the newest draft of
each of its artifacts is merged on main (build --product-dir --drafts-dir), else drafted; withdrawn when
the output gives a `withdrawn_reason`. Questions on design PRs and planned steps (`planned`, plan_ref)
wait for the planner and are not covered yet.

CLI:
  state_comment.py build  --validated F --facts F --agent A --ticket O/N#n --run-id R --staff-sha S --out F
                          [--product-dir D --drafts-dir D]   (the Architect: candidate status merged)
  state_comment.py render --state F [--main-comment 00-main.md] --out F <render_comment footer args>
"""
import argparse
import json
import os
import re

from jsonschema import Draft202012Validator

import previous_draft
from common import HarnessError, load_json, run_main, write_json
from render_comment import STAGE_LABELS, esc, hidden_block, ids, relabelled

STATE_TAG = "staff-state:v1"
STATE_BLOCK = re.compile(r"<!-- staff-state:v1\n(\{.*?\})\n-->", re.S)
ITEMS_BLOCK = re.compile(r"<!-- staff-items:v1\n(\{.*?\})\n-->", re.S)
ANSWER_LINE = re.compile(r"^(Q-[0-9]{1,6})(?: |: )([a-d])$")  # S-BA-014, as experience_harvest.ANSWER_LINE
ASSUMPTION_FIELD = re.compile(r"^assumptions\[(A-[0-9]{3,})\]")
NOT_IN_PATH = re.compile(r"[^A-Za-z0-9_.\[\]-]")   # the state schema's field pattern


def field_path(value):
    """An answer's field as the state stores it. The agents' schemas allow any short text, the state only a path:
    a character a path can't hold becomes _ (a compatible sign-off once read 'versions[2.9.0] compatible')."""
    return NOT_IN_PATH.sub("_", value if isinstance(value, str) else "")[:200] or "unknown"
CANDIDATE_ID = re.compile(r"DC-([0-9]{3,})")
PLACEHOLDER = re.compile(r"new-[0-9]{1,2}")
RUN_ID = re.compile(r"[0-9]{1,20}-[0-9]{1,4}")
CLOSED = {"merged", "withdrawn", "moved"}  # candidate statuses a run may leave out of its list
# Register entries `<agent>.state_bytes` (S-GEN-079, S-BA-061), starting values until the register exists.
MAX_STATE_BYTES = {"analyst": 40_000, "architect": 40_000}
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemas", "state.schema.json")
_VALIDATOR = None


def validator():
    global _VALIDATOR
    if _VALIDATOR is None:
        _VALIDATOR = Draft202012Validator(load_json(SCHEMA_PATH, "input_invalid"))
    return _VALIDATOR


def block_bytes(state):
    return len(hidden_block(STATE_TAG, state).encode("utf-8"))


def _json(rx, body):
    """Each block of one kind in a body, as dicts; a block that doesn't parse is skipped."""
    out = []
    for m in rx.finditer(body or ""):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(data, dict):
            out.append(data)
    return out


def is_own(comment, bot_login, bot_id=None):
    """Posted by the agent's own App: a Bot account with the App's login and, when known, its ID."""
    user = comment.get("user") or {}
    if user.get("type") != "Bot" or user.get("login") != bot_login:
        return False
    return bot_id is None or user.get("id") == bot_id


def is_operator(comment, operators):
    user = comment.get("user") or {}
    return user.get("type") == "User" and str(user.get("login", "")).lower() in operators


def comment_ref(ticket, comment):
    return f"{ticket} comment {comment['id']}"


def facts(comments, ticket, bot_login, operators, agent, bot_id=None):
    """What the ticket shows, as IDs. `questions`: every Q-n in the agent's own staff-items blocks, in
    posting order. `answers`: (Q-n, comment ref) for every operator answer line. `drafts`: every P-n the
    agent posted, with the element it holds and the block's run."""
    questions, answers, drafts, seen, batches = [], [], [], set(), set()
    for c in comments:
        body = c.get("body") or ""
        if is_own(c, bot_login, bot_id):
            for block in _json(ITEMS_BLOCK, body):
                if block.get("agent") != agent:
                    continue
                if block.get("questions"):
                    batches.add(block.get("run_id"))  # one question batch per run that posted questions
                for q in block.get("questions") or []:
                    qid = q.get("id") if isinstance(q, dict) else None
                    if isinstance(qid, str) and re.fullmatch(r"Q-[0-9]{1,6}", qid) and qid not in seen:
                        seen.add(qid)
                        questions.append(qid)
                for d in block.get("drafts") or []:
                    if isinstance(d, dict) and isinstance(d.get("id"), str) and isinstance(d.get("ref"), str):
                        drafts.append({"item": d["id"], "ids": [d["ref"]], "run_id": block.get("run_id")})
        elif is_operator(c, operators):
            for line in body.splitlines():
                m = ANSWER_LINE.match(line.strip())
                if m:
                    answers.append({"question": m.group(1), "comment": comment_ref(ticket, c)})
    return {"questions": questions, "answers": answers, "drafts": drafts, "question_batches": len(batches)}


def latest_valid(comments, bot_login, agent, ticket, bot_id=None):
    """(state, comment) of the state comment that counts, or (None, None)."""
    cap = MAX_STATE_BYTES[agent]
    for c in reversed(comments):
        if not is_own(c, bot_login, bot_id):
            continue
        if c.get("updated_at") and c.get("created_at") and c["updated_at"] != c["created_at"]:
            continue
        for state in _json(STATE_BLOCK, c.get("body") or ""):
            if state.get("agent") != agent or state.get("ticket") != ticket:
                continue
            if any(validator().iter_errors(state)) or block_bytes(state) > cap:
                continue
            return state, c
    return None, None


def _by_id(entries):
    return {e["id"]: e for e in entries}


def base_id(target):
    """REQ-012 for REQ-012/AC-003, ADR-045 for ADR-045/C-001, IF-001 for IF-001@2.3.0."""
    return re.split(r"[/@]", target or "", maxsplit=1)[0]


def run_elements(validated, agent):
    """This run's drafts: requirements for the Analyst, ARCH artifacts for the Architect."""
    key = "artifacts" if agent == "architect" else "requirements"
    return [r for r in validated.get(key) or [] if isinstance(r, dict) and isinstance(r.get("id"), str)]


def candidate_ids(validated, prior):
    """{output id: DC-n}: the DC-n named in the output, kept, and each placeholder given the next free one."""
    known = {e["items"][0] for e in prior.get("remaining") or [] if e.get("kind") == "design_candidate"}
    highest = max([int(CANDIDATE_ID.fullmatch(k).group(1)) for k in known if CANDIDATE_ID.fullmatch(k)] or [0])
    mapping = {k: k for k in known}
    seen = set()
    for c in validated.get("design_candidates") or []:
        cid = c.get("id")
        if cid in seen:
            raise HarnessError("candidate_invalid", f"design candidate {cid} listed twice")
        seen.add(cid)
        if isinstance(cid, str) and PLACEHOLDER.fullmatch(cid):
            highest += 1
            mapping[cid] = f"DC-{highest:03d}"
        elif cid not in known:
            raise HarnessError("candidate_invalid", f"design candidate {cid} is not on the ticket")
    return mapping


def link(mapping, cid):
    if cid is None:
        return None
    if cid not in mapping:
        raise HarnessError("candidate_invalid", f"unknown design candidate {cid}")
    return mapping[cid]


def candidates(validated, prior, drafts, mapping, on_main):
    """The Architect's remaining work: one entry per design candidate, in ticket order (S-ARCH-056, -058)."""
    prior_entries = [e for e in prior.get("remaining") or [] if e.get("kind") == "design_candidate"]
    if "design_candidates" not in validated:
        return list(prior.get("remaining") or [])
    given = {mapping[c["id"]]: c for c in validated["design_candidates"]}
    dropped = [e["items"][0] for e in prior_entries if e["status"] not in CLOSED and e["items"][0] not in given]
    if dropped:
        raise HarnessError("candidate_invalid", f"design candidate(s) dropped without withdrawal: {', '.join(dropped)}")
    newest = {}
    for d in drafts:  # in order, so the last draft of an element is its newest
        if d.get("candidate"):
            for element in d["ids"]:
                newest[(d["candidate"], element)] = d["run_id"]
    out, done = [], set()
    for cid in [e["items"][0] for e in prior_entries] + [k for k in given if k not in {e["items"][0] for e in prior_entries}]:
        if cid in done:
            continue
        done.add(cid)
        before = next((e for e in prior_entries if e["items"][0] == cid), None)
        c = given.get(cid)
        if c is None:  # merged, withdrawn or moved before: kept as it was
            out.append(before)
            continue
        detail = {"kind": c["kind"], "title": (c.get("title") or "")[:200],
                  "drivers": list(c.get("drivers") or []),
                  "depends_on": [link(mapping, x) for x in c.get("depends_on") or []],
                  "touches": list(c.get("touches") or [])}
        own = [(element, run) for (cand, element), run in newest.items() if cand == cid]
        if c.get("withdrawn_reason"):
            detail["withdrawn_reason"] = c["withdrawn_reason"][:500]
            status = "withdrawn"
        elif not own:
            status = "open"
        elif all(on_main(element, run) for element, run in own):
            status = "merged"
        else:
            status = "drafted"
        out.append({"kind": "design_candidate", "items": [cid],
                    "plan_ref": before.get("plan_ref") if before else None, "status": status, "candidate": detail})
    others = [e for e in prior.get("remaining") or [] if e.get("kind") != "design_candidate"]
    return out + others


def shown_options(q):
    """{adr?, options: {label: option key}} of a question as its comment shows it: the labels are relabelled so that
    `a` is the recommended option (render_comment.relabelled), so an answer's label is not an option key."""
    out = {"adr": q["adr"]} if q.get("adr") else {}
    try:
        shown = {label: o["id"] for label, o in relabelled(q)}
    except (KeyError, TypeError):
        shown = {}
    if shown:
        out["options"] = shown
    return out


def resolve_answers(comments, state, ticket, operators):
    """[{question, label, option, adr?, comment}] for every bare answer line in an operator comment whose question
    the state shows with its labels: what the operator picked, as the option's own key. For an ADR question
    `option` is that ADR's option key. A free-text answer, or a question without labels, resolves to nothing."""
    shown = {q["id"]: q for q in (state or {}).get("questions") or [] if isinstance(q, dict) and q.get("options")}
    out = []
    for c in comments:
        if not is_operator(c, operators):
            continue
        for line in (c.get("body") or "").splitlines():
            m = ANSWER_LINE.match(line.strip())
            q = shown.get(m.group(1)) if m else None
            if q and m.group(2) in q["options"]:
                out.append({"question": q["id"], "label": m.group(2), "option": q["options"][m.group(2)],
                            **({"adr": q["adr"]} if q.get("adr") else {}), "comment": comment_ref(ticket, c)})
    return out


def build(validated, ticket_facts, prior, agent, ticket, run_id, staff_sha, on_main=None):
    """(state, unresolved) for this run. `prior` is the previous valid state or None. `on_main(element,
    run_id)` tells whether that run's draft of the element is merged (the Architect's candidate status)."""
    prior = prior or {}
    on_main = on_main or (lambda element, run: False)
    answered = {(a["question"], a["comment"]) for a in ticket_facts["answers"]}
    answered_ids = {q for q, _ in answered}

    run_ids = {r["id"] for r in run_elements(validated, agent)}
    decisions, unresolved = list(prior.get("decisions_applied") or []), []
    for a in validated.get("answers_applied") or []:
        entry = {"question": a.get("question"), "target": a.get("target"), "field": field_path(a.get("field")),
                 "comment": a.get("comment_ref")}
        # The answer resolves in the cited comment, and the element it set is one of this run's
        # (S-BA-060, S-ARCH-058).
        if (entry["question"], entry["comment"]) in answered and base_id(entry["target"]) in run_ids:
            if entry not in decisions:
                decisions.append(entry)
        else:
            unresolved.append(entry["question"] or entry["target"])

    questions = _by_id(prior.get("questions") or [])
    for qid in ticket_facts["questions"]:
        questions.setdefault(qid, {"id": qid, "key": None, "blocks": [], "blocking": None, "status": "open"})
    for q in validated.get("questions") or []:
        questions[q["id"]] = {"id": q["id"], "key": q.get("key"), "blocks": list(q.get("blocks") or []),
                              "blocking": q.get("blocking"), "status": "open", **shown_options(q)}
    decided = {d["question"] for d in decisions}
    for q in questions.values():
        if q["id"] in answered_ids or q["id"] in decided:
            q["status"] = "answered"

    assumptions = _by_id(prior.get("assumptions") or [])
    for a in validated.get("assumptions") or []:
        assumptions.setdefault(a["id"], {"id": a["id"], "key": a.get("key"), "blocking": a.get("blocking"),
                                         "status": "open"})
    for d in decisions:
        m = ASSUMPTION_FIELD.match(d["field"] or "")
        if m and m.group(1) in assumptions:
            assumptions[m.group(1)]["status"] = "settled"

    mapping = candidate_ids(validated, prior) if agent == "architect" else {}
    drafts, keyed = [], set()
    for d in list(prior.get("drafts") or []) + ticket_facts["drafts"]:
        k = (d.get("item"), tuple(d["ids"]), d.get("run_id"))
        if k not in keyed and d.get("run_id"):
            keyed.add(k)
            if d.get("candidate") is None:  # a ticket fact: take the candidate from the prior state's draft
                same = next((p for p in prior.get("drafts") or [] if p["ids"] == d["ids"]
                             and p.get("run_id") == d.get("run_id") and p.get("candidate")), None)
                d = dict(d, candidate=same["candidate"]) if same else {k2: v for k2, v in d.items() if k2 != "candidate"}
            drafts.append(d)
    claimed = {}
    # A spec version drafted in this run (IF-n@x.y.z in spec_versions) is claimed through its interface record IF-n,
    # which the run drafts with it: the schema's arch_id allows the version, but drafts are tracked per artifact.
    versions = {f"{v.get('if_id')}@{v.get('version')}" for v in validated.get("spec_versions") or []
                if isinstance(v, dict)} if agent == "architect" else set()
    for c in validated.get("design_candidates") or [] if agent == "architect" else []:
        for element in c.get("artifacts") or []:
            if element in versions:
                element = base_id(element)
            if element in claimed:
                raise HarnessError("candidate_invalid", f"{element} is claimed by two design candidates")
            claimed[element] = mapping[c["id"]]
    elements = run_elements(validated, agent)
    stray = sorted(set(claimed) - {r["id"] for r in elements})
    if stray:
        raise HarnessError("candidate_invalid", f"design candidate artifacts not drafted in this run: {', '.join(stray)}")
    for r in elements:
        d = {"item": None, "ids": [r["id"]], "run_id": run_id}
        if r["id"] in claimed:
            d["candidate"] = claimed[r["id"]]
        drafts.append(d)

    if agent == "architect":
        remaining = candidates(validated, prior, drafts, mapping, on_main)
    else:
        remaining = validated["remaining"] if "remaining" in validated else list(prior.get("remaining") or [])

    batches = max(int(prior.get("question_batches") or 0), int(ticket_facts.get("question_batches") or 0))
    if validated.get("questions"):
        batches += 1  # this run's batch, not yet posted
    state = {"schema": STATE_TAG, "agent": agent, "ticket": ticket, "run_id": run_id, "staff_sha": staff_sha,
             "question_batches": batches,
             "decisions_applied": decisions, "questions": list(questions.values()),
             "assumptions": list(assumptions.values()), "remaining": remaining, "drafts": drafts}
    check(state, ticket_facts)
    return state, sorted(set(u for u in unresolved if u))


def check(state, ticket_facts):
    """The question check and the size cap (S-GEN-082), then the schema."""
    listed = {q["id"] for q in state["questions"]}
    missing = [q for q in ticket_facts["questions"] if q not in listed]
    if missing:
        raise HarnessError("state_question_missing", f"{len(missing)} posted question(s) not in the state")
    errors = sorted(validator().iter_errors(state), key=lambda e: list(e.absolute_path))
    if errors:
        raise HarnessError("render_failed", f"state block invalid at {list(errors[0].absolute_path)}")
    size, cap = block_bytes(state), MAX_STATE_BYTES[state["agent"]]
    if size > cap:
        raise HarnessError("state_too_large", f"limit_key {state['agent']}.state_bytes: {size} > {cap}")


def fill_items(state, main_comment):
    """Gives this run's drafts the P-n its main comment's staff-items block numbered them with."""
    numbered = {}
    for block in _json(ITEMS_BLOCK, main_comment):
        for d in block.get("drafts") or []:
            if isinstance(d, dict) and block.get("run_id") == state["run_id"]:
                numbered[d.get("ref")] = d.get("id")
    for d in state["drafts"]:
        if d["item"] is None and d["run_id"] == state["run_id"]:
            d["item"] = numbered.get(d["ids"][0])
    return state


def render(state, args):
    open_q = [q["id"] for q in state["questions"] if q["status"] == "open"]
    open_a = [a["id"] for a in state["assumptions"] if a["status"] == "open"]
    title = state["agent"].capitalize()
    out = [f"### {title}: state", "",
           "The next run reads this comment and the comments after it, not the whole thread (S-GEN-082).", "",
           f"- Decisions applied: {len(state['decisions_applied'])}",
           f"- Open questions: {ids(open_q)}",
           f"- Open assumptions: {ids(open_a)}",
           f"- Drafts: {len(state['drafts'])}",
           f"- Question batches posted: {state['question_batches']}"]
    if state["remaining"]:
        out += ["", "#### Remaining work", ""]
        for n, r in enumerate(state["remaining"], start=1):
            line = f"{n}. {esc(r['kind'])} ({esc(r['status'])}): {ids(r['items'])}"
            c = r.get("candidate")
            if c:
                line += f", {esc(c['kind'])}: {esc(c['title'])}"
                if c.get("withdrawn_reason"):
                    line += f" (withdrawn: {esc(c['withdrawn_reason'])})"
            out.append(line)
    label = STAGE_LABELS.get(args.stage, STAGE_LABELS[1])
    out += ["", "---", f"Staff-Run-Id: {args.run_id}  ",
            f"Stage: {args.stage} ({label}) · Model: {args.model} · Staff commit: {args.staff_sha}  ",
            f"Run: {args.run_url}" if args.run_url else "Run: n/a", "", hidden_block(STATE_TAG, state)]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--validated", required=True)
    b.add_argument("--facts", required=True, help="build_input.py --facts-out: {facts, prior_state}")
    b.add_argument("--agent", choices=sorted(MAX_STATE_BYTES), required=True)
    b.add_argument("--ticket", required=True)
    b.add_argument("--run-id", required=True)
    b.add_argument("--staff-sha", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--product-dir", help="the product checkout on main")
    b.add_argument("--drafts-dir", help="previous_draft.py attach-state --dir: <run_id>/validated.json")
    r = sub.add_parser("render")
    r.add_argument("--state", required=True)
    r.add_argument("--main-comment", help="this run's rendered main comment, for its draft items P-n")
    r.add_argument("--out", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--run-url", default="")
    r.add_argument("--stage", type=int, default=1)
    r.add_argument("--model", required=True)
    r.add_argument("--staff-sha", required=True)
    args = ap.parse_args()
    if args.cmd == "build":
        given = load_json(args.facts, "input_invalid")
        on_main = None
        if args.product_dir and args.drafts_dir:
            def on_main(element, run):
                path = os.path.join(args.drafts_dir, run, "validated.json")
                if not RUN_ID.fullmatch(run or "") or not os.path.isfile(path):
                    return False  # without the draft, a candidate stays drafted
                draft = previous_draft.draft_of(load_json(path, "artifact_missing"), element)
                return previous_draft.merged_on_main(args.product_dir, element, draft)
        state, unresolved = build(load_json(args.validated, "artifact_missing"), given["facts"],
                                  given.get("prior_state"), args.agent, args.ticket, args.run_id, args.staff_sha,
                                  on_main)
        write_json(args.out, {"state": state, "unresolved": unresolved})
        print(f"state: {block_bytes(state)} bytes, {len(state['questions'])} questions, "
              f"{len(unresolved)} unresolved decision(s)")
    else:
        state = load_json(args.state, "artifact_missing")["state"]
        if args.main_comment:
            with open(args.main_comment, encoding="utf-8") as fh:
                fill_items(state, fh.read())
        check(state, {"questions": []})
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(render(state, args))
        print(args.out)


if __name__ == "__main__":
    run_main(main)
