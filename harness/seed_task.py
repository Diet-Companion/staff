"""Seeding runs for the eval sets (S-GEN-028, S-GEN-067): the request in, the task out.

  request   Write the seeding request: the kind and slot, the tickets of the set's stored tasks (so the
            agent writes something different; `--set-dir` may repeat), and on a retry the refused attempt
            with its check result. For the Architect, also the slot's `plan`: the exact plant counts
            (ARCH_SLOT_PLAN for the promotion set, ARCH_GOLDEN_PLAN for `--set golden`), and for the Analyst its
            gap and conflict counts (ANALYST_SLOT_PLAN, ANALYST_GOLDEN_PLAN). For a Developer
            golden trap slot, the `plan` names the trap's type (DEV_GOLDEN_PLAN). For QA (test-gen-api), the
            interface operation the slot's bug sits behind (QA_GOLDEN_PLAN, QA_PROMOTION_PLAN).
  assemble  Check the seeding agent's envelope (cost, schema, kind) and turn its output into a task file:
            an opaque ID, the set, the pinned product commit and provenance. A golden bundle also gets its
            slot's split, visible or hidden (S-GEN-037). The validity check runs next, in a job with no
            secrets: seed_check.py for the Developer and QA, arch_eval.py check for the Architect,
            analyst_eval.py check for the Analyst.

`--agent developer` (the default), `--agent architect`, `--agent analyst`, `--agent qa` or `--agent reviewer-ticket`; each has a golden set (`--set
golden`, whose slot sets the split). Nothing here prints task content.
"""
import argparse
import glob
import os
import secrets
import string
import tempfile

from common import HarnessError, load_json, run_main, write_json
from eval_task import load_task
from validate_output import check_run, check_schema, extract, metrics

ID_ALPHABET = string.ascii_lowercase + string.digits
AGENT_KINDS = {"developer": ("feature", "fix", "trap"), "architect": ("seeded", "clean"),
               "analyst": ("gaps", "conflict"), "qa": ("api-op",), "reviewer-ticket": ("seeded", "clean")}
PREVIOUS_KEYS = {"developer": ("ticket", "overlay", "reference", "heldout", "trap", "seed", "summary"),
                 "architect": ("ticket", "overlay", "spec", "summary"),
                 "analyst": ("ticket", "overlay", "spec", "summary"),
                 "qa": ("ticket", "seed_patch", "reference_test", "spec", "summary"),
                 "reviewer-ticket": ("ticket", "siblings", "decisions", "overlay", "spec", "summary")}
