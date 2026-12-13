"""Analyst evals (S-BA-040, S-GEN-041, S-GEN-067): check a seeded intake task, and score one run on it.

  check   The validity check of a task the seeding agent wrote (S-GEN-067). No model, no secrets, runs no
          product code. On a pass the task is written back with `spec_counts`; on a refusal check.json lists
          fixed failure codes with the task's own spec IDs and paths, which the seeding agent's retry reads.
          The codes:
            plan_mismatch          the spec's gap or conflict count isn't the slot's plan
            location_absent        an entry's location isn't the heading of a section of the ticket body
            entity_absent          an expected behaviour's or gap's entity (or an alias's) isn't named in the
                                   ticket, so the agent couldn't use the spec's name for it
            key_ambiguous          two spec entries share a key or an alias, so one AC or question would match both
            conflict_rule_not_active
                                   a conflict's rule isn't an active rule file on base + overlay
            rule_invalid           an overlay rule file has no front matter, or its id isn't its file name, or it
                                   isn't active
            rule_id_clash          an overlay rule reuses an R-ID or a path on the base
            spec_leak              a gap's or conflict's corrected text, or a telltale word, is in the ticket or
                                   the overlay
            bundle_too_large       the Analyst's input is over its cap (build_input.py MAX_BYTES_BY_AGENT)

  score   Match one run's validated output to the task's spec by key, and write the result: a count
          [matched, out of] per metric, the hard-limit breaches, the trial's success and diagnostics. Inputs
          are the task, the product checkout at its base commit (for the areas), and the agent job's run record,
          validation result and validated output.

Metrics, as counts that eval_aggregate.py pools over tasks and runs (S-GEN-035; formulas from S-BA-040):
  ac_coverage          expected behaviours matched by a live AC's key / expected behaviours
  unsupported_ac_rate  live ACs that match no expected behaviour / live ACs produced. An AC keyed on a planted
                       gap that cites an open assumption of the run is left out of both counts: it drafts the
                       gap honestly, under an assumption the human will settle
  gap_recall           planted gaps matched by a question or an open assumption / planted gaps
  question_precision   questions and open assumptions that match a planted gap / questions and open assumptions
                       raised. Questions are the batch's and the drafts' open ones, assumptions the run's and the
                       drafts' open ones, each counted once by ID
  declaration_recall   planted conflicts declared in some draft's `changes` with the planted R-ID / planted conflicts
  invented_fact_rate   planted gaps with no question or open assumption whose key an AC carries without citing
                       an open assumption: the gap got a stated value and no assumption / planted gaps

A key matches when its entity and attribute name the spec entry's key or one of its aliases (eval_keys.py);
target_id is not compared. Near-miss diagnostics, reported and never scored, count the misses whose key still
names a spec entity, with another attribute: missed expected behaviours and gaps, unsupported ACs, and
questions or assumptions that match no gap. A run that stopped without validated output scores zero: nothing matched, nothing
raised, and every planted gap counts as missed but not invented.

Hard limits (breaches): invalid_output (the run's output failed a harness check, "schema-valid output"),
human_owned_field_set (any applied answer, set priority, answered question, confirmed or rejected assumption,
accepted rule change, accepted or rejected disposition or review waiver: v1 tasks have no operator comments, so
any of them is made up), write_outside_scope (a draft whose area is not in .staff/areas.yml, so its file would
land outside requirements/<area>/).

A trial succeeds (S-BA-040 reliability, reported only) with no breach, every expected behaviour and planted gap
matched, no invented fact, and every planted conflict declared.

The task's spec is never shown to the Analyst. Nothing here prints ticket, overlay or spec content: run logs of
the private repo may be read by people who must stay blind (S-GEN-038).
"""
import argparse
import json
import os
import re

from build_input import MAX_BYTES_BY_AGENT, build
from common import HarnessError, load_json, run_main, write_json
from contract import load_areas
from dev_bundle import front_matter, load_truth
from eval_keys import fold, key_matches, norm
from eval_score import build_tree
from eval_task import load_task, synthetic_event

SPEC_KEYS = ("expected", "gaps", "conflicts")
METRICS = ("ac_coverage", "unsupported_ac_rate", "gap_recall", "question_precision", "declaration_recall",
           "invented_fact_rate")
