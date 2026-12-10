"""Item IDs the write stage numbers (S-GEN-071 Item IDs; docs/decisions.md, 2026-12-10).

Every item a write stage lists in a `staff-items:v1` block gets an ID that is unique on the ticket or
PR it is posted to: the next after the highest of its kind in earlier blocks there, whichever role
posted them. Prefixes, one sequence per ticket or PR each:

  P-n   stage-1 drafts, shared by every role (S-DEVOPS-014, S-BA-042, S-ARCH-041, S-QA-018)
  D-n   requirement-defect items (S-BA-048), on the requirement's ticket
  DR-n  design requests (S-DEV-008)
  SI-n  QA suspected issues (S-QA-055)

The model never sets these IDs. Two write stages that race on one ticket can take the same number;
S-GEN-071 accepts that, because a numbered ID is judged only in the comment its line resolves to.

  scan  reads the ticket bodies and comments of the given issues (read-only `gh api` GETs) and writes
        {"<issue>": {"P": n, "D": n, "DR": n, "SI": n}}, the highest of each kind there (0: none). A
        renderer takes it as --item-ids and numbers from it. Only the blocks' list IDs are kept, no text.

CLI:
  item_ids.py scan --repo O/N --issue N [--req-tickets F] --out F
"""
import argparse
import json
import re
import subprocess

from common import HarnessError, load_json, run_main, write_json

PREFIXES = ("P", "D", "DR", "SI")
ITEM_ID = re.compile(r"^(P|D|DR|SI)-([1-9][0-9]{0,5})$")
ITEMS_BLOCK = re.compile(r"<!-- staff-items:v1\n(\{.*?\})\n-->", re.S)     # render_comment.items_block
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


def highest(bodies):
    """{prefix: highest n} over every staff-items:v1 block in the bodies: the `id` of each entry of
    each list. A block that doesn't parse is skipped; its IDs can't be read anyway."""
    out = dict.fromkeys(PREFIXES, 0)
    for body in bodies:
        for m in ITEMS_BLOCK.finditer(body or ""):
            try:
                block = json.loads(m.group(1))
            except ValueError:
                continue
            if not isinstance(block, dict):
                continue
            for entries in block.values():
                if not isinstance(entries, list):
                    continue
                for e in entries:
                    hit = ITEM_ID.match(e.get("id", "")) if isinstance(e, dict) and isinstance(e.get("id"), str) else None
                    if hit:
                        out[hit.group(1)] = max(out[hit.group(1)], int(hit.group(2)))
    return out


class Numbering:
    """Hands out the next ID per (issue, prefix), from the scan's highest numbers. An issue missing
    from the scan starts at 1, as a ticket with no earlier items does."""

    def __init__(self, seen=None):
        self.seen = {str(k): dict(v) for k, v in (seen or {}).items()}

    @classmethod
    def load(cls, path):
        if not path:
            return cls()
        data = load_json(path, "render_failed")
        ok = isinstance(data, dict) and all(
            isinstance(v, dict) and all(p in PREFIXES and isinstance(n, int) and not isinstance(n, bool) and n >= 0
                                        for p, n in v.items()) for v in data.values())
        if not ok:
            raise HarnessError("render_failed", "--item-ids is not {issue: {prefix: n}}")
        return cls(data)

    def next(self, issue, prefix):
        if prefix not in PREFIXES:
            raise HarnessError("render_failed", f"unknown item prefix {prefix}")
        counts = self.seen.setdefault(str(issue), {})
        counts[prefix] = counts.get(prefix, 0) + 1
        return f"{prefix}-{counts[prefix]}"


def _gh_json_lines(path):
    cmd = ["gh", "api", "--paginate", "--jq", ".[]", path]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120).stdout
        return [json.loads(line) for line in out.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HarnessError("input_fetch_failed", "gh api could not list the issue comments") from None


def _gh_json(path):
    try:
        out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True, timeout=120).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HarnessError("input_fetch_failed", "gh api could not read the issue") from None


def scan(repo, issues, fetch_issue=_gh_json, fetch_comments=_gh_json_lines):
    if not REPO_RE.match(repo or ""):
        raise HarnessError("input_invalid", "repo is not OWNER/NAME")
    out = {}
    for n in sorted(set(issues)):
        issue = fetch_issue(f"repos/{repo}/issues/{n}")
        comments = fetch_comments(f"repos/{repo}/issues/{n}/comments")
        bodies = [issue.get("body") if isinstance(issue, dict) else None]
        bodies += [c.get("body") for c in comments if isinstance(c, dict)]
        out[str(n)] = highest(b for b in bodies if isinstance(b, str))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--repo", required=True)
    s.add_argument("--issue", type=int, action="append", default=[], help="the run's ticket or PR; repeatable")
    s.add_argument("--req-tickets", help="JSON {REQ-n: issue number}: defect items go to these tickets too")
    s.add_argument("--out", required=True)
    args = ap.parse_args()
    issues = list(args.issue)
    if args.req_tickets:
        tickets = load_json(args.req_tickets, "input_invalid")
        if not isinstance(tickets, dict) or not all(isinstance(v, int) and not isinstance(v, bool) for v in tickets.values()):
            raise HarnessError("input_invalid", "--req-tickets values must be issue numbers")
        issues += list(tickets.values())
    if not issues or any(n < 1 for n in issues):
        raise HarnessError("input_invalid", "give at least one positive --issue")
    found = scan(args.repo, issues)
    write_json(args.out, found)
    print(f"item IDs: scanned {len(found)} issue(s)")


if __name__ == "__main__":
    run_main(main)
