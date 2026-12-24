"""Plan an eval run's model work (S-GEN-052, S-ARCH-049, S-DEV-036): the agent-input fingerprint, and which cells to reuse.

A golden eval costs a model run per cell. Two controls keep that to the runs that can tell something new:

  fingerprint  sha256 over the agent job's inputs only (AGENT_INPUTS): the agent file, the skills it preloads
               (its front matter plus the workflow's --skill), its plugin's schemas and manifest, the harness
               modules the agent job runs with their local imports (found by ast, transitively), the pinned
               harness dependencies, and the run parameters (agent, model, Claude Code version, caps). The
               scorer (arch_eval.py, eval_score.py and what only they import, eval_aggregate.py) is not an
               input: a scorer-only change calls for a re-score, not a model run. The eval workflow stores the fingerprint in the aggregate and refuses
               a new run when a valid earlier run of the same set has the same one.
  reuse        A targeted re-run completes an earlier run: a cell keeps that run's agent output when its run
               record is readable, failed for no infrastructure reason (eval_aggregate.infra_failed), names the
               same agent, product commit and model, and its staff commit gives the same fingerprint. Every
               other cell runs. An agent-caused failure is reused as it is, never run again, so a re-run can't
               hide a real failure. The reused outputs are re-scored by the current scorer.

The run parameters other than the model come from the workflow file's top-level env (AGENT_INPUTS "env"), so
an earlier run's are read from the workflow at that run's commit.

CLI (`--agent architect` with eval-architect.yml, `--agent developer` with eval.yml):
  eval_plan.py fingerprint --staff DIR --agent architect --model M --workflow eval-architect.yml [--list]
  eval_plan.py reuse --matrix matrix.json --agents DIR --agent architect --fingerprint FP --model M
                     --staff-at SHA=DIR ... --earlier-workflow FILE --out plan.json

`reuse` writes {"run": <matrix>, "reuse": <matrix>, "counts": {...}} and prints counts only. Neither reads a
bundle, and nothing here prints a cell's ID or a record's content: the run logs may be read by people who must
stay blind (S-GEN-038).
"""
import argparse
import ast
import hashlib
import json
import os
import re
import sys

import yaml

from common import HarnessError, load_json, run_main, write_json
from eval_aggregate import infra_failed
from prepare_agent import front_matter_list, split_front_matter

