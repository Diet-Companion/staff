"""The mutation report on a QA test PR (S-QA-060: report first, then block). No model.

How much do the PR's tests notice? The script breaks the product code in small ways (mutants, StrykerJS, see
mutation.py) and counts what the tests catch. It blocks nothing: the result is a comment on the PR.

Scope (qa_mutation_scope.py). A test PR to `main` changes no product code, so there are no changed lines to mutate.
Instead it mutates the lines that the merged product changes for the ticket's ACs wrote, which the script finds in git.
One change often builds the ACs of several tickets, so only the mutants count that the Developer's unit tests for this
ticket's ACs catch. Code and unit tests come from the merge base, so the PR can't influence what is measured.
When the ticket has an operator's `Operations under test:` line, it mutates those operations' route handlers and the
functions behind them. With neither, the operations that the PR's new or changed tests cite are under test. A test PR based on a product PR (S-QA-012) isn't supported: run it only on PRs to the default branch.

  ticket  Reads the ticket's line from a body the caller fetched. No network. Its JSON holds operation IDs, AC IDs,
          interface versions and a reason code, never other ticket text. Run it in a job that runs no PR code.
  run     In a checkout of the PR head, whose code it never runs outside a container (mutation_sandbox.py). Builds the
          base without the PR's files and chooses at most MAX_MUTANTS mutants. Then two fresh containers, one after
          the other: the layer's tests as they are on the base, and the PR's test files that have new or changed
          tests. Each leaves out test files that fail on the unbroken code. Both together fit in GATE_CAP.
            share = caught by the PR's files / caught by those files or by the existing tests
          The narrow share covers handlers and own functions, the wide share the shared functions too. The lines of
          product changes form one group with one share. A mutant
          nobody catches is a gap, listed outside both shares.
  render  In a separate job, from result.json only. `run` executes the PR's code, so the result is untrusted:
          it is shape-checked here, and every string is matched against a pattern or escaped.

CLI:
  qa_mutation_report.py ticket --operators FILE --out ticket.json [--body FILE --editor-id ID]
  qa_mutation_report.py run    --repo DIR --base SHA --head SHA --code-map F --test-map F --work DIR
                               --out result.json [--ticket ticket.json] [--area A] [--layer api]
  qa_mutation_report.py render --in result.json --out comment.md --pr N --head SHA --staff SHA [--run-url URL]
`run` needs Docker 28 or later, node and the tool's packages for the static analysis.
`ticket` without --body is a PR without a ticket. --editor-id is the account ID of the body's last editor, or of its
author when it was never edited; leave it empty when the account is unknown. --repo has the head checked out, with
history to the merge base; the maps come from the base branch. Exit 0
with a result, also when it says `not_measured`; 2 on a harness error.
"""
import argparse
import os
import re
import subprocess
import time

import mutation
import mutation_sandbox as sandbox
import qa_mutation_scope as scope
from code_map import load_code_map, matches
from common import HarnessError, load_json, run_main, write_json
from contract import load_operator_ids
from dev_diff_check import blob, changed_files, git, merge_base, rx, text_lines
from qa_diff_check import CODE_MAP_SCHEMA, TEST_MAP_SCHEMA, TestFile
from qa_eval import mutation_env
from render_comment import esc
from test_map import is_test_file, layer_entry, load_test_map

MARKER = "<!-- staff-qa-mutation-report:v1 -->"
MAX_MUTANTS = mutation.MAX_COUNTED
MAX_LISTED = MAX_MUTANTS
GATE_CAP = 40 * 60                  # seconds for every test and mutation run together (S-QA-060, starting value)
MAX_REPLACEMENT = 120
MAX_FUNCTIONS = 200                 # functions listed per result
MAX_TICKET = 200_000                # characters of a ticket body
OP_RE = re.compile(scope.OP_NAME)
REASONS = {
    "no_tests": "the PR adds or changes no test",
    "no_operation": "no operation under test has a route handler that the script can find",
    "no_mutants": "the code under test gave no mutant that could run",
    "no_green_tests": "none of the PR's test files passes on the unbroken code",
    "build_failed": "the product didn't build",
    "unfinished": "a mutation run failed or hit the time limit",
}
PATH_RE = re.compile(r"^[A-Za-z0-9_./@-]{1,200}$")
NAME_RE = re.compile(r"^#?[A-Za-z_$][\w$]{0,79}(\.#?[A-Za-z_$][\w$]{0,79})?$")
MUTATOR_RE = re.compile(r"^[A-Za-z]{1,60}$")
SIDES = ("unit", "existing", "new")
INTEGRATION_RE = re.compile(r"\.int\.test\.[a-z]+$")     # these need a database of their own, and the sides have one for all
OUTCOMES = ("new_only", "both", "existing_only", "neither")
COUNTS = (*OUTCOMES, "generated", "chosen")
TITLES = {"handlers": "Handlers", "own": "Own functions", "shared": "Shared functions", "changed": "Changed code"}
AC_RE = re.compile(scope.AC_NAME)
SHA_RE = re.compile(r"[0-9a-f]{40}")


