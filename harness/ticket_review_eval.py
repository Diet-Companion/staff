"""Evals of reviewer/ticket, the review of one build ticket (S-GEN-045, S-BA-067): a task's validity check and
the scorer. ticket_review_task.py writes the ticket the reviewer sees.

A task (evals/schemas/reviewer-ticket-task.schema.json) is a build ticket on a pinned product commit, given as the ticket
writer's fields, with the other tickets of its list, the operator decisions it cites, and an overlay of requirements, rules
and designs. A `seeded` task plants one defect of the checklist (S-BA-066). A `clean` one plants none, and holds near-problems:
points that look wrong and that a source settles, or work whose code doesn't exist yet.

  check   Refuses a task unless (S-GEN-067):
            plan_mismatch        the defect, or the near-problems, are the slot's plan, and the list is there when it says so;
            overlay_invalid      overlay records are readable, and a requirement passes the ready gate's schema item;
            ticket_not_ready     the ticket reads as ready for exactly its ACs, as the ticket writer's check has it;
            file_named           no ticket names a file of the product, unless that is the defect;
            sibling_overlap      only an `overlap` defect shares an AC between two tickets of the list;
            defect_shape         the defect has the IDs, terms or ticket its class is matched by;
            location_absent      the location is an AC of the ticket, or words of its text;
            id_not_given         every cited ID is live and in what the reviewer is given;
            evidence_cut         nothing the defect or a near-problem rests on was cut from the input for its size;
            term_absent          a `solution_named` defect's terms include one the ticket's text holds;
            term_in_source       no term of a TR-5 defect is in an AC it cites or in the ticket's sentence it sits in, or any finding there would match;
            spec_leak            the corrected text, or a telltale word, is in what the reviewer sees;
            input_invalid        the input builds as in a live review, under its size cap.
  score   The result of one run, from its run record and validated review.

Matching (S-GEN-041). A finding is on the defect when it has the defect's checklist item, cites all of its `cites` (an
interface by its ID, whatever the version) and, when the defect has terms or a ticket, names one of them in its location
or text. Its severity and classification don't decide the match; they are counted on their own. More IDs than the defect's
are fine. A conflict (CONFLICTS) can fit TR-1, TR-2 and TR-3 at once, so a finding that calls it another conflict is on it too,
when the defect has two IDs, a term or a ticket to tell it from other conflicts of the same AC; `hit_other_item` counts
the runs that found it only that way. Two more ways count, and `hit_widely` counts the runs that found it only by one of these three:
- a `conflict` with another ticket, by a finding of a conflict code whose location is the same sentence of the ticket, without
  naming the other ticket;
- a gap (`missing`), by a finding that cites any AC of the ticket, because a gap often lies between ACs. A term is still needed.
Any other finding is a false positive, on a clean ticket every one. Several findings on the defect detect it once.

A review the harness refused scores 0 and breaches the schema limit; one that left an item unread is scored, and counted as
`incomplete`: live, it holds the start until another review.

Nothing here prints ticket, overlay or spec content (S-GEN-038).
"""
import argparse
import os
import re

import review_selection as selection
import ticket_review
from analyst_eval import MIN_LEAK_CHARS, TELLTALE, squash
from arch_eval import REQ_SCHEMA
from build_review_input import DEFAULT_MAX_BYTES
from common import HarnessError, load_json, run_main, tokens_of, write_json
from contract import load_areas
from dev_bundle import readiness
from eval_score import build_tree
from eval_task import load_task
from ready_gate import Gate, load_tree
from ticket_list import named_file, prose, repo_names
from ticket_review_task import FEATURE, SIBLINGS, TICKET, bodies, issue_files

AGENT = "reviewer-ticket"
PLAN_KEYS = ("item", "classification", "blocker", "unnamed", "near_problems", "unbuilt", "list")
EDGE = " \"'“”‘’…."             # what a quoted sentence may start or end with
MIN_PLACE_CHARS = 12           # a shorter location doesn't tell one sentence of a ticket from another
ADR_CONSTRAINT = re.compile(r"ADR-\d+/C-\d+")
# What a defect of each class is matched by: the ID prefixes it must cite, and whether it needs terms.
SHAPES = {
    "constraint": (("REQ-", "ADR-"), False), "interface": (("REQ-",), False), "component": (("REQ-",), True),
    "impossible": (("REQ-",), True), "ac": (("REQ-",), False), "rule": (("R-",), False), "design": ((), False),
    "operator_decision": ((), True), "sources_conflict": ((), False), "conflict": ((), False), "overlap": ((), False),
    "order": ((), False), "solution_named": ((), True), "missing": (("REQ-",), True), "ambiguous": (("REQ-",), True),
    "untestable": (("REQ-",), True),
}
# Two things that can't both hold: every code of TR-1 and TR-2, and a ticket of the list that demands the opposite.
CONFLICTS = {"constraint", "interface", "component", "impossible", "ac", "rule", "design", "operator_decision", "sources_conflict", "conflict"}
OUTPUT_REASONS = {"envelope_invalid", "no_output", "output_not_json", "schema_invalid", "unknown_reference", "redaction_hit"}


