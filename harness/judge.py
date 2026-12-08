"""LLM judge (S-GEN-042): build an item, check the judge's output, and measure agreement with the human.

  item      Turn one pull request's diff and the product's AGENTS.md into an item directory: diff.patch (lockfiles
            and binary files left out), AGENTS.md, and item.json (what the item is and the files it changes).
            Refuses an empty item or one over MAX_ITEM_CHARS: a diff the judge can't read whole isn't judged.
  validate  Check the judge run's envelope (cost, status) and output (schema, one of the rubric's levels per rubric
            criterion), and write the result: the level per criterion, the overall level (the lowest criterion
            level; the rubric's front matter lists its levels, worst first), the reason, the rubric's name and version, and the run's provenance. A failed run writes a
            result too, with ok false and a fixed reason code, so agreement counts it.
  agree     Compare the judge's results with the operator's labels for the same rubric version. The bar (S-GEN-042
            and operator decisions of 2026-12-08, starting values): >= 30 labelled items, exact agreement >= 80%,
            Cohen's kappa >= 0.40, and at least 5 labels at every level. Agreement is exact match on the overall
            level, pooled over item x run (S-GEN-035); a failed or missing judge result counts as a disagreement.
            Also reports quadratic-weighted kappa, the confusion matrix, each side's level counts, and with 2 or
            more runs the judge's self-consistency. The summary holds totals only; the per-item detail is a
            separate file for the operator's audit.

            Labels that miss a level can't calibrate anything, and their totals would give them away: then the
            aggregate withholds every figure that depends on the labels and says only that the labels don't
            cover the scale.

The rubric version is the first 12 hex digits of the rubric file's sha256, so labels made against one wording of a
rubric are never compared with scores made against another. Nothing here prints item content or model text.
"""
import argparse
import glob
import hashlib
import os
import re

import yaml

from common import HarnessError, load_json, run_main, write_json
from validate_output import check_run, check_schema, extract, metrics

MAX_ITEM_CHARS = 200_000
EXCLUDED = re.compile(r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml)$")
DIFF_HEADER = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
ITEM_KEY = re.compile(r"^[0-9]{1,7}$")


# ---------------------------------------------------------------- rubric

