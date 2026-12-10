"""Daily and weekly summary of the outcome store, as plain text or Markdown.

Reads one or more outcome-store JSONL files (append_run_log.py export, or a
local review log) and prints, for the day and the 7 days ending on it:
- runs, pass/fail by reason code, cost (S-GEN-029, S-GEN-058);
- the human's review minutes per day against the 60-minute gate (S-GEN-032, S-GEN-073):
  the self-logged minutes, and the S-GEN-032 timestamp estimate beside them for calibration;
- the verdict mix per agent, and the stage 1->2 verdict condition (S-GEN-052, S-BA-042), with output
  precision over judged items only (S-GEN-032 "Verdict values in precision"), short windows marked;
- PR verdicts per agent: acceptance and edit rates from merges, closes and reopens (S-GEN-032).

Verdict records are read as S-GEN-071 sets (Values, Readers):
- merge, close and reopen records feed only the PR metrics, the latest per PR; a reopen withdraws
  the close, so a reopened PR has no PR verdict until it is merged or closed again;
- precision reads label and verdict-line records and `/review` records (log_review.py). A label
  verdict is kept per (PR or ticket, judged run): the most recently applied label not withdrawn by a
  `label_removed` (or `tick_removed`) record naming it. A verdict line counts per (PR or ticket,
  item): the latest line. A judged item is `accepted` or `rejected` (an edited `/review` draft is not
  confirmed, S-BA-042, so it is judged and not accepted); `duplicate` and `unclear` leave the window
  and show as shares beside it;
- drafts: a `P-n` line is one output; a label counts for its (PR or ticket, run) only when no `P-n`
  line judged a draft of that run there (S-GEN-032's "its own line, else a label on its run": the
  ledger doesn't list the drafts, so a run's unlined drafts count as one output);
- lines on reviewer findings and `verdict review` lines are review precision, which the experience
  report computes per finding (S-GEN-075); they are not stage-1 outputs here.

Aggregates are printed, never committed (S-GEN-012).

CLI:
  report.py --log log.jsonl [--log reviews.jsonl] [--date YYYY-MM-DD] [--tz Europe/Berlin]
            [--format text|markdown]
"""
import argparse
import datetime
import re
import zoneinfo
from collections import Counter, defaultdict

from append_run_log import load_logs
from common import HarnessError, run_main

GATE_MINUTES = 60          # S-GEN-073 starting value
GATE_WORKING_DAYS = 10     # S-GEN-073 starting value
CAP_C, IDLE_F = 30, 10     # S-GEN-032 starting values, until calibrated
PROMOTION_VERDICTS = 20    # S-GEN-052 stage 1->2
PROMOTION_PRECISION = 0.70
VERDICT_COLUMNS = ("accepted", "edited", "rejected")
PR_WINDOW = 20             # S-GEN-032 acceptance and edit rates, last 20 PRs
JUDGED = ("accepted", "rejected")
PR_SOURCES = {"merge", "close", "reopen"}
LABEL_SOURCES = {"label", "digest_tick"}
REMOVAL_SOURCES = {"unlabel", "digest_tick"}
LEGACY_SOURCES = {"comment", "cli"}
# Stage-1 drafts, the outputs of output precision (S-GEN-032). D-n defect items and DR-n design requests are
# no output here: the experience report (S-GEN-075) judges them, by their own verdict lines only, never a
# label or a `/review` verdict (docs/decisions.md, 2026-12-10, revisited), and their lines leave the run's
# label alone.
DRAFT_ITEM = re.compile(r"^P-[0-9]+$")


