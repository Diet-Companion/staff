"""Experience harvest check (S-GEN-074, S-DEVOPS-061). No model. Human-authored (S-GEN-025).

Runs in the product repo's `staff-experience-harvest` workflow, `harvest` job, with a read-only
token. It reads the product repo only through `gh api` GETs (paginated, with backoff on rate
limits and server errors), never the ledger. It emits one `experience` record per structured
item about a live agent output whose event falls in the run's window, plus counts per source.
Records hold only codes and references; no comment text is ever copied (S-SEC-001). The records
go to the `record` job only as a sealed hand-off (handoff.py seal, producer `check`); the counts
hold no text and are the only thing the step summary shows.

Window (S-DEVOPS-061): whole UTC days, oldest first, starting the day after the last covered
day, at most 7 days per run, never past yesterday. The last covered day comes from the artifact
of the last fully successful run (`last-covered`). A scheduled run whose prior artifact is
missing fails closed; only an installation with no fully successful run starts from yesterday.
An operator dispatch sets the first and last day (cut to 7 days and to yesterday); the last
covered day only moves forward.

Sources (S-GEN-074). Each is harvested only when SOURCE_STATUS marks it ready; otherwise it is
skipped and counted as `source_not_ready` with a fixed reason, so the digest can say why:
  reviewer_finding   staff-review:v1 block; kept only from the staff-review account and on any PR,
                     agent PR or not (a block on a ticket is dropped, `not_pr`, and one under a
                     spoofed agent/* branch, `pr_author_unexpected`); `agent` must be a
                     reviewer/<type>; source run = the block's run_id. Subject run: on an agent
                     PR, the Staff-Run-Id trailer of the commit at `reviewed_sha`; on any other PR
                     (the human's own acceptance or design PR), the block's own run_id, so the
                     finding counts only in that reviewer's verdict counts (S-GEN-074, S-GEN-075)
  defect_item,       staff-items:v1 block of a working-agent write stage; kept only from the
  design_request     posting plugin's account; agent cross-checks; subject run = block run_id
  question           the common question block (S-BA-014) in either block: `questions[]` of
                     {id, kind, options[] {label, code?}, recommended}; the block's attribution
                     rules apply (so a staff-review block's questions need a PR);
                     answer lines per S-BA-014 from operator accounts; first in-window line final,
                     7-day window. Outcome `recommended` when the chosen label is the block's
                     `recommended` (S-BA-014 makes that `a`), else `alternative`
  changes_requested  an operator's "changes requested" review on an agent PR; subject run =
                     the reviewed commit's trailer. Class `review_round.<code>`, one item per
                     distinct code on the review body's `reason <code>` / `reason: <code>` lines
                     (review-reasons.json; a code not active there is `other`), or
                     `review_round.none` with no line. A body edited after submission (GraphQL
                     `lastEditedAt`; null = never edited) has its reason lines ignored and counted
                     (`ignored_reason_line`), and gives `none`. Items carry `reason_list_version`
  failed_check       needs the S-DEVOPS-020 registry and stamped report check runs (not built)

Codes are validated against the owning plugin's code list in this staff checkout; any other
value becomes `other`. Keys are (source, item_ref, class_code): a window covered twice gives the
same keys, and `record` skips keys already appended (S-DEVOPS-060). Every item carries `event_at`,
its own event time (S-DEVOPS-061 "Window"), never the run's clock.

The hand-off ends with one `ops_event` `harvest_counts` record when the run covers a window: per
harvested source, records, drops and skips by code. `record` adds its duplicate-key skips
(S-DEVOPS-060 Harvest counts). counts.json's `handoff` is the number of records sealed.

CLI:
  experience_harvest.py last-covered --repo O/N [--workflow F] [--branch B] [--exclude-run ID]
      prints the last covered day of the last fully successful run, `none` when no run ever
      fully succeeded, or `missing` when that run's artifact can't be read
  experience_harvest.py run --repo O/N --mode schedule|dispatch --last-covered VALUE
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

CHECK_NAME = "experience-harvest"
CHECK_VERSION = "4"     # 4: staff-review blocks on any PR; on a non-agent PR the subject run is the block's
                        # 3: reviewer_finding and question harvested; staff-review blocks only on agent PRs
                        # 2: review_round.<code> classes, event_at, harvest_counts (was round_N)
REASONS_PATH = os.path.join(HERE, "review-reasons.json")
WORKFLOW_FILE = "staff-experience-harvest.yml"
WORKFLOW_PATH = f".github/workflows/{WORKFLOW_FILE}"
ARTIFACT_NAME = "experience-last-covered-day"
ARTIFACT_FILE = "last-covered-day.txt"
JOB_NAMES = ("harvest", "record")      # a run is fully successful only when both succeeded
MAX_DAYS = 7                           # starting value (docs/decisions.md, 2026-12-05)
ANSWER_WINDOW = dt.timedelta(days=7)   # starting value (docs/decisions.md, 2026-12-05)

SOURCES = ("reviewer_finding", "failed_check", "changes_requested", "defect_item", "design_request",
           "question")
# None = harvested. Otherwise the fixed reason the source is skipped (surveyed 2026-12-06 on the
# Diet-Companion product repo). The human flips an entry when the write stage or report job emits
# the fields the source needs.
SOURCE_STATUS = {
    "reviewer_finding": None,
    "failed_check": "no_check_registry",            # no S-DEVOPS-020 registry, no stamped report check runs
    "changes_requested": None,
    "defect_item": "no_items_block",                # posted as Markdown only, no staff-items block
    "design_request": "no_items_block",
    "question": None,
}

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
# Agents of the owning plugin that may post on another agent's PR of that plugin: the S-GEN-060
# overlap rule's upkeep pairs (S-GEN-074's example: arch-upkeep on agent/architect/*).
ALSO_ON_PREFIX = {
    "architect": {"arch-upkeep"}, "arch-upkeep": {"architect"},
    "developer": {"dev-upkeep"}, "dev-upkeep": {"developer"},
    "devops": {"ci-upkeep"}, "ci-upkeep": {"devops"},
}
WORKING_IDENTITIES = ("staff-product", "staff-engineering", "staff-qa")
REVIEW_IDENTITY = "staff-review"

REVIEW_BLOCK = re.compile(r"<!-- staff-review:v1\n(\{.*?\})\n-->", re.S)
ITEMS_BLOCK = re.compile(r"<!-- staff-items:v1\n(\{.*?\})\n-->", re.S)
ANSWER_LINE = re.compile(r"^(Q-[0-9]{1,6})(?: |: )([a-d])$")   # S-BA-014: `<id> <label>` or `<id>: <label>`
REASON_LINE = re.compile(r"^reason(?: |: )([a-z][a-z0-9_]{0,39})$")  # S-GEN-074: `reason <code>` or `reason: <code>`
TRAILER = re.compile(r"^Staff-Run-Id:[ \t]*(\S+)[ \t]*$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
AGENT = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}(/[a-z0-9][a-z0-9-]{0,63})?$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SHA = re.compile(r"^[0-9a-f]{40}$")
ITEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.:/#|,()-]{0,199}$")
QUESTION_ID = re.compile(r"^Q-[0-9]{1,6}$")
LABEL = re.compile(r"^[a-d]$")
CODE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
OTHER = "other"


# --- time and window ---------------------------------------------------------------------------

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


# --- code-host access -------------------------------------------------------------------------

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


def _json_block(rx, body):
    """The first block of a kind as a dict, None when absent, or "invalid"."""
    m = rx.search(body or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return "invalid"
    return data if isinstance(data, dict) else "invalid"


def answer_lines(body):
    """[(question id, label)] for S-BA-014 answer lines, in line order. Nothing else is kept."""
    out = []
    for line in (body or "").splitlines():
        m = ANSWER_LINE.match(line.strip())
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def reason_lines(body):
    """[code] for S-GEN-074 reason lines, in line order: a line holding only `reason <code>` or
    `reason: <code>`. Nothing else is kept."""
    out = []
    for line in (body or "").splitlines():
        m = REASON_LINE.match(line.strip())
        if m:
            out.append(m.group(1))
    return out


# Edit markers of a PR's changes-requested reviews, joined to REST reviews on databaseId (S-DEVOPS-061).
EDIT_MARKERS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!,$after:String){repository(owner:$owner,name:$name){"
    "pullRequest(number:$number){reviews(first:100,after:$after,states:[CHANGES_REQUESTED]){"
    "pageInfo{hasNextPage endCursor} nodes{databaseId lastEditedAt}}}}}")


def trailer_run_id(message):
    """The Staff-Run-Id trailer of a commit message (S-GEN-029), or None. Only the last paragraph
    holds trailers, and exactly one valid value must be there."""
    paras = [p for p in re.split(r"\n[ \t]*\n", (message or "").strip()) if p.strip()]
    if not paras:
        return None
    found = [m.group(1) for m in (TRAILER.match(l) for l in paras[-1].splitlines()) if m]
    return found[0] if len(found) == 1 and RUN_ID.match(found[0]) else None


class Reader:
    """The harvest's view of the product repo: account IDs, refs, blocks, times. Comment bodies
    are reduced on read to the parsed blocks and answer lines; no other text leaves here."""

    def __init__(self, api, repo):
        if not REPO_RE.match(repo or ""):
            raise HarnessError("input_invalid", "repo is not OWNER/NAME")
        self.api, self.repo = api, repo
        self._issues, self._pulls, self._commits, self._pr_commits = {}, {}, {}, {}

    def comments_since(self, since):
        out = []
        for c in self.api.pages(f"repos/{self.repo}/issues/comments",
                                {"since": iso(since), "sort": "created", "direction": "asc"}):
            number = str(c.get("issue_url") or "").rsplit("/", 1)[-1]
            if not isinstance(c.get("id"), int) or not number.isdigit():
                continue
            body = c.get("body") or ""
            out.append({
                "id": c["id"], "issue": int(number), "author": _account(c.get("user")),
                "created_at": parse_ts(c.get("created_at")), "updated_at": parse_ts(c.get("updated_at")),
                "review_block": _json_block(REVIEW_BLOCK, body),
                "items_block": _json_block(ITEMS_BLOCK, body),
                "answers": answer_lines(body),
            })
        return out

    def is_pr(self, number):
        if number not in self._issues:
            issue = self.api.get(f"repos/{self.repo}/issues/{number}")
            self._issues[number] = isinstance(issue, dict) and issue.get("pull_request") is not None
        return self._issues[number]

    def _pull(self, p):
        head = p.get("head") or {}
        return {"number": p.get("number"), "head_ref": head.get("ref") or "",
                "head_repo": ((head.get("repo") or {}).get("full_name")) or "",
                "author": _account(p.get("user")), "updated_at": parse_ts(p.get("updated_at"))}

    def pull(self, number):
        if number not in self._pulls:
            self._pulls[number] = self._pull(self.api.get(f"repos/{self.repo}/pulls/{number}"))
        return self._pulls[number]

    def pulls_updated_since(self, since):
        def older(p):
            ts = parse_ts(p.get("updated_at"))
            return ts is not None and ts < since
        out = []
        for p in self.api.pages(f"repos/{self.repo}/pulls",
                                {"state": "all", "sort": "updated", "direction": "desc"}, stop=older):
            pull = self._pull(p)
            if isinstance(pull["number"], int):
                self._pulls[pull["number"]] = pull
                out.append(pull)
        return out

    def reviews(self, number):
        return [{"id": r.get("id"), "state": r.get("state"), "author": _account(r.get("user")),
                 "commit": r.get("commit_id"), "submitted_at": parse_ts(r.get("submitted_at")),
                 "reasons": reason_lines(r.get("body"))}
                for r in self.api.pages(f"repos/{self.repo}/pulls/{number}/reviews")
                if isinstance(r.get("id"), int)]

    def edit_markers(self, number):
        """{review databaseId: lastEditedAt or None} for a PR's changes-requested reviews. null
        means never edited. A failed or incomplete read raises, so the run fails closed."""
        owner, name = self.repo.split("/", 1)
        out, after = {}, None
        for _ in range(GhApi.MAX_PAGES):
            strings = {"owner": owner, "name": name, **({"after": after} if after else {})}
            data = self.api.graphql(EDIT_MARKERS_QUERY, strings, {"number": number})
            reviews = ((data.get("repository") or {}).get("pullRequest") or {}).get("reviews")
            if not isinstance(reviews, dict) or not isinstance(reviews.get("nodes"), list):
                raise HarnessError("input_fetch_failed", "GraphQL review edit markers incomplete")
            for node in reviews["nodes"]:
                if not isinstance(node, dict) or not isinstance(node.get("databaseId"), int):
                    raise HarnessError("input_fetch_failed", "GraphQL review edit markers incomplete")
                edited = node.get("lastEditedAt")
                if edited is not None and parse_ts(edited) is None:
                    raise HarnessError("input_fetch_failed", "GraphQL review edit marker unreadable")
                out[node["databaseId"]] = parse_ts(edited)
            page = reviews.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return out
            after = page.get("endCursor")
            if not isinstance(after, str) or not after:
                raise HarnessError("input_fetch_failed", "GraphQL review edit markers incomplete")
        raise HarnessError("input_fetch_failed", "GraphQL review edit markers: too many pages")

    def subject_run(self, sha, pr=None):
        """The Staff-Run-Id trailer of a commit, read per PR through the API (S-GEN-029)."""
        if not isinstance(sha, str) or not SHA.match(sha):
            return None
        if pr is not None and pr not in self._pr_commits:
            self._pr_commits[pr] = {c.get("sha"): (c.get("commit") or {}).get("message")
                                    for c in self.api.pages(f"repos/{self.repo}/pulls/{pr}/commits")}
        if pr is not None and sha in self._pr_commits[pr]:
            return trailer_run_id(self._pr_commits[pr][sha])
        if sha not in self._commits:
            data = self.api.get(f"repos/{self.repo}/commits/{sha}")
            self._commits[sha] = ((data.get("commit") or {}).get("message")) if isinstance(data, dict) else None
        return trailer_run_id(self._commits[sha])


# --- code lists -------------------------------------------------------------------------------

class ReviewReasons:
    """The staff-core review-reason list (S-GEN-074; docs/decisions.md 2026-12-06), versioned with
    this check. Human-only: a code is never renamed or reused, and a retired code stays listed."""

    def __init__(self, path=REASONS_PATH):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            raise HarnessError("input_invalid", "the review-reason list can't be read") from None
        codes = data.get("codes") if isinstance(data, dict) else None
        version = data.get("version") if isinstance(data, dict) else None
        if not isinstance(version, int) or version < 1 or not isinstance(codes, dict) or not codes or not all(
                isinstance(c, str) and CODE.match(c) and "." not in c and isinstance(v, dict)
                and v.get("status") in ("active", "retired") for c, v in codes.items()):
            raise HarnessError("input_invalid", "the review-reason list is malformed")
        self.version = version
        self.active = {c for c, v in codes.items() if v["status"] == "active"}

    def classes(self, codes):
        """The distinct review_round classes for a review's reason codes, sorted."""
        if not codes:
            return ["review_round.none"]
        return sorted({f"review_round.{c if c in self.active else OTHER}" for c in codes})


