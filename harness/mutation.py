"""Code mutation for the QA eval's kill rate (S-QA-036, S-QA-049; docs/decisions.md 2026-12-15).

StrykerJS, pinned in harness/mutation/ (package.json and package-lock.json, installed with `npm ci`), mutates the
lines a task's seed patch changes, with a margin, in the corrected version. Two runs per scored cell:

  strong  The API layer's existing tests (.staff/tests.yml paths) plus the task's hidden reference test, without
          the agent's files. A mutant counts only if this strong set kills it (the strong-set rule): a mutant it
          doesn't kill is left out as equivalent or beyond the suite. At most MAX_COUNTED counted mutants, chosen
          by a hash of each mutant's key, so the choice is the same in every run of the task.
  agent   The agent's test files that pass on the corrected version, on the same line ranges, so Stryker makes
          the same mutants (same source, same patterns); only the counted ones are scored.

kill_rate = counted mutants the agent's tests kill (Killed or Timeout) / counted mutants. "Static" mutants are
kept: the API tests build the backend in a setup hook, so Stryker ties most route code to no single test and
flags it static, and those are the mutants that matter here. Mutants that didn't run (Ignored, CompileError,
RuntimeError, Pending) are left out.

Stryker's vitest runner loads vitest from the tree under test: run() links the tool's node_modules/vitest to the
tree's. discover() lists the mutants without running any test, for the mutation report (S-QA-060). Nothing here
prints product, task or test content: only counts.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading

MAX_COUNTED = 50              # S-QA-036 cap per run (starting value)
RUN_TIMEOUT = 20 * 60         # seconds per Stryker run (S-QA-036 cap, starting value)
CONTEXT = 10                  # lines of margin around each changed hunk
# Stryker counts a mutant that reaches this limit as caught (S-QA-049). With 10 s, a slow machine turned missed mutants into
# caught ones (measured 2026-12-17), so the limit is only for mutants that never end. The gate has the same value (mutation_sandbox.py).
TEST_TIMEOUT_MS = 180_000
CONCURRENCY = 4
KILLED = ("Killed", "Timeout")
NOT_RUN = ("Ignored", "CompileError", "RuntimeError", "Pending")
SOURCE_RE = re.compile(r"\.(ts|tsx|js|jsx|mts|cts|mjs|cjs)$")
TEST_RE = re.compile(r"(^|/)(tests?|__tests__)/|\.(test|spec)\.[a-z]+$")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")
DIFF_FILE_RE = re.compile(r"^--- (?:a/)?(\S+)")
TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mutation")
STRYKER = os.path.join("node_modules", "@stryker-mutator", "core", "bin", "stryker.js")
CONFIG_NAME = "staff-mutation.vitest.config.ts"
DISCOVER_TIMEOUT = 120        # seconds to list the mutants; no test runs


def seed_ranges(patch, context=CONTEXT):
    """{path: [(first, last), ...]}: the corrected-version lines each hunk of a unified diff replaces, widened by
    `context` lines and merged. Only product source files: no tests, no new files (they have no corrected lines)."""
    ranges, path = {}, None
    for line in patch.splitlines():
        m = DIFF_FILE_RE.match(line)
        if m:
            path = None if m.group(1) == "/dev/null" else m.group(1)
            continue
        h = HUNK_RE.match(line)
        if h and path and SOURCE_RE.search(path) and not TEST_RE.search(path):
            start, count = int(h.group(1)), int(h.group(2) if h.group(2) is not None else 1)
            last = start + max(count, 1) - 1
            ranges.setdefault(path, []).append((max(1, start - context), last + context))
    merged = {}
    for path, spans in ranges.items():
        out = []
        for a, b in sorted(spans):
            if out and a <= out[-1][1] + 1:
                out[-1] = (out[-1][0], max(out[-1][1], b))
            else:
                out.append((a, b))
        merged[path] = out
    return merged


def key(path, m):
    loc = m["location"]
    return (path, loc["start"]["line"], loc["start"]["column"], loc["end"]["line"], loc["end"]["column"],
            m["mutatorName"], m.get("replacement", ""))


def mutants(report):
    """{key: status} from a Stryker JSON report (mutation-testing-report-schema); mutants that didn't run are
    left out."""
    out = {}
    for path, f in (report.get("files") or {}).items():
        for m in f.get("mutants") or ():
            if m.get("status") not in NOT_RUN:
                out[key(path, m)] = m.get("status")
    return out


def counted(strong, cap=MAX_COUNTED):
    """The counted mutants: those the strong set killed, at most `cap`, chosen by a hash of the key."""
    killed = [k for k, s in strong.items() if s in KILLED]
    return sorted(killed, key=lambda k: hashlib.sha256(json.dumps(k).encode()).hexdigest())[:cap]


def patterns_for_ranges(ranges):
    return [f"{p}:{a}-{b}" for p, spans in sorted(ranges.items()) for a, b in spans]


def patterns_for_mutants(keys):
    """One pattern per mutant, to the column, so few others are made: only those inside a chosen one. Stryker's pattern
    columns count from 0, its report's from 1."""
    return list(dict.fromkeys(f"{p}:{a}:{b - 1}-{c}:{d - 1}" for p, a, b, c, d, *_ in sorted(keys)))


