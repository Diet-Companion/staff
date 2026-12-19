"""The database-test check (S-DEV-014, S-DEV-018; `docs/decisions.md`, 2026-12-19). No model, and no product code runs.

A change that adds or changes SQL needs a database test in the same change:
  - SQL: an added line, in a path the area calls `source` and no test path (`unit_tests`, `database_tests`), that
    matches one of the area's `database_code` guard patterns;
  - a database test: an added or changed path that matches the area's `database_tests` globs.
An area with no `database_code` pattern or no `database_tests` globs is never checked, so a code map without them
changes nothing.

Two callers, one rule:
  - work_sandbox.py `apply` records the result in applied.json, and `test --send-back` fails the first draft of a
    build on it, so the fix-up round adds the test (S-DEV-042);
  - dev_diff_check.py flags it on the PR, for the operator's sign-off (S-DEV-018).
"""
import functools
import re

from code_map import classify, matches
from common import HarnessError

MAX_LISTED = 20


@functools.lru_cache(maxsize=None)
def _rx(pattern):
    try:
        return re.compile(pattern)
    except re.error:
        raise HarnessError("code_map_invalid", "a database_code pattern is not a valid regular expression") from None


def rules(entries):
    """(SQL patterns, database-test globs) over the given code-map area entries."""
    patterns, globs = [], []
    for entry in entries:
        globs += [g for g in entry.get("database_tests") or [] if g not in globs]
        for g in entry.get("guard_patterns") or []:
            patterns += [_rx(p) for p in g.get("database_code") or [] if _rx(p) not in patterns]
    return patterns, globs


def is_test(path, entries, globs):
    return matches(path, globs) or any("unit_tests" in classify(path, e) for e in entries)


def gap(changes, entries):
    """changes: [(path, added lines, deleted)], one per changed path. The result:
    {"checked", "sql_files", "test_files", "missing"}: `missing` is true when SQL changes with no database test."""
    patterns, globs = rules(entries)
    if not patterns or not globs:
        return {"checked": False, "sql_files": [], "test_files": [], "missing": False}
    sql, tests = [], []
    for path, added, deleted in changes:
        if matches(path, globs):
            if not deleted and path not in tests:
                tests.append(path)
            continue
        if is_test(path, entries, globs) or not any("source" in classify(path, e) for e in entries):
            continue
        if any(p.search(line) for line in added for p in patterns) and path not in sql:
            sql.append(path)
    sql, tests = sorted(sql), sorted(tests)
    return {"checked": True, "sql_files": sql[:MAX_LISTED], "test_files": tests[:MAX_LISTED],
            "missing": bool(sql) and not tests}


def sql_lines(added, entries):
    """The added lines that match a SQL pattern, for a flag's element."""
    patterns, _ = rules(entries)
    return [line for line in added if any(p.search(line) for p in patterns)]


def staged_changes(git, repo):
    """[(path, added lines, deleted)] from a repo's staged diff. `git(repo, *args)` returns stdout."""
    deleted = set(git(repo, "diff", "--cached", "--name-only", "--diff-filter=D").splitlines())
    out, path, added, header = [], None, [], False
    for line in git(repo, "diff", "--cached", "--no-color", "--no-ext-diff", "-U0", "--no-renames").splitlines():
        if line.startswith("diff --git "):
            if path is not None:
                out.append((path, added, path in deleted))
            path, added, header = None, [], True
        elif header and line.startswith("@@"):
            header = False
        elif header and line.startswith("+++ "):
            target = line[4:]
            path = target[2:] if target.startswith("b/") else path
        elif header and line.startswith("--- "):
            source = line[4:]
            path = source[2:] if source.startswith("a/") else path
        elif not header and line.startswith("+") and path is not None:
            added.append(line[1:])
    if path is not None:
        out.append((path, added, path in deleted))
    return out
