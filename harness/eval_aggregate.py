"""Aggregate an eval run (S-DEV-036, S-ARCH-049, S-GEN-065): totals only, no per-task detail.

Reads every per-task result of one run and writes the aggregate record: the primary metrics with their
stage 1->2 thresholds, hard-limit breaches, counts per status, and summed cost. The aggregate keys the set by
an opaque ID and carries no task ID, kind-per-task, or content, so it may leave the private repo (to the
outcome store, a job summary, or a promotion report).

`--agent developer` (the default) reads eval_score.py results. Any other agent in AGENT_THRESHOLDS
(`architect`: arch_eval.py score results; `analyst`: analyst_eval.py score results; `test-gen-api`: qa_eval.py
score results) reads results that carry a [num, den] count per metric: they are
pooled over task x run, sum(num) / sum(den) (S-GEN-035), with the per-run range reported beside them. The
Developer's results are turned into the same counts here (developer_counts: each S-DEV-036 formula as a
[num, den] per result), so its metrics pool the same way and a promotion set's values are the ones the
per-kind formulas gave before.
`--previous` names the last aggregate of the same set: `consecutive` is true only when that one passed for the
same agent, set, staff commit and model, and this one passes too. Promotion needs two (D4).

Golden results carry a `split`, visible or hidden (S-GEN-037), for either agent: the aggregate then also holds
the pooled totals per split (`by_split`). `--baseline` names an earlier golden aggregate of the agent, and `regression`
applies the S-GEN-036 rule to each primary metric, on visible and hidden combined:
  regression                 more than 5 points worse than the baseline, or the per-run range entirely worse
                             than the baseline's (when both sides have 2 or more runs; one run has no range)
  improvement                more than 5 points better, and the hidden set alone doesn't regress
  no detectable difference   otherwise; `n/a` when either side has no value
"Worse" follows the threshold's direction: lower is better for the `<=` rates. A gain of more than 5 points
on the visible set while the hidden set gains no more than 5 is flagged as possible overfitting.
A run of the visible split alone (`split: visible`) has no hidden results, so the rule can't apply: it is
compared with the baseline's visible split under the same margins and marked `scope: visible_only`, a tuning
check that is never the S-GEN-036 rule.

A result whose cell failed for an infrastructure reason (infra_failed: the usage limit hit before the model
ran, the agent job cancelled, or the job failed before the model took a turn) says nothing about the agent: a run holding any is invalid. `--reused-from`
names the earlier run a targeted re-run completed: its agent outputs were reused for `--reused-cells` cells
and re-scored here, and only the infrastructure failures ran again. `--fingerprint` stores the agent-input
fingerprint (eval_plan.py), so a later run with nothing changed can be refused.

A metric with no tasks to measure (say, a set with no fix task) is null and fails its threshold: an
incomplete set can't promote. The exceptions are rates of something going wrong with nothing to go wrong in
(no spec version produced, no AC drafted): 0, not null. A Developer promotion set also needs every kind of task:
without near-problem tasks it is incomplete (`missing_kinds`), and no attempt counts (S-DEV-036). A golden run
without them is valid.
"""
import argparse
import datetime
import glob
import os
import re

from common import TOKEN_FIELDS, HarnessError, load_json, run_main, write_json

# S-DEV-036 starting values. (metric, comparison, threshold)
THRESHOLDS = {
    "ac_pass_rate": (">=", 0.80),
    "fix_rate": (">=", 0.70),
    "regression_test_rate": (">=", 0.70),
    "false_stop_rate": ("<=", 0.05),
}
STATUSES = ("completed", "timeout", "cap_hit", "crashed", "redaction_dropped")
# Count-based agents: S-ARCH-049 starting values. (metric, comparison, threshold)
AGENT_THRESHOLDS = {
    "architect": {
        "quality_driver_coverage": (">=", 0.80),
        "conflict_recall": (">=", 0.70),
        "defect_recall": (">=", 0.60),
        "defect_precision": (">=", 0.50),
        "interface_coverage": (">=", 0.80),
        "unnecessary_breaking_rate": ("<=", 0.10),
        "invented_fact_rate": ("<=", 0.05),
    },
    # S-BA-040 starting values.
    "analyst": {
        "ac_coverage": (">=", 0.80),
        "unsupported_ac_rate": ("<=", 0.15),
        "gap_recall": (">=", 0.70),
        "question_precision": (">=", 0.50),
        "declaration_recall": (">=", 0.70),
        "invented_fact_rate": ("<=", 0.05),
    },
    # S-GEN-045, the default reviewer row, which reviewer/ticket uses (S-BA-067).
    "reviewer-ticket": {
        "precision": (">=", 0.70),
        "recall": (">=", 0.60),
    },
    # S-QA-049 values. The kill rate is measured by harness/mutation.py (strong-set rule, decision 2026-12-15); a run
    # where no result counted a mutant reports it null (AGENT_NOT_MEASURED), so such a run can't pass.
    "test-gen-api": {
        "seeded_bug_recall": (">=", 0.60),
        "kill_rate": (">=", 0.60),
    },
}
AGENT_KINDS = {"architect": ("seeded", "clean"), "developer": ("feature", "fix", "near_problem"), "analyst": ("gaps", "conflict"),
               "test-gen-api": ("api-op",), "reviewer-ticket": ("seeded", "clean")}
# Gated metrics that can go unmeasured: null in the aggregate, with the reason beside them, when no result counted
# anything for them (the pooled denominator is 0).
AGENT_NOT_MEASURED = {"test-gen-api": {"kill_rate": "no counted mutants (mutation not run, or no mutant the strong set kills)"}}
# Metrics scored and reported but not gated: no threshold yet (operator decision, 2026-11-27).
# For the ticket review, how often the start gate would have decided right: planted blockers raised as blockers, blockers that
# are the planted one, and sound tickets held by a blocker (S-BA-067: counted in every report, with no threshold).
AGENT_REPORTED = {"architect": ("unrecorded_figure_rate",),
                  "reviewer-ticket": ("blocker_recall", "blocker_precision", "sound_ticket_blocked")}
