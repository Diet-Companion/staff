"""Copied-helpers parity test (S-GEN-022 Copied helpers, S-DEVOPS-060). Human-authored (S-GEN-025).

The verdict recorder (harness/verdict_record.py) copies helpers from the experience harvest
(harness/experience_harvest.py) instead of importing them, so a harvest-only patch stays eval-free.
This test runs each copy and its original on the same synthetic fixtures and counts the copies
whose results differ. It lives outside staff-core (harness/) on purpose: it ships in no release.

  copies     the window rules, the code-host client, the trailer rule, the agent branch prefixes,
             the plugin agent lists and the last-covered-day read, plus their constants. Only the
             workflow, artifact and job names differ by design, so the last-covered-day fixture is
             built from each module's own names.

Output is counts and copy names only: no fixture content, no record content. With --out-records it
also writes the parity test's `ops_event` (`parity_counts`): its run's run_id and one count, the
number of copies that differ, zero included (S-DEVOPS-060 Producers). The workflow sends it only
from runs on pushes to staff `main` (producer `parity`). Exit 1 when any copy differs, after the
record is written, so the job fails and the record still goes out.

CLI:
  copied_helpers_parity.py [--staff-root DIR] [--run-id ID --out-records F] [--summary F]
"""
import argparse
import datetime as dt
import importlib
import io
import json
import os
import stat
import sys
import tempfile
import zipfile
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
STAFF_ROOT = os.path.dirname(HERE)
EVENT = "parity_counts"
REPO = "acme/shop"
D = dt.date


def load_modules(staff_root=STAFF_ROOT):
    """(copy, original): verdict_record and experience_harvest from staff_root/harness."""
    harness = os.path.join(staff_root, "harness")
    if harness not in sys.path:
        sys.path.insert(0, harness)
    return importlib.import_module("verdict_record"), importlib.import_module("experience_harvest")


def outcome(fn, *args, **kwargs):
    """A call's result, or the error it raised as (class name, reason), so failures compare too."""
    try:
        return ("ok", fn(*args, **kwargs))
    except Exception as err:            # noqa: BLE001 - every failure mode is part of the result
        return ("error", type(err).__name__, getattr(err, "reason", None))


# --- one fixture run per copy --------------------------------------------------------------------

def constants(m):
    return {
        "MAX_DAYS": m.MAX_DAYS, "DATE_RE": m.DATE_RE.pattern, "RUN_ID": m.RUN_ID.pattern,
        "REPO_RE": m.REPO_RE.pattern, "TRAILER": m.TRAILER.pattern, "ARTIFACT_FILE": m.ARTIFACT_FILE,
        "RETRYABLE": m.RETRYABLE.pattern, "WORKING_IDENTITIES": tuple(m.WORKING_IDENTITIES),
        "PER_PAGE": m.GhApi.PER_PAGE, "MAX_PAGES": m.GhApi.MAX_PAGES,
        "PREFIXES": [(rx.pattern, identity, agent) for rx, identity, agent in m.PREFIXES],
    }


def times(m):
    texts = ("2026-12-01", "2026-2-01", "2026-02-30", "yesterday", None, 20261201)
    stamps = ("2026-12-01T10:00:00Z", "2026-12-01T10:00:00", "2026-12-01 10:00:00Z", None, "")
    ts = dt.datetime(2026, 12, 1, 23, 59, 59, tzinfo=dt.timezone.utc)
    return {
        "parse_day": [outcome(m.parse_day, t) for t in texts],
        "parse_ts": [outcome(m.parse_ts, t) for t in stamps],
        "day_start": m.day_start(D(2026, 12, 1)).isoformat(), "iso": m.iso(ts),
        "in_window": [m.in_window(x, D(2026, 12, 1), D(2026, 12, 2)) for x in
                      (ts, ts + dt.timedelta(seconds=1), ts + dt.timedelta(days=1, seconds=1), None)],
    }


