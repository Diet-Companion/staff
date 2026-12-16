"""Give a redraft or fix-up run its own previous draft, so it starts from those files.

The agent's latest draft comment on the ticket names its patch artifact (`developer-patch-<run>-<attempt>` or
`qa-patch-<run>-<attempt>`). The workflow downloads that run's validated output, and `attach` adds the draft's
files to the input file as `untrusted.previous_draft`: model output from an earlier run is untrusted data
like the rest of the input (S-SEC-001), and the input is redaction-checked again after this step.

  find    prints `<run>-<attempt>` for the latest draft comment of the agent's own App, or nothing.
  attach  adds {run_id, truncated, files: [{path, op, content}]} from that run's validated.json.

The Analyst and the Architect with a state comment (S-GEN-082, S-BA-060, S-ARCH-058) no longer read their
earlier drafts in the thread: the state names, for each draft, the run whose output holds it. A draft is a
requirement (the output's `requirements`) or an ARCH artifact (its `artifacts`: ADR, CMP, IF, QAS).
  state-runs    prints the run ids the state's drafts need, newest draft of each element, one per line.
  attach-state  adds `untrusted.previous_drafts` [{id, run_id, draft}] from <dir>/<run_id>/validated.json.
                When any of them is missing (the artifact expired or the download failed), it puts the
                whole-thread input (build_input.py --whole-out) in place instead, so the run reads the
                thread as before; without one it fails closed with artifact_missing. With --product-dir, a
                draft already merged (its newest revision entry, by date, source and reason, is in the
                element's file on main: requirements/<area>/ or architecture/) is left out: the run
                reads the merged file instead (S-BA-060, "each unmerged REQ draft"; S-ARCH-058).
"""
import argparse
import glob
import json
import os
import re

import yaml

from common import HarnessError, load_json, run_main, write_json

PATCH_RE = {"developer": re.compile(r"\bdeveloper-patch-(\d{1,20}-\d{1,4})\b"),
            "qa": re.compile(r"\bqa-patch-(\d{1,20}-\d{1,4})\b")}
APP_KINDS = {"developer": "developer_app", "qa": "qa_app"}
MAX_BYTES = 300_000  # a previous draft larger than this is attached as paths only
RUN_RE = re.compile(r"[0-9]{1,20}-[0-9]{1,4}")


def find(data, prefix):
    """The run id of the latest draft comment written by the agent's own App, or None."""
    kind = APP_KINDS[prefix]
    comments = ((data.get("untrusted") or {}).get("comments")) or []
    for c in reversed(comments):
        if c.get("author_kind") != kind:
            continue
        m = PATCH_RE[prefix].search(c.get("body") or "")
        if m:
            return m.group(1)
    return None


def attach(data, validated, run_id):
    files, size, truncated = [], 0, False
    for f in validated.get("proposed_files") or []:
        if not isinstance(f, dict) or not isinstance(f.get("path"), str):
            continue
        content = f.get("content")
        text = "".join(content) if isinstance(content, list) else (content if isinstance(content, str) else "")
        size += len(text.encode("utf-8"))
        if size > MAX_BYTES:
            truncated = True
            text = None
        entry = {"path": f["path"], "op": f.get("op"), "content": text}
        if isinstance(f.get("from"), str):
            entry["from"] = f["from"]  # a rename's old path, so the draft can be applied again
        files.append(entry)
    if not isinstance(data.get("untrusted"), dict):
        raise HarnessError("input_invalid", "the input has no untrusted section")
    data["untrusted"]["previous_draft"] = {"run_id": run_id, "truncated": truncated, "files": files}
    return data


def state_runs(facts):
    """{element id: run id} of the newest draft of each element the prior state names, in first-seen order."""
    newest = {}
    for d in ((facts.get("prior_state") or {}).get("drafts")) or []:
        for element in d.get("ids") or []:
            newest[element] = d.get("run_id")
    return {k: v for k, v in newest.items() if isinstance(v, str) and RUN_RE.fullmatch(v)}


REQ_ID = re.compile(r"REQ-[0-9]{3,}")
ARCH_ID = re.compile(r"(ADR|CMP|IF|QAS)-[0-9]{3,}")


def element_files(product_dir, element):
    """The element's file(s) on main: requirements/<area>/REQ-n.md, or architecture/**/<ID>.md."""
    if REQ_ID.fullmatch(element):
        return glob.glob(os.path.join(product_dir, "requirements", "*", f"{element}.md"))
    if ARCH_ID.fullmatch(element):
        return glob.glob(os.path.join(product_dir, "architecture", "**", f"{element}.md"), recursive=True)
    return []


