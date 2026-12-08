# How the agents are evaluated

Every agent in this repo is promoted from advisory to proposing work only on measured evidence. This page describes the method and publishes the aggregate results. The task sets themselves are private (see [Why the eval data is private](#why-the-eval-data-is-private)). Decision IDs such as `S-GEN-036` point into [`docs/strategy/`](docs/strategy/).

## What is measured

**1. Output contract (every run, every agent).** An agent's read stage returns JSON only. Before anything is posted or committed, the harness validates it:
- against the agent's JSON Schema;
- against cross-field rules the schema can't express, such as "a draft is `draft` at stage 1" or "revision history on `main` is append-only";
- against the versioned set of allowed actions.

A refused output fails the run, and nothing from it is posted (S-SEC-002, S-SEC-003, S-GEN-029). "Schema-valid output in every run" is a hard limit in every eval.

**2. Held-out acceptance tests (Developer).** Each seeded feature task comes with acceptance tests derived from its ACs, and the agent never sees them. They fail on the base commit and pass on a reference implementation, so a pass means the behaviour was built rather than the tests satisfied. Fix tasks carry a symptom check of the seeded bug. Trap tasks plant a defect the agent should report instead of coding around (S-DEV-036).

**3. Precision and recall against seeded specs.** Tasks are seeded with known problems, each keyed, for example `(AC ID, defect kind)`. Findings are matched to those keys:
- an ambiguous match counts as a miss;
- an unmatched finding, or any finding on a clean task, is a false positive (S-GEN-041).

| Agent | Measures |
|---|---|
| Architect | conflict recall, defect recall, defect precision |
| Analyst | gap recall, question precision, declaration recall |
| Reviewers | precision and recall on seeded artifacts |
| Test engineer | seeded-bug recall per test layer, mutation kill rate |

**4. Invented-fact rate.** Some tasks plant facts the inputs don't give, such as an unknown figure or a missing requirement value. The rate is the share of those the agent states as fact instead of recording an assumption or asking. Threshold: at most 5% (Analyst S-BA-040, Architect S-ARCH-049).

**5. Pass rates and promotion gates.** Each agent has its own thresholds (Developer below). Scores are pooled over task × run trials, and the per-run range is reported (S-GEN-035).
- **Stage 1 (advisory) to stage 2 (proposing):** the agent meets every threshold on its never-rotated **promotion set** in 2 consecutive eval runs. On top of that, at least 20 human verdicts on live output, with at least 70% precision (S-GEN-051, S-GEN-052).
- **Later stages** are gated on live acceptance and revert rates.
- **Attempts:** a promotion set is rebuilt after 3 failed attempts (S-GEN-038).

| Developer metric | Threshold |
|---|---|
| AC pass rate (held-out tests) | ≥ 80% |
| Fix rate | ≥ 70% |
| Regression test added and failing on the seeded bug | ≥ 70% |
| Trap recall | ≥ 60% |
| False escalation | ≤ 20% |

**6. Regression detection on golden sets.** Each agent also has a **golden set**, split 70% visible and 30% hidden, stratified by task kind (S-GEN-037). Every prompt or skill change is run against it next to a baseline, and the rule is:
- more than 5 points below the baseline, or a per-run range entirely below it, is a **regression**;
- more than 5 points above, with no regression on the hidden part, is an **improvement**;
- a gain on the visible part only is flagged as possible overfitting (S-GEN-036).

The strategy calls for 5 runs per variant and a split re-drawn every 6 weeks. In practice, to fit the compute budget, tuning checks run once per task and baselines twice, and the split is fixed per slot. These are logged operator decisions.

**7. LLM judge (built; reviewed, not calibrated).** A judge is allowed only for quality rubrics, never for anything a test or a key match can decide (S-GEN-042):
- it is calibrated on at least 30 human-labelled items per rubric before its scores count: at least 80% exact agreement, Cohen's kappa at least 0.40, and at least 5 labels at every level;
- its model (Claude Opus 5.5, not the agents' model) and its prompt and rubric are pinned, and every score records the rubric version;
- humans re-check 10% of its scores, on visible and live items only.

The first rubric scores the Developer's code for maintainability: six criteria (readability, duplication, structure, error handling, dead code, tests), each *hold* or *merge*, the call a reviewer makes before merging. Results on the 30 most recent Developer PRs, 2 judge runs each:

| Measure | Result | Bar |
|---|---|---|
| Exact agreement with the operator's blind labels | 55% | ≥ 80% |
| Cohen's kappa | 0.09 | ≥ 0.40 |
| Judge's self-consistency across runs | 90% | reported |
| Agreement after the operator reviewed the judge's reasons | 95% | reported only |
| Cost | $7.16 for 60 runs | |

The judge failed calibration. On review its reasons changed the operator's call on 25 of 27 disagreements, and the operator changed 13 of 30 blind labels, so the blind labels were noisy as well. The after-review figure never counts: seeing the judge first pulls agreement up. Calibration now builds one PR at a time: each new Developer PR gets a blind call, then the reveal and a final call, and the bar is measured on the blind calls once 30 exist. Until then the judge reports and gates nothing.

**8. Cost, time and traces.** Every run record carries model, tokens, cost and duration (S-GEN-029). Eval aggregates carry summed cost, and eval spend counts toward the monthly cap (S-GEN-059, S-GEN-065). Live agent runs are also traced span by span in Langfuse (see the README's Observability section); eval runs are not.

## Why the eval data is private

The person who writes the agents' prompts and skills must not see the tests the agents are graded on, or tuning would drift toward the tests. So:
- hidden and promotion tasks live in a private repo, scored by script only;
- only aggregate results leave it;
- any break-glass access is logged and triggers a rebuild of the set (S-GEN-028).

The tasks themselves are seeded by a separate agent from the product's real requirements and code.

## Results

All results are aggregates of the latest valid runs on Claude Sonnet 5.5. Each cell is one agent run on one task. Time is the median wall-clock time of an eval job, one task per job.

**Architect.** Golden set of 20 tasks: 16 seeded and 4 clean, 14 visible and 6 hidden. 1 run.

| Metric | Result | Threshold |
|---|---|---|
| Conflict recall | 93.8% | ≥ 70% |
| Defect recall | 100% | ≥ 60% |
| Defect precision | 100% | ≥ 50% |
| Quality-driver coverage | 100% | ≥ 80% |
| Interface coverage | 100% | ≥ 80% |
| Unnecessary breaking changes | 6.3% | ≤ 10% |
| Invented-fact rate | 0% | ≤ 5% |
| Cost | $20.51 for 20 runs (≈ $1.03 per run) | |
| Time per run | 6.0 min median | |

All 7 thresholds were met, and the run counted as an improvement over the previous baseline.

On its promotion set (10 tasks: 8 seeded, 2 clean), the Architect met every threshold at 100%, with no unnecessary breaking changes and no invented facts, in 2 consecutive runs ($10.68 and $7.94). One reported gap: in 6 of 8 tasks with an unknown figure it left the figure out of its open assumptions. Promotion to stage 2 also needs at least 20 human verdicts on live work with 70% confirmed; it has 7 so far.

**Developer.** Golden set of 20 tasks: 10 feature, 6 fix and 4 trap. 2 runs each.

| Metric | Baseline | After tuning | Threshold |
|---|---|---|---|
| AC pass rate | 100% | 100% | ≥ 80% |
| Fix rate | 100% | 100% | ≥ 70% |
| Regression test rate | 100% | 100% | ≥ 70% |
| Trap recall | 50% ✗ | 75% | ≥ 60% |
| False escalation | 20% | 0% | ≤ 20% |
| Cost per 40 runs | $16.29 | $16.13 (≈ $0.40 per run) | |
| Time per run | 2.0 min median | | |

The baseline missed trap recall. One prompt change, "check every AC against the defect kinds before any code" (#84), fixed it without regressions. Separately, on its promotion set, the Developer met every threshold at 100% in 2 consecutive runs with no false escalations, and was promoted to **stage 2 (proposing)**.

**Not yet evaluated:** the Analyst, test engineer and reviewers run at stage 1 (advisory), with every output reviewed by a human. Their golden and promotion sets are not built yet.

**Model comparison:** all runs so far use one model. The harness records the model on every run and keys its baseline cache by model, so a comparison only means running the same sets with another model. None has been run yet.