WINDOW_CASES = [
    ("schedule", D(2026, 12, 6), D(2026, 12, 3)), ("schedule", D(2026, 12, 6), D(2026, 11, 1)),
    ("schedule", D(2026, 12, 6), D(2026, 12, 5)), ("schedule", D(2026, 12, 6), "none"),
    ("schedule", D(2026, 12, 6), "missing"),
    ("dispatch", D(2026, 12, 6), "missing", D(2026, 10, 1), D(2026, 10, 31)),
    ("dispatch", D(2026, 12, 6), "none", D(2026, 12, 3), D(2026, 12, 9)),
    ("dispatch", D(2026, 12, 6), D(2026, 12, 4), D(2026, 11, 1), D(2026, 11, 3)),
    ("dispatch", D(2026, 12, 6), "none", D(2026, 12, 3), D(2026, 12, 2)),
    ("dispatch", D(2026, 12, 6), "none", D(2026, 12, 6), D(2026, 12, 7)),
    ("dispatch", D(2026, 12, 6), "none", None, D(2026, 12, 1)),
    ("push", D(2026, 12, 6), "none"),
]


def window(m):
    return [outcome(m.compute_window, *case) for case in WINDOW_CASES]


class ScriptedGh:
    """Serves `gh api` calls from a script: page lists by path and page, failures in order."""

    def __init__(self, items=250, failures=(), graphql=None):
        self.items, self.failures, self.graphql, self.calls = items, list(failures), graphql, []

    def __call__(self, args):
        self.calls.append(tuple(args))
        if self.failures:
            return 1, b"", self.failures.pop(0)
        if args[1] == "graphql":
            return 0, json.dumps(self.graphql).encode(), ""
        path = args[3]
        params = dict(a.split("=", 1) for a in args[4:] if "=" in a and not a.startswith("Accept"))
        if path.endswith("/notjson"):
            return 0, b"<html>", ""
        if path.endswith("/object"):
            return 0, json.dumps({"x": 1}).encode(), ""
        size, page = int(params.get("per_page", 100)), int(params.get("page", 1))
        data = list(range(self.items))[(page - 1) * size: page * size]
        if path.endswith("/wrapped"):
            data = {"total": self.items, "things": data}
        return 0, json.dumps(data).encode(), ""


def client(m):
    out = []

    def run(gh, call):
        sleeps = []
        api = m.GhApi(run=gh, sleep=sleeps.append)
        out.append((outcome(call, api), api.calls, sleeps, gh.calls))

    run(ScriptedGh(250), lambda a: a.pages("repos/x/list", {"state": "all"}))
    run(ScriptedGh(250), lambda a: a.pages("repos/x/wrapped", key="things"))
    run(ScriptedGh(250), lambda a: a.pages("repos/x/list", stop=lambda i: i == 120))
    run(ScriptedGh(250), lambda a: a.pages("repos/x/object"))
    run(ScriptedGh(100 * 101), lambda a: a.pages("repos/x/list"))
    run(ScriptedGh(5, failures=["API rate limit exceeded", "HTTP 502", "connection reset"]),
        lambda a: a.get("repos/x/list"))
    run(ScriptedGh(5, failures=["gh: Not Found (HTTP 404)"]), lambda a: a.get("repos/x/list"))
    run(ScriptedGh(5, failures=["timeout"] * 6), lambda a: a.get("repos/x/list"))
    run(ScriptedGh(5), lambda a: a.get("repos/x/notjson"))
    run(ScriptedGh(5), lambda a: a.raw("repos/x/list?q=1", {"a": "b"}))
    for answer in ({"data": {"n": 1}}, {"data": None}, {"errors": [{"message": "x"}], "data": {}}, ["x"]):
        run(ScriptedGh(graphql=answer), lambda a: a.graphql("query { x }", {"s": "v"}, {"number": 7}))
    return out


def accounts(m):
    return [m._account(u) for u in ({"id": 5}, {"id": "5"}, {"id": None}, None, [], {"login": "x"})]