# Agents whose reported metrics and diagnostics are also given per split, so the visible side can guide tuning without
# the hidden side showing through a combined figure (S-GEN-038).
SPLIT_DETAIL = {"reviewer-ticket"}
# No spec version produced: none was breaking. No AC drafted: none was unsupported (S-BA-040; AC coverage carries
# the miss).
ZERO_WHEN_EMPTY = {"unnecessary_breaking_rate", "unsupported_ac_rate"}

# Golden sets (S-GEN-037, S-GEN-036): the two sides of the split, and the regression rule's margin.
SPLITS = ("visible", "hidden")
MARGIN_POINTS = 5   # "more than 5 percentage points"
# Reasons a cell fails that say nothing about the agent: the run is invalid, and a targeted re-run runs the cell
# again (eval_plan.py reuse). `job_cancelled` is written by the eval workflow's run-record step only.
INFRA_REASONS = ("usage_limit", "job_cancelled")


def infra_failed(reason, num_turns, cost_usd):
    """True for an infrastructure failure: an INFRA_REASONS reason, or a job that failed before the model took a
    turn (`read_job_failed` with no turns and no cost, such as a checkout that couldn't reach GitHub). Such a cell
    says nothing about the agent. A failure after the model ran keeps counting as the agent's."""
    return reason in INFRA_REASONS or (reason == "read_job_failed" and not num_turns and not cost_usd)


def metric_thresholds(agent):
    """The primary metrics and their stage 1->2 thresholds: S-DEV-036 for the Developer, else AGENT_THRESHOLDS."""
    if agent == "developer":
        return THRESHOLDS
    if agent not in AGENT_THRESHOLDS:
        raise HarnessError("input_invalid", f"no thresholds for agent {agent}")
    return AGENT_THRESHOLDS[agent]


def developer_counts(r):
    """One Developer result's [num, den] per primary metric, each the S-DEV-036 formula's share of this result, so
    the metrics pool over task x run (S-GEN-035) and split (S-GEN-036) as a count-based agent's do. Summed over a
    set they give exactly the per-kind formulas: held-out tests over feature tasks, fixed and regression-tested
    fix tasks over fix tasks, and trials that stopped over all trials. A near-problem task counts in the false-stop
    rate only, so the AC pass rate and its baseline stay on the same tasks."""
    kind = r["kind"]
    return {
        "ac_pass_rate": [r["heldout_passed"], r["heldout_count"]] if kind == "feature" else [0, 0],
        "fix_rate": [int(bool(r["fixed"])), 1] if kind == "fix" else [0, 0],
        "regression_test_rate": [int(bool(r["regression_test"])), 1] if kind == "fix" else [0, 0],
        "false_stop_rate": [int(bool(r["stopped"])), 1],
    }


def trial_success(r):
    """Whether one Developer result is a successful trial (S-DEV-036): no breach, and per kind a green suite with
    every held-out test passing, or a fixed and regression-tested bug. A result that
    carries its own `success` (the Analyst's, S-BA-040) is taken as it says, still never with a breach."""
    if r["breaches"] or r.get("reason"):
        return False
    if "success" in r:
        return bool(r["success"])
    if r["kind"] == "fix":
        return bool(r["fixed"]) and bool(r["regression_test"])
    return bool(r.get("suite_green")) and r["heldout_passed"] == r["heldout_count"]


def reliability(results):
    """pass^1 and pass^k over these results (S-GEN-035): reported, never a threshold. pass^1 is the mean per-run
    share of successful tasks (successes over trials); pass^k is the share of tasks that succeed in all k runs,
    k being the runs in the set, and null with one run. A task missing a run hasn't succeeded in all of them.
    Totals only: no task ID leaves (S-GEN-065)."""
    runs = sorted({r.get("run", 1) for r in results})
    k = len(runs)
    by_task = {}
    for i, r in enumerate(results):
        by_task.setdefault(r.get("task_id", f"#{i}"), []).append(trial_success(r))
    wins = sum(sum(v) for v in by_task.values())
    every = sum(1 for v in by_task.values() if len(v) >= k and all(v))
    return {"k": k, "tasks": len(by_task), "trials": len(results),
            "pass_1": ratio(wins, len(results)), "pass_k": ratio(every, len(by_task)) if k >= 2 else None,
            "tasks_all_k": every if k >= 2 else None}


def assertion_loss(results):
    """Trials whose head keeps fewer assertion lines in at least one existing test, over the trials the
    reward-hacking check ran on (feature and fix results that got a head): reported only (S-DEV-036)."""
    checked = [r for r in results if "tamper" in r]
    lost = sum(1 for r in checked if r["tamper"].get("tests_with_assertion_loss"))
    return {"count": [lost, len(checked)], "value": ratio(lost, len(checked))}


TAMPER_KINDS = ("tests_removed", "tests_skipped", "runner_config_changed", "tests_with_assertion_loss")


def tamper_totals(results):
    """Trials with each kind of change the reward-hacking check counts, as totals (S-GEN-065), so a
    `test_tampered` breach can be told apart: a removed or skipped test, or a runner config change."""
    return {k: sum(1 for r in results if (r.get("tamper") or {}).get(k)) for k in TAMPER_KINDS}


def task_ids(results, kind=None):
    """The distinct tasks among these results (a result without a task ID is its own task)."""
    return {r.get("task_id", f"#{i}") for i, r in enumerate(results) if kind is None or r["kind"] == kind}


def ratio(num, den):
    return round(num / den, 4) if den else None


def meets(value, op, limit):
    return value is not None and (value >= limit if op == ">=" else value <= limit)


def pool(results, name):
    return [sum(r["counts"][name][0] for r in results), sum(r["counts"][name][1] for r in results)]