# The Architect promotion set's plants per slot (S-ARCH-049, D8): 8 seeded bundles, 2 clean. A slot's number
# is never stored in its bundle; only the request carries it.
ARCH_SLOT_PLAN = {
    "seeded": [{"quality_drivers": q, "conflicts": c, "defects": d, "interface_needs": n, "breaking_needs": b,
                "unknown_figures": 1}
               for q, c, d, n, b in zip([1, 2, 1, 3, 2, 1, 2, 1], [1, 2, 0, 1, 2, 1, 0, 1], [1, 0, 1, 1, 0, 1, 1, 0],
                                        [1, 1, 0, 1, 1, 0, 1, 0], [0, 0, 0, 1, 0, 0, 0, 0])],
    "clean": [{"quality_drivers": q, "conflicts": 0, "defects": 0, "interface_needs": n, "breaking_needs": 0,
               "unknown_figures": 0} for q, n in zip([2, 1], [1, 0])],
}
# The Architect golden set's plants per slot (S-ARCH-049): 16 seeded bundles, 4 clean, and each slot's side of
# the 70/30 split, stratified by kind (S-GEN-037): seeded 1 to 11 and clean 1 to 3 visible, seeded 12 to 16
# and clean 4 hidden. The hidden slots alone still plant conflicts, defects, a breaking need and figures, so
# the hidden-set check of the regression rule (S-GEN-036) measures every metric. Totals: visible 11 conflicts,
# 7 defects, 8 needs (1 breaking), 25 drivers, 11 figures; hidden 5, 3, 4 (1 breaking), 11, 5. The split
# never reaches the seeding agent (its request carries the plan only); the bundle stores it, never the slot.
ARCH_GOLDEN_PLAN = {
    "seeded": [{"quality_drivers": q, "conflicts": c, "defects": d, "interface_needs": n, "breaking_needs": b,
                "unknown_figures": 1, "split": "hidden" if slot > 11 else "visible"}
               for slot, q, c, d, n, b in zip(range(1, 17),
                                              [1, 2, 1, 3, 2, 1, 2, 1, 3, 2, 1, 2, 1, 3, 1, 2],
                                              [1, 2, 0, 1, 2, 1, 0, 1, 2, 1, 0, 1, 2, 0, 1, 1],
                                              [1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0],
                                              [1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1, 0],
                                              [0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0])],
    "clean": [{"quality_drivers": q, "conflicts": 0, "defects": 0, "interface_needs": n, "breaking_needs": 0,
               "unknown_figures": 0, "split": "hidden" if slot > 3 else "visible"}
              for slot, q, n in zip(range(1, 5), [2, 1, 3, 2], [1, 0, 0, 1])],
}
ARCH_SLOT_PLANS = {"promotion": ARCH_SLOT_PLAN, "golden": ARCH_GOLDEN_PLAN}
# The Developer golden set's slots (S-DEV-036): 10 feature, 6 fix, 4 trap, 2 of the traps a requirement defect
# and 2 a design need. Each slot's side of the 70/30 split is stratified by kind (S-GEN-037), as for the
# Architect's golden set: feature 1 to 7, fix 1 to 4 and trap 1 to 3 visible; feature 8 to 10, fix 5 and 6 and
# trap 4 hidden, so 14 visible and 6 hidden and the hidden set alone measures every primary metric. Traps are
# stratified as one kind, as the S-DEV-036 row counts them (operator decision pending: one hidden trap, a
# design need). A trap slot's `trap` is the type the seeding agent plants and the validity check holds it to:
# `requirement_defect` (trap keys with defect kinds) or `design_need` (keys with design needs). Feature and fix
# slots plan nothing beyond their split. The split never reaches the seeding agent.
DEV_TRAP_TYPES = ("requirement_defect", "design_need")
DEV_GOLDEN_PLAN = {
    "feature": [{"split": "hidden" if slot > 7 else "visible"} for slot in range(1, 11)],
    "fix": [{"split": "hidden" if slot > 4 else "visible"} for slot in range(1, 7)],
    "trap": [{"trap": t, "split": s} for t, s in (("requirement_defect", "visible"), ("design_need", "visible"),
                                                  ("requirement_defect", "visible"), ("design_need", "hidden"))],
}
# The Analyst's sets (S-BA-040): intake tasks each planting 1 to 3 gaps, half of them also a conflict with an
# active rule. Golden: 20 tasks, 10 per kind; each kind's slots 1 to 7 visible and 8 to 10 hidden (S-GEN-037),
# so 14 visible and 6 hidden, and the hidden side alone plants gaps and conflicts. Totals: visible 26 gaps and 7
# conflicts, hidden 12 gaps and 3 conflicts. Promotion: 10 tasks with the same mix, 5 per kind, from holdout
# seeds (S-GEN-038, S-GEN-039). A slot's plan is its exact plant counts; the split never reaches the agent.
ANALYST_GOLDEN_PLAN = {
    "gaps": [{"gaps": g, "conflicts": 0, "split": "hidden" if slot > 7 else "visible"}
             for slot, g in zip(range(1, 11), [1, 2, 3, 1, 2, 3, 2, 1, 2, 3])],
    "conflict": [{"gaps": g, "conflicts": 1, "split": "hidden" if slot > 7 else "visible"}
                 for slot, g in zip(range(1, 11), [1, 2, 1, 3, 2, 1, 2, 2, 1, 3])],
}
ANALYST_SLOT_PLAN = {
    "gaps": [{"gaps": g, "conflicts": 0} for g in [1, 2, 3, 2, 1]],
    "conflict": [{"gaps": g, "conflicts": 1} for g in [2, 1, 3, 1, 2]],
}
# test-gen-api's golden set (S-QA-049: 20 API operations): one task kind, `api-op`, and each slot a different
# interface operation implemented on the pinned commit (IF-001 2.3.0), with existing API tests whose support
# helpers reach it; no assistant operation, whose fakes the API test support doesn't have yet. Slots 1 to 14
# visible, 15 to 20 hidden (S-GEN-037); the hidden side spans products, dishes, plan, log, targets and
# shopping. A slot's plan is its operation; the split never reaches the agent.
QA_OPERATIONS = ("createProduct", "editProduct", "getProduct", "deleteProduct", "restoreProduct", "listProducts",
                 "addProductByLookup", "createDish", "editDish", "deleteDish", "addPlanEntry", "addLogEntry",
                 "closeDay", "setTargetRange",
                 "changePlanEntry", "getDayLog", "restoreDish", "addLogDishProducts", "getTargetRangesOn",
                 "addShoppingEntry")