# ---- the PR's tests ---------------------------------------------------------------------------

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
                 if not (was.derivable and now.derivable) or tid not in was.tests or test_code(was, tid) != test_code(now, tid)]
        if fresh:
            files[ch["new"]] = ch["old"]
            cites |= {c for t in fresh for c in t["cites"]}
    return files, cites


def test_code(f, tid):
    """A test's code, comments left out, and its citations."""
    t = f.tests[tid]
    later = [x["line"] for x in f.tests.values() if x["line"] > t["line"]]
    return t["cites"], [x.strip() for x in f.code[t["line"] - 1:(min(later) - 1 if later else len(f.code))] if x.strip()]


# ---- the two runs -----------------------------------------------------------------------------

def tally(chosen, new, existing):
    """({group: its outcome counts}, the mutants the PR's tests miss). Whether a mutant could run comes from the existing
    tests' run alone; without one (None), every mutant counts as able to. One that the PR's run doesn't report caught
    is missed, so leaving it out of the report never raises the share (S-QA-060, Isolation)."""
    counts, missed = {}, []
    for group, keys in chosen.items():
        counts[group] = dict.fromkeys(OUTCOMES, 0)
        for k in keys:
            if existing is not None and k not in existing:
                continue
            mine, theirs = new.get(k) in mutation.KILLED, (existing or {}).get(k) in mutation.KILLED
            counts[group]["both" if mine and theirs else "new_only" if mine else "existing_only" if theirs else "neither"] += 1
            if not mine:
                missed.append((theirs, k, group))
    return counts, [{"file": k[0], "line": k[1], "mutator": k[5], "replacement": " ".join(k[6].split())[:MAX_REPLACEMENT],
                     "group": group, "caught_by_existing": theirs} for theirs, k, group in sorted(missed)]


def pr_files(repo, old, head, entry):
    """({path: content} of the PR's new and changed files, [paths it removed]). Only the layer's tests and fixtures count:
    a change anywhere else can't be measured."""
    add, drop = {}, []
    for ch in changed_files(repo, old, head):
        paths = [p for p in (ch["old"], ch["new"]) if p]
        if not all(matches(p, [*entry["paths"], *entry["fixtures"]]) for p in paths):
            raise HarnessError("input_invalid", "the PR changes files outside the layer's tests")
        if ch["new"]:
            add[ch["new"]] = blob(repo, head, ch["new"])
        if ch["old"] and ch["old"] != ch["new"]:
            drop.append(ch["old"])
    return add, [p for p in drop if p not in add]


def linked_tests(repo, commit, acs, code_entry, graph, pats):
    """({unit test file: its content with every test emptied that cites none of these ACs}, the number of tests kept), for
    the files in the routes' own packages. A file is left out when a test to empty has no clear end."""
    out, kept = {}, 0
    for path in git(repo, "ls-tree", "-r", "--name-only", "-z", commit).decode("utf-8", "replace").split("\0"):
        if not path.startswith(scope.packages(graph)) or INTEGRATION_RE.search(path) or not matches(path, code_entry.get("unit_tests") or []):
            continue
        raw = list(text_lines(blob(repo, commit, path)) or [])
        tests = list(TestFile(path, raw, pats).tests.values())
        mine = [bool({c.split("/TC-")[0] for c in t["cites"]} & set(acs)) for t in tests]
        rest = [t for t, m in zip(tests, mine) if not m]
        if not any(mine) or any(not t["block"] for t in rest):
            continue
        for t in rest:
            first, word = t["line"] - 1, re.match(r"\s*(\w+)", t["decl"])
            raw[first:first + len(t["block"])] = [""] * len(t["block"])
            raw[first] = f'{word.group(1) if word else "it"}("left out {t["line"]}", () => {{}});'     # an empty group would fail the file
        out[path], kept = "\n".join(raw).encode(), kept + sum(mine)
    return out, kept


