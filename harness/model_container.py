"""Run one model session in a container of its own (S-DEVOPS-023, Until the isolated pool exists; S-SEC-007).

The container is unprivileged and has no host mount, no runner token and no container-engine socket. It gets copies of
the files named with --copy, owned by root, so the model can read them and not change them. Its network is internal and
shared with one proxy only (egress_proxy.py), which lets it reach the hosts named with --allow and resolves names for
it. Only the variables named with --env reach it, by name, so no value is on a command line.

Everything is removed at the end, also after a failure. Exit code: the command's own, 124 when it ran out of time, and
125 when the container couldn't be set up.

Usage:
  model_container.py --image I --copy SRC:DST [...] --workdir D --allow HOST [...] --env NAME [...] --timeout S
                     --stdout FILE --stderr FILE -- COMMAND [ARG ...]
"""
import argparse
import os
import re
import subprocess
import sys
import time
import uuid

PROXY_IMAGE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
PROXY_PORT = 3128
PROXY_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "egress_proxy.py")
UID = "10001:10001"
HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
# Both containers: no privilege to gain, nothing to write outside the places named, and a bound on every resource.
LOCKED = ["--user", UID, "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--ipc", "private"]


# An internal network still gives the host an address on it. With this, only the two containers have one.
ISOLATED = "com.docker.network.bridge.gateway_mode_ipv4=isolated"


class SetupError(Exception):
    pass


def docker(*args, check=True, timeout=300):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if check and done.returncode:
        raise SetupError(f"docker {args[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


PINNED = re.compile(r"[a-z]+@sha256:[0-9a-f]{64}")
MIRROR = "mirror.gcr.io/library/"


def available(image):
    """The name under which the runner has this image, fetched when it is missing. An official image pinned by its digest
    also comes from Google's public mirror of Docker Hub when the Hub fails: the digest makes it the same image."""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=60).returncode == 0:
        return image
    names = [image, MIRROR + image] if PINNED.fullmatch(image) else [image]
    for name in names:
        try:
            docker("pull", "--quiet", name)
            return name
        except (SetupError, subprocess.TimeoutExpired) as err:
            failed = err
    raise SetupError(f"no registry gave the image: {failed}")


def agent_args(name, network, proxy_ip, image, workdir, env, memory, cpus):
    """`docker create` for the model's container, up to the command."""
    url = f"http://{proxy_ip}:{PROXY_PORT}"
    out = ["create", "--name", name, "--network", network,
           "--dns", "127.0.0.1",                        # the engine's DNS has nowhere to forward a name to
           *LOCKED, "--memory", memory, "--memory-swap", memory, "--cpus", cpus, "--pids-limit", "512",
           "--tmpfs", f"/tmp:rw,nosuid,nodev,size=512m,uid={UID.split(':')[0]}", "--volume", "/work",
           "--volume", "/home/agent", "--workdir", workdir]
    for key in ("HTTPS_PROXY", "https_proxy"):
        out += ["--env", f"{key}={url}"]
    for key in env:
        out += ["--env", key]
    return [*out, image]


def start_proxy(name, outside, inside, hosts):
    """Start the proxy and return its address on the inside network."""
    with open(PROXY_SCRIPT, encoding="utf-8") as fh:
        script = fh.read()
    docker("create", "--name", name, "--network", outside, *LOCKED, "--memory", "256m", "--cpus", "1", "--pids-limit", "256",
           available(PROXY_IMAGE), "python3", "-c", script, str(PROXY_PORT), *hosts)
    docker("network", "connect", inside, name)
    docker("start", name)
    for _ in range(100):
        if "ready" in docker("logs", name):
            break
        time.sleep(0.1)
    else:
        raise SetupError("the proxy didn't start")
    ip = docker("inspect", "--format", f'{{{{(index .NetworkSettings.Networks "{inside}").IPAddress}}}}', name)
    if not re.fullmatch(r"[0-9.]{7,15}", ip):
        raise SetupError("the proxy has no address on the inside network")
    return ip


def run(args):
    tag = uuid.uuid4().hex[:12]
    agent, proxy, inside, outside = (f"staff-{part}-{tag}" for part in ("model", "proxy", "inside", "outside"))
    try:
        if int(docker("version", "--format", "{{.Server.Version}}").split(".")[0]) < 28:
            raise SetupError("Docker 28 or later is needed for a network without the host on it")
        docker("network", "create", "--internal", "--opt", ISOLATED, inside)
        docker("network", "create", outside)
        ip = start_proxy(proxy, outside, inside, args.allow)
        docker(*agent_args(agent, inside, ip, available(args.image), args.workdir, args.env, args.memory, args.cpus), *args.command)
        for pair in args.copy:
            src, _, dst = pair.rpartition(":")
            if not os.path.exists(src) or not dst.startswith("/work/"):
                raise SetupError("--copy needs an existing source and a target under /work/")
            # `/.` copies a directory's content, so the target is the same whether it exists yet or not
            docker("cp", f"{src}/." if os.path.isdir(src) else src, f"{agent}:{dst}")
        with open(args.stdout, "wb") as out, open(args.stderr, "wb") as err:
            session = subprocess.Popen(["docker", "start", "--attach", agent], stdin=subprocess.DEVNULL, stdout=out, stderr=err)
            try:
                session.wait(timeout=args.timeout)
                code = int(docker("inspect", "--format", "{{.State.ExitCode}}", agent))
            except subprocess.TimeoutExpired:
                docker("kill", agent, check=False)
                session.wait(timeout=60)
                code = 124
        docker("stop", "--time", "5", proxy, check=False)
        print(docker("logs", proxy, check=False).splitlines()[-1])
        return code
    except (SetupError, subprocess.SubprocessError, OSError) as err:
        print(f"::error::model container: {err}" if isinstance(err, SetupError) else
              f"::error::model container: {type(err).__name__}", file=sys.stderr)
        return 125
    finally:
        for name in (agent, proxy):
            docker("rm", "--force", "--volumes", name, check=False)
        for name in (inside, outside):
            docker("network", "rm", name, check=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--image", required=True, help="built from harness/containers/model")
    ap.add_argument("--copy", action="append", default=[], metavar="SRC:DST", help="copy a file or directory in, under /work/")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--allow", action="append", required=True, metavar="HOST")
    ap.add_argument("--env", action="append", default=[], metavar="NAME", help="pass this variable on, by name")
    ap.add_argument("--timeout", type=int, required=True, help="seconds")
    ap.add_argument("--memory", default="4g")
    ap.add_argument("--cpus", default="2")
    ap.add_argument("--stdout", required=True)
    ap.add_argument("--stderr", required=True)
    ap.add_argument("command", nargs="+")
    args = ap.parse_args()
    if not all(HOST.match(h) for h in args.allow):
        ap.error("--allow takes exact host names")
    if not all(NAME.match(n) for n in args.env):
        ap.error("--env takes variable names, never values")
    sys.exit(run(args))


if __name__ == "__main__":
    main()