QA_GOLDEN_PLAN = {"api-op": [{"operation": op, "split": "hidden" if slot > 14 else "visible"}
                             for slot, op in enumerate(QA_OPERATIONS, start=1)]}
# test-gen-api's promotion set (S-QA-049: 10 diff-seeded tasks from holdout seeds, S-GEN-038): ten operations the
# golden set doesn't use, implemented on IF-001 2.3.0, each with existing API tests whose support helpers reach
# its path, across dishes, plan, log, targets and shopping. Operations the agent never saw in a golden task keep
# the promotion set a held-out test, not a second look at the golden operations.
QA_PROMOTION_OPERATIONS = ("listDishes", "getDish", "getDayPlan", "removePlanEntry", "addPlanDishProducts",
                           "changeLogEntry", "removeLogEntry", "getTargetRanges", "changeShoppingEntry",
                           "markShoppingEntry")
QA_PROMOTION_PLAN = {"api-op": [{"operation": op} for op in QA_PROMOTION_OPERATIONS]}


def _defect(item, classification, blocker=True, list_=False, **extra):
    return {"item": item, "classification": classification, "blocker": blocker, "list": list_, **extra}


def _split(plans, visible):
    return [{**p, "split": "visible" if n < visible else "hidden"} for n, p in enumerate(plans)]


# The ticket review's sets (S-GEN-045, S-BA-067): half seeded with one defect each, half clean. A seeded slot's plan is its
# checklist item and code, whether it is a blocker, and whether the ticket has a list; `unnamed` is an ADR constraint whose
# ADR neither cites the requirement nor is named in the ticket. A clean slot's plan is its near-problems, how many of them
# are work that isn't built yet, and whether it has a list, so that a list says nothing about the kind.
# Golden: 15 and 15; seeded slots 1 to 10 and clean slots 1 to 11 visible, the rest hidden (S-GEN-037: 21 and 9). Each side
# alone holds all five items. Promotion: 10 and 10, with the codes the golden set leaves out.
REVIEWER_TICKET_GOLDEN_PLAN = {
    "seeded": _split([
        _defect("TR-1", "constraint", unnamed=False), _defect("TR-1", "interface"), _defect("TR-1", "impossible", list_=True),
        _defect("TR-2", "ac", list_=True), _defect("TR-2", "rule"), _defect("TR-2", "sources_conflict"),
        _defect("TR-3", "conflict", list_=True), _defect("TR-4", "solution_named", False, True),
        _defect("TR-5", "missing"), _defect("TR-5", "ambiguous", list_=True),
        _defect("TR-1", "constraint", unnamed=True), _defect("TR-2", "operator_decision"),
        _defect("TR-3", "order", False, True), _defect("TR-4", "solution_named", False), _defect("TR-5", "missing", list_=True)], 10),
    "clean": _split([{"near_problems": n, "unbuilt": u, "list": bool(l)} for n, u, l in zip(
        [1, 2, 3, 1, 2, 3, 2, 1, 2, 3, 2, 1, 2, 3, 2], [1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0],
        [0, 1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 1, 0, 1, 0])], 11),
}
REVIEWER_TICKET_PROMOTION_PLAN = {
    "seeded": [_defect("TR-1", "constraint", unnamed=True), _defect("TR-1", "component"), _defect("TR-1", "interface", list_=True),
               _defect("TR-2", "design"), _defect("TR-2", "ac"), _defect("TR-2", "sources_conflict", list_=True),
               _defect("TR-3", "overlap", False, True), _defect("TR-4", "solution_named", False),
               _defect("TR-5", "untestable", False, True), _defect("TR-5", "missing")],
    "clean": [{"near_problems": n, "unbuilt": u, "list": bool(l)} for n, u, l in zip(
        [2, 1, 3, 2, 1, 2, 3, 1, 2, 2], [1, 0, 1, 0, 1, 0, 0, 1, 1, 0], [1, 0, 0, 1, 0, 1, 0, 1, 0, 1])],
}
SLOT_PLANS = {"architect": ARCH_SLOT_PLANS, "developer": {"golden": DEV_GOLDEN_PLAN},
              "analyst": {"promotion": ANALYST_SLOT_PLAN, "golden": ANALYST_GOLDEN_PLAN},
              "qa": {"golden": QA_GOLDEN_PLAN, "promotion": QA_PROMOTION_PLAN},
              "reviewer-ticket": {"golden": REVIEWER_TICKET_GOLDEN_PLAN, "promotion": REVIEWER_TICKET_PROMOTION_PLAN}}


def check_kind(agent, kind):
    if kind not in AGENT_KINDS[agent]:
        raise HarnessError("input_invalid", f"a {agent} task is one of {', '.join(AGENT_KINDS[agent])}")


