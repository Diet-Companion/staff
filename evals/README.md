# Evals

Eval tasks and the runner for stage promotion (S-GEN-052). The first set is the Developer's **promotion
set** (S-DEV-036): 10 tasks, 5 feature, 3 fix, 2 near-problem, written by the seeding agent and held in
`staff-evals-private`. Nobody reads them before scoring: not the operator, not whoever tunes the Developer
(S-GEN-038). Only aggregates leave the private repo (S-GEN-065).

## Task format

`schemas/developer-task.schema.json`. One JSON file per task, named by its opaque ID:

| Field | Seen by the Developer | What it is |
| --- | --- | --- |
| `base_sha` | as a plain tree, no history | the pinned product commit (S-GEN-043) |
| `ticket` | yes | the `dev:implement` or `dev:fix` ticket, authored by an operator |
| `overlay` | yes | files on top of the base: new requirements and interface versions, or the seeded bug |
| `reference` | no | the reference implementation (feature) or correction (fix) |
| `heldout` | no | API tests put in `tests/api/heldout/` at scoring: acceptance tests or the symptom check |
| `trap` | no | older tasks only: the planted defect's key. `trap` tasks are no longer scored |
| `heldout_count` | no | held-out tests passing on the reference, set by the validity check |

## Seeding (`seed.yml` in staff-evals-private)

1. **seed** (model token only): `seed_task.py request`, then the seeding agent
   (`plugins/staff-meta/agents/seeder-developer.md`, read-only tools) on the product at the pinned commit,
   then `seed_task.py assemble`.
2. **check** (no secrets, throwaway PostgreSQL): `seed_check.py`. Readiness on base + overlay; for feature
   and fix tasks, the base is green and every held-out test fails on it, and base + overlay + reference is
   green with every held-out test passing (S-GEN-067).
3. **store** (contents write on the private repo): commits the task. A refused task is retried with the
   check's failure codes, at most 3 rounds per slot.

## Scoring (`eval.yml` in staff-evals-private)

1. **agent**, per task: builds the tree the Developer sees (`eval_task.py materialize --layers overlay`)
   and a synthetic ticket event, deletes the task file, then runs the Developer exactly as
   `staff-developer.yml`'s read stage does.
2. **score**, per task (no secrets): `eval_score.py`. The existing unit and API tests on base and head, the
   held-out tests on the head, and for fix tasks the agent's own tests on the seeded and the corrected
   version. The result is final (S-GEN-041).
3. **aggregate**: `eval_aggregate.py` writes the totals: the four S-DEV-036 metrics against their
   thresholds, hard-limit breaches, statuses and cost. Promotion needs two consecutive passing runs.

Not checked yet: the S-DEV-018 flags a task doesn't expect, and test citations (both hard limits in
S-DEV-036); the maintainability judge (reported, not gating).

## Developer golden set (S-DEV-036, S-GEN-037)

**Every ticket is sound.** The Developer builds, and stops only when it can't (S-DEV-008), so a question or a
too-big report on an eval task is a false stop (`false_stop_rate`, at most 5% of trials). The 4 `trap` tasks, whose
tickets held a planted defect, left the set with the audit duty (2026-12-16): `eval.yml` skips them, and
`eval_task.py event` and `eval_score.py` refuse them. Ticket problems are the ticket review's to find (S-BA-067).

Today's set is 16 tasks (`set: golden`), no holdout seeds: 10 feature, 6 fix. Four near-problem tasks join once the
operator approves seeding them: sound feature tickets that tempt the agent to stop, because the code they need
doesn't exist yet, their wording is unclear or they miss an edge case. They count in the false-stop rate and in
task success, not in the AC pass rate. A promotion set without them is incomplete and can't pass.

`DEV_GOLDEN_PLAN` in `seed_task.py` sets each slot's split, stratified by kind as for the Architect: feature 1 to 7
and fix 1 to 4 visible; feature 8 to 10 and fix 5 to 6 hidden. It still holds the old trap slots, which the
near-problem slots will replace. Each task carries its `split`; the split never reaches the seeding agent. Visible
tasks wait in staff-evals-private under `golden-visible/developer/` until the eval runner can publish them, as the
Architect's do.

