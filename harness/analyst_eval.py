"""Analyst evals (S-BA-040, S-GEN-041, S-GEN-067): check a seeded intake task before it is stored.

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
    args = ap.parse_args()
    {"check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
