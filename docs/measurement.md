# Measurement (lean slice)

What staff records about each agent run and each human review, where it is kept, how the human logs review time, and how to read the numbers. It covers the run record and outcome store (S-GEN-029, S-GEN-031), the review-minutes metric and the 60-minute gate (S-GEN-032, S-GEN-073), and the verdicts that promotion needs (S-GEN-050, S-GEN-052, S-BA-042).

## What is recorded

The store holds two kinds of entry, both defined by [`harness/schemas/run-log-entry.schema.json`](../harness/schemas/run-log-entry.schema.json). Every string in them is pattern-bound: IDs, hashes, counts, fixed reason codes and URLs. No model, tracker or human free text is stored (S-SEC-004).

| Kind | Written by | When | Holds |
| --- | --- | --- | --- |
| `agent_run` | [`run_record.py`](../harness/run_record.py), appended by [`append_run_log.py`](../harness/append_run_log.py) | Once per run, after the write stage, even when the run failed (G5) | The run record unchanged: run ID, agent, stage, area, status, outcome, `refusal_codes`, `validation.reason`, model, staff and product SHAs, trigger, input hash, comment URLs, cost, turns, duration, `ended_at` (S-GEN-029: the producing job's clock when `write` runs, or a valid `--ended-at` such as a session end; never later than the write), BA role fields (S-BA-039). Plus `log_version` and `logged_at`. Agents pinned before this field have no `ended_at`; it arrives with each agent's next re-pin, in the staff-core release that re-runs the evals (S-GEN-029) |
| `verdict_update` | [`log_review.py`](../harness/log_review.py), appended by `append_run_log.py` | Once per `/review` comment from an operator | The reviewed run, the self-logged review minutes, the verdict (`accepted`, `edited`, `rejected` or none), optional per-item verdicts, who and when, and the comment URL |
| `verdict_update` | [`verdict_record.py`](../harness/verdict_record.py), through the `record` job (producer `router`) | Once per operator `verdict:*` label event, and per merge or close of an agent PR (S-GEN-071), from the nightly `staff-verdict-record` workflow | The run the verdict is on, the verdict, the target issue or PR, who (login and account ID) and when (the event's own time), and the event URL, which is the record's key. No minutes: S-GEN-032's estimate times it |

A new run-record field must be added to the schema first. Otherwise the append fails closed, and a test (`test_run_record_output_is_a_valid_entry`) catches the mismatch.

**Verdicts.** These are the S-BA-042 meanings, and what S-GEN-052's output precision needs:
- `accepted`: taken without changing the structured fields of its ACs or rule. Only this counts as confirmed.
- `edited`: taken after the human changed it. It counts as a verdict, but not as confirmed.
- `rejected`: not taken.

So output precision is accepted / (accepted + edited + rejected). S-GEN-071's labels map as `verdict:confirmed` = accepted and `verdict:rejected` = rejected; `verdict:duplicate` and `verdict:unclear` are stored as `duplicate` and `unclear`. `edited` has no S-GEN-071 label yet. A merged agent PR is `accepted` when every commit is the agent's, and `edited` when the human added commits; an agent PR closed unmerged is `rejected`. A review with no verdict, such as answering a question batch, still logs its minutes.

## Where it lives

**The outcome store's live records sit in the ledger repo** (S-DEVOPS-059, S-GEN-010): a private repo in the org, `Diet-Companion/staff-ledger`, used only for its issues, with Actions disabled. One issue per month, titled `Staff outcome store YYYY-MM` and labelled `staff:log`, with one comment per entry. Each comment carries a marker and the entry as one line of JSON, so the store reads as JSONL. `append_run_log.py` creates the month's issue when it is missing, and `append_run_log.py export` reads the store back into a JSONL file.

- **Writer only (S-DEVOPS-059).** Only the ledger writer app writes there, from the `record` job (below). Its bot login is never hard-coded: every repo target names it with `--writer` (or `STAFF_LEDGER_WRITER`), and only issues and comments by that login are read back. Anything anyone else posts is ignored and counted. An edited entry is kept but flagged.
- **Several issues per month.** When the month's issue holds 2,400 comments (`ROLLOVER_AT`: a starting value 100 below the 2,500 `COMMENT_CAP` assumed for the code host), the next append opens another issue with the same title and label. Readers treat every same-title issue as one log, ordered by comment creation time, then by record key (S-DEVOPS-060).
- **Pacing.** Writes are at least 1 s apart. A rate-limit response (403 with a rate-limit message, or 429) is retried after 60, 120, 240 and 480 s *(starting values)*, then the append fails closed. Only rate-limit responses are retried: nothing was created, so a retry can't post an entry twice.
- **Not Git, not artifacts (S-GEN-012).** Issue comments never conflict, and each one can be deleted per `run_id` (S-DATA-008). The 90-day workflow artifacts stay as the per-run copy.
- **Eval-derived records** (an eval producer, `staff-evals-private`, an `eval_set` or `seeded_bug_set`, a verdict on an item in `staff-evals-private`, or an unknown producer) belong under `eval-records/` in object storage, never in the ledger. That storage doesn't exist yet, so the `record` job drops them and counts them as `route_unavailable`.

**Deleting a run (S-DATA-008):** with your own account, find its comment in the month's ledger issues and delete it (`gh api -X DELETE repos/Diet-Companion/staff-ledger/issues/comments/<id>`), along with any `verdict_update` comment that names the same `run_id`.

## Record level (S-DEVOPS-060)

Records reach the ledger only through the `record` job: [`templates/record-job.yml`](../templates/record-job.yml), a job the human pastes into each producing workflow. It is not a reusable workflow: a reusable workflow gets no secret its caller doesn't pass, even when its job binds the `record` environment, and passing them with `secrets: inherit` would give the job every repo secret (product trial run 47635660061).

1. **The producer seals.** A producing job never passes records in plain text: a job output reaches the next job only through `env:`, `with:` or a script, and the step log prints those expanded. `run_record.py seal --record run-record.json` (or `handoff.py seal --in records.json` for a JSON array) encrypts to the hand-off public key in [`harness/keys/handoff-public.txt`](../harness/keys/handoff-public.txt) and writes the job outputs `ciphertext` (base64, safe to print) and `count`.
2. **The `record` job opens and stores.** It calls [`record.py`](../harness/record.py) with the ciphertext, count and private key in `env:`, never argv. For each record: kind and schema check, actor check (a `verdict_update`'s `verdict_by`, and its `verdict_by_id` when it has one, must be in `governance/operators.yml`), redaction check, routing, the duplicate-key skip (an experience key, or a recorded verdict's event URL, already in this month's ledger issues or earlier in the same hand-off), then the append. It prints and writes to the step summary only counts: received, appended, skipped and dropped per reason. A hand-off that doesn't decrypt or doesn't match its count stores nothing. Any drop, `route_unavailable` included, fails the job, so it shows in the run history.
3. **Record kinds.** The schema defines `agent_run`, `verdict_update`, `experience` (S-GEN-074) and three `ops_event` kinds: the harvest's `harvest_counts` (S-DEVOPS-060 Harvest counts), the verdict recorder's `verdict_counts`, and the copied-helpers parity test's `parity_counts` (S-GEN-022: its run's `run_id` and one count, the copies that differ from their originals). `timing`, `check_outcome`, other `ops_event` kinds and `eval_aggregate` are dropped (`kind_unsupported`, `kind_not_allowed` or `schema_invalid`) until their shapes are added. Optional time fields: `ended_at` on `agent_run` (never on an `open` record, S-GEN-029), `event_at` on `experience`, and `reason_list_version` on changes-requested review items (S-GEN-074). Records without them stay valid. The record step processes `harvest_counts` and `verdict_counts` after the hand-off's other records and fills in its own duplicate-key skips per source; only producer `check` may send the first, and only `router` the second. Only producer `parity`, staff's parity-test job on pushes to `main`, may send `parity_counts`.

**What the human sets up:**
- **Hand-off key pair.** Run `python harness/handoff.py keygen --private-key-out <path outside any repo>` locally, never in CI. It writes the private key (mode 600) and prints the public key. Commit the public key in place of the `PLACEHOLDER` line of `harness/keys/handoff-public.txt`; until then every seal fails closed. Keep your own copy of the private key to decrypt `private-findings/` objects later (S-DEVOPS-059).
- **Ledger writer app.** A GitHub App installed on `staff-ledger` only, with Issues: read and write and no other permission. The `record` job uses the app's own bot login (`<app-slug>[bot]`) as the trusted writer. Readers (`export`, the ops jobs) pass that same login with `--writer`.
- **Environment `record`** in each producing repo, with deployment branches restricted to the default branch (Assumptions item 30): secrets `LEDGER_WRITER_APP_PRIVATE_KEY` and `HANDOFF_PRIVATE_KEY`, variable `LEDGER_WRITER_APP_ID`.
- **The job.** Paste `templates/record-job.yml` under `jobs:` of each producing workflow, set `RECORD_STAFF_SHA` and the producer, and seal in the producing job as the template's header shows.

## Logging review time

**Recommended: one comment on the issue or PR you reviewed.** You are already there when you finish, GitHub timestamps it, and the operator check (G12) comes for free.

```
/review <time> [accepted|edited|rejected] [run=<run_id>] [<ITEM-ID>=<verdict> ...]
```

- `<time>`: `12m`, `12`, `1h` or `1h30m`. That is the time you spent on this review, from 1 to 480 minutes.
- **Verdict:** optional. `accept`, `edit` and `reject` also work.
- **`run=`:** the `Staff-Run-Id` from the Analyst comment's footer. Leave it out to mean the latest completed run on this issue before your comment.
- **Item verdicts:** one per draft (S-BA-042), for example `REQ-002=edited`. Given alone, they set the run verdict: all accepted gives accepted, all rejected gives rejected, and anything else gives edited.
- **Only the first line counts.** Notes on later lines are for people and are never stored.
- **Confirmation:** the recorder reacts 👍 when the entry is stored. It reacts 😕 when nothing was stored, for a typo, a non-operator, or an unparsable line; see the job log, then post a corrected comment.

Examples:

```
/review 12m accepted
/review 25m REQ-001=accepted REQ-002=edited REQ-003=accepted
/review 8m                      (answered a question batch, no verdict)
/review 1h rejected run=1234567890-1
```

`/review` comments never reach the Analyst: `build_input.py` drops them like `/analyst`.

**Fallback, local CLI:** use this when the workflow was down or you reviewed offline.

```sh
python harness/log_review.py manual <run-id> <minutes> [verdict] --by <your-login> \
  --operators governance/operators.yml --at 2026-11-21T10:30:00Z --log log.jsonl --out review.json
python harness/append_run_log.py append --entry review.json --jsonl reviews.jsonl
```

Pass `reviews.jsonl` to the report as a second `--log`. It stays a local file: entries you post to the store issue under your own account are ignored on export, by design.

**How the minutes are used.** The S-GEN-032 metric derives minutes from timestamps, capped at C = 30 and with F = 10 for idle gaps. Both values must be fitted once against a week in which the human times their own reviews, before the metric gates a rollout (S-GEN-073). The `/review` minutes are that self-timed data. The report prints both side by side, so the human can fit C and F and then decide which one gates.

## Running the report

```sh
gh auth status                                   # your token needs issue read access to the ledger repo
python harness/append_run_log.py export --repo Diet-Companion/staff-ledger --writer '<app-slug>[bot]' --out log.jsonl
python harness/report.py --log log.jsonl --format markdown --tz Europe/Berlin   # or --format text
python harness/report.py --log log.jsonl --date 2026-11-20                      # a past day
```

It prints sections for the day and for the 7 days ending on it:
- runs, pass or fail per reason code, and cost, per agent;
- review minutes per day, logged and S-GEN-032-estimated, against the 60-minute gate;
- the verdict mix per agent, with runs still awaiting a review;
- the S-GEN-073 gate, as the average over the last 10 working days, counting days without reviews as 0;
- the S-GEN-052 verdict condition: output precision of at least 70% over the last 20 judged outputs. Judged means `accepted` or `rejected` (an edited `/review` draft counts as judged, not confirmed); `duplicate` and `unclear` stay out of the window and show as shares beside it. A window with fewer than 20 judged outputs is marked short and never meets the condition (S-GEN-032). Label removals and digest unticks withdraw the label they name, a `P-n` verdict line beats the label on its run, and lines on reviewer findings belong to review precision, which the experience report computes. The eval-score half of the rule isn't covered;
- PR verdicts per agent: acceptance and edit rates over the last 20 closed agent PRs, the latest merge, close or reopen per PR. A reopen withdraws the close.

The Markdown output pastes into an issue as it is. The report is printed, never committed (S-GEN-012). `--tz` sets the day boundaries, and the default is UTC.

## Experience report (S-GEN-075)

[`harness/experience_report.py`](../harness/experience_report.py) builds the per-agent experience report from the ledger's `experience` records, the `refusal_codes` of its `agent_run` records, and its verdicts. Run it locally, from the same export:

```sh
python harness/append_run_log.py export --repo Diet-Companion/staff-ledger --writer '<app-slug>[bot]' --out log.jsonl
python harness/experience_report.py --log log.jsonl --date 2026-12-06 --format markdown
python harness/experience_report.py --log log.jsonl --date 2026-12-06 --counts-only   # the digest's counts
```

- **As of `--date`** (UTC, required). Entries logged after that day are ignored, so a date reproduces the report.
- **What it prints:** class codes, counts, rates and item references only, never free text. It is printed, never committed (S-GEN-012). The sections are: counts per source; undated items; recurring classes; class rates per skill version; review rounds; flag rates for `signoff` codes; recommendation overrides; harness refusals; reviewer findings by verdict; lesson follow-up.
- **Code lists.** `signoff` marks and refusal codes come from `plugins/*/schemas/code-lists.json` (`--code-lists-root`) and staff-core's `harness/schemas/code-lists.json`.
- **Harness refusals** (S-GEN-029 `refusal_codes`). `run_record.py` takes them only from `validate_output.py`'s result: the reason of a whole-output refusal (the run is `crashed`), plus any item codes that result lists for a role fallback (the run keeps its status). Caps, timeouts, usage limits and redaction drops set none. A whole-output reason is recorded as the code the agent's code list gives it ([`harness/refusal_map.py`](../harness/refusal_map.py)): a role code where the role's list names the refusal differently (for example the architect's `duplicate_id` is `id_duplicate`), otherwise staff-core's common code ([`harness/schemas/code-lists.json`](../harness/schemas/code-lists.json), S-SEC-003). The harness reasons themselves are unchanged, because the eval scorers read them. The shared reviewer's list is per checklist type, taken from its input. The report counts a code outside the agent's code list as `other`. Records from older harness pins have no `refusal_codes` and still pass the schema. The S-DEV-042 head-only codes aren't recorded yet: the work sandbox runs after the record is written.
- **Dating** (S-GEN-075). An experience item is placed by its `event_at`, a harness refusal by its run's `ended_at`, never by the append time. A record without one falls back to its append time. Two kinds of fallback-dated item stay out of the recurring-class count and show per agent under "Undated items":
  - experience records without `event_at`: those the harvest wrote before check version 2;
  - refusals on run records without `ended_at` appended up to `--move-end`, the end of the S-DEVOPS-062 move. The human sets it once in the ops configuration. This installation had no move, so it passes none, and a refusal placed by its run's append time counts.
- **Review rounds** (S-GEN-074, S-GEN-075). Every changes-requested review counts once toward the agent's round rate (reviews per subject run), whatever its codes. A coded round, `review_round.<code>`, is also a class. `review_round.none`, `review_round.other` and the earlier `round_N` classes count only toward the round rate: they are never a recurring class. A review harvested both before and after check version 2 still counts once.
- **Starting values.** A recurring class needs 3 counting items across 2 PRs or tickets in the last 30 days. They are constants at the top of the script.
- **Verdicts** (S-GEN-071, S-GEN-075). Reviewer findings, defect items and design requests count only once confirmed. Only `accepted` confirms. Per item, the latest verdict of the first kind that has one:
  - a reviewer finding: a verdict line naming its finding ID, then a `verdict review` line on its comment. A label never judges a finding. A numbered ID is judged only by a line resolved to the finding's own comment; a content-derived `finding_id` by every line naming it on the same PR or ticket after the finding was posted;
  - a defect item (`D-n`) or design request (`DR-n`): only a verdict line naming it, resolved to its comment (`docs/decisions.md`, 2026-12-10, revisited; Developer Assumption 25). A label never judges an item: it judges a whole run and would confirm every item of that run at once. A `/review` comment is not a verdict line, so neither its run verdict nor its per-item verdicts judge an item. Merges and closes judge PRs, never items.

  A finding on the human's own PR (its subject run is the reviewer's own, S-GEN-074) counts only in "Reviewer findings by verdict": never a class or a recurring class. S-BA-006 dispositions don't reach the ledger yet, so they aren't applied.
