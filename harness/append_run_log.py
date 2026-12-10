"""Append records to the outcome store's ledger repo, and read them back (S-GEN-029, S-GEN-031, S-DEVOPS-059).

The outcome store keeps its records about live work in a ledger repo: a private repo in
the installation's org, used only for its issue log (S-DEVOPS-059, S-GEN-010). One
`staff:log` issue per month, titled "Staff outcome store YYYY-MM", with one comment per
entry, each an atomic append (Assumptions item 26). Only the ledger writer app writes
there, from the `record` level (record.py, S-DEVOPS-060). Its bot login is not fixed in
code: every repo target names it with --writer, and only issues and comments by that
login are read back. Anything another account posts is ignored and counted.

When a month's issue nears the code host's per-issue comment cap, the next append opens
another issue with the same month title and label. Readers treat every same-title issue
as one log and order entries by comment creation time, then by record key (S-DEVOPS-060).
Write requests are paced, and a rate-limit response (403 or 429) is retried with a
bounded backoff; when the retries run out the append fails closed.

Every entry is validated against schemas/run-log-entry.schema.json and
redaction-checked before it is stored, and fails closed otherwise (S-SEC-004). Entries
survive the 90-day artifact expiry (S-DATA-007), can be deleted per run_id (S-DATA-008),
and appends never conflict. A local JSONL file is the other target, for tests and manual use.

CLI:
  append_run_log.py append (--record run-record.json | --entry entry.json) (--repo OWNER/NAME --writer LOGIN | --jsonl F)
  append_run_log.py export (--repo OWNER/NAME [--since YYYY-MM] | --comments-file F) --writer LOGIN --out log.jsonl
`gh` must be on PATH with GH_TOKEN set for --repo. --writer also reads STAFF_LEDGER_WRITER.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import time

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from common import HarnessError, load_json, run_main
from redact_check import scan

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemas", "run-log-entry.schema.json")
LOG_VERSION = 1
KINDS = ("agent_run", "verdict_update", "experience", "ops_event")
LOG_LABEL = "staff:log"
LOG_TITLE = "Staff outcome store {month}"
LOG_TITLE_RE = re.compile(r"^Staff outcome store [0-9]{4}-[0-9]{2}$")
WRITER_ENV = "STAFF_LEDGER_WRITER"
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?$")
MARKER = "<!-- staff-log:v1 -->"
BODY_RE = re.compile(re.escape(MARKER) + r"\n.*?\n```json\n(\{.*\})\n```\s*$", re.S)
ISSUE_BODY = (
    "Outcome store ledger for staff records (S-GEN-010, S-DEVOPS-059): run records, verdicts and experience "
    "records about live work. One comment per entry, written by the ledger writer app from the `record` job only "
    "(S-DEVOPS-060). Comments by any other account are ignored. Issues with the same title are one log. "
    "Do not comment here. See `docs/measurement.md` in the staff repo."
)
# The code host's per-issue comment cap. 2,500 is a conservative starting value; the append opens
# the month's next issue ROLLOVER_MARGIN comments before it, so parallel record jobs that read a
# stale count still land under it (S-DEVOPS-060 Pacing).
COMMENT_CAP = 2500
ROLLOVER_MARGIN = 100
ROLLOVER_AT = COMMENT_CAP - ROLLOVER_MARGIN
# Pacing (starting values): at least 1 s between write requests, as the code host asks for
# content-creating requests, and a bounded backoff on rate-limit responses. A secondary rate limit
# with no retry-after asks for at least a minute's wait, growing on repeats.
WRITE_INTERVAL_S = 1.0
BACKOFF_S = (60, 120, 240, 480)

_validators = {}


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validator(kind):
    if not _validators:
        defs = load_json(SCHEMA_PATH, "log_invalid")["$defs"]
        for k in KINDS:
            _validators[k] = Draft202012Validator({"$ref": f"#/$defs/{k}", "$defs": defs})
    return _validators[kind]


def schema_error(entry):
    """None if the entry is valid, else a short message naming the JSON path (never the value)."""
    if not isinstance(entry, dict):
        return "entry is not a JSON object"
    kind = entry.get("record_kind")
    if kind not in KINDS:
        return f"record_kind is not one of {', '.join(KINDS)}"
    err = best_match(_validator(kind).iter_errors(entry))
    if err is None:
        return None
    return f"/{'/'.join(str(p) for p in err.absolute_path)} fails '{err.validator}'"


def check(entry):
    """Fail closed unless the entry matches the schema and passes redaction (S-SEC-004)."""
    err = schema_error(entry)
    if err:
        raise HarnessError("log_invalid", err)
    hits = scan(entry)
    if hits:
        paths = ", ".join(f"{p} ({n})" for p, n in hits)
        raise HarnessError("redaction_hit", f"entry dropped, not stored (S-SEC-004): {paths}")
    return entry


def entry_from_record(record, logged_at=None):
    """A record as a log entry: the same fields plus log_version and logged_at.

    A record that already carries them (an entry from log_review.py) keeps its own values."""
    if not isinstance(record, dict):
        raise HarnessError("log_invalid", "run record is not a JSON object")
    return {"log_version": LOG_VERSION, "logged_at": logged_at or now(), **record}


def experience_key(entry):
    """The S-GEN-074 key (source, item_ref, class_code), as one canonical string."""
    return json.dumps([entry["source"], entry["item_ref"], entry["class_code"]], ensure_ascii=True,
                      separators=(",", ":"))


def record_key(entry):
    """The key readers count once and order by after the creation time (S-DEVOPS-060, S-GEN-075)."""
    kind = entry["record_kind"]
    if kind == "agent_run":
        return f"agent_run|{entry['run_id']}"
    if kind == "experience":
        return f"experience|{experience_key(entry)}"
    if kind == "ops_event":
        return f"ops_event|{entry['event']}|{entry['run_id']}"
    src = entry["source"].get("ref") or f"{entry['run_id']}|{entry['verdict_by']}|{entry['verdict_at']}"
    if entry["source"].get("item") is not None:
        src += f"|{entry['source']['item']}"       # a verdict line: (comment, item) (S-GEN-071 Keys)
    return f"verdict_update|{src}"


def render_body(entry):
    """The comment body for one entry. The JSON is compact and on one line."""
    head = f"`{entry['record_kind']}` `{entry.get('run_id') or 'unmatched'}`"
    return f"{MARKER}\n{head}\n```json\n{json.dumps(entry, ensure_ascii=True, sort_keys=True)}\n```\n"


def parse_body(body):
    """The entry in a log comment body, or None if the body is not a log entry."""
    m = BODY_RE.match((body or "").replace("\r\n", "\n"))
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def check_writer(login):
    """The ledger writer's bot login, required for every repo target and every export."""
    if not login or not LOGIN_RE.match(login):
        raise HarnessError("log_store_failed",
                           f"--writer (or {WRITER_ENV}) must name the ledger writer app's bot login")
    return login


