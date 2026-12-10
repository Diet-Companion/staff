"""Experience report (S-GEN-075), per agent, as of a given day. No model. Human-authored (S-GEN-025).

Reads outcome-store JSONL (append_run_log.py export of the ledger repo; S-GEN-010) and prints a
report of class codes, counts, rates and item references only, never free text. The report is
printed, never committed (S-GEN-012). Entries logged after --date are ignored, so a date
reproduces the report: the store is append-only.

Items (S-GEN-074):
- `experience` records, one per key (source, item_ref, class_code), however many records carry it;
- harness refusals, read from `agent_run.refusal_codes`: each code once per run, subject run = the
  refused run. A code not in the agent's code-list refusal groups counts as `other`.
Every item whose subject run has an `eval_set` is dropped and counted.

Dating (S-GEN-075 "Dating"):
- an experience item is placed by its `event_at`, never by its append time; a harness refusal by
  its run's `ended_at`. A record without one falls back to its append time (`logged_at`);
- two kinds of fallback-dated item stay out of the recurring-class count and are shown per agent as
  undated instead: an experience record without `event_at` (a harvest can append it long after the
  event), and a refusal on a run record without `ended_at` appended up to --move-end, the end of the
  S-DEVOPS-062 move (set once in the ops configuration; an installation with no move passes none).
  A refusal appended after it keeps its append time and counts.

Counting (S-GEN-075):
- reviewer findings, defect items and design requests count once a verdict confirms them. Only
  `accepted` confirms (S-BA-042). Per item, the latest verdict by `verdict_at` of the first kind
  that has one (S-GEN-071 Verdict lines, S-GEN-075 Verdict per finding):
  - reviewer finding: a verdict line naming its finding ID, then a `verdict review` line resolved to
    its comment. A label never judges a finding. A numbered ID is judged only by a line resolved to
    the finding's own comment; a content-derived `finding_id` by every line naming it on the same PR
    or ticket after the finding was posted (its `event_at`; without one, only its own comment's).
    S-BA-006 per-finding dispositions don't reach the ledger, so they are not applied (stated in the
    report);
  - defect item (`D-n`) and design request (`DR-n`) (docs/decisions.md, 2026-12-10): a verdict line
    resolved to its comment naming its ID, then a `/review` item verdict on the posting run, then a
    verdict label (not withdrawn) or `/review` run verdict on the posting run, on the same PR or
    ticket for a label. Merges and closes judge PRs, never items (S-GEN-071 Readers);
- a finding on a human PR (subject run = the reviewer's own run, S-GEN-074) counts only in the
  reviewer's findings by verdict: never a class, so never recurring (S-GEN-075 Class key);
- failed checks, review rounds and harness refusals count when they happen; questions are harvested
  only once final, so they count as they are.
- a failed-check code marked `signoff` in its code list counts only toward the agent's flag rate.
- every changes-requested review counts toward the agent's round rate, each review ID once whatever
  its codes. A coded round (`review_round.<code>`) is also a class. `review_round.none`,
  `review_round.other` and the harvest's earlier `round_N` classes count only toward the round rate.

Sections: counts; undated items; recurring classes; class rates per skill version; review rounds;
flag rates; recommendation overrides; harness refusals; reviewer findings by verdict
(false-positive classes); lesson follow-up. --counts-only prints only the per-agent counts the
digest shows (S-GEN-063).

CLI:
  experience_report.py --log log.jsonl [--log ...] --date YYYY-MM-DD [--format text|markdown]
                       [--code-lists-root plugins] [--move-end YYYY-MM-DDTHH:MM:SSZ] [--counts-only]
"""
import argparse
import datetime
import glob
import json
import os
import re
from collections import Counter, defaultdict

from append_run_log import dedupe, experience_key, read_jsonl
from common import HarnessError, run_main
from report import Doc, pct

HERE = os.path.dirname(os.path.abspath(__file__))
STAFF_ROOT = os.path.dirname(HERE)

# Recurring class (S-GEN-075; starting values, docs/decisions.md, 2026-12-05).
RECURRING_MIN_ITEMS = 3
RECURRING_MIN_UNITS = 2
RECURRING_DAYS = 30