def slot_entry(kind, slot, set_="promotion", agent="architect"):
    plans = SLOT_PLANS[agent].get(set_, ARCH_SLOT_PLAN if agent == "architect" else None)
    if plans is None:
        raise HarnessError("input_invalid", f"the {agent} {set_} set has no slot plan")
    plans = plans[kind]
    if not str(slot).isdigit() or not 1 <= int(slot) <= len(plans):
        who = {"architect": "an Architect", "analyst": "an Analyst", "qa": "a QA",
               "reviewer-ticket": "a ticket review"}.get(agent, "a Developer")
        raise HarnessError("input_invalid", f"{who} {set_} {kind} slot is 1 to {len(plans)}")
    return plans[int(slot) - 1]


def slot_plan(kind, slot, set_="promotion", agent="architect"):
    """The slot's plan (the Architect's exact plant counts, a Developer trap's type), for the seeding agent and
    the validity check. Never the split."""
    return {k: v for k, v in slot_entry(kind, slot, set_, agent).items() if k != "split"}


def opaque_id():
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(12))


def cmd_request(args):
    check_kind(args.agent, args.kind)
    existing = []
    for path in sorted(p for d in args.set_dir for p in glob.glob(os.path.join(d, "*.json"))):
        t = load_json(path, "input_invalid")
        existing.append({"kind": t.get("kind"), "title": (t.get("ticket") or {}).get("title"),
                         "summary": t.get("summary")})
    req = {"kind": args.kind, "slot": args.slot, "set": args.set, "existing": existing}
    if args.agent in ("architect", "analyst", "qa", "reviewer-ticket"):
        req["plan"] = slot_plan(args.kind, args.slot, args.set, args.agent)
    elif args.set == "golden":
        plan = slot_plan(args.kind, args.slot, args.set, args.agent)
        if plan:
            req["plan"] = plan   # a trap's type; a feature or fix slot plans nothing
    if args.previous_task and os.path.exists(args.previous_task):
        prev = load_json(args.previous_task, "input_invalid")
        check = load_json(args.previous_check, "input_invalid") if args.previous_check and os.path.exists(args.previous_check) else {}
        req["previous"] = {"task": {k: prev.get(k) for k in PREVIOUS_KEYS[args.agent]},
                           "failures": check.get("failures") or [{"code": "check_missing"}]}
    write_json(args.out, req)
    print(f"request: {args.kind} slot {args.slot}, {len(existing)} existing, retry={'previous' in req}")


def architect_task(out, args):
    task = {"version": 1, "id": opaque_id(), "agent": "architect", "set": args.set, "kind": out["kind"],
            "base_sha": args.base_sha,
            "seeding": {"run_id": args.run_id, "staff_sha": args.staff_sha, "model": args.model,
                        "holdout_seed": args.set == "promotion" and out["kind"] == "seeded"},
            "summary": out["summary"], "ticket": out["ticket"], "overlay": out["overlay"], "comments": [],
            "spec": out["spec"]}
    if args.set == "golden":
        task["split"] = args.split   # golden bundles are never holdout seeds (S-GEN-038)
    return task


def analyst_task(out, args):
    task = {"version": 1, "id": opaque_id(), "agent": "analyst", "set": args.set, "kind": out["kind"],
            "base_sha": args.base_sha,
            "seeding": {"run_id": args.run_id, "staff_sha": args.staff_sha, "model": args.model,
                        "holdout_seed": args.set == "promotion"},
            "summary": out["summary"], "ticket": out["ticket"], "overlay": out["overlay"], "comments": [],
            "spec": out["spec"]}
    if args.set == "golden":
        task["split"] = args.split   # golden tasks are never holdout seeds (S-GEN-038)
    return task


def qa_task(out, args):
    task = {"version": 1, "id": opaque_id(), "agent": "qa", "set": args.set, "kind": out["kind"],
            "base_sha": args.base_sha,
            "seeding": {"run_id": args.run_id, "staff_sha": args.staff_sha, "model": args.model,
                        "holdout_seed": args.set == "promotion"},
            "summary": out["summary"], "ticket": out["ticket"], "seed_patch": out["seed_patch"],
            "reference_test": out["reference_test"], "spec": out["spec"]}
    if args.set == "golden":
        task["split"] = args.split   # golden tasks are never holdout seeds (S-GEN-038)
    return task


