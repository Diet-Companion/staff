"""The containers of the mutation gate (S-QA-060, Isolation; S-DEVOPS-023, -024). No model, no secret.

`build()` copies the base commit's files, without anything of the PR, into a container that reaches only the package
mirror, installs and builds there, adds the mutation tool, and keeps the result as an image. Each later container is
fresh from that image and has no network:

  discover()  lists the mutants. No test and no PR file is in it.
  run()       one side: its test files on the unbroken code, then the mutation run (mutation/measure.mjs). It shares
              its loopback with a throwaway database of its own, and reaches nothing else.

A container gets copies, never a mount, and no token, engine socket or privilege. After a run or its time limit the
harness stops it with everything in it, and only then copies two files out. They are data: read_file() takes a
regular file of limited size, and tests_of() and statuses_of() take only what the harness asked about.
"""
import io
import json
import os
import subprocess
import tarfile
import tempfile
import time
import uuid

import mutation
from command_runner import BASE_IMAGE, archive
from model_container import ISOLATED, PROXY_PORT, UID, SetupError, available, docker, start_proxy

POSTGRES_IMAGE = "postgres@sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73"      # 17-alpine
DATABASE_URL = "postgres://sandbox@127.0.0.1:5432/sandbox_test"
BUILD_S = 900                       # seconds per install or build command, outside the gate's time limit
# The tool counts a mutant that reaches its time limit as caught (S-QA-049). One that no test notices runs every test that
# covers it, so with a short limit a slow machine turned missed mutants into caught ones (measured 2026-12-17, 10 s and one
# CPU). This limit is for mutants that never end.
MUTANT_TIMEOUT_MS = 180_000
MAX_FILE = 64 * 1024 * 1024         # bytes of a file taken out of a container
NO_PRIVILEGE = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--ipc", "private"]
LOCKED = ["--init", "--user", UID, *NO_PRIVILEGE, "--memory", "10g", "--memory-swap", "10g", "--pids-limit", "2048"]
POSTGRES_UID = "70"                 # `postgres` in the alpine image
DATABASE = ["--user", f"{POSTGRES_UID}:{POSTGRES_UID}", *NO_PRIVILEGE, "--network", "none", "--memory", "2g", "--pids-limit", "512",
            "--tmpfs", f"/var/lib/postgresql/data:uid={POSTGRES_UID},mode=0700", "--tmpfs", f"/var/run/postgresql:uid={POSTGRES_UID}",
            "--env", "POSTGRES_HOST_AUTH_METHOD=trust", "--env", "POSTGRES_USER=sandbox", "--env", "POSTGRES_DB=sandbox_test"]
TOOL_FILES = (".npmrc", "package.json", "package-lock.json", "measure.mjs", "ps")
LINK = "mkdir -p /tool/node_modules && rm -rf /tool/node_modules/vitest && ln -s /work/node_modules/vitest /tool/node_modules/vitest && rm -rf /tmp/.npm"


def tar_of(files):
    """A tar of {path: bytes}, regular files only. The mode lets `ps` run."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for path, data in sorted(files.items()):
            info = tarfile.TarInfo(path)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def base_files(repo, commit, folder):
    """Write the commit's files to a new folder, without touching the checkout or its index."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
        for args in (["read-tree", commit], ["checkout-index", "--all", f"--prefix={os.path.join(folder, '')}"]):
            subprocess.run(["git", "-C", repo, *args], env=env, check=True, capture_output=True, timeout=120)


