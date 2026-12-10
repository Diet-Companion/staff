"""The record step of the `record` trust level: open a hand-off and store its records (S-DEVOPS-060).

Runs only in the human-authored `record` job (templates/record-job.yml), which alone holds
the hand-off private key and the ledger writer token (S-DEVOPS-018, S-DEVOPS-059). The
ciphertext and the producer's plain count come from the environment, never from argv,
so nothing prints them expanded; the private key too. The plaintext is never printed,
logged or written to the step summary: the output is counts only (S-DEVOPS-059).

Steps, for each record (S-DEVOPS-060):
  1. validate its record_kind against the kinds the producer may send, and the record
     against schemas/run-log-entry.schema.json (S-GEN-031);
  2. actor check (S-GEN-071): a verdict_update's verdict_by must be an account in
     governance/operators.yml, and so must its verdict_by_id (the account ID) when it carries
     one (verdict_record.py always does). A verdict, label or timing event with no actor field
     to check is dropped (no such kind is defined in the schema yet);
  3. redaction check (S-SEC-004);
  4. route by producer and set (S-DEVOPS-059): live records go to the ledger repo. Records
     from the eval runner or staff-evals-private, records with an eval_set or
     seeded_bug_set, verdicts on an item in staff-evals-private, and anything from a
     producer this script doesn't know go to eval-records/. That storage doesn't exist
     yet, so those records are dropped and counted as route_unavailable, never written to
     the ledger. Routing is checked before the schema, so an eval record is counted as
     route_unavailable even when its kind isn't in the ledger schema;
  5. an experience record whose key (source, item_ref, class_code) is already in this
     month's ledger issues, or earlier in the same hand-off, is skipped and counted as a
     duplicate-key skip. So is a verdict_update from the verdict recorder (source type label,
     unlabel, merge, close, reopen or verdict_line) whose key, the event's own URL (append_run_log.record_key), is already
     there, so a verdict window covered twice appends nothing new;
  6. append it to the ledger through append_run_log.py's Ledger (paced, with backoff).

The harvest's counts (an ops_event `harvest_counts`, producer `check` only) and the verdict
recorder's counts (`verdict_counts`, producer `router` only) are processed after every other record
of the hand-off: the record step first adds its duplicate-key skips per source, then runs steps 1
to 6 on it (S-DEVOPS-060 Harvest counts). The copied-helpers parity test's count (`parity_counts`,
producer `parity` only, from its runs on pushes to staff main) is one count with no sources.

A record that fails a step is dropped, never stored raw, and counted with its reason. The
job fails (exit 2, record_dropped) when the hand-off doesn't open or doesn't match its
count, when any record is dropped, route_unavailable included, or when an append fails,
so every loss shows in the run history the digest reads (S-DEVOPS-021). Skips are not
failures.

CLI (the hand-off comes from STAFF_HANDOFF_CIPHERTEXT, STAFF_HANDOFF_COUNT and
STAFF_HANDOFF_PRIVATE_KEY):
  record.py --producer P (--ledger OWNER/NAME --writer LOGIN | --jsonl F)
            [--source-repo OWNER/NAME] [--operators governance/operators.yml]
"""
import argparse
import os

import append_run_log as arl
import handoff
from common import HarnessError, run_main
from contract import load_operator_ids, load_operators
from redact_check import scan

HERE = os.path.dirname(os.path.abspath(__file__))
OPERATORS_PATH = os.path.join(os.path.dirname(HERE), "governance", "operators.yml")
EVAL_REPO = "staff-evals-private"
EVAL_PRODUCER = "eval"
# The producers of S-DEVOPS-060 and the record kinds each may send. A producer not listed
# here is unclassifiable, so its records route to eval-records/.
PRODUCERS = {
    "router": {"verdict_update", "timing", "ops_event"},        # verdict, label and digest events; the
                                                                # verdict recorder stands in for it
    "agent": {"agent_run"},                                     # agent write and hand-off jobs
    "mutation-gate": {"agent_run"},                             # the gate's report job (S-QA-046)
    "check": {"check_outcome", "experience", "ops_event"},      # check jobs; the harvest's counts
    "interview": {"agent_run", "timing"},                       # interview launch and hand-off (S-DEVOPS-025)
    "ops": {"ops_event"},                                       # ops jobs
    "parity": {"ops_event"},                                    # staff's copied-helpers parity job (S-GEN-022)
    EVAL_PRODUCER: None,                                        # the eval runner: everything to eval-records/
}
ACTOR_KINDS = {"verdict_update", "timing"}
# verdict_update source types written by verdict_record.py: keyed by the event URL, skipped when known.
RECORDER_VERDICTS = {"label", "unlabel", "merge", "close", "reopen", "verdict_line"}
# The verdict_counts source a recorder type's duplicate-key skips go to: a removal counts with labels.
COUNT_SOURCE = {"unlabel": "label"}
# ops_event kinds and the producers that may send them. The harvest's counts come only from the
# harvest, a check job (S-DEVOPS-060 Harvest counts).
OPS_EVENTS = {"harvest_counts": {"check"}, "verdict_counts": {"router"}, "parity_counts": {"parity"}}
REASONS = ("handoff_invalid", "not_object", "kind_not_allowed", "kind_unsupported", "schema_invalid",
           "actor_not_operator", "actor_unverifiable", "redaction_hit", "route_unavailable", "store_failed")


