"""A finished Developer build over the line cap (S-DEV-047, S-DEV-010): drop its code, keep a too-big report. No model.

Runs after work_sandbox.py apply and before anything is tested, pushed or posted. When the run is a build (a feature ticket
that links ACs) and applied.json says the change is over the cap, it rewrites the validated output: `pr` and
`proposed_files` go, and `too_big` gets the ticket's ACs as one group with the measured lines (S-DEV-008). `size_over`
holds those lines, so the comment can say that a finished change was dropped. The run record keeps its status and gets the
refusal code `size_over` (S-DEV-046). Any other run is left as it is: the contract check stops those (S-DEV-010).

CLI: size_over.py --validated validated.json --meta dev-meta.json --applied applied.json --record run-record.json
Prints one line and writes `dropped=true|false` to GITHUB_OUTPUT.
"""
import argparse
import os

from common import HarnessError, load_json, run_main, write_json

CODE = "size_over"


def is_build(meta):
    """A run on a feature ticket, which links ACs: the one kind the start gate and the too-big rule cover."""
    return meta.get("ticket_kind") == "implement" and meta.get("work") == "feature"


def drop(data, meta, applied):
    """Whether the change was dropped; `data` is rewritten in place."""
    if not data.get("pr") or not is_build(meta) or not applied.get("over_cap"):
        return False
    acs, lines = meta["readiness"]["acs"], applied["lines_changed"]
    if not acs or not isinstance(lines, int):
        raise HarnessError("input_invalid", "a build needs its ACs and the measured lines")
    data.update(pr=None, proposed_files=[], too_big={"groups": [{"acs": acs, "changed_lines": lines}]}, size_over=lines)
    return True


def mark(record):
    record["refusal_codes"] = sorted({*(record.get("refusal_codes") or []), CODE})
    record["outcome"] = "too_big"
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--validated", "--meta", "--applied", "--record"):
        p.add_argument(name, required=True)
    args = p.parse_args()
    data = load_json(args.validated, "artifact_missing")
    dropped = drop(data, load_json(args.meta, "artifact_missing"), load_json(args.applied, "artifact_missing"))
    if dropped:
        write_json(args.record, mark(load_json(args.record, "record_failed")))
        write_json(args.validated, data)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"dropped={str(dropped).lower()}\n")
    print("the build is over the line cap: its code was dropped" if dropped else "the change stays")


if __name__ == "__main__":
    run_main(main)