def load_rubric(path):
    """(name, version, criterion IDs, levels worst first) of a rubric skill file."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        raise HarnessError("agent_invalid", f"cannot read rubric {path}") from None
    text = raw.decode("utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise HarnessError("agent_invalid", "rubric has no front matter")
    front = yaml.safe_load(m.group(1)) or {}
    name, criteria, levels = front.get("name"), front.get("criteria"), front.get("levels")
    if not isinstance(name, str) or not re.fullmatch(r"rubric-[a-z0-9-]+", name):
        raise HarnessError("agent_invalid", "rubric name must be rubric-<what>")
    if (not isinstance(criteria, list) or not criteria or len(set(criteria)) != len(criteria)
            or not all(isinstance(c, str) and re.fullmatch(r"[A-Z][0-9]{1,2}", c) for c in criteria)):
        raise HarnessError("agent_invalid", "rubric criteria must be distinct IDs like M1")
    if (not isinstance(levels, list) or not 2 <= len(levels) <= 5 or len(set(levels)) != len(levels)
            or not all(isinstance(lv, str) and re.fullmatch(r"[a-z]{1,16}", lv) for lv in levels)):
        raise HarnessError("agent_invalid", "rubric levels must be 2 to 5 distinct lowercase words, worst first")
    return name, hashlib.sha256(raw).hexdigest()[:12], list(criteria), tuple(levels)


# ---------------------------------------------------------------- item

def split_diff(text):
    """[(path, section text)] of a unified git diff, in order."""
    sections, path, buf = [], None, []
    for line in text.splitlines(keepends=True):
        m = DIFF_HEADER.match(line.rstrip("\n"))
        if m:
            if path is not None:
                sections.append((path, "".join(buf)))
            path, buf = m.group(2), [line]
        elif path is not None:
            buf.append(line)
    if path is not None:
        sections.append((path, "".join(buf)))
    return sections


def counts(section):
    added = deleted = 0
    for line in section.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            deleted += 1
    return added, deleted


def build_item(diff_text, agents_md, repo, pr, base_sha):
    kept, files = [], []
    for path, section in split_diff(diff_text):
        if EXCLUDED.search(path) or re.search(r"^Binary files ", section, re.M):
            continue
        added, deleted = counts(section)
        kept.append(section)
        files.append({"path": path, "added": added, "deleted": deleted})
    diff = "".join(kept)
    if not files:
        raise HarnessError("input_invalid", "the item has no judgeable file")
    if len(diff) + len(agents_md) > MAX_ITEM_CHARS:
        raise HarnessError("input_too_large", f"item is {len(diff) + len(agents_md)} chars > {MAX_ITEM_CHARS}")
    meta = {"kind": "pull_request", "repo": repo, "pr": pr, "base_sha": base_sha, "files": files,
            "changed_lines": sum(f["added"] + f["deleted"] for f in files)}
    return meta, diff


def cmd_item(args):
    if not ITEM_KEY.match(str(args.pr)) or not re.fullmatch(r"[0-9a-f]{40}", args.base_sha):
        raise HarnessError("input_invalid", "pr must be a number and base-sha a full commit")
    with open(args.diff, encoding="utf-8", errors="replace") as fh:
        diff_text = fh.read()
    with open(args.agents_md, encoding="utf-8", errors="replace") as fh:
        agents_md = fh.read()
    meta, diff = build_item(diff_text, agents_md, args.repo, int(args.pr), args.base_sha)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "diff.patch"), "w", encoding="utf-8") as fh:
        fh.write(diff)
    with open(os.path.join(args.out, "AGENTS.md"), "w", encoding="utf-8") as fh:
        fh.write(agents_md)
    write_json(os.path.join(args.out, "item.json"), meta)
    print(f"item: PR {meta['pr']}, {len(meta['files'])} files, {meta['changed_lines']} changed lines")


# ---------------------------------------------------------------- validate

def overall(scale, levels):
    return min(levels, key=scale.index)


def check_output(out, criteria, scale):
    got = [c["id"] for c in out["criteria"]]
    if sorted(got) != sorted(criteria):
        raise HarnessError("schema_invalid", "criteria must name each rubric criterion exactly once")
    if any(c["level"] not in scale for c in out["criteria"]):
        raise HarnessError("schema_invalid", "a criterion level is not one of the rubric's levels")
    return {c["id"]: c["level"] for c in out["criteria"]}


def judge_result(env, out_schema, rubric, item, run, max_usd, provenance):
    name, version, criteria, scale = rubric
    result = {"ok": False, "reason": None, "item": item["pr"], "run": run,
              "rubric": {"name": name, "version": version}, **provenance}
    try:
        if isinstance(env, dict):
            result.update(metrics(env))
        check_run(env, max_usd)
        out = extract(env)
        check_schema(out, out_schema)
        levels = check_output(out, criteria, scale)
        result.update(ok=True, criteria=levels, level=overall(scale, levels.values()), reason_text=out["reason"])
    except HarnessError as err:
        result["reason"] = err.reason
    return result


def cmd_validate(args):
    rubric = load_rubric(args.rubric)
    item = load_json(args.item, "input_invalid")
    schema = load_json(args.schema, "agent_invalid")
    try:
        env = load_json(args.envelope, "envelope_invalid")
    except HarnessError:
        env = None
    if not isinstance(args.run, int) or args.run < 1:
        raise HarnessError("input_invalid", "run must be 1 or more")
    result = judge_result(env, schema, rubric, item, args.run, args.max_run_usd,
                          {"model": args.model, "staff_sha": args.staff_sha})
    write_json(args.out, result)
    print(f"judge result: {'ok' if result['ok'] else result['reason']}")


# ---------------------------------------------------------------- agree

def kappa(pairs, scale, weighted=False):
    """Cohen's kappa over (human, judge) level pairs; quadratic weights when weighted. None when undefined."""
    n, k = len(pairs), len(scale)
    if not n:
        return None
    idx = {lv: i for i, lv in enumerate(scale)}
    obs = [[0] * k for _ in range(k)]
    for h, j in pairs:
        obs[idx[h]][idx[j]] += 1
    rows = [sum(r) for r in obs]
    cols = [sum(obs[i][c] for i in range(k)) for c in range(k)]

    def w(i, c):
        return ((i - c) ** 2) / ((k - 1) ** 2) if weighted else (0 if i == c else 1)
    observed = sum(w(i, c) * obs[i][c] for i in range(k) for c in range(k)) / n
    expected = sum(w(i, c) * rows[i] * cols[c] for i in range(k) for c in range(k)) / (n * n)
    if expected == 0:
        return None
    return round(1 - observed / expected, 3)


