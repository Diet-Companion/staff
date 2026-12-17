"""What the mutation report breaks (S-QA-060): the code under test and the mutants to score.
No model, no network, and no product code runs.

Where the code under test comes from, the first that gives any:
  ticket     the line `Operations under test: getPlan, startPlan`, when an operator wrote one;
  changes    the product changes that built the ticket's ACs, read from git (built_by, changed_lines), as far as the unit
             tests for those ACs catch a break there (qa_mutation_report.py). Nobody picks;
  citations  the operations the PR's tests cite.

1. ticket_facts()  The ticket's line, its ACs and its interface versions. They count only when the account that last wrote
                   the body is in governance/operators.yml. The caller passes the body and that account's ID.
2. operations()    Each named ID in the interface version the ticket cites (the highest per interface), or in the latest
                   approved version when it cites none. Without a usable line, the operations the PR's tests cite.
   built_by()      A change built an AC when it added a unit test line that cites it (S-DEV-016). Only changes merged
                   before the test PR's merge base count, so the PR can't add one.
   changed_lines() The lines those changes wrote that are still there (git blame), in the source a route can reach.
                   Lines that a later change rewrote belong to that one.
3. groups()        The handlers of those operations, and the functions behind them at most DEPTH steps away: `own` when
                   only routes under test reach them, at any depth, `shared` when another route does too. The graph
                   comes from mutation/callgraph.cjs, over every route the area's source declares.
   changed_units() The functions that hold changed lines. They form one group, `changed`, with one share.
4. choose()        At most 50 mutants, before any of them runs: SLOTS per group, by a hash of each mutant's key.

Static analysis misses code that arrives as a value: an injected store or provider, a callback held in a variable, a
framework hook. Code imported from another package's build output is missed too, as the tests run that build, not its
source.
"""
import hashlib
import json
import os
import re
import subprocess

import yaml

import mutation
from code_map import matches
from common import HarnessError, current_version
from dev_bundle import front_matter
from dev_diff_check import cite_tokens, git

DEPTH = 3                                             # steps from a handler (starting value)
SLOTS = {"handlers": 20, "own": 20, "shared": 10}     # starting values; unused slots move on in this order
CHANGED_SLOTS = {"changed": sum(SLOTS.values())}
GROUPS = (*SLOTS, "changed")
NARROW = ("handlers", "own", "changed")               # the groups of the share the threshold applies to
MAX_ACS = 100
MAX_CHANGES = 50                                      # listed
AC_NAME = r"REQ-\d{3,6}/AC-\d{3,6}"
MAX_OPERATIONS = 50
METHODS = ("get", "post", "put", "patch", "delete")
OP_NAME = r"[A-Za-z][A-Za-z0-9]{0,79}"
OP_RE = re.compile(rf"^(IF-\d{{3,}})@(\d+\.\d+\.\d+)#({OP_NAME})$")
INTERFACE_RE = re.compile(r"\b(IF-\d{3,6})@(\d{1,6}\.\d{1,6}\.\d{1,6})(?![\w.]*\d)")
# Anything that looks like the line, whatever its markup, so a bad one is reported and not taken for a missing one.
LINE_LIKE_RE = re.compile(r"^[\s>*_`#+.\d-]*operations\s+under\s+test[\s*_`]*:", re.I)
LINE_RE = re.compile(r"^Operations under test:[ \t]*(.*?)[ \t]*$")
# Why the ticket's line isn't used.
LINE_REASONS = {
    "no_ticket": "the PR has no ticket",
    "other_account": "the ticket's body was last written by an account that isn't an operator",
    "missing": "the ticket has no `Operations under test:` line",
    "empty": "the ticket's line names no operation",
    "malformed": "the ticket's line isn't a plain list of operation IDs separated by commas",
    "repeated": "the ticket has the line more than once",
    "unknown": "the ticket's line names no known operation",
    "no_change": "the ticket names no operation, and no merged change with a unit test for its criteria was found",
}
LEFT_OUT = {"generated": "generated code", "protected": "protected path", "plumbing": "listed as plumbing"}


# ---- 1. the ticket's line ---------------------------------------------------------------------

# The ticket has a line, and it can't be used. The report says so whatever the script measures instead.
UNUSABLE = ("empty", "malformed", "repeated", "unknown")


