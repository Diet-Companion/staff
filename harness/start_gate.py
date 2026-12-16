"""The start gate of a Developer build (S-DEV-051, S-GEN-085): may the model start on this ticket? No model.

First it sorts the run (S-DEV-047):
  - other work (`dev:fix`, `dev:bootstrap`, or an operator's `kind: refactor`) has no start gate, so it starts;
  - a build whose ticket has an open PR is a fix-up. It starts only while the ticket has the version its PR was built
    from (`ticket_changed`);
  - a build whose PR merged never starts again (`taken`).

Any other build is checked:
  0. ready (S-DEV-007): dev_bundle.py's readiness check names no blocker (`not_ready`). Its blockers go to
     --comment-out, for the one comment a hold posts;
  1. the approved version, outside list mode: `dev:implement` is on the ticket, an operator applied it last, and neither
     title nor body changed since. In list mode (a `ticket-writer` stage for the area, S-GEN-084): the latest approved list
     on the feature's ticket names this ticket (`not_listed`) at the version it has now, the list's comment is unedited
     (`list_edited`), and every ticket it comes after has merged (`not_in_order`). Either way, an approval older than the
     area's last switch to or from list mode has lapsed (`approval_lapsed`);
  2. the review: the latest ticket review that counts holds no open blocker;
  3. what an operator may say on the ticket, in an unedited comment:
     - `verdict <finding_id>: rejected` releases that blocker, also in a later review while the sources it cites read the
       same (S-BA-069). The latest verdict on a blocker stands, so a later `confirmed` closes it again;
     - `go ahead`, alone on its line, releases condition 2 as it stood then. It stops counting when the ticket or a
       source in scope changes after it, and a blocker first posted after it still holds.

Times have a precision of one second, and an edit or change in the same second counts as later: the gate then holds.
Anything it can't read is a hold too (`check_error`). It posts nothing and prints only fixed words.

Not checked here: a ticket whose PR was closed, or whose last run left nothing, needs an operator's comment or label before
it runs again (held tickets, S-DEV-047). Without a router every start is one of those. Nor are the open-PR limit (S-DEV-024)
and a ticket that continues the feature's ticket (S-GEN-082).

The result file: {"start", "reasons", "go_ahead", "ticket", "ticket_version", "open_blockers", "waiting_for"}. The outputs
`start`, `reasons` and `ticket_version` go to GITHUB_OUTPUT: the run compares the version with the ticket it gives the
model, so the model sees exactly the text that was checked.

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
from build_input import dev_ticket_kind
from code_map import load_code_map
from contract import load_areas, load_identities, load_operator_ids, load_operators, load_stages
from dev_bundle import bundle
from dev_contract_check import BLOCK_RE
from render_comment import esc
from ticket_plan import TICKET_BLOCK, approved, blocks
from ticket_review import counts, review_blocks, ticket_area, ticket_version
from verdict_record import VERDICT_LINE

LABEL = "dev:implement"
GO_AHEAD = "go ahead"
STAGES = ".staff/stages.yml"
REASONS = ("taken", "not_ready", "not_listed", "not_approved", "list_edited", "edited_after_approval", "approval_lapsed",
           "not_in_order", "no_review", "open_blocker", "ticket_changed", "check_error")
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


def approval_holds(issue, events, operator_ids, changed_at, switched_at=None):
    """Outside list mode: the operator's label approves the version the ticket has then (S-GEN-085)."""
    applied = [e for e in events if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == LABEL]
    if not applied or LABEL not in [x["name"] for x in issue["labels"]]:
        return ["not_approved"]
    latest = max(applied, key=lambda e: e["created_at"])
    if (latest.get("actor") or {}).get("id") not in operator_ids:
        return ["not_approved"]
    if changed_at and changed_at >= latest["created_at"]:
        return ["edited_after_approval"]
    return ["approval_lapsed"] if switched_at and switched_at >= latest["created_at"] else []


