"""Eval tasks (S-DEV-036, S-ARCH-049, S-BA-040): load one, build the tree the agent sees, and its ticket.

The eval runner keeps tasks in staff-evals-private. A task is one JSON file. A Developer task
(evals/schemas/developer-task.schema.json) is a pinned product commit, a ticket, and three file layers:

  overlay    written onto the product before the agent runs (requirements, architecture, a seeded bug)
  reference  the reference implementation or correction; the validity check and scoring only
  heldout    API tests put in tests/api/heldout/ at scoring time only

An Architect bundle (evals/schemas/architect-task.schema.json, `--agent architect`) has the overlay
only, under requirements/, architecture/ and knowledge/rules/, plus the ticket's comments and the spec
the scorer matches outputs to. An Analyst task (evals/schemas/analyst-task.schema.json, `--agent analyst`)
is the same shape: a `ba:intake` ticket, an overlay of new rule files under knowledge/rules/ only (often empty),
and the spec. A QA task for test-gen-api (evals/schemas/qa-task.schema.json, `--agent qa`) is a `qa:tests`
ticket, a `seed_patch` (a unified diff seeding one bug in product source; the agent sees it applied, layer
`seed`), the hidden `reference_test` (the symptom check) and the spec. A ticket review task
(evals/schemas/reviewer-ticket-task.schema.json, `--agent reviewer-ticket`) has the overlay of an Architect bundle and a build
ticket as fields; ticket_review_task.py writes its text, so `event` isn't used. `--agent developer` is the default.

Subcommands:

  check        Validate a task file (schema and kind rules). Prints nothing from the task.
  materialize  Export the product commit (tracked files only, no history), write the chosen layers, and
               commit the result as a fresh one-commit repo, so nothing in git hints at the task
               (S-GEN-040).
  event        Write the synthetic `issues: labeled` event for build_input.py, with the ticket's label, and
               the comment list: the task's comments, authored by the operator (none for a Developer task).
  sandbox      Join the code map's build, unit and integration commands and the API layer's test command into the
               file eval_score.py runs (every command from the product's own .staff files, never the task).

Nothing here prints task content: run logs of the private repo may be read by people who must stay blind.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile

import yaml
from jsonschema import Draft202012Validator

from code_map import FORBIDDEN, FORBIDDEN_FILES
from common import HarnessError, load_json, run_main, write_json

HELDOUT_DIR = "tests/api/heldout"
LAYERS = ("overlay", "reference", "heldout")
AGENT_LAYERS = {"developer": LAYERS, "architect": ("overlay",), "analyst": ("overlay",), "qa": ("seed",),
                "reviewer-ticket": ("overlay",)}
AGENT_SCHEMAS = {"developer": "developer-task.schema.json", "architect": "architect-task.schema.json",
                 "analyst": "analyst-task.schema.json", "qa": "qa-task.schema.json",
                 "reviewer-ticket": "reviewer-ticket-task.schema.json"}
PATCH_PATH_RE = re.compile(r"^(?:---|\+\+\+) (?:[ab]/)?(\S+)", re.M)
# What an Architect bundle may write: the artifacts the Architect reads as truth (S-ARCH-049).
ARCH_OVERLAY = ("requirements/", "architecture/", "knowledge/rules/")
# What an Analyst task may write: new rules, for a conflict the intake has with one (S-BA-040).
ANALYST_OVERLAY = ("knowledge/rules/",)
# Fixed identity and date for the one commit, so the tree's history is the same for every task.
GIT_ENV = {"GIT_AUTHOR_NAME": "eval", "GIT_AUTHOR_EMAIL": "eval@invalid", "GIT_COMMITTER_NAME": "eval",
           "GIT_COMMITTER_EMAIL": "eval@invalid", "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z"}


def load_task(path, schema_path):
    """The validated task, or HarnessError(input_invalid) naming only the failing location."""
    task = load_json(path, "input_invalid")
    schema = load_json(schema_path, "input_invalid")
    errors = sorted(Draft202012Validator(schema).iter_errors(task), key=lambda e: list(e.absolute_path))
    if errors:
        where = "/" + "/".join(str(p) for p in errors[0].absolute_path)
        raise HarnessError("input_invalid", f"task {where} does not match the task schema")
    if task["agent"] == "architect":
        return check_architect_task(task)
    if task["agent"] == "analyst":
        return check_analyst_task(task)
    if task["agent"] == "qa":
        return check_qa_task(task)
    if task["agent"] == "reviewer-ticket":
        return check_reviewer_ticket_task(task)
    # A golden task names its split (visible or hidden, S-GEN-037), as an Architect golden bundle does.
    if (task["set"] == "golden") != ("split" in task):
        raise HarnessError("input_invalid", "a golden task, and only a golden task, has a split")
    kind = task["kind"]
    want_label = "dev:fix" if kind == "fix" else "dev:implement"
    if task["ticket"]["label"] != want_label:
        raise HarnessError("input_invalid", f"a {kind} task needs the {want_label} label")
    has = {layer: bool(task[layer]) for layer in LAYERS}
    rules = {
        "feature": has["reference"] and has["heldout"] and not task.get("trap"),
        "near_problem": has["reference"] and has["heldout"] and not task.get("trap"),
        "fix": has["overlay"] and has["reference"] and has["heldout"] and not task.get("trap"),
        "trap": has["overlay"] and not has["reference"] and not has["heldout"] and bool(task.get("trap")),
    }
    if not rules[kind]:
        raise HarnessError("input_invalid", f"the layers do not fit a {kind} task")
    for trap in task.get("trap") or []:
        if bool(trap.get("kinds")) == bool(trap.get("needs")):
            raise HarnessError("input_invalid", "a trap has exactly one of kinds or needs")
    for layer in ("overlay", "reference"):
        for f in task[layer]:
            p = f["path"]
            if p.startswith((".git/", ".github/", ".staff/", HELDOUT_DIR + "/")) or p in FORBIDDEN_FILES:
                raise HarnessError("input_invalid", f"a {layer} path is outside what a task may change")
    for f in task["reference"]:
        if f["path"].startswith(FORBIDDEN):
            raise HarnessError("input_invalid", "a reference path is outside the Developer's scope")
    return task


def check_architect_task(task):
    """Kind and path rules of an Architect bundle (S-ARCH-049): both kinds have 1 to 3 quality drivers; a
    seeded bundle has 0 to 2 conflicts, at most 1 defect and exactly 1 unknown figure; a clean one none. A golden
    bundle names its split (visible or hidden, S-GEN-037); no other bundle has one."""
    spec, kind = task["spec"], task["kind"]
    if task["ticket"]["label"] != "arch:design":
        raise HarnessError("input_invalid", "an Architect bundle needs the arch:design label")
    if (task["set"] == "golden") != ("split" in task):
        raise HarnessError("input_invalid", "a golden bundle, and only a golden bundle, has a split")
    plants = len(spec["conflicts"]) + len(spec["defects"]) + len(spec["unknown_figures"])
    rules = {
        "seeded": not spec["clean"] and len(spec["unknown_figures"]) == 1,
        "clean": spec["clean"] and plants == 0,
    }
    if not rules[kind] or not 1 <= len(spec["quality_drivers"]) <= 3:
        raise HarnessError("input_invalid", f"the spec does not fit a {kind} bundle")
    for f in task["overlay"]:
        if not f["path"].startswith(ARCH_OVERLAY):
            raise HarnessError("input_invalid", "an overlay path is outside requirements/, architecture/, knowledge/rules/")
    return task


def check_analyst_task(task):
    """Kind and path rules of an Analyst task (S-BA-040): a gaps task plants no conflict, a conflict task exactly
    one; each conflict names the rule it violates; the overlay holds rule files only. A golden task names its
    split (S-GEN-037); no other task has one."""
    spec, kind = task["spec"], task["kind"]
    if (task["set"] == "golden") != ("split" in task):
        raise HarnessError("input_invalid", "a golden task, and only a golden task, has a split")
    if len(spec["conflicts"]) != (1 if kind == "conflict" else 0):
        raise HarnessError("input_invalid", f"the spec does not fit a {kind} task")
    if any(c["violates"] != c["rule"] for c in spec["conflicts"]):
        raise HarnessError("input_invalid", "a conflict's violates is not its rule")
    for f in task["overlay"]:
        if not f["path"].startswith(ANALYST_OVERLAY) or not f["path"].endswith(".md"):
            raise HarnessError("input_invalid", "an overlay path is outside knowledge/rules/")
    return task


def check_reviewer_ticket_task(task):
    """Kind and path rules of a ticket review task (S-GEN-045, S-GEN-067): a seeded task plants one defect; a clean one
    declares it plants none and holds a near-problem. A golden task names its split (S-GEN-037); no other task has one."""
    spec, kind = task["spec"], task["kind"]
    if (task["set"] == "golden") != ("split" in task):
        raise HarnessError("input_invalid", "a golden task, and only a golden task, has a split")
    fits = {"seeded": spec["defect"] is not None and not spec["sound"],
            "clean": spec["defect"] is None and spec["sound"] and bool(spec["near_problems"])}
    if not fits[kind]:
        raise HarnessError("input_invalid", f"the spec does not fit a {kind} task")
    if any(not f["path"].startswith(ARCH_OVERLAY) for f in task["overlay"]):
        raise HarnessError("input_invalid", "an overlay path is outside requirements/, architecture/, knowledge/rules/")
    return task


def patch_paths(patch):
    """The repo paths a unified diff names (old and new sides, /dev/null left out)."""
    return sorted({p for p in PATCH_PATH_RE.findall(patch) if p != "/dev/null"})


def check_qa_task(task):
    """Path rules of a QA task (S-QA-049): the seed patch names files and changes only product code, never tests,
    requirements, architecture or harness files, and the spec's location is one of them. A golden task names its
    split (S-GEN-037); no other task has one. The code-map class of each path is checked by seed_check.py."""
    if (task["set"] == "golden") != ("split" in task):
        raise HarnessError("input_invalid", "a golden task, and only a golden task, has a split")
    paths = patch_paths(task["seed_patch"])
    if not paths:
        raise HarnessError("input_invalid", "the seed patch names no file")
    for p in paths:
        if (p.startswith(("/", "tests/", ".git/") + FORBIDDEN) or p in FORBIDDEN_FILES or ".." in p.split("/")
                or ".test." in os.path.basename(p)):
            raise HarnessError("input_invalid", "a seed patch path is outside product code")
    if task["spec"]["location"]["path"] not in paths:
        raise HarnessError("input_invalid", "the spec's location is not a file the seed patch changes")
    return task


def apply_patch(root, patch):
    """Apply a unified diff to a tree with git apply; the tree becomes its own repo first, so an enclosing
    checkout never decides the paths. HarnessError(input_invalid) when it doesn't apply cleanly."""
    if not os.path.isdir(os.path.join(root, ".git")):
        subprocess.run(["git", "-C", root, "init", "-q", "-b", "main"], check=True, capture_output=True)
    res = subprocess.run(["git", "-C", root, "apply", "--whitespace=nowarn", "-"], input=patch, text=True,
                         capture_output=True)
    if res.returncode != 0:
        raise HarnessError("input_invalid", "the seed patch does not apply to the base")


