"""The model's container (S-DEVOPS-023): the proxy's list, the flags, and, where Docker can run, what the container can
and can't reach. The Docker tests need no image but the two pinned ones, and no model."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import egress_proxy as P
import build_model_image as I
import model_container as M

HARNESS = os.path.dirname(os.path.abspath(M.__file__))
PROBE = """
const net=require("net"),dns=require("dns"),fs=require("fs"),os=require("os");
const [h,p]=process.env.HTTPS_PROXY.replace("http://","").split(":");
// every address near ours but our own and the proxy's, where an engine puts the host, and the default bridge's host
const mine=Object.values(os.networkInterfaces()).flat().map(i=>i.address);
const near=[1,2,3,4,254].map(n=>h.replace(/\\.\\d+$/,"."+n)).filter(a=>a!==h&&!mine.includes(a)).concat("172.17.0.1");
const via=(host,port)=>new Promise(r=>{const s=net.connect(+p,h,()=>s.write(`CONNECT ${host}:${port} HTTP/1.1\\r\\n\\r\\n`));
  s.once("data",d=>{r(d.toString().split(" ")[1]);s.destroy()});s.on("error",e=>r(e.code));});
const direct=(host,port)=>new Promise(r=>{const s=net.connect({host,port,timeout:3000},()=>{r("OPEN");s.destroy()});
  s.on("timeout",()=>{r("closed");s.destroy()});s.on("error",e=>r(e.code==="ECONNREFUSED"?"REACHED":"closed"));});
const name=n=>new Promise(r=>dns.resolve4(n,e=>r(e?"unknown":"RESOLVED")));
const write=f=>{try{fs.writeFileSync(f,"x");return "written"}catch(e){return "refused"}};
(async()=>{console.log(JSON.stringify({uid:process.getuid(),read:fs.readFileSync("/work/in/a.txt","utf8"),
  input:write("/work/in/a.txt"),root:write("/etc/x"),tmp:write("/tmp/x"),env:Object.keys(process.env).filter(k=>k.startsWith("T_")),
  other:await via("example.com",443),port:await via("api.anthropic.com",80),out:await direct("1.1.1.1",443),
  host:(await Promise.all(near.map(a=>direct(a,22)))).filter(r=>r!=="closed"),dns:await name("example.com")}));process.exit(7)})();
