"""The mutation report on a QA test PR (S-QA-060: report first, then block). No model.

How much do the PR's tests notice? The script breaks the product code in small ways (mutants, StrykerJS, see
mutation.py) and counts what the tests catch. It blocks nothing: the result is a comment on the PR.

Scope. A test PR to `main` changes no product code, so there are no changed lines to mutate. Instead it mutates
the route handlers of the operations that the PR's new or changed tests cite (`IF-n@version#operationId`), found
by the method and path in that version's spec. Code the tests only run, such as login, setup, stores and helpers,
is never mutated, so a handler that hands its work to a helper gets few mutants.

  run     In a checkout of the PR head. Builds the product, runs the layer's tests once, and leaves out test files
          with a failing test. Then two mutation runs over the same handlers: the PR's test files that have new or
          changed tests, and the layer's tests as they are on the base. At most MAX_MUTANTS are scored, chosen by a
          hash of each mutant's key, and everything after the build fits in RUN_CAP.
            share = caught by the PR's files / caught by those files or by the existing tests
          A mutant nobody catches is a gap, listed outside the share.
  render  In a separate job, from result.json only. `run` executes the PR's code, so the result is untrusted:
          it is shape-checked here, and every string is matched against a pattern or escaped.

CLI:
  qa_mutation_report.py run    --repo DIR --base SHA --head SHA --code-map F --test-map F --work DIR
                               --out result.json [--area A] [--layer api]
  qa_mutation_report.py render --in result.json --out comment.md --head SHA [--run-url URL]
--repo has the head checked out, with history to the merge base; the maps come from the base branch. DATABASE_URL
must point at a throwaway database. Exit 0 with a result, also when it says `not_measured`; 2 on a harness error.
"""
import argparse
import hashlib
import json
import os
import re
import time

import yaml

import mutation
from code_map import load_code_map, matches
from common import HarnessError, load_json, run_main, write_json
from dev_bundle import front_matter
from dev_diff_check import blob, changed_files, git, merge_base, rx, text_lines
from qa_diff_check import CODE_MAP_SCHEMA, TEST_MAP_SCHEMA, TestFile, mask, statement
from qa_eval import api_outcomes, build_side, mutation_env
from render_comment import esc
from test_map import is_test_file, layer_entry, load_test_map

MARKER = "<!-- staff-qa-mutation-report:v1 -->"
MAX_MUTANTS = mutation.MAX_COUNTED
MAX_LISTED = MAX_MUTANTS
RUN_CAP = mutation.RUN_TIMEOUT      # seconds for the test run and both mutation runs (S-QA-036)
MAX_REPLACEMENT = 120
METHODS = ("get", "post", "put", "patch", "delete")
OP_RE = re.compile(r"^(IF-\d{3,})@(\d+\.\d+\.\d+)#([A-Za-z][A-Za-z0-9]{0,79})$")
ROUTE_RE = re.compile(r"\.(get|post|put|patch|delete)\s*(?:<.*?>)?\(\s*[\"'`]")
REASONS = {
    "no_tests": "the PR adds or changes no test",
    "no_operation": "no new or changed test cites an operation that has a route handler",
    "no_mutants": "the handlers gave no mutant that could run",
    "no_green_tests": "none of the PR's test files passes on the unbroken code",
    "build_failed": "the product didn't build",
    "unfinished": "a mutation run failed or hit the time limit",
}
PATH_RE = re.compile(r"^[A-Za-z0-9_./@-]{1,200}$")
MUTATOR_RE = re.compile(r"^[A-Za-z]{1,60}$")
COUNTS = ("caught_new_only", "caught_both", "caught_existing_only", "gaps", "generated", "files_left_out")


# ---- scope: the cited operations' handlers ----------------------------------------------------

def changed_tests(repo, old, head, entry, pats):
    """({test file: its path on the base or None}, cited IDs) of the tests that are new or changed in the PR.
    Without test IDs (S-DEV-045), every test of a changed file counts."""
    files, cites = {}, set()
    for ch in changed_files(repo, old, head):
        if not ch["new"] or not is_test_file(ch["new"], entry):
            continue
        was = TestFile(ch["new"], text_lines(blob(repo, old, ch["old"])) or [], pats)
        now = TestFile(ch["new"], text_lines(blob(repo, head, ch["new"])) or [], pats)
        fresh = [t for tid, t in now.tests.items()
                 if not (was.derivable and now.derivable) or tid not in was.tests or body(was, tid) != body(now, tid)]
        if fresh:
            files[ch["new"]] = ch["old"]
            cites |= {c for t in fresh for c in t["cites"]}
    return files, cites