def vitest_config(include, exclude=()):
    return ('import { defineConfig } from "vitest/config";\n'
            "// Written by the staff harness for a mutation run; not part of the product.\n"
            "export default defineConfig({\n"
            '  esbuild: { jsx: "automatic" },\n'
            "  test: {\n"
            '    environment: "node",\n'
            f"    include: {json.dumps(sorted(include))},\n"
            f"    exclude: {json.dumps(['**/node_modules/**', *sorted(exclude)])},\n"
            "  },\n"
            "});\n")


def stryker_config(mutate, report, timeout_ms=TEST_TIMEOUT_MS):
    return {
        "testRunner": "vitest",
        "plugins": ["@stryker-mutator/vitest-runner"],
        "vitest": {"configFile": CONFIG_NAME},
        "mutate": list(mutate),
        "coverageAnalysis": "perTest",
        "reporters": ["json"],
        "jsonReporter": {"fileName": report},
        "concurrency": CONCURRENCY,
        "timeoutMS": timeout_ms,
        "tempDirName": ".staff-stryker-tmp",
        "cleanTempDir": "always",
        "disableTypeChecks": True,
        "warnings": False,
    }


def link_vitest(tree, tool):
    vitest_link = os.path.join(tool, "node_modules", "vitest")
    if os.path.lexists(vitest_link):
        os.remove(vitest_link)
    os.symlink(os.path.join(os.path.abspath(tree), "node_modules", "vitest"), vitest_link)


def run(tree, mutate, include, exclude, work, name, log, env, tool=TOOL, timeout=RUN_TIMEOUT):
    """One Stryker run in `tree`. Returns {key: status}, or None when it didn't finish (the dry run failed, it
    timed out, or it wrote no report)."""
    if not mutate or not include:
        return {}
    link_vitest(tree, tool)
    report = os.path.join(os.path.abspath(work), f"mutation-{name}.json")
    conf = os.path.join(os.path.abspath(work), f"stryker-{name}.json")
    with open(os.path.join(tree, CONFIG_NAME), "w", encoding="utf-8") as fh:
        fh.write(vitest_config(include, exclude))
    with open(conf, "w", encoding="utf-8") as fh:
        json.dump(stryker_config(mutate, report), fh, indent=2)
    if os.path.exists(report):
        os.remove(report)
    stryker = os.path.join(tool, STRYKER)
    try:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"\n$ stryker run ({name})\n")
            fh.flush()
            subprocess.run(["node", stryker, "run", conf], cwd=tree, env=env, stdout=fh, stderr=subprocess.STDOUT,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    finally:
        os.remove(os.path.join(tree, CONFIG_NAME))
        shutil.rmtree(os.path.join(tree, ".staff-stryker-tmp"), ignore_errors=True)
    try:
        with open(report, encoding="utf-8") as fh:
            return mutants(json.load(fh))
    except (OSError, ValueError):
        return None


def discover(tree, mutate, work, log, env, tool=TOOL, timeout=DISCOVER_TIMEOUT):
    """The keys of every mutant Stryker would make in the `mutate` patterns, with no test run: its server's `discover`
    request, over stdin and stdout. None when it fails or times out."""
    if not mutate:
        return []
    link_vitest(tree, tool)
    conf = os.path.join(os.path.abspath(work), "stryker-discover.json")
    with open(conf, "w", encoding="utf-8") as fh:
        json.dump(stryker_config(mutate, os.path.join(os.path.abspath(work), "mutation-discover.json")), fh, indent=2)
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("\n$ stryker serve stdio (discover)\n")
        fh.flush()
        try:
            return ask_server(["node", os.path.join(tool, STRYKER), "serve", "stdio"], conf, fh, timeout, cwd=tree, env=env)
        finally:
            shutil.rmtree(os.path.join(tree, ".staff-stryker-tmp"), ignore_errors=True)


def ask_server(argv, conf, log, timeout, **popen):
    """The mutants that a Stryker server, started with `argv`, finds with the config at `conf`. None when it fails."""
    server = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, **popen)
    timer = threading.Timer(max(timeout, 0), server.kill)
    timer.start()
    try:
        for n, (method, params) in enumerate((("configure", {"configFilePath": conf}), ("discover", {})), 1):
            message = json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}).encode()
            server.stdin.write(b"Content-Length: %d\r\n\r\n%s" % (len(message), message))
            server.stdin.flush()
            answer = _answer(server.stdout, n)
            if "result" not in answer:
                return None
    except (OSError, ValueError):
        return None
    finally:
        timer.cancel()
        server.kill()
        server.communicate()
    return [key(path, m) for path, f in answer["result"]["files"].items() for m in f["mutants"] if m.get("status") not in NOT_RUN]


def _answer(stream, n):
    """The server's answer to request `n`; its notifications are skipped. ValueError when the stream ends."""
    while True:
        size = None
        while (line := stream.readline()) not in (b"\r\n", b""):
            if line.lower().startswith(b"content-length:"):
                size = int(line.split(b":", 1)[1])
        if size is None:
            raise ValueError("no answer")
        message = json.loads(stream.read(size))
        if message.get("id") == n and "method" not in message:
            return message


def kill_rate(strong, agent):
    """([killed, counted], diagnostics) from the two runs' {key: status}."""
    chosen = counted(strong)
    killed = sum(1 for k in chosen if (agent or {}).get(k) in KILLED)
    diag = {"mutants_generated": len(strong), "mutants_strong_killed": sum(1 for s in strong.values() if s in KILLED),
            "mutants_counted": len(chosen), "mutants_not_rerun": sum(1 for k in chosen if k not in (agent or {}))}
    return [killed, len(chosen)], diag