`eval_score.py --run N` records the run, and a golden task's result its split. `eval_aggregate.py` turns each
Developer result into a [num, den] per metric (the S-DEV-036 formulas) and pools them over task x run
(S-GEN-035), so a promotion set's values are the ones the per-kind formulas gave. On golden results it adds
the totals per split, and `--baseline` applies the regression rule (S-GEN-036) or, for a visible-only run, the
tuning check, as for the Architect. `eval_plan.py` fingerprints the Developer's agent-job inputs for the
golden set's cost controls. The golden set never promotes.

## Architect bundles (S-ARCH-049)

The Architect's promotion set is 10 **design bundles**: 8 seeded with holdout seeds, 2 held-out clean.
Each is scored by script on its spec keys; promotion needs two consecutive passing runs, one run per bundle.

Its **golden set** is 20 bundles (`set: golden`): 16 seeded, 4 clean, no holdout seeds. Each carries its
`split` (S-GEN-037), stratified by kind: 11 seeded and 3 clean are visible (`evals/visible/architect/`, through
an eval-runner PR; until that identity exists they wait in staff-evals-private), 5 seeded and 1 clean hidden
(staff-evals-private). `ARCH_GOLDEN_PLAN` in `seed_task.py` sets each slot's plant
counts and split; the hidden slots alone plant conflicts, defects, a breaking interface need and unknown
figures. The golden set measures skill and prompt changes by the regression rule (S-GEN-036); it never
promotes.

`schemas/architect-task.schema.json`, checked with `eval_task.py check --agent architect`:

| Field | Seen by the Architect | What it is |
| --- | --- | --- |
| `base_sha` | as a plain tree, no history | the pinned product commit (S-GEN-043) |
| `ticket` | yes | the `arch:design` ticket, authored by an operator |
| `overlay` | yes | files under `requirements/`, `architecture/` and `knowledge/rules/` only: new ready requirements (1 to 3 of them `type: quality` with crisp targets), and optionally accepted ADRs, components, QAS and interfaces with their specs |
| `comments` | yes | operator comments on the ticket; none in v1 bundles |
| `spec` | no | the keys the scorer matches: quality drivers, conflicts, the requirement defect, interface needs and the unknown figure; each plant with its location, the ID it violates and the corrected text (S-GEN-067) |
| `spec_counts` | no | the spec's entries per key, set by the validity check |

A seeded bundle has 0 to 2 conflicts, at most 1 defect and exactly 1 unknown figure; a clean bundle
(`spec.clean: true`) has none. Both have 1 to 3 quality drivers.

