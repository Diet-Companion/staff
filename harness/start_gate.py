"""The start gate of a Developer build (S-DEV-051, S-GEN-085): may the model start on this ticket? No model.

Read after dev_bundle.py's readiness check (S-DEV-007) and the workflow's own checks of open PRs. It covers:
  1. the approved version, outside list mode: `dev:implement` is on the ticket, an operator applied it last, and neither
     title nor body changed since. A ticket of an area in list mode is held (`list_mode`), as there is no ticket writer
     yet;
  2. the review: the latest ticket review that counts holds no open blocker;
  3. what an operator may say on the ticket, in an unedited comment:
     - `verdict <finding_id>: rejected` releases that blocker, also in a later review while the sources it cites read the
       same (S-BA-069). The latest verdict on a blocker stands, so a later `confirmed` closes it again;
     - `go ahead`, alone on its line, releases condition 2 as it stood then. It stops counting when the ticket or a
       source in scope changes after it, and a blocker first posted after it still holds.

A fix-up of a build's open PR (--pr-body) has no start gate. It runs only while the ticket still has the version its PR was
built from (`ticket_changed`, S-DEV-047), so the checks above are skipped for it.

Times have a precision of one second, and an edit or change in the same second counts as later: the gate then holds.
Anything it can't read is a hold too (`check_error`). It posts nothing and prints only fixed words.

The result file: {"start", "reasons", "go_ahead", "ticket", "ticket_version", "open_blockers"}. `--issue-out` gets the
ticket as the gate read it, so the model sees exactly the text that was checked.

GH_TOKEN must be set for `gh`. --product-dir must be a full clone, because `go ahead` is compared with the sources of its
time.
"""
import argparse
import base64
import datetime
import json
import os
import subprocess
import tempfile

import review_selection as selection
from build_review_input import gh_json
from common import HarnessError, run_main, write_json
from contract import load_areas, load_identities, load_operator_ids, load_stages
from dev_contract_check import BLOCK_RE
from ticket_review import counts, review_blocks, ticket_area, ticket_version
from verdict_record import VERDICT_LINE

LABEL = "dev:implement"
GO_AHEAD = "go ahead"
REASONS = ("list_mode", "not_approved", "edited_after_approval", "no_review", "open_blocker", "ticket_changed", "check_error")
EDITED = "query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){issue(number:$n){lastEditedAt}}}"


def sources(product_dir, title, body, areas):
    """({ID: hash} of the review's scope, the same with the constraints it gets as context)."""
    records = selection.load_records(product_dir)
    chosen = selection.select(product_dir, ticket_area(records, body, areas), title, body, records)
    scope = selection.hashes(chosen)
    return scope, {**{c["id"]: selection.digest(c) for c in chosen["context"]["constraints"]}, **scope}


def by_source(known):
    """An interface goes by its ID without the version: the hash alone says whether it reads the same (S-ARCH-062)."""
    return {i.split("@")[0]: rev for i, rev in known.items()}


def revision(known, cited):
    """The hash of the source a cited ID belongs to, or None when the reader didn't have it."""
    cited = cited.split("@")[0]
    return known.get(cited) or (known.get(cited.split("/")[0]) if "/C-" in cited else None)


def same_finding(finding):
    return finding["checklist_id"], frozenset(c.split("@")[0] for c in finding["cited_ids"])


def operator_lines(comments, operator_ids):
    """[(posted at, line)] of every unedited comment by an operator, oldest first."""
    return [(c["created_at"], line.strip()) for c in comments
            if (c.get("user") or {}).get("id") in operator_ids and (c.get("user") or {}).get("type") == "User"
            and c["created_at"] == c["updated_at"]
            for line in (c.get("body") or "").splitlines()]


def judged(blocks, lines, known, current, finding):
    """The latest verdict on this blocker that still holds, or None."""
    value = None
    for at, line in lines:
        m = VERDICT_LINE.match(line)
        if not m:
            continue
        block, found = next(((b, f) for posted, b in reversed(blocks) if posted <= at
                             for f in b["findings"] if f["id"] == m.group(1)), (None, None))
        if found is None or same_finding(found) != same_finding(finding):
            continue
        read = by_source({r["id"]: r["rev"] for r in block["read"]})
        if block is current or all(revision(read, c) and revision(read, c) == revision(known, c) for c in found["cited_ids"]):
            value = m.group(2)
    return value


