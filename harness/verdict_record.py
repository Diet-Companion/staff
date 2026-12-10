"""Verdict recorder (S-GEN-071). No model. Human-authored (S-GEN-025).

Turns the human's verdict events in the product repo into `verdict_update` records (S-GEN-029,
S-GEN-031) for the `record` job. Runs in the product repo's `staff-verdict-record` workflow,
`verdicts` job, with a read-only token: it reads the repo only through `gh api` GETs (a copy of the
experience harvest's GhApi: paginated, backoff on rate limits and server errors, fail closed),
never the ledger. It imports nothing from experience_harvest.py, so a harvest-only change stays an
eval-free patch (S-GEN-022); the shared pieces are copied below and marked. Records hold only refs, IDs, logins, fixed values and times; no issue or comment text is
ever kept (S-SEC-001). The records go to `record` only as a sealed hand-off (handoff.py seal,
producer `router`: this job stands in for the router's verdict path, S-DEVOPS-060 Callers).

Sources, each read from the repo's issue events (`GET /repos/{repo}/issues/events`), so the actor,
the account ID and the time are the event's own:
  label  a `labeled` event of a `verdict:*` label on an issue or PR. verdict:confirmed is recorded
         as `accepted` (S-BA-042: taken as is), verdict:rejected as `rejected`, verdict:duplicate
         and verdict:unclear as themselves. Any other `verdict:*` value is dropped. An operator's
         `unlabeled` event is a `label_removed` record (source type `unlabel`, counted under
         `label`) naming the label: it withdraws the latest earlier application of that label on
         the same issue or PR (S-GEN-071), named in `withdraws` by that application's own event
         URL, and carries the run that application judged. A removal whose application was never
         recorded (none found, or not an operator's) is skipped and counted.
  merge  a `merged` event of an agent PR (the harvest's PREFIXES, author = the identity that
         owns the prefix): `edited` when the PR holds a human commit, one authored by an account
         in operators.yml other than a merge commit that only brings in the base branch (an
         "Update branch" merge); otherwise `accepted`. Commits by any other account, agent or
         bot, are neither (S-GEN-071).
  close  a `closed` event of an agent PR that the close didn't merge: `rejected`.
  reopen a `reopened` event of an agent PR: `reopened`, which withdraws the close (S-GEN-071).
  verdict_line  a line holding only `verdict <item_id>: <value>` or `verdict review: <value>` in an
         operator comment created in the window (S-GEN-071 Verdict lines); value confirmed (stored
         as `accepted`), rejected, duplicate or unclear; a line with another value is dropped and
         counted (`value_unknown`). One record per (comment, item) key, or (comment, `review`),
         with the comment's last line for it. It resolves to the latest staff post on the same
         issue or PR, created before the comment, whose block lists the ID: a staff-review:v1
         block's `findings[].id` (staff-review account), or a staff-items:v1 block's
         `defect_items`, `design_requests`, `drafts` or `suspected_issues` `[].id` (working-agent
         accounts; the item's own body counts as a post). `review` resolves to the latest
         staff-review block. The judged run is that block's `run_id`; the record carries
         `item_ref` [issue ref, item ID] and `resolved_ref`, the resolved post's URL. Lines in a
         comment edited by the time they are read (GraphQL `lastEditedAt`) are dropped and counted
         (`comment_edited`); the operator posts a new line instead. An `M-n` line names a mutant in
         a CI-app gate comment, which resolves to no staff comment (S-QA-053): skipped and counted
         under its own source, `qa_gate_sample`.

Subject run (`run_id`, the run the verdict is on, S-GEN-029, S-GEN-071 Run judged):
  - agent PR: the Staff-Run-Id trailer of its last commit that carries one and is the owning
    identity's, read per PR through the API (S-GEN-029). "Last" goes by when a commit reached the
    PR, never by its own date (DEVOPS Assumptions item 41): when every such commit names one run,
    no arrival data is needed; otherwise a commit arrived when the earliest `pull_request`
    workflow run on it or on a later commit of the PR was created, and the latest arrival wins
    (the PR's commit order breaks ties). For a label, only commits that arrived at or before the
    label count. Differing runs with an undatable commit: skipped, `arrival_unknown`;
  - any other issue or PR: the run that the write stage names in the latest working-agent post (an
    account of staff-product, staff-engineering or staff-qa in governance/identities.yml) at or
    before the event: the item's own body when a working agent opened it, or a later comment. The
    run is the `run_id` of the post's staff-items:v1 block, else its footer; a post whose block and
    footer disagree, or that names no run, gives none (`latest_post_without_run`). Staff-review and
    check comments are never subject runs: a label judges a run's whole output (S-GEN-071).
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

Window: a copy of the harvest's compute_window (S-DEVOPS-061 rules): whole UTC days, oldest first, from
the day after the last covered day, at most 7 days per run, never past yesterday; an operator
dispatch sets the first and last day; the last covered day only moves forward. It is read from this
workflow's own `verdict-last-covered-day` artifact.

Rate budget (S-DEVOPS-060 Reads and token): the poll shares the installation's hourly limit with the
router, so it works day by day, oldest first, and reads `rate_limit` before each day (that read
costs nothing). When the remaining hourly budget of the REST (`core`) or GraphQL resource falls
below half of its limit, it stops after its last whole day, which becomes its last covered day; the
rest of the window waits for the next night. A run stopped before its first day covers nothing and
keeps the last covered day.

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
import io
import json
import os
import re
import subprocess
import time
import zipfile

from common import HarnessError, run_main
from contract import load_identities, load_operator_ids
from redact_check import scan

HERE = os.path.dirname(os.path.abspath(__file__))
STAFF_ROOT = os.path.dirname(HERE)
OPERATORS_PATH = os.path.join(STAFF_ROOT, "governance", "operators.yml")
IDENTITIES_PATH = os.path.join(STAFF_ROOT, "governance", "identities.yml")
CHECK_NAME = "verdict-record"
CHECK_VERSION = "5"     # 5: day by day, stops on the hourly rate budget
                        # 4: verdict lines
                        # 3: arrival order, ticket bodies, block run_id
                        # 2: label removals and reopens recorded; edited = an operator commit (S-GEN-071)
WORKFLOW_FILE = "staff-verdict-record.yml"
ARTIFACT_NAME = "verdict-last-covered-day"
JOB_NAMES = ("verdicts", "record")      # a run is fully successful only when both succeeded
EVAL_REPO = "staff-evals-private"

SOURCES = ("label", "merge", "close", "reopen", "verdict_line", "qa_gate_sample")
LABEL_PREFIX = "verdict:"
# S-GEN-071 label values as the ledger stores them. confirmed = accepted (docs/measurement.md, S-BA-042).
LABEL_VERDICTS = {"confirmed": "accepted", "rejected": "rejected", "duplicate": "duplicate",
                  "unclear": "unclear"}
FOOTER = re.compile(r"^Staff-Run-Id:[ \t]*([A-Za-z0-9][A-Za-z0-9._-]{0,63})[ \t]*$", re.M)
ITEMS_BLOCK = re.compile(r"<!-- staff-items:v1\n(\{.*?\})\n-->", re.S)       # render_comment.items_block
REVIEW_BLOCK = re.compile(r"<!-- staff-review:v1\n(\{.*?\})\n-->", re.S)     # render_review.machine_block
# Verdict lines (S-GEN-071): `verdict <item_id>: <value>`; the value is the last `: ` token.
VERDICT_LINE = re.compile(r"^verdict (\S.*): (\S+)$")
ITEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.:/#?=&%+@()~,|-]{0,199}$")    # the ledger's key_part
MUTANT_ID = re.compile(r"^M-[0-9]{1,6}$")
REVIEW_ITEM = "review"
ITEM_LISTS = ("defect_items", "design_requests", "drafts", "suspected_issues")   # staff-items:v1 lists by `id`
NODE_ID = re.compile(r"^[A-Za-z0-9_=-]{1,100}$")
IDENTITY_REVIEW = "staff-review"
ARRIVAL_UNKNOWN = "arrival_unknown"     # candidates name different runs and a commit's arrival can't be read
NO_RUN_IN_POST = "latest_post_without_run"
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
BUDGET_RESOURCES = ("core", "graphql")   # the REST and GraphQL hourly limits the poll spends
# Events with the same second as the merge are the merge's own close.
MERGE_CLOSE_SLACK = dt.timedelta(seconds=5)


# --- copied from experience_harvest.py --------------------------------------------------------
# Copied, not imported: S-GEN-022 keeps a harvest-only change an eval-free patch only while no other
# staff-core code imports the harvest check's files. Keep these in step with the harvest by hand: the
# window rules (S-DEVOPS-061), the read-only client, the trailer rule (S-GEN-029), the agent branch
# prefixes (S-DEVOPS-019) and the last-covered-day artifact. Only the workflow, artifact and job names
# differ (above).

MAX_DAYS = 7                           # starting value (docs/decisions.md, 2026-12-05), as the harvest
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
TRAILER = re.compile(r"^Staff-Run-Id:[ \t]*(\S+)[ \t]*$")
ARTIFACT_FILE = "last-covered-day.txt"
# Branch prefixes (S-DEVOPS-019): (pattern, identity, agent or None for the captured group).
PREFIXES = [
    (re.compile(r"^agent/analyst/."), "staff-product", "analyst"),
    (re.compile(r"^agent/knowledge-drafting/."), "staff-product", "knowledge-drafting"),
    (re.compile(r"^agent/architect/."), "staff-engineering", "architect"),
    (re.compile(r"^agent/arch-upkeep/."), "staff-engineering", "arch-upkeep"),
    (re.compile(r"^agent/developer/."), "staff-engineering", "developer"),
    (re.compile(r"^agent/dev-upkeep/."), "staff-engineering", "dev-upkeep"),
    (re.compile(r"^agent/devops/."), "staff-engineering", "devops"),
    (re.compile(r"^agent/ci-upkeep/."), "staff-engineering", "ci-upkeep"),
    (re.compile(r"^agent/(test-gen-[a-z]+)/."), "staff-qa", None),
    (re.compile(r"^agent/ci-healer/."), "staff-qa", "ci-healer"),
    (re.compile(r"^agent/exploratory/."), "staff-qa", "exploratory"),
]
WORKING_IDENTITIES = ("staff-product", "staff-engineering", "staff-qa")


def parse_day(text, what="day"):
    if not isinstance(text, str) or not DATE_RE.match(text):
        raise HarnessError("window_invalid", f"{what} is not YYYY-MM-DD")
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise HarnessError("window_invalid", f"{what} is not a calendar date") from None


def parse_ts(text):
    """A code-host timestamp as an aware UTC datetime, or None."""
    if not isinstance(text, str):
        return None
    try:
        return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def day_start(day):
    return dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)


def iso(ts):
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_window(mode, today, last_covered, first_day=None, last_day=None):
    """(first, last, new_last_covered). first/last are None when there is nothing to cover.

    last_covered: a date, "none" (no fully successful run yet) or "missing" (a fully successful
    run exists but its artifact can't be read)."""
    yesterday = today - dt.timedelta(days=1)
    old = last_covered if isinstance(last_covered, dt.date) else None
    if mode == "schedule":
        if last_covered == "missing":
            raise HarnessError("artifact_missing",
                               "the last fully successful run has no readable last-covered-day artifact; "
                               "an operator dispatch sets the range (S-DEVOPS-061)")
        first = old + dt.timedelta(days=1) if old else yesterday
        last = min(first + dt.timedelta(days=MAX_DAYS - 1), yesterday)
        if first > last:
            return None, None, old
        return first, last, last
    if mode != "dispatch":
        raise HarnessError("window_invalid", "mode is schedule or dispatch")
    if first_day is None or last_day is None:
        raise HarnessError("window_invalid", "a dispatch sets first_day and last_day")
    if first_day > last_day:
        raise HarnessError("window_invalid", "first_day is after last_day")
    if first_day > yesterday:
        raise HarnessError("window_invalid", "the range starts after yesterday")
    last = min(last_day, first_day + dt.timedelta(days=MAX_DAYS - 1), yesterday)
    return first_day, last, max(old, last) if old else last


def in_window(ts, first, last):
    return ts is not None and first <= ts.date() <= last


RETRYABLE = re.compile(r"(?i)rate limit|secondary rate|abuse|HTTP 5[0-9][0-9]|timed out|timeout|"
                       r"connection reset|EOF")


def _gh(args):
    proc = subprocess.run(["gh", *args], capture_output=True, timeout=120)
    return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace")


class GhApi:
    """Read-only `gh api` GETs with the token in GH_TOKEN. Paginates with page/per_page, backs
    off on rate limits and server errors, and fails closed (input_fetch_failed) on anything else.
    Error details never include response bodies."""

    PER_PAGE = 100
    MAX_PAGES = 100

    def __init__(self, run=_gh, sleep=time.sleep, retries=5, base_delay=2.0):
        self.run, self.sleep, self.retries, self.base_delay = run, sleep, retries, base_delay
        self.calls = 0

    def _call(self, args, what):
        for attempt in range(self.retries + 1):
            self.calls += 1
            code, out, err = self.run(args)
            if code == 0:
                return out
            if attempt < self.retries and RETRYABLE.search(err or ""):
                self.sleep(min(60.0, self.base_delay * 2 ** attempt))
                continue
            break
        raise HarnessError("input_fetch_failed", f"{what} failed")

    def raw(self, path, params=None):
        args = ["api", "-X", "GET", path, "-H", "Accept: application/vnd.github+json"]
        for key, value in (params or {}).items():
            args += ["-f", f"{key}={value}"]
        return self._call(args, f"GET {path.split('?')[0]}")

    def graphql(self, query, strings=None, ints=None):
        """A read-only GraphQL query (`gh api graphql`, a POST that changes nothing). Fails closed
        on any error in the response."""
        args = ["api", "graphql", "-f", f"query={query}"]
        for key, value in (strings or {}).items():
            args += ["-f", f"{key}={value}"]
        for key, value in (ints or {}).items():
            args += ["-F", f"{key}={int(value)}"]
        try:
            data = json.loads(self._call(args, "GraphQL query"))
        except ValueError:
            raise HarnessError("input_fetch_failed", "GraphQL query returned no JSON") from None
        if not isinstance(data, dict) or data.get("errors") or not isinstance(data.get("data"), dict):
            raise HarnessError("input_fetch_failed", "GraphQL query returned errors")
        return data["data"]

    def get(self, path, params=None):
        try:
            return json.loads(self.raw(path, params))
        except ValueError:
            raise HarnessError("input_fetch_failed", f"GET {path} returned no JSON") from None

    def pages(self, path, params=None, key=None, stop=None):
        """Every item over all pages. `key` names the list in an object response; `stop(item)`
        ends the walk early (for lists sorted newest first)."""
        out = []
        for page in range(1, self.MAX_PAGES + 1):
            data = self.get(path, {**(params or {}), "per_page": self.PER_PAGE, "page": page})
            items = data.get(key) if key and isinstance(data, dict) else data
            if not isinstance(items, list):
                raise HarnessError("input_fetch_failed", f"GET {path} returned no list")
            for item in items:
                if stop and stop(item):
                    return out
                out.append(item)
            if len(items) < self.PER_PAGE:
                return out
        raise HarnessError("input_fetch_failed", f"GET {path}: more than {self.MAX_PAGES} pages")


def _account(user):
    return user.get("id") if isinstance(user, dict) and isinstance(user.get("id"), int) else None


def trailer_run_id(message):
    """The Staff-Run-Id trailer of a commit message (S-GEN-029), or None. Only the last paragraph
    holds trailers, and exactly one valid value must be there."""
    paras = [p for p in re.split(r"\n[ \t]*\n", (message or "").strip()) if p.strip()]
    if not paras:
        return None
    found = [m.group(1) for m in (TRAILER.match(l) for l in paras[-1].splitlines()) if m]
    return found[0] if len(found) == 1 and RUN_ID.match(found[0]) else None


def plugin_agents(staff_root=STAFF_ROOT):
    """{identity: set of agents} from the working plugins' code lists in this staff checkout
    (the harvest's CodeLists.agents)."""
    out = {}
    for plugin in WORKING_IDENTITIES:
        path = os.path.join(staff_root, "plugins", plugin, "schemas", "code-lists.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                out[plugin] = set(json.load(fh).get("agents") or [])
    return out


def agent_pr_owner(pull, repo, identities, agents):
    """(identity, agent) when the PR is an agent PR (S-DEVOPS-061): its head branch is under an
    agent/* prefix and its author is the identity owning that prefix. "spoofed" when the branch
    is under a prefix but the author or head repo isn't; None for any other PR. (The harvest's
    Harvest.prefix_owner.)"""
    for rx, identity, agent in PREFIXES:
        m = rx.match(pull["head_ref"])
        if not m:
            continue
        agent = agent or m.group(1)
        if (pull["head_repo"] != repo or pull["author"] not in identities.get(identity, set())
                or agent not in agents.get(identity, set())):
            return "spoofed"
        return identity, agent
    return None


def last_covered(api, repo, workflow=WORKFLOW_FILE, branch="main", exclude_run=None):
    """The date in the artifact of the last fully successful run, "none", or "missing"."""
    if not REPO_RE.match(repo or ""):
        raise HarnessError("input_invalid", "repo is not OWNER/NAME")
    runs = api.pages(f"repos/{repo}/actions/workflows/{workflow}/runs",
                     {"branch": branch, "status": "success"}, key="workflow_runs")
    for run in sorted(runs, key=lambda r: (r.get("created_at") or "", r.get("id") or 0), reverse=True):
        if str(run.get("id")) == str(exclude_run) or run.get("path") != f".github/workflows/{workflow}" \
                or run.get("event") not in ("schedule", "workflow_dispatch") or run.get("head_branch") != branch:
            continue
        jobs = api.pages(f"repos/{repo}/actions/runs/{run['id']}/jobs", key="jobs")
        conclusions = {j.get("name"): j.get("conclusion") for j in jobs}
        if any(conclusions.get(name) != "success" for name in JOB_NAMES):
            continue
        return _artifact_date(api, repo, run["id"])
    return "none"


def _artifact_date(api, repo, run_id):
    try:
        arts = [a for a in api.pages(f"repos/{repo}/actions/runs/{run_id}/artifacts", key="artifacts")
                if a.get("name") == ARTIFACT_NAME and not a.get("expired")]
        if len(arts) != 1 or not isinstance(arts[0].get("id"), int) or (arts[0].get("size_in_bytes") or 0) > 4096:
            return "missing"
        data = api.raw(f"repos/{repo}/actions/artifacts/{arts[0]['id']}/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) != 1 or infos[0].filename != ARTIFACT_FILE or infos[0].file_size > 64:
                return "missing"
            text = zf.read(infos[0]).decode("ascii").strip()
        parse_day(text)
        return text
    except (HarnessError, zipfile.BadZipFile, UnicodeDecodeError, OSError, ValueError):
        return "missing"


def write_text(path, text, mode=0o644):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


# --- reader ------------------------------------------------------------------------------------

def footer_run_id(body):
    """The run in a staff comment's footer (render_comment.footer), or None. Every footer line in
    the comment must name the same run; no other text is kept."""
    found = set(FOOTER.findall(body or ""))
    return found.pop() if len(found) == 1 else None


def _blocks(rx, body):
    """Every block of a kind as a dict; a block that doesn't parse as an object is None."""
    out = []
    for m in rx.finditer(body or ""):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            data = None
        out.append(data if isinstance(data, dict) else None)
    return out


def block_items(body, rx, lists):
    """(run_id, item IDs) of a post's blocks of one kind, or None when it has none, a block doesn't
    parse, or its blocks name no run or different runs."""
    blocks = _blocks(rx, body)
    if not blocks or None in blocks:
        return None
    runs = {b.get("run_id") for b in blocks}
    run_id = runs.pop() if len(runs) == 1 else None
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        return None
    ids = set()
    for b in blocks:
        for field in lists:
            for entry in (b.get(field) if isinstance(b.get(field), list) else []):
                if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                    ids.add(entry["id"])
    return run_id, ids


def verdict_lines(body):
    """[(item ID, value)] for lines holding only `verdict <item_id>: <value>`, in line order. Nothing
    else is kept."""
    out = []
    for line in (body or "").splitlines():
        m = VERDICT_LINE.match(line.strip())
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def post_run_id(body):
    """The run the write stage names in a post (S-DEV-039): its staff-items:v1 block's `run_id`,
    else its footer. None when neither names one or the two disagree."""
    block_runs = set()
    for m in ITEMS_BLOCK.finditer(body or ""):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            return None
        run_id = data.get("run_id") if isinstance(data, dict) else None
        if not isinstance(run_id, str) or not RUN_ID.match(run_id):
            return None
        block_runs.add(run_id)
    footer = footer_run_id(body)
    if len(block_runs) > 1 or (block_runs and footer is not None and footer not in block_runs):
        return None
    return block_runs.pop() if block_runs else footer


class Reader:
    """The recorder's view of the product repo: event metadata, account IDs, run IDs and times.
    Comment bodies and commit messages are reduced on read to their run IDs."""

    def __init__(self, api, repo):
        if not REPO_RE.match(repo or ""):
            raise HarnessError("input_invalid", "repo is not OWNER/NAME")
        if repo.split("/", 1)[1] == EVAL_REPO:
            raise HarnessError("input_invalid", "labelled items are never recorded here (S-GEN-068, S-GEN-071)")
        self.api, self.repo = api, repo
        self._pulls, self._commits, self._comments, self._issue_events, self._on_base = {}, {}, {}, {}, {}
        self._pushes, self._urls = {}, {}

    def events_since(self, since):
        """Issue and PR events created at or after `since`, from the repo's event list (newest
        first). The walk stops a day past `since`, so a slightly unordered page loses nothing."""
        stop_at = since - dt.timedelta(days=1)

        def older(e):
            ts = parse_ts(e.get("created_at"))
            return ts is not None and ts < stop_at
        out = []
        for e in self.api.pages(f"repos/{self.repo}/issues/events", stop=older):
            issue, actor = e.get("issue") or {}, e.get("actor") or {}
            if not isinstance(e.get("id"), int) or not isinstance(issue.get("number"), int):
                continue
            out.append({
                "id": e["id"], "event": e.get("event"), "number": issue["number"],
                "is_pr": issue.get("pull_request") is not None,
                "actor": _account(actor), "login": actor.get("login") if isinstance(actor.get("login"), str) else None,
                "created_at": parse_ts(e.get("created_at")),
                "label": (e.get("label") or {}).get("name") if isinstance(e.get("label"), dict) else None,
            })
        return out

    def pull(self, number):
        if number not in self._pulls:
            p = self.api.get(f"repos/{self.repo}/pulls/{number}")
            head = p.get("head") or {}
            self._pulls[number] = {
                "number": p.get("number"), "head_ref": head.get("ref") or "",
                "base_ref": ((p.get("base") or {}).get("ref")) or "",
                "head_repo": ((head.get("repo") or {}).get("full_name")) or "",
                "author": _account(p.get("user")), "merged_at": parse_ts(p.get("merged_at"))}
        return self._pulls[number]

    def pr_commits(self, number):
        """[{sha, parents, author, committed_at, run_id}] in the PR's commit order."""
        if number not in self._commits:
            self._commits[number] = [
                {"sha": c.get("sha"), "parents": [p.get("sha") for p in c.get("parents") or [] if isinstance(p, dict)],
                 "author": _account(c.get("author")),
                 "committed_at": parse_ts(((c.get("commit") or {}).get("committer") or {}).get("date")),
                 "run_id": trailer_run_id((c.get("commit") or {}).get("message"))}
                for c in self.api.pages(f"repos/{self.repo}/pulls/{number}/commits")]
        return self._commits[number]

    def issue_events(self, number):
        """The item's own events, oldest first, as events_since gives them (for withdrawals)."""
        if number not in self._issue_events:
            out = []
            for e in self.api.pages(f"repos/{self.repo}/issues/{number}/events"):
                actor = e.get("actor") or {}
                if not isinstance(e.get("id"), int):
                    continue
                out.append({"id": e["id"], "event": e.get("event"), "actor": _account(actor),
                            "created_at": parse_ts(e.get("created_at")),
                            "label": (e.get("label") or {}).get("name") if isinstance(e.get("label"), dict) else None})
            self._issue_events[number] = out
        return self._issue_events[number]

    def on_base(self, base_ref, sha):
        """True when the commit is on the base branch (it is the branch head or behind it)."""
        key = (base_ref, sha)
        if key not in self._on_base:
            if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha) or not base_ref:
                self._on_base[key] = False
            else:
                data = self.api.get(f"repos/{self.repo}/compare/{base_ref}...{sha}")
                self._on_base[key] = isinstance(data, dict) and data.get("status") in ("identical", "behind")
        return self._on_base[key]

    def posts(self, number):
        """[{author, created_at, run_id}]: the item's own body, then its comments, each reduced to its
        author, time and the run its write stage names (or None)."""
        if number not in self._comments:
            issue = self.api.get(f"repos/{self.repo}/issues/{number}")
            kind = "pull" if isinstance(issue, dict) and issue.get("pull_request") is not None else "issues"
            self._urls[number] = url = f"https://github.com/{self.repo}/{kind}/{number}"
            out = [self._post(issue, url)] if isinstance(issue, dict) else []
            for c in self.api.pages(f"repos/{self.repo}/issues/{number}/comments"):
                if isinstance(c.get("id"), int):
                    out.append(self._post(c, f"{url}#issuecomment-{c['id']}"))
            self._comments[number] = out
        return self._comments[number]

    def comment_url(self, number, comment_id):
        self.posts(number)
        return f"{self._urls[number]}#issuecomment-{comment_id}"

    @staticmethod
    def _post(c, url):
        body = c.get("body")
        return {"author": _account(c.get("user")), "created_at": parse_ts(c.get("created_at")), "url": url,
                "run_id": post_run_id(body), "review": block_items(body, REVIEW_BLOCK, ("findings",)),
                "items": block_items(body, ITEMS_BLOCK, ITEM_LISTS)}

    def line_comments(self, first, last):
        """Comments created in the window that hold verdict lines, oldest first: id, node ID, item
        number, author, time and the parsed lines only."""
        out = []
        for c in self.api.pages(f"repos/{self.repo}/issues/comments",
                                {"since": iso(day_start(first)), "sort": "created", "direction": "asc"}):
            number = str(c.get("issue_url") or "").rsplit("/", 1)[-1]
            created = parse_ts(c.get("created_at"))
            if not isinstance(c.get("id"), int) or not number.isdigit() or not in_window(created, first, last):
                continue
            lines = verdict_lines(c.get("body"))
            if lines:
                out.append({"id": c["id"], "node_id": c.get("node_id"), "number": int(number),
                            "author": _account(c.get("user")),
                            "login": (c.get("user") or {}).get("login"), "created_at": created, "lines": lines})
        return sorted(out, key=lambda c: (c["created_at"], c["id"]))

    def edited(self, comments):
        """{comment id: True when edited after creation}, from GraphQL `lastEditedAt` (null = never
        edited). A failed or incomplete read fails the run closed."""
        out = {}
        for i in range(0, len(comments), 50):
            batch = comments[i:i + 50]
            if any(not isinstance(c["node_id"], str) or not NODE_ID.match(c["node_id"]) for c in batch):
                raise HarnessError("input_fetch_failed", "a comment has no usable node ID")
            ids = ",".join(json.dumps(c["node_id"]) for c in batch)
            data = self.api.graphql(f"query{{nodes(ids:[{ids}]){{... on IssueComment{{databaseId lastEditedAt}}}}}}")
            nodes = {n.get("databaseId"): n for n in data.get("nodes") or [] if isinstance(n, dict)}
            for c in batch:
                node = nodes.get(c["id"])
                if node is None:
                    raise HarnessError("input_fetch_failed", "GraphQL comment edit markers incomplete")
                at = node.get("lastEditedAt")
                if at is not None and parse_ts(at) is None:
                    raise HarnessError("input_fetch_failed", "GraphQL comment edit marker unreadable")
                out[c["id"]] = at is not None and parse_ts(at) > c["created_at"]
        return out

    def push_times(self, number):
        """{head SHA: earliest creation time} of the PR branch's `pull_request` workflow runs, which
        date the pushes (S-DEVOPS-060 Reads; DEVOPS Assumptions item 41)."""
        if number not in self._pushes:
            pull, out = self.pull(number), {}
            runs = self.api.pages(f"repos/{self.repo}/actions/runs",
                                  {"event": "pull_request", "branch": pull["head_ref"]}, key="workflow_runs")
            for r in runs:
                at, sha = parse_ts(r.get("created_at")), r.get("head_sha")
                head_repo = (r.get("head_repository") or {}).get("full_name")
                if at is None or not isinstance(sha, str) or head_repo != self.repo:
                    continue
                if sha not in out or at < out[sha]:
                    out[sha] = at
            self._pushes[number] = out
        return self._pushes[number]


class Counts:
    """Per source: records, drops and skips by fixed code."""

    def __init__(self):
        self.sources = {s: {"records": 0, "dropped": {}, "skipped": {}} for s in SOURCES}

    def drop(self, source, reason, n=1):
        d = self.sources[source]["dropped"]
        d[reason] = d.get(reason, 0) + n

    def skip(self, source, reason, n=1):
        d = self.sources[source]["skipped"]
        d[reason] = d.get(reason, 0) + n

    def as_dict(self):
        return {s: {"records": v["records"], "dropped": dict(sorted(v["dropped"].items())),
                    "skipped": dict(sorted(v["skipped"].items()))} for s, v in self.sources.items()}


def within_budget(api):
    """True while the remaining hourly budget of each resource the poll spends is at least half of
    the installation's limit for it (S-DEVOPS-060). `GET rate_limit` doesn't count against the
    limit. An unreadable answer fails the run closed."""
    data = api.get("rate_limit")
    resources = data.get("resources") if isinstance(data, dict) else None
    if not isinstance(resources, dict):
        raise HarnessError("input_fetch_failed", "rate_limit returned no resources")
    for name in BUDGET_RESOURCES:
        r = resources.get(name)
        if not isinstance(r, dict) or not isinstance(r.get("limit"), int) or not isinstance(r.get("remaining"), int):
            raise HarnessError("input_fetch_failed", f"rate_limit has no {name} budget")
        if r["remaining"] * 2 < r["limit"]:
            return False
    return True


def covered_through(last_covered, last_done):
    """The new last covered day after a run whose last whole day is `last_done` (None: no day done).
    The last covered day only moves forward."""
    old = last_covered if isinstance(last_covered, dt.date) else None
    if last_done is None:
        return old
    return max(old, last_done) if old else last_done


class Recorder:
    def __init__(self, reader, operators, identities, agents, run_id, budget=None):
        if not RUN_ID.match(run_id or ""):
            raise HarnessError("input_invalid", "run ID is not a run ID")
        if not operators:
            raise HarnessError("contract_invalid", "no operator account IDs (S-GEN-071)")
        self.reader, self.operators, self.identities, self.agents = reader, operators, identities, agents
        self.run_id = run_id
        self.working = set().union(*(identities.get(i, set()) for i in WORKING_IDENTITIES))
        self.counts = Counts()
        self.records = {}
        self.budget = budget            # callable: True while the rate budget allows another day
        self.last_done = None           # the last whole day run() covered
        self.stopped_at = None          # the first day run() left for a later run, on the budget

    # refs and records

    def event_url(self, e):
        kind = "pull" if e["is_pr"] else "issues"
        return f"https://github.com/{self.reader.repo}/{kind}/{e['number']}#event-{e['id']}"

    def emit(self, source, e, verdict, run_id, source_type=None, ref=None, item=None, **extra):
        record = {"record_kind": "verdict_update", "run_id": run_id,
                  "target_ref": f"{self.reader.repo}#{e['number']}", "human_verdict": verdict, "items": {},
                  "verdict_by": e["login"], "verdict_by_id": e["actor"], "verdict_at": iso(e["created_at"]),
                  "source": {"type": source_type or source, "ref": ref or self.event_url(e),
                             **({"item": item} if item is not None else {})}, **extra}
        if scan(record):
            self.counts.drop(source, "redaction_hit")
            return
        key = record["source"]["ref"] + ("|" + item if item is not None else "")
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
        return agent_pr_owner(self.reader.pull(number), self.reader.repo, self.identities, self.agents)

    def arrivals(self, number):
        """Per PR commit, in the PR's order, when it reached the PR: the earliest `pull_request` run on
        it or on a later commit (a push carries every commit up to its head). None when no run dates it."""
        pushes, out, earliest = self.reader.push_times(number), [], None
        for c in reversed(self.reader.pr_commits(number)):
            at = pushes.get(c["sha"])
            if at is not None and (earliest is None or at < earliest):
                earliest = at
            out.append(earliest)
        return out[::-1]

    def commit_run(self, owner, number, until=None):
        """The run of the PR's last owning-identity commit with a trailer, by arrival (S-GEN-071), or
        None, or ARRIVAL_UNKNOWN. With `until`, only commits that arrived at or before it count."""
        accounts = self.identities.get(owner[0], set())
        own = [(i, c) for i, c in enumerate(self.reader.pr_commits(number)) if c["author"] in accounts and c["run_id"]]
        if not own:
            return None
        if len({c["run_id"] for _, c in own}) == 1:
            return own[0][1]["run_id"]          # one run: no arrival data needed
        arrived = self.arrivals(number)
        if any(arrived[i] is None for i, _ in own):
            return ARRIVAL_UNKNOWN
        own = [(i, c) for i, c in own if until is None or arrived[i] <= until]
        return max(own, key=lambda ic: (arrived[ic[0]], ic[0]))[1]["run_id"] if own else None

    def human_commit(self, number):
        """True when the PR holds a commit authored by an operator account (S-GEN-071), other than a
        merge commit whose other parents are all on the base branch (an "Update branch" merge)."""
        base = self.reader.pull(number)["base_ref"]
        for c in self.reader.pr_commits(number):
            if c["author"] not in self.operators:
                continue
            if len(c["parents"]) > 1 and all(self.reader.on_base(base, p) for p in c["parents"][1:]):
                continue
            return True
        return False

    def post_run(self, number, until):
        """The run named in the latest working-agent post at or before `until`, None when there is no
        such post, or NO_RUN_IN_POST when the latest one names no run."""
        posts = [p for p in self.reader.posts(number)
                 if p["author"] in self.working and p["created_at"] is not None and p["created_at"] <= until]
        if not posts:
            return None
        return max(enumerate(posts), key=lambda ip: (ip[1]["created_at"], ip[0]))[1]["run_id"] or NO_RUN_IN_POST

    def judged(self, src, run_id):
        """True when a run was found; otherwise the skip is counted by its reason."""
        if run_id is None or run_id in (ARRIVAL_UNKNOWN, NO_RUN_IN_POST):
            self.counts.skip(src, run_id or "no_subject_run")
            return False
        return True

    # sources

    def run(self, first, last):
        """Records for the window, whole UTC days oldest first. Before each day the rate budget is read;
        below half it stops, and last_done is the last whole day covered (S-DEVOPS-060)."""
        if first is None:
            return []
        if self.budget is not None and not self.budget():
            self.stopped_at = first
            return self.output()
        events = sorted((e for e in self.reader.events_since(day_start(first))
                         if in_window(e["created_at"], first, last)), key=lambda e: (e["created_at"], e["id"]))
        comments = self.reader.line_comments(first, last)
        day = first
        while day <= last:
            if day > first and self.budget is not None and not self.budget():
                self.stopped_at = day
                break
            for e in events:
                if e["created_at"].date() != day:
                    continue
                if e["event"] in ("labeled", "unlabeled") and (e["label"] or "").startswith(LABEL_PREFIX):
                    self.label(e)
                elif e["event"] == "merged" and e["is_pr"]:
                    self.merge(e)
                elif e["event"] == "closed" and e["is_pr"]:
                    self.close(e)
                elif e["event"] == "reopened" and e["is_pr"]:
                    self.reopen(e)
            self.verdict_lines(day, day, [c for c in comments if c["created_at"].date() == day])
            self.last_done = day
            day += dt.timedelta(days=1)
        return self.output()

    def label_run(self, number, is_pr, at):
        """The run a label applied at `at` judges (S-GEN-071 Run judged): on an agent PR its own run,
        anywhere else the run of the latest working-agent post. None or a skip reason otherwise."""
        owner = self.owner(number) if is_pr else None
        if isinstance(owner, tuple):
            return self.commit_run(owner, number, until=at)
        return self.post_run(number, at)

    def label(self, e):
        src = "label"
        verdict = LABEL_VERDICTS.get(e["label"][len(LABEL_PREFIX):])
        if verdict is None:
            self.counts.drop(src, "label_unknown")
            return
        if not self.actor_ok(src, e):
            return
        if e["event"] == "unlabeled":
            self.unlabel(e)
            return
        run_id = self.label_run(e["number"], e["is_pr"], e["created_at"])
        if not self.judged(src, run_id):
            return
        self.emit(src, e, verdict, run_id, label=e["label"])

    def unlabel(self, e):
        """An operator's removal withdraws the latest earlier application of that label on the same
        item (S-GEN-071). The record names that application and the run it judged."""
        src = "label"
        earlier = [a for a in self.reader.issue_events(e["number"])
                   if a["event"] == "labeled" and a["label"] == e["label"] and a["created_at"] is not None
                   and (a["created_at"], a["id"]) < (e["created_at"], e["id"])]
        if not earlier:
            self.counts.skip(src, "removal_without_application")
            return
        applied = max(earlier, key=lambda a: (a["created_at"], a["id"]))
        if applied["actor"] not in self.operators:
            self.counts.skip(src, "removal_of_dropped_label")    # the application was never recorded
            return
        run_id = self.label_run(e["number"], e["is_pr"], applied["created_at"])
        if not self.judged(src, run_id):
            return
        self.emit(src, e, "label_removed", run_id, source_type="unlabel", label=e["label"],
                  withdraws=self.event_url({**e, "id": applied["id"]}))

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
        run_id = self.commit_run(owner, e["number"])
        if not self.judged(src, run_id):
            return
        self.emit(src, e, "edited" if self.human_commit(e["number"]) else "accepted", run_id)

    def close(self, e):
        src = "close"
        pull = self.reader.pull(e["number"])
        merged = pull["merged_at"]
        if merged is not None and abs(merged - e["created_at"]) <= MERGE_CLOSE_SLACK:
            return                  # the merge's own close; the `merged` event is the verdict
        owner = self._agent_pr(src, e)
        if owner is None or not self.actor_ok(src, e):
            return
        run_id = self.commit_run(owner, e["number"])
        if not self.judged(src, run_id):
            return
        self.emit(src, e, "rejected", run_id)

    def reopen(self, e):
        """A reopen withdraws the close (S-GEN-071); it judges the same run a close would."""
        src = "reopen"
        owner = self._agent_pr(src, e)
        if owner is None or not self.actor_ok(src, e):
            return
        run_id = self.commit_run(owner, e["number"])
        if not self.judged(src, run_id):
            return
        self.emit(src, e, "reopened", run_id)

    def verdict_lines(self, first, last, comments=None):
        """S-GEN-071 Verdict lines: one record per (comment, item) key, resolved to a staff block."""
        src = "verdict_line"
        if comments is None:
            comments = self.reader.line_comments(first, last)
        operators = [c for c in comments if c["author"] in self.operators]
        for c in comments:
            if c["author"] not in self.operators:
                self.counts.drop(src, "actor_not_operator", len(c["lines"]))
        edited = self.reader.edited(operators) if operators else {}
        for c in operators:
            e = {"number": c["number"], "actor": c["author"], "login": c["login"], "created_at": c["created_at"]}
            if not isinstance(c["login"], str) or not LOGIN.match(c["login"]):
                self.counts.drop(src, "actor_invalid", len(c["lines"]))
                continue
            if edited[c["id"]]:
                self.counts.drop(src, "comment_edited", len(c["lines"]))
                continue
            last_value = {}
            for item, value in c["lines"]:
                if value not in LABEL_VERDICTS:
                    self.counts.drop(src, "value_unknown")
                elif not ITEM_ID.match(item):
                    self.counts.drop(src, "item_id_invalid")
                else:
                    last_value.pop(item, None)
                    last_value[item] = value          # the comment's last line for the item
            for item, value in last_value.items():
                if MUTANT_ID.match(item):
                    self.counts.skip("qa_gate_sample", "gate_mutant_line")
                    continue
                post = self.resolve(c, item)
                if post is None:
                    self.counts.skip(src, "item_unresolved")
                    continue
                run_id, url = post
                self.emit(src, e, LABEL_VERDICTS[value], run_id, ref=self.reader.comment_url(c["number"], c["id"]), item=item,
                          item_ref=[f"{self.reader.repo}#{c['number']}", item], resolved_ref=url)

    def resolve(self, c, item):
        """(run, post URL) of the latest staff post before the comment whose block lists the item; for
        `review`, the latest staff-review block. None when there is none."""
        review = self.identities.get(IDENTITY_REVIEW, set())
        found = None
        for p in self.reader.posts(c["number"]):
            if p["created_at"] is None or p["created_at"] >= c["created_at"]:
                continue
            blocks = []
            if p["author"] in review and p["review"]:
                blocks.append(p["review"])
            if p["author"] in self.working and p["items"] and item != REVIEW_ITEM:
                blocks.append(p["items"])
            for run_id, ids in blocks:
                if item == REVIEW_ITEM or item in ids:
                    if found is None or p["created_at"] >= found[0]:
                        found = (p["created_at"], run_id, p["url"])
        return found[1:] if found else None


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
            + (f"Stopped on the hourly rate budget before {counts['stopped_on_budget']}; the next run "
               "continues from the last covered day.\n\n" if counts.get("stopped_on_budget") else "")
            + "| Source | Records | Dropped | Skipped |\n| --- | --- | --- | --- |\n" + rows
            + ("\n" + drops if drops else ""))


def cmd_run(args, api=None):
    today = parse_day(args.today, "today") if args.today else dt.datetime.now(dt.timezone.utc).date()
    lc = args.last_covered if args.last_covered in ("none", "missing") else parse_day(args.last_covered,
                                                                                          "last covered day")
    first_day = parse_day(args.first_day, "first_day") if args.first_day else None
    last_day = parse_day(args.last_day, "last_day") if args.last_day else None
    first, last, new_last = compute_window(args.mode, today, lc, first_day, last_day)
    reader = Reader(api or GhApi(), args.repo)
    rec = Recorder(reader, load_operator_ids(args.operators), load_identities(args.identities),
                   plugin_agents(args.staff_root), args.run_id, budget=lambda: within_budget(reader.api))
    records = rec.run(first, last)
    if rec.stopped_at is not None:      # the rest of the window waits for the next run
        last, new_last = rec.last_done, covered_through(lc, rec.last_done)
        first = first if last is not None else None
    handoff = records + ([rec.counts_record()] if first is not None else [])
    counts = {"window": {"first_day": first.isoformat() if first else None,
                         "last_day": last.isoformat() if last else None},
              "last_covered_day": new_last.isoformat() if new_last else None,
              "stopped_on_budget": rec.stopped_at.isoformat() if rec.stopped_at else None,
              "records": len(records), "handoff": len(handoff), "sources": rec.counts.as_dict()}
    write_text(args.out_records, json.dumps(handoff, sort_keys=True) + "\n", 0o600)
    write_text(args.out_counts, json.dumps(counts, sort_keys=True) + "\n")
    if new_last:
        write_text(args.out_last_covered, new_last.isoformat() + "\n")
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
    r.add_argument("--operators", default=OPERATORS_PATH)
    r.add_argument("--identities", default=IDENTITIES_PATH)
    r.add_argument("--staff-root", default=STAFF_ROOT)
    args = ap.parse_args()
    if args.cmd == "last-covered":
        print(last_covered(GhApi(), args.repo, args.workflow, args.branch, args.exclude_run))
    else:
        cmd_run(args)


if __name__ == "__main__":
    run_main(main)