- **Lessons.** The lesson follow-up section and the lesson counts stay empty until S-GEN-076's lessons exist.

The weekly ops job and the digest's counts (S-GEN-063) read the ledger with the reader app (S-DEVOPS-059), which isn't set up yet, so they come later. Until then the human runs the report locally.

## Product-workflow changes (human-authored, not yet applied)

These go into `diet-companion`. Only the human edits product workflows (S-GEN-025). Pin `STAFF_SHA` to the staff commit that contains these scripts.

**Superseded in part by the record level (S-DEVOPS-060).** Run records now go to the ledger repo through the `record` job above, never through the product repo's `GITHUB_TOKEN`:
- **Agent workflows** (`staff-analyst.yml` and the others): the job that writes the run record ends with `run_record.py seal`, and the workflow's own `record` job (from `templates/record-job.yml`) opens and appends it. No job in the product repo needs `issues: write` for the store.
- **The `/review` and report workflows below** still read and write the store with the workflow token. Before they are applied, they need the same split: the review job seals its `verdict_update` entry for a `record` job (producer `router`), and the run lookup and the report read the ledger with the reader app (S-DEVOPS-059), which isn't set up yet.

### 2. New `staff-review-log.yml`: record `/review` comments

```yaml
# Staff review log (S-GEN-032, S-GEN-071). HUMAN-AUTHORED (S-GEN-025).
# The operator logs a review with a comment: /review <time> [accepted|edited|rejected] [run=<id>] [ITEM=verdict ...]
# The recorder checks the author against staff governance/operators.yml (G12), appends a verdict_update entry
# to the outcome store, and reacts: +1 stored, confused not stored. It never checks out product code, and
# comment text reaches scripts only through the event file, never through ${{ }} in a script.
name: staff-review-log

on:
  issue_comment:
    types: [created]

permissions: {}

env:
  STAFF_SHA: <the same pin as staff-analyst.yml>
  STAFF_REPO: Diet-Companion/staff

jobs:
  record-review:
    if: >-
      github.event.comment.user.type == 'User' &&
      (github.event.comment.body == '/review' || startsWith(github.event.comment.body, '/review '))
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      issues: write
    concurrency:
      group: staff-review-log
      cancel-in-progress: false
    steps:
      - name: Fetch the staff harness at the pinned commit
        run: |
          set -euo pipefail
          git init -q staff
          git -C staff fetch -q --depth 1 "https://github.com/${STAFF_REPO}.git" "$STAFF_SHA"
          git -C staff checkout -q FETCH_HEAD
          [ "$(git -C staff rev-parse HEAD)" = "$STAFF_SHA" ]
          echo "WORK=$RUNNER_TEMP/review" >> "$GITHUB_ENV"

      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.12"
      - name: Install pinned harness dependencies (S-SEC-009)
        run: python -m pip install --no-deps --only-binary ':all:' -r staff/harness/requirements.txt

      - name: Record the review
        id: review
        env:
          GH_TOKEN: ${{ github.token }}
          REPO: ${{ github.repository }}
        run: |
          set -euo pipefail
          mkdir -p "$WORK"
          since=$(date -u -d "$(date -u +%Y-%m-01) -1 day" +%Y-%m)   # this month and last, to find the run
          python staff/harness/append_run_log.py export --repo "$REPO" --since "$since" --out "$WORK/log.jsonl"
          python staff/harness/log_review.py comment --event "$GITHUB_EVENT_PATH" \
            --operators staff/governance/operators.yml --log "$WORK/log.jsonl" --out "$WORK/review.json"
          python staff/harness/append_run_log.py append --entry "$WORK/review.json" --repo "$REPO"

      - name: React to the command
        if: always()
        env:
          GH_TOKEN: ${{ github.token }}
          REPO: ${{ github.repository }}
          COMMENT_ID: ${{ github.event.comment.id }}
          OUTCOME: ${{ steps.review.outcome }}
        run: |
          content=confused
          [ "$OUTCOME" = success ] && content=+1
          gh api -X POST "repos/$REPO/issues/comments/$COMMENT_ID/reactions" -f content="$content" > /dev/null
```

