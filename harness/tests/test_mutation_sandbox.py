"""The mutation gate's containers (S-QA-060, Isolation). The unit tests need no Docker. InDocker starts real containers
with a stand-in for the mutation tool, which reports what code in a container can reach."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mutation
import mutation_sandbox as S
from model_container import PINNED, docker
from test_model_container import docker_ready, node_image

KEY = ("a.ts", 1, 2, 1, 5, "BooleanLiteral", "false")
MUTANT = {"mutatorName": "BooleanLiteral", "replacement": "false", "status": "Killed", "location": {"start": {"line": 1, "column": 2}, "end": {"line": 1, "column": 5}}}


def report(*mutants):
    return {"files": {"a.ts": {"mutants": list(mutants)}}}


class Data(unittest.TestCase):
    """What a container wrote is read as data."""
    def test_only_the_chosen_mutants_count(self):
        other = {**MUTANT, "replacement": "true"}
        self.assertEqual(S.statuses_of(report(MUTANT, other), {KEY}), {KEY: "Killed"})
        self.assertEqual(S.statuses_of(report({**MUTANT, "status": "Pending"}), {KEY}), {})
        self.assertEqual(S.statuses_of(report({**MUTANT, "status": ["Killed"]}), {KEY}), {})

    def test_a_report_of_another_shape(self):
        for bad in (None, [], "x", {"files": [1]}, {"files": {"a.ts": []}}, report({"status": "Killed"}), report({**MUTANT, "location": 1}),
                    report({**MUTANT, "replacement": []})):
            with self.subTest(bad=bad):
                self.assertIsNone(S.statuses_of(bad, {KEY}))

    def test_a_file_passes_when_all_its_tests_do(self):
        def file(name, status, *tests):
            return {"name": f"/work/{name}", "status": status, "assertionResults": [{"status": t} for t in tests]}
        got = S.tests_of({"testResults": [file("a", "passed", "passed", "passed"), file("b", "passed", "passed", "skipped"), file("c", "failed", "passed"),
                                          file("d", "passed"), file("e", "failed", "failed"), file("e", "passed", "passed")]})
        self.assertEqual(got, {"a": True, "b": False, "c": False, "d": False, "e": False})
        for bad in (None, [], {}, {"testResults": [1]}, {"testResults": [{"name": 3, "status": "passed", "assertionResults": []}]}):
            self.assertIsNone(S.tests_of(bad))

    def test_text_that_is_no_json(self):
        for data in (None, b"", b"{", b"\xff", b"[" * 200_000):
            self.assertIsNone(S.parsed(data))

    def test_the_database_image_is_pinned(self):
        self.assertTrue(PINNED.fullmatch(S.POSTGRES_IMAGE))

    def test_the_base_files_leave_the_checkout_alone(self):
        with tempfile.TemporaryDirectory() as d:
            repo, out = os.path.join(d, "repo"), os.path.join(d, "base")
            os.mkdir(repo)

            def git(*args):
                return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                                      capture_output=True, text=True).stdout
            git("init", "-q")
            for text in ("old", "new"):
                with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8") as fh:
                    fh.write(text)
                git("add", "-A")
                git("commit", "-q", "-m", text)
            S.base_files(repo, "HEAD~1", out)
            with open(os.path.join(out, "a.txt"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "old")
            self.assertEqual(git("status", "--porcelain"), "")


# Stands in for mutation/measure.mjs: it writes what it can reach as the replacement of a mutant.
PROBE = r"""
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync, symlinkSync, writeFileSync } from "node:fs";
import net from "node:net";
import os from "node:os";
const job = JSON.parse(readFileSync("/out/job.json", "utf8"));
if (job.include[0] === "hang") await new Promise(() => setInterval(() => {}, 1000));
const open = (host, port) => new Promise((done) => {
  const s = net.connect({ host, port, timeout: 2000 }, () => { s.destroy(); done(true); });
  s.on("error", () => done(false)); s.on("timeout", () => { s.destroy(); done(false); });
});
const marker = "/work/left-behind";
const seen = {
  uid: process.getuid(), database: await open("127.0.0.1", 5432), internet: await open("1.1.1.1", 443), registry: await open("registry.npmjs.org", 443),
  nets: Object.keys(os.networkInterfaces()), socket: existsSync("/var/run/docker.sock"),
  secret: Object.keys(process.env).filter((k) => /TOKEN|SECRET|PROXY/i.test(k) && process.env[k]), left: existsSync(marker), tests: readdirSync("/work/tests").sort(),
  out: readdirSync("/out").sort(), built: readFileSync("/work/built", "utf8"), ps: (() => {
    try { return execFileSync("/tool/ps", ["-o", "pid", "--no-headers", "--ppid", "1"], { encoding: "utf8" }).trim().length > 0; } catch { return false; }
  })(),
};
writeFileSync(marker, "x");
if (job.include[0] === "link") symlinkSync("/etc/passwd", "/out/tests.json");
else writeFileSync("/out/tests.json", JSON.stringify({ testResults: [{ name: "/work/tests/a.test.js", status: "passed", assertionResults: [{ status: "passed" }] }] }));
const at = { start: { line: 1, column: 1 }, end: { line: 1, column: 2 } };
writeFileSync("/out/mutation.json", JSON.stringify({ files: { "a.ts": { mutants: [{ mutatorName: "Probe", replacement: "", status: JSON.stringify(seen), location: at }] } } }));
"""
CHOSEN = ("a.ts", 1, 1, 1, 2, "Probe", "")


@unittest.skipUnless(docker_ready(), "needs Docker 28 or later")
class InDocker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        base, tool = os.path.join(cls.dir, "base"), os.path.join(cls.dir, "tool")
        os.makedirs(os.path.join(base, "tests"))
        os.mkdir(tool)
        shutil.copy(os.path.join(mutation.TOOL, "ps"), tool)
        lock = {"name": "t", "lockfileVersion": 3, "requires": True, "packages": {"": {"name": "t"}}}
        for path, text in ((f"{base}/tests/a.test.js", "old"), (f"{base}/tests/gone.test.js", "old"), (f"{tool}/measure.mjs", PROBE), (f"{tool}/.npmrc", ""),
                           (f"{tool}/package.json", '{"name": "t", "private": true}'), (f"{tool}/package-lock.json", json.dumps(lock))):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        cls.base, cls.tool = base, tool
        cls.box = S.Sandbox(node_image(), "registry.npmjs.org", {"setup": ["true"], "build": ["echo yes > built"]}, os.path.join(cls.dir, "log"), tool)
        cls.addClassCleanup(cls.box.close)
        assert cls.box.build(base)

    def left(self):
        return [docker(*kind, "--filter", f"name={self.box.tag}", "--quiet") for kind in (("ps", "--all"), ("network", "ls"))]

    def test_each_side_is_fresh_and_reaches_its_database_only(self):
        for side, kw, tests in (("existing", {}, ["a.test.js", "gone.test.js"]),
                                ("new", {"add": {"tests/b.test.js": b"new"}, "drop": ["tests/gone.test.js"]}, ["a.test.js", "b.test.js"])):
            with self.subTest(side=side):
                files, mutants = self.box.run(side, ["a.ts:1:0-1:1"], {CHOSEN}, ["tests/a.test.js"], 120, **kw)
                self.assertEqual(files, {"tests/a.test.js": True})
                self.assertEqual(json.loads(mutants[CHOSEN]), {
                    "uid": 10001, "database": True, "internet": False, "registry": False, "nets": ["lo"], "socket": False, "secret": [],
                    "left": False, "tests": tests, "out": ["job.json", "stryker.json"], "built": "yes\n", "ps": True})
        self.assertEqual(self.left(), ["", ""])

    def test_a_run_past_its_time_is_stopped(self):
        self.assertEqual(self.box.run("new", [], {CHOSEN}, ["hang"], 8), (None, None))
        self.assertEqual(self.left(), ["", ""])

    def test_a_link_is_not_followed(self):
        files, mutants = self.box.run("new", [], {CHOSEN}, ["link"], 120)
        self.assertIsNone(files)
        self.assertEqual(len(mutants), 1)

    def test_a_build_that_fails(self):
        box = S.Sandbox(node_image(), "registry.npmjs.org", {"setup": ["true"], "build": ["exit 3"]}, os.path.join(self.dir, "log2"), self.tool)
        self.addCleanup(box.close)
        self.assertFalse(box.build(self.base))


if __name__ == "__main__":
    unittest.main()