def parse_line(text):
    """([operation IDs], None), or ([], reason)."""
    lines = [x for x in re.split(r"\r\n|\r|\n", text) if LINE_LIKE_RE.match(x)]
    if len(lines) != 1:
        return [], "repeated" if lines else "missing"
    m = LINE_RE.match(lines[0])
    if not m:
        return [], "malformed"
    if not m.group(1):
        return [], "empty"
    ids = [x.strip(" \t") for x in m.group(1).split(",")]
    if len(ids) > MAX_OPERATIONS or not all(re.fullmatch(OP_NAME, x) for x in ids):
        return [], "malformed"
    return list(dict.fromkeys(ids)), None


def version_key(version):
    return tuple(int(x) for x in version.split("."))


def ticket_facts(text, editor_id, operator_ids):
    """What `run` may know of the ticket. `editor_id` is the account that last wrote the body, or None. Another
    account's body isn't read at all."""
    if editor_id is None or editor_id not in operator_ids:
        return {"version": 2, "operations": [], "reason": "other_account", "interfaces": [], "acs": []}
    ids, reason = parse_line(text)
    highest = {}
    for iid, version in INTERFACE_RE.findall(text):
        if iid not in highest or version_key(version) > version_key(highest[iid]):
            highest[iid] = version
    return {"version": 2, "operations": ids, "reason": reason, "interfaces": [f"{i}@{v}" for i, v in sorted(highest.items())][:20],
            "acs": sorted(set(re.findall(rf"\b{AC_NAME}\b", text)))[:MAX_ACS]}


NO_TICKET = {"version": 2, "operations": [], "reason": "no_ticket", "interfaces": [], "acs": []}


def checked_ticket(t):
    """The facts, or HarnessError when they aren't what ticket_facts() returns."""
    def strings(v, pattern, cap):
        return isinstance(v, list) and len(v) <= cap and all(isinstance(x, str) and re.fullmatch(pattern, x) for x in v)
    ok = (isinstance(t, dict) and set(t) == {"version", "operations", "reason", "interfaces", "acs"} and t["version"] == 2
          and strings(t["acs"], AC_NAME, MAX_ACS)
          and strings(t["operations"], OP_NAME, MAX_OPERATIONS) and strings(t["interfaces"], r"IF-\d{3,6}@\d+\.\d+\.\d+", 20)
          and (t["reason"] is None and t["operations"] or t["reason"] in LINE_REASONS and t["reason"] != "no_change" and not t["operations"]))
    if not ok:
        raise HarnessError("input_invalid", "the ticket facts don't have the expected shape")
    return t


# ---- 2. the operations under test ------------------------------------------------------------

def interface_versions(repo, iid=None):
    """{interface ID: [its version entries]} at the PR's head. An ID that two files claim has none."""
    out = {}
    for path in git(repo, "ls-files", "architecture").decode().split("\n"):
        m = re.search(r"/(IF-\d{3,6})\.md$", path)
        if m and iid in (None, m.group(1)):
            versions = (front_matter(os.path.join(repo, path)) or {}).get("versions")
            entries = [v for v in versions if isinstance(v, dict)] if isinstance(versions, list) else []
            out[m.group(1)] = [] if m.group(1) in out else entries
    return out


def spec_routes(repo, iid, version):
    """{operation ID: (method, path)} of one interface version's spec, or of its replacement's (S-ARCH-062);
    empty when it can't be read."""
    records = {iid: {"versions": interface_versions(repo, iid).get(iid, [])}}
    spec = (current_version(records, iid, version) or {}).get("spec")
    if not isinstance(spec, str) or ".." in spec.split("/") or not spec.startswith("architecture/"):
        return {}
    try:
        with open(os.path.join(repo, spec), encoding="utf-8") as fh:
            paths = (yaml.safe_load(fh) or {}).get("paths") or {}       # JSON is YAML too
    except (OSError, yaml.YAMLError):
        return {}
    return {ops[method]["operationId"]: (method, path) for path, ops in paths.items() for method in METHODS
            if isinstance(ops, dict) and isinstance(ops.get(method), dict) and isinstance(ops[method].get("operationId"), str)}