def review_holds(version, scope, known, comments, reviewer_ids, operator_ids, changed_at, scope_at):
    """(reasons, open blocker IDs, whether `go ahead` released them). `scope_at(time)` is the scope's hashes then."""
    blocks, lines = review_blocks(comments, reviewer_ids), operator_lines(comments, operator_ids)
    known = by_source(known)
    current = next((b for _, b in reversed(blocks) if counts(b, version, scope)), None)
    blockers = [f for f in (current or {"findings": []})["findings"]
                if f["severity"] == "blocker" and judged(blocks, lines, known, current, f) != "rejected"]
    reasons = ["no_review"] if current is None else ["open_blocker"] if blockers else []
    line = max((at for at, text in lines if text.lower() == GO_AHEAD), default=None)
    if not reasons or line is None or (changed_at and changed_at >= line):
        return reasons, [f["id"] for f in blockers], False
    then = by_source(scope_at(line))
    if any(then.get(i) != rev for i, rev in by_source(scope).items()):
        return reasons, [f["id"] for f in blockers], False
    earlier = {same_finding(f) for posted, b in blocks if posted <= line for f in b["findings"] if f["severity"] == "blocker"}
    blockers = [f for f in blockers if same_finding(f) not in earlier]
    return (["open_blocker"] if blockers else []), [f["id"] for f in blockers], not blockers


def approval_holds(issue, events, operator_ids, changed_at):
    """Outside list mode: the operator's label approves the version the ticket has then (S-GEN-085)."""
    applied = [e for e in events if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == LABEL]
    if not applied or LABEL not in [x["name"] for x in issue["labels"]]:
        return ["not_approved"]
    latest = max(applied, key=lambda e: e["created_at"])
    if (latest.get("actor") or {}).get("id") not in operator_ids:
        return ["not_approved"]
    return ["edited_after_approval"] if changed_at and changed_at >= latest["created_at"] else []


def last_change(events, body_edited_at):
    """When the title or body last changed after the ticket was opened, or None."""
    return max([e["created_at"] for e in events if e.get("event") == "renamed"] + ([body_edited_at] if body_edited_at else []),
               default=None)


def decide(issue, events, comments, body_edited_at, *, product_dir, areas, stages, operator_ids, reviewer_ids, scope_at):
    title, body = issue.get("title") or "", issue.get("body") or ""
    if "pull_request" in issue or issue.get("state") != "open":
        raise HarnessError("input_invalid", "the target is not an open ticket")
    version, changed_at = ticket_version(title, body), last_change(events, body_edited_at)
    area = ticket_area(selection.load_records(product_dir), body, areas)
    reasons = ["list_mode"] if area in stages.get("ticket-writer", {}) else approval_holds(issue, events, operator_ids, changed_at)
    scope, known = sources(product_dir, title, body, areas)
    held, blockers, released = review_holds(version, scope, known, comments, reviewer_ids, operator_ids, changed_at, scope_at)
    reasons += held
    return {"start": not reasons, "reasons": reasons, "go_ahead": released, "ticket_version": version, "open_blockers": blockers}


def fixup(issue, pr_body):
    """A fix-up keeps the approved text (S-DEV-047): the ticket still has the version in its PR's block."""
    if "pull_request" in issue or issue.get("state") != "open":
        raise HarnessError("input_invalid", "the target is not an open ticket")
    found = BLOCK_RE.findall(pr_body)
    if len(found) != 1:
        raise HarnessError("input_invalid", "the PR holds no single PR block")
    built = json.loads(base64.b64decode(found[0], validate=True)).get("ticket_version")
    version = ticket_version(issue.get("title"), issue.get("body"))
    reasons = [] if built == version else ["ticket_changed"]
    return {"start": not reasons, "reasons": reasons, "go_ahead": False, "ticket_version": version, "open_blockers": []}