# What each agent's eval job reads, relative to the staff root. Add an agent here to fingerprint it.
#   agent_file     the agent; the skills in its front matter are inputs too
#   extra_skills   skills the workflow adds with prepare_agent.py --skill
#   paths          other files or directories, whole
#   entry_scripts  harness scripts the agent job runs; their local imports are found by ast
#   env            the workflow env values the agent job passes to the model run
AGENT_INPUTS = {
    "architect": {
        "agent_file": "plugins/staff-engineering/agents/architect.md",
        "extra_skills": ("staff-engineering:architecture-reference",),
        "paths": ("plugins/staff-engineering/schemas", "plugins/staff-engineering/.claude-plugin",
                  "harness/requirements.txt"),
        "entry_scripts": ("eval_task.py", "contract.py", "build_input.py", "redact_check.py", "prepare_agent.py",
                          "validate_output.py", "run_record.py"),
        "env": ("CLAUDE_CODE_VERSION", "MAX_RUN_USD", "MAX_TURNS"),
    },
    # The Analyst's agent job in eval-analyst.yml (S-BA-040): its agent file and preloaded skills, its output
    # schema, the plugin manifest, and the scripts the job runs; the bot login goes into build_input.py's input.
    # The scorer (analyst_eval.py) runs in the score job and is not an input.
    "analyst": {
        "agent_file": "plugins/staff-product/agents/analyst.md",
        "extra_skills": (),
        "paths": ("plugins/staff-product/schemas/analyst-output.schema.json", "plugins/staff-product/.claude-plugin",
                  "harness/requirements.txt"),
        "entry_scripts": ("eval_task.py", "contract.py", "build_input.py", "redact_check.py", "prepare_agent.py",
                          "validate_output.py", "run_record.py"),
        "env": ("CLAUDE_CODE_VERSION", "MAX_RUN_USD", "MAX_TURNS", "ANALYST_BOT_LOGIN"),
    },
    # The Developer's agent job in eval.yml, for its golden set (S-DEV-036; the eval cost controls are an operator
    # decision, 2026-12-04): its agent file and preloaded skills, the two schemas the job reads (its output schema,
    # and the code-map schema dev_bundle.py checks the area's entry against), the plugin manifest, and the scripts
    # the job runs, its command tool's included (S-DEV-052; egress_proxy.py is read by path, so it is listed). The bot login goes into build_input.py's input, so it is a run parameter too. The scorer
    # (eval_score.py and work_sandbox.py) runs in the score job and is not an input.
    "developer": {
        "agent_file": "plugins/staff-engineering/agents/developer.md",
        "extra_skills": ("staff-engineering:developer-reference",),
        "paths": ("plugins/staff-engineering/schemas/developer-output.schema.json",
                  "plugins/staff-engineering/schemas/code-map.schema.json",
                  "plugins/staff-engineering/.claude-plugin", "harness/requirements.txt", "harness/egress_proxy.py"),
        "entry_scripts": ("eval_task.py", "build_input.py", "redact_check.py", "dev_bundle.py", "workspace.py",
                          "prepare_agent.py", "command_tool.py", "validate_output.py", "run_record.py"),
        "env": ("CLAUDE_CODE_VERSION", "MAX_RUN_USD", "MAX_TURNS", "DEVELOPER_BOT_LOGIN", "WORK_COMMANDS"),
    },
    # test-gen-api's agent job, matching the product's staff-qa.yml read stage (S-QA-049): its agent file and
    # preloaded skills, its schemas (output, test map and code lists, and the code-map schema qa_bundle.py checks
    # the area's entry against), the plugin manifest and the scripts the job runs. The scorer (qa_eval.py) runs in
    # the score job and is not an input.
    "test-gen-api": {
        "agent_file": "plugins/staff-qa/agents/test-gen-api.md",
        "extra_skills": (),
        "paths": ("plugins/staff-qa/schemas", "plugins/staff-engineering/schemas/code-map.schema.json",
                  "plugins/staff-qa/.claude-plugin", "harness/requirements.txt"),
        "entry_scripts": ("eval_task.py", "contract.py", "build_input.py", "redact_check.py", "qa_bundle.py",
                          "prepare_agent.py", "validate_output.py", "run_record.py"),
        "env": ("CLAUDE_CODE_VERSION", "MAX_RUN_USD", "MAX_TURNS", "QA_BOT_LOGIN"),
    },
    # reviewer/ticket's agent job, matching the product's staff-ticket-review-run.yml read stage (S-GEN-085): the shared
    # reviewer with the ticket checklist, its output schema, the plugin manifest and the scripts the job runs. The scorer
    # (ticket_review_eval.py) runs in the score job and is not an input.
    "reviewer-ticket": {
        "record_agent": "reviewer",     # the name its run records carry: the live agent's, as run_record.py finds its files by it
        "agent_file": "plugins/staff-review/agents/reviewer.md",
        "extra_skills": ("staff-review:review-ticket",),
        "paths": ("plugins/staff-review/schemas/ticket-review-output.schema.json", "plugins/staff-review/.claude-plugin",
                  "harness/requirements.txt"),
        "entry_scripts": ("eval_task.py", "ticket_review_task.py", "ticket_review.py", "redact_check.py", "prepare_agent.py",
                          "run_record.py"),
        "env": ("CLAUDE_CODE_VERSION", "MAX_RUN_USD", "MAX_TURNS", "MAX_SECONDS"),
    },
}
FORMAT = "eval-plan fingerprint v1"
SHA_RE = re.compile(r"[0-9a-f]{40}")
FP_RE = re.compile(r"[0-9a-f]{64}")
CELL_RE = re.compile(r"[a-z0-9]{12}")
SKIP_DIRS = {"__pycache__", ".pytest_cache"}


