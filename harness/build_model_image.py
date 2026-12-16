"""Build the image a model session runs in (S-DEVOPS-023) from harness/containers/model, for model_container.py --image.

The base image is fetched first, from a public mirror when Docker Hub fails (model_container.available). Its digest
stays the one the Dockerfile pins.

Usage: build_model_image.py --claude-code-version V --tag T
"""
import argparse
import os
import re
import subprocess
import sys

from model_container import SetupError, available, docker

CONTEXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "containers", "model")


def build(version, tag):
    with open(os.path.join(CONTEXT, "Dockerfile"), encoding="utf-8") as fh:
        base = re.search(r"^ARG BASE=(\S+)$", fh.read(), re.M).group(1)
    docker("build", "--quiet", "--build-arg", f"BASE={available(base)}", "--build-arg", f"CLAUDE_CODE_VERSION={version}",
           "--tag", tag, CONTEXT, timeout=600)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--claude-code-version", required=True)
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.claude_code_version):
        ap.error("--claude-code-version is an exact version")
    try:
        build(args.claude_code_version, args.tag)
    except (SetupError, subprocess.TimeoutExpired) as err:
        print(f"::error::model image: {err}", file=sys.stderr)
        return 1
    print(f"built {args.tag} with Claude Code {args.claude_code_version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