def trailer(m):
    messages = (
        "Fix it\n\nStaff-Run-Id: 123-1", "Fix it\n\nStaff-Run-Id:\t123-1  \n", "Staff-Run-Id: 123-1",
        "Fix it\n\nStaff-Run-Id: 123-1\n\nmore text", "Fix it\n\nStaff-Run-Id: 1-1\nStaff-Run-Id: 2-1",
        "Fix it\n\nStaff-Run-Id: bad id", "Fix it\n\nStaff-Run-Id: -bad", "Fix it\n\nSigned-off-by: x\nStaff-Run-Id: 9-2",
        "", None, "Fix it\n  \nStaff-Run-Id: 4-1",
    )
    return [m.trailer_run_id(msg) for msg in messages]


IDENTITIES = {"staff-product": {2001}, "staff-engineering": {2002}, "staff-qa": {2003}}
AGENTS = {"staff-product": {"analyst"}, "staff-engineering": {"developer", "architect"}, "staff-qa": {"test-gen-api"}}
PULLS = [
    ("agent/developer/12", REPO, 2002), ("agent/developer/12", "fork/shop", 2002), ("agent/developer/12", REPO, 2001),
    ("agent/test-gen-api/3", REPO, 2003), ("agent/test-gen-ui/3", REPO, 2003), ("agent/analyst/", REPO, 2001),
    ("agent/devops/1", REPO, 2002), ("requirements/x", REPO, 1001), ("agent/unknown/1", REPO, 2002),
    ("agent/analyst/7", REPO, 2001),
]


def prefix_owner(m, original):
    out = []
    for ref, head_repo, author in PULLS:
        pull = {"head_ref": ref, "head_repo": head_repo, "author": author}
        if original:
            fake = SimpleNamespace(reader=SimpleNamespace(repo=REPO), identities=IDENTITIES,
                                   code_lists=SimpleNamespace(agents=lambda i: AGENTS.get(i, set())))
            out.append(m.Harvest.prefix_owner(fake, pull))
        else:
            out.append(m.agent_pr_owner(pull, REPO, IDENTITIES, AGENTS))
    return out


def agent_lists(m, original):
    with tempfile.TemporaryDirectory() as root:
        for plugin, agents in (("staff-product", ["analyst", "knowledge-drafting"]), ("staff-qa", []),
                               ("staff-review", ["reviewer/code"])):
            os.makedirs(os.path.join(root, "plugins", plugin, "schemas"))
            with open(os.path.join(root, "plugins", plugin, "schemas", "code-lists.json"), "w") as fh:
                json.dump({"agents": agents}, fh)
        if original:
            lists = m.CodeLists(root)
            got = {i: lists.agents(i) for i in m.WORKING_IDENTITIES}
        else:
            got = m.plugin_agents(root)
    return {i: sorted(a) for i, a in got.items() if a}


def _zip(name, text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, text)
    return buf.getvalue()


class RunsApi:
    """Workflow runs, jobs and artifacts for last_covered, under a module's own names."""

    def __init__(self, m, runs, jobs, artifacts, blobs):
        self.m, self.runs, self.jobs, self.artifacts, self.blobs = m, runs, jobs, artifacts, blobs

    def pages(self, path, params=None, key=None, stop=None):
        if path.endswith("/runs"):
            return self.runs
        run_id = int(path.split("/runs/")[1].split("/")[0])
        return self.jobs.get(run_id, []) if path.endswith("/jobs") else self.artifacts.get(run_id, [])

    def raw(self, path, params=None):
        return self.blobs[int(path.split("/artifacts/")[1].split("/")[0])]


