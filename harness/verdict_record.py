"""Verdict recorder (S-GEN-071). No model. Human-authored (S-GEN-025).

Turns the human's verdict events in the product repo into `verdict_update` records (S-GEN-029,
S-GEN-031) for the `record` job. Runs in the product repo's `staff-verdict-record` workflow,
`verdicts` job, with a read-only token: it reads the repo only through `gh api` GETs (experience
harvest's GhApi: paginated, backoff on rate limits and server errors, fail closed), never the
ledger. Records hold only refs, IDs, logins, fixed values and times; no issue or comment text is
ever kept (S-SEC-001). The records go to `record` only as a sealed hand-off (handoff.py seal,
producer `router`: this job stands in for the router's verdict path, S-DEVOPS-060 Callers).

Sources, each read from the repo's issue events (`GET /repos/{repo}/issues/events`), so the actor,
the account ID and the time are the event's own:
  label  a `labeled` event of a `verdict:*` label on an issue or PR. verdict:confirmed is recorded
         as `accepted` (S-BA-042: taken as is), verdict:rejected as `rejected`, verdict:duplicate
         and verdict:unclear as themselves. Any other `verdict:*` value is dropped. An `unlabeled`
         event is skipped and counted (`label_removed`): the ledger has no retraction yet.
  merge  a `merged` event of an agent PR (experience_harvest.PREFIXES, author = the identity that
         owns the prefix): `accepted` when every PR commit is the owning identity's and carries a
         Staff-Run-Id trailer, else `edited` (the human changed it before merging).
  close  a `closed` event of an agent PR that the close didn't merge: `rejected`.

Subject run (`run_id`, the run the verdict is on, S-GEN-029):
  - agent PR: the Staff-Run-Id trailer of its last commit that carries one and is the owning
    identity's, read per PR through the API (S-GEN-029). For a label, only commits committed at or
    before the label event count;
  - any other issue or PR: the run in the footer of the latest working-agent comment (an account
    of staff-product, staff-engineering or staff-qa in governance/identities.yml) posted at or
    before the event, as log_review.py's default run. Reviewer comments are not subject runs: the
    labels judge drafts (the label descriptions in the product repo).
  An event with no subject run is skipped and counted (`no_subject_run`), never recorded.

Actor check (S-GEN-071, S-DEVOPS-021): an event counts only when its actor's account ID is in
governance/operators.yml. Every other event is dropped and counted (`actor_not_operator`), never
recorded, so the digest can list it (S-GEN-063). The record step checks the login and the ID again.

Keys: one record per event, keyed by `source.ref`, the event's own URL (append_run_log.record_key).
A window covered twice gives the same keys; `record` skips keys already in this month's ledger
issues (S-DEVOPS-060 step 5, extended to these verdicts), and readers keep one entry per key.

Out of scope: the digest checkbox (S-GEN-071's third way: no digest issue exists yet), labelled
items (calibration items, labelled rules, assignment batches: S-GEN-068, -071), whose events and
values never come from the product repo and go only to the eval runner. This script refuses to
run on `staff-evals-private`, and never emits a label value for an item there.

Window: experience_harvest.compute_window (S-DEVOPS-061 rules): whole UTC days, oldest first, from
the day after the last covered day, at most 7 days per run, never past yesterday; an operator
dispatch sets the first and last day; the last covered day only moves forward. It is read from this
workflow's own `verdict-last-covered-day` artifact.

The hand-off ends with one `ops_event` `verdict_counts` record when the run covers a window: per
source, records, drops and skips by code. `record` adds its duplicate-key skips.

CLI:
  verdict_record.py last-covered --repo O/N [--workflow F] [--branch B] [--exclude-run ID]
  verdict_record.py run --repo O/N --mode schedule|dispatch --last-covered VALUE
      [--first-day D --last-day D] [--today D] --run-id ID --out-records F --out-counts F
      --out-last-covered F [--summary F] [--operators F] [--identities F] [--staff-root DIR]
"""
import argparse
import datetime as dt
import json
import os
import re

import experience_harvest as eh
from common import HarnessError, run_main
from contract import load_identities, load_operator_ids
from redact_check import scan

CHECK_NAME = "verdict-record"
CHECK_VERSION = "1"
WORKFLOW_FILE = "staff-verdict-record.yml"
ARTIFACT_NAME = "verdict-last-covered-day"
JOB_NAMES = ("verdicts", "record")      # a run is fully successful only when both succeeded
EVAL_REPO = "staff-evals-private"

SOURCES = ("label", "merge", "close")
LABEL_PREFIX = "verdict:"
# S-GEN-071 label values as the ledger stores them. confirmed = accepted (docs/measurement.md, S-BA-042).
LABEL_VERDICTS = {"confirmed": "accepted", "rejected": "rejected", "duplicate": "duplicate",
                  "unclear": "unclear"}