def body(f, tid):
    """A test's code, comments left out, and its citations."""
    t = f.tests[tid]
    later = [x["line"] for x in f.tests.values() if x["line"] > t["line"]]
    return t["cites"], [x.strip() for x in f.code[t["line"] - 1:(min(later) - 1 if later else len(f.code))] if x.strip()]


def route_of(repo, cid):
    """(method, path) of a cited operation from its version's spec, or None."""
    m = OP_RE.match(cid)
    if not m:
        return None
    iid, version, op = m.groups()
    hits = [p for p in git(repo, "ls-files", "architecture").decode().split("\n") if p.endswith(f"/{iid}.md")]
    fm = front_matter(os.path.join(repo, hits[0])) if len(hits) == 1 else None
    spec = next((v.get("spec") for v in (fm or {}).get("versions") or [] if isinstance(v, dict) and v.get("version") == version), None)
    if not isinstance(spec, str) or ".." in spec.split("/") or not spec.startswith("architecture/"):
        return None
    try:
        with open(os.path.join(repo, spec), encoding="utf-8") as fh:
            paths = (yaml.safe_load(fh) or {}).get("paths") or {}       # JSON is YAML too
    except (OSError, yaml.YAMLError):
        return None
    return next(((method, path) for path, ops in paths.items() for method in METHODS
                 if isinstance(ops, dict) and isinstance(ops.get(method), dict) and ops[method].get("operationId") == op), None)


def shape(path):
    """A path with its parameters' names dropped: `/days/{date}` and `/days/:day` are the same route."""
    return re.sub(r"\{[^}/]+\}|:[A-Za-z_]\w*", "*", path)


def handlers(repo, code_entry):
    """{(method, path shape): [(file, first line, last line)]} of every route the source declares."""
    out = {}
    for path in git(repo, "ls-files").decode().split("\n"):
        if not matches(path, code_entry.get("source") or []) or not mutation.SOURCE_RE.search(path) or mutation.TEST_RE.search(path):
            continue
        with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as fh:
            raw = fh.read().splitlines()
        code, skel = mask(raw)
        for i, line in enumerate(skel):
            m = ROUTE_RE.search(line)
            if not m:
                continue
            route = re.match(r"[^\"'`]*", code[i][m.end():]).group(0)
            if route.startswith("/"):
                _, after = statement(code, skel, i, m.start(), len(skel))
                out.setdefault((m.group(1), shape(route)), []).append((path, i + 1, after))
    return out


def scope(repo, cites, code_entry):
    """(ranges, operations found, operations not found) for the cited operations. A route declared twice is not
    found: the script can't tell which one answers."""
    routes, ranges, found, missing = handlers(repo, code_entry), {}, [], []
    for cid in sorted(c for c in cites if "#" in c):
        route = route_of(repo, cid)
        spans = routes.get((route[0], shape(route[1])), []) if route else []
        op = cid.split("#", 1)[1]
        if len(spans) != 1:
            missing.append(op)
            continue
        found.append(op)
        path, a, b = spans[0]
        if (a, b) not in ranges.setdefault(path, []):
            ranges[path].append((a, b))
    return ranges, sorted(set(found)), sorted({op for op in missing if OP_RE.match(f"IF-001@1.0.0#{op}")} - set(found))


# ---- the two runs -----------------------------------------------------------------------------

def choose(keys, cap=MAX_MUTANTS):
    return sorted(keys, key=lambda k: hashlib.sha256(json.dumps(k).encode()).hexdigest())[:cap]


def tally(new, existing):
    """The counts, and the mutants the PR's tests miss. A mutant only one run made can't be compared and isn't scored."""
    chosen = choose(set(new) & set(existing))
    mine, theirs = {k for k in chosen if new[k] in mutation.KILLED}, {k for k in chosen if existing[k] in mutation.KILLED}
    missed = sorted((k for k in chosen if k not in mine), key=lambda k: (k in theirs, k))
    return {"caught_new_only": len(mine - theirs), "caught_both": len(mine & theirs), "caught_existing_only": len(theirs - mine),
            "gaps": len(chosen) - len(mine | theirs), "generated": len(new),
            "missed": [{"file": k[0], "line": k[1], "mutator": k[5], "replacement": " ".join(k[6].split())[:MAX_REPLACEMENT],
                        "caught_by_existing": k in theirs} for k in missed[:MAX_LISTED]]}