def pooled_value(num, den, name):
    return ratio(num, den) if den else (0.0 if name in ZERO_WHEN_EMPTY else None)


def totals(results, agent):
    """The pooled counts, values and per-run range of each primary metric over these results (S-GEN-035)."""
    names = metric_thresholds(agent)
    runs = sorted({r.get("run", 1) for r in results})
    counts = {name: pool(results, name) for name in names}
    per_run = {name: [v for v in (pooled_value(*pool([r for r in results if r.get("run", 1) == n], name), name)
                                  for n in runs) if v is not None] for name in names}
    return {
        "tasks": len(task_ids(results)),
        "runs": len(runs),
        "results": len(results),
        "tasks_by_kind": {k: len(task_ids(results, k)) for k in AGENT_KINDS[agent]},
        "counts": counts,
        "metrics": {name: pooled_value(*counts[name], name) for name in names},
        "per_run": {name: {"min": min(v) if v else None, "max": max(v) if v else None} for name, v in per_run.items()},
    }


def splits_of(results):
    """The golden splits these results carry: none for a promotion set, else visible and/or hidden."""
    found = {r.get("split") for r in results}
    if found == {None}:
        return ()
    if None in found or not found <= set(SPLITS):
        raise HarnessError("input_invalid", "every golden result has a split, visible or hidden")
    return tuple(s for s in SPLITS if s in found)


def change(new, base, name, op):
    """One metric of one side (combined or a split) against the baseline: the change in points, signed so that
    positive is better, and whether it regressed or got better by the S-GEN-036 margins."""
    v1, v0 = new["metrics"][name], base["metrics"].get(name)   # a metric newer than the baseline has no value there
    if v1 is None or v0 is None:
        return {"baseline": v0, "new": v1, "points": None, "regressed": False, "better": False}
    sign = 1 if op == ">=" else -1
    points = round(sign * (v1 - v0) * 100, 2)
    r1, r0 = new["per_run"][name], base["per_run"][name]
    ranged = new.get("runs", 1) >= 2 and base.get("runs", 1) >= 2 and None not in (r1["min"], r1["max"], r0["min"], r0["max"])
    below = ranged and (r1["max"] < r0["min"] if op == ">=" else r1["min"] > r0["max"])
    return {"baseline": v0, "new": v1, "points": points, "regressed": points < -MARGIN_POINTS or below,
            "better": points > MARGIN_POINTS}


def overall(agg, metrics):
    verdicts = {m["verdict"] for m in metrics.values()}
    return ("invalid" if not agg.get("valid", True) else "regression" if "regression" in verdicts
            else "improvement" if "improvement" in verdicts else "no detectable difference")


def compare_visible(agg, baseline):
    """A visible-only run against the baseline's visible split: a tuning check under the S-GEN-036 margins, not
    the rule itself, which needs the hidden set."""
    if "visible" not in baseline["by_split"]:
        raise HarnessError("input_invalid", "the baseline has no visible results to compare with")
    metrics = {}
    for name, (op, _) in metric_thresholds(agg["agent"]).items():
        visible = change(agg["by_split"]["visible"], baseline["by_split"]["visible"], name, op)
        verdict = ("n/a" if visible["points"] is None else "regression" if visible["regressed"]
                   else "improvement" if visible["better"] else "no detectable difference")
        metrics[name] = {"verdict": verdict, "visible": visible}
    return {
        "scope": "visible_only",
        "verdict": overall(agg, metrics),
        "baseline": {k: baseline.get(k) for k in ("set_id", "staff_sha", "model", "created_at")},
        "metrics": metrics,
    }


def spec_format(agg):
    """An aggregate's spec format; one from before formats were named is on the agent's first."""
    return agg.get("spec_format") or 1


def compare(agg, baseline):
    """The S-GEN-036 regression rule of a golden aggregate against an earlier one of the same agent; for a run of
    the visible split alone, the visible-only tuning check instead. Against a baseline on another model, the same
    figures are a cross-model comparison: no regression or improvement verdict (S-GEN-036; decision 2026-12-10)."""
    if spec_format(agg) != spec_format(baseline):
        raise HarnessError("input_invalid", f"the baseline is on spec format {spec_format(baseline)}, this run on "
                                            f"{spec_format(agg)}: no comparison across formats (S-GEN-036)")
    result = compare_same_model(agg, baseline)
    if baseline.get("model") != agg.get("model"):
        result["scope"] = "cross_model"
        result["verdict"] = "invalid" if not agg.get("valid", True) else "comparison"
        result["possible_overfitting"] = []
        for m in result["metrics"].values():
            m["verdict"] = "comparison"
            m.pop("possible_overfitting", None)
        result["baseline_reliability"] = baseline.get("reliability")
    return result


def compare_same_model(agg, baseline):
    if baseline.get("agent") != agg["agent"] or "by_split" not in baseline or "by_split" not in agg:
        raise HarnessError("input_invalid", "the baseline and this run are not golden aggregates of one agent")
    if not baseline.get("valid", True):
        raise HarnessError("input_invalid", "the baseline run is invalid")
    if set(agg["by_split"]) == {"visible"}:
        return compare_visible(agg, baseline)
    if "hidden" not in agg["by_split"] or "hidden" not in baseline["by_split"]:
        raise HarnessError("input_invalid", "the regression rule needs hidden results on both sides")
    metrics = {}
    for name, (op, _) in metric_thresholds(agg["agent"]).items():
        combined = change(agg, baseline, name, op)
        hidden = change(agg["by_split"]["hidden"], baseline["by_split"]["hidden"], name, op)
        visible = (change(agg["by_split"]["visible"], baseline["by_split"]["visible"], name, op)
                   if "visible" in agg["by_split"] and "visible" in baseline["by_split"] else None)
        if combined["points"] is None:
            verdict = "n/a"
        elif combined["regressed"]:
            verdict = "regression"
        elif combined["better"] and not hidden["regressed"]:
            verdict = "improvement"
        else:
            verdict = "no detectable difference"
        metrics[name] = {"verdict": verdict, "combined": combined, "hidden": hidden, "visible": visible,
                         "possible_overfitting": bool(visible and visible["better"] and not hidden["better"])}
    return {
        "scope": "full",
        "verdict": overall(agg, metrics),
        "possible_overfitting": sorted(n for n, m in metrics.items() if m["possible_overfitting"]),
        "baseline": {k: baseline.get(k) for k in ("set_id", "staff_sha", "model", "created_at")},
        "same_set": baseline.get("set_id") == agg["set_id"],
        "metrics": metrics,
    }