Comments that the workflow token posts don't trigger workflows, so the store's own comments never start this job.

### 3. Optional `staff-report.yml`: the report in the job summary

```yaml
# Staff report (S-GEN-032). HUMAN-AUTHORED. Read-only.
name: staff-report
on:
  workflow_dispatch:
    inputs:
      date:
        description: "Report day, YYYY-MM-DD (default: today)"
        required: false
permissions: {}
env:
  STAFF_SHA: <the same pin as staff-analyst.yml>
  STAFF_REPO: Diet-Companion/staff
jobs:
  report:
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      issues: read
    steps:
      - name: Fetch the staff harness at the pinned commit
        run: |
          set -euo pipefail
          git init -q staff
          git -C staff fetch -q --depth 1 "https://github.com/${STAFF_REPO}.git" "$STAFF_SHA"
          git -C staff checkout -q FETCH_HEAD
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.12"
      - run: python -m pip install --no-deps --only-binary ':all:' -r staff/harness/requirements.txt
      - name: Report
        env:
          GH_TOKEN: ${{ github.token }}
          REPO: ${{ github.repository }}
          DATE: ${{ inputs.date }}
          REPORT_TZ: ${{ vars.STAFF_REPORT_TZ || 'UTC' }}
        run: |
          set -euo pipefail
          python staff/harness/append_run_log.py export --repo "$REPO" --out log.jsonl
          python staff/harness/report.py --log log.jsonl ${DATE:+--date "$DATE"} --tz "$REPORT_TZ" \
            --format markdown >> "$GITHUB_STEP_SUMMARY"
```

## Not covered yet

- **Digest checkboxes** (S-GEN-071). Verdict labels and their removals, merges, closes, reopens and `verdict <item_id>: <value>` lines are recorded by `verdict_record.py` (nightly, a day behind), `/review` comments by `log_review.py`. An operator's label removal is a `label_removed` record that names the application it withdraws, and a reopen is `reopened`. The label-strip job doesn't exist yet.
- **Timing records** for labelling batches and interview turns (S-GEN-031).
- **Other `ops_event` kinds and `check_outcome` records.** These come with the ops jobs and the BA checks (S-BA-054).
- **`skipped_by_switch` records.** A gate denial posts nothing and writes no record.
- **The cost job, the stage job and the daily digest** (S-GEN-058, S-GEN-050, S-GEN-063). They will read this same store.