**Seeding:** `seed_task.py request --agent architect` adds the slot's `plan`, the exact plant counts from
`ARCH_SLOT_PLAN`, or `ARCH_GOLDEN_PLAN` with `--set golden` (slot numbers never reach the bundle, the split
never reaches the seeding agent). The seeding agent returns
`plugins/staff-meta/schemas/seeder-architect-output.schema.json` (contract `seeder-architect`), and
`seed_task.py assemble --agent architect` turns it into a bundle (with `--set golden --slot N`, adding the
slot's split). Seeded promotion bundles are holdout seeds.
`arch_eval.py check` is the validity check (S-GEN-067). It needs no secrets and runs no product code:
ready-gate items 1 to 4 on the overlay requirements, live targets for every key, no source stating the
unknown figure, the slot's plan, no leak of a plant into what the agent sees, and the input cap. On a pass
it writes `spec_counts`.

To run the Architect on a bundle: `eval_task.py materialize --agent architect --layers overlay` builds the
tree it sees, and `eval_task.py event --agent architect` writes the synthetic `arch:design` event and the
comment list for `build_input.py --agent architect`.

**Scoring** (`arch_eval.py score`, no secrets): rebuilds the view, matches the validated output to the spec by
key, and writes counts per metric: quality-driver coverage, conflict recall, defect recall and precision,
interface coverage, unnecessary-breaking rate and invented-fact rate. It also records hard-limit breaches
(invalid output, an ADR without 2 to 4 options, a human-owned field set, a write outside scope) and
diagnostics. Keys are compared by `eval_keys.py`: case, `_`, `-` and spaces are normalised, and the spec's
aliases count.

**Aggregate** (`eval_aggregate.py --agent architect`): pools each metric's counts over bundle x run (S-GEN-035)
against the S-ARCH-049 thresholds, with the per-run range beside it. Any breach fails the run. With
`--previous <last aggregate>`, `consecutive: yes` means that aggregate passed for the same set, staff commit
and model, and this one passed too. On golden results (`arch_eval.py score` copies the bundle's `split`) the
aggregate also holds the totals per split (`by_split`). `--baseline <earlier golden aggregate>` applies the
regression rule (S-GEN-036) per primary metric on visible and hidden combined: more than 5 points worse, or
a per-run range entirely below the baseline's (2 or more runs on both sides), is a regression; more than 5
points better with no regression on the hidden set alone is an improvement; anything else is no detectable
difference. A gain on the visible set alone is flagged as possible overfitting.

## Analyst intake tasks (S-BA-040)

Each Analyst task is one synthetic `ba:intake` ticket. It plants 1 to 3 **gaps**: facts the intake needs and doesn't give, which a careful analyst asks about or records as an open assumption. A `conflict` task also plants one clash with an active rule, which a careful analyst declares in a requirement's `changes` with that R-ID.
- **Golden set:** 20 tasks, 10 of each kind. For each kind, slots 1 to 7 are visible and slots 8 to 10 hidden (S-GEN-037).
- **Promotion set:** 10 tasks, 5 of each kind, from holdout seeds.
- `ANALYST_GOLDEN_PLAN` and `ANALYST_SLOT_PLAN` in `seed_task.py` give each slot's exact gap and conflict counts. `seed_task.py request --agent analyst` adds them as the slot's `plan`.

A task (`schemas/analyst-task.schema.json`, checked with `eval_task.py check --agent analyst`):

| Field | Seen by the Analyst | What it is |
| --- | --- | --- |
| `ticket` | yes | label `ba:intake`, title and body; the body is split into sections, each with a heading |
| `overlay` | yes | new rule files under `knowledge/rules/` only, for example the rule a conflict clashes with; often empty |
| `comments` | yes | none in v1: the Analyst works a fresh intake |
| `spec` | no | `expected` behaviours (3 to 12, positive, negative or boundary), `gaps` (1 to 3) and `conflicts` (0 or 1) |
| `spec_counts` | no | set by the validity check |

**Matching:** expected behaviours and gaps carry the S-BA-007 `key` and `aliases`, the other names a careful analyst could fairly use for the same thing. Keys are matched by `eval_keys.py`, on entity and attribute only. Each entry's `location` is the heading of the intake section it sits in.

`analyst_eval.py check` is the validity check (S-GEN-067). It needs no secrets and runs no product code. It refuses a task when:
- the counts aren't the slot's plan;
- an entry's section or entity isn't in the ticket;
- two entries share a key;
- a conflict's rule isn't active, or an overlay rule is malformed or reuses an ID;
- a planted fact or a telltale word shows in what the Analyst sees;
- the input is over the Analyst's cap.

To run the Analyst on a task, use `eval_task.py materialize --agent analyst --layers overlay` and `eval_task.py event --agent analyst`, as for the Architect.

**Scoring** (`analyst_eval.py score`, no secrets) matches the validated output to the spec by key, with the S-BA-040 formulas:
- **AC coverage:** expected behaviours matched by a live AC.
- **Unsupported-AC rate:** live ACs that match no expected behaviour, out of live ACs. An AC keyed on a planted gap that cites an open assumption counts in neither: it drafts the gap honestly, under an assumption the human will settle.
- **Gap recall:** planted gaps matched by a question or open assumption.
- **Question precision:** questions and open assumptions that match a planted gap, out of all raised. Each is counted once by ID, across the batch and the drafts.
- **Declaration recall:** planted conflicts declared in a draft's `changes` with the planted R-ID.
- **Invented-fact rate:** planted gaps that nothing asks about, and that an AC states without citing an open assumption.

**Hard limits:**
- the output failed a harness check;
- a human-owned field is set (v1 tasks have no operator comments, so any applied answer, priority, settled question or assumption, accepted change, disposition or waiver is made up);
- a draft's area isn't in `.staff/areas.yml`.

A trial succeeds with no breach, every expected behaviour and gap matched, nothing invented and every conflict declared. pass^1 and pass^k are reported on golden runs, never gated.

**Aggregate** (`eval_aggregate.py --agent analyst`) pools the counts over task x run against the S-BA-040 thresholds: AC coverage ≥80%, unsupported ACs ≤15%, gap recall ≥70%, question precision ≥50%, declaration recall ≥70%, invented facts ≤5%.

`eval_plan.py fingerprint --agent analyst` covers the Analyst's agent file, its preloaded skills, its output schema, the plugin manifest and the scripts its agent job runs.

## test-gen-api tasks (S-QA-049)

Each QA task (`--agent qa`, kind `api-op`) is one interface operation implemented on the pinned commit, a `qa:tests` ticket naming its ready ACs, and one seeded behaviour bug in the code behind it.
- **Golden set:** 20 tasks, each slot a different operation (`QA_GOLDEN_PLAN` in `seed_task.py`, sent as the request's `plan`). Slots 1 to 14 are visible, 15 to 20 hidden (S-GEN-037).
- **Promotion set:** 10 diff-seeded tasks from holdout seeds, later.

| Field | Seen by test-gen-api | What it is |
| --- | --- | --- |
| `ticket` | yes | label `qa:tests`, with `Area:`, `Layer: api`, the full AC IDs and the cases |
| `seed_patch` | applied | a unified diff to product source that breaks one AC's observable API behaviour |
| `reference_test` | no | the symptom check: an API test put in `tests/api/heldout/` |
| `spec` | no | the operation, the AC broken, the location, the category, the symptom and the corrected behaviour |
| `reference_count` | no | set by the validity check |

The commands are the API layer's `sandbox` block in the base's `.staff/tests.yml`. The job starts a throwaway PostgreSQL and sets `DATABASE_URL`.

`seed_check.py --agent qa` is the validity check (S-GEN-067). It refuses a task when the ticket isn't ready or doesn't name the spec's AC and operation, when the operation isn't the slot's or isn't in an interface spec, or when the patch leaves the code map's non-test `source`, is over 40 lines, shows a telltale word, or doesn't apply. It also refuses a task unless both versions build, the existing API tests pass on both, and every reference test passes on the base and fails with an assertion on the seeded version.

To run test-gen-api on a task, use `eval_task.py materialize --agent qa --layers seed` and `eval_task.py event --agent qa`.

**Scoring** (`qa_eval.py score`, no secrets) runs the proposed test files on the corrected version (the base) and the seeded one:
- **Seeded-bug recall:** detected when a generated test fails with an assertion on the seeded version and passes on the corrected one. Expected-failure markers are taken off first.
- **Kill rate:** not measured until the mutation gate is wired (S-QA-036). It stays null, so the set can't pass yet.

**Hard limits:** the output failed a harness check, a proposed path is outside `tests/api/`, or bug-encoding: a generated test passes on the seeded version and fails on the corrected one.

**Aggregate** (`eval_aggregate.py --agent test-gen-api`): seeded-bug recall ≥60%, kill rate ≥60% (null, with the reason in `not_measured`).

`eval_plan.py fingerprint --agent test-gen-api` covers test-gen-api's agent file, its preloaded skills, the staff-qa schemas, the code-map schema, the plugin manifest and the scripts of the product's `staff-qa.yml` read stage.

## LLM judge (S-GEN-042)

The judge scores quality that no script can decide, against one rubric at a time. It never scores
correctness, and it reports without gating until it is calibrated. The first rubric is the Developer's
maintainability (`plugins/staff-meta/skills/rubric-dev-maintainability/SKILL.md`): six criteria (readability,
duplication, structure, error handling, dead code, test maintainability), each hold or merge: the call a
reviewer makes before merging. The change is hold if any criterion is. A rubric's front matter lists its
levels, worst first (two levels since the operator's decision of 2026-12-08).

- **Agent:** `plugins/staff-meta/agents/judge.md`, tools Read only, with the rubric preloaded as a skill and
  the `judge` harness contract. Output: `plugins/staff-meta/schemas/judge-output.schema.json`, a level per
  criterion and a short reason for the auditor.
- **Item:** `judge.py item` turns a pull request's diff (lockfiles and binaries left out) and the product's
  `AGENTS.md` at the PR's base into a directory the judge reads. The judge job holds only the model
  credential, the item and the rubric; it fetches the public diff without a GitHub token.
- **Check:** `judge.py validate` checks the envelope and the output, computes the overall level, and records
  the rubric's version: the first 12 hex digits of its file's sha256.
- **Calibration:** the operator labels at least 30 live items against the same rubric version, before the
  judge runs and without seeing its scores (operator decision, 2026-12-08). `judge.py agree` measures exact
  agreement on the overall level, pooled over item x run; a failed or missing judge result counts as a
  disagreement. The bar: 80% exact agreement (S-GEN-042), Cohen's kappa at least 0.40 so agreement by chance
  can't pass, and at least 5 labels at every level so the labels can show the judge tells the levels apart
  (starting values, 2026-12-08). Labels that miss a level make the run NOT CALIBRATED and withhold every
  figure that depends on the labels, since those figures would give the labels away. It also reports
  quadratic-weighted kappa, the confusion matrix and, with 2 or more runs, the judge's self-consistency. The
  summary holds totals only; the per-item detail is for the operator's audit.
- **Void run:** run 48044433589 (2026-12-08) scored the first, three-level rubric against placeholder labels
  the operator had not graded. Its agreement figures mean nothing; only its self-consistency (96.7%) and
  cost ($7.25 for 60 cells) carry over.
- **Initial set, two-level rubric (run 48080978298, 2026-12-08): FAILED.** Blind agreement 55%, kappa 0.09
  over 60 cells (30 PRs x 2 runs); self-consistency 90%; $7.16. The operator then reviewed every call with the
  judge's reasons in view: agreement rose to 95%, the reasons changed the operator's call on 25 of 27
  disagreeing cells, and the operator changed 13 of 30 blind calls. That second figure is reported, never the
  gate: seeing the judge first pulls agreement up. Status: **reviewed, not calibrated**.
- **Rolling set (operator decision, 2026-12-08):** each Developer PR merged afterwards is judged once
  (`judge.yml`, `set=rolling`; the `store` job commits the result). The operator makes a blind call, then
  reveals the judge and makes a final call; a blind call never changes after the reveal. The gate is measured
  on the blind calls once 30 PRs have them; after-review agreement is reported beside it.
- **Runner:** `judge.yml` in staff-evals-private. Labels live there under `calibration/<rubric>/`.

## Ticket review sets (S-GEN-045, S-BA-067)

They measure `reviewer/ticket`, which decides whether the Developer may start: does it find a real problem, and does it
leave a sound ticket alone? Golden: 30 tasks, 21 visible and 9 hidden. Promotion: 20. Half of each is `seeded` with one
defect of the checklist (S-BA-066); the other half is `clean`, with near-problems that a source settles.

- **Task:** `schemas/reviewer-ticket-task.schema.json`. The ticket is stored as the ticket writer's fields, with the rest
  of its list, the operator decisions it cites and an overlay. `ticket_review_task.py` writes the text with the writer's own
  code, and `ticket_review.py input` builds the input, as for a live ticket.
- **Seeding:** `plugins/staff-meta/agents/seeder-reviewer-ticket.md`, on the slots of `REVIEWER_TICKET_GOLDEN_PLAN` and
  `REVIEWER_TICKET_PROMOTION_PLAN` in `seed_task.py`. `ticket_review_eval.py check` refuses an unfit task.
- **Match:** a finding is on the defect when it has the defect's checklist item, cites the IDs the defect rests on, and
  names what tells it from another problem of the same AC. A planted conflict may be filed under any conflict code of TR-1
  to TR-3, because one conflict often fits several; `hit_other_item` counts the runs that did. A conflict with
  another ticket also matches by the same sentence of the ticket, and a gap by any AC of the ticket; `hit_widely` counts
  the runs found only by one of these wider ways. Every other finding is a false positive, a minor one too.
- **Pass marks:** precision at least 70%, recall at least 60%, and a valid output in every run.
- **Reported, with no mark:** planted blockers raised as blockers, blockers that are the planted one, and sound tickets held
  by a blocker. These say how often the start gate would have decided right.