# --- gh transport -------------------------------------------------------------

class RateLimited(Exception):
    """The code host answered 429, or 403 with a rate-limit message. Nothing was created."""


def _rate_limited(stderr):
    return bool(re.search(r"\b429\b", stderr)
                or (re.search(r"\b403\b", stderr) and re.search(r"rate limit|abuse", stderr, re.I)))


def gh(args, timeout=120):
    """Run `gh api` and return stdout. Raises RateLimited on a rate-limit response, fails closed
    with log_store_failed on anything else."""
    try:
        proc = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        raise HarnessError("log_store_failed", f"gh api {args[0] if args else ''} failed") from None
    if proc.returncode != 0:
        if _rate_limited(proc.stderr or ""):
            raise RateLimited()
        raise HarnessError("log_store_failed", f"gh api {args[0] if args else ''} failed")
    return proc.stdout


class Paced:
    """Wraps a `run` transport: at least `interval` seconds between write requests, and on a
    rate-limit response a retry after each wait in `backoff`, then fail closed (S-DEVOPS-060).

    Only rate-limit responses are retried: the code host created nothing, so a retry can't
    post an entry twice. Any other failure stops at once."""

    def __init__(self, run=gh, sleep=time.sleep, clock=time.monotonic, interval=WRITE_INTERVAL_S,
                 backoff=BACKOFF_S):
        self.run, self.sleep, self.clock = run, sleep, clock
        self.interval, self.backoff = interval, tuple(backoff)
        self.last_write = None
        self.retries = 0

    def _pace(self):
        if self.last_write is not None:
            wait = self.interval - (self.clock() - self.last_write)
            if wait > 0:
                self.sleep(wait)
        self.last_write = self.clock()

    def __call__(self, args):
        write = "-X" in args
        for wait in (*self.backoff, None):
            if write:
                self._pace()
            try:
                return self.run(args)
            except RateLimited:
                if wait is None:
                    break
                self.retries += 1
                print(f"::warning::rate limited by the code host; retrying in {wait}s")
                self.sleep(wait)
        raise HarnessError("log_store_failed",
                           f"rate limited {len(self.backoff) + 1} times in a row; stopped (S-DEVOPS-060)")