def green(outcomes):
    """(test files whose every test passes, test files with a test that doesn't), from {test ID: outcome}."""
    files = {}
    for tid, outcome in outcomes.items():
        files.setdefault(tid.split("::", 1)[0], []).append(outcome)
    ok = {f for f, seen in files.items() if all(x == "pass" for x in seen)}
    return ok, set(files) - ok


def base_tests(repo, old, files):
    """Put the base version of the PR's test files in place (none for a new file); returns an undo function."""
    kept = {}
    for new, was in files.items():
        path = os.path.join(repo, new)
        with open(path, "rb") as fh:
            kept[path] = fh.read()
        if was:
            with open(path, "wb") as fh:
                fh.write(blob(repo, old, was))
        else:
            os.remove(path)

    def undo():
        for path, data in kept.items():
            with open(path, "wb") as fh:
                fh.write(data)
    return undo


def measure(repo, base, head, code_map, test_map, work, area="system", layer="api", tool=mutation.TOOL):
    entry, code_entry = layer_entry(test_map, area, layer), (code_map.get("areas") or {}).get(area)
    if not entry or not code_entry or not entry.get("sandbox"):
        raise HarnessError("test_map_invalid", f"the maps have no {layer} layer with sandbox commands for area {area}")
    guards = [g for g in code_entry.get("guard_patterns") or [] if g.get("stack") == entry.get("stack")]
    pats = {k: [rx(p) for g in guards for p in g.get(k) or []] for k in ("test_decl", "assertion", "skip", "expected_failure")}
    result = {"version": 1, "status": "not_measured", "reason": None, "operations": [], "not_found": [],
              **{k: 0 for k in COUNTS}, "missed": []}

    def stop(reason):
        return {**result, "reason": reason}
    old = merge_base(repo, base, head)
    files, cites = changed_tests(repo, old, head, entry, pats)
    if not files:
        return stop("no_tests")
    ranges, result["operations"], result["not_found"] = scope(repo, cites, code_entry)
    if not ranges:
        return stop("no_operation")
    os.makedirs(work, exist_ok=True)
    log, env = os.path.join(work, "mutation.log"), mutation_env()
    if build_side(repo, entry["sandbox"], log) is not None:
        return stop("build_failed")
    end = time.monotonic() + RUN_CAP

    def mutate(ranges, include, exclude, name):
        left = end - time.monotonic()
        return mutation.run(repo, mutation.patterns_for_ranges(ranges), include, exclude, work, name, log, env, tool=tool,
                            timeout=left) if left > 0 else None
    passing, failing = green(api_outcomes(repo, entry["sandbox"], log))
    mine = sorted(set(files) & passing)
    result["files_left_out"] = len(files) - len(mine)
    if not mine:
        return stop("no_green_tests")
    new = mutate(ranges, mine, [], "new")
    if not new:
        return stop("unfinished" if new is None else "no_mutants")
    # The second run makes only the chosen mutants, by whole lines: one is made only when the range holds all of it.
    lines = {}
    for k in choose(new):
        lines.setdefault(k[0], set()).add((k[1], k[3]))
    undo = base_tests(repo, old, files)
    try:
        # A failing file that the PR changes says nothing about its base version, so that one still runs.
        existing = mutate({p: sorted(spans) for p, spans in lines.items()}, entry["paths"], sorted(failing - set(files)), "existing")
    finally:
        undo()
    if existing is None:
        return stop("unfinished")
    chosen = choose(new)
    result.update(tally({k: new[k] for k in chosen}, existing), generated=len(new))
    return {**result, "status": "measured"}


# ---- the comment ------------------------------------------------------------------------------

