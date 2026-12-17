"""The QA diff check for test-generator PRs (S-QA-040, S-QA-041). No model, and no product code runs.

CI runs it on every `agent/test-gen-api/*` PR (G3, S-GEN-020). It diffs the PR's merge base against its
head in a git checkout, with the test map, the code map and the cited sources read from the base branch:
  - blocked: what no sign-off clears: a path outside the layer's scope (S-QA-014), a new test with no
    citation or one that cites no live source (S-QA-007, S-QA-010), an expected-failure marker without a
    citation or a defect ticket, one removed by a generator, a base other than `main` (S-QA-012);
  - flags: what needs an operator sign-off: a test removed, skipped or newly expected to fail, an assertion
    removed or weakened, a cited expected value changed, a fixture, mock or request document changed.

Codes are S-QA-055's `<group>.<item>`. A flag ID is `<group>.` plus 12 hex characters of sha256 over
(check, element) (S-QA-042). A sign-off is a line `/signoff <flag ID> [<flag ID>]` in a PR comment by an
operator, read as in dev_diff_check.py, whose git, hunk and sign-off code this script shares.

Interpretations and deferrals. Each one flags or blocks more than the rule asks, never less:
  - Assertions are compared as whole statements (an `expect(...)` over several lines is one), with comments
    blanked out first, so a commented-out assertion or test counts as removed.
  - A removed assertion is paired with an added one in the same test that has the same subject, the text
    before the matcher. Unpaired, it is `assertion.line_removed`.
  - A test's span runs to the next declaration, so it also holds helpers below the test. A new test added
    between the two cuts the span. The assertions that leave it then aren't flagged, under the conditions of
    dev_diff_check.py: the test's own block is identical in base and head, and the file lost no assertion.
  - The cited-value lint has no exception yet for a value that follows a re-pointed source (S-QA-009): every
    changed value in a cited test is flagged.
  - A changed `const` or `let` whose name an assertion uses counts as a changed expected value. A value that
    reaches an assertion through a function or a later assignment isn't traced, and an added `return` or
    `if` around an assertion isn't seen: the human's full review of the PR covers those.
  - Flags on an assertion carry its hash beside the test ID. S-QA-042 names the test ID alone; with that, one
    sign-off would also cover later removals in the same test.
  - Where test IDs can't be derived (parametrised or repeated names, S-DEV-045), the file is compared as one
    block, and its net assertion count too.
  - Fixtures, mocks and request documents: any change that removes or changes a line of an existing file is
    flagged, whatever the spec says.
  - The defect ticket of an expected failure is `defect: #<number>` in a comment within the 3 lines above it.
  - A cited AC that an accepted `changed` entry affects isn't told apart from a ready one (S-QA-010).
  - Not built: the quarantine, discovered-notes and lane checks (other agents' files, out of scope here and
    so blocked), the test-gen PR that targets a product PR's branch, and the mutation gate (S-QA-036).

CLI:
  qa_diff_check.py --repo DIR --base SHA --head SHA --base-ref NAME --truth DIR --test-map F --code-map F
                   --operators F --comments F --out result.json [--summary summary.md] [--area A] [--layer api]
--truth is a checkout of the base branch, for the status of cited IDs. The --repo checkout needs history back to
the merge base. Exit 0 when passed, 1 when anything is blocked or a flag lacks a sign-off, 2 on a harness
error (fail closed).
"""
import argparse
import hashlib
import os
import re
import sys
from collections import Counter

from code_map import classify, load_code_map, matches
from common import HarnessError, current_version, run_main, write_json
from contract import load_operators
from dev_bundle import load_truth
from dev_diff_check import (blob, changed_files, cite_tokens, file_hunks, first_match, git, hunk_elements, load_comments,
                            merge_base, own_block, removes_assertion, rx, short_hash, signoffs, test_name, text_lines)
from render_comment import esc
from test_map import is_test_file, layer_entry, load_test_map, writable
from validate_output import CITE_TOKEN, cite_live, forbidden

