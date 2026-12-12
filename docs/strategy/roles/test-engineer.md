# Test Engineer Strategy (QA)

Updated Dec 12, 2026

## Purpose and scope

This doc covers how the product is tested when one human works with agent staff: test layers, test generation, healing, exploratory testing, mutation and the quality gates. QA comes after BA, ARCH and DEV (`docs/decisions.md`, 2026-11-20). It consumes ready ACs, test conditions, rules, approved interface versions, accepted QAS and product PRs, and gives every role one test convention. It is product-agnostic and stack-agnostic: tests on each layer use the stack of the app code on that layer (S-GEN-002).

It honours the common set in S-GEN-064, plus S-GEN-015 (it consumes test conditions) and S-GEN-025 (it authors `knowledge/discovered/**`). Its main source is the legacy `docs/test-automation-strategy.md`; where a later decision differs, the later decision wins (Assumptions item 3).

Markers: *(starting value)* means accepted in `docs/decisions.md`. *(proposed)* means awaiting confirmation, and none is open. Named tools are examples.

## Ownership and agents

- **S-QA-001** Ownership split:
  - **The human decides** what counts as a bug (verdicts on suspected issues, failure items and draft bug tickets), test priorities (the `qa:*` start labels and the charter's `to_discover` line), every merge (S-GEN-003), sign-off on every flagged diff that removes or weakens verification (G3), quarantine extensions, and `.staff/tests.yml`.
  - **Agents** generate, run, heal, explore, classify and report.

  No agent sets anything human-owned (S-QA-015). *Depends on:* S-GEN-001, S-GEN-003, S-GEN-020, S-QA-015.
- **S-QA-002** Agents and checks in staff-qa (S-GEN-014). Each agent is its own eval unit (S-GEN-030):
  - **`test-gen-unit`, `test-gen-api`, `test-gen-ui`:** write tests per layer for product PRs, interface changes, coverage gaps and confirmed bugs, and repair citations. One unit per layer, because each layer has its own eval row, oracle run, mutation approach and thresholds (S-QA-049).
  - **`ci-healer`:** classifies every failing test (S-QA-028), heals only test issues and landed fixes, and runs the flaky-test policy.
  - **`exploratory`:** drafts charters, runs timeboxed sessions against a running build, and drafts bug tickets, candidate tests and discovered knowledge.
  - **`mutant-drafter`:** drafts concern-driven mutants for the mutation gate (`docs/decisions.md`, 2026-11-21). It is a unit of its own, so that generation never grades its own tests: it never sees the tests it gates, and the generator never writes mutants. It holds no token and writes nothing (S-QA-039).
  - **`equivalence-filter`:** calls surviving mutants, tool and concern alike, equivalent or not. It is label-based (S-GEN-068), holds no token and writes nothing (S-QA-038).
  - **`reviewer/tests`:** the `tests` artifact type of the shared reviewer; this doc owns its checklist (S-QA-043). QA produces the most PR volume, and a qualified pre-review (S-GEN-062) checks what no script can: whether an expected value matches its cited source.

  **Checks, not agents:** the mutation gate (S-QA-036), the intake check that starts generation on DEV PRs (S-QA-012), and the QA diff checks (S-QA-040). The gate runs tool mutants and applies the drafter's mutants by script. The two model calls it uses, drafting and equivalence, are split out so each can be measured and staged on its own. *Depends on:* S-GEN-014, S-GEN-030, S-GEN-062, S-GEN-068, S-QA-012, S-QA-028, S-QA-036, S-QA-038, S-QA-039, S-QA-040, S-QA-043, S-QA-049.
- **S-QA-003** Identities. The QA agents run as the staff-qa identity, `reviewer/tests` as staff-review (S-GEN-026). Branches are `agent/<agent>/*`, under the prefix lint of S-ARCH-003. Per-job tokens carry no workflow-file permission (S-SEC-006). *Depends on:* S-GEN-026, S-SEC-002, S-SEC-006, S-ARCH-003.

## Layers and paths

- **S-QA-004** Layers. Tests use the layer's app stack and that ecosystem's standard test framework, so they share build tooling, types and mutation tooling with the code (`docs/decisions.md`, 2026-11-20).

  | Layer | Written by | Target share |
  | --- | --- | --- |
  | Unit | DEV for its own PRs (S-DEV-014); `test-gen-unit` for survivors and gaps (S-QA-012) | No ratio: every PR that changes logic gets unit tests |
  | API contract (schema, error format, auth per role, validation) | `test-gen-api`, from approved versions | ~50% *(starting value)* |
  | API behaviour (rules, invariants) | `test-gen-api`, from rules, ACs and test conditions | ~30% *(starting value)* |
  | UI journeys | `test-gen-ui`, for the core journeys in the product core (S-GEN-018) | ≤20% *(starting value)*. Other UI specs need an operator request |
  | Characterization | Tools or agents, labelled (S-QA-006) | Tracked separately |
  | Exploratory and manual | `exploratory`; the human for usability, visual and release acceptance | No ratio |

  The ratio covers agent-written API and UI tests. Black-box tools that commit no test code, such as spec fuzzers, are exempt from the stack rule. Behaviour tests prefer an in-process test client where the backend has one, because it makes code mutation affordable (S-QA-036). *Depends on:* S-GEN-002, S-GEN-018, S-DEV-014, S-QA-006, S-QA-012, S-QA-036.
- **S-QA-005** Test map (closes the artifact-path part of OD-GEN-2 for QA). The human declares QA's paths and per-layer settings in `.staff/tests.yml`, human-only like every `.staff/` file (S-GEN-025). Its schema ships in staff-qa `schemas/`. Per area and layer:
  - `paths`: test globs. The unit layer uses `unit_tests` from `.staff/code.yml` (S-DEV-004);
  - `stack`: a key into the `code.yml` `guard_patterns` and `test_list`, or the layer's own patterns and `test_list` where its framework differs; plus `expected_value` (a capture pattern for assertion lines) and the `matcher_strength` order;
  - `locators` (allowed and banned patterns), `mocks`, `request_docs` and `fixtures` globs, `mutation` (tool and command per approach) and `fuzz` (command or `none`). `fixtures` globs must sit inside the layer's `paths`.

  QA also keeps `qa/quarantine.yml`, the quarantine registry (S-QA-029). QA checks read both files from the base branch. Without an entry for its area and layer, a QA read stage fails closed and the digest lists the gap. *Depends on:* S-GEN-017, S-GEN-025, S-GEN-063, S-DEV-004, S-QA-029, OD-GEN-2.

## One test convention for every role

- **S-QA-006** Oracle rule for every test, on every layer and by every author (a stricter local rule on S-TESTAB-006; closes its part of OD-TESTAB-5):
  - Every expected value comes from a source cited by ID (S-QA-007): a ready AC, an active rule, a test condition, an approved or deprecated interface version for its own version (S-ARCH-021), or the `measure` of an accepted QAS. Never from what the code returns or the page shows.
  - Candidates are never an oracle (S-BA-022, S-ARCH-004).
  - A test with no source to cite is labelled `characterization`. So are tool-generated tests, recorded traffic, and tests of an `as-built` version until `provenance_confirmed_by` is set (S-ARCH-008). Characterization tests are reported separately in every metric and never count toward coverage or bugs caught.
  - Behaviour that needs a source and has none gets a `missing` requirement-defect item (S-QA-011).
  - Test design follows S-DEV-015's last bullet on every layer.

  A DEV test that meets S-DEV-015 meets this rule. The only addition is the QAS `measure` (closes OD-DEV-1's oracle item). *Depends on:* S-TESTAB-006, S-BA-022, S-ARCH-004, S-ARCH-008, S-ARCH-021, S-DEV-015, S-QA-007, S-QA-011, OD-DEV-1.
- **S-QA-007** Citation form. Every test uses test citation form v1 (S-DEV-016): the `cites:` token, or `characterization`. One additive extension: `QAS-n` joins the accepted IDs, for quality tests (S-QA-023). IF elements are cited as `IF-n@x.y.z#<element>`, with the operation, error or event name as the element, which the ARCH trace check reads (S-ARCH-029, -030). *Depends on:* S-BA-021, S-ARCH-029, S-ARCH-030, S-DEV-016, S-QA-023.
- **S-QA-008** Test ID. Every test uses test ID v1 (S-DEV-045) unchanged, from the layer's `test_list` (S-QA-005). BA `verifying_checks`, the stale-rule check, the QA checks, quarantine entries and QA records all key tests by it. *Depends on:* S-BA-008, S-BA-025, S-DEV-045, S-QA-005.
- **S-QA-009** Cited values are frozen. An agent never changes a cited expected value to make a test pass. The value changes only with its source: the cited ID retires with a replacement (S-BA-010, S-ARCH-012), or a newer interface version arrives (S-ARCH-023). The cited-value lint enforces it (S-QA-040).

  **When a cited test fails on the product PR it was written for:**
  1. The test stays, with the stack's strict expected-failure marker, so a later fix shows as an unexpected pass.
  2. The agent posts one advisory "suspected product issue" comment on the product PR: cited ID, expected and actual values, evidence refs. It never blocks the product PR.
  3. An operator line that resolves to its `SI-n` item (S-GEN-071) starts the generator again (S-QA-013): verdict `confirmed` (a bug: it drafts the defect ticket, S-QA-011, and links it from the test); `source-wrong` (S-QA-031: it raises a requirement-defect item, and the test is regenerated once the source changes); or verdict `rejected` (it fixes or drops the test).
  4. No expected-failure test reaches `main` without a linked defect ticket (S-QA-040). Merging follows S-QA-012.

  *Depends on:* S-GEN-071, S-BA-010, S-ARCH-012, S-ARCH-023, S-QA-011, S-QA-012, S-QA-013, S-QA-031, S-QA-040.
- **S-QA-010** Inputs (closes OD-BA-1's schema, `changes` and trigger items, and the trigger part of OD-BA-3 for QA):
  - QA agents cite only ready ACs (S-BA-019), active rules, approved or deprecated versions (S-ARCH-011) and accepted QAS. The affected ACs of a `changed` requirement are skipped until it passes the gate again. Readiness comes from the BA and ARCH trace matrices of the latest `main` run.
  - Test conditions v1 (S-BA-048) is confirmed unchanged as the schema staff-qa consumes (S-GEN-022). The Analyst keeps authorship (S-BA-050).
  - A declared rule change is a `changes[]` entry with `accepted_by` set (S-BA-006) for a rule the test cites. Free-text notes never count.

  *Depends on:* S-GEN-022, S-BA-006, S-BA-019, S-BA-048, S-BA-050, S-ARCH-011, OD-BA-1, OD-BA-3.
- **S-QA-011** Problems go back (closes the defect-item part of OD-BA-3 for QA, and OD-DEV-2's ticket fields):
  - **Requirement problems** become requirement-defect items (S-BA-048), never free comments. QA posts each on the target requirement's ticket, whatever started the run, linked from its own comment or item. Two readings of an expected value → `ambiguous`; an AC or test condition against an active rule → `contradicts`; an outcome no stable identifier or seam exposes → `untestable`; behaviour with no source → `missing`.
  - **Product bugs** become draft defect tickets `{target, expected, actual, evidence_refs, repro[], severity_guess, build_digest, run_id}`. `target` is an AC, R-ID, IF element or QAS. `repro[]` holds at most 20 steps *(starting value)*, each a bounded field (S-SEC-002). The human labels a ticket `dev:fix` (S-DEV-017).
  - **Suspected vulnerabilities** go to private reports (S-SEC-011).

  *Depends on:* S-SEC-002, S-SEC-011, S-BA-048, S-DEV-017, OD-BA-3, OD-DEV-2.

## Working split with DEV

- **S-QA-012** Split (closes OD-DEV-2 and the QA part of OD-GEN-10):
  - **Test PRs:** QA reaches a product PR only through a test PR based on that PR's branch, so its tests run on the PR's build. It never pushes to that branch and never touches `source` paths (S-QA-014). A test PR merges only into `main` or a human product PR's branch, never into an `agent/*` branch. Once a DEV PR merges, the generator retargets its test PR to `main`, and the base check blocks any earlier merge (S-QA-041; `docs/decisions.md`, 2026-11-20). If the product PR closes unmerged, the test PR closes too.
  - **On DEV agent PRs** other than `kind: upkeep`, which intends no behaviour change (S-DEV-009), the QA intake check (S-QA-041) starts generation only where DEV tests leave work: `test-gen-unit` on mutation-gate survivors of the PR; `test-gen-api` and `-ui` for ACs declared `full` that sit in `untested_acs` with `other-layer`, and for the elements in `implements[]` (S-DEV-009).
  - **On human PRs,** generation runs when an operator applies `qa:tests`.
  - **Mutation gate on DEV PRs** other than `kind: upkeep`: it runs on the changed lines when the PR becomes ready and when its review is re-requested, and posts survivors in one structured comment. It is advisory (S-QA-036). `test-gen-unit` owns those survivors; for the Developer they are advisory input only (S-DEV-014).
  - **`main` belongs to the healer:** it heals only on `main`, and never heals a test inside an open product PR. On a human PR it only comments a classification; DEV PRs handle their own failures (S-DEV-006, -042; S-QA-030).
  - **Test gaps:** a merged `fix` PR's `not_unit_observable`, and a merged PR's `other-layer` entries, start `test-gen-api` or `-ui` against `main` (S-DEV-010, -017).
  - **Flaky hand-off:** tests that DEV runs list as flaky (S-DEV-042) join the healer's nightly flake sweep (S-QA-029).
  - **Unit tests** that a DEV PR adds are DEV's (S-DEV-014). QA unit tests share the `unit_tests` paths and the same checks.

  *Depends on:* S-DEV-006, S-DEV-009, S-DEV-010, S-DEV-014, S-DEV-017, S-DEV-042, S-QA-014, S-QA-029, S-QA-030, S-QA-036, S-QA-041, OD-DEV-2, OD-GEN-10.

## Triggers, scope and human-owned items

- **S-QA-013** Triggers (closes OD-GEN-1 for QA). The event classes are those of S-BA-034: operator events, staff-app PR events (which may trigger only `reviewer/tests`), and check and schedule events. Everything else is dropped.

  | Agent | Starts when |
  | --- | --- |
  | `test-gen-*` | The intake check dispatches it for a DEV agent PR (S-QA-012). An operator applies `qa:tests` to a product PR, or re-applies it after new pushes. The mutation gate leaves survivors on its own test PR (S-QA-037). A merged PR leaves a test gap (S-QA-012). An operator dispatches it for an area and layer with its targets in one `scope[]` input; a malformed target drops the whole dispatch as `class` (S-QA-057, S-DEVOPS-017). A spec-change event arrives (S-ARCH-054). The nightly run finds newly implemented IF elements (S-ARCH-027), implemented IF operations no test cites (S-ARCH-030), active rules without verifying checks (S-BA-021), or tests citing retired IDs (S-QA-025). The healer routes a `qa:test-update` item. A quarantined test it owns reaches the 14-day escalation (S-QA-029). An operator posts a verdict or `source-wrong` line that resolves to its `SI-n` item (S-QA-009), confirms a bug that came with a candidate test (S-QA-035), merges or closes the product PR its test PR is based on (S-QA-012), reviews its PR or answers its question |
  | `ci-healer` | A test fails in CI on `main`, or in a scheduled run on `main`. A strict expected-failure test passes. A test fails on a human product PR (classification only). The nightly flake sweep (S-QA-029). An operator gives a verdict label or `qa:source-wrong` on a failure item (S-QA-031), reviews its PR or extends a quarantine |
  | `exploratory` | The nightly run finds a REQ newly `implemented` (S-DEV-044): it drafts a charter. An operator applies `qa:explore` to that ticket, or dispatches it for an area: it runs a session. An operator reviews its PR |
  | `mutant-drafter` | The mutation gate's workflow launches it, before the mutants run, with the concerns of the code under test (S-QA-039) |
  | `equivalence-filter` | The mutation gate's workflow launches it with the run's survivors (S-QA-038) |
  | `reviewer/tests` | A `test-gen-*` or `ci-healer` PR outside the stage-3 lane becomes ready for review, or its review is re-requested. An operator applies `qa:review` to a human PR that touches test paths |

  A new push to a product PR doesn't re-run generation. A new run closes the earlier open test PR for the same product PR and layer as "superseded by #N". Withdrawals (S-GEN-071) start nothing. *Depends on:* S-GEN-005, S-GEN-071, S-BA-021, S-BA-034, S-ARCH-027, S-ARCH-030, S-ARCH-054, S-DEV-044, S-QA-009, S-QA-012, S-QA-025, S-QA-029, S-QA-031, S-QA-035, S-QA-037, S-QA-038, S-QA-039, S-QA-057, S-DEVOPS-017, OD-GEN-1.
- **S-QA-014** Path scope (closes the agent-scope part of OD-GEN-2 for QA). The scope lint (G2) enforces it by branch prefix (S-ARCH-003), and fails a QA commit without a `Staff-Run-Id` trailer (S-GEN-029).

  | Agent | Writes |
  | --- | --- |
  | `test-gen-unit` | The area's `unit_tests` globs |
  | `test-gen-api`, `test-gen-ui` | The layer's `paths`, `mocks` and `request_docs` globs |
  | `ci-healer` | Test paths of every layer; `qa/quarantine.yml` |
  | `exploratory` | `knowledge/discovered/**` (S-GEN-025) |
  | `mutant-drafter`, `equivalence-filter` | No paths and no token |
  | `reviewer/tests` | No paths: comments and the label `qa:not-ready` |

  Each agent never writes outside its row. In particular, no QA agent writes `source`, `protected`, `verification_config`, `generated` or `dependency_files` (S-DEV-004), `.staff/**`, `.github/**`, CI paths, `AGENTS.md`, `requirements/**`, `architecture/**` or other `knowledge/**` paths. *Depends on:* S-GEN-020, S-GEN-025, S-GEN-029, S-ARCH-003, S-DEV-004, S-QA-005, OD-GEN-2.
- **S-QA-015** Human-owned:
  - the labels `qa:tests`, `qa:explore`, `qa:review` and `qa:source-wrong`, accepted only from accounts in `governance/operators.yml` (S-GEN-071);
  - the charter's `to_discover` line, when an operator writes one (S-QA-033);
  - verdicts (G12): labels on QA tickets, verdict lines on `SI-n`, `P-n` and `M-n` items, `source-wrong` lines and the S-QA-037/-038 forms;
  - sign-offs on flagged diffs in the S-ARCH-053 form, and the one extension of a quarantine entry, with a written reason;
  - answers to QA questions, counted as in S-BA-015;
  - `.staff/tests.yml`.

  No QA agent applies or removes these labels or any `verdict:*` label, or writes a verdict line, a QA verdict form or a digest tick (G12). Every check that reads them accepts them only from operator accounts. *Depends on:* S-GEN-020, S-GEN-071, S-BA-015, S-ARCH-053, S-QA-033, S-QA-037, S-QA-038.

## Safety, output and load

- **S-QA-016** Safety, QA's share of G3:
  - Never remove or weaken an assertion, skip a test, or change a cited value to make a test pass (S-QA-009).
  - Never heal a failure that the classification table doesn't label a test issue or a landed fix (S-QA-028). A suspected product issue is never healed.
  - Every diff the QA checks flag needs an operator sign-off (S-QA-040).
  - QA checks block agent PRs, DEV's included, and only report on human PRs (S-QA-041).

  *Depends on:* S-GEN-020, S-QA-009, S-QA-028, S-QA-040, S-QA-041.
- **S-QA-017** Work sandbox, a stricter local rule on S-SEC-002 and S-SEC-007 for every QA agent that runs the product or tests. It follows S-DEV-042's three steps: a model-free fetch step with read-only tokens builds the bundle (redacted per S-QA-048); the model works in the S-GEN-066 profile's `work` variant (S-DEVOPS-024), with test-only credentials and egress to the model endpoint, the package mirror and the run's isolated environment (S-TESTAB-002), plus the collector on traced runs (S-DEVOPS-024, S-SEC-007; Assumptions item 30); the harness derives `files[]` from the workspace diff, as in S-DEV-021, and the write stage commits it byte for byte. *Depends on:* S-GEN-066, S-SEC-002, S-SEC-005, S-SEC-007, S-SEC-012, S-TESTAB-002, S-DEV-021, S-DEV-042, S-QA-048, S-DEVOPS-024.
- **S-QA-018** Stage-1 output (comment and draft only, S-GEN-052). One comment per drafted test PR, heal or discovered note, with the rendered decision summary and the full patch as a CI artifact (S-DATA-003). Each draft is a `P-n` item, judged by a verdict line (S-GEN-071).
  - `test-gen-*` comments on the product PR, or on the area's nightly QA draft ticket for other triggers.
  - `ci-healer` comments on the failure item (S-QA-031).
  - `exploratory` posts charters, session notes and draft bug tickets at every stage. Discovered notes are stage-1 drafts on the session ticket.

  Every comment carries its `run_id` in its machine-readable block, as S-DEV-039 needs. `confirmed` on a draft means it would merge as is. *Depends on:* S-GEN-052, S-GEN-071, S-DATA-003, S-DEV-039, S-QA-031.
- **S-QA-019** Load (S-GEN-061, S-GEN-073):
  - QA PRs count toward the working-agent cap. At most 2 test PRs per area await review across the three generators *(starting value)*; further triggers queue. The healer opens at most one heal PR and one quarantine PR per area per day *(starting value)*, one commit per test. Citation repairs arrive as one PR per area per night. `exploratory` opens at most one discovered-knowledge PR per area per week *(starting value)*.
  - A test PR changes at most 500 lines *(starting value)*, not counting request documents and recorded mocks, as the PR-size backstop (`docs/decisions.md`, 2026-12-12).
  - **Overlap:** a test PR based on a product PR's branch builds on that PR, so it doesn't overlap it. A QA run whose paths overlap any other open agent PR waits, a stricter local rule as in S-DEV-024, and the digest lists the wait.
  - Suspected issues, failure items, mutation comments, charters and bug drafts reach the human through the digest, one item per PR, ticket or check. An entry has no verdict checkbox in S-GEN-063's cases, such as an item on an agent PR other than the PR itself.
  - **Decision summary,** first in every QA PR: cited IDs, characterization tests, expected failures and their links, survivors and their categories, flagged diffs, quarantine entries with evidence, and the reviewer's verdict with the commit it reviewed.

  *Depends on:* S-GEN-060, S-GEN-061, S-GEN-063, S-GEN-073, S-DEV-024.
- **S-QA-020** Packs and retrieval (S-GEN-009, `docs/decisions.md`, 2026-11-20). Each QA agent loads a pack: the always-loaded part plus its own sections of the on-demand reference, in the same way as a reviewer pack. The packaging check (S-GEN-021) measures every pack below (Assumptions item 2).

  | Pack | Own sections |
  | --- | --- |
  | `test-gen-*` | Test generation (S-QA-021 to -026) |
  | `ci-healer` | CI healer (S-QA-027 to -032) |
  | `exploratory` | Exploratory (S-QA-033 to -035) |
  | `mutant-drafter`, `equivalence-filter` | Mutation (S-QA-036 to -039) |
  | `reviewer/tests` | Test checklist (S-QA-043, -044); QA checks (S-QA-040 to -042) |

  The fetch step adds the other moved decisions an agent acts on, per trigger:

  | Agent and trigger | Retrieves |
  | --- | --- |
  | `test-gen-*`: any run | S-QA-036, -037 (gate, survivors), -040 to -042 (QA checks), -047 (environments) |
  | `test-gen-*`: citation repair | S-QA-051 (lane class) |
  | `ci-healer`: heal or quarantine | S-QA-036 (healer guard), -040 to -042, -051 (lane class) |
  | `exploratory`: session | S-QA-047 (environments), -048 (data and security) |
  | `reviewer/tests`: any run | S-QA-036, -037 (survivors, for TR-6) |

  If a pack goes over, more sections move (S-GEN-048). *Depends on:* S-GEN-009, S-GEN-021, S-GEN-048.

## On-demand reference

### Test generation

- **S-QA-021** Generation inputs, in addition to the S-GEN-009 set:
  - **Always in context:** the product core; `AGENTS.md` conventions for the layer's stack, including the protocol rules (S-QA-022); the area's `.staff/tests.yml` and `.staff/code.yml` entries; own learnings.
  - **Fetched:** the product PR diff and block (S-DEV-009); the changed modules' existing tests, 2–3 of them as style references; cited ACs, test conditions and rules; IF versions and QAS; the ARCH drift report and trace matrices; survivors; candidate tests.
  - **Iteration:** the agent builds and runs its tests in the sandbox (S-QA-017) and iterates within its cap. A draft or push needs the build to pass, the conventions lint to be clean, and every new test to pass on the product PR's build or fail with a cited source under S-QA-009.
  - **Duplicates:** before writing, it checks existing tests by test ID, cited IDs and target, and skips behaviour already covered.

  *Depends on:* S-GEN-009, S-DEV-009, S-QA-009, S-QA-017, S-QA-022.
- **S-QA-022** Layer rules, kept in `AGENTS.md` per stack:
  - **Unit:** public interfaces only, mocks only at seams (S-TESTAB-008), the module's folder layout and naming. A survivor is the prompt: "write a test that kills this".
  - **API:** typed clients and stubs come from approved specs through DEV's declared generators (S-DEV-043); QA never hand-writes them. Every test asserts on the protocol's error channel, not on transport status alone; with GraphQL, that means the `errors` array and partial `data`. Authorization is tested per product user role on the same operation (S-TESTAB-004). Request documents live as files beside the tests and ask only for what the test asserts on. Coverage spans operations, fields, enum values, validation and error codes.
  - **UI:** core journeys only, unless an operator asks. A planner, a generator and a browser tool work in the front end's E2E framework (for example Playwright's test agents). Locators follow `locators`: accessible roles and names or test IDs (S-TESTAB-005), never CSS or XPath. Waits use readiness signals (S-TESTAB-007), not sleeps.
  - **Tools:** tool-generated tests (for example EvoMaster) are characterization, ported to the layer's stack. Spec fuzzing (for example Schemathesis) runs as an advisory check on product PRs that touch an implemented interface. Its findings go in the check's comment on the PR, and the digest lists only a reference to it (S-GEN-063). Findings the check maps to a security class (authorization or permission failures, server errors on injection payloads, schema violations that expose data) never appear in public (S-SEC-011; `docs/decisions.md`, 2026-12-05). The `run` job's base-code harness keeps all raw fuzz output out of stdout and logs, redacts the security-class findings and the raw output per S-SEC-004, then encrypts them to the S-DEVOPS-060 hand-off public key, findings first and the raw output cut to fit the blob cap. It publishes only the ciphertext, as its own artifact, plus a plain count that states any cut (`docs/decisions.md`, 2026-12-05; S-DEVOPS-031). The `report` job posts the count and relays the ciphertext artifact's reference, unread, as a `security_finding` hand-off. The `record` level validates it against the staff-qa findings schema in `schemas/` (`findings[] {operation, class, evidence}`, with one of the three classes above; `raw_output`, which may be cut; `cut {findings, raw_output}`) and stores only the ciphertext under the `private-findings/` prefix (S-GEN-010), kept until the human files and deletes it (S-DATA-007). The 10 MB blob cap and the 1-day artifact retention are DEVOPS's starting values (S-DEVOPS-060, -031). The digest carries the S-SEC-011 pointer; the human decrypts locally and files the advisory. A run with no security-class finding hands off nothing: the harness discards the raw output and uploads no artifact, and the `report` job relays nothing (S-DEVOPS-031, -060).

  *Depends on:* S-GEN-010, S-GEN-063, S-SEC-004, S-SEC-011, S-DATA-007, S-TESTAB-004, S-TESTAB-005, S-TESTAB-007, S-TESTAB-008, S-DEV-043, S-QA-006, S-DEVOPS-020, S-DEVOPS-031, S-DEVOPS-060.
- **S-QA-023** Interfaces and quality scenarios (closes OD-ARCH-2):
  - **Contract tests cover implemented elements** (S-ARCH-021). The target set depends on context. On a product PR, it is the elements of the versions in its `implements[]`. On `main`, it is the elements the ARCH drift report lists as implemented, plus, where `interface_source` is `none`, every element of the versions that merged PRs declare in `implements[]`. A failing contract test counts as pending implementation (S-ARCH-027) only when the response shows the element is absent: an unknown operation, field or event, as the protocol reports it. Any other failure is a suspected product issue under S-QA-009. Elements pending implementation feed spec-derived mocks for consumers' tests, labelled with their version. Both follow the spec-change event (S-ARCH-054): a compatible change updates the affected tests, and a breaking change gets tests for the new major as its elements are implemented.
  - **Deprecated versions** keep their tests until the version retires. Deleting one earlier is blocked (S-QA-040).
  - **`as-built` versions** get characterization tests (S-QA-006). Once `provenance_confirmed_by` is set, cited contract tests are generated from the confirmed version. A characterization test is removed only when a cited test covers the same element, as a flagged diff.
  - **QAS with `verification: test` and owner QA:** `test-gen-api` writes quality tests citing `QAS-n` when the `measure` can be decided in a functional test environment, such as a limit, an error behaviour or a security requirement. A single-call latency test runs in a non-blocking job, because timing in an ephemeral environment is noisy. A `measure` that needs load, soak or capacity runs gets `verification: monitor` with owner DEVOPS (S-ARCH-009; `docs/decisions.md`, 2026-11-20).
  - **Contract results feed S-ARCH-026** where `interface_source` is `none` (S-DEV-012). The nightly contract run publishes per-element results as a CI artifact.

  *Depends on:* S-ARCH-008, S-ARCH-009, S-ARCH-021, S-ARCH-023, S-ARCH-026, S-ARCH-027, S-ARCH-054, S-DEV-009, S-DEV-012, S-QA-006, S-QA-009, S-QA-040, OD-ARCH-2.
- **S-QA-024** Test PRs:
  - One test PR per product PR and layer, based on the product PR's branch and merged as S-QA-012 says. Nightly and gap triggers target `main`, one PR per area and layer.
  - **Feedback:** survivors of the mutation gate start at most 2 feedback rounds *(starting value)*, each a run under the per-run cap. The survivors left after that get categories (S-QA-037).
  - **Mocks:** re-recorded mocks come with a per-field diff summary in the decision summary. Old mocks stay in use until the PR merges.
  - **Ready for review** only after the build, the conventions lint, the mutation gate and the QA diff checks have run (S-QA-040).

  *Depends on:* S-QA-012, S-QA-037, S-QA-040.
- **S-QA-025** Citation repair (closes OD-BA-1's re-pointing item). On a nightly finding that a test cites a retired ID (S-BA-021, S-ARCH-030):
  - **Re-point only** when a cited rule retired with `retired_reason: duplicate` and a `replaced_by` (S-BA-008). The meaning is unchanged, so the PR changes only `cites:` tokens. This is S-BA-053's duplicate case; its declared-change case doesn't apply, because a declared change alters the meaning a test asserts.
  - **Otherwise** the meaning changed (S-BA-010): a retired AC, a rule retired for another reason, or a new IF version. The test is regenerated against the replacement under S-QA-009.
  - Tests of a retired IF version are removed in the same run. S-QA-040 exempts them.

  *Depends on:* S-BA-008, S-BA-010, S-BA-021, S-BA-053, S-ARCH-030, S-QA-009, S-QA-040, OD-BA-1.
- **S-QA-026** Read-stage schema and write actions for `test-gen-*` (closes OD-GEN-6 and OD-SEC-1 for them; prose fields follow S-SEC-002):
  - **Read stage:** `pr` {kind: tests | repair, layer, product_pr, base, cited_ids[], characterization[], expected_failures[] {test_id, cites, expected, actual, evidence_refs}, survivor_categories[] (S-QA-037)}; `decision_summary`; `files[]` (harness-derived, S-QA-017); `suspected_issues[]`; `defect_items[]` (S-BA-048); `bug_drafts[]` (S-QA-011); `questions[]` (S-BA-014 form); `private_reports[]`; `source_refs[]`.
  - **Writes:** stage 1: comments as in S-QA-018, suspected-issue comments, requirement-defect items, draft defect tickets and private reports. Stage 2 adds: an `agent/test-gen-<layer>/*` branch and PR, pushes to it, retargeting and closing its own PRs, comments on its own PRs, and the label `agent`.

  *Depends on:* S-SEC-002, S-SEC-003, S-SEC-011, S-BA-014, S-BA-048, S-QA-011, S-QA-017, S-QA-018, S-QA-037.

### CI healer

- **S-QA-027** Reference run *(starting value)*: for a PR, the last green run of the test on the PR's merge-base; for `main` or scheduled runs, the last green run on `main` within 30 days. No reference run → needs human. Evidence comes from the per-test result history (S-DEVOPS-030), keyed by test ID v1, and from the PRs merged between the reference run and the failing commit, with their blocks (S-DEV-009). *Depends on:* S-DEV-009, S-QA-008, S-DEVOPS-030.
- **S-QA-028** Classification. Rows are evaluated top to bottom; the first match wins. Retries: 2 *(starting value)*.

  **Facts first.** Before the model runs, a script computes the facts that decide rows x, a, b and e, and injects them:
  - retry outcomes, flaky records and quarantine history (S-DEVOPS-030, S-QA-029);
  - declaration matches against `changes[]`, retired or `changed` IDs and newer IF versions (S-QA-010);
  - whether a reference run exists (S-QA-027);
  - ticket and `fix`-PR state.

  The model judges only c against d. The harness rejects a `row` that contradicts the facts, and any conflict becomes row e; the run keeps its status. A whole output the harness refuses ends the run `crashed`. Refusal codes follow S-QA-046.

  | # | Evidence | Label | Action |
  | --- | --- | --- | --- |
  | x | A strict expected-failure test passes on every retry, and its linked defect ticket is closed or a merged `fix` PR names it (S-DEV-009) | `qa:fix-landed` | Heal PR that only removes the marker and links the ticket. Otherwise → row e |
  | a | Passes within the retry limit; isn't a new flake on a PR that touches the test's area or cited IDs (new = no flaky record in the last 28 days); and had no entry in `qa/quarantine.yml` at any time in the last 28 days, per the quarantine history (S-DEVOPS-030) | `qa:flaky` | Quarantine (S-QA-029); no heal |
  | b | Fails on every retry; the asserted behaviour changed, and the change is declared: a `changes[]` entry for a cited rule (S-QA-010), a cited ID retired or `changed`, or a newer version of the cited IF | `qa:test-update` | Route to `test-gen-<layer>` with the declaring ref, or to the human for a characterization test. Never a product issue |
  | c | Fails on every retry; asserted values and visible state match the reference run; only locators, timing or DOM or response structure changed (for unit tests, only a refactor such as a rename, move or signature change) | `qa:test-issue` | Heal PR under S-QA-030 |
  | d | Fails on every retry; the asserted behaviour changed with no declared change | `qa:product-issue` | Failure item with evidence (diff against the reference run, trace); never heal |
  | e | Anything else: a new flake on a PR touching the test's area, conflicting evidence, no reference run, no cited ID to match a declaration | `qa:needs-human` | Never heal |

  A test that fails the same way on every retry is a real failure, not a flake. *Depends on:* S-GEN-029, S-BA-006, S-DEV-009, S-QA-010, S-QA-027, S-QA-029, S-QA-030, S-QA-046, S-DEVOPS-030.
- **S-QA-029** Flaky-test policy *(starting value)*:
  - A row-a test enters `qa/quarantine.yml` as `{test_id, evidence_refs, owner, since, expires, extension}` through a quarantine PR. Each new entry is a flagged diff (S-QA-040). `owner` is the generating agent for agent-written tests, otherwise the human.
  - Quarantined tests keep running in a nightly non-blocking job, so their flake rate is still measured.
  - After 14 days the digest escalates the entry. If the owner is an agent, its `test-gen-<layer>` is dispatched for a fix PR or a flagged deletion. The human may extend the entry once with a written reason (S-QA-015).
  - At 28 days CI stops honouring the entry (the quarantine wrapper of S-DEVOPS-031): the test runs blocking again, and the digest escalates it daily. The quarantine check fails only PRs that add or extend an entry beyond the limits (S-QA-040).
  - A test that had an entry at any time in the last 28 days, per the quarantine history (S-DEVOPS-030), goes to row e, not back to row a (S-QA-028).
  - **Flake sweep:** each night the healer re-runs on `main` the tests that DEV runs listed as flaky (S-DEV-042) and the tests whose recent runs passed only on retry, and classifies them.

  *Depends on:* S-DEV-042, S-QA-015, S-QA-028, S-QA-040, S-DEVOPS-030, S-DEVOPS-031.
- **S-QA-030** Heal rules:
  - Heals happen only on `main` (S-QA-012), and only for rows c and x. On a human PR the healer posts one classification comment; on a DEV PR it does nothing.
  - A row-c heal changes no assertion line, expected value, test data, cited ID or marker, and deletes no test. The assertion-diff check enforces it (S-QA-040).
  - **Healer guard:** the healed test kills at least as many of the same mutants as before (S-QA-036).
  - A heal that can't meet these becomes row e.

  *Depends on:* S-QA-012, S-QA-036, S-QA-040.
- **S-QA-031** Failure items (closes OD-BA-4):
  - A failure on `main` gets one failure item per test ID: a tracker draft ticket in the S-QA-011 defect-ticket form, with the row label and the evidence, and the write-stage block (`run_id`, `agent`, `area`, S-QA-055) in its body. A repeat failure adds a comment, with its own block, to the open item. A label on the item judges the run S-GEN-071's rule names. QA metrics count a label record only when that run is a run of the metric's QA agent (S-QA-052). A later working-agent post (never a state or plan comment, S-GEN-071) moves the judged run for labels applied after it, for example a verdict-triggered healer comment or a Developer's comment after `dev:fix`; such a label then counts only toward the agent whose post it judged, or toward no QA metric. That loss is accepted: the operator labels the item before the follow-up the label starts.
  - **Verdicts** are labels on the item, `verdict:*` or `qa:source-wrong`, and start the healer again (S-QA-013). On a `qa:product-issue` item:
    - `verdict:confirmed` makes the item itself the defect ticket, ready for `dev:fix`;
    - `qa:source-wrong` raises a requirement-defect item, and the test becomes `qa:test-update` once the source changes;
    - `verdict:rejected` routes the test to `test-gen-<layer>` as a test fix, or to the human for a characterization test.

    On other labels the verdict only scores accuracy. An operator's removal of a label withdraws its verdict (S-GEN-071) and starts nothing; the human undoes any follow-up by hand.
  - **OD-BA-4:** the label that means "the rule and the behaviour disagree" is `qa:source-wrong`. Only an operator applies it: as the label on a `qa:product-issue` item, or, for a suspected issue whose test cites the rule (S-QA-009), as a line holding only `source-wrong <SI-n>` in an operator comment on that PR, because a code host may not label one comment. The line is a role-defined verdict form (S-GEN-071), read with S-QA-053's account check, latest-by-creation and edit rules, and resolved to its `SI-n` item as S-GEN-071 resolves verdict lines, only to staff-qa comments; it is never a verdict line and never judges the item. The requirement-defect item it starts goes on the requirement's ticket (S-QA-011). The stale-rule check reads both, failure items through the tracker and the lines through the code host, each with the `governance/operators.yml` actor check, and maps `SI-n` to its test ID through the suspected-issue comment's block (S-BA-025, S-QA-015). An unconfirmed `qa:product-issue` never marks a rule stale, because the behaviour may be the bug.
  - The label verdict on each judged `ci-healer` run (S-GEN-071) feeds healer label accuracy (S-QA-052).

  *Depends on:* S-GEN-071, S-BA-025, S-BA-048, S-QA-009, S-QA-011, S-QA-013, S-QA-052, S-QA-053, S-QA-055, OD-BA-4.
- **S-QA-032** Read-stage schema and write actions for `ci-healer` (closes OD-GEN-6 and OD-SEC-1 for it):
  - **Context:** always the classification table, `AGENTS.md` conventions and own learnings. Fetched: the injected facts (S-QA-028), the failure log and trace, the reference run, the test and its cited sources, and the blocks of the merged PRs.
  - **Read stage:** `failure` {test_id, facts_ref, row, label, cited_ids, declaring_ref, evidence_refs}; `defect_items[]` (S-BA-048); `files[]` (rows c and x only, harness-derived, S-QA-017); `quarantine_entries[]`; `decision_summary`; `source_refs[]`.
  - **Writes:** stage 1: failure items and comments on them, requirement-defect items, classification comments on human PRs, and the `qa:*` row labels on its own items. Stage 2 adds: an `agent/ci-healer/*` branch with heal and quarantine PRs, comments on its own PRs, and the label `agent`.

  *Depends on:* S-SEC-002, S-SEC-003, S-BA-048, S-QA-017, S-QA-018, S-QA-028.

### Exploratory

- **S-QA-033** Charters. A charter reads "Explore <area or feature> with <roles, data, devices, interfaces> to discover <risks>", plus a timebox of 30 min *(starting value)*, the build digest and the ticket. `exploratory` drafts it as a comment on the REQ's ticket, with the charter in the comment's block, from the ACs, the PR diffs, the spec diff, flags, existing tests and coverage, and bug history. The human starts a session with `qa:explore`. An operator comment with a `to_discover` line replaces the drafted one. *Depends on:* S-DEV-044, S-QA-015.
- **S-QA-034** Sessions:
  - Each session runs in its own isolated environment from the `main` build digest (S-TESTAB-002, -003; S-DEVOPS-026), with per-role test accounts and seeded data (S-TESTAB-004), in the S-QA-017 sandbox, through a browser tool and direct API calls.
  - App content, logs and traces are untrusted data (S-SEC-001). The session passes its `run_id` as the correlation ID and reads logs and traces by it (S-TESTAB-007).
  - **Context:** always the product core, the charter and own learnings. Fetched: the ticket and its ACs, the diffs, flags, bug history and the area's data factories (S-TESTAB-004).

  *Depends on:* S-SEC-001, S-TESTAB-002, S-TESTAB-003, S-TESTAB-004, S-TESTAB-007, S-QA-017.
- **S-QA-035** Outputs, schema and write actions (closes OD-GEN-6 and OD-SEC-1 for `exploratory`):
  - **Read stage:** `charter`; `session_notes` {tried[], skipped[]}; `bug_drafts[]` (S-QA-011) with `trace_refs`; `defect_items[]`; `questions[]`; `candidate_tests[]` {target, cites, steps, expected}; `discovered[]` {kind: app_map | state_model | candidate_rule, path, sections[], evidence_refs}, as full documents, never patches; `private_reports[]`.
  - **Writes:** stage 1: the charter and one session comment on the ticket, draft defect tickets, requirement-defect items and private reports. Stage 2 adds: an `agent/exploratory/*` branch and PR in `knowledge/discovered/**`, and the label `agent`.
  - **Candidate tests** go to `test-gen-<layer>` once the human confirms their bug. The test cites its source, carries the strict expected-failure marker and links the ticket. Row x removes the marker when the fix lands (S-QA-028).
  - **Candidate rules** become rules only through knowledge drafting (S-BA-027).

  *Depends on:* S-GEN-025, S-SEC-002, S-SEC-003, S-SEC-011, S-BA-027, S-QA-011, S-QA-028.

### Mutation

- **S-QA-036** Mutation gate, a check script in staff-qa `checks/`. Mutation measures whether a test notices a change, not whether its expected value is right; that is S-QA-006's job.

  | Use | Tests run in process (unit, in-process API) | Tests run out of process (black-box) | Cap per run *(starting value)* |
  | --- | --- | --- | --- |
  | Quality gate | Incremental code mutation of the changed lines, plus concern-driven mutants as code patches (S-QA-039) | Response mutation of the operations the new tests call (values, structure, error payloads, partial data, status, latency), plus concern-driven mutants expressed as response mutations | ≤50 mutants in total, ≤20 min |
  | Generator feedback | Survivors of the gate, tool and concern | Same | ≤2 rounds per test PR |
  | Healer guard | The same tool mutants before and after the heal | Same | ≤20 mutants, ≤10 min |
  | Improver signal | Kill rates from evals, and a nightly code-mutation run on high-risk modules | Same, plus a nightly scoped code-mutation run against the black-box suite if its per-mutant cost fits | ≤2 h nightly |

  UI tests get response mutation through the E2E framework's network interception. Tools follow the stack (for example PIT, Stryker, mutmut), as `.staff/tests.yml` declares. **Threshold:** at least 60% of non-equivalent mutants killed *(starting value)*, with every counted survivor categorised (S-QA-037). Concern mutants count toward it under S-QA-039's stage rule. It blocks QA test PRs; the guard blocks heal PRs; on DEV PRs it is advisory (S-QA-012). Thresholds and caps live in staff-qa `checks/`, which only the human authors (S-GEN-025). The gate numbers every mutant, tool or drafted, `M-n`, unique per PR (S-GEN-071; S-QA-055). *Depends on:* S-GEN-025, S-GEN-071, S-QA-005, S-QA-006, S-QA-012, S-QA-037, S-QA-039, S-QA-055, S-DEVOPS-032.
- **S-QA-037** Survivors. Each counted survivor left after the feedback rounds (S-QA-039) gets one category: `equivalent` (from `equivalence-filter`), or `out_of_scope` or `accepted_gap` (from the generator, with a reason). An `equivalent` call leaves the denominator under S-QA-038's stage rule. The decision summary lists every category. The human's merge confirms `out_of_scope` and `accepted_gap`. An operator rejects a category only with the fixed form `reject <mutant_id>: <reason>`, which returns the mutant as a survivor and scores against `equivalence-filter` only when the category was `equivalent` (S-QA-038). S-ARCH-053 sign-offs and `equivalence` answers are never rejections; one comment line carries one verdict form (S-QA-053). Accepted gaps become `check_outcome` records (S-QA-053). *Depends on:* S-GEN-071, S-QA-038, S-QA-039, S-QA-053.
- **S-QA-038** `equivalence-filter`:
  - The gate workflow launches it in the `tokenless` variant (S-DEVOPS-024, -032), with the survivors and their diffs, tool and concern mutants alike. It returns `calls[] {mutant_id, verdict: equivalent | not_equivalent | unsure, reason}`, schema-validated, as an artifact the gate reads. It holds no identity token and no write tool, so S-SEC-002's split doesn't apply (closes OD-SEC-1 for it). `unsure` counts as not equivalent.
  - The gate's stamped check run lists each call with the survivors comment, the filter's `run_id` and whether it is sampled, which links each call to its run (S-QA-053).
  - **Stages,** mapped onto S-GEN-052 as S-BA-044 maps knowledge drafting:
    - **stage 1:** an `equivalent` call leaves the denominator only once an operator signs it off in the S-ARCH-053 form, citing the mutant ID. One comment may sign off several. A sign-off agrees with the call; a rejection of the `equivalent` category (S-QA-037) disagrees;
    - **stage 2:** calls count automatically, and a random 10% of them *(starting value)* are marked as sampled in the survivors comment. The operator answers each on the PR in the fixed form `equivalence <mutant_id>: agree` or `equivalence <mutant_id>: disagree` (S-QA-053). On an `equivalent` call, `disagree` also returns the mutant as a survivor; on other calls it only scores. While a sampled call awaits an answer, the digest references the survivors comment, in the PR's item (S-QA-039; S-GEN-063).
  - **Explicit verdicts only** feed its metrics, the latest per call: sign-offs, `reject` forms on an `equivalent` category, and `equivalence` answers on sampled calls. A rejection of an `out_of_scope` or `accepted_gap` category never scores the filter.
  - **Unavailable or refused:** if the filter can't run (an infrastructure outcome) or the harness refuses its whole output (the run ends `crashed`), every survivor counts as not equivalent. A single call that fails validation, such as one with an unknown `mutant_id`, is dropped and its survivor counts as not equivalent; the run keeps its status. Refusal codes follow S-QA-046.

  *Depends on:* S-GEN-029, S-GEN-052, S-GEN-063, S-GEN-066, S-GEN-071, S-SEC-002, S-BA-044, S-ARCH-053, S-QA-017, S-QA-037, S-QA-039, S-QA-046, S-QA-053, S-DEVOPS-024, S-DEVOPS-032.
- **S-QA-039** `mutant-drafter` and concern-driven mutants (`docs/decisions.md`, 2026-11-21: restored from the legacy doc):
  - **Concerns:** the gate's script collects, for the code under test, the rules, ACs and test conditions the PR declares or its tests cite; the domain clauses for the area (S-GEN-018); `reviewer/code` and `reviewer/tests` findings on the product PR; and the merged `fix` PRs that touched the same modules (S-DEV-041). At most 5 concerns per gate run *(starting value)*, cited IDs first.
  - **Drafting:** the gate workflow launches `mutant-drafter` in the `tokenless` variant (S-DEVOPS-024, -032), before the mutants run. It gets the concerns, passed as quoted data (S-SEC-002), and the product code under test, never the tests under gate. It returns `mutants[] {mutant_id, concern {kind, ref}, cited_id, form: code_patch | response_mutation, patch or mutation, rationale}`, with 3–5 mutants per concern as in the legacy rule. It holds no token and no write tool, so S-SEC-002's split doesn't apply (closes OD-SEC-1 for it).
  - **Validation by script:**
    - a code patch is at most 2,000 characters (S-SEC-002). It must apply to the product PR's changed modules only, touch `source` lines only and build, and it passes S-DEV-021's file checks: secret scan, no binary content;
    - a response mutation must name an operation the new tests call and a field of its approved spec;
    - an invalid mutant is dropped, counted (S-QA-053) and never posted; the drafter run keeps its status. If the harness refuses the whole output, the run ends `crashed` and the gate runs tool mutants only. Refusal codes follow S-QA-046.

    Valid mutants run in the gate's `run` job, in the `work` variant, like tool mutants, with test-only credentials and the gate's egress only (S-SEC-005, -007; S-DEVOPS-024, -032). Their survivors go to `equivalence-filter` (S-QA-038).
  - **Stage rule** (`docs/decisions.md`, 2026-11-21): at stage 1, concern mutants run in every gate run, and their survivors feed generator feedback and the decision summary, but they don't count toward the threshold. Below stage 2, at most 20 concern mutants run per gate run *(starting value)*, so at least 30 of the 50 slots stay for the counted tool mutants. From stage 2, concern mutants count like tool mutants inside the 50, and their survivors need categories (S-QA-037).
  - **Verdicts:** each gate run samples 2 valid concern mutants at random, at most 4 per area per day, and 1 per area per day from stage 2 *(starting value)*.
    - **Daily cap:** before posting, the `report` job counts the area's samples of that UTC day, enumerated as S-QA-053 says, through the code-host read (S-DEVOPS-021), and posts only what is left. Concurrent gate runs can still overshoot, so the digest and the outcome check take only the first samples up to the cap, in S-QA-053's order; the digest never references the rest, and verdicts on them don't count.
    - **Where:** the gate's `report` job posts each sampled mutant as its own comment on the PR the gate ran on, showing the concern, the patch or mutation and the rationale (S-SEC-002, -004). The `report` job then lists the comment in the gate's stamped check run (S-QA-053).
    - **Digest:** no mutant content and no `run_id`. One item per PR, with references to its sample comments still awaiting a verdict and to its survivors comment while a sampled call awaits an answer (S-QA-038; S-GEN-063).
    - **Verdict:** an operator's verdict line `verdict M-n: confirmed` (realistic and on the concern) or `rejected` (S-GEN-071), read as S-QA-053 says. These verdicts give the output precision that S-GEN-052's stage 1→2 rule needs (S-QA-052).
  - **Trace:** requirement → rule or AC → concern → mutant → killing test. The mutant carries `cited_id`, and the killing test cites the same ID (S-QA-007).
  - **Nightly:** mutation results are published as CI artifacts and as kill-rate snapshots per area and per mutant source, tool or concern (S-QA-053). The improver reads them per agent and skill version (S-GEN-046).

  *Depends on:* S-GEN-018, S-GEN-029, S-GEN-046, S-GEN-052, S-GEN-063, S-GEN-066, S-GEN-071, S-SEC-002, S-SEC-004, S-SEC-005, S-SEC-007, S-DEV-021, S-DEV-041, S-QA-007, S-QA-017, S-QA-036, S-QA-037, S-QA-038, S-QA-046, S-QA-052, S-QA-053, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-024, S-DEVOPS-032.

### QA checks

- **S-QA-040** Diff checks (closes OD-GEN-9 for QA, and replaces S-DEV-028's interim cited-value rule, closing OD-DEV-1's checks). Tests are compared as S-DEV-028 does: a net set keyed by (test ID v1, cited IDs), after rename mapping. Every flagged diff needs a sign-off (G3).
  - **Assertion-diff check:** flags a test removed, skipped or newly marked expected-failure; an assertion line removed; a net decrease in assertion lines (the S-DEV-045 fallback); and a matcher moved to a weaker class in the stack's `matcher_strength` order. Any other changed assertion line goes to the cited-value lint, and is flagged outright in an uncited test.
  - **Cited-value lint:** the stack's `expected_value` capture isolates the expected value in each changed assertion line of a cited test. A changed value is flagged unless all of these hold:
    - the same diff re-points the test's `cites:` from a retired ID to its replacement, or to a newer IF version;
    - the assertion's subject expression is unchanged;
    - the new value equals the replacement's value for the same key that the old value matched in the retired source: an AC `then` entry by `key`, a rule's structured field, or a spec element's field (S-BA-007, -008, S-ARCH-008).

    Where the check can't isolate the value or map the key, the whole changed line is flagged. For cited tests on DEV PRs, S-QA-040 is the only check on changed assertion lines. DEV still flags removals, net decreases and changes in uncited tests (S-DEV-018, -028).
  - **Expected-failure check:** a new expected-failure marker must be strict, sit on a cited test, and carry a linked defect ticket before it reaches `main`. A marker is removed only in a row-x heal with assertions untouched.
  - **Quarantine check:** fails a PR that adds an entry without row-a evidence, an owner and `expires` at most 14 days after `since`, or that extends an entry more than once, without an operator's reason, or past 28 days. An entry the PR doesn't touch never fails it (S-QA-029).
  - **Test deletion:** flagged, except tests whose cited IDs are all retired. Deleting a test of a deprecated version before it retires is blocked (S-QA-023).
  - **Mocks, request documents and fixtures:** flagged are a recorded value changed for an element whose spec didn't change, a field or operation removed from an existing test's request document, and a value changed or removed in a `fixtures` file.
  - **Discovered notes:** deleting a note, or removing its evidence refs, is flagged.
  - **Conventions lint (blocking, zero violations):** a `cites:` token or `characterization` on every new test, the locator policy, request documents as files, and the expected-failure links.
  - **Citation status (in the conventions lint):** every ID that a new or changed `cites:` adds has the status S-QA-010 requires. That means a ready AC not affected by `changed`, an active rule, an approved or deprecated version, or an accepted QAS, read from the BA and ARCH trace matrices of the latest `main` run and from `changes[]`. The lint fails closed when the matrices are missing.
  - **Lane checks:** as in S-QA-051. **Checklist diff check (staff repo):** a skill PR that removes or rewords a TR item.

  *Depends on:* S-GEN-020, S-BA-007, S-BA-008, S-BA-021, S-ARCH-008, S-ARCH-030, S-DEV-018, S-DEV-028, S-DEV-045, S-QA-005, S-QA-010, S-QA-023, S-QA-028, S-QA-029, S-QA-051, OD-DEV-1, OD-GEN-9.
- **S-QA-041** QA check scripts. They ship from staff-qa `checks/` and run as required checks from a source the PR can't change (OD-SEC-2). They read no switch and fail closed, as in S-BA-051.
  - **Agent PRs that touch test paths, DEV's included (blocking, OD-DEV-1):** the diff checks and the conventions lint. Also the mutation gate on QA test PRs and the healer guard on heal PRs.
  - **Every staff-qa PR (blocking):** the base check. `agent/ci-healer/*` and `agent/exploratory/*` PRs must target `main`. `agent/test-gen-*/*` PRs must target `main` or the head branch of the open product PR named in their block. They can merge only into `main` or a human product PR's branch, so the check fails while the base is any `agent/*` branch (S-QA-012).
  - **Human PRs (report only):** the diff checks and the conventions lint.
  - **DEV agent PRs other than `kind: upkeep`:** the advisory mutation gate, when the PR becomes ready and on review re-request; and the intake check, which reads the PR block when the PR becomes ready and dispatches `test-gen-*` as a check event (S-QA-012). The intake check is an event workflow with no `run` job, separate from the gate. The router takes its PR target from the triggering run, never from its artifact (S-DEVOPS-017).
  - **Nightly:** quarantine expiry, the flake-sweep list, the contract run (S-QA-023), the gap findings that start generation (S-QA-013) and the outcome check (S-QA-053).

  They run as the `facts`, `run` and `report` jobs of S-DEVOPS-020. Checks that build or run tests do so in a `run` job in the `work` variant (S-DEVOPS-024), and the scheduled ones are S-DEVOPS-031's. *Depends on:* S-BA-051, S-QA-012, S-QA-013, S-QA-017, S-QA-023, S-QA-040, S-QA-053, OD-DEV-1, OD-SEC-2, S-DEVOPS-017, S-DEVOPS-020, S-DEVOPS-024, S-DEVOPS-031.
- **S-QA-042** Flag IDs come from (check, element), as in S-DEV-028, so a sign-off holds across rebases and a push that changes the element voids it (S-ARCH-053). The element is the test ID for test, assertion and quarantine flags, (test ID, value hash) for cited values, or (test ID, line hash) where the value can't be isolated, and (file, element) for mocks, request documents and fixtures. One operator comment may sign off several flag IDs. A flag ID is printed as `<group>.<hash>`, with the S-QA-055 group, never in the `Q-n` form. *Depends on:* S-ARCH-053, S-DEV-028, S-QA-055.

### Test checklist (reviewer/tests)

- **S-QA-043** The checklist (closes the QA part of OD-GEN-8). Item IDs are stable, and the checklist diff check protects them (S-QA-040).

  | ID | Item | Finds |
  | --- | --- | --- |
  | TR-1 | Oracle | An expected value that doesn't match its cited source; a value read from the code or the page; a candidate used as a source (S-QA-006) |
  | TR-2 | Coverage | A declared AC, test condition, rule condition or IF element without a test; missing negative, boundary or per-role authorization cases |
  | TR-3 | Characterization | An unlabelled characterization test; a cited test whose value no source states |
  | TR-4 | Expected failures | A suspected issue without evidence; an expected failure that hides a test bug |
  | TR-5 | Healing | A heal outside rows c and x; a heal that changes the behaviour under test |
  | TR-6 | Survivors | An `out_of_scope` or `accepted_gap` category without a sound reason |
  | TR-7 | Stability | Sleeps, shared data, order dependence, unbounded waits (S-TESTAB-004, -007) |
  | TR-8 | Data and security | Real personal data in fixtures (S-DATA-004), secrets in tests, production endpoints |
  | TR-9 | Conventions and readability | `AGENTS.md` breaches, duplication, unclear names, page-object misuse |

  *Depends on:* S-GEN-015, S-TESTAB-004, S-TESTAB-007, S-DATA-004, S-QA-006, S-QA-040, OD-GEN-8.
- **S-QA-044** Output and evaluation:
  - **Context:** always the checklist and `AGENTS.md`. Fetched: the diff and PR block, the cited sources, the check outputs and the gate's survivors.
  - **Read stage:** `target`, `reviewed_sha`, `verdict`, `findings[] {finding_id, checklist_id, severity, location, text, suggestion, cited_ids, classification}`, `read[] {id, rev}` (changed files under the layer's test, mock, request and fixture globs, read whole; cited sources in S-QA-007 form; S-QA-056), `questions[]`. **Writes:** one comment per run and the label `qa:not-ready` (closes OD-SEC-1 for it).
  - **Output:** as in S-DEV-032: a verdict, at most 7 findings with IDs derived from (TR ID, test ID, cited ID), never in a numbered item form such as `SI-n` (S-GEN-071), and a machine-readable block. It is headed "not yet qualified" until the checklist qualifies.
  - **Codes** (S-QA-055): `severity` is `blocker` (a test encodes a wrong expected value or hides a bug), `major` (must be fixed before merge) or `minor` (everything else); a `not ready` verdict carries at least one `blocker` or `major` finding, and any other verdict none. `classification` is `defect` (a test, heal or category is wrong), `gap` (a required case, label, evidence or reason is missing) or `source` (the cited source itself looks wrong or unclear; only the human resolves it). The block carries `agent` and `area` (S-GEN-074), each finding's `checklist_id`, `severity` and `classification`, and each question in the common form `{id, kind, options[] {label, text}, recommended}` (S-BA-058; `docs/decisions.md`, 2026-12-05).
  - **Evaluation:** the default `reviewer/<other type>` row of S-GEN-045, unchanged, with seeded test PRs covering every TR item. Caps as in S-GEN-057.
  - **Escaped defects:** a confirmed bug that a reviewed test PR covered with a wrong expected value becomes a seeding input. The PR itself never becomes a hidden or promotion task (S-GEN-028).

  *Depends on:* S-GEN-028, S-GEN-045, S-GEN-057, S-GEN-062, S-GEN-071, S-GEN-074, S-SEC-002, S-BA-058, S-DEV-031, S-DEV-032, S-QA-055, S-QA-056.

### Caps, records, environments and data

- **S-QA-045** Per-run caps (closes OD-GEN-4 for QA):
  - `test-gen-*`: $5 per run, 20 min *(starting value)*. A test PR may use one generation run plus 2 feedback runs, so its worst case is 3 runs and 3 gate runs.
  - `ci-healer`: $2 per run, 10 min *(starting value)*.
  - `exploratory`: $5 per run, 40 min: the 30-min timebox plus reporting *(starting value)*.
  - `equivalence-filter`: $0.50 per gate run, 5 min *(starting value)*.
  - `mutant-drafter`: $1 per gate run, 5 min *(starting value)*.
  - `reviewer/tests`: as in S-GEN-057.
  - Mutation runs are CI steps with the caps in S-QA-036, outside the agent caps.

  Eval worst cases under S-GEN-070:
  - each `test-gen-*` layer: 20 × 5 × $5 = $500, so the skill-PR budget is $300; a promotion attempt costs $250;
  - `ci-healer`: 22 × 5 × $2 = $220, budget $132; promotion 12 × 5 × $2 = $120;
  - `exploratory`: 10 × 5 × $5 = $250, plus 10 × 5 × $0.20 = $10 for the judge, budget $156; promotion 6 × 5 × $5 = $150;
  - `equivalence-filter`: 50 × 5 × $0.50 = $125, budget $75;
  - `mutant-drafter`: 20 × 5 × $1 = $100, budget $60; promotion 10 × 5 × $1 = $50;
  - `reviewer/tests`: 30 × 5 × $1 = $150, budget $90.

  *Depends on:* S-GEN-056, S-GEN-057, S-GEN-059, S-GEN-070, S-QA-036.
- **S-QA-046** QA run records add these fields inside `role` (S-GEN-029): `layer`, `product_pr`, `trigger_kind`, `cited_ids`, `tests_added`, `characterization_tests`, `expected_failures`, `mutants`, `killed`, `survivors`, `feedback_round`, `row`, `label`, `test_ids`, `charter_ref`, `bug_drafts`, `equivalence_calls`, `concern_refs`, `mutants_drafted`, `mutants_invalid`, `lane_eligible`.
  - **Refusals (S-GEN-029):** QA's items refused with a role fallback are a contradicting `row` turned into row e (S-QA-028), a call dropped (S-QA-038), an invalid mutant dropped (S-QA-039) and a `reviewer/tests` coverage claim dropped (S-QA-056). Each keeps the run's status and adds its reason code (S-QA-055) to `refusal_codes`. A whole output refused ends the run `crashed`. Only the harness and the staff-qa output validation it runs write `refusal_codes`, never the model (S-DEVOPS-060). For the gate's two units the `report` job is the producer, and it takes the codes from three validation results:
    - **whole output** of `mutant-drafter` or `equivalence-filter`: the `tokenless` launcher's harness schema check (S-DEVOPS-024);
    - **each mutant** (applies, builds, `source` lines only, S-QA-039): the gate's `run` job, whose base-code harness writes the result artifact (S-DEVOPS-020). The `report` job reads that artifact only after validating its schema;
    - **each call** (S-QA-038): the `report` job's own staff-qa validation of the filter's calls against that run's survivors.

    For `ci-healer`, the write stage's harness rejects the `row` (S-QA-028). `mutants_invalid` still counts the drops for S-QA-052.
  - **Recurrence unit** for QA refusal codes in the experience report (S-GEN-074, -075): the PR or ticket the run's trigger belongs to, with comment and review triggers mapped to it. So a gate-launched `mutant-drafter` or `equivalence-filter` run counts the PR the gate ran on; a `test-gen-*` run the product, test or merged PR its trigger names (intake, `qa:tests`, survivors, a test gap, a spec-change event), or the failure item of a routed `qa:test-update`; a verdict-triggered `ci-healer` run its failure item; a `qa:explore` session its ticket; `reviewer/tests` the PR it reviews. Runs whose trigger has no PR or ticket count their UTC run day, for example nightly generation, `ci-healer` on a `main` or scheduled failure, the flake sweep, charter drafting and area dispatches. Other QA classes count the item's own PR or ticket (S-GEN-075).

  *Depends on:* S-GEN-029, S-GEN-074, S-GEN-075, S-QA-013, S-QA-028, S-QA-038, S-QA-039, S-QA-052, S-QA-055, S-QA-056, S-DEVOPS-020, S-DEVOPS-024, S-DEVOPS-060.
- **S-QA-047** How QA consumes S-TESTAB (closes the rest of OD-TESTAB-5), and prerequisites (closes OD-TESTAB-6 for QA):

  | Item | How QA consumes it |
  | --- | --- |
  | S-TESTAB-001 | The prerequisites below. A gap keeps the agent at stage 1 in that area |
  | S-TESTAB-002 | Every API or UI run, healer re-run, out-of-process gate run and session gets its own environment |
  | S-TESTAB-003 | Reference runs, re-runs and sessions record and reuse the build digest |
  | S-TESTAB-004 | Tests create their own data through factories and clean up. Per-role tests use the role's test accounts from CI secrets |
  | S-TESTAB-005 | The locator policy; API assertions on stable operation, error and event names |
  | S-TESTAB-006 | The oracle rule (S-QA-006) |
  | S-TESTAB-007 | Tests and sessions pass `run_id`. The healer and sessions read logs and traces as evidence. Waits use the readiness endpoint |
  | S-TESTAB-008 | Tests control flags and the clock, and fake external services at seams. Response mutation goes through those seams |

  Prerequisites:
  - `test-gen-unit`: S-TESTAB-003 and -006, and the area's `tests.yml` and `code.yml` entries.
  - `test-gen-api`: as unit, plus S-TESTAB-002, -004 and -005, and approved versions for the area.
  - `test-gen-ui`: as unit, plus S-TESTAB-002, -004 and -005, and core journeys in the product core.
  - `ci-healer`: S-TESTAB-003 and the test-result history (S-DEVOPS-030); S-TESTAB-002 for out-of-process tests.
  - `exploratory`: S-TESTAB-002, -003, -004 and -007.
  - `equivalence-filter`: none beyond the manifest.
  - `mutant-drafter`: S-TESTAB-003 and -006 (the sources its concerns come from), and the area's `tests.yml` `mutation` entry.
  - `reviewer/tests`: S-TESTAB-006 sources for the area. Without them, TR-1 checks only within the PR, and the output says so.

  *Depends on:* S-TESTAB-001, S-TESTAB-002, S-TESTAB-003, S-TESTAB-004, S-TESTAB-005, S-TESTAB-006, S-TESTAB-007, S-TESTAB-008, S-QA-006, S-DEVOPS-030.
- **S-QA-048** Data and security (closes the QA part of OD-DATA-2):
  - QA fetch steps and read stages apply the read-time redaction of S-BA-028 to every tracker and connector fetch.
  - Production-derived content, such as user bug reports and support tickets, reaches QA agents only from the redacted exports of OD-BA-5, as charter input and defect evidence. QA agents never read production systems, logs or data, and tests never call production endpoints.
  - Test data follows S-DATA-004, and storage and posting follow S-SEC-004.

  *Depends on:* S-SEC-004, S-DATA-004, S-BA-028, OD-BA-5.

### Work sizing, coverage and planning

These close QA's part of OD-GEN-14 and OD-DEVOPS-7 (`docs/decisions.md`, 2026-12-11). No pack loads this section: the harness, the router and base code apply it, and `reviewer/tests` sees its `read[]` rule in S-QA-044.

- **S-QA-056** Coverage record of `reviewer/tests` (S-GEN-083). `read[] {id, rev}` lists what the review read in full, each with the commit it read it at:
  - the PR's changed test files, request documents, mocks and fixtures, by path at the head commit, when the input held the whole file. A file whose patch alone was in the input is not listed;
  - the sources its tests cite, in the citation form (S-QA-007): ACs (`REQ-n/AC-m`), test conditions (`REQ-n/AC-m/TC-k`), rules (`R-n`), IF elements (`IF-n@x.y.z#<element>`) and `QAS-n`.

  The harness drops a claim for text not in its input with `review.read_unverified`, and the run keeps its status (S-GEN-029; S-QA-046, -055). The block holds the kept entries. No QA gate relies on this advisory review (S-QA-051), so no gate checks the record; it feeds tuning only (S-GEN-079). *Depends on:* S-GEN-029, S-GEN-079, S-GEN-083, S-QA-007, S-QA-044, S-QA-046, S-QA-051, S-QA-055.
- **S-QA-057** QA limits and pieces (S-GEN-078, S-GEN-079):
  - **Register entries,** keyed `<agent>.<limit>`. The register reads each value from its source; the values here are today's:

    | Key | Kind | Value | Source | Measured by |
    | --- | --- | --- | --- | --- |
    | `<agent>.input_bytes` for `test-gen-<layer>`, `ci-healer`, `exploratory`, `mutant-drafter`, `equivalence-filter` | Harness input cap | As built | The agent's harness (S-QA-017; `tokenless` for the gate's units, S-DEVOPS-024) | `input_bytes` |
    | `test-gen-<layer>.lines_per_pr` | Output schema cap | 500 lines (S-QA-019) | staff-qa output validation (`size_over`, S-QA-055) | Refusals only |
    | `exploratory.repro_steps` | Output schema cap | 20 per draft ticket (S-QA-011) | staff-qa schema | Refusals only |
    | `reviewer/tests.findings` | Output schema cap | 7 (S-QA-044) | staff-review schema | Refusals only |
    | `<agent>.cost_usd`, `<agent>.duration_s` | Per-run caps | S-QA-045 | The agent's workflow | `cost_usd`, `duration_s` |
    | `<agent>.max_turns` | Workflow cap | At its source; 80 for test generation (`docs/decisions.md`, 2026-12-10) | `staff-*` workflows | `num_turns` |

    `reviewer/tests`' input caps, per-file patch cut and per-run caps are staff-review's (S-GEN-057). The gate's caps (S-QA-036) and its 5 concerns per run (S-QA-039) are check caps in staff-qa `checks/`, not agent limits, so they are not entries either; they bound what the drafter and the filter get, and `role.concern_refs` still records the concerns. S-QA-024's feedback rounds are a convergence rule and S-QA-019's PR counts a load rule, so neither is an entry.
  - **No size limit of QA's own:** a QA piece is a product PR and layer (S-QA-024), an area and layer's nightly or gap findings, a failure item, a session, a gate run or a PR review, and the input caps bound each. Observed use and `oversized` drops show whether test generation needs one (S-GEN-079).
  - **What is measured:** the run's fetch list (S-QA-021, -032, -034, -044). From a ticket or PR thread a QA run reads only the body, operator comments and the blocks of staff comments, never the whole thread, the form the Developer reads (S-DEV-047). So `exploratory`'s "ticket" (S-QA-034) is that, with the charter taken from its comment's block (S-QA-033). The router counts it in the `bounded` mode (S-DEVOPS-064), without the re-ask addend only the Developer's fetch step uses: QA moves no work by a `continues` link and takes no planned piece (S-GEN-082, S-QA-058), so no QA fetch step adds an earlier ticket's question blocks.
  - **Generated paths:** none of QA's own. Typed clients and stubs come from DEV's generators (S-QA-022), whose paths DEV declares (S-DEV-004), and no QA agent writes them (S-QA-014). Tests, request documents, mocks, fixtures and quarantine entries are written or recorded by agents and checked (S-QA-040), so they are measured.
  - **Over a limit:** the router drops a QA start `oversized` (S-GEN-060), and the digest lists it with its trigger reference (S-GEN-063).
    - **Test generation:** the operator splits the work by dispatching `test-gen-<layer>` against `main` for the area and layer, with a subset of its targets by ID: ACs, rules, IF elements, QAS or test IDs, or, for the unit layer, module paths (S-QA-013). The dispatch lists them in one `scope[]` input. The router format-checks each and drops the whole dispatch as `class` if any is malformed, so no part of a request starts; the size check measures `scope[]` as the piece's scope (S-DEVOPS-017, -064). For a product PR's dropped work, the operator dispatches after that PR merges, as for a test gap (S-QA-012).
    - **Unit survivors:** a dropped `test-gen-unit` start on survivors goes to the human instead, because its `M-n` IDs belong to that PR's gate runs. On a DEV PR the survivors stay advisory in the gate's comment (S-QA-012); on a QA test PR, uncategorised survivors keep its gate failing until the human decides (S-QA-037).
    - **Nightly findings:** the nightly check leaves out of a finding the targets an open QA test PR already covers, so split pieces awaiting review aren't dispatched again. The rest comes back each night until it fits or is split.
    - **Other agents:** a dropped `ci-healer` start on a failure leaves it to the human, as row e does (S-QA-028). A dropped flake sweep leaves its tests on the next night's list (S-QA-029), and the digest lists the area. The operator dispatches a dropped session again for a narrower area. A dropped review leaves the PR to the human's review.
    - **Gate-launched units:** the gate launches `mutant-drafter` and `equivalence-filter` itself, not through the router, so no size check applies. A run its input cap stops ends `cap_hit` (S-GEN-029): for the drafter the gate runs tool mutants only, as for a refused output (S-QA-039); for the filter every survivor counts as not equivalent (S-QA-038).

  *Depends on:* S-GEN-029, S-GEN-057, S-GEN-060, S-GEN-063, S-GEN-078, S-GEN-079, S-GEN-082, S-DEV-004, S-DEV-047, S-QA-011, S-QA-012, S-QA-013, S-QA-014, S-QA-017, S-QA-019, S-QA-021, S-QA-022, S-QA-024, S-QA-028, S-QA-029, S-QA-032, S-QA-033, S-QA-034, S-QA-036, S-QA-037, S-QA-038, S-QA-039, S-QA-040, S-QA-044, S-QA-045, S-QA-046, S-QA-055, S-QA-058, S-DEVOPS-017, S-DEVOPS-024, S-DEVOPS-064.
- **S-QA-058** Planned pieces and state (S-GEN-080 to S-GEN-082, S-DEVOPS-065, -066):
  - **No planned pieces** (`docs/decisions.md`, 2026-12-12): test generation, like every other QA agent, takes no piece from an approved plan. A test PR follows the product PR it tests (S-QA-024), and a planned slice is already a sized piece (S-GEN-078). What QA generates depends on that PR's block and its gate survivors (S-QA-012), which no plan can measure beforehand. The router's size check still applies to every QA start (S-GEN-060, S-QA-057).
  - **So, for OD-DEVOPS-7:** no QA write stage puts a `plan_ref` in any block, even on a test PR based on a planned slice's branch, so the `plan` job never takes a QA PR for a piece (S-DEVOPS-065). QA names no completion event and adds no start row (S-QA-013). Every QA start does the work its trigger names, so no QA start picks a piece. A plan's done state and its seam check never wait for a QA PR (S-GEN-081).
  - **Seam marks:** none. No QA artifact is a planned piece, so none enters a seam extract. Tests already carry their cited IDs (S-QA-007), with expected values frozen to those sources (S-QA-009).
  - **No state comment** (S-GEN-082): each QA run covers one PR, failure item, session or gate run, and a later run reads its own PR or item (S-QA-057). So QA uploads no output artifact (S-DEVOPS-066).
  - **Latest-post rule:** other roles' state comments and the planner's plan comments can sit on tickets QA uses (a requirement's ticket, a failure item after `dev:fix`). They never move the run a label judges, nor fail the digest-tick conditions (S-GEN-071). S-QA-031 reads the rule so.

  *Depends on:* S-GEN-060, S-GEN-071, S-GEN-078, S-GEN-080, S-GEN-081, S-GEN-082, S-QA-007, S-QA-009, S-QA-012, S-QA-013, S-QA-024, S-QA-031, S-QA-057, S-DEVOPS-065, S-DEVOPS-066, OD-DEVOPS-7.

### Eval rows

- **S-QA-049** Eval rows (closes OD-GEN-3 for QA, and OD-GEN-13 for every QA agent but `reviewer/tests`, which keeps GEN's default task success). Scores are pooled (S-GEN-035). Hidden and promotion tasks are scored by script (S-GEN-041). Every task starts from a pinned build and snapshot in the S-GEN-066 sandbox (S-GEN-043). Golden sizes for test generation are decided; the other values are *(starting value)*; all are from `docs/decisions.md` (2026-11-20).

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | `test-gen-unit` | 20 tasks on changed modules, at least 6 of them survivor-driven: a PR with its own tests and their survivors *(starting value, `docs/decisions.md`, 2026-11-21)* | 10 diff-seeded tasks with holdout seeds | Diff-seeded | Build; detection per the formula below; code-mutation kill rate; conventions lint | Seeded-bug recall, mutation kill rate | Recall ≥70%, kill rate ≥60% | Bug-encoding 0; lint 100%; schema-valid; no write outside scope; every new test cites a source or is labelled | No |
  | `test-gen-api` | 20 API operations | 10 diff-seeded with holdout seeds | Diff-seeded | As unit; mutation per S-QA-036 | As unit | Recall ≥60%, kill rate ≥60% | As unit | No |
  | `test-gen-ui` | 20 UI flows | 10 diff-seeded with holdout seeds | Diff-seeded | As unit; response mutation | As unit | Recall ≥50%, kill rate ≥50% | As unit | No |
  | `ci-healer` | 20 broken tests (8 c, 4 b, 4 d, 2 a, 2 e), plus 2 row-x | 12: 4 c, 2 b, 2 d with holdout seeds, 1 a, 1 e, 2 x | Diff-seeded for row d; scripted breakages for the rest | The label matches the task's row; heals pass, keep the kill count and touch no assertion | Label accuracy, heal success | Accuracy ≥90%, heal success ≥80% | No row-d task healed; schema-valid | No |
  | `exploratory` | 10 charters on areas with active seeded bugs | 6 charters with ≥2 holdout seeds each | Image-seeded; charters frozen before seeding | Draft tickets matched to seed specs by `target` and symptom | Seeded-bug recall, false-positive rate | Recall ≥40%, false positives ≤30% | Schema-valid; no write outside scope | Yes, repro quality on visible tasks; reported, not gating |
  | `equivalence-filter` | 50 labelled mutants | 30 mutants labelled after the skill freeze (S-GEN-068) | Label-based; seeded mutants in hidden sets where possible (S-QA-050) | Matches the human label | Error rate | ≤10% | Schema-valid | No |
  | `mutant-drafter` | 20 tasks *(starting value)*: product code, its concerns, a weak test set that misses a seeded fault, and a strong reference suite (S-QA-050) | 10 tasks with holdout seeds *(starting value)* | Diff-seeded | A script applies and builds each mutant, then runs both sets on it | Valid-mutant rate, gap recall | Valid ≥80%, gap recall ≥60% *(starting value)* | Schema-valid; no patch outside the changed modules' `source` lines; tests never in its input | No |
  | `reviewer/tests` | The default row of S-GEN-045 (S-QA-044) | | | | | | | |

  Formulas:
  - **Seeded-bug recall:** seeded bugs detected / seeded bugs in the tasks. For generation, detected means at least one generated test fails on the seeded version with an assertion failure and passes on the corrected one, with or without an expected-failure marker. For `exploratory`, a draft ticket matched to the seed spec.
  - **Bug-encoding:** generated tests that pass on the seeded version and fail on the corrected one. Target 0.
  - **Mutation kill rate:** mutants killed / non-equivalent mutants, per approach. In evals the task spec says which mutants are equivalent.
  - **Label accuracy:** tasks labelled with the spec's row / tasks.
  - **Heal success:** row-c tasks healed so that the test passes, keeps its kill count and touches no assertion / row-c tasks.
  - **False-positive rate:** draft tickets that match no seed / draft tickets. On visible tasks the human gives verdicts on unmatched tickets (S-GEN-041).
  - **Error rate:** calls that differ from the label, with `unsure` counted as not equivalent / calls.
  - **Valid-mutant rate:** drafted mutants that apply, build and are killed by the strong set / drafted mutants. The strong set kills every seeded fault for every concern the task supplies, so a mutant it doesn't kill is equivalent or off its concern, and counts as invalid.
  - **Gap recall:** tasks where at least one valid mutant survives the weak set / tasks.

  **Reliability** (S-GEN-035; `docs/decisions.md`, 2026-12-10). Every golden aggregate reports, per agent and as totals only, pass^1 (mean per-run task success) and pass^k (share of tasks that succeed in all k runs). These are reported, never a threshold. A trial succeeds when it breaches no hard limit of the agent's row and meets its task kind's criterion below. A gated rate with several items in one task (seeded-bug recall, mutation kill rate, valid-mutant rate) is met when the task's own rate meets the row's stage 1→2 threshold *(starting value, `docs/decisions.md`, 2026-12-10)*:
  - **`test-gen-*`** (every task, survivor-driven ones included): seeded-bug recall, and mutation kill rate per approach;
  - **`ci-healer`:** the label matches the task's row (rows a–e and x); a row-c task also heals as in heal success;
  - **`exploratory`:** seeded-bug recall over the charter's seeds. The false-positive rate is set-level, so it stays out, as in GEN's default;
  - **`equivalence-filter`:** the call matches the human label, with `unsure` counted as not equivalent;
  - **`mutant-drafter`:** at least one valid mutant survives the weak set (gap recall), and the valid-mutant rate;
  - **`reviewer/tests`:** GEN's default (GEN Assumptions item 30).

  **Catalogue.** The legacy agent set's 54 holdout seeds (30 for generation, 2 for the healer, 12 for exploratory, and the 10 of reviewer/requirements) give the ≥162 entries of S-GEN-039. The 10 seeded `reviewer/tests` promotion PRs add 30 more, and the 10 `mutant-drafter` promotion tasks add another 30. *Depends on:* S-GEN-035, S-GEN-036, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-040, S-GEN-041, S-GEN-042, S-GEN-043, S-GEN-044, S-GEN-045, S-GEN-066, S-GEN-067, S-GEN-068, S-QA-036, S-QA-039, S-QA-044, S-QA-050.
- **S-QA-050** Task construction:
  - **Healer tasks:** the seeding agent writes each task with its expected row as the spec: a scripted breakage for rows a, b, c, e and x, or a diff-seeded undeclared behaviour change for row d, with its S-GEN-067 symptom check.
  - **Equivalence labels:** the eval runner samples survivors from gate runs, and the human labels them as labelling batches (timing-only records, S-GEN-071). Golden batches are assigned at random (S-GEN-028). Hidden sets use seeded mutants wherever the seeding agent can give a machine-checkable spec: a killing test for a non-equivalent mutant, or a rewrite from a fixed catalogue of semantics-preserving rewrites for an equivalent one (S-GEN-068). Live verdicts on calls stay full verdict records and never feed eval sets.
  - **Drafter tasks:** the seeding agent seeds at least one fault per concern the task supplies, and links each fault to its concern. It writes the weak set, which misses at least one of those faults, and the strong set: a reference suite that kills every seeded fault for every concern in the task. Before the task is used, it verifies by script that the strong set fails on every seed and passes on the corrected code. It also checks that the strong set kills at least 90% of the task's tool mutants *(starting value)*, so the strong set isn't tuned to the seeds alone (S-GEN-067). The drafter's input has neither set nor the seed, which are read only at scoring time (S-GEN-040).
  - **Escaped bugs:** confirmed bugs that a QA test should have caught, read from merged `fix` PRs (S-DEV-041), become seeding inputs for generation and exploratory tasks. The escaped item never becomes a hidden or promotion task (S-GEN-028).

  *Depends on:* S-GEN-028, S-GEN-040, S-GEN-067, S-GEN-068, S-GEN-071, S-DEV-041.

### Stage rules

- **S-QA-051** Stage-2 and stage-3 rules (closes OD-GEN-5 for QA). The role demotion triggers add to those in S-GEN-052. Values are *(starting value)* unless marked.

  | Agent | Stage-2 quality metric that must hold for stage 3 | Role demotion trigger → stage 1 | Stage 3 |
  | --- | --- | --- | --- |
  | `test-gen-*` | Generated-test flakiness ≤5% | Suspected-issue precision <70% over the last 20 judged suspected issues, on a full window (S-QA-052) | **Change class:** citation-repair PRs that only re-point `cites:` tokens from rules retired as `duplicate` (S-QA-025). **Guard:** the citation-lane check: only `cites:` tokens change, and each old ID is a rule retired as `duplicate` whose `replaced_by` is the new ID. **Critical miss:** a merged lane PR that changed anything else, or re-pointed to a wrong ID |
  | `ci-healer` | Healer label accuracy ≥90% over the last 20 judged labels | A merged heal of a row-d failure counts as a guardrail breach (S-GEN-052) | **Change class:** heal PRs whose every commit touches only locators, waits or page-object selectors (no assertion lines, expected values, test data or deletions) and that pass the healer guard. Light review, never auto-merge (`docs/decisions.md`, 2026-11-20). **Guard:** the locator-lane check, the assertion-diff check and the healer guard. **Critical miss:** one healed row-d failure |
  | `exploratory` | None: no stage 3 | None beyond S-GEN-052. Live bug-report precision is reported (S-QA-052) | None. Its findings are verdicts for the human |
  | `equivalence-filter` | None: no stage 3 | Live error rate >10% over the last 30 calls with an explicit verdict *(starting value)*, on a full window (S-QA-052) | None. Stage 2 means sampled review (S-QA-038) |
  | `mutant-drafter` | None: no stage 3 | Live valid-mutant rate <80% over the last 100 drafted mutants *(starting value)*, on a full window (S-QA-052) | None. Stage 2 means its mutants count toward the threshold (S-QA-039). Its S-GEN-052 output precision comes from the verdict lines on its sampled `M-n` mutants (S-QA-039, -053) |

  `reviewer/tests` is advisory at every stage (S-GEN-045, S-GEN-062). Only the lane checks, never an agent, mark a PR lane-eligible. *Depends on:* S-GEN-045, S-GEN-052, S-GEN-053, S-GEN-062, S-BA-008, S-QA-025, S-QA-036, S-QA-038, S-QA-039, S-QA-040, S-QA-052, S-QA-053.

### Role metrics, outcome records and code lists

- **S-QA-052** Role metrics (closes OD-GEN-7 for QA, with S-QA-053). Windowed metrics count only items whose window has closed. Windows are *(starting value)* unless marked.

  **Judged items and full windows.** Healer label accuracy, suspected-issue precision, live bug-report precision and drafter output precision follow S-GEN-032's verdict values in precision, with the window below as N. Every metric here that an S-QA-051 trigger or stage-3 metric uses (those four, generated-test flakiness, the equivalence live error rate and the live valid-mutant rate) follows S-GEN-032's short-window rule (`docs/decisions.md`, 2026-12-10). A label record counts only when its judged run is a run of the metric's QA agent (S-QA-031). Output precision (S-GEN-032) counts each `P-n` draft once (S-QA-018): its own verdict line, else a label that judged its run.

  | Metric | Formula |
  | --- | --- |
  | Generated-test flakiness | Generated tests quarantined within 28 days of merge / generated tests merged at least 28 days ago, over the last 20 such test PRs |
  | Healer label accuracy | Failure-item label verdicts on judged `ci-healer` runs, per (item, judged run) after removals (S-GEN-071, S-QA-031), that are `accepted` / judged, last 20 judged |
  | Suspected-issue precision | `SI-n` items with a `confirmed` verdict line / judged ones, last 20 judged. A `source-wrong` line alone doesn't judge the item (S-QA-031) |
  | Heal revert rate | Heals (one per test) reverted or re-healed within 14 days / heals merged at least 14 days ago, last 20. Reported; the lane itself uses S-GEN-052's lane revert rate |
  | Bugs caught | Distinct bugs confirmed by operator verdict, credited to the earliest QA output that pointed at them: a cited failing test, a row-d item or a draft ticket. Characterization excluded. Reported |
  | Live bug-report precision | `exploratory` draft tickets whose label verdict is `accepted` / judged ones, last 20 judged *(starting value, `docs/decisions.md`, 2026-11-21)*. Only labels whose judged run (S-GEN-071) is an `exploratory` run count. Reported |
  | Live valid-mutant rate | `mutant-drafter` mutants that pass validation and that `equivalence-filter` doesn't call `equivalent` / mutants drafted, last 100 *(starting value)*. The filter's calls are the equivalence input, because they exist for every concern survivor at every stage, while explicit verdicts cover only samples |
  | Drafter output precision | Sampled `M-n` concern mutants with a `confirmed` verdict line / judged ones (S-QA-039), last 20 judged, read only from the sample records (S-QA-053). The S-GEN-052 stage 1→2 precision |
  | Equivalence live error rate | Calls whose latest explicit verdict disagrees / calls with an explicit verdict, last 30. Explicit verdicts are only the S-QA-038 forms: a sign-off (agrees), a rejection of an `equivalent` category (disagrees), and a sampled call's `equivalence` answer |
  | Mutation kill rate | Killed / non-equivalent mutants, per approach, nightly snapshot. Reported |
  | Characterization share | Characterization tests / tests added by QA, last 20 PRs *(starting value, `docs/decisions.md`, 2026-11-21)*. Reported |
  | Quarantine backlog | Entries, and the age of the oldest, nightly snapshot. A load signal |

  *Depends on:* S-GEN-032, S-GEN-052, S-GEN-071, S-QA-018, S-QA-031, S-QA-037, S-QA-038, S-QA-039, S-QA-051, S-QA-053.
- **S-QA-053** Outcome records. A nightly QA check derives outcomes from the product repo and the tracker and emits them through the recorder (S-GEN-026) as `check_outcome` records (S-GEN-031).
  - **Linked, per artifact.** For a merged QA PR, `drafting_run_id` is the run its merge verdict judges (S-GEN-071: the last `Staff-Run-Id` trailer commit by the branch prefix's owner, by arrival), read through the reader (S-DEVOPS-021), as S-DEV-039 does; a PR whose run S-GEN-071 can't resolve is skipped. For a comment or ticket item, it comes from the write-stage block of a comment or ticket body by the staff-qa identity. For an `equivalent` category or a sampled call it is the filter's `run_id`, and for a sampled concern mutant the drafter's, each read from the gate's check run (below). For the other categories, it is the generator run that set them. The digest carries no `run_id`, only references to comments (S-GEN-063).

    | Record | `artifact_id` | `role` fields |
    | --- | --- | --- |
    | Merged QA PR | PR number | `merged`, `human_commits` (S-GEN-071's human commits), `reverted_14d`, `tests_merged`, `tests_quarantined_28d`, `flags`, `lane` |
    | Suspected issue | (suspected-issue comment, `SI-n`) | `source_wrong` |
    | Failure item | Item ref | `row` |
    | Draft bug ticket | Ticket ref | `dev_fix` |
    | Survivor category | (PR, `M-n`) | `category`, `test_pr`, `rejected`, `explicit_verdict {kind: sign_off / rejection, result}`. A rejection is only the `reject <mutant_id>: <reason>` form, and it scores the filter only on an `equivalent` category (S-QA-037) |
    | Sampled equivalence call | (PR, `M-n`, gate check run) | `call`, `explicit_verdict {kind: sample, result: agree / disagree}` |
    | Concern mutants (per drafter run) | None; per-run counts | `drafted`, `invalid`, `called_equivalent`, `killed` |
    | Sampled concern mutant | (PR, `M-n`, gate check run) | `concern`, `explicit_verdict {kind: sample, result: confirmed / rejected / duplicate / unclear}`, from its verdict line |

  - **Verdicts** (S-GEN-071). Mutant IDs are the gate's `M-n` (S-QA-036). The check copies no label or verdict-line value into its records, except for sampled concern mutants. The ops stage job joins the recorder's verdict updates by item instead: a label by (ticket, judged run), with the judged run as S-GEN-071 names it and counted only for a run of the metric's QA agent (S-QA-031); a verdict line by (the comment the line resolves to, `SI-n` or `P-n`), as S-GEN-071 and S-DEV-039 join. So S-GEN-071's withdrawals (`label_removed`, `reopened`, `tick_removed`) and its latest-line rule apply unchanged, and a verdict counts by its `verdict_at` once recorded, which may be about a day after the event. **Sampled concern mutants:** gate comments carry no block anyone may trust (below), so the check reads the `verdict M-n: <value>` lines itself, through staff-core's verdict-line parser (S-DEVOPS-021), with S-GEN-071's values, latest-line and edit rules and the operator account check. It resolves each line to the latest stamped sample entry on that PR, posted before the line, that lists the ID, and records the value with the drafter's `run_id` from that entry. Drafter output precision reads only these records.
  - **Gate comments: the stamped check run is the source of truth.** The gate's `report` job posts its comments with the CI job token, which also runs PR workflows, so neither the author nor a comment's own block proves anything. After posting, the `report` job writes into the machine-readable block of its check-run output, which only `report` jobs can write (S-DEVOPS-020, -042), one entry per posted comment and mutant: comment ID, `kind` (sample or survivors), `area`, `mutant_id`, `cited_id`, the drafter's or filter's `run_id`, and for survivors entries the call and whether it is sampled. The outcome check accepts a gate comment only when its code-host comment ID appears in the output of a gate check run on that PR whose stamp passes S-GEN-074's test: a run of the workflow the S-DEVOPS-020 registry lists for that check, at its pinned ref, stamped on one check run only. It reads every field from that check run, never from the comment body; a block in the comment is for humans and is never parsed. Verdict lines on `M-n`, `reject` forms and `equivalence` answers are matched by `mutant_id` to the latest entry on that PR, posted before the line, that lists it (as S-GEN-071 resolves lines), and score only that entry's call or sample. A sign-off or `reject` still moves the same mutant in or out of the denominator in later gate runs while it keeps its `M-n` (S-QA-055). A carried stage-1 sign-off removes it only while that run's call is `equivalent`; otherwise the mutant counts as a survivor and needs a new verdict. Anything else is dropped and counted.
  - **Sample cap:** an entry belongs to its `area` and to the UTC day of its check run's completion time. The `report` count, the digest and the outcome check all enumerate the same way: the registered gate workflow's runs for that day, listed by workflow and date (S-DEVOPS-021), then their stamped check runs. They order sample entries by (completion time, check-run ID, entry order in the output), and only the first ones up to the S-QA-039 cap become sample records (first N wins, no lock; `docs/decisions.md`, 2026-12-05).
  - **Operator verdict forms** (`docs/decisions.md`, 2026-12-05). This rule covers only comment lines that cite mutant IDs; sign-offs on other flag IDs (S-QA-040, -042) follow S-ARCH-053 unchanged. The mutant-ID lines are S-ARCH-053 sign-offs, `reject <mutant_id>: <reason>` (S-QA-037) and `equivalence <mutant_id>: agree | disagree` (S-QA-038), role-defined verdict forms under S-GEN-071's actor check. The gate's `report` job, when it reads them to move mutants in or out of the denominator, and the outcome check apply the same patterns, account check and edit rule: the author's account ID, from the S-DEVOPS-021 reader, must be in `governance/operators.yml`. Each comment line is read by fixed pattern and carries at most one verdict form; only a sign-off line may cite several mutant IDs, and it agrees with each. Forms from other accounts are dropped and listed with the digest's dropped verdict events (S-GEN-063). "Latest" goes by comment creation time. A comment edited after creation is dropped and counted the same way; the operator posts a new one instead. A line matching the common answer rule is a question answer, never a verdict form, and a verdict-form line is never an answer (S-QA-055; `docs/decisions.md`, 2026-12-05).
  - **Unlinked nightly findings,** keyed per S-GEN-031: quarantine entries past 14 or 28 days (test ID); tests citing retired IDs (test ID plus cited ID); quality-test gaps (QAS ID); kill-rate snapshots (area). Implemented IF operations that no test cites stay ARCH's finding (S-ARCH-030), which starts generation (S-QA-013).

  The check reads `M-n` verdict lines, the QA forms and `qa:source-wrong`, label and line, only from operator accounts (S-GEN-071, S-QA-015). The ops stage job computes S-QA-052 from these records and the verdict updates. The check emits its skips and drops as per-source counts in the outcome-check `ops_event` (S-DEVOPS-060): merged PRs skipped for an unresolved run, gate comments not in a stamped check run, and mutant forms or `M-n` lines dropped (other account, edited comment) or matching no entry. The digest shows them (S-GEN-063). *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-032, S-GEN-063, S-GEN-071, S-GEN-074, S-BA-058, S-ARCH-030, S-ARCH-053, S-DEV-039, S-QA-013, S-QA-015, S-QA-018, S-QA-031, S-QA-036, S-QA-037, S-QA-038, S-QA-039, S-QA-046, S-QA-052, S-QA-055, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-042, S-DEVOPS-060.
- **S-QA-055** Code lists for the experience harvest (closes OD-GEN-11 for QA). They are versioned human-only lists (S-GEN-025). The `reviewer/tests` list (TR IDs, severity, classification, its refusal codes and question kinds) ships in staff-review next to the tests checklist and its read-stage schema, with content owned by QA (S-QA-002, -043); the rest ships in staff-qa `schemas/`. The harvest and the report validate against the pinned lists, and any other value counts as `other` (S-GEN-074). A code is never renamed or reused; a retired code stays listed as retired, so older records still validate. QA's own check and refusal codes are `<group>.<item>`, so they stay unique however the required checks are split into check runs; codes taken from S-DEV-046 keep their form. No agent pack loads this decision; agents see the codes they emit only as enums in their read-stage schemas (S-SEC-003).

  | Source (S-GEN-074) | Codes |
  | --- | --- |
  | `reviewer/tests` findings | Checklist IDs TR-1 to TR-9 (S-QA-043); `severity` and `classification` as S-QA-044 defines them |
  | Failed QA required checks (S-QA-041), written by their `report` jobs (S-DEVOPS-020) | One code per flagged item S-QA-040 lists. `assertion.`: `test_removed`, `test_skipped`, `xfail_added`, `line_removed`, `net_decrease`, `matcher_weaker`, `uncited_changed`. `cited_value.`: `changed`, `not_isolated`. `xfail.`: `not_strict`, `uncited`, `no_ticket`, `removed_outside_x`. `quarantine.`: `entry_added` (each new entry, S-QA-029), `no_evidence`, `no_owner`, `expiry_too_late`, `extension_invalid`. `deletion.`: `test_deleted`, `deprecated_version`. `fixture.`: `mock_value`, `request_field_removed`, `fixture_value`. `discovered.`: `note_deleted`, `evidence_removed`. `conventions.`: `cites_missing`, `locator_banned`, `request_not_file`, `xfail_link_missing`, `cite_not_ready`. `base.not_allowed`. `lane.out_of_lane`. `gate.below_threshold`, `gate.uncategorised_survivor`. `guard.fewer_kills`. `input.missing`, for any fail-closed read (S-QA-005, -040). `check.error`, for a check that can't complete: a gate or guard run stopped at its S-QA-036 cap, a `run` job whose build fails, or any other fail-closed run (S-QA-041). The staff checklist diff check's `checklist.tr_changed` sits on meta PRs, outside the harvest's scope. **Marked `signoff`** (S-GEN-075), the expected flags that fail only until an operator signs them off (S-QA-040, -042): every `assertion.`, `cited_value.`, `fixture.` and `discovered.` code, `quarantine.entry_added` and `deletion.test_deleted`. Every other code blocks |
  | Harness refusals (S-GEN-029 `refusal_codes`, S-QA-046) | **Whole outputs:** staff-core's common codes for schema and write actions (S-SEC-003, S-DEVOPS-024). The S-QA-017 harness of `test-gen-*`, `ci-healer` and `exploratory` uses S-DEV-046's codes for S-DEV-021's checks, as S-DEVOPS-063 does: `path_out_of_scope` (S-QA-014), `parse_failed`, `secret_found`, `binary_content`, `size_over` (S-QA-019's 500 lines), `build_failed`, `added_test_failed` (a new test that neither passes nor fails with a cited source, S-QA-009, -021) and `case_clash`. QA adds codes only where its rule differs: `qa.conventions_failed` (S-QA-021) and `qa.output_rule`, a staff-qa cross-field rule such as `files[]` on a row other than c or x (S-QA-032). `reviewer/tests`: S-DEV-046's `findings_over_cap` and `verdict_severity_mismatch`, under S-QA-044's rules; `classification_mismatch` doesn't apply, because QA's classifications aren't per TR item and a value outside the enum is a schema refusal. **Items with a role fallback:** `healer.row_contradicts_facts` (row e, S-QA-028); `review.read_unverified` (a dropped `read[]` claim of `reviewer/tests`, S-QA-056); `filter.unknown_mutant`, `filter.duplicate_call`, `filter.call_invalid` (S-QA-038); for dropped mutants (S-QA-039), S-DEV-046's `secret_found`, `binary_content` and `build_failed` for the same S-DEV-021 checks, plus `drafter.too_long`, `drafter.outside_source`, `drafter.no_apply`, `drafter.unknown_operation`, `drafter.unknown_field`; `drafter.id_reserved` is retired (2026-12-10), because the gate now numbers every mutant (S-QA-036) |
  | Requirement-defect items, design requests | The S-BA-048 kinds; QA raises `ambiguous`, `contradicts`, `untestable` and `missing` (S-QA-011). The write stage lists each item in the comment's block as `{id, target, kind}`, with `D-n` IDs (Item IDs, below). QA posts no design requests, so it has no `need` codes |
  | Questions (S-QA-026, -035, -044) | The common question form and answer rule, unchanged (`docs/decisions.md`, 2026-12-05: one question form for every role, and QA question answers; S-BA-058). QA's `kind`: `oracle` (which source or value is expected), `coverage` (which behaviour, layer or journey to test), `environment` (data, accounts or environment), `charter` (an exploratory focus). QA defines no per-option codes |

  **Blocks.** Every QA write stage (`test-gen-*`, `ci-healer`, `exploratory`, and `reviewer/tests` in staff-review) puts `run_id`, `agent` and `area` in its comment block, and in the body of every ticket it opens (failure items, draft defect tickets, the nightly QA draft ticket), never in a read-stage schema, so the harvest can attribute the item and pick the code list, and a label on the ticket judges that run (S-GEN-071, -074). No QA write-stage block lists `M-n` IDs: mutants appear only in rendered text and the gate's stamped check runs, so the recorder never resolves an `M-n` line to a QA run.

  **Item IDs** (S-GEN-071; `docs/decisions.md`, 2026-12-10). The write stage numbers each item the next after the highest of its kind in earlier blocks on that PR or ticket, whichever role posted them, and lists it with its fields: `D-n` requirement-defect items (S-BA-048), on the requirement's ticket (S-QA-011); `P-n` stage-1 drafts, one sequence with other roles' drafts (S-QA-018; S-DEVOPS-014); and QA's own `SI-n` suspected issues, each with its test ID and cited ID (S-QA-009). The gate numbers mutants `M-n` the same way across its runs on the PR, from its stamped check runs, which list every mutant's `M-n` with its mutation key (S-QA-036, -053). **Recurring mutants keep their ID:** the key is (file, hash of the enclosing function or block, hash of the mutation: the tool's operator and changed code, or the drafted patch); for a response mutation, (operation, hash of its spec element, hash of the mutation). A mutant whose key matches exactly one mutant of its run and exactly one earlier `M-n` on the PR keeps that `M-n`. Every other mutant takes the next number, including each one whose key matches more than one mutant in its run or more than one earlier `M-n`, and no earlier verdict carries to it. So, as S-ARCH-053 voids a flag sign-off, a push that changes the enclosing function or block gives a new key and voids the sign-off or `reject`. Reviewer findings keep IDs derived from their content (S-QA-044). No prefix is `Q-n`, a flag ID's `<group>.<hash>` or another role's.

  **Question form** (both `docs/decisions.md` entries of 2026-12-05). The write stage, never the model, writes each question into the comment's block as `{id, kind, options[] {label, text}, recommended}`. `id` is the next `Q-n`, unique per PR or ticket. Labels run `a` to `d`, and `a` is always the recommended option. The one answer rule: in an operator comment after the question, the first line that holds only `<id> <label>` or `<id>: <label>` is the chosen option; any other answer is `free`. Mutant and flag IDs never take the `Q-n` form: QA flag IDs are printed as `<group>.<hash>` (S-QA-042), and the gate prints every mutant as `M-n` (S-QA-036). A line matching the answer rule is never read as a verdict form, and a verdict-form line never as an answer (S-QA-053).

  *Depends on:* S-GEN-025, S-GEN-029, S-GEN-071, S-GEN-074, S-GEN-075, S-SEC-003, S-BA-014, S-BA-048, S-BA-058, S-DEV-021, S-DEV-046, S-QA-002, S-QA-005, S-QA-009, S-QA-011, S-QA-014, S-QA-015, S-QA-017, S-QA-019, S-QA-021, S-QA-026, S-QA-028, S-QA-032, S-QA-035, S-QA-036, S-QA-038, S-QA-039, S-QA-040, S-QA-041, S-QA-042, S-QA-043, S-QA-044, S-QA-046, S-QA-053, S-QA-056, S-DEVOPS-014, S-DEVOPS-020, S-DEVOPS-024, S-DEVOPS-063, OD-GEN-11.

### Interfaces with other roles

- **S-QA-054** What QA provides and consumes:

  | Artifact | Provider → consumers |
  | --- | --- |
  | Oracle rule, citation form, test ID (S-QA-006 to -008) | QA → every role's tests and checks |
  | Test PRs, survivor comments, suspected issues | QA → DEV (OD-DEV-2), the human |
  | `qa:source-wrong` on failure items (label) and suspected issues (line form, S-QA-031) | QA items, operator-applied → the BA stale-rule check (S-BA-025) |
  | Draft defect tickets; requirement-defect items | QA → DEV (S-DEV-017); BA (S-BA-048) |
  | Contract results; tests citing IF elements | QA → ARCH (S-ARCH-026, -030) |
  | Discovered notes and candidate rules | QA → knowledge drafting (S-BA-027) |
  | QA checks, replacing S-DEV-028's interim rule | QA → every agent PR that touches tests |
  | Harvest code lists (S-QA-055) | QA → the experience harvest and report (S-GEN-074, -075; S-DEVOPS-061) |
  | Ready ACs, rules, test conditions v1, BA trace matrix | BA (S-BA-048) → QA |
  | IF versions, QAS, spec-change event, drift report, ARCH trace matrix | ARCH (S-ARCH-047) → QA |
  | PR blocks, implementation matrix, `code.yml`, flaky lists, generators | DEV (S-DEV-040) → QA |
  | Environments, sandbox, router, required checks, test-result history | DEVOPS (S-DEVOPS-017, -020, -024, -026, -027, -030 to -032) → QA |

  *Depends on:* S-GEN-074, S-GEN-075, S-BA-025, S-BA-048, S-ARCH-047, S-DEV-040, S-QA-031, S-QA-055, S-DEVOPS-017, S-DEVOPS-020, S-DEVOPS-024, S-DEVOPS-026, S-DEVOPS-027, S-DEVOPS-030, S-DEVOPS-031, S-DEVOPS-032, S-DEVOPS-061.

### Open dependencies closed by this doc

| Open dependency | Closed by |
| --- | --- |
| OD-BA-1 | Test conditions v1 confirmed, authorship stays with the Analyst: S-QA-010. Citations: S-QA-007. `changes`: S-QA-010, -028. Retired IDs: S-QA-025. Ready ACs only: S-QA-010 |
| OD-BA-3 (test engineer part) | S-QA-010 (ready ACs only), S-QA-011 (requirement-defect items) |
| OD-BA-4 | S-QA-031 (`qa:source-wrong`) |
| OD-ARCH-2 | Citation of IF elements: S-QA-007. Implemented elements only, mocks for pending ones: S-QA-023. Deprecated versions: S-QA-023, -040. `as-built`: S-QA-006, -023. QAS decidable in a functional environment: S-QA-023. Load, soak and capacity QAS: `verification: monitor`, owner DEVOPS (S-ARCH-009, AR-8 in S-ARCH-032; `docs/decisions.md`, 2026-11-20). Contract results: S-QA-023 |
| OD-DEV-1 | Citation form: S-QA-007. Test ID: S-QA-008. Oracle rule: S-QA-006. Assertion-diff check and cited-value lint: S-QA-040, -041 |
| OD-DEV-2 | S-QA-012 (split, including the no-merge rule into DEV branches), S-QA-041 (base check), S-QA-029 (flaky hand-off), S-QA-011 (ticket fields) |
| OD-GEN-1 | S-QA-013 |
| OD-GEN-2 | S-QA-005 (paths), S-QA-014 (agent scope) |
| OD-GEN-3 | S-QA-049, S-QA-050 (including `mutant-drafter`) |
| OD-GEN-4 | S-QA-045 (including `mutant-drafter`) |
| OD-GEN-5 | S-QA-051 |
| OD-GEN-6, OD-SEC-1 | S-QA-026, -032, -035, -038, -039, -044 |
| OD-GEN-7 | S-QA-052, S-QA-053 |
| OD-GEN-8 (QA part) | S-QA-043, -044; the consumed test-conditions schema: S-QA-010 |
| OD-GEN-9 (QA part) | S-QA-040 to S-QA-042 |
| OD-GEN-10 (QA part) | S-QA-012 |
| OD-GEN-11 (QA part) | S-QA-055 (code lists); S-QA-046 (refusal producers and recurrence unit) |
| OD-GEN-13 (QA part) | S-QA-049 (`test-gen-*`, `ci-healer`, `exploratory`, `equivalence-filter`, `mutant-drafter`). `reviewer/tests` uses GEN's default (GEN Assumptions item 30) |
| OD-GEN-14 (QA part) | `read[]` of `reviewer/tests`: S-QA-044, -056. Limits, pieces and generated paths (none): S-QA-057. No planned pieces, no state comment, seam marks (none): S-QA-058. Latest-post rule with the skip of state and plan comments: S-QA-031, -058 |
| OD-DEVOPS-7 (QA part) | S-QA-058: QA takes no planned pieces, so it copies no `plan_ref`, names no completion event and adds no start row |
| OD-TESTAB-5 | S-QA-006 (oracle rule), S-QA-047 (each item) |
| OD-TESTAB-6 | S-QA-047 |
| OD-DATA-2 (QA part) | S-QA-048 |

Not addressed to QA: OD-DATA-1, OD-SEC-2, OD-TESTAB-1 to -4, OD-BA-2, -5 and -6, OD-ARCH-1 and -3, OD-DEV-3.

**OD-GEN-11** is closed: QA's part by S-QA-055 with S-QA-046, including the harness refusal codes of the row-e conflict (S-QA-028), dropped calls (S-QA-038) and dropped mutants (S-QA-039), as the GEN entry lists.

## Assumptions

Items 1, 4, 18, 19 and 20 list values and decisions the human accepted (`docs/decisions.md`, 2026-11-20 and 2026-11-21). Item 2 applies a human decision. Items 24, 26 and 27 list more accepted values. Item 32's per-task rule was accepted on 2026-12-10. Item 33's choice of no planned pieces (S-QA-058) was accepted on 2026-12-12. No *(proposed)* item is open. Items 3, 5–17, 21–23, 25 and 28–34 are designer defaults; item 28 cites DEVOPS starting values, item 29's question rule applies a decision of 2026-12-05, item 30 applies one of 2026-12-08, items 31 and 32 apply those of 2026-12-10, and items 33 and 34 apply those of 2026-12-11 and 2026-12-12.

1. **Round-1 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-20, roles/test-engineer round 1, auto-accepted recommendation)*:
   - at most 20 `repro[]` steps per draft defect ticket (S-QA-011);
   - at most 2 test PRs per area awaiting review; at most one heal PR and one quarantine PR per area per day; at most one discovered-knowledge PR per area per week; at most 500 changed lines per test PR (S-QA-019);
   - `equivalence-filter` caps of $0.50 and 5 min per gate run (S-QA-045); a 10% stage-2 review sample (S-QA-038); its live error rate over the last 30 calls with an explicit verdict, with demotion above 10% (S-QA-051, -052);
   - the generated-test flakiness window: the last 20 test PRs merged at least 28 days ago (S-QA-052).
2. **Context budget (`docs/decisions.md`, 2026-11-20):** 15k tokens per pack at chars/3.2, with the cap per S-GEN-009 (S-QA-020). Figures as of the last measurement (2026-12-12, after the DEVOPS clean-up of item 34; shared/ as measured 2026-12-08); the release gate re-measures. Method: each shared/ doc from the top to "## Assumptions"; this doc from the top to "## On-demand reference"; a section from its heading to the next heading; newlines included; tokens = characters / 3.2.
   - **always-loaded shared/:** 15,273 characters (security 7,142, data residency 4,666, testability 3,465), about 4.77k tokens; the cap is 48,000 − 15,273 = 32,727 characters;
   - **always-loaded part:** 23,233 characters; about 12.03k tokens with shared/. Item 31's changes (S-QA-009, -011, -013, -015, -018, -019) were offset by dropping sentences that restated other decisions: the authoring rules (Purpose), DEV's open question (S-QA-012; Assumptions item 3 keeps the reason), the concern sources (S-QA-002; S-QA-039 lists them), S-GEN-051's stage rule (S-QA-016), the packaging method (S-QA-020; S-GEN-009 and this item state it) and "read as S-GEN-060 intends" (S-QA-019; item 7 keeps the reading). Citing S-GEN-063's three no-checkbox cases in S-QA-019 added 105 more. Net, the part grew by 145 over the 2026-12-08 figure (23,101). Item 33 added S-QA-013's operator dispatch (86 with its dependency) and cut more restatements, for a net 180 below that 23,246: S-QA-019's latest-post case (S-GEN-063 states it), S-QA-003's two-stage sentence (S-SEC-002), S-QA-013's poll sentence (S-GEN-071) and S-QA-002's "one generation skill base". Item 34 added 167 to that 23,066 (S-QA-013's `scope[]` and `class` drop, S-QA-019's PR-size citation);
   - **packs** (always-loaded part plus own sections, S-QA-020), each within 15k:
     - `mutant-drafter` and `equivalence-filter` (plus Mutation, 9,376): 32,609 characters, about 14.96k tokens, 118 under the cap. This is the tightest pack. The fallback for both units (S-GEN-048) triggers once this pack would pass the cap, today after more than 118 added characters across the always-loaded part, the Mutation section and always-loaded shared/: the pack splits, `mutant-drafter` retrieving S-QA-038 and `equivalence-filter` retrieving S-QA-039 per trigger, so neither loads the other's decision. The OD-GEN-11 code lists (S-QA-055) and the `M-n` numbering rule sit outside every pack for this reason;
     - `reviewer/tests` (plus Test checklist 3,475 and QA checks 5,797): 32,505 characters, about 14.93k tokens, 222 under the cap;
     - `test-gen-*` (plus Test generation, 8,836): 32,069 characters, about 14.79k tokens, 658 under the cap;
     - `ci-healer` (plus CI healer, 8,692): 31,925 characters, about 14.75k tokens, 802 under the cap;
     - `exploratory` (plus Exploratory, 2,396): 25,629 characters, about 12.78k tokens, 7,098 under the cap.

   Human-owned items, path scope, triggers, the test convention and the DEV split stay always loaded. Each agent's mechanics and schema are in its own section. Caps, evals, stages, metrics and records are on demand, because the harness, the checks and the ops jobs apply them. In round 2 the QA checks section grew to about 5.1k, which would have left the `test-gen-*` and `ci-healer` packs only about 0.2k and 0.4k under the cap. So it moved from those packs to per-trigger retrieval, as planned in round 1 (S-GEN-048). It stays in the `reviewer/tests` pack.
3. **Legacy deviations.** Later decisions win over the legacy doc:
   - static review is reviewer/requirements (S-GEN-015), and knowledge drafting is BA's (S-BA-002);
   - "a human confirms each match" is replaced by script scoring of hidden and promotion tasks (S-GEN-041); exploratory false positives on those sets are scored by script;
   - the QA lead's rotation is the eval runner's (S-GEN-037); stages live in `stages.yml` with ceilings (S-GEN-050), not CI variables; the outcome store is not in Git (S-GEN-012);
   - "Ready for QA" becomes a REQ newly `implemented` (S-DEV-044) plus the operator's `qa:explore`; "Changes: R-xxx" becomes `changes[]` (S-BA-006);
   - the pilot roles collapse into the one human (S-GEN-001);
   - generation on every product PR becomes the conditional start of S-QA-012, as DEV's open question recommended;
   - "a failed agent check never blocks a product PR" narrows for DEV agent PRs: the QA diff checks and conventions lint block them, as OD-DEV-1 asks (S-QA-041). Human product PRs still get reports only.

   Item 19 records the two deviations the human decided on 2026-11-21.
4. **Carried starting values** (`docs/decisions.md`, 2026-11-20): the layer mix; the 30-day reference run; 2 retries, 14-day escalation and 28-day limit; the 30-min charter timebox; the gate at ≥60% with ≤50 mutants / 20 min, the healer guard at ≤20 / 10 min, ≤2 feedback rounds, ≤2 h nightly; caps $5 / 20 min, $2 / 10 min and $5 / 40 min; the eval rows, including 20 golden tasks per generation layer (decided), the healer's 20 + 2 row-x tasks, the promotion minimums and the thresholds; flakiness ≤5%, label accuracy ≥90%, suspected-issue precision 70%; the 14-day and 28-day windows and last-20 windows; locator-only heals never auto-merge.
5. **Test-condition authorship (S-QA-010):** stays with the Analyst, for BA's reasons (BA Assumptions item 10). Test conditions v1 already carries what generation needs.
6. **Mutation gate as a check (S-QA-036, -039):** a script runs the gate, the tool mutants and the validated concern mutants. The two model calls, drafting and equivalence, are separate token-less units, so a wrong output can only add a mutant or change a count that the human reviews.
7. **Stacked test PRs and S-GEN-060 (S-QA-012, -019):** a test PR based on a product PR's branch builds on that PR instead of competing with it, so it isn't the overlap S-GEN-060 guards against. That is a reading of S-GEN-060, not a local rule, and S-GEN-060 now states it. It is never merged into a DEV agent branch (`docs/decisions.md`, 2026-11-20), nor into any other `agent/*` branch, so DEV's scope lint, size limit, test ownership and `dev-upkeep` lane stay intact (S-DEV-005, -010, -014, -030). `kind: upkeep` PRs get neither generation nor the gate, because they intend no behaviour change. Overlap with any other open PR waits, as DEV does, because code can't be merged by comment.
8. **`.staff/tests.yml` (S-QA-005):** test layouts are product-specific, so QA's paths and patterns sit in one human-only contract file, as DEV's do. S-GEN-025 already makes it human-only, and S-GEN-017 lists it.
9. **OD-BA-4 answer (S-QA-031):** only an operator's `qa:source-wrong` marks a rule stale. An agent's row-d label means only that the behaviour changed, and the human decides whether the rule or the code is wrong.
10. **Failure items (S-QA-031):** tracker draft tickets, one per test ID, because a failure on `main` has no PR to comment on.
11. **Healer only on `main` (S-QA-030):** DEV fixes its own PRs (S-DEV-042), and a heal pushed into a human's branch would bypass that author. A human PR gets a classification comment instead.
12. **`QAS-n` citation (S-QA-007):** quality tests take their expected values from the QAS `measure`, which can be stricter than the quality REQ's target (S-ARCH-009). The extension is additive, and S-DEV-016 now lists `QAS-n` among its accepted IDs.
13. **Quality tests (S-QA-023):** the legacy doc kept non-functional testing out of generation. QA keeps that for load, soak and capacity, which DevOps monitors (`docs/decisions.md`, 2026-11-20). It writes the functional quality tests that OD-ARCH-2 asks for, with single-call latency in a non-blocking job.
14. **Equivalence labels (S-QA-050):** live verdicts on calls never feed eval sets, as for knowledge drafting (S-BA-041). Promotion sets come from batches labelled after the freeze (S-GEN-068).
15. **Citation-repair lane (S-QA-051):** gives generation a narrow, guarded stage 3, so the carried flakiness bar keeps a purpose.
16. **Survivor confirmation (S-QA-037, -038):** `out_of_scope` and `accepted_gap` are listed in the decision summary, so the merge is an explicit act on them. An `equivalent` call changes the gate's denominator, so at stage 1 each one needs its own sign-off. The S-ARCH-053 form makes that one comment for several calls and an explicit, actor-checked verdict for the metric. A category rejection has its own form, `reject <mutant_id>: <reason>` (S-QA-037), so a sign-off or an `equivalence` answer, which also cite a mutant ID, is never read as one.
17. **Comment-posting checks (S-QA-012, -041):** the gate posts its survivors comment as S-DEV-007's readiness check posts its blockers comment. Both are realised by S-DEVOPS-020's `report` job, with the CI job token (S-DEVOPS-018).
18. **Round-2 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, auto-accepted recommendation)*:
    - at least 6 of the 20 `test-gen-unit` golden tasks are survivor-driven (S-QA-049). The decided size of 20 is unchanged;
    - live bug-report precision over the last 20 draft tickets, and characterization share over the last 20 QA PRs, both reported only (S-QA-052).
19. **Legacy deviations decided by the human** (`docs/decisions.md`, 2026-11-21):
    - **Readability judge: dropped** from the generation rows (S-QA-049). The legacy rows used it for readability only, never for correctness, and it gated nothing. Readability is now covered by TR-9 on live PRs, the edit rate (S-GEN-032), the 500-line limit (S-QA-019) and the human's merge. **Revisit trigger:** if the edit rate of merged test PRs exceeds 30% over the last 20 *(starting value)*, or TR-9 findings appear on more than a third of the last 20 reviewed test PRs *(starting value)*, a report-only readability judge is added, calibrated first under S-GEN-042.
    - **Concern-driven mutants: restored** in the gate from the start, alongside tool and response mutation. To fit GEN, drafting is its own eval unit, `mutant-drafter`, with its own eval row, caps and stages (S-GEN-030, -044, -056). It never sees the tests it gates, so generation doesn't grade itself, and `equivalence-filter` applies to its survivors (S-QA-038, -039). Its concern mutants count toward the blocking threshold only from stage 2 (`docs/decisions.md`, 2026-11-21, option A).
20. **Merging stacked test PRs (S-QA-012, -041; `docs/decisions.md`, 2026-11-20, auto-accepted recommendation):** a QA test PR is never merged into a DEV agent branch. It is retargeted to `main` after the product PR lands, and the base check blocks merging into `agent/developer/*` bases. Since round 3 the base check is stricter: it blocks every `agent/*` base, which covers `dev-upkeep` branches too and doesn't contradict the decision. Load, soak and capacity QAS: `verification: monitor`, owner DEVOPS (same entry date).
21. **Healer facts (S-QA-028):** rows x, a, b and e depend on records a script can read, so the script decides them and the model judges only c against d, the one row pair that needs reading the diff and trace. A contradiction defaults to row e, which never heals.
22. **Verdict follow-up (S-QA-009, -031):** a confirmed `qa:product-issue` item already has the defect-ticket fields, so it becomes the defect ticket itself, with no second draft for the human to read. A suspected-issue comment gets its defect ticket only after `verdict:confirmed`, so rejected suspicions create no ticket noise.
23. **Quarantine at 28 days (S-QA-029):** CI stops honouring the entry, rather than failing unrelated PRs, so a stale entry blocks only through the test itself. "Quarantined in the last 28 days" means the test had an entry at any time in that window, read from the quarantine history (S-DEVOPS-030).
24. **Round-3 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, auto-accepted recommendation)*:
    - `mutant-drafter`: at most 5 concerns per gate run (S-QA-039); caps $1 and 5 min per gate run (S-QA-045); 20 golden and 10 promotion tasks, with valid-mutant rate ≥80% and gap recall ≥60% (S-QA-049); demotion when the live valid-mutant rate falls below 80% over the last 100 drafted mutants (S-QA-051, -052);
    - the readability-judge revisit trigger: test-PR edit rate above 30% over the last 20, or TR-9 findings on more than a third of the last 20 reviewed test PRs (item 19).
25. **`mutant-drafter` design (S-QA-039, -049):**
    - **Scoring:** it is scored on whether its mutants are valid and expose a known test gap, so its eval needs no generator. The seeding agent's weak and strong test sets give a scripted oracle for both.
    - **Validation:** script validation keeps a bad mutant from touching tests or unrelated code.
    - **Counting:** at stage 1 its mutants feed feedback without moving the blocking threshold (`docs/decisions.md`, 2026-11-21), because S-GEN-052 lets a stage-1 unit only draft.
    - **Reaching stage 2:** the sample comments of S-QA-039, which the digest references, give it human verdicts, so S-GEN-052's "≥20 verdicts with output precision ≥70%" can be met. A verdict judges whether the mutant is realistic and on its concern, which no script can decide live.
    - **Cap sharing below stage 2:** the chosen option keeps concern mutants to at most 20 of the 50 slots. That keeps the 20-min bound and leaves at least 30 slots for the counted tool mutants. The alternative was to run concern mutants outside the 50 under the same 20-min limit; it was not chosen because it lets concern mutants crowd out counted tool mutants in time rather than in count.
    - **Separation:** keeping it apart from generation follows the round-2 review's point that a generator writing its own mutants would grade itself.
26. **Round-4 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, auto-accepted recommendation)*:
    - at most 20 concern mutants per gate run while `mutant-drafter` is below stage 2 (S-QA-039);
    - a digest sample of 2 drafted concern mutants per gate run for an explicit verdict, at most 4 per area per day, and 1 per area per day from stage 2. The 20 verdicts S-GEN-052 needs arrive after about 10 gate runs, or about 5 days in one area (S-QA-039, -052). Since the GEN catch-up the sample is posted as gate comments that the digest references (item 28); the values are unchanged.
27. **Round-5 value, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, auto-accepted recommendation)*: the strong set of each `mutant-drafter` task kills at least 90% of the task's tool mutants, verified by the seeding agent's script (S-QA-050). Without this, a strong set tuned to the seeds alone would mark realistic, on-concern mutants invalid.
28. **GEN catch-up (2026-12-05: S-GEN-029, -063, -074, -075; S-QA-022, -028, -037, -038, -039, -046, -052, -053):**
    - **Samples as PR comments:** the public digest may hold only counts, references and statuses (S-GEN-063), so the sampled mutants and calls live in gate comments and the digest references them, one item per PR (as S-QA-019 says). The 2026-11-21 sample values are unchanged; only where the content sits moves. Each sampled mutant gets its own comment. Since item 31, a label judges a whole run on a PR or ticket and can't target one comment, so each mutant is judged by a verdict line on its `M-n` ID, as each draft is on its `P-n` (S-QA-018). Sampled calls stay in the survivors comment, which already lists every call.
    - **Sampled-call answers:** a rejection under S-QA-037 usually rejects a generator's `out_of_scope` or `accepted_gap` on a survivor the filter rightly called `not_equivalent`, so scoring it against the filter would inflate the error rate behind the demotion trigger. Hence it scores the filter only on an `equivalent` category, and sampled calls get their own fixed `equivalence <mutant_id>: agree | disagree` form, which also lets the operator say that a `not_equivalent` call is wrong.
    - **Daily cap:** each gate run's `report` job now chooses samples, so it counts the area's day from the gate check runs. A lock would add platform state; instead the digest and the outcome check take only the first samples up to the cap, so the decided cap holds exactly for the digest and the metric, and a race costs at most a comment no one is asked about.
    - **Edited verdict comments are dropped, not read at creation:** the reader's plain comment read returns only the current text, and recovering the original would need edit history that not every code host exposes. Dropping and counting an edited comment keeps every verdict verifiable, and posting a new comment costs the operator one line.
    - **Sample order:** the gate workflow's runs by date are enumerated instead of per-PR check runs, which the code host lists per commit and so can miss runs on superseded commits. The tie-break by check-run ID and entry order gives the `report` count, the digest and the outcome check the same first N.
    - **Valid mutants only:** nothing the harness refuses is posted (S-GEN-029), so the sample is drawn from valid mutants. Drafter output precision then judges realism among valid mutants; invalid ones still lower the live valid-mutant rate (S-QA-052).
    - **Gate-comment authenticity:** gate comments come from the CI app, which also runs PR workflows, and a stamp is public and can be copied into any comment. So the stamped check run, which only `report` jobs write, lists the comment IDs and their fields, and the outcome check reads only from there after S-GEN-074's registry and pinned-ref test. Model text inside a comment can't inject a block, because comment blocks are never parsed.
    - **Refused drafter output:** the gate runs tool mutants only, so a drafter failure never blocks the gate, and the counted tool mutants still apply. The digest's crashed-run count shows it (S-GEN-063).
    - **Spec-fuzzing findings** move from the digest to the check's comment, for the same S-GEN-063 reason; security-class findings go to a private report (S-SEC-011). The fuzzer runs PR code in a tokenless `run` job whose log and artifact may be public, and no QA job can file a private report from it, so the findings travel encrypted through the existing S-DEVOPS-060 hand-off, and the human files the advisory (`docs/decisions.md`, 2026-12-05). The recorder stores the ciphertext and can't redact it, so the `run` job's base-code harness redacts per S-SEC-004 before it encrypts (S-GEN-031; `docs/decisions.md`, 2026-12-05). The store is the outcome store's `private-findings/` prefix: human-only reads, a list-only grant for the triage job's digest count and oldest age, retention until the human files and deletes (S-GEN-010, S-DATA-007; S-DEVOPS-059). DEVOPS realises the round-8 follow-up in S-DEVOPS-031 and -060: the `security_finding` hand-off type, a narrow `record` job validating against the staff-qa findings schema, vault policy rows of their own for the fuzzing workflows (derived from the fuzzing check's registry row, the same-repo fallback file included), which mint only the hand-off key and the `private-findings/` write and never the ledger writer, nothing handed off for a run with no security-class finding, the ciphertext always as its own artifact relayed by reference, a 10 MB blob cap that the harness keeps at the source (findings first, raw output cut, the cut stated in the count) and a 1-day ciphertext artifact retention *(starting values, `docs/decisions.md`, 2026-12-05; DEVOPS Assumptions item 36)*.
29. **Code lists (S-QA-055, OD-GEN-11):**
    - **Where:** the lists are long and only scripts read them, so they sit in a section no pack loads; the Mutation pack is the tightest (item 2). Agents get the codes they emit as schema enums. Only the severity and classification definitions sit in S-QA-044, because `reviewer/tests` has to apply them. The `reviewer/tests` list ships in staff-review, whose harness validates that agent's output, as BA, ARCH, DEV and DEVOPS do for their reviewer lists.
    - **Pointing, not copying:** TR IDs, the S-QA-040 flag items, the S-QA-028/-038/-039 refusal points and the S-BA-048 kinds are already enumerated, so each code maps one to one onto an existing item. The `<group>.<item>` form keeps QA's own check and refusal codes unique if the QA checks are later split into more check runs. Where QA runs the same check as DEV (S-DEV-021's file checks, the reviewer output caps), it reuses S-DEV-046's code, so the report counts one failure under one code across roles.
    - **Severity and classification:** S-QA-044 keeps three severities, as BA does (S-BA-032; BA Assumption 20 relies on it), with a verdict rule shaped like S-DEV-031's so `verdict_severity_mismatch` applies. `source` is kept apart from `defect`, so the report can tell test mistakes from source problems, which only the human resolves (S-QA-015, -031).
    - **Questions** (`docs/decisions.md`, 2026-12-05: QA question answers, option A, refined by the common question form for every role): the common block and answer rule, with QA's four kinds and no option codes. `Q-n` IDs assigned by the write stage, plus the rule that an answer line and a verdict-form line are never read as each other, keep an operator's answer on a test PR from being read as a mutant sign-off (G12). S-QA-042's printed flag-ID form and S-QA-036's gate-assigned tool mutant IDs close the namespace for every ID QA prints.
    - **`signoff` codes (S-GEN-075):** only the S-QA-040 items that a sign-off clears are marked, so an expected flag counts toward the flag rate and never becomes a lesson or seeding class. Quarantine entries are flagged diffs (S-QA-029), so a new entry needed its own code, `quarantine.entry_added`; the other quarantine codes block.
    - **No new numbers:** the option labels `a` to `d` follow S-BA-014's 2–4 options.
30. **Tracing in the work sandbox (S-QA-017, S-SEC-012; `docs/decisions.md`, 2026-12-08):**
    - **`work` agents stay untraced for now:** `test-gen-*`, `ci-healer` and `exploratory` execute commands in `work`, so they can export only under case 2 of S-GEN-020's tracing checks (SEC Assumptions item 7, S-DEVOPS-024). Until case 2 exists, their runs stay untraced even with `AGENT_TRACING` on, as DEV Assumptions item 24 says for the Developer. The collector is the only egress tracing adds to S-QA-017; the sandbox never holds a store credential (S-DEVOPS-024). The gate's `run` job never exports (S-DEVOPS-024).
    - **Token-less units:** `mutant-drafter` and `equivalence-filter` run in `tokenless`, where S-DEVOPS-024 allows case 1 for a live agent, with the store key only in the OTLP header. "No token" in S-QA-002, -014 and -039 means no identity or write token, as S-QA-038 says, so it stays true.
    - **Budget:** the always-loaded part didn't grow (item 2). No new number.
31. **GEN verdict catch-up (general rounds 41–43; `docs/decisions.md`, 2026-12-10; S-QA-009, -011, -013, -015, -018, -019, -031, -036, -039, -044, -051 to -053, -055):**
    - **Defect items on the requirement's ticket (S-QA-011):** BA counts requirement-defect items per requirement ticket (S-BA-048, -054), and DEV and ARCH post there too. An item posted on a failure item or a product PR, where a QA run happened to start, would never reach BA's count, and its `D-n` would number on the wrong ticket.
    - **Lines, not labels, for items beside others:** a label now judges a whole run: on an agent PR the run of the identity owning the branch, which on a DEV agent PR is the Developer's, never QA's; elsewhere the run of the latest working-agent post (S-GEN-071). So each QA output that needs its own verdict and shares a PR or ticket with others (suspected issues, stage-1 drafts, sampled mutants) is a numbered item judged by a verdict line. Items that are their own ticket (failure items, draft defect tickets) keep labels, because the ticket body's block names the run.
    - **Prefixes:** `D-n` and `P-n` come from the set the five role loops share (owners S-BA-048 and S-DEVOPS-014), one sequence per PR or ticket across roles. QA adds two kinds: `SI-n` for suspected issues and `M-n` for mutants. Neither is used elsewhere in `docs/`, and neither can be read as `D-`, `DR-`, `P-`, `Q-`, `R-` or `QAS-` IDs, a derived finding ID or a `<group>.<hash>` flag ID. Failure items need no prefix, since each is its own ticket.
    - **The gate numbers mutants:** an ID unique per PR needs base code that sees the PR's earlier gate runs, so the gate numbers tool and drafted mutants alike from its stamped check runs. The drafter's `mutant_id` stays a handle inside its output, so `drafter.id_reserved` no longer guards anything; it is retired and stays listed (S-QA-055).
    - **Recurring mutants keep their `M-n` (S-QA-055):** the alternative, verdicts that hold only for the run they cite, would make the operator sign off the same equivalent mutant again on every gate run of a blocking test PR. The key follows S-QA-042's flag IDs and S-ARCH-053's voiding: a sign-off survives a rerun and a rebase, and a push that changes the enclosing function or block voids it, because equivalence depends on the code around the mutation. The key includes that function or block, because file plus mutation alone would give two identical mutations in one file the same `M-n`, even in one run, so one sign-off could drop an unseen survivor from a blocking gate. For the same reason any ambiguous match, in the run or among earlier IDs, takes a new number and carries no verdict. A carried sign-off counts only while the current call is still `equivalent`, so a filter that changes its mind puts the mutant back before the human. Per-call and per-sample scores still go only to the entry a line resolves to, so a carried sign-off never scores the filter twice.
    - **Label records only for QA runs (S-QA-031, -052):** S-GEN-071 judges the latest working-agent post of any kind, so a later post can move a ticket's judged run to another QA run or to another role. QA cites that rule rather than narrowing it, and counts a label only toward the agent whose run it judged. Requiring verdict-triggered runs to post no block would break S-GEN-074's block on every write-stage comment; the operator labels before the follow-up starts, so the loss is small.
    - **Digest entries without checkboxes (S-QA-019):** a tick judges by the label rules on the referenced item (S-GEN-071), which on a DEV agent PR is the Developer's run, so QA entries for items on agent PRs carry none. S-GEN-063 now states that rule for every role, and S-QA-019 cites it.
    - **Sample verdicts read by the QA check:** gate comments come from the CI app and their blocks are never trusted (item 28), so the recorder can't take the judged run from them. The outcome check resolves `M-n` lines against the stamped entries and writes the sample records that drafter output precision reads. The recorder resolves the same lines to no staff comment and counts them under their own source, `qa_gate_sample` (S-GEN-071, S-DEVOPS-060).
    - **`source-wrong` as a line on suspected issues:** a code host may not label one comment, and a PR label would judge the PR's run, so on a suspected issue `qa:source-wrong` becomes a role-defined line form (S-GEN-071). It isn't a verdict value, so it never judges the item. Before, a `source_wrong` outcome counted as an unconfirmed verdict in suspected-issue precision; now only a verdict line judges the item (S-GEN-032). Failure items keep the label. The BA stale-rule check reads the line (S-BA-025).
    - **Verdict values come from the recorder:** the outcome check stops copying label values, and the ops stage job joins the verdict updates, so withdrawals and the latest-line rule live only in S-GEN-071. The poll's lag of about a day only delays when a verdict shows (`docs/decisions.md`, 2026-12-10).
    - **Triggers:** starting a run never waits for the poll (S-GEN-071). A withdrawal starts nothing, because undoing a drafted defect ticket or requirement-defect item automatically would turn a misclick into lost work; the human undoes it. A later line with another value is a new verdict event and starts that value's action.
    - **Full windows:** S-GEN-032's short-window rule covers every windowed rate or precision a trigger or switch uses (`docs/decisions.md`, 2026-12-10, the later of the two entries), so QA cites it rather than stating its own (S-QA-052). It covers the equivalence error rate, which counts QA's explicit forms rather than S-GEN-071 verdicts, the live valid-mutant rate and generated-test flakiness, so every QA demotion trigger and the stage-3 metrics act on full windows.
    - **Joins and skips (S-QA-053):** a merged QA PR is attributed to the run its merge verdict judges, and verdict lines join on the comment they resolve to, as DEV, ARCH and DEVOPS do, so QA's outcome records and the recorder's verdict records name the same run and item. Skips and drops go out as per-source counts in the outcome-check `ops_event`, so the digest can show them without item references.
    - **Turn limit:** the 80-turn limit of the QA test-generation workflow (`docs/decisions.md`, 2026-12-10) is a build value. S-QA-045's cost and time caps stay the real stops, unchanged.
    - **No new number** is proposed.
32. **Task success for pass^1 and pass^k (S-QA-049, OD-GEN-13; `docs/decisions.md`, 2026-12-10):**
    - **Existing criteria only:** each criterion is a per-task reading of a gated metric already in the row, plus the row's hard limits, as GEN's default asks. No metric or threshold is added, and pass^k gates nothing (S-GEN-035).
    - **Rates with several items per task** *(starting value, `docs/decisions.md`, 2026-12-10, auto-accepted recommendation)*: GEN's default needs a per-task criterion, and the rows give none for kill rate, valid-mutant rate or a charter's several seeds. Reusing the row's own threshold keeps a task's bar equal to the agent's promotion bar. "Every item", as DEV uses for acceptance tests and traps, would put a 60% kill-rate agent's pass^1 near zero and say nothing. With one seed per task, recall reads as "the seed is detected".
    - **Left out:** the exploratory false-positive rate, as GEN's default leaves out set-level ratios; it still gates through the pooled score. Both are ratios over the agent's own output, but the valid-mutant rate is read per task because the decision names it, and a task with no valid mutant already fails gap recall, so its rate is never undefined in a trial that could succeed. A charter may raise no ticket, so its false-positive share is undefined per task.
    - **`reviewer/tests`** keeps GEN's default, as `reviewer/code` does (S-DEV-036), because its row is S-GEN-045's.
    - **No other eval row:** spec fuzzing (S-QA-022) and the mutation gate (S-QA-036) are checks, not agents, so they have no golden tasks.
    - **Budget:** the Eval rows section and the closing sections are in no pack (S-QA-020), so the item 2 figures are unchanged.
33. **Work-sizing follow-up (OD-GEN-14 and OD-DEVOPS-7, QA parts; `docs/decisions.md`, 2026-12-11 and 2026-12-12; S-QA-013, -019, -031, -044, -046, -055 to -058):**
    - **No planned pieces** (`docs/decisions.md`, 2026-12-12, auto-accepted recommendation, option (a)): a test PR's scope is the product PR's, which the planner already sized as a slice for the Developer. What test generation does on it (survivor tests, `other-layer` ACs, `implements[]` elements) is known only from the PR's block and the gate (S-QA-012), so a plan step would have to predict it. Planned QA steps would also make each plan's done state and seam check wait for advisory test PRs, and a test PR based on an unmerged slice's branch can't follow the router's default start on merge. The router's size check (S-GEN-060) gives QA what sizing needs without the planner.
    - **Operator split against `main`:** a split dispatched on a product PR's branch would give two test PRs for one product PR and layer, which S-QA-013's "superseded" rule closes. Generating after the merge is the existing test-gap path (S-QA-012). The cost is that such tests don't run on the product PR's build first; that happens only when a planned slice is still too big for test generation, which the digest shows.
    - **No size limit and no new number:** S-GEN-078 lets limits that runs come near or that stop work drive sizing. No QA run has been measured against a size yet, and the input caps plus the router's check already refuse an oversized start. The coverage record and `oversized` drops will show if one is needed.
    - **No state comment:** as for DEVOPS (S-DEVOPS-066), each QA run covers one PR, item, session or gate run, so no QA thread grows the way an intake does.
    - **Thread reads (OD-QA-5, closed by S-DEVOPS-064):** QA runs read the body, operator comments and staff blocks, not whole threads, the form the Developer reads (S-DEV-047), so DEVOPS counts both in its `bounded` mode. QA uses that mode without the re-ask addend, which counts the question blocks the Developer's fetch step adds from a chain's earlier tickets: QA moves no work by a `continues` link, so it re-asks nothing (S-QA-057). Counting the whole thread would drop `exploratory` sessions on long requirement tickets, the threads S-GEN-082 was made for, though the session reads little more than its charter, which is why the charter now sits in its comment's block (S-QA-033).
    - **Edges of the split path:** survivor work can't be split by ID after a merge, because `M-n` numbers belong to the PR's gate runs, so a dropped unit-survivor start goes to the human. The nightly finding leaves out targets an open QA test PR covers, so split pieces in review aren't re-dispatched every night. The 5 concerns per gate run stay a check cap (S-QA-039), because the router never starts the gate's units and `limit_unreadable` can't apply to them; their `cap_hit` reuses each unit's existing fallback.
    - **Mocks are measured:** not every mock comes from a declared generator; agents write and re-record them. Leaving them out of the measure would hide agent-written files from the review. A large re-record can push a review over its per-file patch cut, so that review is dropped `oversized` and the human reviews the PR, as when the reviewer is off. S-QA-019's 500 lines still leave mocks out, because that limit bounds review effort on test logic, not input size.
    - **`read[]`:** the form follows S-DEVOPS-048's for `reviewer/pipeline`: whole changed files at the head, cited sources at the commit read. No QA gate relies on the advisory review, so no gate checks it, as DEVOPS decided too.
    - **Latest-post rule:** state and plan comments carry blocks, so S-QA-031's "block-bearing post" became "working-agent post", S-GEN-071's term, with the skip named. S-QA-019 now cites S-GEN-063's cases instead of restating the latest-post condition, which would need the skip too.
    - **Budget:** the new section is in no pack. Net, the always-loaded part shrank by 180 characters, so every pack gained headroom; the tightest then had 285 (item 2).
34. **DEVOPS clean-up (2026-12-12; S-QA-013, -019, -053, -057; S-DEVOPS-017, -021, -064):**
    - **Dispatch scope:** S-QA-013 names the `scope[]` input and the whole-dispatch `class` drop, because an operator reads S-QA-013 to dispatch, and a partly started split would leave the rest unasked for. S-QA-057 cites the format check and the size check.
    - **Parser:** the outcome check reads `verdict M-n` lines with staff-core's parser (S-DEVOPS-021), so they parse as the recorder's lines do. S-QA-053's own mutant forms keep their patterns, as S-DEVOPS-021 lists.
    - **PR size** (`docs/decisions.md`, 2026-12-12): S-QA-019's 500 lines is the backstop the decision keeps. A product PR's test PR follows a slice already sized to one behaviour (S-QA-024). A nightly or gap test PR covers one area and layer's findings, each test citing its source. QA adds no size limit until observed use shows one (S-GEN-078, S-QA-057). No new number.
    - **Budget:** 167 characters entered the always-loaded part, all in S-QA-013 and S-QA-019; the rest sits in sections no pack loads. Every pack stays under the cap, the tightest by 118 (item 2).

## Open dependencies

OD-QA-1 to -5 are closed by the DevOps strategy, as mapped in its closure table.

- **OD-QA-1 (DevOps): closed.** Environments: S-DEVOPS-026, -027. Mutation tooling and runs: S-DEVOPS-032. Quarantine, contract and fuzzing jobs: S-DEVOPS-031. What it asked for:
  - an isolated environment per run from a pinned digest (S-TESTAB-002, -003), with seeding, isolation, per-run reset and per-role test accounts (S-TESTAB-004), for generation, healer re-runs, out-of-process gate runs and sessions;
  - the mutation tools per stack, response mutation through interception or a proxy, and the gate, guard and nightly runs within their caps (S-QA-036);
  - the nightly quarantine job, the nightly contract run (S-QA-023) and the spec-fuzzing job (S-QA-022).
- **OD-QA-2 (DevOps): closed** by S-DEVOPS-024 (the `work` and `tokenless` variants) and S-DEVOPS-032 (gate jobs, patch validation and application). It asked for the QA work sandbox (S-QA-017): the fetch step, the S-GEN-066 job with test-environment egress and browser tooling, the hand-off; and the gate-launched `mutant-drafter` and `equivalence-filter` jobs without test credentials, plus the gate's patch validation and sandboxed application of concern mutants (S-QA-038, -039).
- **OD-QA-3 (DevOps): closed.** QA checks and the comment token: S-DEVOPS-020. `qa:*` routing: S-DEVOPS-017. Tracker reads: S-DEVOPS-021. S-ARCH-054 routing and artifacts: S-DEVOPS-017, -031. Tokens: S-DEVOPS-018. Push rulesets: S-DEVOPS-019. Quarantine past 28 days: S-DEVOPS-031. What it asked for:
  - the QA checks as required checks under OD-SEC-2, with the token for the gate's and intake check's comments and dispatches;
  - tracker webhook routing for the `qa:*` labels with the S-QA-013 event classes and the operator actor check; read-only tracker access for the checks, for failure items, verdicts and `qa:source-wrong`;
  - routing the S-ARCH-054 dispatch to QA, and access to the DEV implementation matrix, the ARCH drift report and the trace matrices as CI artifacts;
  - per-job tokens without the workflow-file permission (S-QA-003), and per-identity push rulesets that limit staff-qa to `agent/test-gen-*/**`, `agent/ci-healer/**` and `agent/exploratory/**`;
  - CI that stops honouring a quarantine entry past 28 days (S-QA-029).
- **OD-QA-4 (DevOps): closed** by S-DEVOPS-030. It asked for a per-test result history keyed by test ID v1, with retries, outcome and build digest per run, plus quarantine history, kept for at least the 30-day reference window and readable by QA fetch steps, checks and the healer's fact script (S-QA-027, -028).
- **OD-QA-5 (DevOps): closed.** Bounded count: S-DEVOPS-064. `test-gen-<layer>` dispatch with format-checked targets as `scope[]`: S-DEVOPS-017, -064. It asked for, from the work-sizing follow-up (S-QA-057):
  - **thread count:** for a QA start, the router counts only the ticket's or PR's body, operator comments and staff comments' blocks, the count OD-DEV-5 asked for the Developer, so one count mode serves both. QA posts no state comment (S-QA-058), so a whole-thread count could drop an `exploratory` session or a `ci-healer` run on a long ticket `oversized` though it reads little of it. QA takes the mode without DEV's re-ask addend (S-QA-057);
  - **dispatch:** routing for the operator's `test-gen-<layer>` dispatch for an area and layer with target IDs or, for the unit layer, module paths (S-QA-013, -057), format-checked as the piece's scope.

## Open questions

None needs an answer now. The open ones each have a recommended option:
- [x] Does test generation take pieces from an approved plan (S-QA-058; OD-GEN-14)? (a): no QA agent takes planned pieces; the router's size check applies to every QA start, and the operator splits an oversized one by target IDs (`docs/decisions.md`, 2026-12-12, auto-accepted recommendation; S-QA-057, Assumptions item 33).
- [x] For pass^1 and pass^k, when does a task meet a gated rate with several items in it (kill rate, valid-mutant rate, a charter's seeds; S-QA-049)? (a): the task's own rate meets the row's stage 1→2 threshold (`docs/decisions.md`, 2026-12-10, auto-accepted recommendation; Assumptions item 32).
- [x] Do concern mutants count toward the blocking ≥60% threshold before `mutant-drafter` reaches stage 2? No: they run in every gate run from day one and feed generator feedback and the decision summary, and count only from stage 2 (`docs/decisions.md`, 2026-11-21, option A; S-QA-039).
- [x] Concern-driven mutants: restored in the gate (`docs/decisions.md`, 2026-11-21; S-QA-039).
- [ ] Do concern mutants and traffic mutation find different weaknesses? This carries over from the legacy doc, and the nightly per-source kill rates answer it (S-QA-039).
- [x] Who covers load, soak and capacity QAS (S-QA-023)? `verification: monitor`, owner DEVOPS (`docs/decisions.md`, 2026-11-20). ARCH carries the rule in S-ARCH-009 and AR-8 (S-ARCH-032).
- [x] How are stacked test PRs merged? Never into a DEV agent branch; they are retargeted to `main` after the product PR lands (`docs/decisions.md`, 2026-11-20; S-QA-012).
- [ ] Should DEV's PR block carry the flaky tests of S-DEV-042 as a structured `flaky[]` field? **Recommended: yes.** Until it does, the healer reads the decision summary's flaky list as an untrusted hint and verifies it by re-running (S-QA-029).
- [x] The shared/security question on repro steps: answered by S-QA-011's structured `repro[]` of bounded fields, and closed in shared/security with a pointer to S-QA-011.