def inputs_of(agent):
    if agent not in AGENT_INPUTS:
        raise HarnessError("input_invalid", f"no fingerprint inputs for agent {agent}")
    return AGENT_INPUTS[agent]


def local_imports(harness, script):
    """The harness modules a script imports, itself included, transitively."""
    seen, todo = set(), [script]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = os.path.join(harness, name)
        if not os.path.isfile(path):
            raise HarnessError("input_invalid", f"harness module {name} is missing")
        seen.add(name)
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                mods = [node.module]
            else:
                continue
            for mod in mods:
                local = mod.split(".")[0] + ".py"
                if os.path.isfile(os.path.join(harness, local)):
                    todo.append(local)
    return seen


def files_under(staff, rel):
    full = os.path.join(staff, rel)
    if os.path.isfile(full):
        return [rel]
    if not os.path.isdir(full):
        raise HarnessError("input_invalid", f"agent input {rel} is missing")
    out = []
    for root, dirs, files in os.walk(full):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        out += [os.path.relpath(os.path.join(root, f), staff) for f in files if not f.endswith(".pyc")]
    return out


def input_files(staff, agent):
    """The sorted staff-relative paths (POSIX) the agent's eval job reads."""
    spec = inputs_of(agent)
    try:
        front, _ = split_front_matter(os.path.join(staff, spec["agent_file"]))
    except HarnessError:
        raise HarnessError("input_invalid", f"agent file {spec['agent_file']} is missing or has no front matter") from None
    rels = [spec["agent_file"], *spec["paths"]]
    for skill in [*front_matter_list(front, "skills"), *spec["extra_skills"]]:
        plugin, _, name = skill.partition(":")
        if not plugin or not name or "/" in skill or ".." in skill:
            raise HarnessError("input_invalid", f"skill {skill!r} is not plugin:name")
        rels.append(f"plugins/{plugin}/skills/{name}")
    harness = os.path.join(staff, "harness")
    for script in spec["entry_scripts"]:
        rels += [f"harness/{m}" for m in local_imports(harness, script)]
    paths = set()
    for rel in rels:
        paths.update(files_under(staff, rel))
    return sorted(p.replace(os.sep, "/") for p in paths)


def workflow_env(path, agent):
    """The agent's run parameters from a workflow file's top-level env, as strings."""
    try:
        with open(path, encoding="utf-8") as fh:
            env = (yaml.safe_load(fh) or {}).get("env") or {}
    except (OSError, yaml.YAMLError, AttributeError) as exc:
        raise HarnessError("input_invalid", f"cannot read the workflow env ({type(exc).__name__})") from None
    missing = [k for k in inputs_of(agent)["env"] if k not in env]
    if missing:
        raise HarnessError("input_invalid", f"the workflow env has no {', '.join(missing)}")
    return {k: str(env[k]) for k in inputs_of(agent)["env"]}


def fingerprint(staff, agent, model, env):
    """sha256 over each input's path and content hash, in path order, then the run parameters."""
    h = hashlib.sha256(FORMAT.encode() + b"\n")
    for rel in input_files(staff, agent):
        with open(os.path.join(staff, rel), "rb") as fh:
            h.update(f"{rel}\0{hashlib.sha256(fh.read()).hexdigest()}\n".encode())
    params = {"agent": agent, "model": model, **{k: env[k] for k in inputs_of(agent)["env"]}}
    h.update(json.dumps(params, sort_keys=True).encode())
    return h.hexdigest()