WORKING_IDENTITIES = eh.WORKING_IDENTITIES
FOOTER = re.compile(r"^Staff-Run-Id:[ \t]*([A-Za-z0-9][A-Za-z0-9._-]{0,63})[ \t]*$", re.M)
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
# Events with the same second as the merge are the merge's own close.
MERGE_CLOSE_SLACK = dt.timedelta(seconds=5)


def footer_run_id(body):
    """The run in a staff comment's footer (render_comment.footer), or None. Every footer line in
    the comment must name the same run; no other text is kept."""
    found = set(FOOTER.findall(body or ""))
    return found.pop() if len(found) == 1 else None


class Reader:
    """The recorder's view of the product repo: event metadata, account IDs, run IDs and times.
    Comment bodies and commit messages are reduced on read to their run IDs."""

    def __init__(self, api, repo):
        if not eh.REPO_RE.match(repo or ""):
            raise HarnessError("input_invalid", "repo is not OWNER/NAME")
        if repo.split("/", 1)[1] == EVAL_REPO:
            raise HarnessError("input_invalid", "labelled items are never recorded here (S-GEN-068, S-GEN-071)")
        self.api, self.repo = api, repo
        self._pulls, self._commits, self._comments = {}, {}, {}

    def events_since(self, since):
        """Issue and PR events created at or after `since`, from the repo's event list (newest
        first). The walk stops a day past `since`, so a slightly unordered page loses nothing."""
        stop_at = since - dt.timedelta(days=1)

        def older(e):
            ts = eh.parse_ts(e.get("created_at"))
            return ts is not None and ts < stop_at
        out = []
        for e in self.api.pages(f"repos/{self.repo}/issues/events", stop=older):
            issue, actor = e.get("issue") or {}, e.get("actor") or {}
            if not isinstance(e.get("id"), int) or not isinstance(issue.get("number"), int):
                continue
            out.append({
                "id": e["id"], "event": e.get("event"), "number": issue["number"],
                "is_pr": issue.get("pull_request") is not None,
                "actor": eh._account(actor), "login": actor.get("login") if isinstance(actor.get("login"), str) else None,
                "created_at": eh.parse_ts(e.get("created_at")),
                "label": (e.get("label") or {}).get("name") if isinstance(e.get("label"), dict) else None,
            })
        return out

    def pull(self, number):
        if number not in self._pulls:
            p = self.api.get(f"repos/{self.repo}/pulls/{number}")
            head = p.get("head") or {}
            self._pulls[number] = {
                "number": p.get("number"), "head_ref": head.get("ref") or "",
                "head_repo": ((head.get("repo") or {}).get("full_name")) or "",
                "author": eh._account(p.get("user")), "merged_at": eh.parse_ts(p.get("merged_at"))}
        return self._pulls[number]

    def pr_commits(self, number):
        """[{author, committed_at, run_id}] in the PR's commit order."""
        if number not in self._commits:
            self._commits[number] = [
                {"author": eh._account(c.get("author")),
                 "committed_at": eh.parse_ts(((c.get("commit") or {}).get("committer") or {}).get("date")),
                 "run_id": eh.trailer_run_id((c.get("commit") or {}).get("message"))}
                for c in self.api.pages(f"repos/{self.repo}/pulls/{number}/commits")]
        return self._commits[number]

    def comment_runs(self, number):
        """[{author, created_at, run_id}] for the item's comments that carry a footer run."""
        if number not in self._comments:
            out = []
            for c in self.api.pages(f"repos/{self.repo}/issues/{number}/comments"):
                run_id = footer_run_id(c.get("body"))
                if run_id is not None:
                    out.append({"author": eh._account(c.get("user")), "created_at": eh.parse_ts(c.get("created_at")),
                                "run_id": run_id})
            self._comments[number] = out
        return self._comments[number]


class Counts:
    """Per source: records, drops and skips by fixed code."""

    def __init__(self):
        self.sources = {s: {"records": 0, "dropped": {}, "skipped": {}} for s in SOURCES}

    def drop(self, source, reason):
        d = self.sources[source]["dropped"]
        d[reason] = d.get(reason, 0) + 1

    def skip(self, source, reason):
        d = self.sources[source]["skipped"]
        d[reason] = d.get(reason, 0) + 1

    def as_dict(self):
        return {s: {"records": v["records"], "dropped": dict(sorted(v["dropped"].items())),
                    "skipped": dict(sorted(v["skipped"].items()))} for s, v in self.sources.items()}