def discover_each(box, ranges):
    """(the mutants in these lines or None, [the files the tool can't read]). One file that its parser refuses fails the
    whole listing, so then each file is listed alone."""
    made = box.discover(mutation.patterns_for_ranges(ranges))
    if made is not None or len(ranges) < 2:
        return made, []
    each = {p: box.discover(mutation.patterns_for_ranges({p: spans})) for p, spans in sorted(ranges.items())}
    if all(m is None for m in each.values()):
        return None, []
    return [k for m in each.values() for k in m or ()], [p for p, m in each.items() if m is None][:MAX_LISTED]


def measure(repo, base, head, code_map, test_map, work, area="system", layer="api", tool=mutation.TOOL, ticket=scope.NO_TICKET):
    entry, code_entry = layer_entry(test_map, area, layer), (code_map.get("areas") or {}).get(area)
    if not entry or not code_entry or not entry.get("sandbox"):
        raise HarnessError("test_map_invalid", f"the maps have no {layer} layer with sandbox commands for area {area}")
    guards = [g for g in code_entry.get("guard_patterns") or [] if g.get("stack") == entry.get("stack")]
    pats = {k: [rx(p) for g in guards for p in g.get(k) or []] for k in ("test_decl", "assertion", "skip", "expected_failure")}
    old = merge_base(repo, base, head)
    add, drop = pr_files(repo, old, head, entry)
    files, cites = changed_tests(repo, old, head, entry, pats)
    ops = scope.operations(repo, scope.checked_ticket(ticket), cites)
    result = {"version": 4, "changes": [], "acs_without_change": [], "unreadable": [],
              "unit": {"tests": 0, "failed": 0, "untied": 0}, "status": "not_measured", "reason": None, "source": ops["source"], "why": ops["why"],
              "operations": [], "not_found": [], **{k: ops[k][:scope.MAX_OPERATIONS] for k in ("unknown", "not_cited", "setup")},
              "groups": {g: dict.fromkeys(COUNTS, 0) for g in scope.GROUPS}, "missed": [], "functions": [], "left_out": [],
              "unresolved": [], "files_left_out": 0, "seconds": dict.fromkeys(SIDES, 0), "timeouts": dict.fromkeys(SIDES, 0)}

    def stop(reason):
        return {**result, "reason": reason}
    if not files:
        return stop("no_tests")
    commands = code_entry.get("work_commands")         # the containers use the area's image and package mirror
    if not commands:
        raise HarnessError("code_map_invalid", f"area {area} has no work_commands")
    os.makedirs(work, exist_ok=True)
    log = os.path.join(work, "mutation.log")
    graph = scope.call_graph(repo, code_entry, work, mutation_env(), tool)
    plumbing, lines, tests = scope.plumbing_of(entry), {}, {}
    units, left_out, found, missing = scope.groups(graph, ops["routes"], code_entry, plumbing)
    if ops["source"] != "ticket" and ticket["acs"]:
        built = scope.built_by(repo, old, ticket["acs"], code_entry)
        lines = scope.changed_lines(repo, old, sorted({s for shas in built.values() for s in shas}), code_entry, graph, plumbing)
        tests, result["unit"]["tests"] = linked_tests(repo, old, ticket["acs"], code_entry, graph, pats) if lines else ({}, 0)

    def under_test(units, left_out, found=(), missing=()):
        result.update(operations=list(found)[:scope.MAX_OPERATIONS], not_found=list(missing)[:scope.MAX_OPERATIONS],
                      functions=[{k: u[k] for k in ("group", "name", "file", "line", "routes")} for u in units if u["group"] != "handlers" and u["name"]][:MAX_FUNCTIONS],
                      left_out=[{k: f[k] for k in ("name", "file", "line", "reason")} for f in left_out][:MAX_FUNCTIONS])
    result["unresolved"] = scope.unresolved(graph)[:MAX_LISTED]
    under_test(units, left_out, found, missing)
    if not units and not tests:
        return stop("no_operation")
    base_tree = os.path.join(work, "base")
    sandbox.base_files(repo, old, base_tree)
    box = sandbox.Sandbox(commands["image"], commands["mirror"], entry["sandbox"], log, tool)
    try:
        if not box.build(base_tree):
            return stop("build_failed")
        left = GATE_CAP

        def side(name, include, patterns, scored, **files):
            """One container's (test files, mutants), and its time off the limit that all share."""
            nonlocal left
            began = time.monotonic()
            out = box.run(name, patterns, scored, include, left, **files) if left > 0 else (None, None)
            result["seconds"][name] = round(time.monotonic() - began)
            left -= time.monotonic() - began
            result["timeouts"][name] = sum(1 for s in (out[1] or {}).values() if s == "Timeout")
            return out
        # Every mutant is listed, and the ones to score are chosen, before any code of the PR runs.
        tied = []
        if tests:
            made, unreadable = discover_each(box, scope.line_ranges(lines))
            if made is None:
                return stop("unfinished")
            if made:
                passed, caught = side("unit", sorted(tests), mutation.patterns_for_mutants(made), set(made), add=tests)
                if passed is None or caught is None and any(passed.get(f) is True for f in tests):
                    return stop("unfinished")
                # Otherwise no report of the mutants means that no test file passed, so nothing is tied.
                tied = [k for k in made if (caught or {}).get(k) in mutation.KILLED]
                result["unit"].update(failed=sum(1 for f in tests if passed.get(f) is not True), untied=len(made) - len(tied))
        if tied:
            made, (units, left_out) = tied, scope.changed_units(graph, lines, plumbing)
            under_test(units, left_out)
            wrote = {s for numbers in lines.values() for s in numbers.values()}
            result.update(source="changes", why=result["why"] if result["why"] in scope.UNUSABLE else None, setup=[], not_cited=[], unreadable=unreadable, changes=sorted(wrote)[:scope.MAX_CHANGES],
                          acs_without_change=[a for a in ticket["acs"] if not wrote & set(built.get(a, ()))])
        else:
            if result["why"] in ("missing", "empty") and ticket["acs"]:
                result["why"] = "no_change"
            if not units:
                return stop("no_operation")
            made = box.discover(mutation.patterns_for_ranges(scope.ranges(units)))
        if made is None:
            return stop("unfinished")
        assigned = scope.assign(made, units, left_out)
        chosen = scope.choose(assigned, units, scope.CHANGED_SLOTS if tied else None)
        for i, keys in assigned.items():
            result["groups"][units[i]["group"]]["generated"] += len(keys)
        for g, keys in chosen.items():
            result["groups"][g]["chosen"] = len(keys)
        if not any(chosen.values()):
            return stop("no_mutants")
        # Stryker takes source ranges, so smaller mutants inside a chosen one run too. They aren't scored.
        scored = {k for keys in chosen.values() for k in keys}
        patterns = mutation.patterns_for_mutants(scored)
        # The existing tests first, as they are on the base, so their result is taken before the PR's code starts.
        existing = None
        if any(is_test_file(p, entry) for p in git(repo, "ls-tree", "-r", "--name-only", "-z", old).decode().split("\0")):
            _, existing = side("existing", entry["paths"], patterns, scored)
            if existing is None:
                return stop("unfinished")
        passed, new = side("new", sorted(files), patterns, scored, add=add, drop=drop)
    except (sandbox.SetupError, subprocess.SubprocessError, OSError) as err:
        # Not the PR's doing. The log on the runner has the details: they can hold the repo's own output.
        raise HarnessError("sandbox_failed", f"the containers didn't work ({type(err).__name__})") from None
    finally:
        box.close()
    if passed is None:
        return stop("unfinished")
    mine = [f for f in files if passed.get(f) is True]
    result["files_left_out"] = len(files) - len(mine)
    if not mine:
        return stop("no_green_tests")
    if new is None:
        return stop("unfinished")
    counts, result["missed"] = tally(chosen, new, existing)
    for g, c in counts.items():
        result["groups"][g].update(c)
    if not any(c[o] for c in counts.values() for o in OUTCOMES):
        return stop("no_mutants")
    return {**result, "status": "measured"}