def checked(r):
    """The result, or HarnessError when it isn't what `run` writes."""
    def names(v):
        return isinstance(v, list) and len(v) <= 50 and all(isinstance(x, str) and OP_RE.match(f"IF-001@1.0.0#{x}") for x in v)

    def missed(m):
        return (isinstance(m, dict) and set(m) == {"file", "line", "mutator", "replacement", "caught_by_existing"}
                and isinstance(m["file"], str) and PATH_RE.match(m["file"]) and type(m["line"]) is int and 0 < m["line"] < 10**6
                and isinstance(m["mutator"], str) and MUTATOR_RE.match(m["mutator"]) and isinstance(m["replacement"], str)
                and len(m["replacement"]) <= MAX_REPLACEMENT and type(m["caught_by_existing"]) is bool)
    ok = (isinstance(r, dict) and r.get("version") == 1 and names(r.get("operations")) and names(r.get("not_found"))
          and all(type(r.get(k)) is int and 0 <= r[k] < 10**6 for k in COUNTS)
          and isinstance(r.get("missed"), list) and len(r["missed"]) <= MAX_LISTED and all(missed(m) for m in r["missed"])
          and (r.get("status") == "measured" and r.get("reason") is None
               or r.get("status") == "not_measured" and r.get("reason") in REASONS))
    if not ok:
        raise HarnessError("input_invalid", "the mutation result doesn't have the expected shape")
    return r


def render(r, head, run_url=""):
    checked(r)
    out = [MARKER, "### Mutation report (S-QA-060)", "",
           "Report only: it blocks nothing. The script breaks the code behind the cited operations in small ways and "
           "checks whether the tests notice.", ""]
    if r["status"] == "measured":
        mine = r["caught_new_only"] + r["caught_both"]
        total, scored = mine + r["caught_existing_only"], mine + r["caught_existing_only"] + r["gaps"]
        out += [f"**This PR's tests catch {mine} of {total} ({100 * mine // total if total else 0}%).** The total is what these "
                "tests or the existing ones catch.", "",
                "| Broken versions | Count |", "| --- | --- |", f"| Caught only by this PR's tests | {r['caught_new_only']} |",
                f"| Caught by both | {r['caught_both']} |", f"| Caught only by existing tests | {r['caught_existing_only']} |",
                f"| Caught by no test (not in the share) | {r['gaps']} |", "",
                "A low share can still be a good PR when existing tests already cover the rest of the operation.", ""]
        if r["generated"] > scored:
            out += [f"{scored} of {r['generated']} possible broken versions were scored.", ""]
    else:
        out += [f"**Not measured:** {REASONS[r['reason']]}.", ""]
    if r["files_left_out"]:
        out += [f"{r['files_left_out']} test file(s) left out, because a test in them fails on the unbroken code.", ""]
    if r["operations"]:
        out += ["Operations: " + ", ".join(f"`{x}`" for x in r["operations"]) + ".", ""]
    if r["not_found"]:
        out += ["Cited, but no single route handler found: " + ", ".join(f"`{x}`" for x in r["not_found"]) + ".", ""]
    if r["missed"]:
        n = r["caught_existing_only"] + r["gaps"]
        out += [f"<details><summary>Missed by this PR's tests ({len(r['missed'])} of {n} shown)</summary>", "",
                "| Where | Change | Replaced with | Existing tests |", "| --- | --- | --- | --- |"]
        out += [f"| `{m['file']}:{m['line']}` | {m['mutator']} | {esc(m['replacement']) or '(nothing)'} | "
                f"{'catch it' if m['caught_by_existing'] else 'miss it too'} |" for m in r["missed"]]
        out += ["", "</details>", ""]
    out.append(f"Head: {head[:7]}" + (f" · [run]({run_url})" if run_url else ""))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    for name in ("--repo", "--base", "--head", "--code-map", "--test-map", "--work", "--out"):
        r.add_argument(name, required=True)
    r.add_argument("--area", default="system")
    r.add_argument("--layer", default="api", choices=["api"])
    c = sub.add_parser("render")
    c.add_argument("--in", dest="path", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--head", required=True)
    c.add_argument("--run-url", default="")
    args = ap.parse_args()
    if args.cmd == "run":
        result = measure(os.path.abspath(args.repo), args.base, args.head, load_code_map(args.code_map, CODE_MAP_SCHEMA),
                         load_test_map(args.test_map, TEST_MAP_SCHEMA), os.path.abspath(args.work), args.area, args.layer)
        write_json(args.out, result)
        print(f"mutation report: {result['status']} {result['reason'] or ''}".rstrip())
        return
    if not re.fullmatch(r"[0-9a-f]{40}", args.head) or not re.fullmatch(r"(https://github\.com/[\w./-]+)?", args.run_url):
        raise HarnessError("input_invalid", "--head or --run-url has an unexpected format")
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render(load_json(args.path, "artifact_missing"), args.head, args.run_url))


if __name__ == "__main__":
    run_main(main)