REFUSAL = "harness_refusal"
ROUND = "changes_requested"
CODED_ROUND = re.compile(r"^review_round\.([a-z][a-z0-9_]*)$")
UNCODED_ROUNDS = {"review_round.none", "review_round.other"}     # only the round rate (S-GEN-075)
GATED = ("reviewer_finding", "defect_item", "design_request")      # count only once confirmed
SOURCES = ("reviewer_finding", "failed_check", "changes_requested", "defect_item", "design_request",
           "question", REFUSAL)
# verdict_update values (S-BA-042) and S-GEN-071 label values, as the report reads them.
VERDICT_STATE = {"accepted": "confirmed", "confirmed": "confirmed", "edited": "edited",
                 "rejected": "rejected", "duplicate": "duplicate", "unclear": "unclear"}
STATES = ("confirmed", "edited", "rejected", "duplicate", "unclear", "no verdict yet")
# A run that produced nothing can't be a subject run.
NOT_SUBJECT = {"skipped_by_switch"}
# Triggers whose ref is the run's PR or ticket; any other trigger (schedule, dispatch, push) has
# none, and its UTC run day is the refusal recurrence unit (S-GEN-074).
REF_TRIGGERS = {"label", "comment", "pull_request"}
UNKNOWN_AGENT = "(subject run not in ledger)"
UNKNOWN_VERSION = "(run not in ledger)"
OTHER = "other"
PR_REF = re.compile(r"^([A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}#[0-9]{1,10})(?![0-9])")
TIMESTAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
# Verdict sources (S-GEN-071): precision readers take labels and verdict lines, never merges or closes.
LABEL_SOURCES = {"label", "digest_tick"}
REMOVAL_SOURCES = {"unlabel", "digest_tick"}
LEGACY_SOURCES = {"comment", "cli"}       # log_review.py's /review
LINE = "verdict_line"
REVIEW_LINE = "review"
# Item IDs the write stage numbers (S-GEN-071 Item IDs); any other ID is a content-derived finding_id.
NUMBERED_ID = re.compile(r"^(D|DR|P|Q|SI|M)-[0-9]+$")
# A resolved staff comment's URL, as the comment ref the harvest writes in item_ref.
COMMENT_URL = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100})/(?:issues|pull)/"
                         r"([0-9]{1,10})#issuecomment-([0-9]{1,20})$")


def end_of(day):
    return f"{day.isoformat()}T23:59:59Z"


def day_of(ts):
    return datetime.date.fromisoformat(ts[:10])


def round_only(source, code):
    """A review round that says nothing about what went wrong: `review_round.none`, `.other`, or
    an earlier `round_N` class. It counts toward the round rate and is never a class."""
    if source != ROUND:
        return False
    return not (len(code) == 1 and CODED_ROUND.match(code[0]) and code[0] not in UNCODED_ROUNDS)


# --- code lists -------------------------------------------------------------------------------

class CodeLists:
    """The plugins' code lists (harness/schemas/code-list.schema.json), read for `signoff` marks
    and refusal codes. A missing root gives empty lists: every refusal code is then `other`."""

    def __init__(self, root):
        self.lists = []
        paths = sorted(glob.glob(os.path.join(root, "*", "schemas", "code-lists.json")))
        core = os.path.join(HERE, "schemas", "code-lists.json")       # staff-core's, once it exists
        for path in paths + ([core] if os.path.exists(core) else []):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.lists.append(json.load(fh))
            except (OSError, ValueError):
                raise HarnessError("log_invalid", f"cannot read code list {path}") from None

    def signoff(self, check, code):
        for data in self.lists:
            entry = (((data.get("checks") or {}).get(check) or {}).get("codes") or {}).get(code)
            if entry and entry.get("signoff"):
                return True
        return False

    def refusal_code(self, agent, code, review_type=None):
        """`code` if a refusal group covering the agent lists it, else `other`. Records name the shared
        reviewer `reviewer`; its eval unit is `reviewer/<type>`, and a refused run has no type, so any
        reviewer group then covers it."""
        for data in self.lists:
            for group in (data.get("refusals") or {}).values():
                agents = group.get("agents") or []
                if agent == "reviewer":
                    covered = (f"reviewer/{review_type}" in agents if review_type
                               else any(a.startswith("reviewer/") for a in agents))
                else:
                    covered = agent in agents
                if (covered or "*" in agents) and code in (group.get("codes") or {}):
                    return code
        return OTHER


