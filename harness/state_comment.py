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
holding an answer line for that `Q-n` (S-BA-015), and the requirement it set (the REQ part of
`target`) is one of this run's requirements (S-BA-060). Others are left out of the state and reported as
`answer_unresolved` (not a run failure: the owner-field check still verifies every answer at commit).

CLI:
  state_comment.py build  --validated F --facts F --agent A --ticket O/N#n --run-id R --staff-sha S --out F
  state_comment.py render --state F [--main-comment 00-main.md] --out F <render_comment footer args>
"""
import argparse
import json
import os
import re

from jsonschema import Draft202012Validator

from common import HarnessError, load_json, run_main, write_json
from render_comment import STAGE_LABELS, esc, hidden_block, ids

STATE_TAG = "staff-state:v1"
STATE_BLOCK = re.compile(r"<!-- staff-state:v1\n(\{.*?\})\n-->", re.S)
ITEMS_BLOCK = re.compile(r"<!-- staff-items:v1\n(\{.*?\})\n-->", re.S)
ANSWER_LINE = re.compile(r"^(Q-[0-9]{1,6})(?: |: )([a-d])$")  # S-BA-014, as experience_harvest.ANSWER_LINE
ASSUMPTION_FIELD = re.compile(r"^assumptions\[(A-[0-9]{3,})\]")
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


def build(validated, ticket_facts, prior, agent, ticket, run_id, staff_sha):
    """(state, unresolved) for this run. `prior` is the previous valid state or None."""
    prior = prior or {}
    answered = {(a["question"], a["comment"]) for a in ticket_facts["answers"]}
    answered_ids = {q for q, _ in answered}

    run_reqs = {r.get("id") for r in validated.get("requirements") or [] if isinstance(r, dict)}
    decisions, unresolved = list(prior.get("decisions_applied") or []), []
    for a in validated.get("answers_applied") or []:
        entry = {"question": a.get("question"), "target": a.get("target"), "field": a.get("field"),
                 "comment": a.get("comment_ref")}
        # S-BA-060: the answer resolves in the cited comment, and the requirement it set is one of this run's.
        req = (entry["target"] or "").split("/")[0]
        if (entry["question"], entry["comment"]) in answered and req in run_reqs:
            if entry not in decisions:
                decisions.append(entry)
        else:
            unresolved.append(entry["question"] or entry["target"])

    questions = _by_id(prior.get("questions") or [])
    for qid in ticket_facts["questions"]:
        questions.setdefault(qid, {"id": qid, "key": None, "blocks": [], "blocking": None, "status": "open"})
    for q in validated.get("questions") or []:
        questions[q["id"]] = {"id": q["id"], "key": q.get("key"), "blocks": list(q.get("blocks") or []),
                              "blocking": q.get("blocking"), "status": "open"}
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

    remaining = validated["remaining"] if "remaining" in validated else list(prior.get("remaining") or [])

    drafts, keyed = [], set()
    for d in list(prior.get("drafts") or []) + ticket_facts["drafts"]:
        k = (d.get("item"), tuple(d["ids"]), d.get("run_id"))
        if k not in keyed and d.get("run_id"):
            keyed.add(k)
            drafts.append(d)
    for r in validated.get("requirements") or []:
        drafts.append({"item": None, "ids": [r["id"]], "run_id": run_id})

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
            out.append(f"{n}. {esc(r['kind'])} ({esc(r['status'])}): {ids(r['items'])}")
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
        state, unresolved = build(load_json(args.validated, "artifact_missing"), given["facts"],
                                  given.get("prior_state"), args.agent, args.ticket, args.run_id, args.staff_sha)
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