STAFF = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_MAP_SCHEMA = os.path.join(STAFF, "plugins", "staff-engineering", "schemas", "code-map.schema.json")
TEST_MAP_SCHEMA = os.path.join(STAFF, "plugins", "staff-qa", "schemas", "test-map.schema.json")
MARKER = "<!-- staff-qa-diff-check:v1 -->"
FLAG_ID_RE = re.compile(r"\b(?:assertion|cited_value|fixture)\.[0-9a-f]{12}\b")
DEFECT_RE = re.compile(r"\bdefect:\s*#\d+\b")
CONST_RE = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\b")
# Stacks whose expected-failure marker is strict: the test fails when it unexpectedly passes (vitest `.fails`).
STRICT_STACKS = ("typescript",)
CITE_LINES = 3          # a citation, label or defect link sits at most this many lines above its test (S-DEV-016)
MAX_STATEMENT = 400     # lines
GOES_ON = re.compile(r"(?:[=+*&|?:,<]|=>)\s*$")
# Every way vitest and jest declare a test, also the ones the map's test_decl doesn't hold: `.only`,
# `.each` with its table on the next lines, `.fails.each`, a title on the next line.
DECL_RE = re.compile(r"(?<![\w$.])(?:it|test)(?P<mods>(?:\.\w+)*)\s*\(")
SKIP_MODS = {"skip", "todo", "skipIf", "runIf", "only"}      # `.only` skips every other test of the file
# The same as an option or through the test context.
FAILS_OPTION = re.compile(r"\bfails\s*:\s*true\b")
SKIP_OPTION = re.compile(r"\b(?:skip|todo|only)\s*:\s*true\b|(?<![\w$])(?!(?:it|test|describe)\.)\w+\.skip\(")


# ---- reading a test file ----------------------------------------------------------------------

REGEX_BEFORE = re.compile(r"(?:^|[=(,:\[!&|?{};+]|\breturn|=>)\s*$")
REGEX_LITERAL = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\[])+/[a-z]*")


def mask(lines):
    """(code, skeleton), line for line and column for column. `code` has the comments blanked by spaces;
    `skeleton` also has what strings, templates and regular expressions hold, so brackets, declarations
    and assertions are only found in real code."""
    code, skel, state = [], [], None           # state: None, "*" (block comment) or an open quote
    for line in lines:
        if state in ("'", '"'):
            state = None                       # a plain string never crosses a line
        c, k, i = [], [], 0
        while i < len(line):
            two = line[i:i + 2]
            if state == "*":
                step = 2 if two == "*/" else 1
                c.append(" " * step)
                k.append(" " * step)
                state = None if step == 2 else state
            elif state:
                step = 2 if line[i] == "\\" and i + 1 < len(line) else 1
                c.append(line[i:i + step])
                k.append(line[i] if line[i] == state else " " * step)
                state = None if line[i] == state else state
            elif two == "//":
                step = len(line) - i
                c.append(" " * step)
                k.append(" " * step)
            elif two == "/*":
                step, state = 2, "*"
                c.append("  ")
                k.append("  ")
            elif line[i] == "/" and REGEX_BEFORE.search("".join(k)) and (m := REGEX_LITERAL.match(line, i)):
                step = m.end() - i
                c.append(m.group(0))
                k.append(" " * step)
            else:
                step = 1
                state = line[i] if line[i] in "'\"`" else None
                c.append(line[i])
                k.append(line[i])
            i += step
        code.append("".join(c))
        skel.append("".join(k))
    return code, skel


def statement(code, skel, i, col, end):
    """(text, next line) of the statement that starts on line i at column col: whole lines until its
    brackets close and neither line end nor next line carries it on. Whitespace is normalised."""
    parts, depth, j = [], 0, i
    while j < min(end, i + MAX_STATEMENT):
        text = skel[j][col:] if j == i else skel[j]
        depth += sum(text.count(x) for x in "([{") - sum(text.count(x) for x in ")]}")
        parts.append(code[j].strip())
        j += 1
        follows = next((x.strip() for x in skel[j:end] if x.strip()), "")
        if depth <= 0 and not GOES_ON.search(text) and not follows.startswith((".", "?", ":", "&&", "||", "+")):
            break
    return re.sub(r"\s+", " ", " ".join(p for p in parts if p)), j