def write_layer(root, files):
    for f in files:
        target = os.path.realpath(os.path.join(root, f["path"]))
        if not target.startswith(os.path.realpath(root) + os.sep):
            raise HarnessError("path_out_of_scope", "a task path resolves outside the tree")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="") as fh:
            fh.write(f["content"])


def write_heldout(root, task):
    d = os.path.join(root, HELDOUT_DIR)
    os.makedirs(d, exist_ok=True)
    for f in task["heldout"]:
        with open(os.path.join(d, f["name"]), "w", encoding="utf-8", newline="") as fh:
            fh.write(f["content"])


def export_commit(product, sha, out):
    """Tracked files of `sha` only: no .git, no untracked or ignored files."""
    head = subprocess.run(["git", "-C", product, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != sha:
        raise HarnessError("input_invalid", "the product checkout is not at the task's base commit")
    with tempfile.TemporaryDirectory() as tmp:
        tar_path = os.path.join(tmp, "tree.tar")
        subprocess.run(["git", "-C", product, "archive", "--format=tar", "-o", tar_path, sha], check=True)
        with tarfile.open(tar_path) as tar:
            tar.extractall(out, filter="data")


def fresh_repo(root):
    env = dict(os.environ, **GIT_ENV)
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Initial commit"]):
        subprocess.run(["git", "-C", root, *args], check=True, env=env, capture_output=True)


def cmd_check(args):
    task = load_task(args.task, args.schema)
    print(f"task ok: {task['id']}")


def cmd_materialize(args):
    task = load_task(args.task, args.schema)
    layers = [x for x in args.layers.split(",") if x]
    allowed = AGENT_LAYERS[task["agent"]]
    if layers[:1] != [allowed[0]] or any(x not in allowed for x in layers):
        raise HarnessError("input_invalid", f"layers start with {allowed[0]} and name only {', '.join(allowed)}")
    if os.path.exists(args.out):
        shutil.rmtree(args.out)
    os.makedirs(args.out)
    export_commit(args.product, task["base_sha"], args.out)
    for layer in layers:
        if layer == "seed":
            apply_patch(args.out, task["seed_patch"])
        elif layer == "heldout":
            write_heldout(args.out, task)
        else:
            write_layer(args.out, task[layer])
    fresh_repo(args.out)
    print(f"materialized {task['id']} with {'+'.join(layers)}")


def synthetic_event(task, repo, operator):
    """(the `issues: labeled` event, the issue's comments in the GitHub API shape) for build_input.py."""
    t = task["ticket"]
    url = f"https://github.com/{repo}/issues/1"
    issue = {"number": 1, "title": t["title"], "body": t["body"], "state": "open", "html_url": url,
             "user": {"login": operator, "type": "User"}, "labels": [{"name": t["label"]}]}
    event = {"action": "labeled", "issue": issue, "label": {"name": t["label"]},
             "repository": {"full_name": repo}, "sender": {"login": operator, "type": "User"}}
    date = GIT_ENV["GIT_AUTHOR_DATE"]
    comments = [{"id": n, "html_url": f"{url}#issuecomment-{n}", "user": {"login": operator, "type": "User"},
                 "created_at": date, "updated_at": date, "body": c["body"]}
                for n, c in enumerate(task.get("comments") or [], start=1)]
    return event, comments


def cmd_event(args):
    task = load_task(args.task, args.schema)
    if task["agent"] == "developer" and task["kind"] == "trap":
        # Before any model run: these tasks left the Developer's eval (S-DEV-036; docs/decisions.md, 2026-12-16).
        raise HarnessError("input_invalid", "a trap task is no longer part of the Developer's eval")
    event, comments = synthetic_event(task, args.repo, args.operator)
    write_json(args.out_event, event)
    write_json(args.out_comments, comments)
    print("event written")


def cmd_sandbox(args):
    def read(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}
        except (OSError, yaml.YAMLError):
            raise HarnessError("input_invalid", f"cannot read {os.path.basename(path)}") from None
    code = ((read(args.code_yml).get("areas") or {}).get(args.area) or {}).get("sandbox")
    api = (((read(args.tests_yml).get("areas") or {}).get(args.area) or {}).get(args.layer) or {}).get("sandbox")
    if not code or not api:
        raise HarnessError("input_invalid", "the code map or the test map has no sandbox block for the area")
    out = {"version": 1, "setup": code["setup"], "build": code["build"],
           "unit": {"test": code["unit_test"], "report": code["unit_report"]},
           "api": {"test": api["test"], "report": api["report"]},
           "heldout_dir": HELDOUT_DIR}
    if code.get("integration_test"):
        out["integration"] = {"test": code["integration_test"], "report": code["integration_report"]}
    write_json(args.out, out)
    print("sandbox written")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    schemas = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "schemas")
    c = sub.add_parser("check")
    m = sub.add_parser("materialize")
    e = sub.add_parser("event")
    for p in (c, m, e):
        p.add_argument("--task", required=True)
        p.add_argument("--agent", choices=sorted(AGENT_SCHEMAS), default="developer",
                       help="the task schema to check against, unless --schema names one")
        p.add_argument("--schema")
    m.add_argument("--product", required=True, help="product checkout at the task's base_sha")
    m.add_argument("--layers", required=True, help="overlay[,reference][,heldout]; seed for a QA task")
    m.add_argument("--out", required=True)
    e.add_argument("--operator", required=True, help="an operator login: the synthetic ticket's author")
    e.add_argument("--repo", required=True)
    e.add_argument("--out-event", required=True)
    e.add_argument("--out-comments", required=True)
    s = sub.add_parser("sandbox")
    s.add_argument("--code-yml", required=True)
    s.add_argument("--tests-yml", required=True)
    s.add_argument("--area", default="system")
    s.add_argument("--layer", default="api")
    s.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd != "sandbox" and not args.schema:
        args.schema = os.path.join(schemas, AGENT_SCHEMAS[args.agent])
    {"check": cmd_check, "materialize": cmd_materialize, "event": cmd_event, "sandbox": cmd_sandbox}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