def read_file(box, path):
    """A regular file of a stopped container as bytes, or None: no link is followed, and the size is limited."""
    copy = subprocess.Popen(["docker", "cp", f"{box}:{path}", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        with tarfile.open(fileobj=copy.stdout, mode="r|") as tar:
            member = tar.next()
            if member is None or not member.isreg() or member.size > MAX_FILE:
                return None
            return tar.extractfile(member).read(MAX_FILE)
    except (tarfile.TarError, OSError, EOFError):
        return None
    finally:
        copy.kill()
        copy.communicate()


def parsed(data):
    try:
        return json.loads(data) if data is not None else None
    except (ValueError, RecursionError):
        return None


def tests_of(report):
    """{test file: whether all its tests pass} from vitest's JSON report, or None when it isn't one."""
    out = {}
    try:
        for f in report["testResults"]:
            tests = f["assertionResults"]
            ok = f["status"] == "passed" and len(tests) > 0 and all(t["status"] == "passed" for t in tests)
            path = os.path.relpath(f["name"], "/work")
            out[path] = ok and out.get(path, True)
    except (KeyError, TypeError, ValueError):
        return None
    return out


def statuses_of(report, chosen):
    """{key: status} of the chosen mutants that ran, from Stryker's report, or None when it isn't one."""
    try:
        found = mutation.mutants(report)
        return {k: s for k, s in found.items() if k in chosen and isinstance(s, str)}
    except (AttributeError, KeyError, TypeError):
        return None


class Sandbox:
    def __init__(self, image, mirror, layer, log, tool=mutation.TOOL):
        self.image, self.mirror, self.layer, self.log, self.tool = image, mirror, layer, log, tool
        self.tag = f"staff-mutation-{uuid.uuid4().hex[:12]}"

    def note(self, text):
        with open(self.log, "a", encoding="utf-8") as fh:
            fh.write(f"\n$ {text}\n")

    def execute(self, box, *command, timeout, cwd="/work"):
        """Run a command in a container, its output to the log. True when it succeeded."""
        self.note(" ".join(command)[:300])
        with open(self.log, "ab") as fh:
            return subprocess.run(["docker", "exec", "--workdir", cwd, box, *command], stdin=subprocess.DEVNULL, stdout=fh,
                                  stderr=subprocess.STDOUT, timeout=timeout).returncode == 0

    def put(self, box, tar, folder):
        subprocess.run(["docker", "exec", "--interactive", box, "tar", "-x", "-C", folder], input=tar, check=True,
                       capture_output=True, timeout=120)

    def build(self, folder):
        """Install and build the base's files. False when a command of the product fails."""
        box, proxy, inside, outside = (f"{self.tag}-{part}" for part in ("build", "proxy", "inside", "outside"))
        recipe = BASE_IMAGE.format(image=available(self.image)) + f"USER 0\nRUN mkdir /tool /out && chown {UID} /tool /out\nUSER {UID}\n"
        try:
            subprocess.run(["docker", "build", "--quiet", "--tag", f"{self.tag}:base", "-"], check=True, capture_output=True,
                           input=recipe.encode(), timeout=BUILD_S)
            docker("network", "create", "--internal", "--opt", ISOLATED, inside)
            docker("network", "create", outside)
            url = f"http://{start_proxy(proxy, outside, inside, [self.mirror])}:{PROXY_PORT}"
            docker("run", "--detach", "--name", box, "--network", inside, "--dns", "127.0.0.1", "--env", f"HTTPS_PROXY={url}",
                   "--env", f"https_proxy={url}", "--env", "CI=true", *LOCKED, f"{self.tag}:base", "sleep", "7200")
            self.put(box, archive(folder), "/work")
            tool = {}
            for name in TOOL_FILES:
                with open(os.path.join(self.tool, name), "rb") as fh:
                    tool[name] = fh.read()
            self.put(box, tar_of(tool), "/tool")
            if not self.execute(box, "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", timeout=BUILD_S, cwd="/tool"):
                raise SetupError("the mutation tool didn't install")
            if not all(self.execute(box, "sh", "-c", c, timeout=BUILD_S) for c in [*self.layer["setup"], *self.layer["build"]]):
                return False
            if not self.execute(box, "sh", "-c", LINK, timeout=60):
                raise SetupError("the mutation tool can't be linked")
            docker("commit", "--change", "ENV HTTPS_PROXY= https_proxy=", box, f"{self.tag}:ready", timeout=BUILD_S)
            return True
        finally:
            self.remove([box, proxy], [inside, outside])

    def discover(self, patterns):
        """The keys of every mutant the tool would make, or None (mutation.discover)."""
        box = f"{self.tag}-discover"
        config = {"stryker.json": json.dumps(mutation.stryker_config(patterns, "/out/mutation.json")).encode()}
        try:
            docker("run", "--detach", "--name", box, "--network", "none", *LOCKED, f"{self.tag}:ready", "sleep", "3600")
            self.put(box, tar_of(config), "/out")
            self.note("stryker serve stdio (discover)")
            with open(self.log, "a", encoding="utf-8") as fh:
                return mutation.ask_server(["docker", "exec", "--interactive", "--workdir", "/work", box, "node", f"/tool/{mutation.STRYKER}",
                                            "serve", "stdio"], "/out/stryker.json", fh, mutation.DISCOVER_TIMEOUT)
        finally:
            self.remove([box])

    def run(self, side, patterns, chosen, include, timeout, add=None, drop=()):
        """(test files, mutants) of one side, each read from its own report, or (None, None) when the run didn't end in
        time. `add` and `drop` are the PR's files, for its own side only."""
        box, db = f"{self.tag}-{side}", f"{self.tag}-{side}-db"
        end = time.monotonic() + timeout
        job = {"include": sorted(include), "vitest": mutation.vitest_config(["@include"])}
        files = {"job.json": json.dumps(job).encode(), "stryker.json": json.dumps(mutation.stryker_config(patterns, "/out/mutation.json", MUTANT_TIMEOUT_MS)).encode()}
        try:
            docker("run", "--detach", "--name", db, *DATABASE, available(POSTGRES_IMAGE))
            docker("run", "--detach", "--name", box, "--network", f"container:{db}", "--env", f"DATABASE_URL={DATABASE_URL}", "--env", "CI=true",
                   *LOCKED, f"{self.tag}:ready", "sleep", str(int(timeout) + 600))
            self.put(box, tar_of(files), "/out")
            if drop:
                docker("exec", box, "rm", "-f", "--", *drop)
            if add:
                self.put(box, tar_of(add), "/work")
            self.wait_for_database(db)
            try:
                self.execute(box, "node", "/tool/measure.mjs", timeout=max(end - time.monotonic(), 1))
            except subprocess.TimeoutExpired:
                return None, None
            finally:
                docker("kill", box, check=False)          # nothing in it runs any more when its files are read
            return tests_of(parsed(read_file(box, "/out/tests.json"))), statuses_of(parsed(read_file(box, "/out/mutation.json")), chosen)
        finally:
            self.remove([box, db])

    def wait_for_database(self, db):
        for _ in range(120):
            if subprocess.run(["docker", "exec", db, "pg_isready", "-q", "-h", "127.0.0.1", "-U", "sandbox", "-d", "sandbox_test"],
                              capture_output=True, timeout=30).returncode == 0:
                return
            time.sleep(0.5)
        raise SetupError("the throwaway database didn't start")

    def remove(self, boxes, networks=()):
        for name in boxes:
            docker("rm", "--force", "--volumes", name, check=False)
        for name in networks:
            docker("network", "rm", name, check=False)

    def close(self):
        for image in ("ready", "base"):
            docker("image", "rm", "--force", f"{self.tag}:{image}", check=False)
