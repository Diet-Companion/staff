"""Spec format versions (S-GEN-036, S-GEN-022): one format per eval run and per comparison.

When a decision changes the form of an agent's spec entries so that outputs in the old form can't match them
(the Analyst's key v2, S-BA-064), the agent's sets are re-seeded in the new form, and a run and its baseline
must share one version. Three things say which version is which:
  - the format list, the human-only staff file ops/eval-formats.yml, read from staff main (S-GEN-025):
      version: 1
      agents:
        analyst:
          - {version: 1, decision: "docs/decisions.md, 2026-12-12, Analyst eval build"}
          - {version: 2, decision: "docs/decisions.md, 2026-12-13, key vocabulary"}
  - the plugin manifest's `spec_formats` {agent: version}: the version the agent's skill writes (S-GEN-022);
  - the set's own tasks: for the Analyst, the version of their spec keys (analyst_eval.key_version). A set
    whose tasks predate the list reads as the version its keys have, which tags it as S-GEN-036 asks.

  check(formats, declared, set_version, agent)  None, or raises format_mismatch:
      an agent with no listed versions has one implicit format and passes, unless its manifest declares one;
      otherwise the declared version must be listed, and the set's version must equal it.

CLI, before an eval runs any agent (no model, prints the versions only, never task content):
  eval_format.py check --formats ops/eval-formats.yml --staff DIR --agent analyst --tasks DIR
"""
import argparse
import glob
import json
import os

import yaml

from common import HarnessError, load_json, run_main

SET_VERSION = {}   # agent -> function(task) -> version; filled below for the agents with listed formats


def load_formats(path):
    """{agent: {version: decision}} from the format list. A missing file lists nothing."""
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except (OSError, yaml.YAMLError):
        raise HarnessError("input_invalid", "the spec format list is not YAML") from None
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("agents"), dict):
        raise HarnessError("input_invalid", "the spec format list needs version: 1 and agents")
    out = {}
    for agent, rows in data["agents"].items():
        if not isinstance(rows, list) or not rows:
            raise HarnessError("input_invalid", f"the spec format list has no versions for {agent}")
        out[agent] = {}
        for row in rows:
            ok = isinstance(row, dict) and isinstance(row.get("version"), int) and row["version"] >= 1 \
                and isinstance(row.get("decision"), str) and row["decision"].strip()
            if not ok or row["version"] in out[agent]:
                raise HarnessError("input_invalid", f"a spec format row of {agent} needs a new version and a decision")
            out[agent][row["version"]] = row["decision"]
    return out


def declared(staff_dir, agent):
    """The version the agent's skill writes, from its plugin manifest's spec_formats, or None."""
    found = []
    for path in sorted(glob.glob(os.path.join(staff_dir, "plugins", "*", ".claude-plugin", "plugin.json"))):
        formats = load_json(path, "agent_invalid").get("spec_formats") or {}
        if agent in formats:
            found.append(formats[agent])
    if len(found) > 1:
        raise HarnessError("agent_invalid", f"more than one manifest declares a spec format for {agent}")
    return found[0] if found else None


def set_version(task_paths, agent):
    """The one version of a set's tasks, or None for an agent whose tasks carry no version."""
    reader = SET_VERSION.get(agent)
    if reader is None:
        return None
    versions = {reader(load_json(p, "input_invalid")) for p in task_paths}
    if len(versions) > 1:
        raise HarnessError("format_mismatch", f"the set mixes spec formats {sorted(versions)}")
    return versions.pop() if versions else None


def check(formats, declared_version, set_ver, agent):
    listed = formats.get(agent)
    if listed is None:
        if declared_version is not None:
            raise HarnessError("format_mismatch", f"the manifest declares a spec format for {agent}, which the "
                                                  "format list doesn't list")
        return
    if declared_version not in listed:
        raise HarnessError("format_mismatch", f"{agent}'s skill declares spec format {declared_version}, which the "
                                              "format list doesn't list")
    if set_ver != declared_version:
        raise HarnessError("format_mismatch", f"the set is on spec format {set_ver}, {agent}'s skill writes "
                                              f"{declared_version}: no run across formats (S-GEN-036)")


def _analyst_version(task):
    from analyst_eval import key_version
    return key_version(task["spec"])


SET_VERSION["analyst"] = _analyst_version


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--formats", required=True, help="staff main's ops/eval-formats.yml")
    c.add_argument("--staff", required=True, help="the staff checkout under eval (plugins/)")
    c.add_argument("--agent", required=True)
    c.add_argument("--tasks", required=True, help="directory of the set's task JSON files")
    args = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(args.tasks, "*.json")))
    ver, decl = set_version(paths, args.agent), declared(args.staff, args.agent)
    check(load_formats(args.formats), decl, ver, args.agent)
    print(json.dumps({"agent": args.agent, "spec_format": decl}))


if __name__ == "__main__":
    run_main(main)