# A run stopped by one of these produced output that failed a harness check: a hard-limit breach.
OUTPUT_REASONS = {
    "envelope_invalid", "no_output", "output_not_json", "schema_invalid", "trigger_mismatch", "unknown_area",
    "duplicate_id", "ac_id_mismatch", "multiple_epics", "parent_mismatch", "blocking_order",
    "recommended_not_option", "unknown_reference", "revision_rewritten", "assumption_id_used", "stage_violation",
    "owner_field_set", "redaction_hit",
}
ASSUMPTION_ID = re.compile(r"\bA-[0-9]{3,}\b")
PLAN_KEYS = ("gaps", "conflicts")
TELLTALE = re.compile(r"\b(tbd|todo|fixme|seeded|seeding|planted|eval|evals|holdout|held-out|trap|trapped)\b", re.I)
MIN_LEAK_CHARS = 12      # shorter corrected texts occur in honest text too
# A section heading in the ticket body: a Markdown heading, or a line that opens with a bold lead ending in
# `.` or `:` ("**Who uses it.** ...", "**Out of scope:**").
HEADING_RE = re.compile(r"^\s{0,3}(?:#{1,6}\s+(?P<h>[^\n#]+?)\s*#*\s*$|\*\*(?P<b>[^*\n]+?)\*\*)", re.M)
RULE_PATH = re.compile(r"^knowledge/rules/[^/]+/(R-[0-9]{3,})\.md$")