def list_holds(issue, version, *, repo, app_ids, operator_ids, switched_at, comments_of, merged):
    """In list mode, the approved list on the feature's ticket decides (S-DEV-051). `comments_of(n)` reads a ticket's
    comments, `merged(n)` says whether its build merged. The ticket names its feature itself, so only the app's own count."""
    named = [str(b.get("feature")).rpartition("#") for b in blocks(TICKET_BLOCK, issue.get("body"))]
    if (issue.get("user") or {}).get("id") not in app_ids or len(named) != 1 or named[0][0] != repo or not named[0][2].isdecimal():
        return ["not_listed"]
    comments = comments_of(int(named[0][2]))
    plan, edited, at = approved(comments, app_ids, operator_lines(comments, operator_ids))
    if plan is None:
        return ["not_approved"]
    steps = [s for s in plan["steps"] if s["ticket"] == issue["number"]]
    if len(steps) != 1:
        return ["not_listed"]
    checks = {"list_edited": edited, "edited_after_approval": steps[0]["version"] != version,
              "approval_lapsed": bool(switched_at) and switched_at >= at, "not_in_order": not all(merged(n) for n in steps[0]["after"])}
    return [reason for reason, holds in checks.items() if holds]


def last_change(events, body_edited_at):
    """When the title or body last changed after the ticket was opened, or None."""
    return max([e["created_at"] for e in events if e.get("event") == "renamed"] + ([body_edited_at] if body_edited_at else []),
               default=None)


def is_build(issue, operators):
    """A ticket that links ACs (S-DEV-047): `dev:implement`, unless its operator says it is a refactor."""
    return dev_ticket_kind(issue) == "implement" and readiness_of(issue, operators)["work"] != "refactor"


def readiness_of(issue, operators, product_dir=None, areas=(), code_map=None, app_ids=()):
    """dev_bundle.py's view of a `dev:implement` ticket (S-DEV-007)."""
    by_operator = str((issue.get("user") or {}).get("login", "")).lower() in operators
    data = {"run": {"ticket_kind": "implement"},
            "untrusted": {"issue": {"author_is_operator": by_operator,
                                    "author_is_ticket_writer": (issue.get("user") or {}).get("id") in app_ids, "title": issue.get("title"), "body": issue.get("body")}}}
    return bundle(data, product_dir or "/nonexistent", code_map or {"areas": {}}, areas)["developer"]


def decide(issue, events, comments, body_edited_at, *, product_dir, areas, stages, operator_ids, reviewer_ids, scope_at,
           repo="", app_ids=(), switched_at=lambda area: None, comments_of=None, merged=None):
    title, body = issue.get("title") or "", issue.get("body") or ""
    if "pull_request" in issue or issue.get("state") != "open":
        raise HarnessError("input_invalid", "the target is not an open ticket")
    version, changed_at = ticket_version(title, body), last_change(events, body_edited_at)
    area = ticket_area(selection.load_records(product_dir), body, areas)
    if area in stages.get("ticket-writer", {}):
        reasons = list_holds(issue, version, repo=repo, app_ids=app_ids, operator_ids=operator_ids, switched_at=switched_at(area),
                             comments_of=comments_of, merged=merged)
    else:
        reasons = approval_holds(issue, events, operator_ids, changed_at, switched_at(area))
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