class Recorder:
    def __init__(self, reader, operators, identities, code_lists, run_id):
        if not eh.RUN_ID.match(run_id or ""):
            raise HarnessError("input_invalid", "run ID is not a run ID")
        if not operators:
            raise HarnessError("contract_invalid", "no operator account IDs (S-GEN-071)")
        self.reader, self.operators, self.identities, self.code_lists = reader, operators, identities, code_lists
        self.run_id = run_id
        self.working = set().union(*(identities.get(i, set()) for i in WORKING_IDENTITIES))
        self.counts = Counts()
        self.records = {}

    # refs and records

    def event_url(self, e):
        kind = "pull" if e["is_pr"] else "issues"
        return f"https://github.com/{self.reader.repo}/{kind}/{e['number']}#event-{e['id']}"

    def emit(self, source, e, verdict, run_id):
        record = {"record_kind": "verdict_update", "run_id": run_id,
                  "target_ref": f"{self.reader.repo}#{e['number']}", "human_verdict": verdict, "items": {},
                  "verdict_by": e["login"], "verdict_by_id": e["actor"], "verdict_at": eh.iso(e["created_at"]),
                  "source": {"type": source, "ref": self.event_url(e)}}
        if scan(record):
            self.counts.drop(source, "redaction_hit")
            return
        key = record["source"]["ref"]
        if key not in self.records:
            self.records[key] = record
            self.counts.sources[source]["records"] += 1

    def output(self):
        return [self.records[k] for k in sorted(self.records, key=lambda k: (self.records[k]["verdict_at"], k))]

    def counts_record(self):
        """The run's ops_event `verdict_counts`: per source, records and drops and skips by code.
        `record` adds the duplicate-key skips."""
        return {"record_kind": "ops_event", "event": "verdict_counts", "run_id": self.run_id,
                "check": {"name": CHECK_NAME, "version": CHECK_VERSION}, "sources": self.counts.as_dict()}

    # checks

    def actor_ok(self, source, e):
        """S-GEN-071 recorder actor check, by account ID. A drop is counted, never recorded."""
        if e["actor"] not in self.operators:
            self.counts.drop(source, "actor_not_operator")
            return False
        if not isinstance(e["login"], str) or not LOGIN.match(e["login"]):
            self.counts.drop(source, "actor_invalid")
            return False
        return True

    def owner(self, number):
        return eh.agent_pr_owner(self.reader.pull(number), self.reader.repo, self.identities, self.code_lists)

    def commit_run(self, owner, number, until=None):
        """(run of the PR's last owning-identity commit with a trailer, every commit is one)."""
        accounts = self.identities.get(owner[0], set())
        commits = [c for c in self.reader.pr_commits(number)
                   if until is None or (c["committed_at"] is not None and c["committed_at"] <= until)]
        own = [c for c in commits if c["author"] in accounts and c["run_id"]]
        return (own[-1]["run_id"] if own else None), bool(commits) and len(own) == len(commits)

    def comment_run(self, number, until):
        runs = [c for c in self.reader.comment_runs(number)
                if c["author"] in self.working and c["created_at"] is not None and c["created_at"] <= until]
        return max(runs, key=lambda c: c["created_at"])["run_id"] if runs else None

    # sources

    def run(self, first, last):
        if first is None:
            return []
        events = sorted((e for e in self.reader.events_since(eh.day_start(first))
                         if eh.in_window(e["created_at"], first, last)), key=lambda e: (e["created_at"], e["id"]))
        for e in events:
            if e["event"] in ("labeled", "unlabeled") and (e["label"] or "").startswith(LABEL_PREFIX):
                self.label(e)
            elif e["event"] == "merged" and e["is_pr"]:
                self.merge(e)
            elif e["event"] == "closed" and e["is_pr"]:
                self.close(e)
        return self.output()

    def label(self, e):
        src = "label"
        if e["event"] == "unlabeled":
            self.counts.skip(src, "label_removed")
            return
        verdict = LABEL_VERDICTS.get(e["label"][len(LABEL_PREFIX):])
        if verdict is None:
            self.counts.drop(src, "label_unknown")
            return
        if not self.actor_ok(src, e):
            return
        run_id = None
        if e["is_pr"]:
            owner = self.owner(e["number"])
            if isinstance(owner, tuple):
                run_id, _ = self.commit_run(owner, e["number"], until=e["created_at"])
        if run_id is None:
            run_id = self.comment_run(e["number"], e["created_at"])
        if run_id is None:
            self.counts.skip(src, "no_subject_run")
            return
        self.emit(src, e, verdict, run_id)

    def _agent_pr(self, src, e):
        owner = self.owner(e["number"])
        if owner is None:
            return None             # not an agent PR: not a verdict of this source
        if owner == "spoofed":
            self.counts.drop(src, "pr_author_unexpected")
            return None
        return owner

    def merge(self, e):
        src = "merge"
        owner = self._agent_pr(src, e)
        if owner is None or not self.actor_ok(src, e):
            return
        run_id, all_own = self.commit_run(owner, e["number"])
        if run_id is None:
            self.counts.skip(src, "no_subject_run")
            return
        self.emit(src, e, "accepted" if all_own else "edited", run_id)

    def close(self, e):
        src = "close"
        pull = self.reader.pull(e["number"])
        merged = pull["merged_at"]
        if merged is not None and abs(merged - e["created_at"]) <= MERGE_CLOSE_SLACK:
            return                  # the merge's own close; the `merged` event is the verdict
        owner = self._agent_pr(src, e)
        if owner is None or not self.actor_ok(src, e):
            return
        run_id, _ = self.commit_run(owner, e["number"])
        if run_id is None:
            self.counts.skip(src, "no_subject_run")
            return
        self.emit(src, e, "rejected", run_id)


