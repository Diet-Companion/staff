"""The Developer's fixed commands (S-DEV-052, S-DEVOPS-069): what may be named, the limits, and, where Docker can run, what
a command can and can't do."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import command_runner as C
from common import HarnessError
from test_model_container import docker_ready, node_image

PROBE = r"""
const fs=require("fs"),os=require("os"),net=require("net"),dns=require("dns");
const can=f=>{try{f();return true}catch(e){return false}};
const direct=(host,port)=>new Promise(r=>{const s=net.connect({host,port,timeout:2000},()=>r(true));s.on("timeout",()=>r(false));s.on("error",()=>r(false))});
(async()=>{console.log(JSON.stringify({uid:process.getuid(),nets:Object.keys(os.networkInterfaces()).filter(n=>n!=="lo"),
 out:await direct("1.1.1.1",443),host:await direct("172.17.0.1",22),socket:fs.existsSync("/var/run/docker.sock"),
 secret:Object.keys(process.env).filter(k=>/TOKEN|SECRET|KEY/.test(k)),proxy:process.env.HTTPS_PROXY||"",etc:can(()=>fs.writeFileSync("/etc/x","x")),
 left:fs.existsSync("left.txt"),gone:fs.existsSync("gone.txt"),dep:fs.readFileSync("node_modules/dep/index.js","utf8"),git:fs.existsSync(".git")}));
fs.writeFileSync("left.txt","x");fs.writeFileSync("a.test.js","changed")})();
"""


def entry(**commands):
    return {"unit_tests": ["**/*.test.js"], "work_commands": {
        "image": node_image(), "mirror": "registry.npmjs.org",
        "install": ["node", "-e", "const f=require('fs');f.mkdirSync('node_modules/dep',{recursive:true});f.writeFileSync('node_modules/dep/index.js','dep')"],
        **commands}}


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for path in ("a.test.js", "src/b.test.js", "src/b.js", "-x.test.js", ".git/c.test.js"):
            os.makedirs(os.path.dirname(os.path.join(self.dir, path)), exist_ok=True)
            with open(os.path.join(self.dir, path), "w", encoding="utf-8") as fh:
                fh.write("one\n")


class Naming(Files):
    def test_only_a_test_file_of_the_workspace(self):
        os.symlink("a.test.js", os.path.join(self.dir, "link.test.js"))
        os.symlink("src", os.path.join(self.dir, "other"))
        os.mkdir(os.path.join(self.dir, "dir.test.js"))
        ok = lambda p: C.is_test_file(self.dir, p, ["**/*.test.js"])
        self.assertTrue(ok("a.test.js") and ok("src/b.test.js"))
        for path in ("src/b.js", "-x.test.js", "./a.test.js", "src/../a.test.js", "src//b.test.js", "/etc/passwd", "a.test.js ", "a.test.js\n",
                     "link.test.js", "other/b.test.js", "dir.test.js", ".git/c.test.js", "none.test.js", "", None, ["a.test.js"]):
            with self.subTest(path=path):
                self.assertFalse(ok(path))

    def test_the_file_slot(self):
        C.check_config({"one_test_file": ["t", "{file}"], "build": ["b"]})
        for bad in ({"one_test_file": ["t"]}, {"one_test_file": ["t", "--only={file}"]}, {"one_test_file": ["{file}", "{file}"]}, {"build": ["b", "{file}"]}):
            with self.subTest(bad=bad), self.assertRaises(HarnessError):
                C.check_config(bad)

    def test_the_copy_leaves_out_git_and_dependencies(self):
        os.makedirs(os.path.join(self.dir, "src/node_modules/x"))
        with open(os.path.join(self.dir, "src/node_modules/x/i.js"), "w", encoding="utf-8") as fh:
            fh.write("x")
        import io
        import tarfile
        with tarfile.open(fileobj=io.BytesIO(C.archive(self.dir))) as tar:
            self.assertEqual(tar.getnames(), ["-x.test.js", "a.test.js", "src/b.js", "src/b.test.js"])

    def test_output(self):
        self.assertEqual(C.clean(b"\x1b[31mred\x1b[0m\r\n", b"", False), "red\n")
        self.assertEqual(C.clean(b"a\x1b]0;title\x07b\x00", b"", False), "ab")
        text = C.clean(b"h" * 50000, b"t" * 50000, True)
        self.assertEqual((text.count("h"), text.count("t") - 3), (C.HEAD, C.TAIL))      # three in the mark's words
        self.assertIn("[... output cut ...]", text)


class Limits(Files):
    def setUp(self):
        super().setUp()
        self.runner = C.Runner(self.dir, entry(build=["b"], one_test_file=["t", "{file}"]))
        self.runner.installed = True
        patches = mock.patch.object(C, "docker"), mock.patch.object(self.runner, "copy_in")
        self.docker = patches[0].start()
        patches[1].start()
        for p in patches:
            self.addCleanup(p.stop)
        self.started = []
        self.runner.start = lambda box, argv: self.started.append(argv) or {"status": "passed"}

    def status(self, *args):
        return self.runner.run(*args)["status"]

    def test_only_a_declared_command(self):
        self.assertEqual(self.runner.offered, ["build", "one_test_file"])
        for name in ("unit_tests", "install", "image", "rm -rf /"):
            with self.subTest(name=name), self.assertRaises(HarnessError):
                self.runner.run(name)

    def test_the_path_is_one_argument_and_a_bad_one_starts_nothing(self):
        self.assertEqual(self.status("one_test_file", "src/b.test.js"), "passed")
        self.assertEqual(self.status("one_test_file", "src/b.js"), "bad_file")
        self.assertEqual(self.started, [["t", "src/b.test.js"]])
        self.assertEqual(self.runner.calls, 1)

    def test_calls_and_time_of_a_run(self):
        for _ in range(C.RUN_CALLS):
            self.assertEqual(self.status("build"), "passed")
        self.assertEqual(self.status("build"), "limit")
        self.runner.calls, self.runner.seconds = 0, C.RUN_S
        self.assertEqual(self.status("build"), "limit")

    def test_two_failed_containers_turn_it_off(self):
        self.docker.side_effect = lambda *a, **k: (_ for _ in ()).throw(C.SetupError("x")) if a[0] == "run" else ""
        self.assertEqual([self.status("build"), self.status("build")], ["not_run", "not_run"])
        self.docker.side_effect = None
        self.assertEqual(self.status("build"), "not_run")
        self.assertEqual(self.started, [])

    def test_nothing_runs_without_its_dependencies(self):
        self.runner.installed = False
        self.assertEqual(self.status("build"), "not_run")


@unittest.skipUnless(docker_ready(), "needs Docker 28 or later")
class InDocker(Files):
    @classmethod
    def setUpClass(cls):
        if os.cpu_count() < 3:
            raise unittest.SkipTest("needs 3 CPUs")

    def runner(self, **commands):
        runner = C.Runner(self.dir, entry(**commands))
        self.addCleanup(runner.close)
        self.assertTrue(runner.install(self.dir))
        return runner

    def test_what_a_command_reaches(self):
        import json
        with open(os.path.join(self.dir, "gone.txt"), "w", encoding="utf-8") as fh:
            fh.write("a file of the base that the run deletes")
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x", "MY_SECRET": "x"}):
            runner = self.runner(build=["node", "-e", PROBE])
            os.remove(os.path.join(self.dir, "gone.txt"))
            results = [runner.run("build"), runner.run("build")]
        for result in results:          # the second call sees nothing of the first
            self.assertEqual(result["status"], "passed", result["output"])
            self.assertEqual(json.loads(result["output"]), {
                "uid": 10001, "nets": [], "out": False, "host": False, "socket": False, "secret": [], "proxy": "", "etc": False,
                "left": False, "gone": False, "dep": "dep", "git": False})
        self.assertFalse(os.path.exists(os.path.join(self.dir, "left.txt")))
        with open(os.path.join(self.dir, "a.test.js"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "one\n")

    def test_results(self):
        runner = self.runner(type_check=["node", "-e", "console.error('bad type');process.exit(3)"], unit_tests=["sh", "-c", "sleep 60 & sleep 60"],
                             build=["node", "-e", "for(let i=0;i<300000;i++)console.log('line '+i)"], one_test_file=["cat", "{file}"])
        failed = runner.run("type_check")
        self.assertEqual((failed["status"], failed["exit_code"], failed["output"]), ("failed", 3, "bad type\n"))
        flood = runner.run("build")
        self.assertTrue(flood["output"].startswith("line 0\n") and flood["output"].endswith("line 299999\n"))
        self.assertLess(len(flood["output"]), C.HEAD + C.TAIL + 50)
        with open(os.path.join(self.dir, "new.test.js"), "w", encoding="utf-8") as fh:
            fh.write("just written")
        self.assertEqual(runner.run("one_test_file", "new.test.js")["output"], "just written")
        with mock.patch.object(C, "COMMAND_S", 2):
            hung = runner.run("unit_tests")
        self.assertEqual((hung["status"], hung["exit_code"]), ("timed_out", None))
        self.assertLess(hung["seconds"], 20)
        left = subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", f"name={runner.tag}"], capture_output=True, text=True).stdout
        self.assertEqual(left, "")

    def test_the_install_reaches_only_the_mirror(self):
        probe = """const net=require("net"),[h,p]=process.env.HTTPS_PROXY.replace("http://","").split(":");
        const via=host=>new Promise(r=>{const s=net.connect(+p,h,()=>s.write(`CONNECT ${host}:443 HTTP/1.1\\r\\n\\r\\n`));s.once("data",d=>{r(d.toString().split(" ")[1]);s.destroy()})});
        via("example.com").then(code=>process.exit(code==="403"?0:1))"""
        config = entry(build=["true"])
        config["work_commands"]["install"] = ["node", "-e", probe]
        runner = C.Runner(self.dir, config)
        self.addCleanup(runner.close)
        self.assertTrue(runner.install(self.dir))

    def test_a_failed_install(self):
        config = entry(build=["true"])
        config["work_commands"]["install"] = ["node", "-e", "process.exit(1)"]
        runner = C.Runner(self.dir, config)
        self.addCleanup(runner.close)
        self.assertFalse(runner.install(self.dir))
        self.assertEqual(runner.run("build")["status"], "not_run")


if __name__ == "__main__":
    unittest.main()