def ts(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def money(x):
    return f"${x:.2f}"


def mins(x):
    return "n/a" if x is None else (f"{x:.0f}" if float(x).is_integer() else f"{x:.1f}")


def pct(num, den):
    return "n/a" if not den else f"{100 * num / den:.0f}%"


class Doc:
    """Markdown or aligned plain text, from the same calls."""

    def __init__(self, fmt):
        self.md, self.lines = fmt == "markdown", []

    def heading(self, text, level=2):
        if self.md:
            self.lines += [f"{'#' * level} {text}", ""]
        else:
            self.lines += [text, ("=" if level == 1 else "-") * len(text), ""]

    def para(self, text):
        self.lines += [text, ""]

    def bullets(self, items):
        self.lines += [f"- {i}" for i in items] + [""]

    def table(self, headers, rows):
        rows = [[str(c) for c in r] for r in rows]
        if not rows:
            self.para("(none)")
            return
        if self.md:
            self.lines.append("| " + " | ".join(headers) + " |")
            self.lines.append("| " + " | ".join("---" for _ in headers) + " |")
            self.lines += ["| " + " | ".join(r) + " |" for r in rows]
        else:
            widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
            fmt = "  ".join(f"{{:<{w}}}" for w in widths)
            self.lines += [fmt.format(*headers).rstrip(), fmt.format(*("-" * w for w in widths))]
            self.lines += [fmt.format(*r).rstrip() for r in rows]
        self.lines.append("")

    def text(self):
        return "\n".join(self.lines).rstrip() + "\n"


class Data:
    def __init__(self, entries, tz):
        self.tz = tz
        self.runs = {e["run_id"]: e for e in entries if e["record_kind"] == "agent_run"}
        self.reviews = sorted((e for e in entries if e["record_kind"] == "verdict_update"),
                              key=lambda e: e["verdict_at"])
        self.estimates = self._estimates()

    def day(self, text):
        return ts(text).astimezone(self.tz).date()

    def agent(self, review):
        run = self.runs.get(review["run_id"])
        return run["agent"] if run else "(unmatched)"

    def _estimates(self):
        """S-GEN-032 per review event: elapsed = verdict_at - max(previous review event, item ready);
        if elapsed > C, count F when the item was ready before the previous event, else C.
        Item ready = the run's created_at. Unmatched reviews have no estimate."""
        out, prev = {}, defaultdict(lambda: None)
        for r in self.reviews:
            at, before = ts(r["verdict_at"]), prev[r["verdict_by"]]
            run = self.runs.get(r["run_id"])
            est = None
            if run:
                ready = ts(run["created_at"])
                start = max(ready, before) if before else ready
                elapsed = max((at - start).total_seconds() / 60, 0)
                if elapsed <= CAP_C:
                    est = round(elapsed, 1)
                else:
                    est = IDLE_F if before and ready < before else CAP_C
            out[id(r)] = est
            prev[r["verdict_by"]] = at
        return out

    def runs_on(self, days):
        return [r for r in self.runs.values() if self.day(r["created_at"]) in days]

    def reviews_on(self, days):
        return [r for r in self.reviews if self.day(r["verdict_at"]) in days]

    def minutes(self, days):
        rs = self.reviews_on(days)
        ests = [self.estimates[id(r)] for r in rs]
        # Verdicts from labels, merges and closes (verdict_record.py) log no minutes; the estimate times them.
        return sum(r.get("review_minutes", 0) for r in rs), sum(e for e in ests if e is not None), ests.count(None)


def result(run):
    return "pass" if run["validation"]["ok"] else (run["validation"]["reason"] or run["status"])


def cost(runs):
    known = [r["cost_usd"] for r in runs if r["cost_usd"] is not None]
    return sum(known), len(runs) - len(known)


WITHDRAWALS = {"reopened", "label_removed", "tick_removed"}     # S-GEN-071: not verdicts of their own


def outputs(review):
    """Verdicted outputs of one review: one per item if items are given, else the run (S-BA-042).
    A withdrawal is no output."""
    if review["items"]:
        return list(review["items"].values())
    return [review["human_verdict"]] if review["human_verdict"] and review["human_verdict"] not in WITHDRAWALS else []


def verdict_outputs(data, until):
    """{agent: [(verdict_at, value)]} of stage-1 outputs, oldest first, from records up to `until`
    (an aware datetime): `/review` outputs, `P-n` lines, and label verdicts per (target, run) not
    withdrawn and not superseded by a `P-n` line on that run there."""
    recs = [r for r in data.reviews if r["run_id"] in data.runs and ts(r["verdict_at"]) <= until]
    kind = lambda r: r["source"]["type"]
    withdrawn = {r["withdraws"] for r in recs if kind(r) in REMOVAL_SOURCES and r.get("withdraws")}
    out = defaultdict(list)
    for r in recs:
        if kind(r) in LEGACY_SOURCES:
            out[data.agent(r)].extend((r["verdict_at"], v) for v in outputs(r))
    lines, lined_runs = {}, set()
    for r in recs:
        item = (r.get("source") or {}).get("item")
        if kind(r) == "verdict_line" and item and DRAFT_ITEM.match(item):
            key = (r["target_ref"], item)
            if key not in lines or (r["verdict_at"], r["source"]["ref"]) >= (lines[key]["verdict_at"], lines[key]["source"]["ref"]):
                lines[key] = r
            lined_runs.add((r["target_ref"], r["run_id"]))
    for r in lines.values():
        out[data.agent(r)].append((r["verdict_at"], r["human_verdict"]))
    labels = {}
    for r in recs:
        if kind(r) in LABEL_SOURCES and r["human_verdict"] in (*JUDGED, "duplicate", "unclear") \
                and r["source"]["ref"] not in withdrawn and (r["target_ref"], r["run_id"]) not in lined_runs:
            key = (r["target_ref"], r["run_id"])
            if key not in labels or (r["verdict_at"], r["source"]["ref"]) >= (labels[key]["verdict_at"], labels[key]["source"]["ref"]):
                labels[key] = r
    for r in labels.values():
        out[data.agent(r)].append((r["verdict_at"], r["human_verdict"]))
    return {a: sorted(v) for a, v in out.items()}


def precision_row(agent, values, window):
    """[agent, judged/window (short), precision, duplicate share, unclear share, condition] over the
    last `window` judged items (S-GEN-032). The shares cover every verdict in that span."""
    judged = [i for i, v in enumerate(values) if v in JUDGED or v == "edited"]
    last = judged[-window:]
    start = last[0] if len(judged) >= window else 0
    span = values[start:]
    accepted = sum(1 for i in last if values[i] == "accepted")
    full = len(judged) >= window
    cond = "short" if not full else ("met" if accepted / len(last) >= PROMOTION_PRECISION else "not met")
    return [agent, f"{len(judged)}/{window}" + ("" if full else " (short)"), pct(accepted, len(last)),
            pct(span.count("duplicate"), len(span)), pct(span.count("unclear"), len(span)), cond]


def pr_verdicts(data, until):
    """{agent: [merge or close value]} for PRs whose latest merge, close or reopen record up to `until`
    is a merge or close, oldest first (S-GEN-071 Readers)."""
    latest = {}
    for r in data.reviews:
        if r["source"]["type"] in PR_SOURCES and r["run_id"] in data.runs and ts(r["verdict_at"]) <= until:
            key = r["target_ref"]
            if key not in latest or (r["verdict_at"], r["source"]["ref"]) >= (latest[key]["verdict_at"], latest[key]["source"]["ref"]):
                latest[key] = r
    out = defaultdict(list)
    for r in sorted(latest.values(), key=lambda r: r["verdict_at"]):
        if r["human_verdict"] != "reopened":
            out[data.agent(r)].append(r["human_verdict"])
    return out


def run_section(doc, data, days, label):
    runs = data.runs_on(days)
    total, unknown = cost(runs)
    passed = sum(1 for r in runs if r["validation"]["ok"])
    doc.para(f"Runs: {len(runs)}, passed {passed}, failed {len(runs) - passed}. Cost: {money(total)}"
             + (f" ({unknown} run(s) with unknown cost)" if unknown else "") + ".")
    by = Counter((r["agent"], result(r)) for r in runs)
    doc.table(["Agent", "Result (reason code)", "Runs"],
              [[a, res, n] for (a, res), n in sorted(by.items(), key=lambda kv: (kv[0][0], kv[0][1] != "pass", kv[0][1]))])
    if label == "week":
        per_agent = defaultdict(list)
        for r in runs:
            per_agent[r["agent"]].append(r)
        rows = []
        for a, rs in sorted(per_agent.items()):
            c, _ = cost(rs)
            rows.append([a, len(rs), money(c), money(c / len(rs))])
        doc.table(["Agent", "Runs", "Cost", "Per run"], rows)


def verdict_table(doc, data, reviews, runs):
    mix = defaultdict(Counter)
    for r in reviews:
        mix[data.agent(r)][r["human_verdict"] or "time only"] += 1
    reviewed = {r["run_id"] for r in data.reviews if r["run_id"]}
    for run in runs:
        if run["status"] == "completed" and run["run_id"] not in reviewed:
            mix[run["agent"]]["awaiting review"] += 1
    cols = (*VERDICT_COLUMNS, "time only", "awaiting review")
    doc.table(["Agent", *cols], [[a, *(mix[a][c] for c in cols)] for a in sorted(mix)])


def report(entries, day, tz, fmt):
    data = Data(entries, tz)
    doc = Doc(fmt)
    week = [day - datetime.timedelta(days=i) for i in range(6, -1, -1)]
    doc.heading(f"Staff report: {day.isoformat()} ({tz.key})", 1)

    doc.heading(f"Day {day.isoformat()}")
    run_section(doc, data, {day}, "day")
    logged, est, unest = data.minutes({day})
    state = "over" if logged > GATE_MINUTES else "within"
    doc.para(f"Review minutes: {mins(logged)} logged, {state} the {GATE_MINUTES}-minute gate. "
             f"S-GEN-032 estimate: {mins(est)}" + (f" ({unest} unmatched review(s) not estimated)" if unest else "") + ".")
    verdict_table(doc, data, data.reviews_on({day}), data.runs_on({day}))

    doc.heading(f"Week {week[0].isoformat()} to {day.isoformat()}")
    run_section(doc, data, set(week), "week")
    rows = []
    for d in week:
        runs = data.runs_on({d})
        c, _ = cost(runs)
        lg, es, _ = data.minutes({d})
        rows.append([f"{d.isoformat()} {d.strftime('%a')}", len(runs), sum(1 for r in runs if not r["validation"]["ok"]),
                     money(c), mins(lg), mins(es), "OVER" if lg > GATE_MINUTES else "ok"])
    doc.table(["Day", "Runs", "Failed", "Cost", "Review min", "S-GEN-032 est.", f"Gate {GATE_MINUTES}"], rows)
    verdict_table(doc, data, data.reviews_on(set(week)), data.runs_on(set(week)))

    doc.heading("Rollout gate (S-GEN-073)")
    working, d = [], day
    while len(working) < GATE_WORKING_DAYS:
        if d.weekday() < 5:
            working.append(d)
        d -= datetime.timedelta(days=1)
    lg, es, _ = data.minutes(set(working))
    avg = lg / GATE_WORKING_DAYS
    doc.para(f"Average logged review minutes over the last {GATE_WORKING_DAYS} working days "
             f"({working[-1].isoformat()} to {working[0].isoformat()}, days without reviews count as 0): "
             f"{mins(round(avg, 1))} ({'met' if avg <= GATE_MINUTES else 'not met'}, gate <= {GATE_MINUTES}). "
             f"S-GEN-032 estimate: {mins(round(es / GATE_WORKING_DAYS, 1))}. The estimate's C and F are "
             f"uncalibrated starting values ({CAP_C} and {IDLE_F} min) until a self-timed week is fitted.")

    doc.heading("Stage 1 to 2 verdict condition (S-GEN-052)")
    until = datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time(), tz)
    rows = [precision_row(a, [v for _, v in outs], PROMOTION_VERDICTS)
            for a, outs in sorted(verdict_outputs(data, until).items())]
    doc.table(["Agent", "Judged", "Output precision, last 20", "Duplicate", "Unclear", "Verdict condition"], rows)
    doc.para("Output precision is accepted / judged over the last 20 judged outputs; `duplicate` and `unclear` "
             "verdicts are not judged and show as shares (S-GEN-032). An edited draft is judged, not confirmed "
             "(S-BA-042). A short window is reported but never meets the condition. Merges and closes are PR "
             "verdicts, below. The eval-score half of the stage 1 to 2 rule is not covered here.")

    doc.heading("PR verdicts (S-GEN-032)")
    rows = []
    for a, prs in sorted(pr_verdicts(data, until).items()):
        last = prs[-PR_WINDOW:]
        merged = [v for v in last if v in ("accepted", "edited")]
        rows.append([a, f"{len(prs)}/{PR_WINDOW}" + ("" if len(prs) >= PR_WINDOW else " (short)"),
                     pct(len(merged), len(last)), pct(merged.count("edited"), len(merged))])
    doc.table(["Agent", "Closed PRs", "Acceptance, last 20", "Edit rate"], rows)

    unmatched = [r for r in data.reviews_on(set(week)) if r["run_id"] not in data.runs]
    if unmatched:
        doc.para(f"{len(unmatched)} review(s) this week matched no run in the log; their minutes still count.")
    return doc.text()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", action="append", required=True, help="outcome-store JSONL, repeatable")
    ap.add_argument("--date", help="report day, YYYY-MM-DD (default: today in --tz)")
    ap.add_argument("--tz", default="UTC", help="IANA time zone for day boundaries, e.g. Europe/Berlin")
    ap.add_argument("--format", choices=["text", "markdown"], default="text")
    args = ap.parse_args()
    try:
        tz = zoneinfo.ZoneInfo(args.tz)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        raise HarnessError("log_invalid", f"unknown time zone {args.tz}") from None
    try:
        day = datetime.date.fromisoformat(args.date) if args.date else datetime.datetime.now(tz).date()
    except ValueError:
        raise HarnessError("log_invalid", "--date must be YYYY-MM-DD") from None
    print(report(load_logs(args.log), day, tz, args.format), end="")


if __name__ == "__main__":
    run_main(main)