def statements(code, skel, start, end, patterns):
    out, i = [], start
    while i < end:
        m = first_match(patterns, skel[i])
        if not m:
            i += 1
            continue
        text, i = statement(code, skel, i, m.start(), end)
        out.append(text)
    return out


def constants(code, skel):
    """{name: Counter of its declarations' text}, over the whole file."""
    out, i = {}, 0
    while i < len(skel):
        m = CONST_RE.match(skel[i])
        if not m:
            i += 1
            continue
        text, _ = statement(code, skel, i, 0, len(skel))
        out.setdefault(m.group(1), Counter())[text] += 1
        i += 1                                # a declaration inside this one still counts
    return out


class TestFile:
    """One version of a test file: its tests, their citations, labels, markers and assertion statements."""

    def __init__(self, path, raw, pats):
        self.path, self.raw = path, raw
        self.code, self.skel = mask(raw)
        self.decls = []                        # (line, name or None, is expected failure, is skipped)
        self.skipped_groups = Counter()        # `describe.skip(...)` lines: no test of their own
        for i, line in enumerate(self.skel):
            m = first_match(pats["test_decl"] + pats["expected_failure"] + [DECL_RE], line)
            skip = first_match(pats["skip"], line)
            if m or (skip and "describe" not in skip.group(0)):
                m = m or skip
                d = DECL_RE.search(line)
                mods = set(d.group("mods").split(".")) if d else set()
                name = None if mods & {"each", "for"} else test_name(self.code[i], m)
                self.decls.append((i, name, "fails" in mods or bool(first_match(pats["expected_failure"], line)),
                                   bool(skip or mods & SKIP_MODS)))
            elif skip or re.search(r"\bdescribe\.only\(", line):
                self.skipped_groups[self.code[i].strip()] += 1
        names = [d[1] for d in self.decls]
        self.derivable = None not in names and len(set(names)) == len(names)
        starts = [d[0] for d in self.decls]
        self.tests = {}
        for n, (i, name, xfail, skipped) in enumerate(self.decls):
            end = starts[n + 1] if n + 1 < len(starts) else len(self.code)
            above = raw[max(0, i - CITE_LINES, starts[n - 1] + 1 if n else 0):i + 1]
            self.tests[f"{path}::{name}" if self.derivable else f"{path}#{n}"] = {
                "line": i + 1, "name": name, "xfail": xfail, "skipped": skipped, "decl": self.code[i].strip(),
                "cites": frozenset(t for x in above for t in cite_tokens(x)),
                "labelled": any("characterization" in x for x in above),
                "defect": any(DEFECT_RE.search(x) for x in above),
                "asserts": statements(self.code, self.skel, i, end, pats["assertion"])}
            body = self.skel[i:end]
            own = own_block(body)              # found in the skeleton: a bracket in a string closes nothing
            test = self.tests[f"{path}::{name}" if self.derivable else f"{path}#{n}"]
            test["block"] = [x.rstrip() for x in raw[i:i + len(own)]] if own else None
            test["xfail"] = test["xfail"] or any(FAILS_OPTION.search(x) for x in body)
            test["skipped"] = test["skipped"] or any(SKIP_OPTION.search(x) for x in body)
        self.preamble = statements(self.code, self.skel, 0, starts[0] if starts else len(self.code), pats["assertion"])
        self.cites = Counter(t for line in raw for t in cite_tokens(line))
        self.constants = constants(self.code, self.skel)

    def all_asserts(self):
        return self.preamble + [a for t in self.tests.values() for a in t["asserts"]]


# ---- findings ---------------------------------------------------------------------------------

def flag_id(check, element):
    return check.split(".")[0] + "." + hashlib.sha256(f"{check}\n{element}".encode("utf-8", "surrogatepass")).hexdigest()[:12]