def covered(m):
    wf, jobs_ok = m.WORKFLOW_FILE, [{"name": n, "conclusion": "success"} for n in m.JOB_NAMES]
    run = lambda rid, at, event="schedule", path=None, branch="main": {
        "id": rid, "created_at": at, "event": event, "head_branch": branch,
        "path": path or f".github/workflows/{wf}"}
    art = lambda aid, size=120, name=None, expired=False: {"id": aid, "name": name or m.ARTIFACT_NAME,
                                                           "size_in_bytes": size, "expired": expired}
    good = _zip(m.ARTIFACT_FILE, "2026-12-05\n")
    scenarios = [
        ([], {}, {}, {}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11)]}, {11: good}),
        ([run(1, "2026-12-06T03:00:00Z"), run(2, "2026-12-07T03:00:00Z")],
         {1: jobs_ok, 2: [{"name": m.JOB_NAMES[0], "conclusion": "success"}, {"name": m.JOB_NAMES[1], "conclusion": "failure"}]},
         {1: [art(11)]}, {11: good}),
        ([run(1, "2026-12-06T03:00:00Z"), run(2, "2026-12-07T03:00:00Z", event="push"),
          run(3, "2026-12-08T03:00:00Z", path=".github/workflows/other.yml"), run(4, "2026-12-09T03:00:00Z", branch="x")],
         {1: jobs_ok, 2: jobs_ok, 3: jobs_ok, 4: jobs_ok}, {1: [art(11)], 2: [art(12)], 3: [art(13)], 4: [art(14)]},
         {11: good, 12: good, 13: good, 14: good}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: []}, {}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11), art(12)]}, {11: good, 12: good}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11, size=9000)]}, {11: good}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11, expired=True)]}, {11: good}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11)]}, {11: _zip("other.txt", "2026-12-05")}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11)]}, {11: _zip(m.ARTIFACT_FILE, "2026-13-05")}),
        ([run(1, "2026-12-06T03:00:00Z")], {1: jobs_ok}, {1: [art(11)]}, {11: b"not a zip"}),
    ]
    out = [outcome(m.last_covered, RunsApi(m, *s), REPO) for s in scenarios]
    out.append(outcome(m.last_covered, RunsApi(m, *scenarios[1]), REPO, exclude_run=1))
    out.append(outcome(m.last_covered, RunsApi(m, *scenarios[1]), "not a repo"))
    return out


def written(m):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "f.txt")
        m.write_text(path, "2026-12-05\n")
        m.write_text(path, "x")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        return text, stat.S_IMODE(os.stat(path).st_mode) & 0o777 == 0o644 & ~_umask()


def _umask():
    old = os.umask(0)
    os.umask(old)
    return old


# (copy name, how to run it): the copy and the original run the same fixtures.
COPIES = [
    ("constants", lambda m, original: constants(m)),
    ("time helpers", lambda m, original: times(m)),
    ("compute_window", lambda m, original: window(m)),
    ("GhApi", lambda m, original: client(m)),
    ("_account", lambda m, original: accounts(m)),
    ("trailer_run_id", lambda m, original: trailer(m)),
    ("agent PR owner", prefix_owner),
    ("plugin agents", agent_lists),
    ("last_covered", lambda m, original: covered(m)),
    ("write_text", lambda m, original: written(m)),
]


def compare(copy, original):
    """The names of the copies whose results differ from their originals' on the fixtures."""
    differ = []
    for name, check in COPIES:
        if outcome(check, copy, False) != outcome(check, original, True):
            differ.append(name)
    return differ


def counts_record(run_id, differing):
    return {"record_kind": "ops_event", "event": EVENT, "run_id": run_id, "differing": differing}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--staff-root", default=STAFF_ROOT)
    ap.add_argument("--run-id", help="this run's `<run_id>-<attempt>`, for the ops_event")
    ap.add_argument("--out-records", help="write [the parity_counts ops_event] here, for handoff.py seal")
    ap.add_argument("--summary", help="append a counts-only summary here (e.g. $GITHUB_STEP_SUMMARY)")
    args = ap.parse_args(argv)
    if bool(args.run_id) != bool(args.out_records):
        ap.error("--run-id and --out-records go together")
    copy, original = load_modules(args.staff_root)
    differ = compare(copy, original)
    line = f"copied helpers: {len(COPIES)}, differing from their originals: {len(differ)}"
    print(line + (f" ({', '.join(differ)})" if differ else ""))
    if args.out_records:
        if not copy.RUN_ID.match(args.run_id):
            ap.error("--run-id is not a run ID")
        with open(args.out_records, "w", encoding="utf-8") as fh:
            json.dump([counts_record(args.run_id, len(differ))], fh)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as fh:
            fh.write("### Copied-helpers parity (S-GEN-022)\n\n" + line + "\n"
                     + "".join(f"- {n}\n" for n in differ))
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