"""


def node_image():
    with open(os.path.join(HARNESS, "containers", "model", "Dockerfile"), encoding="utf-8") as fh:
        return re.search(r"^ARG BASE=(\S+)$", fh.read(), re.M).group(1)


def docker_ready():
    if not shutil.which("docker"):
        return False
    done = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True)
    return done.returncode == 0 and int(done.stdout.split(".")[0]) >= 28


class ProxyList(unittest.TestCase):
    def test_only_a_listed_host_on_443(self):
        head = lambda line: line.encode() + b"\r\nHost: x\r\n\r\n"
        allowed = {"api.example.com"}
        self.assertEqual(P.target(head("CONNECT api.example.com:443 HTTP/1.1"), allowed), "api.example.com")
        self.assertEqual(P.target(head("CONNECT API.example.com:443 HTTP/1.1"), allowed), "api.example.com")
        for line in ("CONNECT api.example.com:80 HTTP/1.1", "CONNECT api.example.com.evil.com:443 HTTP/1.1", "CONNECT xapi.example.com:443 HTTP/1.1",
                     "CONNECT 93.184.216.34:443 HTTP/1.1", "GET http://api.example.com/ HTTP/1.1", "CONNECT api.example.com@evil.com:443 HTTP/1.1",
                     " CONNECT api.example.com:443 HTTP/1.1", "CONNECT api.example.com.:443 HTTP/1.1"):
            with self.subTest(line=line):
                self.assertIsNone(P.target(head(line), allowed))

    def serve(self, upstream):
        proxy = P.Proxy(("127.0.0.1", 0), ["api.example.com"])
        self.addCleanup(proxy.server_close)
        self.addCleanup(proxy.shutdown)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        real = socket.create_connection
        patch = mock.patch.object(P.socket, "create_connection", lambda address, timeout=None: real(upstream, timeout=timeout))
        patch.start()
        self.addCleanup(patch.stop)
        return proxy, real(proxy.server_address, timeout=5)

    def test_a_tunnel_carries_both_ways_until_both_sides_end(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def answer():
            conn, _ = listener.accept()
            got = b""
            while part := conn.recv(100):
                got += part
            conn.sendall(got.upper())                     # after the client stopped sending
            conn.close()
        threading.Thread(target=answer, daemon=True).start()
        proxy, client = self.serve(listener.getsockname())
        client.sendall(b"CONNECT api.example.com:443 HTTP/1.1\r\n\r\nab")
        self.assertIn(b"200", client.recv(100))
        client.sendall(b"cd")
        client.shutdown(socket.SHUT_WR)
        self.assertEqual(client.recv(100), b"ABCD")
        self.assertEqual(proxy.counts, {True: 1, False: 0})

    def test_a_refusal_is_counted(self):
        proxy, client = self.serve(("127.0.0.1", 9))
        client.sendall(b"CONNECT evil.example:443 HTTP/1.1\r\n\r\n")
        self.assertIn(b"403", client.recv(100))
        self.assertEqual(proxy.counts, {True: 0, False: 1})


class Launcher(unittest.TestCase):
    def test_the_flags(self):
        args = M.agent_args("a", "net", "10.0.0.2", "img", "/work/p", ["TOKEN"], "4g", "2")
        pairs = list(zip(args, args[1:]))
        for pair in (("--cap-drop", "ALL"), ("--security-opt", "no-new-privileges"), ("--user", M.UID), ("--network", "net"),
                     ("--dns", "127.0.0.1"), ("--env", "TOKEN"), ("--env", "HTTPS_PROXY=http://10.0.0.2:3128")):
            self.assertIn(pair, pairs)
        self.assertIn("--read-only", args)
        self.assertFalse([b for a, b in pairs if a in ("--volume", "--mount") and ":" in b])   # no host mount
        self.assertNotIn("--privileged", args)

    def test_values_and_patterns_are_refused(self):
        base = ["model_container.py", "--image", "i", "--workdir", "/work", "--timeout", "1", "--stdout", "o", "--stderr", "e"]
        for extra in (["--allow", "*.example.com"], ["--allow", "a.com:443"], ["--allow", "a.com", "--env", "TOKEN=secret"]):
            with self.subTest(extra=extra), mock.patch.object(sys, "argv", [*base, *extra, "--", "true"]), \
                    mock.patch.object(sys, "stderr"), self.assertRaises(SystemExit) as err:
                M.main()
            self.assertEqual(err.exception.code, 2)

    def test_images_are_pinned(self):
        for image in (node_image(), M.PROXY_IMAGE):
            self.assertRegex(image, r"^[a-z]+@sha256:[0-9a-f]{64}$")


class Available(unittest.TestCase):
    """Where an image comes from, with a Docker that answers as told."""
    def found(self, image, *works):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd[-1] if cmd[1] == "pull" else "local")
            ok = calls[-1] in works
            return subprocess.CompletedProcess(cmd, 0 if ok else 1, "", "" if ok else "unauthorized")
        with mock.patch.object(M.subprocess, "run", run):
            try:
                return M.available(image), calls
            except M.SetupError as err:
                return str(err), calls

    def test_the_hub_then_the_mirror(self):
        image = M.PROXY_IMAGE
        mirror = "mirror.gcr.io/library/" + image
        self.assertEqual(self.found(image, "local"), (image, ["local"]))
        self.assertEqual(self.found(image, image, mirror), (image, ["local", image]))
        self.assertEqual(self.found(image, mirror), (mirror, ["local", image, mirror]))
        self.assertIn("unauthorized", self.found(image)[0])

    def test_only_a_pinned_official_image_comes_from_the_mirror(self):
        for image in ("node:22", "staff-model:run", "evil.example/node@sha256:" + "0" * 64):
            self.assertEqual(self.found(image)[1], ["local", image])


class Image(unittest.TestCase):
    """build_model_image.py: the pinned base image, under the name it was found."""
    def test_the_base_image_comes_from_where_it_is_available(self):
        calls = []
        with mock.patch.object(I, "available", lambda image: "mirror/" + image), \
                mock.patch.object(I, "docker", lambda *args, **kw: calls.append(args)):
            I.build("2.1.329", "staff-model:run")
        self.assertIn(f"BASE=mirror/{node_image()}", calls[0])
        self.assertIn("CLAUDE_CODE_VERSION=2.1.329", calls[0])

    def test_only_an_exact_version(self):
        for version in ("latest", "2.1", "2.1.329 --x"):
            done = subprocess.run([sys.executable, I.__file__, "--claude-code-version", version, "--tag", "t"], capture_output=True)
            self.assertEqual(done.returncode, 2, version)


@unittest.skipUnless(docker_ready(), "needs Docker 28 or later")
class InDocker(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.mkdir(os.path.join(self.dir, "in"))
        with open(os.path.join(self.dir, "in", "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("hello")

    def run_it(self, *command, timeout="60"):
        out = os.path.join(self.dir, "out")
        done = subprocess.run(
            [sys.executable, M.__file__, "--image", node_image(), "--copy", f"{self.dir}/in:/work/in", "--workdir", "/work/in",
             "--allow", "api.anthropic.com", "--env", "T_PASSED", "--timeout", timeout, "--stdout", out,
             "--stderr", os.path.join(self.dir, "err"), "--", *command],
            capture_output=True, text=True, env={**os.environ, "T_PASSED": "1", "T_KEPT": "2"})
        self.assertNotEqual(done.returncode, 125, done.stderr)                  # the container never ran: say why
        with open(out, encoding="utf-8") as fh:
            return done, fh.read()

    def test_what_the_container_can_do(self):
        done, out = self.run_it("node", "-e", PROBE)
        self.assertEqual(done.returncode, 7, done.stderr)                       # the command's own code
        self.assertEqual(json.loads(out), {
            "uid": 10001, "read": "hello", "input": "refused", "root": "refused", "tmp": "written", "env": ["T_PASSED"],
            "other": "403", "port": "403", "out": "closed", "host": [], "dns": "unknown"})
        self.assertIn("2 refused", done.stdout)
        for kind in (["ps", "-a"], ["network", "ls"]):                           # nothing stays behind
            left = subprocess.run(["docker", *kind, "--filter", "name=staff-model-", "-q"], capture_output=True, text=True).stdout
            self.assertEqual(left, "")

    def test_running_out_of_time(self):
        self.assertEqual(self.run_it("sleep", "60", timeout="2")[0].returncode, 124)


if __name__ == "__main__":
    unittest.main()