# --- loading ----------------------------------------------------------------------------------

def load(paths, day):
    """Entries logged up to the end of `day` (UTC), and how many experience records repeated a key.
    agent_run and verdict_update: the latest logged per record key (append_run_log.dedupe).
    experience: the first logged per key, so a re-harvest doesn't move the item's date."""
    cutoff = end_of(day)
    raw = [e for p in paths for e in read_jsonl(p) if e["logged_at"] <= cutoff]
    first, repeats = {}, 0
    for e in sorted((e for e in raw if e["record_kind"] == "experience"), key=lambda e: e["logged_at"]):
        key = experience_key(e)
        if key in first:
            repeats += 1
        else:
            first[key] = e
    rest = dedupe([e for e in raw if e["record_kind"] != "experience"])
    return rest + list(first.values()), repeats


# --- items ------------------------------------------------------------------------------------

class Report:
    def __init__(self, entries, day, code_lists, repeats=0, move_end=None):
        self.day, self.code_lists, self.repeats, self.move_end = day, code_lists, repeats, move_end
        self.runs = {e["run_id"]: e for e in entries if e["record_kind"] == "agent_run"}
        self.experience = [e for e in entries if e["record_kind"] == "experience"]
        self.verdict_records = [e for e in entries if e["record_kind"] == "verdict_update"]
        self._verdicts()
        self.dropped_eval = Counter()        # source -> items dropped for an eval_set subject run
        self.items = self._items()

    # verdicts

    def _verdicts(self):
        """Index the verdict records the item verdicts read (S-GEN-071), each list oldest first:
        - lines[(comment ref, item ID)] and lines_on[(PR or ticket, item ID)]: (verdict_at, value) of
          verdict lines, by the comment they resolve to and by where they were posted;
        - review_lines[comment ref]: `verdict review` lines on that staff-review comment;
        - labels[(PR or ticket, run)]: verdict labels not withdrawn since, and runs[run]: `/review`
          run verdicts; legacy_items[(run, item ID)]: `/review` item verdicts."""
        self.lines, self.lines_on = defaultdict(list), defaultdict(list)
        self.review_lines, self.labels = defaultdict(list), defaultdict(list)
        self.legacy_runs, self.legacy_items = defaultdict(list), defaultdict(list)
        recs = sorted(self.verdict_records, key=lambda v: (v["verdict_at"], v["source"]["ref"] or "", v["logged_at"]))
        withdrawn = {v["withdraws"] for v in recs if v["source"]["type"] in REMOVAL_SOURCES and v.get("withdraws")}
        for v in recs:
            kind, value, at = v["source"]["type"], v["human_verdict"], v["verdict_at"]
            if value not in VERDICT_STATE:
                continue                    # withdrawals and time-only records
            if kind == LINE and v.get("item_ref") and v.get("resolved_ref"):
                item, comment = v["source"].get("item"), self.comment_ref(v["resolved_ref"])
                if item == REVIEW_LINE:
                    self.review_lines[comment].append((at, value))
                elif item:
                    self.lines[(comment, item)].append((at, value))
                    self.lines_on[(v["item_ref"][0], item)].append((at, value))
            elif kind in LABEL_SOURCES and v["run_id"] and v["source"]["ref"] not in withdrawn:
                self.labels[(v["target_ref"], v["run_id"])].append((at, value))
            elif kind in LEGACY_SOURCES and v["run_id"]:
                self.legacy_runs[v["run_id"]].append((at, value))
                for item, verdict in (v.get("items") or {}).items():
                    self.legacy_items[(v["run_id"], item)].append((at, verdict))

    @staticmethod
    def comment_ref(url):
        """A resolved post's URL as the harvest's comment ref, `owner/repo#N comment ID`; an issue body
        (no comment anchor) keeps its URL, which no experience item names."""
        m = COMMENT_URL.match(url or "")
        return f"{m.group(1)}#{m.group(2)} comment {m.group(3)}" if m else url

    @staticmethod
    def latest(*candidates):
        """The value of the latest (verdict_at, value) of the first non-empty candidate list."""
        for found in candidates:
            if found:
                return max(found, key=lambda f: f[0])[1]
        return None

    def finding_verdict(self, e):
        """S-GEN-075 Verdict per finding: a line naming the finding first, then a `verdict review`
        line on its comment. A label never judges a finding."""
        comment, fid = e["item_ref"][0], e["item_ref"][-1]
        named = list(self.lines.get((comment, fid), []))
        m = PR_REF.match(comment)
        if not NUMBERED_ID.match(fid) and m and e.get("event_at"):
            # A content-derived finding_id: every line naming it on that PR or ticket after it was posted.
            named += [f for f in self.lines_on.get((m.group(1), fid), []) if f[0] > e["event_at"]]
        return self.latest(named, self.review_lines.get(comment))

    def item_verdict(self, e, run_id):
        """Defect items and design requests (docs/decisions.md, 2026-12-10): their own line first, else
        a verdict label on the posting run; `/review` verdicts rank as a line or a label would."""
        comment, iid = e["item_ref"][0], e["item_ref"][-1]
        m = PR_REF.match(comment)
        labels = list(self.labels.get((m.group(1), run_id), [])) if m else []
        return self.latest(self.lines.get((comment, iid)), self.legacy_items.get((run_id, iid)),
                           labels + self.legacy_runs.get(run_id, []))

    @staticmethod
    def state_of(verdict):
        return VERDICT_STATE.get(verdict, "no verdict yet") if verdict else "no verdict yet"

    # runs

    def is_eval(self, run_id):
        run = self.runs.get(run_id)
        return bool(run and run.get("eval_set"))

    def version(self, run):
        if run is None:
            return UNKNOWN_VERSION
        return run.get("skill_version") or (run.get("plugin_versions") or {}).get(run["plugin"]) or "unknown"

    def subject_runs(self):
        """Live subject runs per (agent, skill version), and per agent."""
        per_version, per_agent = Counter(), Counter()
        for run in self.runs.values():
            if run.get("eval_set") or run["status"] in NOT_SUBJECT:
                continue
            per_version[(run["agent"], self.version(run))] += 1
            per_agent[run["agent"]] += 1
        return per_version, per_agent

    def run_time(self, run):
        """(time, dated) for a run: its `ended_at`, or its append time. A run record without
        `ended_at` appended up to the end of the S-DEVOPS-062 move is undated: the move gave months
        of history one append time (S-GEN-075)."""
        if run.get("ended_at"):
            return run["ended_at"], True
        return run["logged_at"], self.move_end is None or run["logged_at"] > self.move_end

    # items

    def _items(self):
        items = []
        for e in self.experience:
            subject = e["drafting_run_id"]
            if self.is_eval(subject):
                self.dropped_eval[e["source"]] += 1
                continue
            run = self.runs.get(subject)
            source, code = e["source"], tuple(e["class_code"])
            own = False
            if source == "reviewer_finding":
                # The subject agent comes from the subject run; the checklist is the block's agent.
                agent, checklist = (run["agent"] if run else UNKNOWN_AGENT), e["agent"]
                state = self.state_of(self.finding_verdict(e))
                # On a human PR the subject run is the reviewer's own (S-GEN-074): only its own counts.
                own = subject == e["source_run_id"]
            else:
                agent, checklist = e["agent"], None
                state = self.state_of(self.item_verdict(e, subject)) if source in GATED else None
            m = PR_REF.match(e["item_ref"][0])
            event_at = e.get("event_at")
            items.append({
                "source": source, "agent": agent, "checklist": checklist, "code": code,
                "ref": tuple(e["item_ref"]), "unit": m.group(1) if m else e["item_ref"][0],
                # Placed by its event, never by its append time; no event_at: undated (S-GEN-075).
                "date": day_of(event_at or e["logged_at"]), "dated": event_at is not None,
                "run": run, "version": self.version(run), "state": state,
                "counting": state == "confirmed" if source in GATED else True,
                "signoff": source == "failed_check" and len(code) >= 2 and self.code_lists.signoff(code[0], code[1]),
                "round_only": round_only(source, code), "own_review": own,
            })
        for run in self.runs.values():
            codes = run.get("refusal_codes") or []
            if not codes:
                continue
            if run.get("eval_set"):
                self.dropped_eval[REFUSAL] += len(set(codes))
                continue
            trigger = run["trigger"]
            unit = trigger["ref"] if trigger["type"] in REF_TRIGGERS else run["created_at"][:10]
            when, dated = self.run_time(run)
            for code in sorted({self.code_lists.refusal_code(run["agent"], c, (run.get("role") or {}).get("artifact_type")) for c in codes}):
                items.append({
                    "source": REFUSAL, "agent": run["agent"], "checklist": None, "code": (code,),
                    "ref": (run["run_id"],), "unit": unit, "date": day_of(when), "dated": dated, "run": run,
                    "version": self.version(run), "state": None, "counting": True, "signoff": False,
                    "round_only": False, "own_review": False,
                })
        return items

    @staticmethod
    def class_key(item):
        code = " / ".join(item["code"])
        if item["checklist"]:
            code = f"{item['checklist']}: {code}"      # severity is per checklist, never across
        return item["agent"], item["source"], code

    def classes(self):
        """Counting items per class key: signoff codes, uncoded review rounds and findings on human PRs
        are never a class (S-GEN-075)."""
        out = defaultdict(list)
        for i in self.items:
            if i["counting"] and not i["signoff"] and not i["round_only"] and not i["own_review"]:
                out[self.class_key(i)].append(i)
        return out

    def recurring(self):
        """Class key -> (items in window, distinct units) for each recurring class. The window holds
        the dated items whose event falls in it."""
        start = self.day - datetime.timedelta(days=RECURRING_DAYS - 1)
        out = {}
        for key, items in self.classes().items():
            recent = [i for i in items if i["dated"] and start <= i["date"] <= self.day]
            units = sorted({i["unit"] for i in recent})
            if len(recent) >= RECURRING_MIN_ITEMS and len(units) >= RECURRING_MIN_UNITS:
                out[key] = (len(recent), units)
        return out

    def undated(self):
        """agent -> (experience items without event_at, refusals before the move end)."""
        out = defaultdict(lambda: [0, 0])
        for i in self.items:
            if not i["dated"]:
                out[i["agent"]][i["source"] == REFUSAL] += 1
        return {a: tuple(v) for a, v in out.items()}

    def rounds(self):
        """agent -> {review ID: kind}, each changes-requested review once whatever its codes. kind:
        `coded` if any item names a reason, else `uncoded` (none/other), else `earlier` (round_N)."""
        rank = {"earlier": 0, "uncoded": 1, "coded": 2}
        out = defaultdict(dict)
        for i in self.items:
            if i["source"] != ROUND:
                continue
            code = i["code"][0] if len(i["code"]) == 1 else ""
            kind = "uncoded" if code in UNCODED_ROUNDS else "coded" if not i["round_only"] else "earlier"
            known = out[i["agent"]].get(i["ref"][0])
            if known is None or rank[kind] > rank[known[0]]:
                out[i["agent"]][i["ref"][0]] = (kind, i["run"] is not None)
        return out

    def agents(self):
        names = {i["agent"] for i in self.items}
        names |= {r["agent"] for r in self.runs.values() if not r.get("eval_set")}
        return sorted(names)


