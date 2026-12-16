"""The Developer's fixed commands, each run in a container of its own (S-DEV-052, S-DEVOPS-069). No model.

Commands come from the area's `work_commands` in the base commit's .staff/code.yml: `type_check`, `build`, `unit_tests`
and `one_test_file`. Each is a fixed list of arguments, started without a shell. `one_test_file` takes one test file of
the workspace, whose path is one whole argument.

`Runner.install()` runs once, before the model starts: it installs the base's dependencies in a container that reaches
only the package mirror, and keeps the result as an image without the base's own files. `Runner.run()` then starts one
container per call from that image, with no network and no credential, copies the workspace in, and runs the command.
The container is deleted afterwards. Only the result leaves it, so nothing a command writes reaches the workspace, the
harness or a later call.

A result: {"command", "status", "exit_code", "seconds", "output"}. The status is passed, failed, timed_out, bad_file, limit
(a limit of the run is used up) or not_run (no container could be started; after the second one the tool stays off).
The output is untrusted text (S-SEC-001).
"""
import io
import os
import re
import subprocess
import tarfile
import threading
import time
import uuid

from code_map import matches
from common import HarnessError
from model_container import ISOLATED, PROXY_PORT, UID, SetupError, available, docker, start_proxy
from workspace import in_git_dir, tree