# ---- the comment ------------------------------------------------------------------------------

def whole(v, top=10**6):
    return type(v) is int and 0 <= v < top


def checked(r):
    """The result, or HarnessError when it isn't what `run` writes."""
    def text(v, pattern):
        return isinstance(v, str) and pattern.fullmatch(v) is not None

    def rows(v, cap, fields):
        """A list of at most `cap` objects with exactly these fields, each passing its check."""
        return isinstance(v, list) and len(v) <= cap and all(isinstance(x, dict) and set(x) == set(fields)
                                                             and all(ok(x[k]) for k, ok in fields.items()) for x in v)

    def names(v):
        return isinstance(v, list) and len(v) <= scope.MAX_OPERATIONS and all(text(x, OP_RE) for x in v)
    place = {"file": lambda v: text(v, PATH_RE), "line": lambda v: whole(v) and v > 0}
    function = {**place, "name": lambda v: text(v, NAME_RE)}
    try:
        ok = (set(r) == {"version", "status", "reason", "source", "why", "operations", "not_found", "unknown", "not_cited", "setup",
                         "groups", "missed", "functions", "left_out", "unresolved", "files_left_out", "seconds", "timeouts", "changes",
                         "acs_without_change", "unreadable", "unit"} and r["version"] == 4
              and (r["status"] == "measured" and r["reason"] is None or r["status"] == "not_measured" and r["reason"] in REASONS)
              and (r["source"] in ("ticket", "changes") and r["why"] is None or r["source"] == "changes" and r["why"] in scope.UNUSABLE or r["source"] == "citations" and r["why"] in scope.LINE_REASONS)
              and all(names(r[k]) for k in ("operations", "not_found", "unknown", "not_cited", "setup"))
              and all(isinstance(r[k], list) and len(r[k]) <= cap and all(text(x, p) for x in r[k])
                      for k, cap, p in (("changes", scope.MAX_CHANGES, SHA_RE), ("acs_without_change", scope.MAX_ACS, AC_RE),
                                         ("unreadable", MAX_LISTED, PATH_RE)))
              and bool(r["changes"]) == (r["source"] == "changes") and (r["source"] == "changes" or not r["acs_without_change"] + r["unreadable"])
              and set(r["groups"]) == set(scope.GROUPS)
              and all(set(c) == set(COUNTS) and all(whole(v) for v in c.values()) and sum(c[o] for o in OUTCOMES) <= c["chosen"] <= c["generated"]
                      for c in r["groups"].values())
              and rows(r["missed"], MAX_LISTED, {**place, "mutator": lambda v: text(v, MUTATOR_RE), "group": lambda v: v in scope.GROUPS,
                                                 "replacement": lambda v: isinstance(v, str) and len(v) <= MAX_REPLACEMENT,
                                                 "caught_by_existing": lambda v: type(v) is bool})
              and rows(r["functions"], MAX_FUNCTIONS, {**function, "group": lambda v: v in ("own", "shared", "changed"), "routes": whole})
              and rows(r["left_out"], MAX_FUNCTIONS, {**function, "reason": lambda v: v in scope.LEFT_OUT})
              and rows(r["unresolved"], MAX_LISTED, place) and whole(r["files_left_out"])
              and all(set(r[k]) == set(SIDES) and all(whole(v) for v in r[k].values()) for k in ("seconds", "timeouts"))
              and set(r["unit"]) == {"tests", "failed", "untied"} and all(whole(v) for v in r["unit"].values()))
    except (AttributeError, KeyError, TypeError):
        ok = False
    if not ok:
        raise HarnessError("input_invalid", "the mutation result doesn't have the expected shape")
    return r