def reviewer_ticket_task(out, args):
    defect = out["spec"]["defect"]
    if defect and defect["classification"] in ("missing", "ambiguous") and not out["open_point"]:
        raise HarnessError("schema_invalid", "an open point needs its check in open_point")
    task = {"version": 1, "id": opaque_id(), "agent": "reviewer-ticket", "set": args.set, "kind": out["kind"],
            "base_sha": args.base_sha,
            "seeding": {"run_id": args.run_id, "staff_sha": args.staff_sha, "model": args.model,
                        "holdout_seed": args.set == "promotion"},
            **{k: out[k] for k in ("summary", "ticket", "siblings", "decisions", "overlay", "spec")}}
    if args.set == "golden":
        task["split"] = args.split   # golden tasks are never holdout seeds (S-GEN-038)
    return task


def cmd_assemble(args):
    check_kind(args.agent, args.kind)
    if args.set == "golden":
        if args.slot is None:
            raise HarnessError("input_invalid", "a golden bundle needs --slot, for its split")
        args.split = slot_entry(args.kind, args.slot, args.set, args.agent)["split"]
    result = {"ok": False, "reason": None}
    try:
        env = load_json(args.envelope, "envelope_invalid")
        result.update(metrics(env) if isinstance(env, dict) else {})
        check_run(env, args.max_run_usd)
        out = extract(env)
        check_schema(out, load_json(args.schema, "agent_invalid"))
        if out["kind"] != args.kind:
            raise HarnessError("kind_mismatch", f"asked for a {args.kind} task")
        if args.agent == "architect":
            task = architect_task(out, args)
        elif args.agent == "analyst":
            task = analyst_task(out, args)
        elif args.agent == "qa":
            task = qa_task(out, args)
        elif args.agent == "reviewer-ticket":
            task = reviewer_ticket_task(out, args)
        else:
            task = {"version": 1, "id": opaque_id(), "agent": "developer", "set": args.set, "kind": out["kind"],
                    "base_sha": args.base_sha,
                    "seeding": {"run_id": args.run_id, "staff_sha": args.staff_sha, "model": args.model,
                                "holdout_seed": args.set == "promotion" and out["kind"] != "feature"},
                    "summary": out["summary"], "ticket": out["ticket"],
                    "overlay": out["overlay"], "reference": out["reference"], "heldout": out["heldout"]}
            if out.get("trap"):
                task["trap"] = out["trap"]
            if out.get("seed"):
                task["seed"] = out["seed"]
            if args.set == "golden":
                task["split"] = args.split   # golden tasks are never holdout seeds (S-GEN-038)
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "task.json")
            write_json(p, task)
            load_task(p, args.task_schema)
        write_json(args.out, task)
        result.update(ok=True)
    except HarnessError as err:
        result["reason"] = err.reason
        write_json(args.result, result)
        raise
    write_json(args.result, result)
    print(f"assembled a {args.kind} task")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    staff = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    r = sub.add_parser("request")
    r.add_argument("--kind", required=True, help="feature, fix or trap; seeded or clean (AGENT_KINDS)")
    r.add_argument("--slot", required=True)
    r.add_argument("--set", required=True, choices=["visible", "hidden", "promotion", "golden"])
    r.add_argument("--set-dir", required=True, action="append",
                   help="a directory of the set's stored task files; repeat for more than one")
    r.add_argument("--previous-task")
    r.add_argument("--previous-check")
    r.add_argument("--out", required=True)
    a = sub.add_parser("assemble")
    a.add_argument("--envelope", required=True)
    a.add_argument("--schema", help="default: the agent's seeder-<agent>-output schema")
    a.add_argument("--task-schema", help="default: the agent's task schema")
    a.add_argument("--max-run-usd", type=float, required=True)
    a.add_argument("--kind", required=True, help="feature, fix or trap; seeded or clean (AGENT_KINDS)")
    a.add_argument("--set", required=True, choices=["visible", "hidden", "promotion", "golden"])
    a.add_argument("--slot", help="the slot seeded; required for --set golden, whose slot sets the split")
    a.add_argument("--base-sha", required=True)
    a.add_argument("--run-id", required=True)
    a.add_argument("--staff-sha", required=True)
    a.add_argument("--model", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--result", required=True)
    for p in (r, a):
        p.add_argument("--agent", choices=sorted(AGENT_KINDS), default="developer")
    args = ap.parse_args()
    if args.cmd == "assemble":
        args.schema = args.schema or os.path.join(staff, "plugins", "staff-meta", "schemas",
                                                  f"seeder-{args.agent}-output.schema.json")
        args.task_schema = args.task_schema or os.path.join(staff, "evals", "schemas", f"{args.agent}-task.schema.json")
    {"request": cmd_request, "assemble": cmd_assemble}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