def latest_approved(repo):
    """The latest approved version of every interface."""
    out = []
    for iid, entries in sorted(interface_versions(repo).items()):
        approved = [v["version"] for v in entries if v.get("status") == "approved" and re.fullmatch(r"\d+\.\d+\.\d+", str(v.get("version")))]
        if approved:
            out.append(f"{iid}@{max(approved, key=version_key)}")
    return out


def operations(repo, ticket, cites):
    """{source, why, routes: {operation: (method, path) or None}, unknown, not_cited, setup}."""
    cited = {}
    for cid in sorted(c for c in cites if OP_RE.match(c)):
        iid, version, op = OP_RE.match(cid).groups()
        cited[op] = spec_routes(repo, iid, version).get(op) or cited.get(op)
    out = {"source": "ticket", "why": None, "unknown": [], "not_cited": [], "setup": []}
    why = ticket["reason"]
    if why is None:
        tables = [spec_routes(repo, *x.split("@")) for x in ticket["interfaces"] or latest_approved(repo)]
        hits = {op: [t[op] for t in tables if op in t] for op in ticket["operations"]}
        named = {op: found[0] for op, found in hits.items() if len(found) == 1}
        out["unknown"] = sorted(set(hits) - set(named))
        if named:
            return {**out, "routes": named, "not_cited": sorted(set(named) - set(cited)), "setup": sorted(set(cited) - set(hits))}
        why = "unknown"
    return {**out, "source": "citations", "why": why, "routes": cited}


# ---- the changes that built the ticket's ACs ---------------------------------------------------

def built_by(repo, commit, acs, code_entry):
    """{AC: [the changes on the first-parent line of `commit` that added a unit test line citing it]}."""
    out = {}
    globs = code_entry.get("unit_tests") or []
    if not acs or not globs:
        return out
    # git() takes paths literally, so it gets the globs' folders, and the test files are picked out here.
    folders = sorted({g.split("*")[0].rpartition("/")[0] or "." for g in globs})
    log = git(repo, "log", "--first-parent", "-m", "--format=%x00%H", "-p", "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
              "--no-renames", commit, "--", *folders).decode("utf-8", "replace")
    for part in log.split("\0")[1:]:
        sha, _, diff = part.partition("\n")
        cited, test = set(), False
        for line in diff.split("\n"):
            if line.startswith("+++ "):
                test = line.startswith("+++ b/") and matches(line[6:].rstrip("\t"), globs)
            elif test and line.startswith("+"):
                cited |= {c.split("/TC-")[0] for c in cite_tokens(line)}
        for ac in cited & set(acs):
            out.setdefault(ac, []).append(sha)
    return out


def packages(graph):
    """The top folders that hold the routes."""
    return tuple(sorted({r["file"].split("/")[0] + "/" for r in graph["routes"]}))


def blamed(repo, commit, path, commits):
    """The lines of a file at `commit` that one of these commits wrote last."""
    out, n = {}, None
    for line in git(repo, "blame", "--porcelain", "-w", commit, "--", path).decode("utf-8", "replace").split("\n"):
        m = re.match(r"^([0-9a-f]{40}) \d+ (\d+)", line)
        if m and n is None:
            if m.group(1) in commits:
                out[int(m.group(2))] = m.group(1)
            n = int(m.group(2))
        elif line.startswith("\t"):
            n = None
    return out


def changed_lines(repo, commit, changes, code_entry, graph, plumbing):
    """({file: {line: the change that wrote it}}) for the source a route can reach: files in the routes' own packages,
    without tests, generated, protected or plumbing files."""
    members = {}
    for sha in changes:
        members[sha] = sha
        for c in git(repo, "rev-list", f"{sha}^1..{sha}").decode().split():
            members.setdefault(c, sha)
    skip = [*(code_entry.get("generated") or []), *(code_entry.get("protected") or []), *(code_entry.get("unit_tests") or []), *plumbing[0]]
    touched = {p for sha in changes for p in git(repo, "diff", "--name-only", "--no-renames", "-z", f"{sha}^1", sha).decode("utf-8", "replace").split("\0")}
    there = set(git(repo, "ls-tree", "-r", "--name-only", "-z", commit).decode("utf-8", "replace").split("\0"))
    out = {}
    for path in sorted(p for p in touched & there if p.startswith(packages(graph)) and matches(p, code_entry.get("source") or [])
                       and mutation.SOURCE_RE.search(p) and not mutation.TEST_RE.search(p) and not matches(p, skip)):
        lines = {n: members[c] for n, c in blamed(repo, commit, path, members).items()}
        if lines:
            out[path] = lines
    return out