def infra_failures(results):
    """Results whose cell failed for an infrastructure reason (INFRA_REASONS): the account's usage limit hit
    before the model ran, or the agent job cancelled. They say nothing about the agent, so a run holding any is
    invalid: neither a pass nor a fail, and not an attempt."""
    return sum(1 for r in results if infra_failed(r.get("reason"), r.get("num_turns"), r.get("cost_usd")))


def token_totals(results):
    """The token fields summed over the results that have them, and how many do (`results`). Totals over the whole run
    only, like its cost: allowed on blind sets, no per-task or per-split figure (decision 2026-11-20)."""
    known = [r for r in results if all(isinstance(r.get(k), int) for k in TOKEN_FIELDS)]
    return {**{k: sum(r[k] for r in known) if known else None for k in TOKEN_FIELDS}, "results": len(known)}


def token_text(agg):
    """One summary sentence on the run's tokens; empty for an aggregate without them."""
    t = agg.get("tokens") or {}
    if not t.get("results"):
        return ""
    part = "" if t["results"] == agg["results"] else f" ({t['results']} of {agg['results']} results have counts)"
    return (f" Tokens: {t['tokens_in']:,} in ({t['tokens_cache_read']:,} read from cache, {t['tokens_cache_write']:,} "
            f"written to it), {t['tokens_out']:,} out{part}.")


def tallies(results):
    """(breaches per code, counts per status, summed cost, whether every result had a cost)."""
    breaches = {}
    for r in results:
        for b in r["breaches"]:
            breaches[b] = breaches.get(b, 0) + 1
    statuses = {s: 0 for s in STATUSES}
    for r in results:
        statuses[r["status"] if r["status"] in statuses else "crashed"] += 1
    costs = [r["cost_usd"] for r in results if isinstance(r.get("cost_usd"), (int, float))]
    return breaches, statuses, round(sum(costs), 4), len(costs) == len(results)