def read_record(path):
    """The run record, or None when it is missing or unreadable (the cell runs again)."""
    try:
        with open(path, encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def plan_reuse(matrix, agents_dir, agent, current_fp, model, staff_at, earlier_env):
    """Split the matrix into the cells to run and the cells whose earlier output is reused.
    staff_at maps a staff commit to a checkout of it; earlier_env is the earlier run's workflow env."""
    cells = matrix.get("include") if isinstance(matrix, dict) else None
    if not isinstance(cells, list) or not cells:
        raise HarnessError("input_invalid", "the matrix has no cells")
    fps = {}
    run, reuse = [], []
    counts = {"cells": len(cells), "reuse": 0, "run": 0, "no_record": 0, "infra": 0, "other_model": 0,
              "other_cell": 0, "other_inputs": 0}
    for cell in cells:
        if not CELL_RE.fullmatch(str(cell.get("id", ""))) or not isinstance(cell.get("run"), int):
            raise HarnessError("input_invalid", "a matrix cell has no valid id and run")
        record = read_record(os.path.join(agents_dir, f"agent-{cell['id']}-{cell['run']}", "run-record.json"))
        cause = None
        if record is None:
            cause = "no_record"
        elif infra_failed((record.get("validation") or {}).get("reason"), record.get("num_turns"),
                          record.get("cost_usd")):
            cause = "infra"
        elif record.get("model") != model:
            cause = "other_model"
        elif record.get("agent") != inputs_of(agent).get("record_agent", agent) or record.get("product_sha") != cell.get("base_sha"):
            cause = "other_cell"
        else:
            sha = record.get("staff_sha")
            if sha in staff_at and sha not in fps:
                fps[sha] = fingerprint(staff_at[sha], agent, record["model"], earlier_env)
            if fps.get(sha) != current_fp:
                cause = "other_inputs"
        if cause:
            counts[cause] += 1
            run.append(cell)
        else:
            reuse.append(cell)
    counts["run"], counts["reuse"] = len(run), len(reuse)
    return {"run": {"include": run}, "reuse": {"include": reuse}, "counts": counts}


def staff_at_arg(text):
    sha, sep, path = text.partition("=")
    if not sep or not SHA_RE.fullmatch(sha) or not os.path.isdir(path):
        raise argparse.ArgumentTypeError("--staff-at is SHA=DIR, a 40-hex commit and an existing directory")
    return sha, path


def cmd_fingerprint(args):
    fp = fingerprint(args.staff, args.agent, args.model, workflow_env(args.workflow, args.agent))
    if args.list:
        for rel in input_files(args.staff, args.agent):
            print(rel, file=sys.stderr)
    print(fp)


def cmd_reuse(args):
    if not FP_RE.fullmatch(args.fingerprint):
        raise HarnessError("input_invalid", "--fingerprint is a sha256")
    plan = plan_reuse(load_json(args.matrix, "input_invalid"), args.agents, args.agent, args.fingerprint, args.model,
                      dict(args.staff_at), workflow_env(args.earlier_workflow, args.agent))
    write_json(args.out, plan)
    c = plan["counts"]
    print(f"reuse {c['reuse']} of {c['cells']} cells, run {c['run']} (no record {c['no_record']}, "
          f"infrastructure failure {c['infra']}, other model {c['other_model']}, other cell {c['other_cell']}, "
          f"other agent inputs {c['other_inputs']})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fingerprint", help="print the agent-input fingerprint of a staff checkout")
    f.add_argument("--staff", required=True, help="the staff checkout (plugins/ and harness/)")
    f.add_argument("--agent", required=True, choices=sorted(AGENT_INPUTS))
    f.add_argument("--model", required=True)
    f.add_argument("--workflow", required=True, help="the eval workflow file, for its env run parameters")
    f.add_argument("--list", action="store_true", help="also list the input paths on stderr")
    r = sub.add_parser("reuse", help="split a matrix into cells to run and cells to reuse from an earlier run")
    r.add_argument("--matrix", required=True, help="the full matrix JSON ({include: [{id, base_sha, run}]})")
    r.add_argument("--agents", required=True, help="directory of the earlier run's agent-<id>-<run>/ artifacts")
    r.add_argument("--agent", required=True, choices=sorted(AGENT_INPUTS))
    r.add_argument("--fingerprint", required=True, help="this run's fingerprint")
    r.add_argument("--model", required=True, help="this run's model")
    r.add_argument("--staff-at", type=staff_at_arg, action="append", default=[], metavar="SHA=DIR",
                   help="a checkout of a staff commit the earlier records name")
    r.add_argument("--earlier-workflow", required=True, help="the eval workflow file at the earlier run's commit")
    r.add_argument("--out", required=True)
    args = ap.parse_args()
    {"fingerprint": cmd_fingerprint, "reuse": cmd_reuse}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
