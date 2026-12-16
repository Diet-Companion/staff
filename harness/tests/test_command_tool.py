"""The Developer's command tool (S-DEV-052): the protocol, what the model can send, the run's limits across a restart, and
the whole path with real containers."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import command_tool as T
from test_command_runner import entry
from test_model_container import docker_ready

SCRIPT = os.path.abspath(T.__file__)


class FakeRunner:
    offered = ["build", "one_test_file"]

    def __init__(self):
        self.calls, self.seconds, self.not_run, self.asked = 0, 0.0, 0, []

    def run(self, command, file=None):
        self.asked.append((command, file))
        self.calls += 1
        return {"command": command, "status": "failed", "exit_code": 2, "seconds": 1.5, "output": "secret detail"}


class Protocol(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.log = os.path.join(self.dir, "log.jsonl")
        self.runner = FakeRunner()
        self.server = T.Server(self.runner, self.log)

    def say(self, *messages):
        out = io.StringIO()
        self.server.serve([m if isinstance(m, str) else json.dumps(m) for m in messages], out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def call(self, **arguments):
        return self.say({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "run_command", "arguments": arguments}})[0]["result"]

    def test_the_handshake(self):
        first, listed, pong, unknown, broken = self.say(
            {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, "{not json")
        self.assertEqual(first["result"]["protocolVersion"], "2025-03-26")
        [tool] = listed["result"]["tools"]
        self.assertEqual((tool["name"], tool["inputSchema"]["properties"]["command"]["enum"]), ("run_command", ["build", "one_test_file"]))
        self.assertEqual((pong["result"], unknown["error"]["code"], broken["error"]["code"]), ({}, -32601, -32700))

    def test_a_result(self):
        result = self.call(command="one_test_file", file="a.test.js")
        self.assertEqual(self.runner.asked, [("one_test_file", "a.test.js")])
        text = result["content"][0]["text"]
        self.assertTrue(text.startswith("status: failed, exit code: 2, seconds: 1.5\n") and text.endswith("Output:\nsecret detail"))
        with open(self.log, encoding="utf-8") as fh:
            self.assertNotIn("secret", fh.read())

    def test_nothing_else_reaches_a_command(self):
        for arguments in ({}, {"command": "unit_tests"}, {"command": "build; rm"}, {"command": ["build"]}, {"command": "build", "args": ["x"]},
                          {"command": "build", "cwd": "/"}):
            with self.subTest(arguments=arguments):
                self.assertTrue(self.call(**arguments)["isError"])
        self.assertEqual(self.runner.asked, [])

    def test_a_restart_keeps_the_count(self):
        self.call(command="build")
        self.call(command="build")
        again = FakeRunner()
        T.Server(again, self.log)
        self.assertEqual((again.calls, again.seconds), (2, 3.0))

    def test_the_counts(self):
        self.call(command="build")
        self.assertEqual(T.counts({"offered": ["build"], "installed": True}, T.read_log(self.log)),
                         {"offered": ["build"], "installed": True, "calls": 1, "seconds": 1.5, "results": {"build": {"failed": 1}}})


class WithoutCommands(unittest.TestCase):
    def test_an_area_that_declares_none(self):
        with tempfile.TemporaryDirectory() as d:
            path = lambda n: os.path.join(d, n)
            with open(path("meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"code_map_entry": {"unit_tests": []}}, fh)
            done = subprocess.run([sys.executable, SCRIPT, "install", "--meta", path("meta.json"), "--product-dir", d, "--workspace", d, "--state", path("s"),
                                   "--log", path("l"), "--mcp-config", path("m")], capture_output=True, text=True, env={**os.environ, "GITHUB_OUTPUT": path("o")})
            self.assertEqual(done.returncode, 0, done.stderr)
            with open(path("o"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "offered=false\n")
            self.assertFalse(os.path.exists(path("s")) or os.path.exists(path("m")))


@unittest.skipUnless(docker_ready() and os.cpu_count() >= 3, "needs Docker 28 or later and 3 CPUs")
class WholePath(unittest.TestCase):
    def test_install_serve_close(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = lambda n: os.path.join(d, n)
        os.mkdir(path("base"))
        os.mkdir(path("work"))
        for root in ("base", "work"):
            with open(path(f"{root}/a.test.js"), "w", encoding="utf-8") as fh:
                fh.write(root)
        # A file the model wrote must not be imported by the server, whose working directory is the workspace.
        with open(path("work/json.py"), "w", encoding="utf-8") as fh:
            fh.write("raise SystemExit('planted')")
        with open(path("meta.json"), "w", encoding="utf-8") as fh:
            json.dump({"code_map_entry": entry(one_test_file=["cat", "{file}"])}, fh)
        files = ["--state", path("state.json"), "--log", path("log.jsonl")]
        subprocess.run([sys.executable, SCRIPT, "install", "--meta", path("meta.json"), "--product-dir", path("base"), "--workspace", path("work"),
                        "--mcp-config", path("mcp.json"), *files], check=True, capture_output=True)
        with open(path("mcp.json"), encoding="utf-8") as fh:
            server = json.load(fh)["mcpServers"]["commands"]
        messages = [{"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "run_command", "arguments": {"command": "one_test_file", "file": f}}}
                    for i, f in enumerate(["a.test.js", "json.py"])]
        done = subprocess.run([server["command"], *server["args"]], input="".join(json.dumps(m) + "\n" for m in messages), cwd=path("work"),
                              capture_output=True, text=True)
        good, bad = [json.loads(line)["result"]["content"][0]["text"] for line in done.stdout.splitlines()]
        self.assertTrue(good.startswith("status: passed") and good.endswith("Output:\nwork"), good)
        self.assertTrue(bad.startswith("status: bad_file"), bad)
        subprocess.run([sys.executable, SCRIPT, "close", "--out", path("counts.json"), *files], check=True, capture_output=True)
        with open(path("counts.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["results"], {"one_test_file": {"passed": 1, "bad_file": 1}})
        with open(path("state.json"), encoding="utf-8") as fh:
            tag = json.load(fh)["tag"]
        self.assertEqual(subprocess.run(["docker", "images", "--quiet", tag], capture_output=True, text=True).stdout, "")


if __name__ == "__main__":
    unittest.main()