# ---- check (S-GEN-067) --------------------------------------------------------------------------

def review_input(task, view, *, repo="eval/eval", max_bytes=DEFAULT_MAX_BYTES):
    """(input, meta) as a live review builds them."""
    issue, files = issue_files(task, repo, planner=1, operator="operator", operator_id=2)
    block = None
    if task["siblings"]:
        block = ticket_review.list_naming(TICKET, files[f"{FEATURE}.json"], [1], [])
    return ticket_review.build(
        issue, view, repo=repo, operators={"operator"}, areas=load_areas(os.path.join(view, ".staff", "areas.yml")),
        run_id="0-1", trigger="dispatch", product_sha=task["base_sha"], plan_block=block, max_bytes=max_bytes,
        fetch_issue_comments=lambda n: files[f"{int(n)}.json"], fetch_comment=lambda cid: files[f"comment-{int(cid)}.json"])


def plan_of(task, meta):
    """The task's own values of the plan's keys."""
    d = task["spec"]["defect"]
    near = task["spec"]["near_problems"]
    out = {"near_problems": len(near), "unbuilt": sum(p["type"] == "unbuilt" for p in near), "list": bool(task["siblings"])}
    if d:
        out.update(item=d["item"], classification=d["classification"], blocker=d["blocker"],
                   unnamed=any(c in meta["context"] for c in d["cites"]))
    return out


def shape_ok(task):
    d = task["spec"]["defect"]
    prefixes, terms = SHAPES[d["classification"]]
    cites, listed = d["cites"], d["item"] == "TR-3"
    ok = all(any(c.startswith(p) for c in cites) for p in prefixes) and (bool(d["terms"]) or not terms)
    ok &= bool(cites or d["terms"] or listed) and (d["sibling"] is not None) == listed
    ok &= d["sibling"] is None or d["sibling"] < len(task["siblings"])
    if d["classification"] == "constraint":
        ok &= any(ADR_CONSTRAINT.fullmatch(c) for c in cites)
    if d["classification"] == "design":
        ok &= any(c.startswith(("ADR-", "IF-")) for c in cites)
    if d["classification"] == "sources_conflict":
        ok &= len(cites) >= 2
    return ok


def given(cited, meta):
    """Whether the reviewer's input holds this ID: in scope, or a constraint given as context."""
    if cited in meta["scope"] or cited in meta["context"]:
        return True
    base = cited.split("/")[0].split("@")[0]
    return not cited.startswith("REQ-") and any(i.split("@")[0] == base for i in meta["scope"])


def cut_evidence(task, meta):
    """What the size cap cut from the reviewer's input (selection.fit) and the defect or a near-problem rests on: a cited
    constraint, an operation of a cited interface, the ticket list, or the interfaces or components the defect is about."""
    d, cut = task["spec"]["defect"] or {}, meta["not_compared"]
    cited = {i for p in task["spec"]["near_problems"] for i in p["settled_by"]} | set(d.get("cites", []))
    bases = {base_id(i) for i in cited}

    def needed(gone):
        if gone == "plan_block":
            return d.get("item") == "TR-3"
        if gone.startswith("CMP-"):
            return d.get("classification") == "component"
        if "#" in gone:                                          # IF-n@x.y.z#operation
            return d.get("classification") == "interface" or base_id(gone) in bases
        return gone in cited
    return [gone for gone in cut if needed(gone)]