# --- output -----------------------------------------------------------------------------------

def rate(num, den):
    return "n/a" if not den else f"{num / den:.2f}"


def table(doc, headers, rows):
    if doc.md:
        rows = [[str(c).replace("|", "\\|") for c in r] for r in rows]
    doc.table(headers, rows)


def lessons_counts(agent):
    """Lessons due for review, flagged and unmeasured (S-GEN-076). There is no lessons source yet:
    TODO read lessons (ID, class keys, report date, pin-bump date) once S-GEN-076's format exists."""
    return 0, 0, 0


def counts_only(rep, fmt):
    doc = Doc(fmt)
    doc.heading(f"Experience counts as of {rep.day.isoformat()}", 1)
    recurring = Counter(k[0] for k in rep.recurring())
    rows = [[a, recurring[a], *lessons_counts(a)] for a in rep.agents()]
    table(doc, ["Agent", "Recurring classes", "Lessons due", "Flagged lessons", "Unmeasured lessons"], rows)
    doc.para("No lessons source yet (S-GEN-076): lesson counts are 0.")
    return doc.text()


def full(rep, fmt):
    doc = Doc(fmt)
    day = rep.day
    doc.heading(f"Experience report as of {day.isoformat()}", 1)
    per_version, per_agent = rep.subject_runs()

    doc.heading("Counts")
    unknown_run = Counter(i["source"] for i in rep.items if i["run"] is None)
    awaiting = Counter((i["agent"], i["source"]) for i in rep.items if i["state"] == "no verdict yet")
    doc.bullets([
        f"Records read: {len(rep.runs)} agent_run, {len(rep.verdict_records)} verdict_update, "
        f"{len(rep.experience)} experience keys ({rep.repeats} repeated experience record(s) counted once).",
        f"Items: {len(rep.items)}, counting {sum(i['counting'] for i in rep.items)}.",
    ])
    rows = []
    for s in SOURCES:
        n = sum(1 for i in rep.items if i["source"] == s)
        if n or rep.dropped_eval[s]:
            rows.append([s, n, sum(1 for i in rep.items if i["source"] == s and i["counting"]),
                         sum(1 for i in rep.items if i["source"] == s and i["signoff"]),
                         unknown_run[s], rep.dropped_eval[s]])
    table(doc, ["Source", "Items", "Counting", "Sign-off", "Subject run not in ledger", "Dropped: eval_set"], rows)
    doc.para(("Verdicts: " if rep.verdict_records else "No verdicts yet: no verdict_update record as of this "
              "date. ") + "Reviewer findings, defect items and design requests count only once confirmed; "
             f"{sum(awaiting.values())} item(s) have no verdict yet.")
    if awaiting:
        table(doc, ["Agent", "Source", "No verdict yet"], [[a, s, n] for (a, s), n in sorted(awaiting.items())])
    doc.para("Reviewer findings take verdict lines only: a line naming the finding, else a `verdict review` "
             "line on its comment; a label never judges a finding. Defect items and design requests: their own "
             "line, else a verdict label on the posting run. Per-finding dispositions (S-BA-006 "
             "`review_dispositions`) don't reach the ledger: not applied.")

    doc.heading("Undated items")
    undated = rep.undated()
    table(doc, ["Agent", "Experience without event_at", "Refusals before the move end"],
          [[a, *undated[a]] for a in sorted(undated)])
    doc.para("Left out of the recurring-class count: they are placed by their append time, which can be "
             "far from their event. " + (f"Move end: {rep.move_end}." if rep.move_end else
                                         "No move end set: every refusal is placed by its run."))

    doc.heading(f"Recurring classes (>= {RECURRING_MIN_ITEMS} counting items, >= {RECURRING_MIN_UNITS} "
                f"PRs/tickets, last {RECURRING_DAYS} days)")
    rec = rep.recurring()
    table(doc, ["Agent", "Source", "Class code", "Items", "PRs/tickets (or run days)"],
          [[*k, n, ", ".join(units)] for k, (n, units) in sorted(rec.items())])

    doc.heading("Class rates per skill version")
    rows = []
    for key, items in sorted(rep.classes().items()):
        by_version = Counter(i["version"] for i in items)
        for version, n in sorted(by_version.items()):
            runs = per_version.get((key[0], version), 0) if version != UNKNOWN_VERSION else 0
            rows.append([*key, version, n, runs if version != UNKNOWN_VERSION else "n/a", rate(n, runs)])
    table(doc, ["Agent", "Source", "Class code", "Skill version", "Items", "Subject runs", "Rate"], rows)
    n_unknown = sum(1 for items in rep.classes().values() for i in items if i["run"] is None)
    doc.para(f"{n_unknown} counting item(s) have a subject run that isn't in the ledger (pre-recording runs); "
             "they have no skill version and no rate. Rates divide by known live runs only.")

    doc.heading("Review rounds")
    rounds = rep.rounds()
    rows = []
    for a in sorted(rounds):
        reviews = rounds[a].values()
        known = sum(1 for _, k in reviews if k)
        kinds = Counter(kind for kind, _ in reviews)
        rows.append([a, len(rounds[a]), kinds["coded"], kinds["uncoded"], kinds["earlier"], len(rounds[a]) - known,
                     per_agent.get(a, 0), rate(known, per_agent.get(a, 0))])
    table(doc, ["Agent", "Reviews", "Coded", "Uncoded", "Earlier round_N", "Subject run not in ledger",
                "Subject runs", "Rounds per run"], rows)
    doc.para("Each changes-requested review counts once, whatever its codes. Only coded rounds "
             "(`review_round.<code>`) are classes; `review_round.none`, `.other` and earlier `round_N` "
             "classes count only here.")

    doc.heading("Flag rates (sign-off codes)")
    flagged = [i for i in rep.items if i["signoff"]]
    rows = []
    for a in sorted({i["agent"] for i in flagged}):
        known = sum(1 for i in flagged if i["agent"] == a and i["run"] is not None)
        unknown = sum(1 for i in flagged if i["agent"] == a and i["run"] is None)
        rows.append([a, known, unknown, per_agent.get(a, 0), rate(known, per_agent.get(a, 0))])
    table(doc, ["Agent", "Flagged items", "Subject run not in ledger", "Subject runs", "Flags per run"], rows)

    doc.heading("Recommendation overrides")
    q = defaultdict(Counter)
    for i in rep.items:
        if i["source"] == "question":
            q[(i["agent"], i["code"][0])][i["code"][1] if len(i["code"]) > 1 else OTHER] += 1
    rows = [[a, kind, sum(c.values()), c["recommended"], c["alternative"], c["free"],
             pct(sum(c.values()) - c["recommended"], sum(c.values()))] for (a, kind), c in sorted(q.items())]
    table(doc, ["Agent", "Question kind", "Final", "Recommended", "Alternative", "Free", "Override share"], rows)

    doc.heading("Harness refusals")
    ref = Counter((i["agent"], i["code"][0]) for i in rep.items if i["source"] == REFUSAL)
    table(doc, ["Agent", "Refusal code", "Runs"], [[a, c, n] for (a, c), n in sorted(ref.items())])
    doc.para(f"Dropped for an eval_set run: {rep.dropped_eval[REFUSAL]}. Entries not appended by the ledger "
             "writer are dropped by the export (--writer) before the report reads them.")

    doc.heading("Reviewer findings by verdict (false-positive classes)")
    fp = defaultdict(Counter)
    for i in rep.items:
        if i["source"] == "reviewer_finding":
            fp[(i["checklist"], " / ".join(i["code"]))][i["state"]] += 1
    table(doc, ["Reviewer", "Class code", *STATES], [[r, c, *(cnt[s] for s in STATES)] for (r, c), cnt in sorted(fp.items())])
    own = sum(1 for i in rep.items if i["own_review"])
    doc.para("Rejected findings are the reviewer's false-positive classes. Severity is per checklist. "
             f"{own} finding(s) on human PRs count only here (S-GEN-075): never a class or a recurring class.")

    doc.heading("Lesson follow-up")
    doc.para("(none) No lessons source yet (S-GEN-076).")
    return doc.text()