def scope_before(product_dir, title, body, areas):
    """scope_at(time) from the clone's history: the sources as of the last commit on the branch before that second."""
    def at(moment):
        before = datetime.datetime.strptime(moment, "%Y-%m-%dT%H:%M:%SZ") - datetime.timedelta(seconds=1)
        git = ["git", "-C", product_dir]
        try:
            shallow = subprocess.run([*git, "rev-parse", "--is-shallow-repository"], check=True, capture_output=True, text=True, timeout=60)
            if shallow.stdout.strip() != "false":
                raise HarnessError("input_invalid", "the product is not a full clone")
            sha = subprocess.run([*git, "rev-list", "-1", "--first-parent", f"--before={before.isoformat()}Z", "HEAD"],
                                 check=True, capture_output=True, text=True, timeout=60).stdout.strip()
            if not sha:
                return {}
            with tempfile.TemporaryDirectory() as tmp:
                tar = subprocess.run([*git, "archive", sha], check=True, capture_output=True, timeout=120).stdout
                subprocess.run(["tar", "-x", "-C", tmp], input=tar, check=True, capture_output=True, timeout=120)
                return sources(tmp, title, body, areas)[0]
        except HarnessError as e:
            if e.reason == "nothing_to_review":                             # the ticket's ACs didn't exist yet
                return {}
            raise
        except (OSError, subprocess.SubprocessError):
            raise HarnessError("input_fetch_failed", "the product's history could not be read") from None
    return at


def body_edit_time(repo, number):
    owner, name = repo.split("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={EDITED}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"n={number}"]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120).stdout
        return json.loads(out)["data"]["repository"]["issue"]["lastEditedAt"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise HarnessError("input_fetch_failed", "the ticket's edit time could not be read") from None


def run(args):
    base = f"repos/{args.repo}/issues/{args.issue}"
    if args.pr_body:
        with open(args.pr_body, encoding="utf-8") as fh:
            body = fh.read()
        issue = gh_json(base)
        result = fixup(issue, body)
        if args.issue_out and result["start"]:
            write_json(args.issue_out, issue)
        return result
    edited = body_edit_time(args.repo, args.issue)
    events = gh_json(f"{base}/events?per_page=100", paginate=True)
    comments = gh_json(f"{base}/comments?per_page=100", paginate=True)
    issue = gh_json(base)
    if body_edit_time(args.repo, args.issue) != edited:
        raise HarnessError("input_invalid", "the ticket changed while it was read")
    areas = load_areas(args.areas)
    result = decide(
        issue, events, comments, edited, product_dir=args.product_dir, areas=areas, stages=load_stages(args.stages),
        operator_ids=load_operator_ids(args.operators), reviewer_ids=load_identities(args.identities)["staff-review"],
        scope_at=scope_before(args.product_dir, issue.get("title") or "", issue.get("body") or "", areas))
    if args.issue_out and result["start"]:
        write_json(args.issue_out, issue)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--product-dir", required=True, help="a full clone of the product at the run's base commit")
    p.add_argument("--operators", required=True, help="staff governance/operators.yml")
    p.add_argument("--identities", required=True, help="staff governance/identities.yml")
    p.add_argument("--areas", required=True, help="product .staff/areas.yml")
    p.add_argument("--stages", required=True, help="product .staff/stages.yml")
    p.add_argument("--out", required=True)
    p.add_argument("--issue-out")
    p.add_argument("--pr-body", help="a fix-up round: the body of the ticket's open PR, as a file")
    args = p.parse_args()
    try:
        result = run(args)
    except (HarnessError, KeyError, TypeError, ValueError, AttributeError, OSError) as e:
        print(f"::warning::the start gate could not decide: {e.reason if isinstance(e, HarnessError) else type(e).__name__}")
        result = {"start": False, "reasons": ["check_error"], "go_ahead": False, "ticket_version": None, "open_blockers": []}
    result["ticket"] = f"{args.repo}#{args.issue}"
    write_json(args.out, result)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"start={str(result['start']).lower()}\nreasons={','.join(result['reasons'])}\n")
    print(f"start={str(result['start']).lower()} reasons={','.join(result['reasons']) or 'none'} go_ahead={str(result['go_ahead']).lower()}")


if __name__ == "__main__":
    run_main(main)