def share(r, groups):
    """`7 of 9 (77%)` over these groups, or None when none of their mutants ran."""
    sums = {o: sum(r["groups"][g][o] for g in groups) for o in OUTCOMES}
    if not any(sums.values()):
        return None
    mine = sums["new_only"] + sums["both"]
    total = mine + sums["existing_only"]
    return f"{mine} of {total} ({100 * mine // total if total else 0}%)"


def share_of_all(r):
    """`7 of 12 (58%)` over all scored mutants, those that nobody catches included."""
    sums = {o: sum(c[o] for c in r["groups"].values()) for o in OUTCOMES}
    mine, every = sums["new_only"] + sums["both"], sum(sums.values())
    return f"{mine} of {every} ({100 * mine // every}%)"


def minutes(seconds):
    return f"{seconds // 60} min {seconds % 60} s"


def listed(names):
    return ", ".join(f"`{x}`" for x in names)


def details(title, head, lines):
    return [f"<details><summary>{title}</summary>", "", head, "| " + " | ".join("---" for _ in head.strip("| ").split(" | ")) + " |",
            *lines, "", "</details>", ""] if lines else []


def render(r, pr, head, staff, run_url=""):
    return f"{MARKER}\n### Mutation report (S-QA-060)\n\nReport only: it blocks nothing. " + body(checked(r), pr, head, staff, run_url)