def changed_units(graph, lines, plumbing):
    """(units, left_out) like groups(): every function that holds a changed line, and the rest of each file as one unit."""
    reach = [steps_from(r, graph["functions"]) for r in graph["routes"]]
    units, left_out = [], []
    for i, fn in enumerate(graph["functions"]):
        if any(fn["start"][0] <= n <= fn["end"][0] for n in lines.get(fn["file"], ())):
            at = {"name": fn["name"], "file": fn["file"], "line": fn["start"][0], "spans": [(fn["file"], fn["start"], fn["end"])]}
            if fn["name"] in plumbing[1] or fn["name"].split(".")[-1] in plumbing[1]:
                left_out.append({**at, "reason": "plumbing"})
            else:
                units.append({**at, "group": "changed", "routes": sum(i in r for r in reach)})
    units += [{"group": "changed", "name": None, "file": f, "line": 1, "spans": [(f, [1, 0], [10 ** 7, 0])], "routes": 0} for f in sorted(lines)]
    return units, left_out


def line_ranges(lines):
    """{file: [(first, last)]} of the changed lines."""
    out = {}
    for path, numbers in lines.items():
        for n in sorted(numbers):
            spans = out.setdefault(path, [])
            if spans and spans[-1][1] == n - 1:
                spans[-1] = (spans[-1][0], n)
            else:
                spans.append((n, n))
    return out


def shape(path):
    """A path with its parameters' names dropped: `/days/{date}` and `/days/:day` are the same route."""
    return re.sub(r"\{[^}/]+\}|:[A-Za-z_]\w*", "*", path)


# ---- 3. the code behind them ------------------------------------------------------------------