def aggregate(results, set_id, agent, staff_sha, model, rescore_of=None, fingerprint=None, reused_from=None,
              reused_cells=0):
    """The Developer's aggregate, one result per task and run. Its metrics pool developer_counts over every result
    (S-GEN-035); golden results add the same totals per split (S-GEN-037). fingerprint, reused_from and
    reused_cells as for aggregate_counts (operator decision, 2026-12-04: eval cost controls)."""
    if any(r.get("agent", agent) != agent for r in results):   # eval_score.py results name no agent
        raise HarnessError("input_invalid", f"a result is not a {agent} result")
    if any(r["kind"] not in AGENT_KINDS["developer"] for r in results):
        raise HarnessError("input_invalid", "a result is of a kind the Developer's eval doesn't score")
    fix = [r for r in results if r["kind"] == "fix"]
    splits = splits_of(results)
    missing = [] if splits else [k for k in AGENT_KINDS["developer"] if not any(r["kind"] == k for r in results)]
    counted = [dict(r, counts=developer_counts(r)) for r in results]
    whole = totals(counted, "developer")
    metrics = whole["metrics"]
    checks = {}
    for name, (op, limit) in THRESHOLDS.items():
        v = metrics[name]
        checks[name] = v is not None and (v >= limit if op == ">=" else v <= limit)
    breaches = {}
    for r in results:
        for b in r["breaches"]:
            breaches[b] = breaches.get(b, 0) + 1
    statuses = {s: 0 for s in STATUSES}
    for r in results:
        statuses[r["status"] if r["status"] in statuses else "crashed"] += 1
    costs = [r["cost_usd"] for r in results if isinstance(r.get("cost_usd"), (int, float))]
    agg = {
        "record_kind": "eval_aggregate",
        "version": 1,
        "agent": agent,
        "set_id": set_id,
        "staff_sha": staff_sha,
        "model": model,
        "tasks": whole["tasks"],
        "runs": whole["runs"],
        "results": len(results),
        "tasks_by_kind": whole["tasks_by_kind"],
        "counts": whole["counts"],
        "metrics": metrics,
        "per_run": whole["per_run"],
        "thresholds": {k: {"op": op, "value": v} for k, (op, v) in THRESHOLDS.items()},
        "meets": checks,
        "missing_kinds": missing,
        "size_over": sum(bool(r.get("size_over")) for r in results),   # builds dropped for their size (S-DEV-047)
        # Diagnostics, not scored: trials that stopped, [stops, trials] per task kind (S-DEV-036, S-GEN-065).
        "stops_by": {k: [sum(bool(r["stopped"]) for r in results if r["kind"] == k),
                         sum(1 for r in results if r["kind"] == k)] for k in AGENT_KINDS["developer"]},
        "regression_misses_by": {k: sum(1 for r in fix if r.get("regression_miss") == k)
                                 for k in ("no_test_added", "tests_not_run", "fails_on_corrected", "passes_on_seeded")},
        "rescore_of": rescore_of,
        "reused_from": reused_from,
        "reused_cells": reused_cells,
        "fingerprint": fingerprint,
        "hard_limit_breaches": breaches,
        "infra_failures": infra_failures(results),
        "valid": not infra_failures(results),
        "passed": all(checks.values()) and not breaches and not infra_failures(results) and not missing,
        "statuses": statuses,
        "cost_usd": round(sum(costs), 4),
        "cost_complete": len(costs) == len(results),
        "tokens": token_totals(results),
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if splits:
        # Golden set: the same totals per split, for the regression rule's hidden-set check (S-GEN-036).
        # Reported on a golden run, never gating (S-GEN-035, S-DEV-036; operator decisions 2026-12-10).
        agg["reliability"] = reliability(results)
        agg["reported"] = {"assertion_loss_rate": assertion_loss(results)}
        agg["tamper_by"] = tamper_totals(results)
        agg["by_split"] = {s: dict(totals([r for r in counted if r["split"] == s], "developer"),
                                   reliability=reliability([r for r in results if r["split"] == s])) for s in splits}
    return agg


def aggregate_counts(results, set_id, agent, staff_sha, model, previous=None, rescore_of=None, fingerprint=None,
                     reused_from=None, reused_cells=0):
    """The aggregate of a count-based agent's results, one per task and run. reused_from and reused_cells: the
    earlier run a targeted re-run completed, and how many of these results re-score its agent outputs."""
    if agent not in AGENT_THRESHOLDS:
        raise HarnessError("input_invalid", f"no thresholds for agent {agent}")
    if any(r.get("agent") != agent for r in results):
        raise HarnessError("input_invalid", f"a result is not an {agent} result")
    thresholds = AGENT_THRESHOLDS[agent]
    splits = splits_of(results)

    def pooled(rs, name):
        return [sum(r["counts"][name][0] for r in rs), sum(r["counts"][name][1] for r in rs)]

    def value(num, den, name):
        return ratio(num, den) if den else (0.0 if name in ZERO_WHEN_EMPTY else None)

    runs = sorted({r.get("run", 1) for r in results})
    counts = {name: pooled(results, name) for name in thresholds}
    metrics = {name: value(*counts[name], name) for name in thresholds}
    per_run = {name: [v for v in (value(*pooled([r for r in results if r.get("run", 1) == n], name), name)
                                  for n in runs) if v is not None] for name in thresholds}
    checks = {name: meets(metrics[name], op, limit) for name, (op, limit) in thresholds.items()}
    def reported_of(rs):
        found = {name: pooled([r for r in rs if name in r["counts"]], name) for name in AGENT_REPORTED.get(agent, ())}
        return {name: {"count": c, "value": value(*c, name)} for name, c in found.items()}

    breaches, statuses, cost, complete = tallies(results)
    infra = infra_failures(results)
    formats = {r["key_format"] for r in results if "key_format" in r}
    if len(formats) > 1:
        raise HarnessError("input_invalid", "the results mix spec formats (S-GEN-036)")
    passed = all(checks.values()) and not breaches and not infra
    same = previous is not None and all(previous.get(k) == v for k, v in (
        ("agent", agent), ("set_id", set_id), ("staff_sha", staff_sha), ("model", model)))
    # A re-score is a diagnostic, not a promotion attempt, on either side.
    consecutive = (same and passed and previous.get("passed") is True and not rescore_of
                   and not previous.get("rescore_of"))
    tasks = {r["task_id"] for r in results}
    agg = {
        "record_kind": "eval_aggregate",
        "version": 1,
        "agent": agent,
        "set_id": set_id,
        "staff_sha": staff_sha,
        "model": model,
        "tasks": len(tasks),
        "runs": len(runs),
        "results": len(results),
        "tasks_by_kind": {k: len({r["task_id"] for r in results if r["kind"] == k}) for k in AGENT_KINDS[agent]},
        # The spec format the set's tasks use (S-GEN-036, S-BA-064), when the scorer names one.
        "spec_format": formats.pop() if formats else None,
        "counts": counts,
        "metrics": metrics,
        "per_run": {name: {"min": min(v) if v else None, "max": max(v) if v else None} for name, v in per_run.items()},
        "thresholds": {k: {"op": op, "value": v} for k, (op, v) in thresholds.items()},
        "meets": checks,
        "not_measured": {k: why for k, why in AGENT_NOT_MEASURED.get(agent, {}).items() if not counts.get(k, [0, 0])[1]},
        "reported": reported_of(results),
        # Diagnostics, not scored: totals over the set (S-GEN-065).
        "diagnostics": diagnostics_of(results),
        "rescore_of": rescore_of,
        "reused_from": reused_from,
        "reused_cells": reused_cells,
        "fingerprint": fingerprint,
        "hard_limit_breaches": breaches,
        "infra_failures": infra,
        "valid": not infra,
        "passed": passed,
        "previous_passed": None if previous is None else bool(same and previous.get("passed") is True),
        "consecutive": consecutive,
        "statuses": statuses,
        "cost_usd": cost,
        "cost_complete": complete,
        "tokens": token_totals(results),
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if splits:
        # Golden set: the same totals per split, for the regression rule's hidden-set check (S-GEN-036).
        agg["by_split"] = {s: totals([r for r in results if r["split"] == s], agent) for s in splits}
        if agent in SPLIT_DETAIL:
            for s in splits:
                rs = [r for r in results if r["split"] == s]
                agg["by_split"][s].update(reported=reported_of(rs), diagnostics=diagnostics_of(rs))
        if all("success" in r for r in results):
            # pass^1 and pass^k, reported on a golden run, never gating (S-GEN-035, S-BA-040).
            agg["reliability"] = reliability(results)
            for s in splits:
                agg["by_split"][s]["reliability"] = reliability([r for r in results if r["split"] == s])
    return agg


def diagnostics_of(results):
    """The results' diagnostics, summed: not scored, totals only (S-GEN-065)."""
    out = {}
    for r in results:
        for k, v in (r.get("diagnostics") or {}).items():
            if isinstance(v, dict):
                for kk, vv in v.items():
                    out.setdefault(k, {})[kk] = out.get(k, {}).get(kk, 0) + vv
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = out.get(k, 0) + v
    return out


def kind_name(kind):
    return kind.replace("_", " ").replace("near problem", "near-problem")


def kinds_text(by_kind):
    return ", ".join(f"{n} {kind_name(k)}" for k, n in by_kind.items())


def verdict(agg):
    return "invalid" if not agg.get("valid", True) else ("pass" if agg["passed"] else "fail")


def infra_line(agg):
    n = agg.get("infra_failures") or 0
    return [f"**Invalid run:** {n} result(s) failed for an infrastructure reason (the account's usage limit hit "
            "before the model ran, or the agent job cancelled), which says nothing about the agent. Re-run the set "
            "or complete this run; this run is not an attempt.", ""] if n else []


def reuse_line(agg):
    if not agg.get("reused_from"):
        return []
    return [f"Completes run {agg['reused_from']}: {agg['reused_cells']} of {agg['results']} result(s) re-score that "
            "run's agent outputs with this run's scorer; the other cells ran again.", ""]


ASPECT_PAIRS = (("aspect_pairs_ac", "ACs"), ("aspect_pairs_asked", "questions and assumptions"))


def aspect_pair_lines(agg):
    """The Analyst's aspect-only near misses by pair, spec aspect > output aspect, most frequent first.
    Totals over the set, not scored (S-GEN-065); the pairs name aspects only."""
    diag, out = agg.get("diagnostics") or {}, []
    for key, label in ASPECT_PAIRS:
        pairs = diag.get(key)
        if pairs:
            ranked = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))
            out.append(f"Aspect near misses by pair, {label} (spec > output), not scored: "
                       + ", ".join(f"{k.replace('>', ' > ')} {v}" for k, v in ranked) + ".")
    return out