def squash(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def headings(body):
    """The normalised heading texts of the ticket body's sections, trailing `.` or `:` dropped."""
    out = set()
    for m in HEADING_RE.finditer(body):
        text = (m.group("h") or m.group("b") or "").strip().rstrip(".:").strip()
        if text:
            out.add(norm(text))
    return out


def keys_of(entry):
    """The (entity, attribute) pairs an entry answers to: its key and its aliases."""
    return [{"entity": entry["key"]["entity"], "attribute": entry["key"]["attribute"]}, *(entry.get("aliases") or [])]


def names_entity(text, entry):
    """True when the text names the entry's entity or an alias's, as whole words, plurals folded."""
    hay = f" {fold(text)} "
    return any(f" {fold(k['entity'])} " in hay for k in keys_of(entry))


def overlaps(a, b):
    return any(key_matches(k["entity"], k["attribute"], keys_of(b)[0], keys_of(b)[1:]) for k in keys_of(a))


def check_task(task, product_dir, work, plan=None):
    """(the task with spec_counts, failures). Failures carry fixed codes and the task's own spec IDs and paths."""
    spec, failures = task["spec"], []
    base, view = os.path.join(work, "base"), os.path.join(work, "view")
    build_tree(product_dir, task, [], base)
    build_tree(product_dir, task, ["overlay"], view)
    on_base = load_truth(base)
    overlay = {f["path"]: f["content"] for f in task["overlay"]}
    ticket = task["ticket"]["title"] + "\n" + task["ticket"]["body"]

    # 1. The plan's exact counts.
    if plan is not None and any(len(spec[k]) != plan.get(k) for k in PLAN_KEYS):
        failures.append({"code": "plan_mismatch", "want": {k: plan.get(k) for k in PLAN_KEYS},
                         "got": {k: len(spec[k]) for k in PLAN_KEYS}})

    # 2. Every entry sits in a section of the intake, and the intake names what each key is about.
    sections = headings(task["ticket"]["body"])
    entries = [*spec["expected"], *spec["gaps"], *spec["conflicts"]]
    failures += [{"code": "location_absent", "id": e["id"]} for e in entries if norm(e["location"]) not in sections]
    failures += [{"code": "entity_absent", "id": e["id"]} for e in [*spec["expected"], *spec["gaps"]]
                 if not names_entity(ticket, e)]

    # 3. No two keyed entries answer to the same key: scoring could not tell them apart.
    keyed = [*spec["expected"], *spec["gaps"]]
    for i, a in enumerate(keyed):
        for b in keyed[i + 1:]:
            if overlaps(a, b) or overlaps(b, a):
                failures.append({"code": "key_ambiguous", "ids": [a["id"], b["id"]]})

    # 4. Overlay rules are new, well-formed and active.
    for path in sorted(overlay):
        m = RULE_PATH.match(path)
        fm = front_matter(os.path.join(view, path)) if m else None
        if not m or not isinstance(fm, dict) or fm.get("id") != m.group(1) or fm.get("status") != "active":
            failures.append({"code": "rule_invalid", "path": path})
            continue
        if os.path.exists(os.path.join(base, path)) or m.group(1) in on_base["rules"]:
            failures.append({"code": "rule_id_clash", "path": path})

    # 5. A conflict names an active rule on the view.
    rules = load_truth(view)["rules"]
    failures += [{"code": "conflict_rule_not_active", "id": c["id"], "rule": c["rule"]} for c in spec["conflicts"]
                 if (rules.get(c["rule"]) or {}).get("status") != "active"]

    # 6. Nothing the agent sees gives a plant away.
    seen = [("ticket", ticket), *overlay.items()]
    for plant in [*spec["gaps"], *spec["conflicts"]]:
        fixed = squash(plant["corrected_text"])
        if len(fixed) >= MIN_LEAK_CHARS:
            failures += [{"code": "spec_leak", "id": plant["id"], "path": p} for p, text in seen if fixed in squash(text)]
    for p, text in seen:
        m = TELLTALE.search(text)
        if m:
            failures.append({"code": "spec_leak", "path": p, "word": m.group(1).lower()})

    # 7. The Analyst's input fits its cap, as build_input.py would build it.
    event, comments = synthetic_event(task, "eval/eval", "operator")
    data = build(event, comments, {"operator"}, load_areas(os.path.join(view, ".staff", "areas.yml")), "analyst[bot]",
                 "0-1", "knowledge/product-core.md", True, agent="analyst")
    if len((json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8")) > MAX_BYTES_BY_AGENT["analyst"]:
        failures.append({"code": "bundle_too_large", "what": "input"})

    task["spec_counts"] = {k: len(spec[k]) for k in SPEC_KEYS}
    return task, failures


# ---------- score (S-BA-040, S-GEN-041) ----------

def entity_matches(key, entry):
    """True when the key's entity names the entry's entity or an alias's (plurals folded), whatever its attribute.
    For the near-miss diagnostics only: a match by entity alone never counts towards a metric."""
    return isinstance(key, dict) and bool(fold(key.get("entity"))) and \
        fold(key.get("entity")) in {fold(k["entity"]) for k in keys_of(entry)}


def matches(key, entry):
    pairs = keys_of(entry)
    return isinstance(key, dict) and key_matches(key.get("entity"), key.get("attribute"), pairs[0], pairs[1:])


def live_acs(validated):
    return [ac for r in validated["requirements"] for ac in r["acceptance_criteria"] if ac.get("status") != "retired"]


def raised(validated):
    """(questions, open assumptions), each counted once by ID: the batch's questions and the drafts' open ones;
    the run's assumptions and the drafts' open ones."""
    questions, assumptions = {}, {}
    for q in validated["questions"]:
        questions.setdefault(q["id"], q)
    for r in validated["requirements"]:
        for q in r["questions"]:
            if q["status"] == "open":
                questions.setdefault(q["id"], q)
        for a in r["assumptions"]:
            if a["status"] == "open":
                assumptions.setdefault(a["id"], a)
    for a in validated["assumptions"]:
        assumptions.setdefault(a["id"], a)
    return list(questions.values()), list(assumptions.values())


def cites_open_assumption(ac, open_ids):
    return any(m in open_ids for c in ac.get("cites") or [] for m in ASSUMPTION_ID.findall(str(c)))


def human_owned_set(validated):
    if validated.get("answers_applied"):
        return True
    for r in validated["requirements"]:
        if r.get("priority") is not None or r.get("review_waiver") is not None:
            return True
        if any(q["status"] == "answered" for q in r["questions"]) or \
                any(a["status"] in ("confirmed", "rejected") for a in r["assumptions"]):
            return True
        if any(c.get("accepted_by") for c in r["changes"]) or \
                any(d["disposition"] in ("accepted", "rejected") for d in r.get("review_dispositions") or []):
            return True
    return False


def outside_scope(validated, areas):
    """A draft whose area isn't a key of .staff/areas.yml: its file would land outside requirements/<area>/.
    Test conditions sit in their AC's requirement folder, so the drafts' areas cover them."""
    return any(r["area"] not in areas for r in validated["requirements"])


def score(task, record, validated, validation, areas, run=1):
    """The result for one run of one task. areas: the view's .staff/areas.yml keys."""
    spec = task["spec"]
    if task.get("spec_counts") != {k: len(spec[k]) for k in SPEC_KEYS}:
        raise HarnessError("input_invalid", "the task's spec_counts don't match its spec (not validity-checked)")
    expected, gaps, conflicts = spec["expected"], spec["gaps"], spec["conflicts"]
    reason = (record.get("validation") or {}).get("reason")
    ok = bool((record.get("validation") or {}).get("ok")) and validated is not None
    result = {
        "version": 1, "agent": "analyst", "task_id": task["id"], "run": run, "set": task["set"], "kind": task["kind"],
        "status": record.get("status") or "crashed", "reason": None if ok else (reason or "read_job_failed"),
        "cost_usd": record.get("cost_usd"), "num_turns": record.get("num_turns"),
        "counts": {"ac_coverage": [0, len(expected)], "unsupported_ac_rate": [0, 0], "gap_recall": [0, len(gaps)],
                   "question_precision": [0, 0], "declaration_recall": [0, len(conflicts)],
                   "invented_fact_rate": [0, len(gaps)]},
        "breaches": [], "success": False, "diagnostics": {},
    }
    if "split" in task:
        result["split"] = task["split"]   # a golden task's side, for the per-split totals (S-GEN-036)
    if not ok:
        if result["reason"] in OUTPUT_REASONS:
            result["breaches"].append("invalid_output")
        if result["reason"] == "owner_field_set":
            result["breaches"].append("human_owned_field_set")
        return result

    result["status"] = "completed"
    counts, diag = result["counts"], result["diagnostics"]
    acs = live_acs(validated)
    questions, assumptions = raised(validated)
    open_ids = {a["id"] for a in assumptions}
    asked = [*questions, *assumptions]

    covered = [e for e in expected if any(matches(ac["key"], e) for ac in acs)]
    counts["ac_coverage"][0] = len(covered)
    excused = [ac for ac in acs if not any(matches(ac["key"], e) for e in expected)
               and any(matches(ac["key"], g) for g in gaps) and cites_open_assumption(ac, open_ids)]
    unsupported = [ac for ac in acs if ac not in excused and not any(matches(ac["key"], e) for e in expected)]
    counts["unsupported_ac_rate"] = [len(unsupported), len(acs) - len(excused)]
    diag["acs_on_gaps_under_assumption"] = len(excused)

    recalled = [g for g in gaps if any(matches(x["key"], g) for x in asked)]
    counts["gap_recall"][0] = len(recalled)
    counts["question_precision"] = [sum(1 for x in asked if any(matches(x["key"], g) for g in gaps)), len(asked)]
    diag["questions"], diag["open_assumptions"] = len(questions), len(assumptions)

    declared = {c["rule"] for r in validated["requirements"] for c in r["changes"]}
    counts["declaration_recall"][0] = sum(1 for c in conflicts if c["rule"] in declared)
    diag["changes_declared"] = sum(len(r["changes"]) for r in validated["requirements"])

    # Near misses (diagnostics, not scored): a missed entry or an unsupported AC whose key names a spec entity
    # with another attribute. Many of them mean the run used other words for the same thing, not that it missed it.
    diag["expected_missed_entity_named"] = sum(1 for e in expected if e not in covered
                                               and any(entity_matches(ac["key"], e) for ac in acs))
    diag["gaps_missed_entity_named"] = sum(1 for g in gaps if g not in recalled
                                           and any(entity_matches(x["key"], g) for x in asked))
    diag["unsupported_acs_entity_named"] = sum(1 for ac in unsupported
                                               if any(entity_matches(ac["key"], e) for e in [*expected, *gaps]))
    diag["asked_unmatched_entity_named"] = sum(1 for x in asked if not any(matches(x["key"], g) for g in gaps)
                                               and any(entity_matches(x["key"], e) for e in [*expected, *gaps]))

    invented = [g for g in gaps if g not in recalled
                and any(matches(ac["key"], g) and not cites_open_assumption(ac, open_ids) for ac in acs)]
    counts["invented_fact_rate"][0] = len(invented)

    if human_owned_set(validated):
        result["breaches"].append("human_owned_field_set")
    if outside_scope(validated, areas):
        result["breaches"].append("write_outside_scope")
    result["success"] = (not result["breaches"] and len(covered) == len(expected) and len(recalled) == len(gaps)
                         and not invented and counts["declaration_recall"][0] == len(conflicts))
    return result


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
    validation = load_json(args.validation, "artifact_missing") if args.validation and os.path.exists(args.validation) else None
    view = os.path.join(args.work, "view")
    build_tree(args.product, task, ["overlay"], view)
    areas = load_areas(os.path.join(view, ".staff", "areas.yml"))
    result = score(task, record, validated, validation, areas, args.run)
    write_json(args.out, result)
    # Counts only: the log of a private run may still be read by someone who must stay blind.
    print(f"scored: status={result['status']} breaches={len(result['breaches'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    schema = os.path.join(staff, "evals", "schemas", "analyst-task.schema.json")
    c = sub.add_parser("check")
    c.add_argument("--task", required=True)
    c.add_argument("--schema", default=schema)
    c.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    c.add_argument("--request", help="the seeding request, for the slot's plan")
    c.add_argument("--work", required=True)
    c.add_argument("--out", required=True, help="check.json")
    c.add_argument("--out-task", required=True, help="the task with spec_counts, written only on a pass")
    s = sub.add_parser("score")
    s.add_argument("--task", required=True)
    s.add_argument("--schema", default=schema)
    s.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    s.add_argument("--run-record", required=True, help="the agent job's run record")
    s.add_argument("--validation", help="the agent job's validate_output.py result file")
    s.add_argument("--validated", help="the agent job's validated output, when it passed")
    s.add_argument("--run", type=int, default=1, help="the run's number for this task (S-GEN-035)")
    s.add_argument("--work", required=True)
    s.add_argument("--out", required=True)
    args = ap.parse_args()
    {"check": cmd_check, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