def call_graph(repo, code_entry, work, env, tool=mutation.TOOL):
    """callgraph.cjs's routes and functions, over the area's source without its tests."""
    files = [p for p in git(repo, "ls-files").decode().split("\n")
             if matches(p, code_entry.get("source") or []) and mutation.SOURCE_RE.search(p) and not p.endswith(".d.ts")
             and not mutation.TEST_RE.search(p) and not matches(p, code_entry.get("unit_tests") or [])
             and not os.path.islink(os.path.join(repo, p))]
    listed, out = os.path.join(work, "source-files.json"), os.path.join(work, "callgraph.json")
    with open(listed, "w", encoding="utf-8") as fh:
        json.dump(files, fh)
    try:
        subprocess.run(["node", os.path.join(tool, "callgraph.cjs"), repo, listed, out], env=env, check=True, timeout=300,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HarnessError("callgraph_failed", f"the static analysis of the source failed ({type(exc).__name__})") from None


def steps_from(route, functions):
    """{function ID: steps from the route's handler}. A named handler is step 0, so what it calls is step 1."""
    own = [] if route["handler"] is None else [route["handler"]]
    steps = {f: 0 for f in own}
    level, n = [*route["calls"], *(g for f in own for g in functions[f]["calls"])], 0
    while level:
        n += 1
        fresh = [f for f in dict.fromkeys(level) if f not in steps]
        steps.update({f: n for f in fresh})
        level = [g for f in fresh for g in functions[f]["calls"]]
    return steps


def plumbing_of(layer):
    """(path globs, function names) of the layer's `mutation.plumbing` in .staff/tests.yml; none for `mutation: none`."""
    entry = layer.get("mutation")
    listed = (entry.get("plumbing") or {}) if isinstance(entry, dict) else {}
    return listed.get("paths") or [], set(listed.get("functions") or [])


def groups(graph, routes, code_entry, plumbing):
    """(units, left_out, operations found, operations not found). A unit is {group, name, file, spans, line, routes}.
    An operation whose route is declared twice isn't found: the script can't tell which one answers."""
    functions, found, missing = graph["functions"], {}, []
    for op, route in sorted(routes.items()):
        hits = [i for i, r in enumerate(graph["routes"]) if route and r["path"] is not None and (r["method"], shape(r["path"])) == (route[0], shape(route[1]))]
        if len(hits) == 1 and graph["routes"][hits[0]]["resolved"]:
            found.setdefault(hits[0], op)
        else:
            missing.append(op)
    reach = [steps_from(r, functions) for r in graph["routes"]]
    units, handler_functions, files = [], set(), set()
    for i, op in found.items():
        r = graph["routes"][i]
        spans = [(r["file"], r["start"], r["end"])]
        if r["handler"] is not None and r["handler"] not in handler_functions:
            f = functions[r["handler"]]
            handler_functions.add(r["handler"])
            spans.append((f["file"], f["start"], f["end"]))
        files |= {s[0] for s in spans}
        units.append({"group": "handlers", "name": op, "file": r["file"], "line": r["start"][0], "spans": spans, "routes": 1})
    near = {}
    for i in found:
        for f, n in reach[i].items():
            near[f] = min(n, near.get(f, n))
    left_out, (paths, names) = [], plumbing
    for f in sorted(f for f, n in near.items() if n <= DEPTH and f not in handler_functions):
        fn = functions[f]
        by = [i for i, r in enumerate(reach) if f in r]
        reason = ("generated" if matches(fn["file"], code_entry.get("generated") or []) else
                  "protected" if matches(fn["file"], code_entry.get("protected") or []) and fn["file"] not in files else
                  "plumbing" if matches(fn["file"], paths) or fn["name"] in names or fn["name"].split(".")[-1] in names else None)
        at = {"name": fn["name"], "file": fn["file"], "line": fn["start"][0]}
        if reason:
            left_out.append({**at, "reason": reason, "spans": [(fn["file"], fn["start"], fn["end"])]})
        else:
            units.append({**at, "group": "own" if set(by) <= set(found) else "shared", "spans": [(fn["file"], fn["start"], fn["end"])], "routes": len(by)})
    known = sorted(set(routes) - set(missing))
    return units, left_out, known, missing


def unresolved(graph):
    """Routes whose path or handler the analysis can't find."""
    return [{"file": r["file"], "line": r["start"][0]} for r in graph["routes"] if not r["resolved"]]


# ---- 4. the mutants ---------------------------------------------------------------------------

def ranges(units):
    """{file: [(first line, last line)]} that holds every unit."""
    out = {}
    for u in units:
        for path, start, end in u["spans"]:
            if (start[0], end[0]) not in out.setdefault(path, []):
                out[path].append((start[0], end[0]))
    return {p: sorted(s) for p, s in out.items()}


def owner(key, units):
    """The index of the smallest unit that holds the mutant, or None. A function inside another one keeps its own."""
    best = None
    for i, u in enumerate(units):
        for path, start, end in u["spans"]:
            if path == key[0] and tuple(start) <= (key[1], key[2]) and (key[3], key[4]) <= tuple(end):
                size = (end[0] - start[0], end[1] - start[1])
                if best is None or size < best[0]:
                    best = (size, i)
    return None if best is None else best[1]


def hashed(key):
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def assign(keys, units, left_out=()):
    """{unit index: [its mutants, by hash]}. A mutant in left-out code belongs to nobody."""
    out, every = {}, [*units, *left_out]
    for k in sorted(set(keys), key=hashed):
        i = owner(k, every)
        if i is not None and i < len(units):
            out.setdefault(i, []).append(k)
    return out


def in_turn(lists):
    """Each list gives one in turn. The lists go by the hash of their first mutant."""
    lists = sorted(lists, key=lambda ks: hashed(ks[0]))
    return [ks[n] for n in range(max(map(len, lists), default=0)) for ks in lists if n < len(ks)]


def choose(assigned, units, slots=None):
    """{group: [the mutants to score]}: each group's slots, then the unused ones to handlers, own and shared in turn."""
    slots = slots or SLOTS
    order = {g: in_turn([ks for i, ks in assigned.items() if units[i]["group"] == g]) for g in GROUPS}
    take = {g: min(slots.get(g, 0), len(order[g])) for g in GROUPS}
    free = sum(slots.values()) - sum(take.values())
    for g in GROUPS:
        more = min(free, len(order[g]) - take[g])
        take[g] += more
        free -= more
    return {g: order[g][:take[g]] for g in GROUPS}