def list_mode_switch(product_dir):
    """switched_at(area): when the branch last gave the area a `ticket-writer` stage or took it away, or None."""
    def at(area):
        git, newer = ["git", "-C", product_dir], None
        try:
            log = subprocess.run([*git, "log", "--first-parent", "--format=%H %ct", "--", STAGES], check=True, capture_output=True,
                                 text=True, timeout=60).stdout.splitlines()
            for line in [*log, None]:
                on = False                                                    # before the file existed
                if line:
                    sha, _, seconds = line.partition(" ")
                    tree = subprocess.run([*git, "ls-tree", "--name-only", sha, STAGES], check=True, capture_output=True, text=True, timeout=60)
                    if tree.stdout.strip():
                        text = subprocess.run([*git, "show", f"{sha}:{STAGES}"], check=True, capture_output=True, timeout=60).stdout
                        with tempfile.NamedTemporaryFile() as tmp:
                            tmp.write(text)
                            tmp.flush()
                            on = area in load_stages(tmp.name).get("ticket-writer", {})
                if newer and newer[0] != on:
                    return datetime.datetime.fromtimestamp(newer[1], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                newer = (on, int(seconds)) if line else None
        except (OSError, subprocess.SubprocessError):
            raise HarnessError("input_fetch_failed", "the product's history could not be read") from None
        return None
    return at


def body_edit_time(repo, number):
    owner, name = repo.split("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={EDITED}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"n={number}"]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120).stdout
        return json.loads(out)["data"]["repository"]["issue"]["lastEditedAt"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise HarnessError("input_fetch_failed", "the ticket's edit time could not be read") from None


def sort_run(issue, pulls, operators):
    """The result for a run that needs no start gate, or None for a build that does."""
    if not is_build(issue, operators):
        return {"start": True, "reasons": [], "go_ahead": False, "ticket_version": None, "open_blockers": []}
    still_open = [p for p in pulls if p.get("state") == "open"]
    if still_open:
        return fixup(issue, still_open[0].get("body") or "")
    if any(p.get("merged_at") for p in pulls):
        return {"start": False, "reasons": ["taken"], "go_ahead": False, "ticket_version": None, "open_blockers": []}
    return None


def waiting_comment(blockers):
    """The one comment of S-DEV-007. The blockers are harness text with IDs from the ticket."""
    return "\n".join(["This ticket is waiting (S-DEV-007), so the Developer didn't start:", "",
                      *(f"- {esc(b)}" for b in blockers), "",
                      "When that is solved, comment `/developer` to check it again."]) + "\n"


def run(args):
    base, operators = f"repos/{args.repo}/issues/{args.issue}", load_operators(args.operators)

    def pulls_of(number):
        head = f"{args.repo.split('/')[0]}:agent/developer/{int(number)}"
        return gh_json(f"repos/{args.repo}/pulls?state=all&per_page=100&head={head}", paginate=True)

    sorted_run = sort_run(gh_json(base), pulls_of(args.issue), operators)
    if sorted_run is not None:
        return sorted_run
    edited = body_edit_time(args.repo, args.issue)
    events = gh_json(f"{base}/events?per_page=100", paginate=True)
    comments = gh_json(f"{base}/comments?per_page=100", paginate=True)
    issue = gh_json(base)
    if body_edit_time(args.repo, args.issue) != edited:
        raise HarnessError("input_invalid", "the ticket changed while it was read")
    areas, identities = load_areas(args.areas), load_identities(args.identities)
    app_ids = identities.get("staff-planning", set())
    result = decide(
        issue, events, comments, edited, product_dir=args.product_dir, areas=areas, stages=load_stages(args.stages),
        operator_ids=load_operator_ids(args.operators), reviewer_ids=identities["staff-review"],
        scope_at=scope_before(args.product_dir, issue.get("title") or "", issue.get("body") or "", areas),
        repo=args.repo, app_ids=app_ids, switched_at=list_mode_switch(args.product_dir),
        comments_of=lambda n: gh_json(f"repos/{args.repo}/issues/{n}/comments?per_page=100", paginate=True),
        merged=lambda n: any(p.get("merged_at") for p in pulls_of(n)))
    code_map = load_code_map(os.path.join(args.product_dir, ".staff", "code.yml"), args.code_map_schema)
    ready = readiness_of(issue, operators, args.product_dir, areas, code_map, app_ids)["readiness"]
    if ready["status"] != "ready":
        result.update(start=False, reasons=["not_ready"] + result["reasons"], waiting_for=ready["blockers"])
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
    p.add_argument("--code-map-schema", required=True)
    p.add_argument("--comment-out", help="write the waiting comment here, when the ticket isn't ready")
    args = p.parse_args()
    try:
        result = run(args)
    except (HarnessError, KeyError, TypeError, ValueError, AttributeError, OSError) as e:
        print(f"::warning::the start gate could not decide: {e.reason if isinstance(e, HarnessError) else type(e).__name__}")
        result = {"start": False, "reasons": ["check_error"], "go_ahead": False, "ticket_version": None, "open_blockers": []}
    result = {**result, "ticket": f"{args.repo}#{args.issue}", "waiting_for": result.get("waiting_for", [])}
    if args.comment_out and result["waiting_for"]:
        with open(args.comment_out, "w", encoding="utf-8") as fh:
            fh.write(waiting_comment(result["waiting_for"]))
    write_json(args.out, result)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"start={str(result['start']).lower()}\nreasons={','.join(result['reasons'])}\n"
                     f"ticket_version={result['ticket_version'] or ''}\n")
    print(f"start={str(result['start']).lower()} reasons={','.join(result['reasons']) or 'none'} go_ahead={str(result['go_ahead']).lower()}")


if __name__ == "__main__":
    run_main(main)