class CodeLists:
    """The plugins' code lists in this staff checkout (OD-GEN-11). A plugin without one isn't harvested."""

    def __init__(self, staff_root=STAFF_ROOT):
        self.lists = {}
        for plugin in (*WORKING_IDENTITIES, REVIEW_IDENTITY):
            path = os.path.join(staff_root, "plugins", plugin, "schemas", "code-lists.json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    self.lists[plugin] = json.load(fh)

    def agents(self, plugin):
        return set((self.lists.get(plugin) or {}).get("agents") or [])

    def plugin_of(self, agent):
        for plugin, data in self.lists.items():
            if agent in (data.get("agents") or []):
                return plugin
        return None

    def _group(self, plugin, section, agent):
        groups = (self.lists.get(plugin) or {}).get(section) or {}
        own = [g for g in groups.values() if agent in g.get("agents", [])]
        anyone = [g for g in groups.values() if "*" in g.get("agents", [])]
        return (own or anyone or [None])[0]

    def has_group(self, plugin, section, agent):
        return self._group(plugin, section, agent) is not None

    @staticmethod
    def _pick(value, listed):
        return value if isinstance(value, str) and CODE.match(value) and value in listed else OTHER

    def finding(self, agent, item, classification, severity):
        checklist = ((self.lists.get(REVIEW_IDENTITY) or {}).get("checklists") or {}).get(agent) or {}
        items = checklist.get("items") or {}
        item_code = item if isinstance(item, str) and item in items else OTHER
        classes = ((items.get(item_code) or {}).get("classifications")
                   or checklist.get("classifications") or {}) if item_code != OTHER else {}
        return [item_code, self._pick(classification, classes),
                self._pick(severity, checklist.get("severities") or {})]

    def defect_kind(self, plugin, agent, kind):
        return [self._pick(kind, (self._group(plugin, "defect_kinds", agent) or {}).get("kinds") or {})]

    def design_need(self, plugin, agent, need):
        return [self._pick(need, (self._group(plugin, "design_request_needs", agent) or {}).get("needs") or {})]

    def question(self, plugin, agent, kind, outcome, option_code):
        kinds = (self._group(plugin, "questions", agent) or {}).get("kinds") or {}
        kind_code = self._pick(kind, kinds)
        out = [kind_code, outcome]
        if option_code is not None:
            codes = (kinds.get(kind_code) or {}).get("option_codes") or {} if kind_code != OTHER else {}
            out.append(self._pick(option_code, codes))
        return out


# --- counts -----------------------------------------------------------------------------------

class Counts:
    """Per source: status, records, drops (author and attribution) and skips. Fixed codes only."""

    def __init__(self):
        self.sources = {s: {"status": "harvested", "reason": None, "records": 0, "dropped": {}, "skipped": {}}
                        for s in SOURCES}

    def not_ready(self, source, reason):
        self.sources[source].update(status="source_not_ready", reason=reason)

    def drop(self, source, reason, n=1):
        d = self.sources[source]["dropped"]
        d[reason] = d.get(reason, 0) + n

    def skip(self, source, reason, n=1):
        d = self.sources[source]["skipped"]
        d[reason] = d.get(reason, 0) + n

    def as_dict(self):
        return {s: {**v, "dropped": dict(sorted(v["dropped"].items())), "skipped": dict(sorted(v["skipped"].items()))}
                for s, v in self.sources.items()}


# --- harvest ----------------------------------------------------------------------------------

class Harvest:
    def __init__(self, reader, operators, identities, code_lists, run_id, ready=None, reasons=None):
        if not RUN_ID.match(run_id or ""):
            raise HarnessError("input_invalid", "run ID is not a run ID")
        self.reader, self.operators, self.code_lists, self.run_id = reader, operators, code_lists, run_id
        self.identity_of = {a: name for name, accounts in identities.items() for a in accounts}
        self.identities = identities
        self.ready = ({s for s, reason in SOURCE_STATUS.items() if reason is None} if ready is None else set(ready))
        self.counts = Counts()
        self.records = {}
        self.reasons = reasons or ReviewReasons()

    # refs and records

    def comment_ref(self, c):
        return f"{self.reader.repo}#{c['issue']} comment {c['id']}"

    def emit(self, source, agent, area, drafting, source_run, class_code, item_ref, event_at, **extra):
        record = {"record_kind": "experience", "run_id": self.run_id,
                  "check": {"name": CHECK_NAME, "version": CHECK_VERSION},
                  "drafting_run_id": drafting, "source_run_id": source_run, "source": source,
                  "agent": agent, "area": area, "class_code": class_code, "item_ref": item_ref, **extra}
        if event_at is not None:
            record["event_at"] = iso(event_at)
        if scan(record):
            self.counts.drop(source, "redaction_hit")
            return
        key = json.dumps([source, item_ref, class_code], separators=(",", ":"))
        if key not in self.records:
            self.records[key] = record
            self.counts.sources[source]["records"] += 1

    def output(self):
        return [self.records[k] for k in sorted(self.records)]

    def counts_record(self):
        """The run's ops_event `harvest_counts` (S-DEVOPS-060): per harvested source, records and
        drops and skips by code. `record` adds the duplicate-key skips."""
        sources = {s: {"records": v["records"], "dropped": dict(sorted(v["dropped"].items())),
                       "skipped": dict(sorted(v["skipped"].items()))}
                   for s, v in self.counts.sources.items() if v["status"] == "harvested"}
        return {"record_kind": "ops_event", "event": "harvest_counts", "run_id": self.run_id,
                "check": {"name": CHECK_NAME, "version": CHECK_VERSION}, "sources": sources}

    # agent PRs and attribution

    def prefix_owner(self, pull):
        """(identity, agent) when the PR is an agent PR (S-DEVOPS-061): its head branch is under an
        agent/* prefix and its author is the identity owning that prefix. "spoofed" when the branch
        is under a prefix but the author or head repo isn't; None for any other PR."""
        for rx, identity, agent in PREFIXES:
            m = rx.match(pull["head_ref"])
            if not m:
                continue
            agent = agent or m.group(1)
            if (pull["head_repo"] != self.reader.repo or pull["author"] not in self.identities.get(identity, set())
                    or agent not in self.code_lists.agents(identity)):
                return "spoofed"
            return identity, agent
        return None

    def attribution(self, c, block, reviewer):
        """(plugin, agent, area) for a block whose author and agent fields pass the S-GEN-074
        checks, else a drop reason."""
        identity = self.identity_of.get(c["author"])
        agent, area = block.get("agent"), block.get("area")
        if reviewer:
            if identity != REVIEW_IDENTITY:
                return "author_unexpected"
        elif identity not in WORKING_IDENTITIES:
            return "author_unexpected"
        if not isinstance(agent, str) or not AGENT.match(agent):
            return "agent_missing"
        if area is not None and (not isinstance(area, str) or not SLUG.match(area)):
            return "area_invalid"
        if reviewer:
            if not agent.startswith("reviewer/") or agent not in self.code_lists.agents(REVIEW_IDENTITY):
                return "agent_not_reviewer"
            # Staff-review blocks count on any PR, agent PR or not (S-GEN-074, S-DEVOPS-061), never on a ticket.
            if not self.reader.is_pr(c["issue"]):
                return "not_pr"
            if self.prefix_owner(self.reader.pull(c["issue"])) == "spoofed":
                return "pr_author_unexpected"
            return REVIEW_IDENTITY, agent, area
        if agent not in self.code_lists.agents(identity):
            return "agent_not_in_plugin"
        if self.reader.is_pr(c["issue"]):
            owner = self.prefix_owner(self.reader.pull(c["issue"]))
            if isinstance(owner, tuple) and owner[0] == identity and agent != owner[1] \
                    and agent not in ALSO_ON_PREFIX.get(owner[1], set()):
                return "agent_not_prefix_owner"
        return identity, agent, area

    # sources

    def run(self, first, last):
        for source in SOURCES:
            if source not in self.ready:
                self.counts.not_ready(source, SOURCE_STATUS.get(source) or "not_enabled")
        if first is None:
            return self.output()
        if self.ready & {"reviewer_finding", "defect_item", "design_request", "question"}:
            # Questions asked up to 7 days before the window can resolve inside it.
            comments = self.reader.comments_since(day_start(first) - ANSWER_WINDOW)
            comments.sort(key=lambda c: (c["created_at"] or day_start(first), c["id"]))
            if "reviewer_finding" in self.ready:
                self.reviewer_findings(comments, first, last)
            if self.ready & {"defect_item", "design_request"}:
                self.items(comments, first, last)
            if "question" in self.ready:
                self.questions(comments, first, last)
        if "changes_requested" in self.ready:
            self.changes_requested(first, last)
        return self.output()

    def reviewer_findings(self, comments, first, last):
        src = "reviewer_finding"
        for c in comments:
            block = c["review_block"]
            if block is None or not in_window(c["created_at"], first, last):
                continue
            findings = block.get("findings") if isinstance(block, dict) else None
            if block == "invalid" or not isinstance(findings, list):
                self.counts.drop(src, "block_invalid")
                continue
            if not findings:
                continue
            who = self.attribution(c, block, reviewer=True)
            if isinstance(who, str):
                self.counts.drop(src, who, len(findings))
                continue
            _, agent, area = who
            source_run = block.get("run_id")
            if not isinstance(source_run, str) or not RUN_ID.match(source_run):
                self.counts.drop(src, "block_invalid", len(findings))
                continue
            if self.prefix_owner(self.reader.pull(c["issue"])) is None:
                drafting = source_run       # a non-agent PR: no run drafted it, the reviewer's own run is the subject
            else:
                drafting = self.reader.subject_run(block.get("reviewed_sha"), c["issue"])
            if drafting is None:
                self.counts.skip(src, "no_subject_run", len(findings))
                continue
            for f in findings:
                fid = f.get("id") if isinstance(f, dict) else None
                if not isinstance(fid, str) or not ITEM_ID.match(fid):
                    self.counts.drop(src, "block_invalid")
                    continue
                code = self.code_lists.finding(agent, f.get("checklist_id"), f.get("classification"),
                                               f.get("severity"))
                self.emit(src, agent, area, drafting, source_run, code, [self.comment_ref(c), fid], c["created_at"])

    def items(self, comments, first, last):
        sections = (("defect_item", "defect_items", "kind", "defect_kinds"),
                    ("design_request", "design_requests", "need", "design_request_needs"))
        for c in comments:
            block = c["items_block"]
            if block is None or not in_window(c["created_at"], first, last):
                continue
            for src, field, code_field, list_section in sections:
                if src not in self.ready:
                    continue
                entries = block.get(field) if isinstance(block, dict) else "invalid"
                if entries is None or entries == []:
                    continue
                if not isinstance(entries, list):
                    self.counts.drop(src, "block_invalid")
                    continue
                who = self.attribution(c, block, reviewer=False)
                if isinstance(who, str):
                    self.counts.drop(src, who, len(entries))
                    continue
                plugin, agent, area = who
                run_id = block.get("run_id")
                if not isinstance(run_id, str) or not RUN_ID.match(run_id):
                    self.counts.skip(src, "no_subject_run", len(entries))
                    continue
                if not self.code_lists.has_group(plugin, list_section, agent):
                    self.counts.skip(src, "code_list_missing", len(entries))
                    continue
                for e in entries:
                    iid = e.get("id") if isinstance(e, dict) else None
                    if not isinstance(iid, str) or not ITEM_ID.match(iid):
                        self.counts.drop(src, "block_invalid")
                        continue
                    code = (self.code_lists.defect_kind if src == "defect_item" else self.code_lists.design_need)(
                        plugin, agent, e.get(code_field))
                    self.emit(src, agent, area, run_id, None, code, [self.comment_ref(c), iid], c["created_at"])

    def questions(self, comments, first, last):
        """S-BA-014 common block and answer rule; S-GEN-074 final outcome (docs/decisions.md, 2026-12-05)."""
        src = "question"
        asked = {}          # issue -> [question], in posting order; from staff-identity comments only
        for c in comments:
            identity = self.identity_of.get(c["author"])
            for block, reviewer in ((c["review_block"], True), (c["items_block"], False)):
                if block is None:
                    continue
                if block == "invalid":
                    if in_window(c["created_at"], first, last):
                        self.counts.drop(src, "block_invalid")
                    continue
                if identity is None or identity not in (*WORKING_IDENTITIES, REVIEW_IDENTITY):
                    if in_window(c["created_at"], first, last) and block.get("questions"):
                        self.counts.drop(src, "author_unexpected", len(block["questions"])
                                         if isinstance(block["questions"], list) else 1)
                    continue
                qs = block.get("questions")
                if not qs:
                    continue
                who = self.attribution(c, block, reviewer)
                for q in qs if isinstance(qs, list) else ["invalid"]:
                    asked.setdefault(c["issue"], []).append(self._question(c, block, q, who))
        # Resolve answer lines to the latest question with that id posted before them.
        for c in comments:
            if not c["answers"] or c["issue"] not in asked:
                continue
            operator = c["author"] in self.operators
            for qid, label in c["answers"]:
                target = None
                for q in asked[c["issue"]]:
                    if q["id"] == qid and q["at"] is not None and c["created_at"] is not None and q["at"] < c["created_at"]:
                        target = q
                if target is None:
                    continue
                if not operator:
                    if in_window(c["created_at"], first, last):
                        self.counts.drop(src, "answer_author_unexpected")
                    continue
                target["lines"].append((c, label))
        for q in (q for qs in asked.values() for q in qs):
            final = None
            for c, label in q["lines"]:
                ok = (final is None and label in q["labels"] and c["created_at"] - q["at"] <= ANSWER_WINDOW)
                if ok:
                    final = (c, label)
                elif in_window(c["created_at"], first, last):
                    self.counts.skip(src, "ignored_answer")
            event = final[0]["created_at"] if final else (q["at"] + ANSWER_WINDOW if q["at"] else None)
            if not in_window(event, first, last):
                continue
            if isinstance(q["error"], str):
                (self.counts.skip if q["error"] == "no_subject_run" else self.counts.drop)(src, q["error"])
                continue
            plugin, agent, area = q["who"]
            if final:
                label = final[1]
                outcome = "recommended" if label == q["recommended"] else "alternative"
                ref = self.comment_ref(final[0])
                option_code = q["codes"].get(label)
            else:
                outcome, ref, option_code = "free", self.comment_ref(q["comment"]), None
            code = self.code_lists.question(plugin, agent, q["kind"], outcome, option_code)
            self.emit(src, agent, area, q["run_id"], None, code, [ref, q["id"]], event)

    def _question(self, c, block, q, who):
        """A question as the resolver needs it; `error` holds why it can't be emitted."""
        out = {"comment": c, "at": c["created_at"], "id": None, "labels": set(), "codes": {}, "kind": None,
               "recommended": None,
               "run_id": block.get("run_id") if isinstance(block, dict) else None, "who": who,
               "error": who if isinstance(who, str) else None, "lines": []}
        if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not QUESTION_ID.match(q["id"]) \
                or not isinstance(q.get("options"), list):
            out["error"] = out["error"] or "block_invalid"
            return out
        out["id"], out["kind"] = q["id"], q.get("kind")
        for o in q["options"]:
            label = o.get("label") if isinstance(o, dict) else None
            if isinstance(label, str) and LABEL.match(label):
                out["labels"].add(label)
                if o.get("code") is not None:
                    out["codes"][label] = o.get("code")
        rec = q.get("recommended")
        out["recommended"] = rec if isinstance(rec, str) else None
        if not out["labels"] or out["recommended"] not in out["labels"]:
            out["error"] = out["error"] or "block_invalid"
        elif out["error"] is None and (not isinstance(out["run_id"], str) or not RUN_ID.match(out["run_id"])):
            out["error"] = "no_subject_run"
        return out

    def changes_requested(self, first, last):
        src = "changes_requested"
        for pull in self.reader.pulls_updated_since(day_start(first)):
            owner = self.prefix_owner(pull)
            if owner is None:
                continue            # not an agent PR: not an item of this source
            reviews = sorted((r for r in self.reader.reviews(pull["number"]) if r["state"] == "CHANGES_REQUESTED"),
                             key=lambda r: (r["submitted_at"] or day_start(first), r["id"]))
            markers = None
            for r in reviews:
                operator = r["author"] in self.operators
                if not in_window(r["submitted_at"], first, last):
                    continue
                if owner == "spoofed":
                    self.counts.drop(src, "pr_author_unexpected")
                    continue
                if not operator:
                    self.counts.drop(src, "author_unexpected")
                    continue
                drafting = self.reader.subject_run(r["commit"], pull["number"])
                if drafting is None:
                    self.counts.skip(src, "no_subject_run")
                    continue
                if markers is None:
                    markers = self.reader.edit_markers(pull["number"])
                if r["id"] not in markers:
                    raise HarnessError("input_fetch_failed", "a review has no GraphQL edit marker")
                edited = markers[r["id"]] is not None and markers[r["id"]] > r["submitted_at"]
                codes = r["reasons"]
                if edited and codes:
                    self.counts.skip(src, "ignored_reason_line", len(codes))
                    codes = []
                # item_ref keeps the REST (database) review ID, never the GraphQL node ID.
                for cls in self.reasons.classes(codes):
                    self.emit(src, owner[1], None, drafting, None, [cls],
                              [f"{self.reader.repo}#{pull['number']} review {r['id']}"], r["submitted_at"],
                              reason_list_version=self.reasons.version)


# --- last covered day -------------------------------------------------------------------------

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


# --- CLI --------------------------------------------------------------------------------------

def summary_markdown(counts):
    w = counts["window"]
    rows = "".join(
        f"| {s} | {v['status']}{' (' + v['reason'] + ')' if v['reason'] else ''} | {v['records']} | "
        f"{sum(v['dropped'].values())} | {sum(v['skipped'].values())} |\n"
        for s, v in counts["sources"].items())
    drops = "".join(f"- {s}: {', '.join(f'{k} {n}' for k, n in {**v['dropped'], **v['skipped']}.items())}\n"
                    for s, v in counts["sources"].items() if v["dropped"] or v["skipped"])
    return ("### Experience harvest (S-DEVOPS-061)\n\nCounts only; no record content.\n\n"
            f"Window: {w['first_day'] or 'none'} to {w['last_day'] or 'none'} · last covered day: "
            f"{counts['last_covered_day'] or 'none'} · records: {counts['records']}\n\n"
            "| Source | Status | Records | Dropped | Skipped |\n| --- | --- | --- | --- | --- |\n" + rows
            + ("\n" + drops if drops else ""))


def write_text(path, text, mode=0o644):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


def cmd_run(args, api=None):
    today = parse_day(args.today, "today") if args.today else dt.datetime.now(dt.timezone.utc).date()
    lc = args.last_covered if args.last_covered in ("none", "missing") else parse_day(args.last_covered, "last covered day")
    first_day = parse_day(args.first_day, "first_day") if args.first_day else None
    last_day = parse_day(args.last_day, "last_day") if args.last_day else None
    first, last, new_last = compute_window(args.mode, today, lc, first_day, last_day)
    reader = Reader(api or GhApi(), args.repo)
    harvest = Harvest(reader, load_operator_ids(args.operators), load_identities(args.identities),
                      CodeLists(args.staff_root), args.run_id)
    records = harvest.run(first, last)
    handoff = records + ([harvest.counts_record()] if first is not None else [])
    counts = {"window": {"first_day": first.isoformat() if first else None,
                         "last_day": last.isoformat() if last else None},
              "last_covered_day": new_last.isoformat() if new_last else None,
              "records": len(records), "handoff": len(handoff), "sources": harvest.counts.as_dict()}
    write_text(args.out_records, json.dumps(handoff, sort_keys=True) + "\n", 0o600)
    write_text(args.out_counts, json.dumps(counts, sort_keys=True) + "\n")
    if new_last:
        write_text(args.out_last_covered, new_last.isoformat() + "\n")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as fh:
            fh.write(summary_markdown(counts))
    print(f"experience harvest: window {counts['window']['first_day']}..{counts['window']['last_day']}, "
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