class Findings:
    def __init__(self):
        self.flags, self.blocked = {}, {}

    def flag(self, check, file, element, reason):
        fid = flag_id(check, element)
        self.flags.setdefault(fid, {"id": fid, "check": check, "file": file, "element": element, "reason": reason,
                                    "signed_off_by": None})

    def block(self, check, file, element, reason):
        self.blocked.setdefault((check, file, element), {"check": check, "file": file, "element": element,
                                                         "reason": reason})


# ---- assertions and cited values --------------------------------------------------------------

def split_assertion(text, entry):
    """(subject, matcher or None, expected value or None) of an assertion statement. The matcher is the last
    one of the layer's matcher_strength on it; the value is the last group of its expected_value pattern."""
    found = [(m.start(), name) for name in entry.get("matcher_strength") or []
             for m in re.finditer(rf"\.{re.escape(name)}\s*\(", text)]
    if not found:
        return text, None, None
    at, name = max(found)
    m = rx(entry["expected_value"]).search(text, at) if entry.get("expected_value") else None
    return text[:at], name, m.group(m.re.groups) if m and m.re.groups else None


def compare_assertions(res, file, tid, old, new, cited, entry):
    order = {name: i for i, name in enumerate(entry.get("matcher_strength") or [])}
    gone, came = list((Counter(old) - Counter(new)).elements()), list((Counter(new) - Counter(old)).elements())
    seen = Counter()
    for text in gone:
        seen[text] += 1                        # the second removal of the same text is its own flag
        nth = f"#{seen[text]}" if seen[text] > 1 else ""
        subject, matcher, value = split_assertion(text, entry)
        other = next((c for c in came if split_assertion(c, entry)[0] == subject), None) if matcher else None
        if other is None:
            res.flag("assertion.line_removed", file, f"{tid}|{short_hash(text)}{nth}", "an assertion is removed or its subject changes")
            continue
        came.remove(other)
        _, matcher2, value2 = split_assertion(other, entry)
        element = f"{tid}|{short_hash(text)}>{short_hash(other)}{nth}"
        if order[matcher2] > order[matcher]:
            res.flag("assertion.matcher_weaker", file, element, f"the matcher weakens from {matcher} to {matcher2}")
        if not cited:
            res.flag("assertion.uncited_changed", file, element, "an assertion changes in an uncited test")
        elif value is None or value2 is None:
            res.flag("cited_value.not_isolated", file, element, "an assertion of a cited test changes, and its value can't be isolated")
        elif value != value2:
            res.flag("cited_value.changed", file, element, "the expected value of a cited test changes")


def check_constants(res, file, old, new):
    """A changed constant that an assertion names is a changed expected value."""
    used = " ".join(old.all_asserts())
    for name, texts in old.constants.items():
        gone = texts - new.constants.get(name, Counter())
        if gone and re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", used):
            res.flag("cited_value.not_isolated", file,
                     f"{file}::{name}|{short_hash(str(sorted(new.constants.get(name, Counter()).items())))}",
                     f"`{name}`, which an assertion uses, changes or goes")


# ---- tests ------------------------------------------------------------------------------------

def retired(cid, truth):
    """True when a cited ID is explicitly retired: only then may its test go without a flag (S-QA-040)."""
    if "/AC-" in cid:
        req = truth["reqs"].get(cid.split("/")[0]) or {}
        ac = next((a for a in req.get("acceptance_criteria") or [] if isinstance(a, dict) and a.get("id") == cid), {})
        return "retired" in (req.get("status"), ac.get("status"))
    if cid.startswith("IF-"):
        return version_status(cid, truth) == "retired"
    source = truth["rules"] if cid.startswith("R-") else truth["arch"]
    return (source.get(cid.split("/")[0]) or {}).get("status") == "retired"


def version_status(cid, truth):
    """The status of the version the citation is read as (S-ARCH-062)."""
    iid, _, rest = cid.partition("@")
    return (current_version(truth["arch"], iid, rest.split("#", 1)[0]) or {}).get("status")