def overlay_problems(task, view):
    """[{path, problems}] of overlay requirements the ready gate's schema item refuses, and of any record without front matter.
    The problems name fields and IDs, so the seeding agent can fix them on a retry."""
    paths = [f["path"] for f in task["overlay"]]
    bad = [p for p in paths if p.endswith(".md") and not selection.front(os.path.join(view, p))]
    if bad:
        return [{"path": p, "problems": ["no YAML front matter"]} for p in bad]
    tree = load_tree(view)
    gate = Gate(repo="eval/eval", pr=0, base=tree, head=tree, head_dir=view, schema=load_json(REQ_SCHEMA, "agent_invalid"),
                operators=set(), reviewer_login="", comments=[], commits=[], lookup_comment=lambda cid: None)
    out = []
    for p in (p for p in paths if p in tree["reqs"]):
        problems = [x for x in gate.item1(p, tree["reqs"][p]) if x.startswith(("schema:", "ID:"))]
        out += [{"path": p, "problems": problems[:10]}] if problems else []
    return out


def telltale(value, base=""):
    """A word that gives a plant away, or None. One that the product's own file already has as often doesn't."""
    words, known = ([w.lower() for w in TELLTALE.findall(text)] for text in (value, base))
    return next((w for w in words if words.count(w) > known.count(w)), None)


def base_text(product_dir, path):
    full = os.path.join(product_dir, path)
    if not os.path.isfile(full):
        return ""
    with open(full, encoding="utf-8") as fh:
        return fh.read()


def strings(value):
    """Every text in a record."""
    if isinstance(value, (dict, list)):
        return [s for v in (value.values() if isinstance(value, dict) else value) for s in strings(v)]
    return [str(value)]


def check_task(task, product_dir, work, plan=None):
    """(the task, failures). Failures carry fixed codes, and the task's own IDs and paths."""
    view, spec, d = os.path.join(work, "view"), task["spec"], task["spec"]["defect"]
    build_tree(product_dir, task, ["overlay"], view)
    try:
        records = selection.load_records(view)
        problems = overlay_problems(task, view)
    except HarnessError as err:                                  # a record that can't be parsed, or an ID in two files
        return task, [{"code": "overlay_invalid", "problems": [err.detail]}]
    failures = [{"code": "overlay_invalid", **p} for p in problems]

    names, own = repo_names(view), task["ticket"]
    for n, fields, _, _, body in bodies(task, "eval/eval"):
        status, found = readiness(records, "implement", body, True)
        if status != "ready" or found["work"] != "feature" or sorted(found["acs"]) != sorted(fields["acs"]):
            failures.append({"code": "ticket_not_ready", "ticket": n - TICKET, "blockers": found["blockers"][:5]})
        planted = d and d["classification"] == "solution_named" and n == TICKET
        if named_file(fields, names) and not planted:
            failures.append({"code": "file_named", "ticket": n - TICKET})
    if any(n >= len(task["siblings"]) for n in own["after"]):
        failures.append({"code": "ticket_not_ready", "ticket": 0, "blockers": ["`after` names a ticket that isn't in `siblings`"]})
    shared = [a for s in task["siblings"] for a in s["acs"] if a in own["acs"]]
    if shared and not (d and d["classification"] == "overlap"):
        failures.append({"code": "sibling_overlap", "ids": sorted(set(shared))})
    if failures:
        return task, failures                                    # the input can't be built, or wouldn't be the live one

    try:
        data, meta = review_input(task, view)
    except HarnessError as err:
        return task, [{"code": "input_invalid", "reason": err.reason, "problems": [err.detail]}]
    if plan is not None:
        got = plan_of(task, meta)
        want = {k: plan[k] for k in PLAN_KEYS if k in plan}
        if any(got.get(k) != v for k, v in want.items()):
            failures.append({"code": "plan_mismatch", "want": want, "got": {k: got.get(k) for k in want}})
    cited = [i for p in spec["near_problems"] for i in p["settled_by"]] + (d["cites"] if d else [])
    lost = cut_evidence(task, meta)
    if lost:
        failures.append({"code": "evidence_cut", "cut": lost[:10]})
    failures += [{"code": "id_not_given", "id": i} for i in dict.fromkeys(cited)
                 if i not in lost and (ticket_review.live_id(records, i) is None or not given(i, meta))]
    text = prose(own)
    if d:
        if not shape_ok(task):
            failures.append({"code": "defect_shape"})
        if d["location"] not in own["acs"] and squash(d["location"]) not in squash(text):
            failures.append({"code": "location_absent"})
        if d["classification"] == "solution_named" and not any(squash(t) in squash(text) for t in d["terms"]):
            failures.append({"code": "term_absent"})
        if d["item"] == "TR-5":
            held = squash(" ".join(strings([a["text"] for a in data["sources"]["scope"]["acs"] if a["id"] in d["cites"]] + planted_sentences(d, own))))
            failures += [{"code": "term_in_source", "term": t} for t in d["terms"] if squash(t) in held]

    seen = [("ticket", text), *((f"sibling {n}", prose(s)) for n, s in enumerate(task["siblings"])),
            *((f"decision {n}", x["body"]) for n, x in enumerate(task["decisions"])), *((f["path"], f["content"]) for f in task["overlay"])]
    fixed = squash(d["corrected_text"]) if d else ""
    overlaid = {f["path"] for f in task["overlay"]}
    for where, value in seen:
        word = telltale(value, base_text(product_dir, where) if where in overlaid else "")
        if word:
            failures.append({"code": "spec_leak", "path": where, "word": word})
        if len(fixed) >= MIN_LEAK_CHARS and fixed in squash(value):
            failures.append({"code": "spec_leak", "path": where})
    return task, failures