def draft_of(validated, element):
    """The element's draft in one run's validated output: a requirement or an ARCH artifact, or None."""
    for r in (validated.get("requirements") or []) + (validated.get("artifacts") or []):
        if isinstance(r, dict) and r.get("id") == element:
            return r
    return None


def merged_on_main(product_dir, element, draft):
    """True when the draft's newest revision entry is already in the element's file on main."""
    if not product_dir or not isinstance(draft, dict):
        return False
    revisions = draft.get("revision") or []
    if not revisions:
        return False
    for path in element_files(product_dir, element)[:1]:
        try:
            with open(path, encoding="utf-8") as fh:
                front = fh.read().split("---\n", 2)[1]
            on_main = (yaml.safe_load(front) or {}).get("revision") or []
        except (OSError, IndexError, yaml.YAMLError):
            return False
        # The change text is often edited in review before the merge, so the entry is matched on its
        # date, source and reason, which review leaves alone.
        key = lambda e: (str(e.get("date")), e.get("source_ref"), e.get("reason")) if isinstance(e, dict) else None
        return key(revisions[-1]) in {key(e) for e in on_main}
    return False


def attach_state(data, facts, drafts_dir, whole=None, limit=None, product_dir=None):
    """(data, attached?) as attach-state describes."""
    found = []
    for element, run_id in state_runs(facts).items():
        path = os.path.join(drafts_dir, run_id, "validated.json")
        draft = None
        if os.path.isfile(path):
            draft = draft_of(load_json(path, "artifact_missing"), element)
        if draft is None:
            if whole is None:
                raise HarnessError("artifact_missing", f"the draft of {element} from run {run_id} is gone")
            return whole, False
        if not merged_on_main(product_dir, element, draft):
            found.append({"id": element, "run_id": run_id, "draft": draft})
    if not isinstance(data.get("untrusted"), dict):
        raise HarnessError("input_invalid", "the input has no untrusted section")
    data["untrusted"]["previous_drafts"] = found
    if limit is not None:
        size = len((json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        if size > limit:
            raise HarnessError("input_too_large", f"{size} bytes > {limit} with the earlier drafts")
    return data, True


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("--input", required=True)
    f.add_argument("--prefix", choices=sorted(PATCH_RE), required=True)
    a = sub.add_parser("attach")
    a.add_argument("--input", required=True)
    a.add_argument("--validated", required=True)
    a.add_argument("--run-id", required=True)
    r = sub.add_parser("state-runs")
    r.add_argument("--facts", required=True, help="build_input.py --facts-out")
    s = sub.add_parser("attach-state")
    s.add_argument("--input", required=True)
    s.add_argument("--facts", required=True)
    s.add_argument("--dir", required=True, help="one <run_id>/validated.json per downloaded artifact")
    s.add_argument("--whole", help="build_input.py --whole-out: the fallback input")
    s.add_argument("--max-bytes", type=int, help="the agent's input cap (build_input.MAX_BYTES_BY_AGENT)")
    s.add_argument("--product-dir", help="the product checkout on main: merged drafts are left out")
    args = ap.parse_args()
    if args.cmd == "state-runs":
        for run_id in dict.fromkeys(state_runs(load_json(args.facts, "input_invalid")).values()):
            print(run_id)
        return
    if args.cmd == "attach-state":
        whole = load_json(args.whole, "input_invalid") if args.whole and os.path.isfile(args.whole) else None
        data, attached = attach_state(load_json(args.input, "input_invalid"), load_json(args.facts, "input_invalid"),
                                      args.dir, whole, args.max_bytes, args.product_dir)
        write_json(args.input, data)
        print(f"earlier drafts: {len(data['untrusted'].get('previous_drafts') or [])} attached" if attached
              else "earlier drafts: an artifact is gone; reading the whole thread instead")
        return
    data = load_json(args.input, "input_invalid")
    if args.cmd == "find":
        run = find(data, args.prefix)
        if run:
            print(run)
        return
    if not re.fullmatch(r"\d{1,20}-\d{1,4}", args.run_id):
        raise HarnessError("input_invalid", "bad run id")
    write_json(args.input, attach(data, load_json(args.validated, "artifact_missing"), args.run_id))
    n = len(data["untrusted"]["previous_draft"]["files"])
    print(f"attached the previous draft {args.run_id}: {n} files")


if __name__ == "__main__":
    run_main(main)