def check_removed(res, file, tid, test, truth):
    if any(c.startswith("IF-") and version_status(c, truth) == "deprecated" for c in test["cites"]):
        res.block("deletion.deprecated_version", file, tid, "a test of a deprecated interface version is removed before the version retires")
    elif not test["cites"] or not all(retired(c, truth) for c in test["cites"]):
        res.flag("assertion.test_removed", file, tid, "a test is removed or renamed")


def check_markers(res, file, tid, test, before, stack):
    """Skips and expected failures of a head test; `before` is the same test on the base, or None."""
    if test["skipped"] and not (before and before["skipped"]):
        res.flag("assertion.test_skipped", file, tid, "a test is newly skipped, or made exclusive so that others are skipped")
    if test["xfail"] and not (before and before["xfail"]):
        res.flag("assertion.xfail_added", file, tid, "a test is newly marked as expected to fail")
        if stack not in STRICT_STACKS:
            res.block("xfail.not_strict", file, tid, "the stack has no strict expected-failure marker")
        if not test["cites"]:
            res.block("xfail.uncited", file, tid, "an expected failure sits on a test that cites nothing")
        if not test["defect"]:
            res.block("xfail.no_ticket", file, tid, "an expected failure links no defect ticket (`defect: #<number>` above the test)")
    if before and before["xfail"] and not test["xfail"]:
        res.block("xfail.removed_outside_x", file, tid, "an expected-failure marker is removed; only a CI heal may do that")


def check_conventions(res, file, tid, test):
    if not test["cites"] and not test["labelled"]:
        res.block("conventions.cites_missing", file, tid, f"a new test (line {test['line']}) has no `cites:` or `characterization` comment above it")


def check_test_file(res, file, old_raw, new_raw, hunks, pats, entry, truth):
    old, new = TestFile(file, old_raw, pats), TestFile(file, new_raw, pats)
    stack = entry.get("stack")
    if old.derivable and new.derivable:
        lost = removes_assertion(hunks, pats) or Counter(old.all_asserts()) - Counter(new.all_asserts())
        for tid, t in old.tests.items():
            h = new.tests.get(tid)
            if h is None:
                check_removed(res, file, tid, t, truth)
                continue
            if h["cites"] != t["cites"]:
                res.flag("assertion.test_removed", file, f"{tid}|{','.join(sorted(h['cites']))}", "the test's citations change")
            if t["labelled"] and not h["labelled"] and not h["cites"]:
                check_conventions(res, file, tid, h)
            if t["block"] and t["block"] == h["block"] and not lost:
                continue                       # at most its span was cut, by a test added below it
            compare_assertions(res, file, tid, t["asserts"], h["asserts"], bool(t["cites"]), entry)
        for tid, h in new.tests.items():
            check_markers(res, file, tid, h, old.tests.get(tid), stack)
            if tid not in old.tests:
                check_conventions(res, file, tid, h)
        compare_assertions(res, file, f"{file}::(before the first test)", old.preamble, new.preamble, bool(old.cites), entry)
    else:
        # No test IDs (S-DEV-045): declarations are matched by their text, assertions over the whole file.
        was, now = Counter(t["decl"] for t in old.tests.values()), Counter(t["decl"] for t in new.tests.values())
        left, fresh = was - now, now - was
        for key, t in old.tests.items():
            if left[t["decl"]]:
                left[t["decl"]] -= 1
                if t["xfail"]:
                    res.block("xfail.removed_outside_x", file, t["decl"], "an expected-failure test is removed or changed")
                check_removed(res, file, f"{file}::{t['decl']}", t, truth)
        for key, t in new.tests.items():
            if fresh[t["decl"]]:
                fresh[t["decl"]] -= 1
                check_markers(res, file, f"{file}::{t['decl']}", t, None, stack)
                check_conventions(res, file, f"{file}::{t['decl']}", t)
        before, after = old.all_asserts(), new.all_asserts()
        compare_assertions(res, file, file, before, after, bool(old.cites), entry)
        if len(after) < len(before):
            res.flag("assertion.net_decrease", file, f"{file}#{len(before)}->{len(after)}",
                     f"the file's assertions drop from {len(before)} to {len(after)} (test IDs not derivable)")
    for line in sorted(new.skipped_groups - old.skipped_groups):
        res.flag("assertion.test_skipped", file, f"{file}|{short_hash(line)}", "a group of tests is newly skipped or made exclusive")
    check_constants(res, file, old, new)
    for cid in sorted(new.cites - old.cites):
        if not CITE_TOKEN.match(cid) or not cite_live(cid, truth):
            res.block("conventions.cite_not_ready", file, cid[:80],
                      "the cited ID is not a ready AC, active rule, approved or deprecated version, accepted ADR constraint or accepted QAS")