def body(r, pr, head, staff, run_url=""):
    """The figures of a checked result, the same for the report and for the gate (staff-qa checks/mutation_gate.py)."""
    changed = r["source"] == "changes"
    out = [f"The script breaks the code {'that was built for this ticket' if changed else 'of the operations under test'} in small ways "
           "and checks whether the tests notice.", ""]
    if r["status"] == "measured":
        narrow, wide = share(r, scope.NARROW), share(r, scope.GROUPS)
        out += ["| Share caught by this PR's tests | |", "| --- | --- |",
                *([f"| **Code that was built for this ticket** | {wide} |", f"| **The same, with the gaps counted** | {share_of_all(r)} |"] if changed else
                  [f"| **Narrow:** handlers and own functions | {narrow or 'not measured: no mutant in them ran'} |",
                   f"| **Wide:** shared functions too | {wide} |"]), "",
                f"The {'first ' if changed else ''}total is what these tests or the existing ones catch. A low share can still be a good PR when existing "
                "tests already cover the operation, and it is near 100% when the operation had no tests before.", "",
                "| Broken versions | This PR only | Both | Existing only | Nobody (gaps) | Scored | Possible |",
                "| --- | --- | --- | --- | --- | --- | --- |"]
        for g in scope.GROUPS:
            c = r["groups"][g]
            if (g == "changed") != changed:
                continue
            out.append(f"| {TITLES[g]} | " + " | ".join(str(c[o]) for o in OUTCOMES) + f" | {sum(c[o] for o in OUTCOMES)} | {c['generated']} |")
        capped = sum(c["generated"] - c["chosen"] for c in r["groups"].values())
        lost = sum(c["chosen"] - sum(c[o] for o in OUTCOMES) for c in r["groups"].values())
        out += ["", f"{capped} left out by the cap of {MAX_MUTANTS}" + (f", and {lost} chosen but couldn't run" if lost else "") + ".", ""]
    else:
        out += [f"**Not measured:** {REASONS[r['reason']]}.", ""]
    if any(r["seconds"].values()):
        out += [f"**Time:** {minutes(r['seconds']['existing'])} for the existing tests and {minutes(r['seconds']['new'])} for this PR's, "
                f"of {GATE_CAP // 60} minutes for all runs" + (f" ({minutes(r['seconds']['unit'])} for the unit tests)" if r["seconds"]["unit"] else "") + ".", ""]
    if any(r["timeouts"].values()):
        out += [f"**Timed out:** {r['timeouts']['existing']} of the broken versions with the existing tests and {r['timeouts']['new']} with this PR's. "
                "They count as caught, so check them when there are many.", ""]
    if r["files_left_out"]:
        out += [f"{r['files_left_out']} test file(s) left out, because a test in them fails on the unbroken code.", ""]
    if r["reason"] == "no_tests":
        pass
    elif changed:
        out += ["**Code under test:** the lines that these merged changes wrote for the ticket's criteria, from git: " + ", ".join(r["changes"])
                + f". Only breaks that the Developer's {r['unit']['tests']} unit tests for these criteria catch are scored; {r['unit']['untied']} others were left out."]
        if r["why"]:
            out += [f"- The ticket's `Operations under test:` line wasn't used: {scope.LINE_REASONS[r['why']]}."]
        if r["unit"]["failed"]:
            out += [f"- {r['unit']['failed']} unit test file(s) fail on the unbroken code here, so they tie nothing."]
        if r["acs_without_change"]:
            out += ["- No merged change found for these criteria, so their code isn't measured: " + listed(r["acs_without_change"]) + "."]
        if r["unreadable"]:
            out += ["- The tool can't read these files, so their changed lines aren't measured: " + listed(r["unreadable"]) + "."]
    elif r["source"] == "ticket":
        out += ["**Operations under test**, from the ticket's line: " + (listed(r["operations"]) or "none") + "."]
    else:
        out += [f"**Operations under test**, from the tests' citations, because {scope.LINE_REASONS[r['why']]}: " + (listed(r["operations"]) or "none")
                + ". These figures don't count toward the threshold."]
    out += [f"- {label}: {listed(r[k])}." for k, label in (
        ("not_found", "No single route handler found"), ("unknown", "In the line, but not a known operation; skipped"),
        ("not_cited", "In the line, but cited by no new or changed test"), ("setup", "Cited, but not in the line; counted as setup and not broken")) if r[k]]
    out.append("")
    out += details(f"Missed by this PR's tests ({len(r['missed'])})", "| Where | Group | Change | Replaced with | Existing tests |",
                   [f"| `{m['file']}:{m['line']}` | {TITLES[m['group']]} | {m['mutator']} | {esc(m['replacement']) or '(nothing)'} | "
                    f"{'catch it' if m['caught_by_existing'] else 'miss it too (gap)'} |" for m in r["missed"]])
    out += details(f"{'Functions with changed lines' if changed else 'Functions behind the handlers'} ({len(r['functions'])})", "| Function | Where | Group | Routes that reach it |",
                   [f"| `{f['name']}` | `{f['file']}:{f['line']}` | {TITLES[f['group']]} | {f['routes']} |"
                    for f in sorted(r["functions"], key=lambda f: (f["group"], -f["routes"], f["file"], f["line"]))])
    out += details(f"Functions left out ({len(r['left_out'])})", "| Function | Where | Why |",
                   [f"| `{f['name']}` | `{f['file']}:{f['line']}` | {scope.LEFT_OUT[f['reason']]} |" for f in r["left_out"]])
    if r["operations"]:
        out += [f"Functions are found by reading the code, at most {scope.DEPTH} steps from a handler. Code that arrives as a value (an injected "
                "store or provider, a callback in a variable, a framework hook) is missed, and a shared function that another "
                "route reaches only that way looks own."
                + (" Routes the script couldn't resolve: " + ", ".join(f"`{u['file']}:{u['line']}`" for u in r["unresolved"]) + "." if r["unresolved"] else ""), ""]
    out.append(f"PR {pr} · head {head[:7]} · script staff@{staff[:7]}" + (f" · [run]({run_url})" if run_url else ""))
    return "\n".join(out) + "\n"