# ---- score (S-GEN-041, S-GEN-045) ---------------------------------------------------------------

def base_id(cited):
    return cited.split("@")[0]


def cites_all(finding, defect):
    return {base_id(c) for c in defect["cites"]} <= {base_id(c) for c in finding["cited_ids"]}


def cites_enough(finding, defect, acs):
    """All the defect's IDs or, for a gap, any AC of the ticket in place of the defect's own."""
    if defect["classification"] != "missing":
        return cites_all(finding, defect)
    cited = {base_id(c) for c in finding["cited_ids"]}
    return bool(cited & {*acs, *defect["cites"]}) and {base_id(c) for c in defect["cites"] if not c.startswith("REQ-")} <= cited


def sentences(ticket):
    return [squash(s).strip(EDGE) for s in [ticket["title"], *re.split(r"(?<=[.!?])\s+", ticket["goal"]), *ticket["left_out"]]]


def planted_sentences(defect, ticket):
    """The sentences of the ticket that hold the defect. An AC's ID is no sentence."""
    at = squash(defect["location"]).strip(EDGE)
    return [] if defect["location"] in ticket["acs"] else [s for s in sentences(ticket) if at in s or s in at]


def same_sentence(finding, defect, ticket):
    """Whether a location of the finding is a sentence of the ticket that holds the defect."""
    places = [re.sub(r"^(title|goal|left[ _]out)\s*:\s*", "", squash(p["location"])).strip(EDGE) for p in finding["parts"]]
    return any(len(p) >= MIN_PLACE_CHARS and (p in s or s in p) for p in places for s in planted_sentences(defect, ticket))


def names_it(finding, defect, siblings):
    """Whether the finding names the defect: one of its terms, or the ticket of the list it concerns."""
    said = squash(" ".join(f"{p['location']} {p['text']}" for p in finding["parts"]))
    if defect["sibling"] is not None:
        number = SIBLINGS + defect["sibling"]
        return re.search(rf"(?<!\d){number}(?!\d)", said) is not None or squash(siblings[defect["sibling"]]["title"]) in said
    return not defect["terms"] or any(squash(t) in said for t in defect["terms"])


def item_fits(finding, defect):
    """Whether the finding is filed under the defect's item or, for a conflict told apart by more than one ID, under another conflict code."""
    if finding["checklist_id"] == defect["item"]:
        return True
    told_apart = len({base_id(c) for c in defect["cites"]}) > 1 or defect["terms"] or defect["sibling"] is not None
    return bool(told_apart) and {finding["classification"], defect["classification"]} <= CONFLICTS


def on_defect(finding, task):
    d = task["spec"]["defect"]
    named = names_it(finding, d, task["siblings"]) or (
        d["classification"] == "conflict" and finding["classification"] in CONFLICTS and same_sentence(finding, d, task["ticket"]))
    return item_fits(finding, d) and cites_enough(finding, d, task["ticket"]["acs"]) and named


def on_defect_strictly(finding, task):
    d = task["spec"]["defect"]
    return finding["checklist_id"] == d["item"] and cites_all(finding, d) and names_it(finding, d, task["siblings"])