def build(entries, day, code_lists, fmt="text", only_counts=False, repeats=0, move_end=None):
    rep = Report(entries, day, code_lists, repeats, move_end)
    return counts_only(rep, fmt) if only_counts else full(rep, fmt)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", action="append", required=True, help="outcome-store JSONL, repeatable")
    ap.add_argument("--date", required=True, help="as-of day, YYYY-MM-DD (UTC); later entries are ignored")
    ap.add_argument("--format", choices=["text", "markdown"], default="text")
    ap.add_argument("--code-lists-root", default=os.path.join(STAFF_ROOT, "plugins"),
                    help="the plugins/ directory holding <plugin>/schemas/code-lists.json")
    ap.add_argument("--move-end", help="end of the S-DEVOPS-062 move, YYYY-MM-DDTHH:MM:SSZ (UTC), from the ops "
                    "configuration; omit when the installation had no move")
    ap.add_argument("--counts-only", action="store_true", help="only the per-agent counts for the digest")
    args = ap.parse_args()
    try:
        day = datetime.date.fromisoformat(args.date)
    except ValueError:
        raise HarnessError("log_invalid", "--date must be YYYY-MM-DD") from None
    if args.move_end is not None and not TIMESTAMP.match(args.move_end):
        raise HarnessError("log_invalid", "--move-end must be YYYY-MM-DDTHH:MM:SSZ")
    entries, repeats = load(args.log, day)
    print(build(entries, day, CodeLists(args.code_lists_root), args.format, args.counts_only, repeats,
                args.move_end), end="")


if __name__ == "__main__":
    run_main(main)