COMMANDS = ("type_check", "build", "unit_tests", "one_test_file")
FILE = "{file}"
# Starting values (S-DEV-052, S-DEVOPS-069).
COMMAND_S, RUN_S, RUN_CALLS, INSTALL_S = 300, 900, 20, 600
HEAD, TAIL = 2000, 8000
SIZE = ["--cpus", "3", "--memory", "8g", "--memory-swap", "8g", "--pids-limit", "1024"]
LOCKED = ["--user", UID, "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--ipc", "private", *SIZE]
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
ESCAPES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])|[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# The image's own files stay; /work belongs to the command's user.
BASE_IMAGE = f"FROM {{image}}\nUSER 0\nRUN mkdir /work && chown {UID} /work\nUSER {UID}\nENV HOME=/tmp\nWORKDIR /work\n"
KEEP_DEPENDENCIES = "find . -name node_modules -prune -o \\( -type f -o -type l \\) -exec rm -f {} +"


def check_config(work_commands):
    """The area's entry, when its file slot is in the one command that takes it. The schema checks the rest."""
    for name in COMMANDS:
        slots = [a for a in work_commands.get(name) or [] if FILE in a]
        if slots != ([FILE] if name == "one_test_file" and name in work_commands else []):
            raise HarnessError("code_map_invalid", f"work_commands.{name}: {FILE} is one whole argument of one_test_file only")
    return work_commands


def is_test_file(workspace, path, unit_tests):
    """Character for character the path of a regular test file in the workspace, behind no symlink."""
    if not isinstance(path, str) or path.startswith("-") or CONTROL.search(path) or in_git_dir(path):
        return False
    full = tree(workspace, skip_git=True).get(path)      # tree() follows no symlink, so none is on the way
    return full is not None and os.path.isfile(full) and not os.path.islink(full) and matches(path, unit_tests)


def archive(root):
    """The workspace as a tar, without .git and node_modules, which the image holds."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for path, full in sorted(tree(root, skip_git=True).items()):
            if not in_git_dir(path) and "node_modules" not in path.split("/"):
                tar.add(full, arcname=path, recursive=False)
    return out.getvalue()


def clean(head, tail, cut):
    """At most HEAD + TAIL characters, the cut marked, control sequences removed."""
    if not cut:
        text = ESCAPES.sub("", (head + tail).decode("utf-8", "replace"))
        if len(text) <= HEAD + TAIL:
            return text
        head, tail = text[:HEAD], text[-TAIL:]
    else:
        head = ESCAPES.sub("", head.decode("utf-8", "replace"))[:HEAD]
        tail = ESCAPES.sub("", tail.decode("utf-8", "replace"))[-TAIL:]
    return f"{head}\n[... output cut ...]\n{tail}"


class Output(threading.Thread):
    """Reads a pipe to its end and keeps only its first and last bytes, so a flood of output costs no memory."""
    KEEP = 4 * (HEAD + TAIL)

    def __init__(self, pipe):
        super().__init__(daemon=True)
        self.pipe, self.head, self.tail, self.cut = pipe, b"", b"", False
        self.start()

    def run(self):
        while data := self.pipe.read1(65536):
            room = self.KEEP - len(self.head)
            self.head += data[:room]
            self.tail += data[room:]
            if len(self.tail) > self.KEEP:
                self.tail, self.cut = self.tail[-self.KEEP:], True

    def text(self):
        self.join(10)
        if not self.is_alive():
            self.pipe.close()
        return clean(self.head, self.tail, self.cut)


class Runner:
    """`tag` names the images of an earlier install() of the same run, so another process can start the commands."""
    def __init__(self, workspace, entry, tag=None, installed=False):
        self.workspace, self.unit_tests = workspace, entry["unit_tests"]
        self.config = check_config(entry["work_commands"])
        self.tag = tag or f"staff-commands-{uuid.uuid4().hex[:12]}"
        self.calls, self.seconds, self.not_run, self.installed = 0, 0.0, 0, installed
        self.lock = threading.Lock()

    @property
    def offered(self):
        return [c for c in COMMANDS if c in self.config]

    def install(self, base):
        """Install the base's dependencies. True when the commands can run; a failure is an infrastructure outcome."""
        box, proxy, inside, outside = (f"{self.tag}-{part}" for part in ("install", "proxy", "inside", "outside"))
        try:
            subprocess.run(["docker", "build", "--quiet", "--tag", f"{self.tag}:base", "-"], check=True, capture_output=True,
                           input=BASE_IMAGE.format(image=available(self.config["image"])).encode(), timeout=INSTALL_S)
            docker("network", "create", "--internal", "--opt", ISOLATED, inside)
            docker("network", "create", outside)
            url = f"http://{start_proxy(proxy, outside, inside, [self.config['mirror']])}:{PROXY_PORT}"
            docker("run", "--detach", "--name", box, "--network", inside, "--dns", "127.0.0.1", "--env", f"HTTPS_PROXY={url}",
                   "--env", f"https_proxy={url}", *LOCKED, f"{self.tag}:base", "sleep", str(INSTALL_S))
            self.copy_in(box, base)
            docker("exec", box, *self.config["install"], timeout=INSTALL_S)
            docker("exec", box, "sh", "-c", KEEP_DEPENDENCIES)
            docker("commit", "--change", "ENV HTTPS_PROXY= https_proxy=", box, f"{self.tag}:ready")
            self.installed = True
        except (SetupError, subprocess.SubprocessError, OSError) as err:
            # The command's own output stays out of the log: it can hold text of the repo's scripts.
            print(f"::warning::the Developer's commands are off for this run: {type(err).__name__} while installing")
        finally:
            for name in (box, proxy):
                docker("rm", "--force", "--volumes", name, check=False)
            for name in (inside, outside):
                docker("network", "rm", name, check=False)
        return self.installed

    def copy_in(self, box, root):
        subprocess.run(["docker", "exec", "--interactive", box, "tar", "-x", "-C", "/work"], input=archive(root), check=True,
                       capture_output=True, timeout=120)

    def run(self, command, file=None):
        """One call. Calls never overlap (S-DEVOPS-069)."""
        with self.lock:
            return self.call(command, file)

    def call(self, command, file):
        if command not in self.offered:
            raise HarnessError("input_invalid", "not a command of this area")
        result = {"command": command, "status": "not_run", "exit_code": None, "seconds": 0, "output": ""}
        if command == "one_test_file" and not is_test_file(self.workspace, file, self.unit_tests):
            return {**result, "status": "bad_file"}
        if not self.installed or self.not_run >= 2:
            return result
        if self.calls >= RUN_CALLS or self.seconds >= RUN_S:
            return {**result, "status": "limit"}
        self.calls += 1
        box = f"{self.tag}-{self.calls}"
        try:
            docker("run", "--detach", "--name", box, "--network", "none", *LOCKED, f"{self.tag}:ready", "sleep", str(COMMAND_S + 300))
            self.copy_in(box, self.workspace)
            return {**result, **self.start(box, [file if a == FILE else a for a in self.config[command]])}
        except (SetupError, subprocess.SubprocessError, OSError):
            self.not_run += 1
            return result
        finally:
            docker("rm", "--force", "--volumes", box, check=False)

    def start(self, box, argv):
        began = time.monotonic()
        process = subprocess.Popen(["docker", "exec", box, *argv], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output, code = Output(process.stdout), None
        try:
            code = process.wait(timeout=min(COMMAND_S, RUN_S - self.seconds))
            status = "failed" if code else "passed"
        except subprocess.TimeoutExpired:
            docker("kill", box, check=False)             # its child processes go with it
            process.wait(timeout=60)
            status = "timed_out"
        took = time.monotonic() - began
        self.seconds += took
        return {"status": status, "exit_code": code, "seconds": round(took, 1), "output": output.text()}

    def close(self):
        for image in ("ready", "base"):
            docker("image", "rm", "--force", f"{self.tag}:{image}", check=False)
