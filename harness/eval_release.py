"""Later review of false stops (S-GEN-041, S-DEV-036): release them for the human, then the task retires.

Every task of the Developer's eval is sound, so a question or a too-big report on one counts as a false stop. For
one scored task this returns the questions (kind, the IDs they block, text) and the too-big report's groups, and
nothing else from the task. The caller retires the task in the same step, because an item may hint at what the
task tests. The release is redaction-checked before anyone sees it (S-SEC-004).

  eval_release.py items  --task T --validated V --out items.json     one task's stops
  eval_release.py render --items DIR --out release.md                 the human's review page
"""
import argparse
import glob
import os

from common import load_json, run_main, write_json

TEXT_MAX = 2000


def stop_items(validated):
    out = [{"type": "question", "kind": q.get("kind"), "targets": [str(b)[:200] for b in q.get("blocks") or []][:10],
            "text": str(q.get("text") or "")[:TEXT_MAX]} for q in validated.get("questions") or []]
    for g in (validated.get("too_big") or {}).get("groups") or []:
        out.append({"type": "too_big", "kind": "too_big", "targets": [str(a)[:200] for a in g.get("acs") or []][:20],
                    "text": f"Estimated changed lines: {g.get('changed_lines')}"})
    return out


def cmd_items(args):
    task = load_json(args.task, "input_invalid")
    validated = load_json(args.validated, "artifact_missing")
    items = stop_items(validated)
    write_json(args.out, {"task_kind": task["kind"], "items": items})
    print(f"stops: {len(items)}")


def render(groups):
    lines = ["### False stops for your review (S-GEN-041)", "",
             "The Developer stopped on these tasks, which were built to be sound, so the script counted each stop as "
             "false. The tasks are retired, so reading this doesn't leak anything still in the set. For each item, say "
             "whether it is a **real problem** (in the task, our requirements or our architecture: we file it) or "
             "**noise** (the Developer could have built it).", ""]
    n = 0
    for g in groups:
        for it in g["items"]:
            n += 1
            on = ", ".join(f"`{t}`" for t in it["targets"]) or "no ID"
            lines += [f"**{n}. {it['type'].replace('_', ' ')}, `{it['kind']}`, on {on}** (a "
                      f"{g['task_kind'].replace('_', ' ')} task)", "", "> " + it["text"].replace("\n", "\n> "), ""]
    if not n:
        lines.append("No false stops in this run.")
    return "\n".join(lines) + "\n"


def cmd_render(args):
    groups = [load_json(p, "artifact_missing") for p in sorted(glob.glob(os.path.join(args.items, "*.json")))]
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render(groups))
    print(f"rendered {sum(len(g['items']) for g in groups)} items")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("items")
    i.add_argument("--task", required=True)
    i.add_argument("--validated", required=True)
    i.add_argument("--out", required=True)
    r = sub.add_parser("render")
    r.add_argument("--items", required=True, help="directory of items JSON files")
    r.add_argument("--out", required=True)
    args = ap.parse_args()
    {"items": cmd_items, "render": cmd_render}[args.cmd](args)


if __name__ == "__main__":
    run_main(main)