# ---- fixtures, scope --------------------------------------------------------------------------

def check_support(res, ch, hunks, head_bytes, entry):
    """A fixture, mock or request document: what an existing file loses or changes."""
    path = ch["old"]
    code = ("fixture.mock_value" if matches(path, entry.get("mocks") or []) else
            "fixture.request_field_removed" if matches(path, entry.get("request_docs") or []) else "fixture.fixture_value")
    if ch["new"] is None:
        res.flag(code, path, f"{path}@deleted", "a support file is deleted")
        return
    if hunks is not None:
        hunks = [h for h in hunks if h[0]]
        if not hunks and ch["old"] == ch["new"]:
            return                             # lines are only added
    for element in hunk_elements(ch["new"], ch, hunks, head_bytes):
        res.flag(code, ch["new"], element, "a value in an existing support file changes or goes")


def regular_file(repo, rev, path):
    return git(repo, "ls-tree", rev, "--", path).startswith((b"100644 ", b"100755 "))


def run_check(repo, base, head, test_map, code_map, truth, operators, comments, area="system", layer="api", base_ref="main"):
    """The result {passed, blocked[], flags[]} for one test-generator PR."""
    entry, code_entry = layer_entry(test_map, area, layer), (code_map.get("areas") or {}).get(area)
    if not entry:
        raise HarnessError("test_map_invalid", f"the test map has no {layer} layer for area {area}")
    if not code_entry:
        raise HarnessError("code_map_invalid", f"the code map has no entry for area {area}")
    guards = [g for g in code_entry.get("guard_patterns") or [] if g.get("stack") == entry.get("stack")]
    pats = {k: [rx(p) for g in guards for p in g.get(k) or []] for k in ("test_decl", "assertion", "skip", "expected_failure")}
    if not pats["test_decl"] or not pats["assertion"]:
        raise HarnessError("code_map_invalid", "the layer's stack has no test_decl or assertion pattern")
    res = Findings()
    if base_ref != "main":
        res.block("base.not_allowed", None, base_ref, "a test-generator PR must target main")
    mb = merge_base(repo, base, head)
    for ch in changed_files(repo, mb, head):
        paths = [p for p in dict.fromkeys((ch["old"], ch["new"])) if p]
        outside = [p for p in paths if forbidden(p) or classify(p, code_entry) or not writable(p, entry)]
        for p in outside:
            res.block("path_out_of_scope", p, p, "the path is outside the layer's test-map scope")
        if outside:
            continue
        if ch["new"] and not regular_file(repo, head, ch["new"]):
            res.block("path_out_of_scope", ch["new"], ch["new"], "not a regular file")
            continue
        old_bytes, new_bytes = blob(repo, mb, ch["old"]), blob(repo, head, ch["new"])
        old_lines, new_lines = text_lines(old_bytes), text_lines(new_bytes)
        binary = old_lines is None or new_lines is None
        if any(is_test_file(p, entry) for p in paths):
            if binary:
                res.block("binary_content", ch["new"] or ch["old"], paths[-1], "a test file is binary")
                continue
            if ch["new"] and not is_test_file(ch["new"], entry):      # renamed to a name the runner doesn't match
                new_lines = []
            check_test_file(res, ch["new"] or ch["old"], old_lines, new_lines, file_hunks(repo, mb, head, ch),
                            pats, entry, truth)
        elif ch["old"]:
            check_support(res, ch, None if binary else file_hunks(repo, mb, head, ch), new_bytes, entry)
    signed = signoffs(comments, operators, FLAG_ID_RE)
    flags = sorted(res.flags.values(), key=lambda f: (f["file"] or "", f["check"], f["element"]))
    for f in flags:
        f["signed_off_by"] = signed.get(f["id"])
    blocked = sorted(res.blocked.values(), key=lambda b: (b["file"] or "", b["check"], b["element"]))
    return {"passed": not blocked and all(f["signed_off_by"] for f in flags), "blocked": blocked, "flags": flags}