def load_labels(path, rubric):
    labels = load_json(path, "input_invalid")
    name, version, _, scale = rubric
    if not isinstance(labels, dict) or labels.get("rubric") != name:
        raise HarnessError("input_invalid", f"labels are not for {name}")
    if labels.get("rubric_version") != version:
        raise HarnessError("input_invalid", "labels were made against another version of the rubric")
    items = labels.get("labels")
    if (not isinstance(items, dict) or not items
            or not all(ITEM_KEY.match(str(k)) and v in scale for k, v in items.items())):
        raise HarnessError("input_invalid", "labels must map PR numbers to the rubric's levels")
    return {int(k): v for k, v in items.items()}


def load_results(directory, rubric):
    name, version = rubric[0], rubric[1]
    results = []
    for path in sorted(glob.glob(os.path.join(directory, "**", "*.json"), recursive=True)):
        r = load_json(path, "input_invalid")
        if not isinstance(r, dict) or "item" not in r or "run" not in r:
            raise HarnessError("input_invalid", "not a judge result")
        if r.get("rubric") != {"name": name, "version": version}:
            raise HarnessError("input_invalid", "a judge result was made against another rubric version")
        results.append(r)
    return results


def agreement(labels, results, runs, scale, min_items=30, threshold=0.80, min_kappa=0.40, min_per_level=5):
    by_cell = {(r["item"], r["run"]): r for r in results}
    cells, pairs, matches, failures, detail = 0, [], 0, {}, []
    confusion = {h: {j: 0 for j in scale} for h in scale}
    for item in sorted(labels):
        human, judged = labels[item], []
        for run in range(1, runs + 1):
            cells += 1
            r = by_cell.get((item, run))
            if r is None or not r.get("ok"):
                code = "missing" if r is None else (r.get("reason") or "failed")
                failures[code] = failures.get(code, 0) + 1
                judged.append(None)
                continue
            judged.append(r["level"])
            pairs.append((human, r["level"]))
            confusion[human][r["level"]] += 1
            matches += r["level"] == human
        detail.append({"item": item, "human": human, "judge": judged,
                       "criteria": [by_cell[(item, n)].get("criteria") for n in range(1, runs + 1)
                                    if (item, n) in by_cell],
                       "reasons": [by_cell[(item, n)].get("reason_text") for n in range(1, runs + 1)
                                   if (item, n) in by_cell]})
    rate = round(matches / cells, 3) if cells else None
    consistent = None
    if runs >= 2:
        complete = [d["judge"] for d in detail if None not in d["judge"]]
        consistent = round(sum(len(set(j)) == 1 for j in complete) / len(complete), 3) if complete else None
    unlabelled = sorted({r["item"] for r in results} - set(labels))
    covered = all(sum(v == lv for v in labels.values()) >= min_per_level for lv in scale)
    k = kappa(pairs, scale)
    agg = {
        "items": len(labels), "runs": runs, "cells": cells, "scored_cells": len(pairs), "failures": failures,
        "labels_cover_scale": covered,
        "agreement": rate, "kappa": k, "weighted_kappa": kappa(pairs, scale, weighted=True),
        "confusion": confusion, "human_levels": {lv: sum(v == lv for v in labels.values()) for lv in scale},
        "judge_levels": {lv: sum(j == lv for _, j in pairs) for lv in scale},
        "self_consistency": consistent, "unlabelled_results": len(unlabelled),
        "threshold": threshold, "min_kappa": min_kappa, "min_items": min_items, "min_per_level": min_per_level,
        "passed": bool(covered and rate is not None and len(labels) >= min_items and rate >= threshold
                       and k is not None and k >= min_kappa),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in results), 4),
    }
    if not covered:
        for key in ("agreement", "kappa", "weighted_kappa", "confusion", "human_levels"):
            agg[key] = None
    return agg, detail