def _json_lines(text):
    try:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    except ValueError:
        raise HarnessError("log_store_failed", "gh api returned invalid JSON") from None


def log_issues(repo, writer, run=gh):
    """The store's issues, oldest first: labelled staff:log, opened by the writer, with the store title."""
    out = run(["--paginate", "--jq", ".[]", f"repos/{repo}/issues?labels={LOG_LABEL}&state=all&per_page=100"])
    issues = [i for i in _json_lines(out)
              if "pull_request" not in i and (i.get("user") or {}).get("login") == writer
              and LOG_TITLE_RE.match(i.get("title") or "")]
    return sorted(issues, key=lambda i: i["number"])


class Ledger:
    """The issue log of one ledger repo, as seen by its writer. Caches the issue list for the
    life of one job, and counts its own appends, so a long hand-off lists issues once."""

    def __init__(self, repo, writer, run=None, workdir=None):
        self.repo, self.writer = repo, check_writer(writer)
        self.run = run or Paced()
        self.workdir = workdir
        self._issues = None

    def issues(self):
        if self._issues is None:
            self._issues = log_issues(self.repo, self.writer, self.run)
        return self._issues

    def month_issues(self, month):
        title = LOG_TITLE.format(month=month)
        return [i for i in self.issues() if i["title"] == title]

    def target(self, month):
        """The issue the next entry for `month` goes to: the month's newest issue, or a new one when
        there is none or it holds ROLLOVER_AT comments. Two racing creates leave two issues with the
        same title; readers treat both as one log, so nothing is lost."""
        same = self.month_issues(month)
        if same and int(same[-1].get("comments") or 0) < ROLLOVER_AT:
            return same[-1]
        created = json.loads(self.run(["-X", "POST", f"repos/{self.repo}/issues",
                                       "-f", f"title={LOG_TITLE.format(month=month)}",
                                       "-f", f"body={ISSUE_BODY}", "-f", f"labels[]={LOG_LABEL}"]))
        if LOG_LABEL not in [lbl.get("name") for lbl in created.get("labels", [])]:
            raise HarnessError("log_store_failed", f"new store issue lacks the {LOG_LABEL} label; create the label first")
        issue = {"number": created["number"], "title": LOG_TITLE.format(month=month), "comments": 0,
                 "user": {"login": self.writer}}
        self.issues().append(issue)
        return issue

    def append(self, entry):
        """Post one entry as a comment on its month's current issue. Returns the comment URL."""
        issue = self.target(entry["logged_at"][:7])
        path = os.path.join(self.workdir or os.environ.get("RUNNER_TEMP") or ".", f"staff-log-{os.getpid()}.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render_body(entry))
        try:
            url = self.run(["-X", "POST", f"repos/{self.repo}/issues/{issue['number']}/comments",
                            "-F", f"body=@{path}", "--jq", ".html_url"]).strip()
        finally:
            os.remove(path)
        issue["comments"] = int(issue.get("comments") or 0) + 1
        return url

    def comments(self, since=None, month=None):
        """Comments of every store issue; of those from month `since` (YYYY-MM) on; or of `month` only."""
        out = []
        for issue in self.issues():
            m = issue["title"][-7:]
            if (since and m < since) or (month and m != month):
                continue
            text = self.run(["--paginate", "--jq", ".[]",
                             f"repos/{self.repo}/issues/{issue['number']}/comments?per_page=100"])
            out.extend(_json_lines(text))
        return out


def month_issue(repo, month, writer, run=gh):
    """The number of the issue the next entry for `month` (YYYY-MM) goes to, created if needed."""
    return Ledger(repo, writer, run).target(month)["number"]


def append_issue(repo, entry, writer, run=None, workdir=None):
    """Post one entry on this month's store issue. Returns the comment URL."""
    return Ledger(repo, writer, run, workdir).append(entry)


def append_jsonl(path, entry):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=True, sort_keys=True) + "\n")


def fetch_comments(repo, writer, run=None, since=None):
    """Comments of every store issue, or of those from month `since` (YYYY-MM) on."""
    return Ledger(repo, writer, run).comments(since=since)


# --- reading ------------------------------------------------------------------