def _repo_name(ref):
    """'owner/name' or 'owner/name#12' -> 'name'."""
    return str(ref or "").split("#", 1)[0].rsplit("/", 1)[-1]


def is_eval(record, producer, source_repo):
    """True when the record belongs in eval-records/, or can't be classified (S-GEN-010)."""
    if producer not in PRODUCERS or producer == EVAL_PRODUCER or _repo_name(source_repo) == EVAL_REPO:
        return True
    if record.get("eval_set") is not None or record.get("seeded_bug_set") is not None:
        return True
    return record.get("record_kind") == "verdict_update" and _repo_name(record.get("target_ref")) == EVAL_REPO


class Counts:
    def __init__(self, received):
        self.received = received
        self.appended = 0
        self.skipped = 0
        self.skipped_by_source = {}
        self.dropped = {}

    def drop(self, reason, n=1):
        assert reason in REASONS, reason
        self.dropped[reason] = self.dropped.get(reason, 0) + n

    def total_dropped(self):
        return sum(self.dropped.values())

    def line(self):
        drops = ", ".join(f"{k} {v}" for k, v in sorted(self.dropped.items())) or "none"
        return (f"record: received {self.received}, appended {self.appended}, "
                f"duplicate-key skips {self.skipped}, dropped {self.total_dropped()} ({drops})")

    def summary(self):
        rows = [("received", self.received), ("appended", self.appended),
                ("duplicate-key skips: experience or verdict key already in the ledger", self.skipped)]
        rows += [(f"dropped: {k}", v) for k, v in sorted(self.dropped.items())]
        return ("### Record (S-DEVOPS-060)\n\nCounts only; no record content.\n\n| | Count |\n| --- | --- |\n"
                + "".join(f"| {k} | {v} |\n" for k, v in rows))


class JsonlTarget:
    """A local JSONL file in place of the ledger, for tests and manual runs."""

    def __init__(self, path):
        self.path = path

    def month_entries(self, month):
        if not os.path.exists(self.path):
            return []
        return [e for e in arl.read_jsonl(self.path) if e["logged_at"][:7] == month]

    def append(self, entry):
        arl.append_jsonl(self.path, entry)


class LedgerTarget:
    """The ledger repo, read and written with the writer token only (S-DEVOPS-060 Ledger reads)."""

    def __init__(self, ledger):
        self.ledger = ledger

    def month_entries(self, month):
        entries, _ = arl.entries_from_comments(self.ledger.comments(month=month), self.ledger.writer)
        return entries

    def append(self, entry):
        self.ledger.append(entry)


def recorder_verdict(entry):
    return entry["record_kind"] == "verdict_update" and entry["source"]["type"] in RECORDER_VERDICTS


def dedupe_key(entry):
    """The step-5 key, or None for a record that is never skipped."""
    if entry["record_kind"] == "experience":
        return arl.experience_key(entry)
    if recorder_verdict(entry) and entry["source"]["ref"]:
        return arl.record_key(entry)
    return None