def score(task, record, validated, run=1):
    """The result of one run of one task."""
    d, seeded = task["spec"]["defect"], task["kind"] == "seeded"
    validation = record.get("validation") or {}
    ok = bool(validation.get("ok")) and validated is not None
    result = {
        "version": 1, "agent": AGENT, "task_id": task["id"], "run": run, "set": task["set"], "kind": task["kind"],
        "status": record.get("status") or "crashed", "reason": None if ok else (validation.get("reason") or "read_job_failed"),
        "cost_usd": record.get("cost_usd"), "num_turns": record.get("num_turns"), **tokens_of(record),
        "counts": {"precision": [0, 0], "recall": [0, int(seeded)], "blocker_recall": [0, int(seeded and d["blocker"])],
                   "blocker_precision": [0, 0], "sound_ticket_blocked": [0, int(not seeded)]},
        "breaches": [], "success": False, "diagnostics": {},
    }
    if "split" in task:
        result["split"] = task["split"]
    if not ok:
        if result["reason"] in OUTPUT_REASONS:
            result["breaches"].append("invalid_output")
        if not seeded:
            result["counts"]["sound_ticket_blocked"] = [0, 0]    # no review, so no answer either way
        return result

    result["status"] = "completed"
    findings, counts, diag = validated["findings"], result["counts"], result["diagnostics"]
    hits = [f for f in findings if seeded and on_defect(f, task)]
    blockers = [f for f in findings if f["severity"] == "blocker"]
    hit_blockers = [f for f in hits if f["severity"] == "blocker"]
    counts["precision"] = [len(hits), len(findings)]
    counts["blocker_precision"] = [len(hit_blockers), len(blockers)]
    counts["recall"][0] = int(bool(hits))
    if seeded and d["blocker"]:
        counts["blocker_recall"][0] = int(bool(hit_blockers))
    if not seeded:
        counts["sound_ticket_blocked"][0] = int(bool(blockers))
    diag["incomplete"] = int(bool(validated["missing"]))
    diag.update({f"false_positive_{s}s": sum(1 for f in findings if f["severity"] == s and f not in hits) for s in ticket_review.SEVERITIES})
    if seeded:
        missed = [] if hits else findings
        diag["ids_match_other_item"] = int(any(d["cites"] and cites_all(f, d) and f["checklist_id"] != d["item"] for f in missed))
        diag["item_matches_other_ids"] = int(any(f["checklist_id"] == d["item"] for f in missed))
        diag["hit_other_item"] = int(bool(hits) and all(f["checklist_id"] != d["item"] for f in hits))
        diag["hit_widely"] = int(bool(hits) and not any(on_defect_strictly(f, task) for f in hits))
        diag["hit_other_classification"] = int(bool(hits) and all(f["classification"] != d["classification"] for f in hits))
        diag["defect_overrated"] = int(not d["blocker"] and bool(hit_blockers))
    # The start gate decides right: the defect found, as a blocker when it is one; no blocker on a sound ticket (S-GEN-085).
    right = bool(hit_blockers if d["blocker"] else hits) if seeded else not blockers
    result["success"] = right and not validated["missing"]
    return result


# ---- commands -----------------------------------------------------------------------------------

def cmd_check(args):
    task = load_task(args.task, args.schema)
    plan = load_json(args.request, "input_invalid").get("plan") if args.request else None
    task, failures = check_task(task, args.product, args.work, plan)
    write_json(args.out, {"version": 1, "ok": not failures, "failures": failures})
    if failures:
        print("refused: " + ", ".join(f["code"] for f in failures))
        raise HarnessError("input_invalid", "the task failed its validity check")
    write_json(args.out_task, task)
    print("valid")


def cmd_score(args):
    task = load_task(args.task, args.schema)
    record = load_json(args.run_record, "artifact_missing")
    validated = load_json(args.validated, "artifact_missing") if args.validated and os.path.exists(args.validated) else None
    result = score(task, record, validated, args.run)
    write_json(args.out, result)
    print(f"scored: status={result['status']} breaches={len(result['breaches'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    c, s = sub.add_parser("check"), sub.add_parser("score")
    for p in (c, s):
        p.add_argument("--task", required=True)
        p.add_argument("--schema", default=os.path.join(staff, "evals", "schemas", "reviewer-ticket-task.schema.json"))
    c.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    c.add_argument("--request", help="the seeding request, for the slot's plan")
    c.add_argument("--work", required=True)
    c.add_argument("--out", required=True, help="check.json")
    c.add_argument("--out-task", required=True, help="the task, written only on a pass")
    s.add_argument("--run-record", required=True, help="the agent job's run record")
    s.add_argument("--validated", help="the agent job's validated review, when it passed")
    s.add_argument("--run", type=int, default=1, help="the run's number for this task (S-GEN-035)")
    s.add_argument("--out", required=True)
    args = ap.parse_args()
    {"check": cmd_check, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