def entries_from_comments(comments, writer):
    """(entries, counts). Keeps only valid entries posted by `writer`, ordered as one log: by the
    comment's creation time on the code host, then by record key (S-DEVOPS-060)."""
    check_writer(writer)
    kept, counts = [], {"kept": 0, "other_author": 0, "not_entry": 0, "invalid": 0, "edited": 0}
    for c in comments:
        if (c.get("user") or {}).get("login") != writer:
            counts["other_author"] += 1
            continue
        entry = parse_body(c.get("body"))
        if entry is None:
            counts["not_entry"] += 1
            continue
        if schema_error(entry):
            counts["invalid"] += 1
            continue
        if c.get("updated_at") and c.get("created_at") and c["updated_at"] != c["created_at"]:
            counts["edited"] += 1  # kept, but reported: only the human can edit a recorder comment
        kept.append((str(c.get("created_at") or ""), record_key(entry), entry))
        counts["kept"] += 1
    kept.sort(key=lambda t: (t[0], t[1]))
    return [e for _, _, e in kept], counts


def read_jsonl(path):
    """Entries from a JSONL file. A bad line fails closed with its line number."""
    entries = []
    try:
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    raise HarnessError("log_invalid", f"{path}:{n} is not JSON") from None
                err = schema_error(entry)
                if err:
                    raise HarnessError("log_invalid", f"{path}:{n} {err}")
                entries.append(entry)
    except OSError:
        raise HarnessError("log_invalid", f"cannot read {path}") from None
    return entries


# verdict_update source types keyed by their event (verdict_record.py, the router): readers keep the
# first-logged record per key (S-GEN-071 Keys).
FIRST_LOGGED_VERDICTS = {"label", "unlabel", "merge", "close", "reopen", "verdict_line", "digest_tick"}


def dedupe(entries):
    """One entry per record key: the latest logged per run and per `/review` source, since a re-run job
    may post twice; the first logged per event-keyed verdict (S-GEN-071) and per experience key
    (S-GEN-075). Keeps the order of `entries`."""
    order = {}
    latest = {}
    for i, e in enumerate(entries):
        key = record_key(e)
        order.setdefault(key, i)
        first = e["record_kind"] == "verdict_update" and e["source"]["type"] in FIRST_LOGGED_VERDICTS
        if key not in latest or (e["logged_at"] < latest[key]["logged_at"] if first
                                 else e["logged_at"] >= latest[key]["logged_at"]):
            latest[key] = e
    return [latest[k] for k in sorted(latest, key=order.get)]


def load_logs(paths):
    return dedupe([e for p in paths for e in read_jsonl(p)])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("append")
    src = a.add_mutually_exclusive_group(required=True)
    src.add_argument("--record", help="a run record from run_record.py")
    src.add_argument("--entry", help="a ready entry, e.g. from log_review.py")
    dst = a.add_mutually_exclusive_group(required=True)
    dst.add_argument("--repo", help="OWNER/NAME of the ledger repo (S-DEVOPS-059)")
    dst.add_argument("--jsonl", help="append to this local JSONL file instead")
    a.add_argument("--writer", default=os.environ.get(WRITER_ENV),
                   help="with --repo: the ledger writer app's bot login")
    x = sub.add_parser("export")
    xs = x.add_mutually_exclusive_group(required=True)
    xs.add_argument("--repo")
    xs.add_argument("--comments-file", help="a JSON array of issue comments, instead of gh api")
    x.add_argument("--since", help="with --repo: read only store issues from this month on, YYYY-MM")
    x.add_argument("--writer", default=os.environ.get(WRITER_ENV),
                   help="the ledger writer app's bot login, the only one whose issues and entries are trusted")
    x.add_argument("--out", required=True)
    args = ap.parse_args()

    if args.cmd == "append":
        if args.record:
            entry = entry_from_record(load_json(args.record, "log_invalid"))
        else:
            entry = load_json(args.entry, "log_invalid")
        check(entry)
        if args.repo:
            url = Ledger(args.repo, args.writer).append(entry)
            print(f"outcome store: {entry['record_kind']} {entry.get('run_id')} -> {url}")
        else:
            append_jsonl(args.jsonl, entry)
            print(f"outcome store: {entry['record_kind']} {entry.get('run_id')} -> {args.jsonl}")
    else:
        writer = check_writer(args.writer)
        comments = (load_json(args.comments_file, "log_invalid") if args.comments_file
                    else Ledger(args.repo, writer).comments(since=args.since))
        entries, counts = entries_from_comments(comments, writer)
        entries = dedupe(entries)
        with open(args.out, "w", encoding="utf-8") as fh:
            for e in entries:
                fh.write(json.dumps(e, ensure_ascii=True, sort_keys=True) + "\n")
        print("export: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + f"; {len(entries)} after dedupe")
        if counts["edited"]:
            print(f"::warning::{counts['edited']} store comment(s) were edited after posting")


if __name__ == "__main__":
    run_main(main)