# --- CLI --------------------------------------------------------------------------------------

def summary_markdown(counts):
    w = counts["window"]
    rows = "".join(f"| {s} | {v['records']} | {sum(v['dropped'].values())} | {sum(v['skipped'].values())} |\n"
                   for s, v in counts["sources"].items())
    drops = "".join(f"- {s}: {', '.join(f'{k} {n}' for k, n in {**v['dropped'], **v['skipped']}.items())}\n"
                    for s, v in counts["sources"].items() if v["dropped"] or v["skipped"])
    return ("### Verdict recorder (S-GEN-071)\n\nCounts only; no record content.\n\n"
            f"Window: {w['first_day'] or 'none'} to {w['last_day'] or 'none'} · last covered day: "
            f"{counts['last_covered_day'] or 'none'} · records: {counts['records']}\n\n"
            "| Source | Records | Dropped | Skipped |\n| --- | --- | --- | --- |\n" + rows
            + ("\n" + drops if drops else ""))


def cmd_run(args, api=None):
    today = eh.parse_day(args.today, "today") if args.today else dt.datetime.now(dt.timezone.utc).date()
    lc = args.last_covered if args.last_covered in ("none", "missing") else eh.parse_day(args.last_covered,
                                                                                          "last covered day")
    first_day = eh.parse_day(args.first_day, "first_day") if args.first_day else None
    last_day = eh.parse_day(args.last_day, "last_day") if args.last_day else None
    first, last, new_last = eh.compute_window(args.mode, today, lc, first_day, last_day)
    reader = Reader(api or eh.GhApi(), args.repo)
    rec = Recorder(reader, load_operator_ids(args.operators), load_identities(args.identities),
                   eh.CodeLists(args.staff_root), args.run_id)
    records = rec.run(first, last)
    handoff = records + ([rec.counts_record()] if first is not None else [])
    counts = {"window": {"first_day": first.isoformat() if first else None,
                         "last_day": last.isoformat() if last else None},
              "last_covered_day": new_last.isoformat() if new_last else None,
              "records": len(records), "handoff": len(handoff), "sources": rec.counts.as_dict()}
    eh.write_text(args.out_records, json.dumps(handoff, sort_keys=True) + "\n", 0o600)
    eh.write_text(args.out_counts, json.dumps(counts, sort_keys=True) + "\n")
    if new_last:
        eh.write_text(args.out_last_covered, new_last.isoformat() + "\n")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as fh:
            fh.write(summary_markdown(counts))
    print(f"verdict recorder: window {counts['window']['first_day']}..{counts['window']['last_day']}, "
          f"{len(records)} record(s), {reader.api.calls} API call(s)")
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lc = sub.add_parser("last-covered")
    lc.add_argument("--repo", required=True)
    lc.add_argument("--workflow", default=WORKFLOW_FILE)
    lc.add_argument("--branch", default="main")
    lc.add_argument("--exclude-run", default=None)
    r = sub.add_parser("run")
    r.add_argument("--repo", required=True)
    r.add_argument("--mode", required=True, choices=["schedule", "dispatch"])
    r.add_argument("--last-covered", required=True, help="YYYY-MM-DD, none or missing")
    r.add_argument("--first-day")
    r.add_argument("--last-day")
    r.add_argument("--today", help="UTC date; default: now")
    r.add_argument("--run-id", required=True)
    r.add_argument("--out-records", required=True)
    r.add_argument("--out-counts", required=True)
    r.add_argument("--out-last-covered", required=True)
    r.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    r.add_argument("--operators", default=eh.OPERATORS_PATH)
    r.add_argument("--identities", default=eh.IDENTITIES_PATH)
    r.add_argument("--staff-root", default=eh.STAFF_ROOT)
    args = ap.parse_args()
    if args.cmd == "last-covered":
        print(eh.last_covered(eh.GhApi(), args.repo, args.workflow, args.branch, args.exclude_run,
                              artifact=ARTIFACT_NAME, job_names=JOB_NAMES))
    else:
        cmd_run(args)


if __name__ == "__main__":
    run_main(main)