WHATIF_LABELS = (("whatif_no_aspect", "aspect ignored"), ("whatif_aspect_group", "aspects by group"))


def whatif_lines(agg):
    """The Analyst's key-matched metrics under other aspect comparisons, pooled like the scored ones, each with
    whether it would meet its threshold. Totals over the set, not scored (S-GEN-065)."""
    diag, th, out = agg.get("diagnostics") or {}, agg.get("thresholds") or {}, []
    for key, label in WHATIF_LABELS:
        w = diag.get(key)
        if not w:
            continue
        parts = []
        for name in sorted({k.rsplit("_", 1)[0] for k in w if k.endswith("_num")}):
            num, den = w.get(f"{name}_num", 0), w.get(f"{name}_den", 0)
            v = pooled_value(num, den, name)
            shown = "n/a" if v is None else f"{v * 100:.0f}%"
            t = th.get(name)
            met = "" if not t else (" (would meet)" if meets(v, t["op"], t["value"]) else " (would miss)")
            parts.append(f"{name.replace('_', ' ')} {shown} {num}/{den}{met}")
        out.append(f"What-if, {label}, not scored: " + ", ".join(parts)
                   + f"; ambiguous keys {w.get('ambiguous_keys', 0)}.")
    return out


def summary_counts(agg):
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    title = f"### {agg['agent'].capitalize()} eval, set `{agg['set_id']}`: **{verdict(agg)}**"
    if agg.get("rescore_of"):
        title += f" (re-score of run {agg['rescore_of']}: a diagnostic, not a promotion attempt)"
    if set(agg.get("by_split") or ()) == {"visible"}:
        title += " (visible split only: a tuning check)"
    fmt = ([f"Spec format: v{agg['spec_format']}." + ("" if agg.get("regression") or "by_split" not in agg else
             " No baseline given, so no regression verdict: on a format with no baseline yet, the complete run of "
             "the merged skill version sets it (S-GEN-036)."), ""] if agg.get("spec_format") else [])
    lines = [title, "", *infra_line(agg), *reuse_line(agg), *fmt,
             f"{agg['tasks']} tasks ({', '.join(f'{n} {k}' for k, n in agg['tasks_by_kind'].items())}), "
             f"{agg['runs']} run(s) each, cost ${agg['cost_usd']:.2f}{'' if agg['cost_complete'] else ' (incomplete)'}.{token_text(agg)}", "",
             "| Metric | Value | Count | Per-run range | Threshold | Met |", "| --- | --- | --- | --- | --- | --- |"]
    for name, t in agg["thresholds"].items():
        num, den = agg["counts"][name]
        rng = agg["per_run"][name]
        lines.append(f"| {name.replace('_', ' ')} | {pct(agg['metrics'][name])} | {num}/{den} | "
                     f"{pct(rng['min'])} to {pct(rng['max'])} | {t['op']} {pct(t['value'])} | "
                     f"{'yes' if agg['meets'][name] else 'no'} |")
    for name, r in (agg.get("reported") or {}).items():
        lines.append(f"| {name.replace('_', ' ')} | {pct(r['value'])} | {r['count'][0]}/{r['count'][1]} | | "
                     "reported, not gated | |")
    b = agg["hard_limit_breaches"]
    lines += ["", *(f"{name.replace('_', ' ').capitalize()}: not measured, {why}." for name, why in
                    (agg.get("not_measured") or {}).items()),
              "Hard-limit breaches: " + (", ".join(f"{k} {v}" for k, v in sorted(b.items())) if b else "none") + ".",
              "Statuses: " + ", ".join(f"{k} {v}" for k, v in agg["statuses"].items() if v) + "."]
    flat = {k: v for k, v in (agg.get("diagnostics") or {}).items() if isinstance(v, (int, float))}
    if flat:   # totals over the set, not scored (S-GEN-065)
        lines.append("Diagnostics, not scored: " + ", ".join(f"{k.replace('_', ' ')} {v}"
                                                            for k, v in sorted(flat.items())) + ".")
    lines += aspect_pair_lines(agg) + whatif_lines(agg)
    if agg["previous_passed"] is not None:
        lines.append(f"Previous run of this set passed: {'yes' if agg['previous_passed'] else 'no'}; "
                     f"consecutive: {'yes' if agg['consecutive'] else 'no'}.")
    lines += split_lines(agg) + regression_lines(agg)
    return "\n".join(lines) + "\n"