def process(records, producer, source_repo, operators, target, counts, logged_at=None, operator_ids=None):
    """Run steps 1 to 6 on each record. Mutates `counts`; returns nothing. `operator_ids` are the
    operators' account IDs; None when they can't be read, so a record with verdict_by_id is dropped."""
    allowed = PRODUCERS.get(producer)
    month_keys = {}

    def known_keys(month):
        if month not in month_keys:
            month_keys[month] = {k for k in map(dedupe_key, target.month_entries(month)) if k is not None}
        return month_keys[month]

    # The harvest's counts go last, so they can carry this hand-off's duplicate-key skips.
    def is_counts(r):
        return isinstance(r, dict) and r.get("record_kind") == "ops_event"
    ordered = [r for r in records if not is_counts(r)] + [r for r in records if is_counts(r)]

    for i, record in enumerate(ordered):
        if not isinstance(record, dict):
            counts.drop("not_object")
            continue
        kind = record.get("record_kind")
        # Step 4 first while eval-records/ doesn't exist: an eval record is never stored here.
        if is_eval(record, producer, source_repo):
            counts.drop("route_unavailable")
            continue
        # Step 1.
        if allowed is not None and kind not in allowed:
            counts.drop("kind_not_allowed")
            continue
        if kind not in arl.KINDS:
            counts.drop("kind_unsupported")
            continue
        if kind == "ops_event":
            if producer not in OPS_EVENTS.get(record.get("event"), ()):
                counts.drop("kind_not_allowed")
                continue
            record = with_duplicate_key_skips(record, counts.skipped_by_source)
        entry = arl.entry_from_record(record, logged_at)
        if arl.schema_error(entry):
            counts.drop("schema_invalid")
            continue
        # Step 2.
        if kind in ACTOR_KINDS:
            actor = entry.get("verdict_by")
            if not actor:
                counts.drop("actor_unverifiable")
                continue
            if actor.lower() not in operators:
                counts.drop("actor_not_operator")
                continue
            if "verdict_by_id" in entry:
                if operator_ids is None:
                    counts.drop("actor_unverifiable")
                    continue
                if entry["verdict_by_id"] not in operator_ids:
                    counts.drop("actor_not_operator")
                    continue
        # Step 3.
        if scan(entry):
            counts.drop("redaction_hit")
            continue
        # Step 5.
        key = dedupe_key(entry)
        if key is not None:
            keys = known_keys(entry["logged_at"][:7])
            if key in keys:
                counts.skipped += 1
                src = entry["source"] if kind == "experience" else entry["source"]["type"]
                src = COUNT_SOURCE.get(src, src)
                counts.skipped_by_source[src] = counts.skipped_by_source.get(src, 0) + 1
                continue
            keys.add(key)
        # Step 6.
        try:
            target.append(entry)
        except HarnessError:
            counts.drop("store_failed", len(ordered) - i)
            raise
        counts.appended += 1


def with_duplicate_key_skips(record, skipped_by_source):
    """A copy of a harvest_counts record whose sources carry the record step's duplicate-key skips.
    A source the harvest didn't count but whose records were skipped gets an entry of its own.
    Any value the sender put there is replaced: only this step knows it."""
    out = dict(record)
    sources = out.get("sources")
    if not isinstance(sources, dict):
        return out
    sources = {s: (dict(v) if isinstance(v, dict) else v) for s, v in sources.items()}
    for src, n in skipped_by_source.items():
        sources.setdefault(src, {"records": 0, "dropped": {}, "skipped": {}})
    for src, v in sources.items():
        if isinstance(v, dict):
            v["duplicate_key_skips"] = skipped_by_source.get(src, 0)
    out["sources"] = sources
    return out


def read_handoff(environ):
    """(records, expected count). The private key is removed from the environment once read, so
    no child process (gh) inherits it."""
    count_text = environ.get(handoff.ENV_COUNT)
    try:
        expected = handoff.parse_count(count_text)
    except HarnessError:
        expected = None
    try:
        key = handoff.private_key_from_env(environ)
    finally:
        environ.pop(handoff.ENV_PRIVATE_KEY, None)
    ciphertext = environ.pop(handoff.ENV_CIPHERTEXT, None)
    if expected == 0 and not (ciphertext or "").strip():
        return [], 0
    return handoff.open_sealed(ciphertext, count_text, key), expected


def write_summary(counts, path):
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(counts.summary())


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--producer", required=True, help="who produced the hand-off: " + ", ".join(PRODUCERS))
    ap.add_argument("--source-repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                    help="OWNER/NAME of the producing repo (default: GITHUB_REPOSITORY)")
    dst = ap.add_mutually_exclusive_group(required=True)
    dst.add_argument("--ledger", help="OWNER/NAME of the ledger repo (S-DEVOPS-059)")
    dst.add_argument("--jsonl", help="a local JSONL file instead, for tests and manual runs")
    ap.add_argument("--writer", default=os.environ.get(arl.WRITER_ENV),
                    help="with --ledger: the ledger writer app's bot login")
    ap.add_argument("--operators", default=OPERATORS_PATH)
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    args = ap.parse_args()

    operators = load_operators(args.operators)
    try:
        operator_ids = load_operator_ids(args.operators)
    except HarnessError:
        operator_ids = None     # records with verdict_by_id are then dropped as actor_unverifiable
    target = (LedgerTarget(arl.Ledger(args.ledger, args.writer)) if args.ledger else JsonlTarget(args.jsonl))
    try:
        records, _ = read_handoff(os.environ)
    except HarnessError as err:
        if err.reason != "handoff_invalid":
            raise
        try:
            expected = handoff.parse_count(os.environ.get(handoff.ENV_COUNT))
        except HarnessError:
            expected = 0
        counts = Counts(expected)
        counts.drop("handoff_invalid", max(expected, 1))
        print(counts.line())
        write_summary(counts, args.summary)
        raise
    counts = Counts(len(records))
    try:
        process(records, args.producer, args.source_repo, operators, target, counts, operator_ids=operator_ids)
    finally:
        print(counts.line())
        write_summary(counts, args.summary)
    if counts.total_dropped():
        raise HarnessError("record_dropped", f"{counts.total_dropped()} record(s) dropped; see the counts above")


if __name__ == "__main__":
    run_main(main)