def check_names(pr, head, staff, run_url):
    if not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in (head, staff)) or not re.fullmatch(r"[1-9][0-9]{0,9}", pr) \
            or not re.fullmatch(r"(https://github\.com/[\w./-]+)?", run_url):
        raise HarnessError("input_invalid", "--pr, --head, --staff or --run-url has an unexpected format")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("ticket")
    t.add_argument("--operators", required=True)
    t.add_argument("--out", required=True)
    t.add_argument("--body")
    t.add_argument("--editor-id", default="")
    r = sub.add_parser("run")
    for name in ("--repo", "--base", "--head", "--code-map", "--test-map", "--work", "--out"):
        r.add_argument(name, required=True)
    r.add_argument("--ticket")
    r.add_argument("--area", default="system")
    r.add_argument("--layer", default="api", choices=["api"])
    c = sub.add_parser("render")
    c.add_argument("--in", dest="path", required=True)
    c.add_argument("--out", required=True)
    for name in ("--pr", "--head", "--staff"):
        c.add_argument(name, required=True)
    c.add_argument("--run-url", default="")
    args = ap.parse_args()
    if args.cmd == "ticket":
        facts = scope.NO_TICKET
        if args.body:
            if not re.fullmatch(r"[0-9]{0,20}", args.editor_id):
                raise HarnessError("input_invalid", "--editor-id has an unexpected format")
            with open(args.body, encoding="utf-8", errors="replace", newline="") as fh:
                facts = scope.ticket_facts(fh.read(MAX_TICKET), int(args.editor_id) if args.editor_id else None, load_operator_ids(args.operators))
        write_json(args.out, facts)
        print(f"operations line: {facts['reason'] or 'usable'}")
        return
    if args.cmd == "run":
        ticket = load_json(args.ticket, "artifact_missing") if args.ticket else scope.NO_TICKET
        result = measure(os.path.abspath(args.repo), args.base, args.head, load_code_map(args.code_map, CODE_MAP_SCHEMA),
                         load_test_map(args.test_map, TEST_MAP_SCHEMA), os.path.abspath(args.work), args.area, args.layer, ticket=ticket)
        write_json(args.out, result)
        print(f"mutation report: {result['status']} {result['reason'] or ''}".rstrip())
        return
    check_names(args.pr, args.head, args.staff, args.run_url)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render(load_json(args.path, "artifact_missing"), args.pr, args.head, args.staff, args.run_url))


if __name__ == "__main__":
    run_main(main)