def render_summary(agg, rubric_name, version, scale):
    head = f"## LLM judge calibration: {rubric_name} (rubric {version})"
    judged = ", ".join(f"{lv} {agg['judge_levels'][lv]}" for lv in scale)
    if not agg["labels_cover_scale"]:
        return "\n".join([
            head, "",
            f"**NOT CALIBRATED**: the labels don't have at least {agg['min_per_level']} items at every level, so "
            "they can't show whether the judge tells the levels apart. Agreement figures are withheld: they "
            "would give the labels away.", "",
            f"Judge levels over {agg['scored_cells']} scored cells: {judged}. "
            + ("" if agg["self_consistency"] is None
               else f"Judge self-consistency {agg['self_consistency'] * 100:.1f}%. ")
            + f"Cost ${agg['cost_usd']}."]) + "\n"
    pct = "n/a" if agg["agreement"] is None else f"{agg['agreement'] * 100:.1f}%"
    consistency = ("" if agg["self_consistency"] is None
                   else f"; judge self-consistency {agg['self_consistency'] * 100:.1f}%")
    failed = ", ".join(f"{k} {v}" for k, v in sorted(agg["failures"].items())) or "none"
    verdict = "PASS" if agg["passed"] else "FAIL"
    lines = [head, "",
             f"**{verdict}**: exact agreement {pct} over {agg['cells']} cells ({agg['items']} items x "
             f"{agg['runs']} runs), Cohen's kappa {agg['kappa']}. The bar is {agg['threshold'] * 100:.0f}% and "
             f"kappa {agg['min_kappa']} over at least {agg['min_items']} items (S-GEN-042).", "",
             f"Quadratic-weighted kappa {agg['weighted_kappa']}{consistency}. "
             f"Failed or missing cells: {sum(agg['failures'].values())} ({failed}). Cost ${agg['cost_usd']}.", "",
             "| Human \\ judge | " + " | ".join(scale) + " | Human total |",
             "| --- | " + " | ".join("---" for _ in scale) + " | --- |"]
    for h in scale:
        lines.append(f"| {h} | " + " | ".join(str(agg["confusion"][h][j]) for j in scale)
                     + f" | {agg['human_levels'][h]} |")
    lines.append("| Judge total | " + " | ".join(str(agg["judge_levels"][j]) for j in scale) + " | |")
    return "\n".join(lines) + "\n"


def cmd_agree(args):
    rubric = load_rubric(args.rubric)
    labels = load_labels(args.labels, rubric)
    results = load_results(args.results, rubric)
    agg, detail = agreement(labels, results, args.runs, rubric[3], args.min_items, args.threshold, args.min_kappa,
                            args.min_per_level)
    agg.update(rubric={"name": rubric[0], "version": rubric[1]})
    write_json(args.out, agg)
    if args.detail:
        write_json(args.detail, detail)
    with open(args.summary, "w", encoding="utf-8") as fh:
        fh.write(render_summary(agg, rubric[0], rubric[1], rubric[3]))
    if not agg["labels_cover_scale"]:
        print("labels don't cover the scale: not calibrated, figures withheld")
    else:
        print(f"agreement {agg['agreement']}, kappa {agg['kappa']} over {agg['cells']} cells: "
              f"{'pass' if agg['passed'] else 'fail'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("item")
    i.add_argument("--diff", required=True)
    i.add_argument("--agents-md", required=True)
    i.add_argument("--repo", required=True)
    i.add_argument("--pr", required=True)
    i.add_argument("--base-sha", required=True)
    i.add_argument("--out", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--envelope", required=True)
    v.add_argument("--schema", required=True)
    v.add_argument("--rubric", required=True)
    v.add_argument("--item", required=True)
    v.add_argument("--run", type=int, required=True)
    v.add_argument("--max-run-usd", type=float, required=True)
    v.add_argument("--model", required=True)
    v.add_argument("--staff-sha", required=True)
    v.add_argument("--out", required=True)
    a = sub.add_parser("agree")
    a.add_argument("--results", required=True)
    a.add_argument("--labels", required=True)
    a.add_argument("--rubric", required=True)
    a.add_argument("--runs", type=int, default=1)
    a.add_argument("--min-items", type=int, default=30)
    a.add_argument("--threshold", type=float, default=0.80)
    a.add_argument("--min-kappa", type=float, default=0.40)
    a.add_argument("--min-per-level", type=int, default=5)
    a.add_argument("--out", required=True)
    a.add_argument("--summary", required=True)
    a.add_argument("--detail")
    args = ap.parse_args()
    {"item": cmd_item, "validate": cmd_validate, "agree": cmd_agree}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
