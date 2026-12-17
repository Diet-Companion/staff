import json
import os
import shutil
import tempfile
import unittest

import helpers  # noqa: F401 (puts harness/ on the path)
import mutation as M
from mutation_sandbox import MUTANT_TIMEOUT_MS

PATCH = """diff --git a/backend/src/a.ts b/backend/src/a.ts
--- a/backend/src/a.ts
+++ b/backend/src/a.ts
@@ -30,3 +30,3 @@ export function f() {
-  return 1;
+  return 2;
@@ -45 +45 @@
-x
+y
diff --git a/backend/src/a.test.ts b/backend/src/a.test.ts
--- a/backend/src/a.test.ts
+++ b/backend/src/a.test.ts
@@ -1,2 +1,2 @@
-a
+b
diff --git a/backend/src/new.ts b/backend/src/new.ts
--- /dev/null
+++ b/backend/src/new.ts
@@ -0,0 +1,2 @@
+n
diff --git a/docs/x.md b/docs/x.md
--- a/docs/x.md
+++ b/docs/x.md
@@ -3,1 +3,1 @@
-a
+b
"""


def mutant(line, col, status, mutator="EqualityOperator", static=False):
    return {"id": f"{line}-{col}", "mutatorName": mutator, "replacement": "!==", "status": status, "static": static,
            "location": {"start": {"line": line, "column": col}, "end": {"line": line, "column": col + 5}}}


class MutationTest(unittest.TestCase):
    def test_seed_ranges(self):
        # Source files only; the two hunks of a.ts merge once widened by 10 lines; new files and tests left out.
        self.assertEqual(M.seed_ranges(PATCH), {"backend/src/a.ts": [(20, 55)]})
        self.assertEqual(M.seed_ranges(PATCH, context=2), {"backend/src/a.ts": [(28, 34), (43, 47)]})
        self.assertEqual(M.patterns_for_ranges({"b.ts": [(1, 3)], "a.ts": [(5, 9), (20, 30)]}),
                         ["a.ts:5-9", "a.ts:20-30", "b.ts:1-3"])

    def test_patterns_for_mutants(self):
        # Our keys count columns from 1, like Stryker's report; its patterns count them from 0.
        keys = [("b.ts", 3, 1, 4, 9, "X", "y"), ("a.ts", 7, 5, 7, 8, "X", "y"), ("a.ts", 7, 5, 7, 8, "X", "z")]
        self.assertEqual(M.patterns_for_mutants(keys), ["a.ts:7:4-7:7", "b.ts:3:0-4:8"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_discover_lists_mutants_over_the_servers_protocol(self):
        server = """
const answer = (m) => { const b = JSON.stringify({ jsonrpc: "2.0", ...m }); process.stdout.write(`Content-Length: ${Buffer.byteLength(b)}\\r\\n\\r\\n${b}`); };
let buffer = "";
process.stdin.on("data", (d) => {
  buffer += d;
  for (let m; (m = buffer.match(/^Content-Length: (\\d+)\\r\\n\\r\\n/)) && buffer.length >= m[0].length + Number(m[1]); ) {
    const q = JSON.parse(buffer.slice(m[0].length, m[0].length + Number(m[1])));
    buffer = buffer.slice(m[0].length + Number(m[1]));
    if (q.method === "configure") { answer({ method: "log", params: {} }); answer({ id: q.id, result: { version: "é" } }); }
    else ANSWER;
  }
});
"""
        files = {"files": {"a.ts": {"mutants": [mutant(1, 1, None), mutant(2, 1, "Ignored")]}}}
        answers = {"answer({ id: q.id, result: %s })" % json.dumps(files): [("a.ts", 1, 1, 1, 6, "EqualityOperator", "!==")],
                   "answer({ id: q.id, error: { code: 1 } })": None, "process.exit(1)": None, "undefined": None}
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, os.path.dirname(M.STRYKER)))
            for code, want in answers.items():
                with open(os.path.join(d, M.STRYKER), "w", encoding="utf-8") as fh:
                    fh.write(server.replace("ANSWER", code))
                got = M.discover(d, ["a.ts:1-9"], d, os.path.join(d, "log"), dict(os.environ), tool=d, timeout=2)
                self.assertEqual(got, want, code)
            self.assertEqual(M.discover(d, [], d, os.path.join(d, "log"), {}, tool=d), [])

    def test_mutants_keep_static_and_drop_unrun(self):
        report = {"files": {"a.ts": {"mutants": [mutant(1, 1, "Killed", static=True), mutant(2, 1, "Survived"),
                                                 mutant(3, 1, "CompileError"), mutant(4, 1, "Ignored"),
                                                 mutant(5, 1, "NoCoverage")]}}}
        got = M.mutants(report)
        self.assertEqual(sorted(s for s in got.values()), ["Killed", "NoCoverage", "Survived"])

    def test_counted_is_capped_and_stable(self):
        strong = {("a.ts", i, 1, i, 6, "X", "y"): ("Killed" if i % 3 else "Survived") for i in range(1, 121)}
        strong[("a.ts", 999, 1, 999, 6, "X", "y")] = "Timeout"
        chosen = M.counted(strong)
        self.assertEqual(len(chosen), M.MAX_COUNTED)
        self.assertTrue(all(strong[k] in M.KILLED for k in chosen))
        self.assertEqual(chosen, M.counted(dict(reversed(list(strong.items())))))   # order of the report doesn't matter
        self.assertEqual(len(M.counted({k: v for k, v in list(strong.items())[:6]})), 4)

    def test_kill_rate(self):
        k = [("a.ts", i, 1, i, 6, "X", "y") for i in range(4)]
        strong = {k[0]: "Killed", k[1]: "Timeout", k[2]: "Survived", k[3]: "NoCoverage"}
        rate, diag = M.kill_rate(strong, {k[0]: "Survived", k[1]: "Killed", k[2]: "Killed"})
        self.assertEqual(rate, [1, 2])
        self.assertEqual(diag, {"mutants_generated": 4, "mutants_strong_killed": 2, "mutants_counted": 2,
                                "mutants_not_rerun": 0})
        self.assertEqual(M.kill_rate(strong, {})[0], [0, 2])
        self.assertEqual(M.kill_rate({}, {})[0], [0, 0])

    def test_configs(self):
        conf = M.stryker_config(["a.ts:1-9"], "/w/r.json")
        self.assertEqual((conf["testRunner"], conf["mutate"], conf["vitest"]["configFile"], conf["coverageAnalysis"]),
                         ("vitest", ["a.ts:1-9"], M.CONFIG_NAME, "perTest"))
        self.assertNotIn("ignoreStatic", conf)
        self.assertEqual((conf["timeoutMS"], M.stryker_config([], "r", 5)["timeoutMS"]), (180_000, 5))
        self.assertEqual(M.TEST_TIMEOUT_MS, MUTANT_TIMEOUT_MS)     # the eval and the gate count a catch the same way
        text = M.vitest_config(["tests/api/b.api.test.ts", "tests/api/a.api.test.ts"], ["tests/api/x.ts"])
        self.assertIn('include: ["tests/api/a.api.test.ts", "tests/api/b.api.test.ts"]', text)
        self.assertIn('exclude: ["**/node_modules/**", "tests/api/x.ts"]', text)

    def test_nothing_to_mutate_runs_nothing(self):
        self.assertEqual(M.run("/nonexistent", [], ["t"], [], "/tmp", "x", "/dev/null", {}), {})
        self.assertEqual(M.run("/nonexistent", ["a.ts:1-2"], [], [], "/tmp", "x", "/dev/null", {}), {})


if __name__ == "__main__":
    unittest.main()