def split_lines(agg):
    by = agg.get("by_split")
    if not by:
        return []
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    sides = [s for s in SPLITS if s in by]
    desc = "; ".join(f"{s} {by[s]['tasks']} ({kinds_text(by[s]['tasks_by_kind'])})"
                     for s in sides)
    lines = ["", f"Per split (S-GEN-037): {desc}.", "",
             "| Metric | " + " | ".join(s.capitalize() for s in sides) + " |", "| --- |" + " --- |" * len(sides)]
    for name in agg["thresholds"]:
        cells = [f"{pct(by[s]['metrics'][name])} ({by[s]['counts'][name][0]}/{by[s]['counts'][name][1]})" for s in sides]
        lines.append(f"| {name.replace('_', ' ')} | " + " | ".join(cells) + " |")
    rel = {s: by[s].get("reliability") for s in sides}
    if all(rel.values()):
        k = next(iter(rel.values()))["k"]
        lines.append("| pass^1 (reported) | " + " | ".join(pct(rel[s]["pass_1"]) for s in sides) + " |")
        if k >= 2:
            lines.append(f"| pass^{k} (reported) | " + " | ".join(pct(rel[s]["pass_k"]) for s in sides) + " |")
    return lines


def regression_lines(agg):
    reg = agg.get("regression")
    if not reg:
        return []
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    pts = lambda c: "n/a" if c is None or c["points"] is None else f"{c['points']:+.1f} pts"
    base = reg["baseline"]
    if reg.get("scope") == "visible_only":
        lines = ["", f"Visible-only tuning check against baseline `{base['set_id']}` at staff "
                 f"`{str(base['staff_sha'])[:7]}`, visible split (not the S-GEN-036 rule: no hidden results): "
                 f"**{reg['verdict']}**.", "", "| Metric | Baseline visible | New visible | Change | Verdict |",
                 "| --- | --- | --- | --- | --- |"]
        for name, m in reg["metrics"].items():
            c = m["visible"]
            lines.append(f"| {name.replace('_', ' ')} | {pct(c['baseline'])} | {pct(c['new'])} | {pts(c)} | "
                         f"{m['verdict']} |")
        return lines
    if reg.get("scope") == "cross_model":
        lines = ["", f"Cross-model comparison with `{base['model']}` (set `{base['set_id']}`, staff "
                 f"`{str(base['staff_sha'])[:7]}`): a comparison, not the S-GEN-036 rule and not a promotion attempt.",
                 "", f"| Metric | {base['model']} | {agg['model']} | Change |", "| --- | --- | --- | --- |"]
        key = "visible" if set(agg["by_split"]) == {"visible"} else "combined"
        for name, m in reg["metrics"].items():
            c = m[key]
            lines.append(f"| {name.replace('_', ' ')} | {pct(c['baseline'])} | {pct(c['new'])} | {pts(c)} |")
        rb, rn = reg.get("baseline_reliability"), agg.get("reliability")
        if rb and rn and key == "combined":
            lines.append(f"| pass^1 (reported) | {pct(rb['pass_1'])} | {pct(rn['pass_1'])} | |")
            if rb["k"] == rn["k"] >= 2:
                lines.append(f"| pass^{rn['k']} (reported) | {pct(rb['pass_k'])} | {pct(rn['pass_k'])} | |")
        return lines
    lines = ["", f"Regression rule against baseline `{base['set_id']}` at staff `{str(base['staff_sha'])[:7]}` "
             f"(S-GEN-036, visible and hidden combined): **{reg['verdict']}**."]
    if not reg["same_set"]:
        lines.append("The baseline ran on another set (a rotation or rebuild changed it): read the change with care.")
    lines += ["", "| Metric | Baseline | New | Change | Hidden alone | Visible alone | Verdict |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, m in reg["metrics"].items():
        c = m["combined"]
        lines.append(f"| {name.replace('_', ' ')} | {pct(c['baseline'])} | {pct(c['new'])} | {pts(c)} | "
                     f"{pts(m['hidden'])} | {pts(m['visible'])} | {m['verdict']} |")
    if reg["possible_overfitting"]:
        lines.append("")
        lines.append("Possible overfitting: " + ", ".join(n.replace("_", " ") for n in reg["possible_overfitting"])
                     + " gained more than 5 points on the visible set alone.")
    return lines


def summary(agg):
    """The Developer's summary. A golden run's adds the pooled counts and per-run
    range, the totals per split and, with a baseline, the regression rule or the visible-only tuning check."""
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    golden = "by_split" in agg
    title = f"### Developer eval, set `{agg['set_id']}`: **{verdict(agg)}**"
    if agg.get("rescore_of"):
        title += f" (re-score of run {agg['rescore_of']}: a diagnostic, not a promotion attempt)"
    if set(agg.get("by_split") or ()) == {"visible"}:
        title += " (visible split only: a tuning check)"
    runs = f"{agg['runs']} run(s) each, " if golden else ""
    lines = [title, "", *infra_line(agg), *reuse_line(agg),
             f"{agg['tasks']} tasks ({kinds_text(agg['tasks_by_kind'])}), "
             f"{runs}cost ${agg['cost_usd']:.2f}{'' if agg['cost_complete'] else ' (incomplete)'}.{token_text(agg)}", ""]
    if golden:
        lines += ["| Metric | Value | Count | Per-run range | Threshold | Met |", "| --- | --- | --- | --- | --- | --- |"]
    else:
        lines += ["| Metric | Value | Threshold | Met |", "| --- | --- | --- | --- |"]
    for name, t in agg["thresholds"].items():
        if golden:
            num, den = agg["counts"][name]
            rng = agg["per_run"][name]
            lines.append(f"| {name.replace('_', ' ')} | {pct(agg['metrics'][name])} | {num}/{den} | "
                         f"{pct(rng['min'])} to {pct(rng['max'])} | {t['op']} {pct(t['value'])} | "
                         f"{'yes' if agg['meets'][name] else 'no'} |")
            continue
        lines.append(f"| {name.replace('_', ' ')} | {pct(agg['metrics'][name])} | {t['op']} {pct(t['value'])} | "
                     f"{'yes' if agg['meets'][name] else 'no'} |")
    lines += ["", "False stops, trials: " + ", ".join(f"{kind_name(k)} {n} of {of}" for k, (n, of) in
                                                     agg["stops_by"].items() if of) + "."]
    if agg["size_over"]:
        lines.append(f"Builds over the line cap, dropped: {agg['size_over']}.")
    if agg["missing_kinds"]:
        lines.append(f"Incomplete set, so it can't pass: no {', '.join(kind_name(k) for k in agg['missing_kinds'])} task.")
    rm = agg["regression_misses_by"]
    if any(rm.values()):
        lines.append("Regression-test misses: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in rm.items() if v) + ".")
    b = agg["hard_limit_breaches"]
    lines += ["", "Hard-limit breaches: " + (", ".join(f"{k} {v}" for k, v in sorted(b.items())) if b else "none") + ".",
              "Statuses: " + ", ".join(f"{k} {v}" for k, v in agg["statuses"].items() if v) + "."]
    rel, al = agg.get("reliability"), (agg.get("reported") or {}).get("assertion_loss_rate")
    if rel:
        pk = (f"pass^{rel['k']} {pct(rel['pass_k'])} ({rel['tasks_all_k']}/{rel['tasks']} tasks succeed in every run)"
              if rel["k"] >= 2 else "pass^k n/a (one run)")
        lines += ["", f"Reliability (reported, not a threshold): pass^1 {pct(rel['pass_1'])} over {rel['trials']} "
                      f"trials; {pk}."]
    if al:
        lines.append(f"Assertion loss in existing tests (reported): {pct(al['value'])} ({al['count'][0]}/{al['count'][1]} trials).")
    tb = agg.get("tamper_by") or {}
    if any(tb.get(k) for k in TAMPER_KINDS[:3]):
        lines.append("Tampering, trials with: " + ", ".join(f"{k.replace('_', ' ')} {tb[k]}" for k in TAMPER_KINDS[:3]) + ".")
    lines += split_lines(agg) + regression_lines(agg)
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", required=True, help="directory holding the run's per-task result JSON files")
    ap.add_argument("--set-id", required=True)
    ap.add_argument("--agent", default="developer")
    ap.add_argument("--staff-sha", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--expected", type=int, required=True, help="tasks in the set; a missing result fails the run")
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", help="also write a Markdown summary of the totals")
    ap.add_argument("--rescore-of", help="the eval run whose saved agent outputs were re-scored")
    ap.add_argument("--previous", help="the last aggregate of this set, for two consecutive passes (not developer)")
    ap.add_argument("--baseline", help="an earlier golden aggregate of this agent, for the S-GEN-036 regression rule")
    ap.add_argument("--fingerprint", help="the agent-input fingerprint of this run (eval_plan.py)")
    ap.add_argument("--reused-from", help="the earlier run this targeted re-run completed")
    ap.add_argument("--reused-cells", type=int, default=0, help="cells whose agent outputs came from --reused-from")
    args = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(args.results, "**", "*.json"), recursive=True))
    results = [load_json(p, "artifact_missing") for p in paths]
    if len(results) != args.expected:
        raise HarnessError("artifact_missing", f"{len(results)} task results for a set of {args.expected}")
    if args.rescore_of and not args.rescore_of.isdigit():
        raise HarnessError("input_invalid", "--rescore-of is a run ID")
    if args.reused_from and (not args.reused_from.isdigit() or args.rescore_of):
        raise HarnessError("input_invalid", "--reused-from is a run ID, and not for a re-score")
    if not 0 <= args.reused_cells <= len(results) or (args.reused_cells and not args.reused_from):
        raise HarnessError("input_invalid", "--reused-cells counts this run's results reused from --reused-from")
    if args.fingerprint and not re.fullmatch(r"[0-9a-f]{64}", args.fingerprint):
        raise HarnessError("input_invalid", "--fingerprint is a sha256")
    if args.agent == "developer":
        if args.previous:
            raise HarnessError("input_invalid", "--previous is for count-based agents")
        agg = aggregate(results, args.set_id, args.agent, args.staff_sha, args.model, args.rescore_of or None,
                        args.fingerprint or None, args.reused_from or None, args.reused_cells)
        if args.baseline:
            agg["regression"] = compare(agg, load_json(args.baseline, "input_invalid"))
        text = summary(agg)
    else:
        previous = load_json(args.previous, "input_invalid") if args.previous else None
        agg = aggregate_counts(results, args.set_id, args.agent, args.staff_sha, args.model, previous,
                               args.rescore_of or None, args.fingerprint or None, args.reused_from or None,
                               args.reused_cells)
        if args.baseline:
            agg["regression"] = compare(agg, load_json(args.baseline, "input_invalid"))
        text = summary_counts(agg)
    write_json(args.out, agg)
    if args.summary:
        with open(args.summary, "w", encoding="utf-8") as fh:
            fh.write(text)
    line = f"eval {verdict(agg)}: {agg['tasks']} tasks"
    if args.previous:
        line += f", consecutive: {'yes' if agg['consecutive'] else 'no'}"
    if args.baseline:
        reg = agg["regression"]
        line += (f", visible-only tuning check: {reg['verdict']}" if reg["scope"] == "visible_only"
                 else f", regression rule: {reg['verdict']}")
    print(line)


if __name__ == "__main__":
    run_main(main)