# ---- output -----------------------------------------------------------------------------------

def description(result):
    """One line for the commit status."""
    unsigned = sum(1 for f in result["flags"] if not f["signed_off_by"])
    if result["blocked"]:
        return f"test diff check: blocked ({len(result['blocked'])}), no sign-off clears it"
    if unsigned:
        return f"test diff check: {unsigned} of {len(result['flags'])} flags need an operator sign-off"
    if not result["flags"]:
        return "test diff check: passed, nothing flagged"
    return f"test diff check: passed ({len(result['flags'])} flags, all signed off)"


def summary(result):
    """Markdown for the check summary and the PR comment. PR-derived text is escaped (S-SEC-002)."""
    out = [MARKER, "### Test diff check (S-QA-040)", "", f"**{esc(description(result))}**", ""]
    if result["blocked"]:
        out += ["#### Blocked", "", "No sign-off clears these; change the PR.", ""]
        out += [f"- {esc(b['file'] or '(PR)')}: {esc(b['element'][:160])}: {esc(b['reason'])} ({esc(b['check'])})"
                for b in result["blocked"]]
        out.append("")
    if result["flags"]:
        out += ["#### Flagged diffs (G3)", "", "| Flag ID | Check | File | Element | Reason | Signed off |",
                "| --- | --- | --- | --- | --- | --- |"]
        for f in result["flags"]:
            who = esc(f["signed_off_by"]) if f["signed_off_by"] else "no"
            out.append(f"| `{f['id']}` | {esc(f['check'])} | {esc(f['file'])} | {esc(f['element'][:160])} | "
                       f"{esc(f['reason'])} | {who} |")
        out += ["", "To sign off a flag after judging it, an operator comments `/signoff <flag ID>` (several IDs per "
                "line are fine). A push that changes a flagged element gives it a new ID, and the old sign-off no "
                "longer counts (S-QA-042).", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="product git checkout with history to the merge base")
    ap.add_argument("--base", required=True, help="PR base SHA")
    ap.add_argument("--head", required=True, help="PR head SHA")
    ap.add_argument("--base-ref", required=True, help="the PR's base branch name")
    ap.add_argument("--truth", required=True, help="checkout of the base branch: requirements, rules, architecture")
    ap.add_argument("--test-map", required=True, help=".staff/tests.yml from the base branch (S-QA-005)")
    ap.add_argument("--test-map-schema", default=TEST_MAP_SCHEMA)
    ap.add_argument("--code-map", required=True, help=".staff/code.yml from the base branch (S-DEV-004)")
    ap.add_argument("--code-map-schema", default=CODE_MAP_SCHEMA)
    ap.add_argument("--operators", required=True, help="staff governance/operators.yml")
    ap.add_argument("--comments", required=True, help="the PR's issue comments, GitHub API JSON")
    ap.add_argument("--area", default="system")
    ap.add_argument("--layer", default="api", choices=["api"])
    ap.add_argument("--out", required=True, help="result JSON")
    ap.add_argument("--summary", help="Markdown summary file (check summary and PR comment)")
    args = ap.parse_args()
    result = run_check(os.path.abspath(args.repo), args.base, args.head, load_test_map(args.test_map, args.test_map_schema),
                       load_code_map(args.code_map, args.code_map_schema), load_truth(args.truth),
                       load_operators(args.operators), load_comments(args.comments), area=args.area, layer=args.layer,
                       base_ref=args.base_ref)
    write_json(args.out, result)
    if args.summary:
        with open(args.summary, "w", encoding="utf-8") as fh:
            fh.write(summary(result))
    print(description(result))
    if not result["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    run_main(main)
