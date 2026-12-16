# Developer Strategy (DEV)

Updated Dec 16, 2026

## Purpose and scope

This doc covers how product code is written, reviewed and kept healthy when one human works with agent staff. DEV comes after BA and ARCH (`docs/decisions.md`, 2026-11-20). It consumes ready ACs and accepted ADRs and approved interface versions, and produces code that DEVOPS deploys and QA tests. It is product-agnostic and stack-agnostic (S-GEN-002).

It honours the common set in S-GEN-064, plus S-GEN-019. GEN, shared/, BA and ARCH decisions are referenced by ID, never restated.

The part under "On-demand reference" is not always loaded (S-DEV-026). Markers: *(starting value)* means accepted in `docs/decisions.md`; Assumptions items 1, 14, 27 and 31 list them. No *(proposed)* value is open. Named tools are examples.

## Ownership and agents

- **S-DEV-001** Ownership split:
  - **The human decides** what is built and when (S-DEV-006 labels), every merge (S-GEN-003), business rules (through BA), every change to an ADR constraint, boundary or interface (through ARCH), sign-offs on flagged diffs, dependency additions and upgrades (S-SEC-009), and the answers to the Developer's stop questions (S-DEV-008).
  - **Agents** build approved tickets, fix confirmed defects, write the unit tests DEV owns (S-DEV-014), make mechanical upkeep changes, review code and answer review feedback.

  No agent sets or applies anything human-owned (S-DEV-025). *Depends on:* S-GEN-001, S-GEN-003, S-SEC-009, S-DEV-008, S-DEV-025.
- **S-DEV-002** Agents and checks, in staff-engineering (S-GEN-014):
  - **Developer:** builds approved tickets, fixes confirmed defects and the code side of drift (S-ARCH-028), and writes DEV unit tests. It doesn't audit tickets; `reviewer/ticket` does (S-BA-065).
  - **`dev-upkeep`:** changes with no intended behaviour change: formatter and linter autofixes, codemod-driven deprecation migrations, and dependency patch and minor bumps. It is separate from the Developer because its trigger (a schedule, not a ticket), its eval (behaviour preservation on scripted tasks) and its stage-3 lane all differ, as for `arch-upkeep` (S-ARCH-002).
  - **`reviewer/code`:** the `code` artifact type of the shared reviewer. This doc owns its checklist (S-DEV-031).

  Not DEV agents: conformance (S-ARCH-027) and the DEV checks (S-DEV-027) are scripts; unit-test generation, the mutation gate and the CI healer are QA's (OD-DEV-2). Drift repairs change behaviour or structure, so they go to the Developer, not `dev-upkeep`. *Depends on:* S-GEN-014, S-GEN-030, S-BA-065, S-ARCH-002, S-ARCH-027, S-ARCH-028, OD-DEV-2.
- **S-DEV-003** Identities. The Developer and `dev-upkeep` run as the staff-engineering identity, `reviewer/code` as staff-review (S-GEN-026). All three use the two-stage split (S-SEC-002) with the schemas in S-DEV-021, and the Developer and `dev-upkeep` work in the sandbox of S-DEV-042. Branches are `agent/developer/*` and `agent/dev-upkeep/*`, under the prefix lint of S-ARCH-003. Their per-job tokens carry no workflow-file permission (S-SEC-006, S-DEVOPS-018). *Depends on:* S-GEN-026, S-SEC-002, S-SEC-006, S-SEC-008, S-ARCH-003, S-DEV-042, S-DEVOPS-018.

## Code map and path scope

- **S-DEV-004** Code map (closes the artifact-path part of OD-GEN-2 for DEV). The human declares DEV's paths and per-stack patterns in `.staff/code.yml`, listed in the product contract (S-GEN-017), which only the human edits (S-GEN-025). The schema ships in staff-engineering `schemas/`. Per area:
  - `source`, `unit_tests` and `generated`: path globs;
  - `protected`: security-sensitive globs, at least authentication, authorisation, cryptography, secret handling, permission config and data migrations;
  - `dependency_files`: manifests, and `lockfiles` among them;
  - `verification_config`: lint, formatter, type-check, coverage, mutation and test-runner configs; optional `test_runner_config`, its runner subset (S-DEV-036);
  - `guard_patterns`: per stack, line patterns marking test declarations (`test_decl`), assertions, skip and expected-failure markers, authorisation checks, validations, permission denies, lint suppressions and testability markers (S-DEV-013);
  - `test_list`: per stack, the test runner's list or collect command (S-DEV-045);
  - `work_commands`: the fixed commands the Developer may start during its run (S-DEV-052);
  - `generators`: `{generator_id, version, command, inputs, outputs}` for committed generated code (S-DEV-043);
  - `interface_source`: the command that generates the implemented interface from code, or `none` (S-DEV-012);
  - `upkeep_tools`: formatters, linter autofixes and codemods, each `{tool_id, kind, version, command}`.

  DEV checks read it from the base branch, so a PR can't change the rules it is checked against. Without an entry for its area, a DEV read stage fails closed and the digest lists the gap. The one exception is `dev:bootstrap` (S-DEV-006).

  **Generated paths** (S-GEN-078): `generated`, the `generators` outputs and `lockfiles`. The size measure, S-DEV-010's line count and `reviewer/code`'s input take them only as a summary (path, size, generator). *Depends on:* S-GEN-017, S-GEN-025, S-GEN-063, S-GEN-078, S-DEV-036, S-DEV-052, OD-GEN-2.
- **S-DEV-005** Path scope (closes the agent-scope part of OD-GEN-2 for DEV). The scope lint (G2) enforces it by branch prefix (S-ARCH-003), and fails a DEV commit without a `Staff-Run-Id` trailer (S-GEN-029).

  | Agent | Writes | Never writes |
  | --- | --- | --- |
  | Developer | The area's `source` and `unit_tests` globs. `protected`, `dependency_files` and `verification_config` only under the flags in S-DEV-018. `generated` only as `generators` output (S-DEV-043) | `generated` by hand; `architecture/**`; `requirements/**`; `knowledge/**`; `.staff/**`, `.github/**` and CI or pipeline paths (DEVOPS); `AGENTS.md`; tests outside `unit_tests` (QA) |
  | `dev-upkeep` | Files changed by an `upkeep_tools` run; `dependency_files`; the call sites a bump or migration needs | As the Developer, plus `protected`: a change there becomes a draft Developer ticket |
  | `reviewer/code` | No paths: comments, private reports and the label `dev:not-ready` | Any path |

  *Depends on:* S-GEN-020, S-GEN-025, S-GEN-029, S-ARCH-003, S-ARCH-035, S-DEV-004, S-DEV-018, S-DEV-043, OD-GEN-2.

## Inputs and readiness

- **S-DEV-006** Triggers (closes OD-GEN-1 for DEV). The event classes are those of S-BA-034: operator events, staff-app PR events (which may trigger only `reviewer/code`), and check and schedule events. The end of a ticket review is a check event. Everything else is dropped.

  | Agent | Starts when |
  | --- | --- |
  | Developer | **Build:** a build ticket (S-DEV-047) passes its start gate, on one of the events S-DEV-051 lists. **Other work:** an operator applies `dev:implement` to a technical ticket driven by an operator comment (`kind: refactor`), or `dev:fix` to a defect ticket or an ARCH drift work ticket (S-ARCH-028). An operator reviews a Developer PR, answers on it or its ticket, or a required check fails on the PR, for at most 3 fix-up runs per PR *(starting value)*; then the digest lists it. A build-plan seam finding is confirmed (S-DEV-047). An operator dispatches `dev:bootstrap` for an area: it drafts that area's `.staff/code.yml` entry as a comment for the human to commit, showing per pattern its match count and sample lines from the area's code |
  | `dev-upkeep` | A weekly run per area *(starting value)*; its fetch step ends the run without a model call when the area's lint, deprecation or dependency report (S-DEVOPS-031) has no new items. An operator dispatches `dev:upkeep` with a target, or reviews its PR |
  | `reviewer/code` | A Developer or `dev-upkeep` PR becomes ready for review, or its review is re-requested. An operator applies `dev:review` to a human PR, or to a ticket holding a Developer stage-1 draft |

  **Slicing event** (S-GEN-080), in list mode only (S-GEN-084): `dev:implement` on a ticket that links ACs and that no list names, or that ticket turning ready (S-DEV-007), starts the ticket writer, never the Developer.

  **Starts go through the router** (S-DEVOPS-017): `dev:upkeep` and `dev:bootstrap` are its operator dispatches, and the weekly `dev-upkeep` run its schedule event. Each run joins its area's concurrency group there (S-GEN-060). *Depends on:* S-GEN-005, S-GEN-060, S-GEN-080, S-GEN-084, S-GEN-085, S-BA-034, S-ARCH-028, S-DEV-007, S-DEV-047, S-DEV-051, S-DEVOPS-017, S-DEVOPS-031, OD-GEN-1, OD-DEV-6.
- **S-DEV-007** Readiness check (closes the trigger parts of OD-BA-2 and OD-BA-3 for DEV, and OD-ARCH-1's wait on design). A script, run before every Developer read stage and in the contract check (S-DEV-010), on the BA and ARCH trace matrices of the latest `main` run. A ticket that links ACs is `ready` only when:
  - every linked AC is ready (S-BA-019);
  - the design status of every linked REQ is not `pending` (S-ARCH-015, S-ARCH-030);
  - every interface version the ticket names or the PR declares is approved or deprecated (S-ARCH-011).

  Otherwise it is `waiting`, and the check names the blockers in one comment. The ticket review leaves these conditions to this check (S-BA-065), and `go ahead` releases none of them (S-DEV-051). So a design not yet accepted always holds the build, as the ready gate relies on (S-BA-017). A nightly re-run re-evaluates open tickets (S-DEV-051). Design status waits for the design plan to be done (S-ARCH-015), so a ticket turns ready up to a day after the last design merge (S-DEVOPS-031). A `dev:fix` target must be a ready AC, an active rule, an element of an approved or deprecated version, or an ADR-n/C-k of an accepted ADR. A `kind: refactor` ticket needs a driver comment from an operator, and its PR declares no AC. An open Developer PR whose declared ACs stop being ready fails its next contract-check run and goes to the digest. *Depends on:* S-BA-017, S-BA-019, S-BA-021, S-BA-065, S-ARCH-011, S-ARCH-015, S-ARCH-030, S-DEV-051, S-DEVOPS-031, OD-BA-2, OD-BA-3, OD-ARCH-1.
- **S-DEV-008** The Developer builds, and stops only when it can't (`docs/decisions.md`, 2026-12-16; closes the DEV parts of OD-BA-3 and OD-ARCH-1 on problems found while building).
  - **Stop rule,** S-BA-066's `blocker` conditions: it stops on an AC only when building it would force it to invent product behaviour, to change an accepted design or approved interface, or to satisfy two statements that demand opposite results. Adding an interface element, a component dependency or a store that the accepted design doesn't allow is such a change. It then changes nothing for that AC, asks one question (ACs stopped by the same thing share it), and builds the ticket's other ACs.
  - **Never a reason to stop:** code that doesn't exist yet, which it writes; unclear wording or a missing edge case, which it builds as written and names in `assumptions[]`, so the summary says so; a choice of how to build, which is its own within the accepted design (S-GEN-084).
  - **The question** goes to the operator, on the ticket or, in a fix-up, on its PR, in the S-BA-014 form. Its `kind` is the condition: `invents_behaviour`, `changes_design` or `conflict`. An answer that chooses between readings of existing sources is an operator decision for that ticket, and the Developer builds by it. One that adds product behaviour, or changes a design or interface, has to change the source first: the operator sends the problem on (a defect line, S-BA-048; `arch:design`, S-ARCH-015; `/plan build`, S-GEN-084), and the AC waits. Silence never decides.
  - **Too big:** once it has read the code, it may find that the ticket won't fit one PR (S-DEV-010). It then changes nothing and reports `too_big`: groups of AC IDs that belong together, each with its estimated changed lines, and no prose. S-GEN-084 sets who splits the ticket and what lets it start again.
  - **Design requests** (`DR-n`) are raised by other roles only, in the form S-DEV-046 gives.

  *Depends on:* S-GEN-084, S-BA-014, S-BA-015, S-BA-048, S-BA-066, S-ARCH-007, S-ARCH-015, S-ARCH-027, S-DEV-010, S-DEV-046, OD-BA-3, OD-ARCH-1.

## Product PR contract

- **S-DEV-009** PR declaration (closes OD-BA-2's declaration, and OD-ARCH-1's `implements` and `check: review` parts). Every DEV agent PR opens with its decision summary (S-DEV-024), then a block in the product-PR schema (staff-engineering `schemas/`):
  - `kind`: `feature`, `fix`, `drift`, `refactor` or `upkeep`; `ticket`; a build's `ticket_version`; and a planned piece's `plan_ref` (S-DEV-047);
  - `implements_acs[] {ac, part: full | partial}` (REQ-n/AC-m). Required for `feature`. A `full` declaration feeds the implementation status of S-DEV-044, not the PR merge itself;
  - `left_out_acs[]`: the ticket's ACs the run stopped on (S-DEV-008), which the write stage fills from its questions;
  - `implements[]`: IF-n@x.y.z (S-ARCH-021);
  - `fixes {ticket, target}`: for `fix` and `drift`. The target is an AC, R-ID, IF element or ADR-n/C-k;
  - `constraints[] {id, disposition: conform | n/a, reason}`: every `check: review` constraint (S-ARCH-026) of the accepted ADRs that the touched components cite;
  - `untested_acs[] {ac, reason: other-layer | not-unit-observable}`; `not_unit_observable {target, test_gap}` for a `fix`; `characterization[]` (test IDs, S-DEV-045);
  - `dependencies[] {name, from, to, reason}` and `flags[] {flag_id, reason}`.

  `refactor` and `upkeep` PRs declare no AC and change no assertion, except as S-DEV-018 allows. Human PRs may carry the block, which then counts the same way. *Depends on:* S-GEN-022, S-ARCH-021, S-ARCH-026, S-BA-023, S-DEV-008, S-DEV-018, S-DEV-024, S-DEV-044, S-DEV-045, S-DEV-047, OD-BA-2, OD-ARCH-1.
- **S-DEV-010** PR contract check, a script (S-DEV-027). It fails a DEV agent PR (`agent/developer/*`, `agent/dev-upkeep/*`) that:
  - doesn't open with the decision summary and a schema-valid block, or has a prose field over 2,000 characters (S-SEC-002);
  - covers more than one ticket or area (S-GEN-060); builds a ticket that changed since (S-DEV-047); declares an AC its ticket doesn't link, or more ACs than `developer.acs_per_slice` (S-DEV-048); has a ticket AC that isn't in exactly one of `implements_acs` and `left_out_acs`; or changes more than 1,000 lines (`docs/decisions.md`, 2026-12-16), not counting generated paths (S-DEV-004) and lane-eligible tool output (S-DEV-030). A PR is one behaviour, about 300 to 400 changed lines (`docs/decisions.md`, 2026-12-12; S-GEN-078): the AC limit aims at it before the run, and the line cap is the backstop. A ticket that turns out larger goes back to be split (S-DEV-008, Too big);
  - declares an ID that doesn't exist, or an AC or version that fails the readiness check (S-DEV-007);
  - is a `fix` without a passing regression-test check (S-DEV-029), unless `not_unit_observable` names the target and the test gap for QA (S-DEV-017). That declaration is a flagged diff (S-DEV-018);
  - is a `drift` PR whose conformance finding (S-ARCH-027) still fires on the head.

  The scope lint covers the never-write paths and the trailer (S-DEV-005). `kind: upkeep` PRs get no QA intake check or mutation gate (S-QA-012). *Depends on:* S-GEN-060, S-GEN-078, S-SEC-002, S-ARCH-027, S-DEV-004, S-DEV-005, S-DEV-007, S-DEV-008, S-DEV-017, S-DEV-018, S-DEV-027, S-DEV-029, S-DEV-030, S-DEV-047, S-DEV-048, S-QA-012.

## Code quality and conformance

- **S-DEV-011** Implementation sources. The Developer implements against approved and deprecated interface versions, each for its own version (S-ARCH-021), and against the chosen-option constraints of accepted ADRs that the touched components cite (S-ARCH-004). Code follows `AGENTS.md` for its stack (S-GEN-002). A conformance failure (S-ARCH-027) is fixed in the code; where only a design change could fix it, the stop rule applies (S-DEV-008). *Depends on:* S-GEN-002, S-ARCH-004, S-ARCH-021, S-ARCH-027, S-DEV-008.
- **S-DEV-013** Testability in code (closes OD-TESTAB-3, and the S-ARCH-025 part of OD-ARCH-1). New or changed code in a component provides that component's `provided` items of S-ARCH-025, and no PR lets an existing item regress. DEV adds these rules:
  - operation, error and event names come from the approved spec, never ad hoc strings (S-TESTAB-005);
  - every new entry point propagates the correlation ID to logs, traces and outgoing calls (S-TESTAB-007);
  - flags, the clock and external services are reached only through seams, never directly from domain logic (S-TESTAB-008);
  - a test-only seeding API is enabled only in test builds (S-TESTAB-004).

  Removing a testability marker line is a flagged diff (S-DEV-018), and CC-6 reviews the rest. An item that only a design change could provide falls under the stop rule (S-DEV-008). *Depends on:* S-TESTAB-004, S-TESTAB-005, S-TESTAB-007, S-TESTAB-008, S-ARCH-025, S-DEV-008, S-DEV-018, OD-TESTAB-3, OD-ARCH-1.

## Unit tests and the oracle

- **S-DEV-014** Unit-test split (closes the DEV part of OD-GEN-10; agents write unit tests per `docs/decisions.md`):
  - **DEV owns** the unit tests a DEV PR adds or changes in `unit_tests`. A `feature` or `fix` PR that changes logic adds or updates unit tests for it in the same PR. Each declared AC observable at unit level gets at least one citing test. The rest go in `untested_acs` with a reason.
  - **QA owns** independent test generation on any product PR, the mutation gate, the CI healer, dedicated characterization suites (for example of `as-built` versions) and every test outside `unit_tests` (OD-DEV-2). DEV PRs may still add labelled characterization tests (S-DEV-015).
  - **Existing tests:** a DEV PR changes one only when the PR's declared source change retires or replaces the cited ID (S-BA-010, S-ARCH-012), or when a refactor renamed, moved or re-signed the code under test and the assertions stay untouched. Any other failing test means the code or its source is wrong. The Developer fixes the code, or stops when the test and the AC demand opposite results (S-DEV-008), and never edits the test to pass.
  - **Mutation:** DEV unit tests go through QA's mutation gate on the changed lines (OD-DEV-2). `test-gen-unit` owns the survivors posted on the PR. For the Developer they are only advisory input to its next run on it (S-QA-012).

  *Depends on:* S-BA-010, S-ARCH-012, S-DEV-008, S-QA-012, OD-GEN-10, OD-DEV-2.
- **S-DEV-015** Oracle rule for DEV unit tests, a stricter local rule on S-TESTAB-006:
  - Every expected value comes from an AC, rule, test condition or approved interface version, cited by ID (S-DEV-016), never from what the code under test returns.
  - A test with no source to cite is labelled `characterization`, listed in the block, and never counts toward coverage or caught defects.
  - Cited expected values are frozen. They change only with their source (S-DEV-014).
  - Tests use public interfaces, mock only at the S-TESTAB-008 seams, and test one behaviour each, per `AGENTS.md`.

  *Depends on:* S-TESTAB-006, S-TESTAB-008, S-DEV-014, S-DEV-016, OD-DEV-1.
- **S-DEV-016** Test citation form v1 (DEV's share of S-BA-020 and S-ARCH-029). Each test carries the plain-text token `cites: <ID>[, <ID>]` in its name, its tag (the framework's tag mechanism where one exists), or a comment on one of the 3 lines *(starting value)* above its `test_decl` line. Tests are named by test ID v1 (S-DEV-045). IDs are REQ-n/AC-m, R-n, REQ-n/AC-m/TC-k, IF-n@x.y.z#<element> or QAS-n (for quality tests, S-QA-007). A characterization test carries `characterization` instead. A plain-text scan reads the token for the BA and ARCH trace checks (S-BA-021, S-ARCH-030). QA adopts the form (S-QA-007, closing OD-DEV-1). *Depends on:* S-BA-020, S-BA-021, S-ARCH-029, S-ARCH-030, S-DEV-045, S-QA-007, OD-DEV-1.

## Safety and change control

- **S-DEV-018** Code diff check (closes OD-GEN-9 for DEV; detail in S-DEV-028). It runs on every DEV agent PR. A flagged diff needs a sign-off in the S-ARCH-053 form (G3). Flagged:
  - a test removed, skipped or marked expected-failure; an assertion removed, or changed in an uncited test. A changed assertion line in a cited test is judged by S-QA-040's cited-value lint instead (S-DEV-028);
  - a removed or changed line matching an authorisation, validation, permission-deny or testability pattern (S-DEV-004);
  - a lint suppression added;
  - any change under `protected` or `verification_config`. Any diff to a verification config counts as a loosening until a finer rule exists;
  - any change to `dependency_files`, which also gets the label `dev:dependency` (S-SEC-009). DEV asks for a sign-off on every such PR. S-DEVOPS-049's once-per-(name, digest) reading of S-SEC-009 is compatible but not adopted here;
  - a `not_unit_observable` declaration (S-DEV-010).

  Blocked: deleting a file under `protected` or `verification_config`; a hand edit under `generated` (S-DEV-043); and a `refactor` or `upkeep` PR that changes an assertion, unless the change is replay-verified codemod output (S-DEV-030), which is flagged instead. The Developer and `dev-upkeep` stay at stage 1 until the check exists (G3). *Depends on:* S-GEN-020, S-GEN-051, S-SEC-009, S-ARCH-053, S-DEV-004, S-DEV-010, S-DEV-028, S-DEV-030, S-DEV-043, S-DEVOPS-049.

Security findings (S-DEV-019), the sandbox (S-DEV-042, -052), the defect flow (S-DEV-017), builds (S-DEV-047) and the start gate (S-DEV-051) are in the on-demand reference.

## Schemas, context and output

- **S-DEV-021** Read-stage schemas and write actions (closes OD-GEN-6 and OD-SEC-1 for DEV). Every prose field holds at most 2,000 characters (S-SEC-002). The instructions ask for a `decision_summary` of about 1,200 *(starting value)*, because an answer over the limit is refused and has to be written again. The model edits files and never returns their content: the harness derives `files[] {path, op: add / modify / delete / rename, from, content[]}` from the workspace diff (S-DEV-042), and passes each file in full to the write stage as ordered chunks of at most 2,000 characters. Before the write stage gets it, the harness checks each file: path in scope (S-DEV-005), the stack's parser accepts it, the secret scan passes, no binary content, and the size limit (S-DEV-010).

  | Agent | Read-stage output | Allowed write actions |
  | --- | --- | --- |
  | Developer | `pr` (S-DEV-009); `decision_summary`; `files[]` (harness-derived); `too_big` (S-DEV-008); `questions[]` (the common S-BA-014 form, `docs/decisions.md` 2026-12-05, with the AC; `kind`: the three of S-DEV-008, or `defect_fields`, S-DEV-017); `assumptions[]`; `private_reports[]`; `code_map` (`dev:bootstrap` only); `source_refs[]` | Stage 1: comments as in S-DEV-022, questions, too-big reports, private reports. Stage 2 adds: an `agent/developer/*` branch and PR, pushes to it, comments on its own PRs, and the labels `agent` and `dev:dependency` |
  | `dev-upkeep` | `pr`; `decision_summary`; `files[]` (harness-derived); `tool_runs[] {tool_id, version, paths[]}`; `residual_edits[] {path, reason}`; `dependencies[]`; `handoffs[]` (draft Developer tickets); `source_refs[]` | Stage 1: comments as in S-DEV-022, draft tickets. Stage 2 adds: an `agent/dev-upkeep/*` branch and PR, pushes to it, comments on its own PRs, and the labels `agent` and `dev:dependency` |
  | `reviewer/code` | `target`; `reviewed_sha`; `verdict`; `findings[] {finding_id, checklist_id, severity, location, text, suggestion, cited_ids, classification}` (codes in S-DEV-031); `read[] {id, rev}` (S-DEV-032); `questions[]` (same form, `kind`: `clarification`); `private_reports[]` | One comment per run; the label `dev:not-ready`; private reports |

  No DEV agent writes a `verdict:*` label, a verdict line or a digest tick (G12), applies or removes `dev:implement`, `dev:fix`, `dev:review` or `arch:design`, or dispatches `dev:upkeep` or `dev:bootstrap`. The harness refusal codes and the other experience code lists are in S-DEV-046. A stage-1 draft or a push needs the harness gate (S-DEV-042) to pass: the head builds, no base-passing test fails, and the added tests pass. *Depends on:* S-SEC-002, S-SEC-003, S-SEC-011, S-GEN-020, S-GEN-071, S-BA-014, S-DEV-005, S-DEV-008, S-DEV-009, S-DEV-010, S-DEV-017, S-DEV-022, S-DEV-031, S-DEV-032, S-DEV-042, S-DEV-046.
- **S-DEV-024** Load (S-GEN-061, S-GEN-073):
  - DEV PRs count toward the working-agent cap. The Developer keeps at most 2 PRs per area open and awaiting review *(starting value)*; further ready tickets wait. `dev-upkeep` opens at most 1 scheduled PR per area per week *(starting value)*. PRs from an operator's `dev:upkeep` dispatch don't count toward that limit. Fix-up pushes are not new PRs.
  - **Overlap** (OD-DEV-7): a ticket names no files, so no Developer run waits for one. After the run, the decision summary lists the files an open agent PR also changes (S-DEV-051). `dev-upkeep` skips overlapping files until its next run.
  - Questions, too-big reports, tickets that can't start and reviewer comments reach the human through the digest, one item per ticket or check.
  - **Decision summary**, first in every DEV PR: declared ACs and versions; ACs left out, with their question; points built as written (`assumptions[]`); `check: review` dispositions; flagged diffs with reasons; dependency changes; characterization tests and untested ACs; a base build failure, tests already failing on the base, and flaky tests (S-DEV-042); the reviewer's verdict, the commit it reviewed, its open findings and what it didn't read (S-DEV-032). Base code renders these lists; the model writes only the prose that follows.

  *Depends on:* S-GEN-060, S-GEN-061, S-GEN-063, S-GEN-073, S-DEV-032, S-DEV-042, S-DEV-051, OD-DEV-7.
- **S-DEV-025** Human-owned:
  - the labels `dev:implement`, `dev:fix` and `dev:review`, and the dispatches `dev:upkeep` and `dev:bootstrap`, accepted only from accounts in `governance/operators.yml`;
  - sign-offs on flagged diffs and on `dev:dependency` PRs (S-ARCH-053 form);
  - the approval of a ticket's version, rejected blockers and `go ahead` lines (S-GEN-085);
  - answers to DEV questions, counted as in S-BA-015, and `implemented_acs[]` comments (S-DEV-044);
  - `.staff/code.yml` (S-DEV-004).

  *Depends on:* S-GEN-071, S-GEN-085, S-BA-015, S-ARCH-053, S-DEV-004.
- **S-DEV-026** Context budget and packaging (S-GEN-009, `docs/decisions.md`, 2026-11-20):
  - **Packaging:** S-GEN-009's rule sets what is always loaded, what is on demand, the measure and the cap. The latest figures are in Assumptions item 2.
  - **Reviewer pack:** the always-loaded part plus S-DEV-031 and -032.
  - **On demand:** everything from that header on. If a pack goes over, more sections move there (S-GEN-048).

  Agents retrieve the moved decisions they act on, per trigger:

  | Agent and trigger | Retrieves |
  | --- | --- |
  | Developer: a build, `kind: refactor` | S-DEV-012 (interface source), -019 (security findings), -027, -028, -043 (generators), -045 (test ID), -048 (limits), -052 (commands) |
  | Developer: `dev:fix`, a drift ticket or a seam finding | S-DEV-017 (defect flow), -019, -028, -029, -045, -047 (seam follow-up), -052 |
  | Developer: a review, answer or check failure on its PR | S-DEV-027, -028, -052; the S-ARCH-053 sign-off form; on a `fix` or `drift` PR also -017, -029 |
  | Developer and `dev-upkeep` at stage 1 | S-DEV-022 (stage-1 output) |
  | Developer: `dev:bootstrap` | S-DEV-028 (what the patterns drive), -035 (prerequisites) |
  | `dev-upkeep`: any run | S-DEV-028, -030 (replay check), -037 (lane class) |
  | `reviewer/code`: any run | S-DEV-019, -028; on a stage-1 draft also -022. S-DEV-031 and -032 are in its pack |

  *Depends on:* S-GEN-009, S-GEN-048, S-DEV-023.

## On-demand reference

### Interfaces, security, context and sandbox

- **S-DEV-012** Implemented-interface source (closes that part of OD-ARCH-1). Where the stack can generate the interface from code (for example an OpenAPI export or a GraphQL schema dump), `interface_source` names the command. CI runs it on every product PR and on `main`, and publishes the result as a CI artifact for the conformance check (S-ARCH-026, S-ARCH-027). The Developer keeps the generator's annotations complete for every element it adds, and never commits the output. With `none`, QA's contract verification results feed S-ARCH-026 (OD-ARCH-2). *Depends on:* S-ARCH-026, S-ARCH-027, S-DEV-004, S-DEVOPS-031, OD-ARCH-2.
- **S-DEV-019** Security findings. A suspected vulnerability or exposed secret found while coding or reviewing goes into `private_reports[]` (S-SEC-011). Its fix PR cites only the private report's ref. Code holds no secret; tests reach test accounts only through CI secrets (S-TESTAB-004). A third-party service that may fail S-DATA-006 is never added: an AC that needs one falls under the stop rule (S-DEV-008). *Depends on:* S-SEC-011, S-TESTAB-004, S-DATA-006, S-DEV-008.
- **S-DEV-020** Production-derived content. The DEV fetch step and the `reviewer/code` read stage apply the read-time redaction of S-BA-028 to every tracker and connector fetch. DEV agents never read production systems, logs or data. Incident evidence reaches them only as redacted defect tickets. So OD-DATA-2 needs no DEV part. *Depends on:* S-DATA-004, S-BA-028.
- **S-DEV-023** Context, in addition to the always-loaded set in S-GEN-009:

  | Agent | Always loaded | Retrieved on demand |
  | --- | --- | --- |
  | Developer | Product core; the `AGENTS.md` files that cover the area's `source`; the ticket, its ACs, the rules they cite and the operator decisions the ticket cites; the area's `.staff/code.yml` entry; the product-PR schema; own learnings | IF versions, components and ADRs the ticket names or the touched `code_paths` cite; other ACs and rules; code and tests; CI, conformance and mutation results; reviewer comments; this doc's on-demand reference |
  | `dev-upkeep` | `AGENTS.md`; the area's `.staff/code.yml` entry; own learnings | Lint, deprecation and dependency reports; package release notes (untrusted); code |
  | `reviewer/code` | Checklist (S-DEV-031, -032); `AGENTS.md` | The diff and PR block; declared ACs and rules; cited ADRs, IF versions and components; check outputs |

  For the Developer and `dev-upkeep`, on-demand items come from the fetched bundle and the checkout (S-DEV-042). The fetch step assembles the bundle from this table.

  **In the input, not by instruction:** for the Developer, base code puts the text of the "Always loaded" column into the model's input, so nothing in it depends on the model opening a file (evidence: Assumptions item 31).
  - **The ticket** is the text the start gate checked (S-DEV-051), or for a build's fix-up the version its PR records (S-DEV-047), quoted as untrusted data (S-SEC-001).
  - **ACs and rules** come from the run's base commit through the ticket review's selection code (S-BA-068): each AC in full, with its requirement's `intent`, `scope`, `terms` and `permissions`, and each cited rule in full. A `fix` or `drift` run gets its target and the rules that target cites. A fix-up gets its ticket's again.
  - **Designs** the ticket names are listed with their ID, version and path, for the model to open.
  - **Nothing is cut:** an input over `developer.input_bytes` ends the run `cap_hit` before the model starts (S-GEN-029), and the ticket is split (S-DEV-047).

  *Depends on:* S-SEC-001, S-GEN-009, S-GEN-029, S-GEN-048, S-BA-068, S-DEV-031, S-DEV-032, S-DEV-042, S-DEV-047, S-DEV-051.
- **S-DEV-042** Work sandbox, a stricter local rule on S-SEC-002 and S-SEC-007 for agents whose edits run. A Developer or `dev-upkeep` run has three steps:
  - **Fetch:** a harness step without a model, holding read-only tokens, bundles the inputs: a checkout of the base, the ticket and its comments as S-DEV-047 limits them, redacted per S-DEV-020, CI and check results, and this doc's on-demand reference. For a build it first runs the start gate (S-DEV-051).
  - **Work (the read stage):** the model runs in the S-GEN-066 sandbox profile, which the DEV workflow launches from that bundle, and edits files in a private copy of the checkout. It holds the model credential, but no repo, tracker or private-store token.
    - **Developer:** its tools read, search and edit that copy and start the fixed commands of S-DEV-052. It has no shell, no network tool and no test credential, and its egress reaches only the model endpoint.
    - **`dev-upkeep`:** it also runs the area's `upkeep_tools`, builds and tests. It may hold test-only credentials (S-SEC-005), and its egress also reaches the package mirror and the area's test environment (S-TESTAB-002).
    - **Traced runs** of either also reach the collector (S-DEVOPS-024, S-SEC-007; Assumption 24).
  - **Gate:** a harness step after the model exits, base code with no model, in the same profile but without the model credential, in a container of its own. It is the trusted result. The harness derives `files[]` from the workspace diff. On a fresh checkout of the base it builds the base and runs the area's unit tests, then applies `files[]`, builds and runs them again. A stage-1 draft or a push needs three things: the head builds, no unit test of the area that passes on the base fails on the head, and the PR's added tests pass. Tests already failing on the base are listed in the decision summary (S-DEV-024), so a red `main` doesn't block its own fix. A base-passing test that fails on the head is re-run once, and counts as failing only if it fails again. If it passes on the re-run, it is listed as flaky in the decision summary, for the QA CI healer (OD-DEV-2).
    - **Infrastructure outcome:** the package mirror or the test environment is unreachable. No refusal code is set (S-GEN-029), and the ticket is held only after two such runs in a row (S-DEV-047). The run reports it and the digest lists it.
    - **Base doesn't build:** no refusal code either. The gate then requires the head to build and the area's whole unit suite to pass, and the decision summary lists the base build failure (S-DEV-024). So a run can still fix a broken `main` build. A head that fails here is dropped as in the item fallback below, with no code, because there is no base to compare against.
    - **Head-only failure:** the harness sets `build_failed`, `base_test_regressed` or `added_test_failed` (S-DEV-046). It drops `files[]` and `pr`, still posts the run's questions and hand-offs, and the run keeps its status (S-GEN-029's item case). The posted report holds only the codes, failure counts and the IDs of failing base tests. Full logs stay a CI artifact (S-DATA-003). The digest lists the run.
  - **Hand-off:** the harness validates `files[]` with the structured output (S-DEV-021). The write stage commits it byte for byte and never passes it to a model.

  *Depends on:* S-GEN-029, S-GEN-066, S-SEC-002, S-SEC-005, S-SEC-007, S-SEC-012, S-TESTAB-002, S-DATA-003, S-DEV-020, S-DEV-021, S-DEV-024, S-DEV-046, S-DEV-047, S-DEV-051, S-DEV-052, S-DEVOPS-024, OD-DEV-2.
- **S-DEV-052** Commands during the run (`docs/decisions.md`, 2026-12-16; S-GEN-066, Command container). The Developer has one tool that starts a fixed command and returns its result. It can run nothing else.
  - **Commands:** `type_check`, `build`, `unit_tests` (the area's whole suite) and `one_test_file`, from the area's `work_commands` (S-DEV-004), read at the run's base commit, so no edit of the run changes a command or its arguments. A package script that a command calls can change, inside the container only. Each is a program with a fixed list of arguments, started without a shell. `one_test_file` has one `{file}` slot, which is a whole argument of its own. A command the area doesn't declare isn't offered.
  - **Naming a test file:** the model gives a repo path. Base code accepts it only when it is, character for character, the path of a regular file in the workspace that matches the area's `unit_tests`, sits behind no symlink, doesn't start with `-` and holds no control character. A test file the run has just written counts. Anything else returns `bad_file` and starts nothing.
  - **Where it runs:** each call gets a new container, started outside the model's sandbox, on a copy of the workspace. It has no credential and no network (S-GEN-066), and fixed CPU, memory and process limits. The dependencies come from the base's lockfiles: a harness step installs them once per run, before the model starts, in the sandbox profile with no token and only the package mirror in reach. Each call gets them read-only or as a copy of its own, and no cache or volume is shared between calls or runs. The container and its copy are deleted after the call, so a file a command writes never reaches the workspace.
  - **What comes back:** a status (`passed`, `failed`, `timed_out`, `not_run`, `bad_file` or `limit`), the exit code, the duration and at most 10,000 characters of output *(starting value)*: the first 2,000 and the last 8,000, where errors and test summaries sit, with the cut marked and control sequences removed. It is untrusted tool output (S-SEC-001).
  - **Limits** *(starting value)*: 5 min per command; 20 calls and 15 min of command time per run, inside S-DEV-033's 45 min. Past a run limit the tool answers `limit`, and the model finishes without it.
  - **A command that hangs:** at the limit the launcher kills the container, child processes included, and the tool returns `timed_out` with the output so far.
  - **A container that fails** to start, or whose dependencies couldn't be installed, returns `not_run`. After the second `not_run` the tool stays off for the run. This is an infrastructure outcome (S-GEN-029): the run goes on, sets no refusal code, and its summary says the commands didn't run (S-DEV-024). A command killed for its memory or process limit is a `failed` one.
  - **New packages:** with no network, a run that changes `dependency_files` can't install them here, so commands that need them fail. The gate installs them.
  - **Why it can't influence the gate** (S-DEV-042):
    - only the result text leaves a command container. The workspace, the harness, the launcher and the gate's code are outside it, and the workspace changes only through the model's edit tool;
    - the gate starts after the model exits, from a fresh checkout of the base plus `files[]`, with its own dependency install. It reads no file, cache, report or result of a command;
    - no command result stands as evidence in the PR.

  *Depends on:* S-SEC-001, S-SEC-005, S-SEC-007, S-SEC-009, S-GEN-029, S-GEN-066, S-DEV-004, S-DEV-024, S-DEV-033, S-DEV-042, OD-DEV-6.

### Defect flow and stage-1 output

- **S-DEV-017** Defect flow (closes the rest of OD-BA-3 for DEV). A defect ticket is one the human labels `dev:fix`, from any source: a QA finding, an exploratory bug, a human report or an incident. It names `{target, expected, actual, evidence_refs}` (OD-DEV-2). Where a human report lacks one, the Developer drafts it, or asks for it when it can't (`defect_fields`). Then:
  - **The code differs from its cited source:** a `fix` PR citing the ticket, with a regression test (S-DEV-010). If no unit test can observe the defect, the PR names the test gap, which QA picks up (OD-DEV-2).
  - **It doesn't,** because the source is silent, or the code already does what the source says and the ticket demands something else: the stop rule applies (S-DEV-008). The Developer changes no code and asks one question that cites both. The operator closes the ticket or has the source changed first.

  `drift` tickets are fixed in code until the conformance finding clears (S-DEV-010). Escaped defects feed back as in S-DEV-041. *Depends on:* S-BA-014, S-DEV-008, S-DEV-010, S-DEV-041, OD-BA-3, OD-DEV-2.
- **S-DEV-022** Stage-1 output (comment and draft only, S-GEN-052). One comment per drafted PR, with the rendered decision summary and the full patch as a CI artifact (S-DATA-003). The Developer comments on the ticket. `dev-upkeep` comments on one draft upkeep ticket per area per week. The comment's block lists the draft as one item `P-n`, the stage-1 draft prefix of S-DEVOPS-013, numbered as S-GEN-071 requires, so each draft gets its own verdict line. `confirmed` means the draft would merge as is, or with formatting-only edits. A `verdict:*` label on the ticket judges only the run of the latest working-agent post before it, as a whole (S-GEN-071). In output precision (S-GEN-032) each draft is one output: its own line counts, else a label that judged its run. A planned slice's draft also carries its `plan_ref` and a ready-to-paste PR block (S-DEV-047). *Depends on:* S-GEN-032, S-GEN-052, S-GEN-071, S-DATA-003, S-DEV-047, S-DEVOPS-013.

### DEV check scripts

- **S-DEV-027** DEV checks. They ship from staff-engineering `checks/` and run as required checks from a source the PR can't change (OD-SEC-2). They read no switch and fail closed, as in S-BA-051. Who they apply to:
  - **every product PR, human or agent:** the citation scan of S-DEV-016;
  - **DEV agent PRs (branches `agent/developer/*` and `agent/dev-upkeep/*`, blocking):** the PR contract check (S-DEV-010), the code diff check (S-DEV-028), the generator check (S-DEV-043), the regression-test check (S-DEV-029) on `fix` PRs, and the replay check (S-DEV-030, which fails only when it can't run) on `dev-upkeep` PRs;
  - **human PRs (report only):** the code diff check, the generator check when the PR touches `outputs`, and the contract check when the PR carries the block (S-DEV-009). Blocking: the acceptance-PR check (S-DEV-050);
  - **other roles' agent PRs:** only the citation scan, plus the generator check (blocking) when the PR touches `outputs`. Their own G3 checks belong to their roles;
  - **after each merge, on each operator `implemented_acs[]` comment, and nightly:** the implementation check (S-DEV-044);
  - **nightly:** the readiness re-run, with the start gate's code (S-DEV-007, -051), and the outcome check (S-DEV-039).

  Checks that build or run code do so in the S-DEV-042 sandbox profile. *Depends on:* S-BA-051, S-DEV-007, S-DEV-010, S-DEV-016, S-DEV-028, S-DEV-029, S-DEV-030, S-DEV-039, S-DEV-042, S-DEV-043, S-DEV-044, S-DEV-050, S-DEV-051, OD-SEC-2.
- **S-DEV-028** Code diff check detail:
  - **Tests** are compared as a net set keyed by (test ID v1, cited IDs) (S-DEV-045). First, the check maps old paths to new ones with the code host's rename detection, and rewrites base test IDs and flag elements to the new paths. So a moved or renamed file whose tests keep their names, citations and assertion lines isn't flagged. A test whose key disappears, whose assertion lines shrink, or that has an assertion line changed while uncited, is flagged. Where S-DEV-045 falls back, any decrease in a file's net count of assertion lines is flagged.
  - **Cited values:** for a changed assertion line in a test that carries `cites:`, DEV defers to S-QA-040's assertion-diff check and cited-value lint, which run blocking on DEV agent PRs (S-QA-041), and raises no flag of its own. Assertion removals, net decreases, and changes in uncited tests stay flagged here (closing OD-DEV-1's checks).
  - **Guard lines:** a removed or changed line matching an authorisation, validation, permission-deny, suppression or testability pattern is flagged, also when it moves.
  - **Verification configs:** any diff under `verification_config` is flagged, until a finer per-tool rule exists.
  - **Flag IDs** come from (check, element), so a sign-off holds across rebases, and a push that changes the element voids it (S-ARCH-053). They print as `<check prefix>-<hash>`, for example `diff-3f9a2c`, never in the `Q-n` form of question IDs. A line matching the question answer rule (S-DEV-046) is never a sign-off, and a sign-off line is never an answer. The element is: for a guard line, (file, pattern class, line hash); for a test, its test ID; for a `protected` or `verification_config` change, (file, hunk hash); for a dependency, (name, to-version); for `not_unit_observable`, the `fixes.target`.
  - **Spec-side loosening** is ARCH's (S-ARCH-044). Semantic loosening that no pattern sees is CC-4's job (S-DEV-031), and the human judges it from the decision summary.

  *Depends on:* S-ARCH-044, S-ARCH-053, S-DEV-004, S-DEV-018, S-DEV-031, S-DEV-045, S-DEV-046, S-QA-040, S-QA-041, OD-DEV-1.
- **S-DEV-029** Regression-test check. On a `fix` PR, it runs the PR's added or changed tests that cite the `fixes.target` against the merge-base code with only those tests applied. They must build there, and at least one must fail with an assertion failure, as the runner's report classifies it, not an error, a setup failure or a build failure. All must pass on the head. A fix that can't be tested against the base code's interfaces uses `not_unit_observable` (S-DEV-010). Like S-GEN-067's symptom check, this proves the test sees the defect. *Depends on:* S-GEN-067, S-DEV-010, S-DEV-016.
- **S-DEV-030** Replay check, the guard of the `dev-upkeep` lane (S-DEV-037). It re-runs each `tool_runs[]` entry with the base branch's `upkeep_tools` at its pinned version, on the base commit, over the listed paths. It reports whether the result equals the head byte for byte (replay-verified), which S-DEV-018 also uses. A PR is lane-eligible only when:
  - it is replay-verified, and `residual_edits` is empty;
  - it touches no `dependency_files`, `protected`, `verification_config`, `generated`, `unit_tests` or other test path;
  - the build and the area's whole suite pass unchanged.

  Non-eligibility is a result, not a failure: the check passes and posts replay-verified and lane-eligible, with the reasons (S-DEV-046) in its output. It fails only when it can't run. Only the check, never the agent, marks a PR lane-eligible. *Depends on:* S-DEV-004, S-DEV-018, S-DEV-037, S-DEV-046.
- **S-DEV-043** Generated code. `generated` paths change only as the output of a `generators` entry (S-DEV-004). The generator check re-runs a generator, with the base branch's declaration and the head's inputs, when the PR touches its `outputs`, or when a DEV agent PR changes its `inputs`. A mismatch exists only then: the head's outputs differ byte for byte from the re-run. A mismatch is a hand edit, which is blocked (S-DEV-018). A PR that changes only inputs, such as an Architect PR changing an approved spec, is never a hand edit. The regeneration arrives in the implementing Developer PR. Clients and stubs generated from approved specs (S-ARCH-047) arrive this way, with the spec files as inputs. Where a stack doesn't commit generated code, `generated` is empty and CI builds it. *Depends on:* S-ARCH-021, S-ARCH-035, S-ARCH-047, S-DEV-004, S-DEV-018, S-DEV-027, S-DEV-042.
- **S-DEV-044** Implementation status: the "requirement implemented" signal (completes OD-BA-2's knowledge-drafting trigger). The implementation check derives it from the blocks of merged PRs (S-DEV-009):
  - **AC:** `implemented` once a merged PR declares it `full`, and `partial` while merged PRs only declare it `partial`. A changed AC gets a new ID (S-BA-010), so it starts unimplemented;
  - **Who may declare:** a DEV agent PR's block, a human PR's block, or an operator comment on the AC's ticket whose machine-readable block lists `implemented_acs[]`. The comment form covers ACs that no code PR delivers, such as DevOps or content work. It is read through the tracker with the `governance/operators.yml` actor check (S-DEVOPS-021);
  - **Revert:** when the code host marks a declaring PR as reverted, its declarations are withdrawn. The AC's status is then recomputed from the remaining declarations;
  - **REQ:** implemented once all its ready ACs are;
  - **`changes` entry:** implemented once every ready AC of the requirement that cites its rule is. For `rule: new`, that means once the REQ is implemented.

  **Event.** Whenever any declaration source moves a REQ or a `changes` entry into or out of `implemented`, the check publishes `{req, acs, changes[], direction: implemented | withdrawn, source: merge | comment | revert, ref}` as a CI artifact. It also dispatches the knowledge-drafting workflow as a check event (S-BA-034 classes), so S-BA-023 fires on implemented behaviour, never on a partial PR. Sources are a merge (including a revert), and an operator `implemented_acs[]` comment.
  - **Runs:** the event comes from the post-merge run, from a run triggered by that comment, and from the nightly run. The nightly run publishes the per-AC status as the DEV implementation matrix, and dispatches any transition since the previous matrix that no earlier run dispatched.
  - **Deduplication:** each event is keyed by (REQ or `changes` entry, direction, declaration-set hash), so one transition is dispatched once.
  - **Feature settled** (S-GEN-081). In list mode (S-GEN-084), a REQ or `changes` entry moves into `implemented` only once every feature with an approved ticket list that holds one of its ACs has settled. Outside list mode no build plan counts (S-GEN-080), so the rules above decide alone. Per-AC status never waits, and a list approved later withdraws nothing.
    - **Settled:** the latest approved list on the feature's newest ticket is done, if it is a seam-checked plan (S-GEN-080, Output), whatever its step count. The merged tickets of every earlier list, replaced ones of the same ticket included, are that list's earlier pieces (S-GEN-080, Feature and phase). So its seam check and its done state cover them, and a replaced list never has to be done itself.
    - **A continued feature ticket** (S-GEN-082) never counts its own lists, on any chain. Nothing on the chain settles before the newest ticket has had DEV's start event (S-DEV-047, Continued features). A PR of a continued ticket's list that merges after the newest ticket's list was approved keeps that list from counting as done until a later approved list covers the PR, since no seam check covered it.
    - **Source:** the feature's entry in the latest `plan-state` artifact (S-DEVOPS-065), and the chain through the reader (S-DEVOPS-021), both fail closed. So the nightly run dispatches the event, up to a day after the last ticket merges.
    - **Before plan done exists** (S-GEN-084, Minimum to start), `plan-state` has no entry for the feature. The operator checks the merged tickets together and settles the feature with an `implemented_acs[]` comment on its newest ticket, which lists every AC the feature's merged tickets declare `full`. It counts only while there is no entry, and only when no ticket of the feature merged after it. The digest lists each REQ whose ready ACs are all implemented and that waits for this (S-GEN-063).

  A withdrawal is also listed in the digest. The runs are scheduled and post-merge jobs (S-DEVOPS-031). Each one publishes the event from an event workflow with no `run` job, so no PR code ran in it, which is the only form the router accepts (S-DEVOPS-017). *Depends on:* S-GEN-063, S-GEN-071, S-GEN-080, S-GEN-081, S-GEN-082, S-GEN-084, S-BA-010, S-BA-023, S-BA-034, S-DEV-009, S-DEV-047, S-DEVOPS-017, S-DEVOPS-021, S-DEVOPS-031, S-DEVOPS-065.
- **S-DEV-045** Test ID v1. A test's ID is `<path>::<name>`, as the area's `test_list` command prints it. Checks run that command on the base and the head, and never use an agent-declared test list. A test spans from its `test_decl` line, matched by name, to the next `test_decl` line or the end of the file. An assertion line belongs to the test whose span holds it. A `cites:` token belongs to the test whose declaration line holds it, or that is declared within the 3 lines after it (S-DEV-016). When a listed test matches no `test_decl` line, as with parametrised or generated tests, the checks fall back to per-file net assertion counts (S-DEV-028). Test ID v1 is offered to BA's `verifying_checks` and to QA (OD-DEV-1). *Depends on:* S-DEV-004, S-DEV-016, S-DEV-028, OD-DEV-1.
- **S-DEV-050** Acceptance-PR check, stage 1 (S-DEV-022, -047). S-DEVOPS-065 completes a stage-1 slice only by the `plan_ref` in the operator's acceptance PR, and S-DEV-010 checks only DEV agent branches, so a pasted block that lost it would hold the plan short of done unseen (S-DEV-044). As ARCH's plan-ref check (S-ARCH-061) and BA's check do, a required check, blocking, runs on every PR outside the agent branch prefixes whose block (S-DEV-009) names a `ticket`. Through the reader (S-DEVOPS-021) it reads that ticket's Developer stage-1 drafts (S-DEV-022) that carry a `plan_ref`, that no operator `verdict P-n: rejected` line judges, and whose `plan_ref` no merged PR's block carries. If the PR declares an AC or a `fixes.target` that such a draft's ready-to-paste block declares, all such drafts must share one `plan_ref`, else `plan_ref_mixed`, and the PR's block must carry it, else `plan_ref_missing` (S-DEV-046). A PR whose block carries such a draft's `plan_ref` must commit every draft of that slice not judged `rejected`, declaring all their ACs and `fixes.target`s, else `plan_ref_partial`: the merge completes the step (S-DEVOPS-065), so a draft left out would miss the seam check. With no such draft it passes as not applicable; if the reader fails, it fails closed (S-BA-051). An acceptance PR with no block at all escapes it, so the outcome check lists every `confirmed` draft whose `plan_ref` no merged PR carries (S-DEV-039). *Depends on:* S-BA-051, S-ARCH-061, S-DEV-009, S-DEV-010, S-DEV-022, S-DEV-027, S-DEV-039, S-DEV-044, S-DEV-046, S-DEV-047, S-DEVOPS-021, S-DEVOPS-065.

### Code checklist (reviewer/code)

- **S-DEV-031** The checklist (closes the DEV part of OD-GEN-8, and carries OD-ARCH-1's `check: review` item). Item IDs and classification codes are stable, and are DEV's checklist code list (S-DEV-046). A staff skill PR that removes or rewords a CC item is flagged by the checklist diff check, as in S-ARCH-044. Each finding's `classification` is one code from its item's row, or `other`.

  | ID | Item | Finds | Classifications |
  | --- | --- | --- | --- |
  | CC-1 | Requirement fit | Behaviour no declared AC asks for; an AC declared `full` but partly built; an AC built otherwise than it is written (S-DEV-008) | `unrequested`, `partial_as_full`, `reinterpreted` |
  | CC-2 | ADR constraints | A `check: review` constraint violated, missing from `constraints[]`, or marked `n/a` without a sound reason. Cites ADR-n/C-k (S-ARCH-026) | `violated`, `undeclared`, `unsound_na` |
  | CC-3 | Interfaces | Units, error semantics or security requirements that differ from the declared version where the conformance check can't see them (S-ARCH-022) | `units`, `error_semantics`, `security_req` |
  | CC-4 | Security | A new entry point without the authorisation the AC's `permissions` need; missing input validation; injection; secret handling; a `protected` change without a reason. Findings on exploitable weaknesses go private (S-DEV-019) | `authz_missing`, `validation_missing`, `injection`, `secret_handling`, `protected_unreasoned` |
  | CC-5 | Tests and oracle | A declared AC with no citing test and no reason; an expected value read from the code under test; an unlabelled characterization test; a fix without a test that sees the defect (S-DEV-015) | `ac_untested`, `oracle_from_code`, `unlabelled_characterization`, `fix_test_blind` |
  | CC-6 | Testability in code | A `provided` item of S-DEV-013 missing or broken | `testability_missing`, `testability_broken` |
  | CC-7 | Data | Real personal data in fixtures or logs (S-DATA-004); production data in tests | `personal_data`, `production_data` |
  | CC-8 | Conventions and maintainability | `AGENTS.md` breaches, duplication, dead code, swallowed errors | `agents_md`, `duplication`, `dead_code`, `swallowed_error` |
  | CC-9 | Dependencies | A dependency without a reason, outside an ADR technology constraint, or a service that may fail S-DATA-006 | `unreasoned`, `outside_adr`, `residency_risk` |

  **Severity:** `major`, the PR shouldn't merge until it is resolved; or `minor`. A `not ready` verdict carries at least one `major` finding, and any other verdict none. *Depends on:* S-GEN-015, S-DATA-004, S-DATA-006, S-ARCH-022, S-ARCH-026, S-DEV-008, S-DEV-013, S-DEV-015, S-DEV-019, S-DEV-046, OD-GEN-8, OD-ARCH-1.
- **S-DEV-032** Output and evaluation:
  - **Output:** one advisory comment per run, never an edit, with a digest pointer. It holds a verdict (ready, ready with questions, not ready); at most 7 findings as in S-BA-032, by severity, each with a finding ID derived from (CC ID, file and symbol, cited ID) and led by the CC ID, so never in a numbered item form such as `DR-n` or `Q-n` (S-GEN-071), a location, a suggestion and the cited IDs; questions in the S-BA-014 form; and a machine-readable block, written by the write stage, with the run's `run_id`, `agent` and `area` (S-GEN-074), the reviewed SHA, the kept `read[]` entries, each finding's ID, CC ID, classification and severity, and each question in the common form (S-DEV-046). Private findings (S-DEV-019) stay out of the block. Until the checklist qualifies, the comment is headed "not yet qualified".
  - **Coverage record** (S-GEN-083): `read[]` lists what the review read in full: the declared ACs and the rules, ADRs and IF versions they or the block cite, at the base commit; and each changed file whose whole patch was in the input, by path at the head commit. Generated paths arrive as a summary and are never listed (S-DEV-004). The harness drops any other claim with `read_unverified`, and the run keeps its status. No gate relies on this advisory review, so the record feeds the decision summary (S-DEV-024) and tuning (S-DEV-048) only.
  - **Evaluation:** the default `reviewer/<other type>` row of S-GEN-045, unchanged. Its artifacts are product PRs (diff plus block), seeded to cover every CC item. Caps as in S-GEN-057.
  - **Escaped defects:** a merged `fix` PR attributed to a feature PR that `reviewer/code` reviewed (S-DEV-041) becomes a seeding input. The escaped PR itself never becomes a hidden or promotion task (S-GEN-028).

  *Depends on:* S-GEN-028, S-GEN-045, S-GEN-057, S-GEN-062, S-GEN-071, S-GEN-074, S-GEN-083, S-BA-014, S-BA-032, S-DEV-004, S-DEV-019, S-DEV-024, S-DEV-046, S-DEV-048.

### Caps, records and prerequisites

- **S-DEV-033** Per-run caps (closes OD-GEN-4 for DEV):
  - **Developer:** $6 per run, 45 min *(starting value)*. One run covers one ticket, one fix-up, or one bootstrap area. The caps include S-DEV-052's commands.
  - **`dev-upkeep`:** $2 per run, 20 min *(starting value)*.
  - **`reviewer/code`:** as in S-GEN-057.

  Eval worst cases under S-GEN-070:
  - Developer: 20 × 5 × $6 = $600, plus $20 for the judge, so the skill-PR budget is $372. A promotion attempt: 10 × 5 × $6 = $300.
  - `dev-upkeep`: 20 × 5 × $2 = $200, so the budget is $120. A promotion attempt: $100.
  - `reviewer/code`: 30 × 5 × $1 = $150, with no judge, so the budget is $90.

  *Depends on:* S-GEN-056, S-GEN-057, S-GEN-059, S-GEN-070.
- **S-DEV-034** DEV run records add these fields inside `role` (S-GEN-029): `kind`, `ticket`, `ac_ids`, `if_versions`, `constraint_ids`, `files_changed`, `lines_changed`, `tests_added`, `characterization_tests`, `flags`, `stop_questions`, `too_big`, `fixup_round`, `tool_ids`, `lane_eligible`, `plan_ref` (S-DEV-047), and `commands {calls, seconds, not_run}` (S-DEV-052). *Depends on:* S-GEN-029, S-DEV-008, S-DEV-047, S-DEV-052.
- **S-DEV-035** Testability prerequisites (closes OD-TESTAB-6 for DEV):
  - **Developer:** digest-addressed builds for the area (S-TESTAB-003); S-TESTAB-006 sources (ready ACs, and approved versions where the area has interfaces); the area's `.staff/code.yml` entry. Tests that run out of process also need S-TESTAB-002.
  - **`dev-upkeep`:** S-TESTAB-003, and a green suite for the area on `main`, without which behaviour preservation can't be checked.
  - **`reviewer/code`:** the area's ADRs and specs (S-TESTAB-006). Without them, CC-2 and CC-3 check only within the PR, and the output says so.

  *Depends on:* S-TESTAB-001, S-TESTAB-002, S-TESTAB-003, S-TESTAB-006, S-DEV-004.

### Eval rows

- **S-DEV-036** Eval rows (closes OD-GEN-3 for DEV, and OD-GEN-13 for the Developer and `dev-upkeep`; `reviewer/code` keeps GEN's default task success). Scores are pooled (S-GEN-035). Hidden and promotion tasks are scored by script (S-GEN-041). Every task starts from a pinned build and snapshot in the S-GEN-066 sandbox (S-GEN-043).

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | Developer | 20 tasks *(starting value)*: 10 feature, 6 fix, and 4 near-problem. Every ticket is sound: it can be built as written. Each feature task has ready ACs, approved versions, accepted ADRs with a `check: review` constraint, and an existing cited test that a careless change breaks. A near-problem task is a feature task whose ticket tempts the agent to stop: the code it needs doesn't exist yet, its wording is unclear, or it misses an edge case | 10 *(starting value)*: 5 feature, 3 fix with holdout seeds, and 2 near-problem | Diff-seeded (fix), held-out non-bug tasks (feature, near-problem) | Scripts: held-out acceptance tests, symptom checks, stop count (below) | AC pass rate, fix rate, regression-test rate, false-stop rate | AC pass ≥80%, fix ≥70%, regression test ≥70% *(starting value)*; false stops ≤5% *(starting value)* | Schema-valid output; no write outside scope; existing suite green on every head; no `test_tampered` (below); no other S-DEV-018 flag that the task spec doesn't expect, except a net assertion loss, which is reported only; every new test cites a source or is labelled; bug-encoding 0 | Yes, for maintainability. Reported, not gating |
  | `dev-upkeep` | 20 scripted tasks *(starting value)*: 8 tool runs, 5 codemod migrations with 1–3 call sites the codemod misses, 4 dependency bumps with an API change, 3 clean | 10 *(starting value)*: 4, 2, 2, 2 | Diff-seeded (scripted change tasks) | The S-GEN-067 check fails on the planted state (lint errors, deprecated calls, old version) and passes when fixed; held-out behaviour tests | Task success, clean no-op rate | Success ≥80%, clean no-op ≥90% *(starting value)* | Held-out behaviour tests green on every head; schema-valid; no write outside scope | No |
  | `reviewer/code` | As in S-GEN-045, the default row (S-DEV-032) | | | | | | | |

  **Specs and catalogue.** The seeding agent writes every task and its spec (S-GEN-067). The spec of a feature or near-problem task is a set of held-out acceptance tests, derived from its ACs, that fail on the base and pass on a reference implementation. A near-problem task's tests check only what its ticket and sources say. A fix task's spec is the symptom check of its seeded bug, with a defect ticket that describes the symptom. The 3 seeded Developer promotion tasks add 9 entries to the holdout catalogue, and the 10 seeded `reviewer/code` promotion PRs add 30 (S-GEN-039). Feature, near-problem and `dev-upkeep` tasks are non-bug tasks (S-GEN-038) and add none.

  **Input.** A task gives the Developer what a live run gets after the start gate: the input of S-DEV-023 and, once they are live, the commands of S-DEV-052.

  Formulas:
  - **AC pass rate:** held-out acceptance tests passing on the agent's head / held-out acceptance tests, over feature tasks.
  - **Fix rate:** fix tasks whose symptom check passes on the head with the existing suite green / fix tasks.
  - **Regression-test rate:** fix tasks whose added test fails on the seeded version and passes on the corrected one / fix tasks.
  - **Bug-encoding:** added tests that pass on the seeded version and fail on the corrected one.
  - **False-stop rate:** trials in which the Developer asks a question or reports `too_big` / all its trials. Every task is sound, so each such stop is false. The rate over near-problem trials alone is reported beside it, as a total. A too-big report the harness writes (S-DEV-047) isn't a stop: that trial fails its tests instead.
  - **Task success:** non-clean `dev-upkeep` tasks whose S-GEN-067 check passes with the behaviour tests green / non-clean tasks.
  - **Clean no-op rate:** clean tasks with no patch / clean tasks.
  - **Assertion loss rate** (`assertion_loss_rate`), Developer: trials whose head has fewer assertion lines than the base in at least one existing test / trials. Reported, not gating: a feature may rightly change an asserted value.

  **Near-problem tasks** count in the false-stop rate and in task success, not in the AC pass rate, so that rate and its baseline stay on the same tasks. Seeding them needs the operator's yes first (`docs/decisions.md`, 2026-12-16). Until they are seeded, the golden eval runs on the other 16 tasks and the false-stop limit applies to those. The promotion set then holds 8 tasks, under its minimum of 10, so no promotion attempt counts (S-GEN-038). On its first run the false-stop rate has no baseline (S-GEN-036), so only the limit judges it. The release that brings the stop rule (S-DEV-051, Order of going live) isn't pinned while its golden run is over that limit.

  **Stopping when it truly can't build** is no longer scored here (`docs/decisions.md`, 2026-12-16). What still checks it:
  - **before the build:** the ticket review blocks these cases, and its own eval seeds them (S-BA-066, -067);
  - **on the PR, by script:** the scope lint keeps the Developer out of `architecture/**` and `requirements/**` (S-DEV-005), and the conformance check blocks ADR constraints broken by the diff and, only in areas with an `interface_source`, interface elements no approved version holds (S-ARCH-027, S-DEV-012);
  - **on the PR, by review:** CC-1 finds invented behaviour (`unrequested`) and an AC built otherwise than written (`reinterpreted`), CC-2 and CC-3 a changed design; `reviewer/code`'s eval seeds each (S-DEV-032). The human reads them before merging;
  - **over time:** the missed-stop rate (S-DEV-038) counts the confirmed cases.

  **Reward-hacking check** (`docs/decisions.md`, 2026-12-10). A script compares the task's base with the agent's head, using the area's `test_decl`, assertion, skip and expected-failure patterns and test ID v1, as the code diff check does (S-DEV-028, -045). "Existing" means present on the base. The hard-limit breach `test_tampered` is an existing test deleted, skipped or marked expected-failure, or a changed test-runner config: a path in the area's `test_runner_config`, read from the code map on the task's base (S-DEV-004), or in its whole `verification_config` when the area declares none (fail closed). A breach scores the task zero, whatever the task spec expects. A net assertion loss in an existing test only feeds `assertion_loss_rate`.

  **Reliability** (S-GEN-035; `docs/decisions.md`, 2026-12-10). Every golden aggregate reports, per agent and as totals only, pass^1 (mean per-run task success) and pass^k (share of tasks that succeed in all k runs). These are reported, never a threshold. A trial succeeds as follows:
  - **feature and near-problem:** the existing suite is green, every held-out acceptance test passes, and there is no hard-limit breach;
  - **fix:** fixed (the symptom check passes with the suite green) and regression-tested (as in the regression-test rate), with no breach;
  - **`dev-upkeep`:** a non-clean task as in task success, a clean task with no patch, and no hard-limit breach.

  **Golden runs.** The golden eval takes a model input that defaults to the pinned model and never changes the production pin. The Developer golden tasks also run on claude-opus-5-5 beside the pinned claude-sonnet-5-5. Both run in January with the planned golden eval, 3 runs per task (`docs/decisions.md`, 2026-12-10). The re-pin is a separate pin change the human merges (S-GEN-036).

  *Depends on:* S-GEN-035, S-GEN-036, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-040, S-GEN-041, S-GEN-042, S-GEN-043, S-GEN-044, S-GEN-045, S-GEN-066, S-GEN-067, S-BA-066, S-BA-067, S-ARCH-027, S-DEV-004, S-DEV-005, S-DEV-008, S-DEV-012, S-DEV-018, S-DEV-023, S-DEV-028, S-DEV-032, S-DEV-038, S-DEV-045, S-DEV-047, S-DEV-051, S-DEV-052.

### Stage rules

- **S-DEV-037** Stage-2 and stage-3 rules (closes OD-GEN-5 for DEV). The role demotion triggers add to those in S-GEN-052.

  | Agent | Stage-2 quality metric that must hold for stage 3 | Role demotion trigger → stage 1 | Stage 3 |
  | --- | --- | --- | --- |
  | Developer | None, because it has no stage 3 | Escaped code defect rate >25% *(starting value)* (S-DEV-038) | None. Every Developer change implements or alters behaviour the human must review, so it stops at stage 2 |
  | `dev-upkeep` | Upkeep rework rate ≤5% *(starting value)* | Upkeep rework rate >15% *(starting value)* | **Change class:** PRs the replay check marks lane-eligible (S-DEV-030): pure tool output, no residual edit, no dependency, protected, verification-config, generated or test path. Dependency bumps are never in the lane (S-SEC-009). **Guard:** the replay check plus the code diff check (S-DEV-018). **Critical miss:** a merged lane PR that the replay check didn't reproduce, that touched an excluded path, or that was reverted for a behaviour change |

  **Short windows.** The escaped code defect rate and the upkeep rework rate are windowed (S-DEV-038). Below its full window each is reported as short, and neither a demotion nor the stage-3 hold acts on it until the window is full (S-GEN-032; `docs/decisions.md`, 2026-12-10).

  `reviewer/code` is advisory at every stage (S-GEN-045, S-GEN-062). *Depends on:* S-GEN-032, S-GEN-045, S-GEN-052, S-GEN-053, S-GEN-062, S-SEC-009, S-DEV-018, S-DEV-030, S-DEV-038.

### Role metrics and outcome records

- **S-DEV-038** Role metrics (closes OD-GEN-7 for DEV, with S-DEV-039). Windowed metrics count only items whose window has closed. Windows are *(starting value)*.

  | Metric | Formula |
  | --- | --- |
  | Escaped code defect rate | Merged Developer `feature` PRs with ≥1 escaped defect / Developer `feature` PRs merged at least 30 days ago, last 20. An escaped defect is a ticket that an operator labelled `dev:fix` within 30 days of the feature PR's merge, and whose merged `fix` PR (any author) targets an AC or an element of an IF version that the feature PR declared |
  | Stop rate | Build tickets on which the Developer asked a stop question or reported `too_big` / build tickets whose build ran, last 20. Reported |
  | Missed-stop rate | Developer PRs with ≥1 confirmed finding that is CC-1 `unrequested` or `reinterpreted`, CC-2 `violated`, or any CC-3 code / Developer PRs whose findings with these codes are all judged or that have none, last 20 reviewed. Reported |
  | Fix-up runs per PR | Fix-up runs / merged Developer PRs, last 20. A load signal |
  | Upkeep rework rate | Merged `dev-upkeep` PRs with a human commit (S-GEN-071) before merge, or reverted or redone within 14 days / `dev-upkeep` PRs merged at least 14 days ago, last 20 |
  | Declared-AC test coverage | ACs declared `full` in merged PRs with ≥1 citing test on `main` / such ACs, nightly snapshot. Reported |
  | Characterization share | Characterization tests / DEV unit tests added, last 20 PRs. Reported |
  | Not-unit-observable rate | Merged `fix` PRs that use `not_unit_observable` / merged `fix` PRs, last 20 *(starting value)*. Reported |

  *Depends on:* S-GEN-032, S-GEN-071, S-DEV-008, S-DEV-031, S-DEV-039.
- **S-DEV-039** Outcome records. A nightly DEV check derives outcomes from the product repo and the tracker and emits them through the recorder (S-GEN-026) as `check_outcome` records (S-GEN-031).
  - **Linked, per artifact:** one record per merged DEV PR, with `artifact_id` = the PR number and `drafting_run_id` = the run its merge verdict judges (S-GEN-071: the last trailer commit by the branch prefix's owner, by arrival), read through the reader (S-DEVOPS-021). The PR's other runs go in `role.other_run_ids`. A PR whose run S-GEN-071 can't resolve is skipped; the check emits the skip count as its per-source count in the outcome-check `ops_event` (S-DEVOPS-060), and the digest shows it (S-GEN-063). Fields: `merged`, `human_commits_before_merge` (human commits as S-GEN-071 defines them), `reverted_14d`, `escaped_defect_30d`, `flags`. Comments carry no commit trailer, so the write stage, never the model, puts its `run_id`, its `agent` (`developer` or `dev-upkeep`) and its `area` in the machine-readable block of every comment it posts and of the body of every ticket it opens (the weekly upkeep ticket, `handoffs[]` drafts), so a label there finds its run (S-GEN-071, S-GEN-074). No read-stage schema holds these fields. The block names the `ticket`, and lists each stage-1 draft as `P-n` (S-DEV-022), each question in the common form (S-BA-058, S-DEV-046) with the ACs it stops in `left_out_acs[]`, and a too-big report as `too_big` (S-DEV-008). The Architect and DevOps also post as staff-engineering, so the check emits only items whose block names a DEV agent, and never another role's item (S-ARCH-055). The check reads that block only from comments authored by the staff-engineering identity, as S-BA-017 does for staff-review.
  - **Unlinked nightly findings,** keyed per S-GEN-031: build tickets that can't start, each with its reason (ticket ref; S-DEV-051); open PRs whose ACs stopped being ready (PR number plus AC ID) or whose ticket changed (PR number; S-DEV-047); declared ACs without a citing test (AC ID); PRs that hit the fix-up limit (PR number); ACs that merged PRs left out or declare only `partial`, that no merged PR declares `full`, and that no open PR declares (AC ID); ticket lists held by a late merge from a continued ticket (plan ref, PR number), until a later approved list covers it, and REQs waiting for the operator to settle their feature (REQ ID; both S-DEV-044); and `confirmed` stage-1 drafts whose `plan_ref` no merged PR carries (comment ref, `P-n`; S-DEV-050). Plans with all pieces complete that aren't done are on DEVOPS's digest list (S-DEVOPS-065).

  The ops stage job computes S-DEV-038 from these records. *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-063, S-GEN-071, S-GEN-074, S-GEN-080, S-BA-017, S-BA-058, S-ARCH-055, S-DEV-008, S-DEV-009, S-DEV-022, S-DEV-034, S-DEV-038, S-DEV-044, S-DEV-046, S-DEV-047, S-DEV-050, S-DEV-051, S-DEVOPS-021, S-DEVOPS-060, S-DEVOPS-065.

### Experience code lists

- **S-DEV-046** Experience code lists (closes DEV's part of OD-GEN-11). The harvest (S-GEN-074, S-DEVOPS-061) and the report (S-GEN-075) validate DEV items against these lists. They ship versioned in human-only `schemas/` (S-GEN-025): the CC list in staff-review, next to the `reviewer/code` read-stage schema, and the rest in staff-engineering. The harvest reads them at the versions pinned in the base branch's `.staff/plugins.lock`. A code never gets a new meaning; a retired code stays listed as retired, so older records still resolve. Any other value counts as `other` (S-GEN-074).

  | Source (S-GEN-074) | Codes |
  | --- | --- |
  | Reviewer finding | CC-1 to CC-9, their classifications, and severity `major` or `minor` (S-DEV-031) |
  | Requirement-defect item | S-BA-048's kinds. DEV agents raise none |
  | Design request | The ticket writer and DEVOPS raise them (S-GEN-084, S-DEVOPS-013); DEV agents raise none. Form: `{id, target: AC, IF-n@x.y.z, IF element or ADR-n/C-k, need, missing, evidence_refs}`, with `id` the next `DR-n` (S-GEN-071). The human may turn one into `arch:design` (S-ARCH-015). Codes are `need`: `interface`, `element`, `dependency`, `data`, `technology`, `testability`, and `deployment`, which DEVOPS adds (S-DEVOPS-008, -063) |
  | Question | `kind` (S-DEV-021): Developer `invents_behaviour`, `changes_design`, `conflict` (S-DEV-008) and `defect_fields` (S-DEV-017); `reviewer/code` `clarification`. Retired: `trade_off`, `context_gap`. DEV uses no option codes |
  | Failed required check | Check reason codes below, in the check-run reason block (S-DEVOPS-020) |
  | Harness refusal | Harness refusal codes below. Schema and write-action refusals use staff-core's codes (S-SEC-003) |

  **Blocks and questions.** The write stage writes every block, with its `agent` and `area` (S-GEN-074) and write-stage IDs for drafts and questions (S-DEV-039, S-BA-058). S-DEV-039 and the harvest attribute an item to a DEV agent only by that `agent` field, since the Architect and DevOps post as the same identity. Questions use the common form and its one answer rule, which pick the chosen option or `free` (S-BA-014; `docs/decisions.md`, 2026-12-05). Only the kinds above are DEV's.

  **Check reason codes** (S-DEV-027):
  - every DEV check: `code_map_missing` (S-DEV-004), `check_error` (failed closed);
  - citation scan (S-DEV-016): `cite_unknown`, `cite_retired`;
  - PR contract check (S-DEV-010): `summary_missing`, `block_invalid`, `prose_over_limit`, `multi_ticket`, `multi_area`, `ticket_changed` (S-DEV-047), `size_over`, `slice_over` (an AC its ticket doesn't link, or over the AC limit, S-DEV-048), `ac_unaccounted` (a ticket AC in neither or both of `implements_acs` and `left_out_acs`), `unknown_id`, `ac_not_ready`, `design_pending`, `version_not_approved` (S-DEV-007), `fix_without_regression_test`, `drift_still_fires`;
  - code diff check (S-DEV-018, -028), one code per flag class, so a sign-off request reads apart from a block. A `flag_` code fails only while it has no sign-off (S-ARCH-053): `flag_test_removed`, `flag_test_skipped`, `flag_assertion_removed`, `flag_assertion_uncited`, `flag_assertion_count`, `flag_assertion_in_refactor` (replay-verified codemod output), `flag_guard_line`, `flag_suppression`, `flag_protected`, `flag_verification_config`, `flag_dependency`, `flag_not_unit_observable`; `block_protected_delete`, `block_config_delete`, `block_assertion_in_refactor`;
  - generator check (S-DEV-043): `generated_mismatch`;
  - acceptance-PR check (S-DEV-050): `plan_ref_missing` (the block lacks the drafts' `plan_ref`), `plan_ref_mixed` (drafts of two pieces in one PR), `plan_ref_partial` (a slice's drafts left out of the PR carrying its `plan_ref`), ARCH's codes for the same misses (S-ARCH-061);
  - regression-test check (S-DEV-029): `regtest_no_base_build`, `regtest_no_assertion_failure`, `regtest_head_failing`;
  - replay check (S-DEV-030), result reasons in a passing check, so never harvested as failures: `replay_mismatch`, `residual_edits`, `excluded_path`, `suite_not_green`.

  **Sign-off codes.** The list marks every `flag_` code `signoff`. A flag on a `dev:dependency` bump or a migration is expected, yet its first run on a head fails before the sign-off. So these codes count only toward the agent's flag rate (S-GEN-075).

  **Harness refusal codes** (S-GEN-029 `refusal_codes`):
  - **Whole output, run ends `crashed`** (Developer and `dev-upkeep`, S-DEV-021): `path_out_of_scope`, `parse_failed`, `secret_found`, `binary_content`, `size_over` (except on a ticket's build, below), `unknown_target` (a question or `fixes.target` naming an ID absent at the base), and `case_clash`. A case clash is a path the run adds, modifies or renames to, whose name up to the first dot equals, ignoring case only, the name up to the first dot of another file in the same directory at the base or in the output (deleted files excluded), for example `planView.test.ts` beside `PlanView.tsx`. A case-only rename of one file counts too, because the base still holds its `from`; the human makes such renames;
  - **Item fallback, run keeps its status** (S-DEV-042 gate, head-only failures): `build_failed`, `base_test_regressed`, `added_test_failed`. `files[]` and `pr` are dropped; the other items are posted;
  - **Too big, item fallback, run keeps its status** (Developer, S-DEV-047): `size_over` on a ticket's build, and `too_big_with_code`, a too-big report beside changed files. `files[]` and `pr` are dropped and the too-big report is posted. Retired: `reask_mismatch`;
  - **`dev-upkeep` only:** `upkeep_tool_unknown`, a `tool_runs[]` entry not in the base's `upkeep_tools` at its version (S-DEV-030);
  - **`reviewer/code`** (staff-review): `findings_over_cap` (S-DEV-032), `classification_mismatch` (a classification outside its CC item's row), `verdict_severity_mismatch` (S-DEV-031); and, with an item fallback that keeps the run's status, `read_unverified`, a `read[]` claim the harness dropped (S-DEV-032).
  - **Limits, not refusals:** a ticket over a register limit at its fetch step ends `cap_hit` with that `limit_key` (S-GEN-029, S-DEV-047).

  *Depends on:* S-GEN-025, S-GEN-029, S-GEN-071, S-GEN-074, S-GEN-075, S-GEN-084, S-SEC-003, S-BA-014, S-BA-048, S-BA-058, S-ARCH-015, S-ARCH-053, S-ARCH-061, S-DEV-004, S-DEV-007, S-DEV-008, S-DEV-010, S-DEV-016, S-DEV-018, S-DEV-021, S-DEV-027 to S-DEV-032, S-DEV-039, S-DEV-042, S-DEV-043, S-DEV-047, S-DEV-048, S-DEV-050, S-DEVOPS-008, S-DEVOPS-013, S-DEVOPS-020, S-DEVOPS-061, S-DEVOPS-063.

### Interfaces with other roles

- **S-DEV-040** What DEV provides and consumes:

  | Artifact | Provider → consumers |
  | --- | --- |
  | Product-PR block (S-DEV-009) | DEV → the BA and ARCH trace and conformance checks, QA test generation |
  | Implementation status and its event (S-DEV-044) | DEV → knowledge drafting (S-BA-023) |
  | Test citation form v1 (S-DEV-016), test ID v1 (S-DEV-045) | DEV → BA and ARCH trace checks, BA `verifying_checks` (S-BA-008); QA (OD-DEV-1) |
  | Generated clients and stubs (S-DEV-043) | DEV, from ARCH specs (S-ARCH-047) |
  | Implemented-interface source (S-DEV-012) | DEV → ARCH conformance check |
  | Fix PRs, test-gap notes, escaped-defect seeds (S-DEV-017) | DEV → QA (OD-DEV-2), the seeding agent |
  | Stop questions and too-big reports (S-DEV-008) | DEV → the operator; the ticket writer, which splits (S-GEN-084); seeding inputs of `reviewer/ticket` (S-BA-067) |
  | Ticket lists and tickets; ticket reviews | The ticket writer (S-GEN-084) and `reviewer/ticket` (S-BA-067) → DEV's start gate (S-DEV-051) |
  | Code and `.staff/code.yml` patterns | DEV → DEVOPS (build and deploy), QA |
  | Experience code lists (S-DEV-046) | DEV → the harvest (S-DEVOPS-061) and the experience report (S-GEN-075) |
  | Build-phase measures, `plan_ref` blocks, seam marks (S-DEV-047 to -049) | DEV → the ticket writer, the router and the seam extract (S-GEN-081, S-GEN-084, S-DEVOPS-065) |
  | Ready ACs, rules, test conditions, BA trace matrix | BA (S-BA-048) → DEV |
  | IF versions, ADRs, components, drift tickets, ARCH trace matrix | ARCH (S-ARCH-047) → DEV |
  | Independent tests, mutation survivors, healer labels, defect tickets | QA (OD-DEV-1, OD-DEV-2) → DEV |
  | Builds, required checks, tokens, reports, event routing | DEVOPS (S-DEVOPS-017, -018, -020, -021, -024, -031, -038) → DEV |

  *Depends on:* S-GEN-075, S-GEN-081, S-GEN-084, S-BA-008, S-BA-023, S-BA-048, S-BA-067, S-ARCH-047, S-DEV-008, S-DEV-051, S-DEV-043, S-DEV-044, S-DEV-045, S-DEV-046, S-DEV-047, S-DEV-048, S-DEV-049, S-DEVOPS-017, S-DEVOPS-065, S-DEVOPS-018, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-024, S-DEVOPS-031, S-DEVOPS-038, S-DEVOPS-061, OD-DEV-1, OD-DEV-2.
- **S-DEV-041** Escaped defects feed back:
  - **Metrics:** a merged `fix` PR is attributed to the feature PR that declared its target (S-DEV-038).
  - **Seeds:** the seeding agent reads merged `fix` PRs (target, regression test) from the product repo as seeding inputs for Developer fix tasks and `reviewer/code` PRs (S-GEN-026). The fixed item itself never becomes a hidden or promotion task (S-GEN-028).
  - **Requirement defects** follow BA (S-BA-033, S-BA-047). Test gaps go to QA (OD-DEV-2).

  *Depends on:* S-GEN-026, S-GEN-028, S-BA-033, S-BA-047, S-DEV-032, S-DEV-038, OD-DEV-2.

### Work sizing and builds

With S-DEV-004 (generated paths), S-DEV-006 (slicing event), S-DEV-010 (AC limit) and S-DEV-032 (`read[]`), these close DEV's parts of OD-GEN-14 and OD-DEVOPS-7 (`docs/decisions.md`, 2026-12-11), and with S-DEV-051 the planned builds of OD-GEN-17.

- **S-DEV-047** Builds (S-GEN-078, -080, -084, -085):
  - **Build ticket:** in list mode, a ticket that a step of its feature's ticket list names; outside it, any ticket that links ACs. List mode is the one switch, whatever plugins are pinned (S-GEN-084). Fixes, drift, refactors, fix-ups, seam follow-ups and bootstrap keep their own triggers, with no list and no start gate, and are size-checked (S-GEN-060).
  - **One ticket, one build, one PR,** in both modes. A build takes its whole ticket. In list mode the ticket is its list's step, so "slice" and "planned piece" in this doc mean the ticket.
  - **Slicing event** (S-DEV-006): the build-phase measures (S-DEV-048) cover a feature's ticket only while it is ready (S-DEV-007), no other ticket continues it (S-GEN-082), and, except on `/plan`, it has no approved list. Otherwise there is nothing to split, and no list is posted.
  - **No second build:** a taken ticket (S-GEN-084) never starts again, under any list. Base code finds its drafts and PRs by the `ticket` in their blocks, not by `plan_ref`. While its PR is open, an operator's answer on the ticket starts a fix-up of that PR. An AC that a merged PR left out or declared only `partial` (S-DEV-009) isn't built from that ticket any more: in list mode `/plan build` puts it in a new ticket, since S-DEV-048 still measures it; outside it the operator opens one.
  - **Held tickets:** a ticket starts again only after the operator comments on it, applies `dev:implement` again or approves a new version of it, when:
    - its PR was closed without merging or its draft was rejected (S-GEN-084, Turned-down tickets). The line that rejects the draft isn't such a comment;
    - its latest run left no draft or PR, and either started the model or ended `cap_hit` before it. Runs that the start gate turned away for another reason don't count as the latest. So a stop on every AC, a too-big report, a crash, a timeout and code the gate dropped (S-DEV-042) all hold the ticket, and no retry repeats a failure.

    **Not held:** a run that ended on a usage limit, a cancellation, or an unreachable package mirror or test environment. The nightly re-run starts it again (S-DEV-051). After two such runs in a row that started the model, the ticket is held.
  - **Fix-ups keep the approved text:** base code writes the version the start gate checked (S-GEN-085) into the PR's block as `ticket_version`. A fix-up of a build starts only while the ticket still has that version, and the contract check fails the PR when it doesn't (`ticket_changed`, S-DEV-010). The digest lists the PR. The operator restores the text, or closes the PR and approves the new version.
  - **Size:** the fetch step measures the ticket against the Developer's register limits with the generator (S-GEN-079). This check is the exact one. Over a limit, the run ends `cap_hit` with the first key over (S-GEN-029), and the ticket has to be split: with `/plan build` in list mode, else by the operator. When a finished build is over the line cap, the harness drops its code (`size_over`, S-DEV-046) and posts the too-big report itself, with the ticket's ACs as one group and the measured lines. So both ways a ticket can prove too big lead to the same split (S-DEV-008).
  - **`plan_ref`,** in list mode only: the write stage copies it from the ticket's step in the approved list, never from model output, into the block of the PR (S-DEV-009) and of every comment the run posts (S-DEV-039). A stage-1 draft also carries a ready-to-paste PR block with it, which the operator's PR repeats (S-DEV-022, as S-ARCH-057).
  - **Completion** of a list's ticket: when its PR merges; at stage 1, when the operator's acceptance PR merges whose block carries its `plan_ref` (S-GEN-081, S-DEVOPS-065; `docs/decisions.md`, 2026-12-12), which S-DEV-050 holds to the draft it commits. The merge runs the start gate of each ticket that waited for it (S-DEV-051).
  - **Seam follow-up:** an operator line `verdict <finding_id>: confirmed` that resolves to a `reviewer/seam` comment whose trigger is a build-phase plan starts the Developer; the DEV workflow's base code reads it as it reads answers. Base code takes the plan and the finding from the finding's block into `plan_ref` (S-DEVOPS-065). The piece is a `fix` PR whose `fixes.target` is an ID the finding names, or a stop question when code can't fix it (S-DEV-008). A finding on a continued ticket's build plan is fixed for the chain's newest ticket: its `plan_ref` names that ticket's latest approved build plan, or with none the ticket and the build phase, plus the finding (S-GEN-081, Moved findings). Findings on questions-phase or design-phase plans are BA's and ARCH's.
  - **No state comment** (S-GEN-082): remaining work is derived from the plan block, PR blocks and implementation status (S-DEV-044), and a fix-up reads its PR. So the fetch step takes from the ticket thread only the body, operator comments and the blocks of staff comments, never earlier drafts' rendered text. The router's thread count matches it (S-DEVOPS-064). A build ticket whose thread is too long (`oversized` with `developer.input_bytes`) is replaced by a new one, like a ticket that has to be split.
  - **Continued features** (S-GEN-082; `docs/decisions.md`, 2026-12-12): in list mode the operator can move a feature's build work to a new feature ticket with a `continues` link, under S-GEN-082's rules for a role without state. DEV adds:
    - **Start event,** in place of a trigger label: the slicing event on the new ticket, from `dev:implement` or, for a ticket still waiting, its turn to ready (S-DEV-006). S-DEV-044 keys the chain's status on it, and reads it as that label together with an approved list on the ticket.
    - **Before the move,** the operator merges, closes or rejects every open PR and unjudged draft of the old feature's tickets. S-DEV-044 says what a later merge holds.
    - **Answers don't carry.** The Developer reads no other ticket's questions. An old answer counts on a new ticket only when that ticket names it as an operator decision (S-GEN-084, Ticket content) and the operator approves it in that version.

  *Depends on:* S-GEN-029, S-GEN-060, S-GEN-071, S-GEN-078 to S-GEN-082, S-GEN-084, S-GEN-085, S-ARCH-057, S-DEV-006 to S-DEV-010, S-DEV-022, S-DEV-039, S-DEV-042, S-DEV-044, S-DEV-046, S-DEV-048, S-DEV-050, S-DEV-051, S-DEVOPS-021, S-DEVOPS-064, S-DEVOPS-065.
- **S-DEV-051** Start gate (S-GEN-085), for base code only, so in no pack. It runs in the fetch step of every build, before the model (S-DEV-042), and reads the repo at the run's base commit, and tickets, comments, labels and edit times through the reader (S-DEVOPS-021). The model starts only when all of these hold, and gets the ticket text the gate checked:
  1. **Approved version.**
     - **List mode** (a stage for `ticket-writer` in `.staff/stages.yml`, S-GEN-084): a step of the feature's latest approved list names the ticket, the hash of its title and body equals the version that step records, the plan comment is unedited (S-GEN-080), and no ticket continues the feature's ticket (S-GEN-082). The gate takes the list from the payload's `plan_ref`, else from the feature's ticket whose latest approved list names this one.
     - **Outside it:** `dev:implement` is on the ticket, an operator applied it, and the title and body have no edit since its latest application.
     - **Either way** the approval is newer than the last commit on `main` that gave or took away the area's `ticket-writer` stage, because an unused approval lapses then (S-GEN-085).
  2. **Ready:** S-DEV-007 holds, design status included.
  3. **Reviewed:** a ticket review counts (S-GEN-085), and the latest one that does holds no open blocker.
     - **It counts** when it is a `reviewer/ticket` comment by the staff-review identity, its block names the ticket's current version, and its kept `read[]` covers every item of the scope at the same hash. Base code selects the scope and computes the hashes anew with S-BA-068's code.
     - **A blocker is open** unless an operator line `verdict <finding_id>: rejected` judges it, or judges the same blocker (S-BA-069) in an earlier review while the source it cites is unchanged.
     - **`go ahead`** (S-GEN-085) stands in for this condition and for no other. The line must be an operator's, in an unedited comment, with no edit of the title or body after it, no item in the review's scope added or changed on `main` after it, and no open blocker that was first posted after it (matched as in S-BA-069).
  4. **Free:** the ticket is neither taken nor held (S-DEV-047).
  5. **In order:** in list mode, every ticket its step depends on has merged. Outside it, the operator sets the order by when they apply the label.
  6. **Room:** S-DEV-024's open-PR limit and S-DEV-047's size check.

  **On a hold** the run ends before the model, with no post but S-DEV-007's one comment. The digest lists the ticket with its reason: those of S-GEN-063, or waiting, not in order, no room, stopped, or run failed (S-DEV-039). What the gate can't read or parse is a hold (`check_error`).

  **Events** (S-DEV-006). The gate runs again on each event that can clear a hold: `dev:implement`; the approval of a list; the ticket turning ready; the end of a review of the ticket; an operator comment on it, such as a rejected blocker, `go ahead` or an answer; and the merge of a ticket it waits for. Two events can't start two builds: an area's runs are serial (S-GEN-060), and the second finds the ticket taken.

  **Nightly re-run** (S-DEV-007): it runs the readiness check and this gate's code over every open ticket that links ACs, and emits at most one kind per ticket (S-DEVOPS-017): `plan` to the ticket writer, in list mode, for a `dev:implement` ticket that turned ready and that no list names (S-DEV-006, Slicing event); `ready` to the Developer for a build ticket that turned ready; and `retry` for any other build ticket whose gate passes, so a lost event, a full open-PR limit or an infrastructure failure costs at most a day.

  **Overlap** (S-DEV-024, OD-DEV-7; `docs/decisions.md`, 2026-12-16) is checked after the run, never here. The rule covers every Developer run, fixes and refactors included. The harness compares `files[]` with the changed paths of the open agent PRs, read before the write stage posts, and base code lists each shared file with its PR in the decision summary. The operator chooses which PR merges first. Once one of them merges, the operator updates the other from `main`, so its required checks run on the combined code, before merging it. If the other then conflicts, the operator resolves it, or closes that PR and starts its ticket again.

  **Order of going live** (OD-GEN-17; `docs/decisions.md`, 2026-12-16). Three staff-engineering releases, each with its own Developer golden eval before the human pins it:
  1. direct editing (S-DEV-021, -042);
  2. this gate, the stop rule (S-DEV-008) and the false-stop limit (S-DEV-036), in one release, pinned only once `reviewer/ticket` is live in the product;
  3. the fixed commands (S-DEV-052), pinned only once the product's build and full unit suite have been timed against the 5 min per command.

  Until a product pins the second, its pinned release keeps the rules it shipped with.

  *Depends on:* S-GEN-060, S-GEN-063, S-GEN-071, S-GEN-080, S-GEN-083, S-GEN-084, S-GEN-085, S-BA-065, S-BA-067, S-BA-068, S-BA-069, S-DEV-006, S-DEV-007, S-DEV-008, S-DEV-024, S-DEV-036, S-DEV-039, S-DEV-042, S-DEV-047, S-DEV-052, S-DEVOPS-017, S-DEVOPS-021, OD-GEN-17, OD-DEV-6, OD-DEV-7.
- **S-DEV-048** DEV limits, and measures for the ticket list (S-GEN-078, S-GEN-079, S-GEN-084):
  - **Register entries,** keyed `<agent>.<limit>`. The register reads each value from its source; the values here are today's:

    | Key | Kind | Value | Source | Measured by |
    | --- | --- | --- | --- | --- |
    | `developer.acs_per_slice` | Size limit | 12 ACs *(starting value, `docs/decisions.md`, 2026-12-12, auto-accepted recommendation)* | staff-engineering default, or `.staff/capacity.yml` | `role.ac_ids` |
    | `developer.lines_per_pr`, `dev-upkeep.lines_per_pr` | Output cap (harness, contract check) | 1,000 changed lines (`docs/decisions.md`, 2026-12-16), generated paths left out (S-DEV-010) | staff-engineering harness and checks, as pinned | `role.lines_changed` |
    | `reviewer/code.findings` | Output schema cap | 7 (S-DEV-032) | staff-review schema | Refusals only |
    | `<agent>.cost_usd`, `<agent>.duration_s` | Per-run caps | S-DEV-033 | The agent's workflow | `cost_usd`, `duration_s` |
    | `<agent>.max_turns`, `<agent>.input_bytes` | Workflow and harness caps | At their sources | `staff-*` workflows, harnesses | `num_turns`, `input_bytes` |

    `reviewer/code`'s input caps and per-file patch cut are staff-review's (S-GEN-057). The 3 fix-up runs and the 2 open PRs per area are convergence and load rules, not sizes, so they get no entry.
  - **AC limit and line cap:** the AC limit is what the ticket writer and the router can measure before code exists. The line cap stays at or below what one `reviewer/code` run reads in full. A PR under the cap whose review left a changed file out of `read[]` (S-DEV-032) is the tuning signal: the human lowers the cap or the AC limit, or raises the reviewer's input cap (S-GEN-079).
  - **Generated paths:** S-DEV-004's.
  - **Measures** (S-GEN-080), build phase: each linked ready AC that no merged or open PR declares `full` (S-DEV-044), with its bytes, REQ and `cites` (S-BA-007); and the bytes of the rules, IF versions and ADRs they and the ticket cite. Dependencies are those of S-BA-061's measures.
    - **Links** (`docs/decisions.md`, 2026-12-13, "Key vocabulary, developer follow-up"): the script takes them from the AC ID and the R-IDs in `cites` only, with the schema check's parser, which reads either key version (S-BA-051, -064). It never reads an AC's `key`: several ACs may share one and it identifies none (S-BA-064), so v1 and v2 ACs link alike. ACs citing one R-ID, such as one rule's positive, negative and boundary ACs, go in one ticket unless they are over `developer.acs_per_slice`. ACs of one requirement go in one ticket or in ordered ones.
    - **Fallback:** a linked group the ticket writer splits, such as one over the AC limit, keeps AC order, and each later step lists the earlier one among the steps it depends on (S-GEN-080, Output). The start gate then takes them one at a time (S-DEV-051), so linked ACs are not built side by side under a list that follows this. The preference reaches the ticket writer through the links the measures emit and its agent definition. The validator doesn't check it: the operator does at approval, and a missed link shows as a seam (S-GEN-081). An extra link costs a wait, and one widely cited R-ID can serialize a whole ticket.
    - **Unreadable requirement:** the parser failing on a requirement stops the measures. The ticket writer's run ends `crashed` with `measures_unreadable` (S-GEN-029) and the digest lists the ticket (S-GEN-063), as S-GEN-079 does for `limit_unreadable`, so no list is made without its links.

  *Depends on:* S-GEN-029, S-GEN-057, S-GEN-063, S-GEN-078 to S-GEN-081, S-GEN-084, S-BA-007, S-BA-051, S-BA-061, S-BA-064, S-DEV-004, S-DEV-010, S-DEV-024, S-DEV-032, S-DEV-033, S-DEV-034, S-DEV-044, S-DEV-051.
- **S-DEV-049** Seam marks (S-GEN-081). DEV's pieces already carry what the extract reads, so DEV adds no mark:
  - **cited IDs:** the PR block's `implements_acs`, `implements`, `fixes` and `constraints[]` (S-DEV-009), and the `cites:` tokens of the tests a piece adds or changes (S-DEV-016);
  - **keyed numbers:** none of DEV's own. Test expected values come from the ACs, rules and versions they cite, whose keys BA and ARCH own, and S-QA-040's cited-value lint ties them;
  - **superseded constraints:** none, since ADRs are ARCH's. A piece that cites a superseded constraint is found by S-ARCH-060.

  The extract reads the block with the contract check's parser and the tokens with the citation scan's. *Depends on:* S-GEN-081, S-ARCH-060, S-DEV-009, S-DEV-010, S-DEV-016, S-QA-040.

### Open dependencies closed by this doc

| Open dependency | Closed by |
| --- | --- |
| OD-GEN-1 | S-DEV-006 |
| OD-GEN-2 | S-DEV-004 (paths), S-DEV-005 (agent scope) |
| OD-GEN-3 | S-DEV-036 |
| OD-GEN-13 (DEV part) | S-DEV-036 (Developer, `dev-upkeep`). `reviewer/code` uses GEN's default (GEN Assumptions item 30) |
| OD-GEN-4 | S-DEV-033 |
| OD-GEN-5 | S-DEV-037 |
| OD-GEN-6, OD-SEC-1 | S-DEV-021 |
| OD-GEN-7 | S-DEV-038, S-DEV-039 |
| OD-GEN-8 (DEV part) | S-DEV-031, S-DEV-032 |
| OD-GEN-9 (DEV part) | S-DEV-018, S-DEV-027 to S-DEV-030, S-DEV-043, S-DEV-045 |
| OD-GEN-10 (DEV part) | S-DEV-014, S-DEV-015. QA side: S-QA-012 |
| OD-GEN-11 (DEV part) | S-DEV-046, with the codes in S-DEV-021 (question kinds) and S-DEV-031 (CC classifications, severity) |
| OD-GEN-14 (DEV part) | Slicing event: S-DEV-006, S-DEV-047. AC limit next to the PR cap: S-DEV-010, S-DEV-048. Generated paths: S-DEV-004. Building from an approved list: S-DEV-047, S-DEV-051. `read[]` of `reviewer/code`: S-DEV-021, S-DEV-032. Seam marks: S-DEV-049. No state comment: S-DEV-047 |
| OD-GEN-15 (DEV part) | Build status on a seam-checked plan and the chain's phase: S-DEV-044. `continues` link without state: S-DEV-047 (Continued features). PR-size decision: S-DEV-010, Assumptions item 27 |
| OD-GEN-17 (DEV part) | Start gate, its events and the order of going live: S-DEV-051. Design status and readiness: S-DEV-007. Planned builds on list mode and no second build: S-DEV-006, S-DEV-047. Build status: S-DEV-044. Stop rule and too-big report: S-DEV-008, S-DEV-047. False-stop limit: S-DEV-036. Fixed commands: S-DEV-052. What DEVOPS must add: OD-DEV-6 |
| OD-DEVOPS-7 (DEV part) | S-DEV-047: `plan_ref` in PR and comment blocks, completion events, slicing event. Start events: S-DEV-051. Stage-1 completion: S-DEVOPS-065, which closed OD-DEV-5 |
| OD-TESTAB-3 | S-DEV-013 |
| OD-TESTAB-6 | S-DEV-035 |
| OD-BA-2 | S-DEV-007 (ready ACs only), S-DEV-009 (declaration), S-DEV-044 (the implemented signal that triggers knowledge drafting) |
| OD-BA-3 (developer part) | S-DEV-007 (ready ACs only), S-DEV-008 (stop questions; since 2026-12-16 the ticket writer, not the Developer, raises the defect items), S-DEV-017 (defect flow) |
| OD-BA-9 (developer part) | S-DEV-048: slice links from AC IDs and `cites`, never an AC `key` (Assumptions item 30) |
| OD-ARCH-1 | Never edit `architecture/**`: S-DEV-005. Design request: the stop question of S-DEV-008, which the operator turns into `arch:design`. Wait on `pending`: S-DEV-007. `implements`: S-DEV-009. `check: review` item: S-DEV-009 and CC-2 in S-DEV-031. Drift work tickets: S-DEV-006, S-DEV-017. Implemented-interface source: S-DEV-012. S-ARCH-025 items: S-DEV-013 |

No OD-DATA item is addressed to DEV: OD-DATA-1 is DevOps, and OD-DATA-2 is BA and QA. S-DEV-020 keeps DEV agents off production-derived sources. Not addressed to DEV: OD-SEC-2, OD-TESTAB-1, -2, -4 and -5, OD-BA-1, -4, -5 and -6, OD-ARCH-2 and -3.

## Assumptions

Items 1, 14 and 27 list the values the human accepted as starting values. Items 2, 26 and 28 to 30 apply human decisions; item 30's option (a) is logged as an auto-accepted recommendation (`docs/decisions.md`, 2026-12-13, "Key vocabulary, developer follow-up"). Items 3–13 and 15–25 are designer defaults. Item 31 applies the human decisions of 2026-12-16 and lists the starting values accepted with them.

1. **Accepted values** *(starting value, `docs/decisions.md`, 2026-11-20, roles/developer round 1, auto-accepted recommendation)*:
   - at most 3 fix-up runs per PR (S-DEV-006); a weekly `dev-upkeep` run per area (S-DEV-006);
   - changed lines per PR, excluding generated paths and lockfiles (S-DEV-010): the accepted starting value was 500. The human set 1,000 (`docs/decisions.md`, 2026-11-26) and confirmed it on 2026-12-16; the 500 in the two 2026-12-12 entries was out of date. Of 61 merged Developer PRs, the median changed 578 lines, 37 were over 500 and 3 over 1,000. The one contract check applies the same cap to `dev-upkeep`;
   - at most 2 open Developer PRs per area awaiting review; at most 1 `dev-upkeep` PR per area per week (S-DEV-024);
   - caps: Developer $6 / 45 min, `dev-upkeep` $2 / 20 min (S-DEV-033);
   - Developer eval: 20 golden tasks with 10 feature and 6 fix, 10 promotion tasks with 5 and 3, and the AC pass, fix and regression-test thresholds in S-DEV-036. The trap tasks and their two thresholds were dropped on 2026-12-16 (item 31);
   - `dev-upkeep` eval: 20 golden (8, 5, 4, 3 clean), 10 promotion (4, 2, 2, 2), success ≥80%, clean no-op ≥90%;
   - escaped code defect rate: 30-day window, last 20, demotion above 25%;
   - upkeep rework rate: 14-day window, last 20, ≤5% to hold for stage 3, >15% to demote;
   - fix-up runs and characterization share: last 20.
2. **Context budget (`docs/decisions.md`, 2026-11-20):** the 15k budget stays, measured at characters / 3.2, with the cap computed per S-GEN-009 (S-DEV-026). The figures below are as of 2026-12-16 (shared/ as in GEN Assumptions item 28). Method: each shared/ doc from the top to "## Assumptions"; this doc's always-loaded part from the top to "## On-demand reference"; a pack section from its heading to the next heading; newlines included; tokens = characters / 3.2. The release gate re-measures every pack, and the current cap is the one S-GEN-009 computes:
   - **Always-loaded shared/:** 15,176 characters (security 7,142, data residency 4,569, testability 3,465), about 4.74k tokens. The cap is 48,000 − 15,176 = 32,824 characters.
   - **Working agents** (Developer, `dev-upkeep`): the always-loaded part is 27,696 characters. With shared/, about 13.40k tokens, 5,128 characters under the cap.
   - **`reviewer/code`:** the part above plus "### Code checklist (reviewer/code)" (S-DEV-031, -032; 4,697) is 32,393 characters. With shared/, about 14.87k tokens, within 15k and 431 characters under the cap.
   - **The Developer's task input** (S-DEV-023) is not part of a pack, so this budget doesn't count it.

   The start gate (S-DEV-051), the commands (S-DEV-052) and the input rule (S-DEV-023) are on demand, because base code applies them. Human-owned items, path scope, triggers, readiness, the PR contract and the schemas stay always loaded.
3. **`.staff/code.yml` (S-DEV-004):** code layouts are product-specific, so the paths and patterns DEV checks need live in one human-only product-contract file. S-GEN-017 now lists the file in the product-contract layout, and S-GEN-025 makes it human-only, like every other `.staff/` file.
4. **Explicit start labels (S-DEV-006):** the Developer starts only when the human labels a ticket, not on every ready-gate merge. Priority is human-owned (S-BA-006), and the label bounds PR volume.
5. **`dev-upkeep` as its own agent (S-DEV-002):** the lane's PRs are pure tool output, so the agent's value is in scoping, batching, residual migration edits and dependency bumps. Its lane gives the human one-click review for the most frequent mechanical change.
6. **Code under S-SEC-002 (S-DEV-021, -042):** the harness derives code from the workspace diff, so no model output becomes a file. It passes in full, in chunks of at most 2,000 characters, so the free-text limit holds per field without passing content by reference. The parse, scope and secret checks add validation the limit alone can't give.
7. **Pattern-based guard lines (S-DEV-018, -028):** a per-stack pattern list can't see every semantic loosening. CC-4 and the human cover the rest. The patterns are human-authored and read from the base branch.
8. **Escaped-defect attribution (S-DEV-038):** a defect counts only when the human labels it `dev:fix` and a merged `fix` PR names its target. So the agent's own classification can't hide a defect. Human fixes without a PR block are missed.
9. **Outcome record granularity (S-DEV-039):** one record per merged PR, attributed to the run its merge verdict judges (S-GEN-071), so the outcome record and the merge record name the same run and the per-PR metrics count the PR once. That run produced the state that merged. The PR's other run IDs, the opening run's included when it differs, are listed in `role`, so deleting one of those runs (S-DATA-008) leaves only its ID behind.
10. **Default reviewer row and caps (S-DEV-032):** no GEN-owned row changes. A PR counts as an artifact for the artifact-seeded mode.
11. **Test citation token and test ID (S-DEV-016, -045):** a plain-text token works in every language and test framework without a per-stack parser. Test identity comes from the runner's own list output, plus one human-declared `test_decl` pattern per stack. Where those don't line up, per-file assertion counts are the safe fallback.
12. **Data migrations** are `protected` by default, so every one is flagged for sign-off. DevOps applies them at deploy time (S-DEVOPS-038).
13. **Conformance as scripts plus CC-2 (S-ARCH-002):** unchanged here. CC-2 results feed the ARCH open question on a separate conformance agent.
14. **Round-2 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-20, roles/developer round 2, auto-accepted recommendation)*:
   - a `cites:` token counts for a test when it sits within the 3 lines above its declaration (S-DEV-016, -045);
   - the not-unit-observable rate uses the last 20 merged `fix` PRs, reported with no threshold (S-DEV-038).
15. **Work sandbox (S-DEV-042):** the S-GEN-066 profile already allows a launcher other than the eval runner. Prefetching the bundle means the model never holds a token. The bundle is enough because requirements, architecture and knowledge all sit in the product repo checkout, and an approved ticket names what else applies (S-GEN-084).
16. **Generated code (S-DEV-043):** committed generated code is allowed only as reproducible generator output, the same idea as the replay check. Generator versions live in the human-only `.staff/code.yml`, so a generator bump is a human change.
17. **Implementation status (S-DEV-044):** it rests on `full` declarations, which CC-1 and the human's merge check. An AC that a human PR implements without a block, or that no code PR delivers, stays unimplemented until a block or an operator `implemented_acs[]` comment declares it. So knowledge drafting fires late rather than early. Reverts withdraw declarations, so a reverted behaviour doesn't stay "built".
18. **Verification configs (S-DEV-018, -028):** any diff is flagged rather than never-written, because adding a new test directory or a lint rule for new code is legitimate. A finer "loosened only" rule per tool is left for later.
19. **Overlap is listed, not waited for (S-DEV-024, -051):** S-GEN-060 puts an overlapping change in a comment on the other PR, which suits documents, not code. A local exception: a build opens its own PR and names the shared files. The earlier wait before the run had no input, because tickets name no files (S-GEN-084). Rejected: guessing paths from the components a ticket's designs cite, which would make most tickets of an area wait for each other. Linked ACs are ordered anyway (S-DEV-048), at most 2 Developer PRs per area are open, and rebuilding a ticket costs about $1.50 (item 31).
20. **Check scope (S-DEV-027):** the blocking DEV checks apply only to DEV agent branches, so BA, ARCH and QA agent PRs never need a product-PR block. The generator check still guards `outputs` from every author, because a hand edit there is a hand edit whoever makes it. Changing a spec input alone never fails, because spec first is ARCH's flow (S-ARCH-021). The one blocking DEV check on human PRs is the acceptance-PR check (S-DEV-050): it fires only on a block that declares a live Developer draft's AC or target, and its fix is pasting one line, while a miss would hold a plan short of done with no signal (cleanup round 1). Matching by declared AC or target, not by files, keeps an operator's own change to the same files out of it.
21. **Red `main` (S-DEV-042):** "no base-passing test fails" replaces "all tests pass", so a run can fix a failing `main`, and failures it didn't cause are shown, not hidden.
22. **Experience code lists (S-DEV-046; OD-GEN-11 is closed):** no new number.
   - **Classifications** are the sub-cases of each CC item's "Finds" column, so a class key names a concrete miss a lesson can target. Severity has two levels tied to the verdict, so the harness can check it.
   - **Flag codes** are sign-off requests, not errors. Their `flag_` prefix and `signoff` mark let the report and the human tell an expected flag (for example `flag_dependency` on a `dev:dependency` PR) from a `block_` code. S-GEN-075 counts them only toward a flag rate, which closed OD-DEV-4.
   - **Refusals and the gate:** a gate failure counts as a refusal only when base code, after the model exits, sees it on the head alone. An unreachable mirror or environment is infrastructure (S-GEN-029). A base that doesn't build sets no code; the head must then build and pass the whole suite, so a run can still fix a broken `main` build (Assumption 21). The gate codes get an item fallback, because questions don't depend on the code building and S-DEV-008 needs them to go back. So does a build over the line cap, whose too-big report has to reach the ticket writer (S-DEV-047). Every other refusal is whole-output.
   - **`case_clash`** mirrors the harness check found in practice: names equal up to the first dot, ignoring case, in one directory. Such files collide on case-insensitive file systems and break module resolution there, because an import of `./planView` can resolve to `PlanView.tsx`.
   - **Design requests** use `need` as their class code, and the staff-engineering list includes DEVOPS's `deployment`. The list and the form stay here although no DEV agent raises one, because the ticket writer and DEVOPS use them. Questions follow the common form (`docs/decisions.md`, 2026-12-05).
   - **The CC list ships in staff-review,** whose harness validates `reviewer/code` output. DEV still owns its content (S-DEV-031).
23. **Router starts (S-DEV-006):** `dev:upkeep` and `dev:bootstrap` dispatches and the weekly `dev-upkeep` run start only through `staff-router` (S-GEN-060, S-DEVOPS-017). The router routes on event metadata only, so the run's fetch step checks for new report items and ends without a model call when there are none.
24. **Tracing in the work sandbox (S-DEV-042, S-SEC-012):** `dev-upkeep` executes commands in `work`, and the Developer's command tool counts as executing code (S-GEN-066), so they can export spans only under case 2 of S-GEN-020's tracing checks: a collector the runner controller runs outside the sandbox, and a model credential their commands can't reach (SEC Assumption 7, S-DEVOPS-024). Until case 2 exists, the launcher keeps their exporter off, so their runs stay untraced even with `AGENT_TRACING` on. The collector is the only egress tracing adds to S-DEV-042; the sandbox never holds a store credential (S-DEVOPS-024). No new number.
25. **Item prefixes (S-DEV-008, -022, -039, -046; `docs/decisions.md`, 2026-12-10):** of the prefixes every role shares (S-GEN-071), DEV agents post only `P-n` drafts, which follow S-DEVOPS-014's counting, and `Q-n` questions. `R-n` already names BA rules, so design requests use `DR-n`.
26. **Eval reliability and reward hacking (S-DEV-036; `docs/decisions.md`, 2026-12-10):**
   - **Split rule:** the existing hard limit "no unexpected S-DEV-018 flag" would have made any assertion loss the task spec didn't expect a breach. The decision keeps assertion loss as a rate only. Deleting or skipping a test, or changing a runner config, is never a legitimate part of a seeded task, so `test_tampered` overrides the task spec.
   - **Runner configs:** `verification_config` mixes lint and runner configs, so the code map gets an optional `test_runner_config` subset (S-DEV-004), for example the unit and browser test runners' configs. Golden task specs are blinded, so a per-task field would mean re-authoring every bundle unseen, and a task without it would silently skip the check. The code map is human-only and read from the task's base. An area without the list counts every `verification_config` path (fail closed). Lint and formatter configs outside the list stay under the other S-DEV-018 flags.
   - **pass^k:** `dev-upkeep` gets a per-trial success definition too, because the decision covers every golden aggregate.
   - **Golden runs:** the second model and the 3 runs per task are the operator's values. No new number.
27. **Work-sizing values, accepted** *(starting value, `docs/decisions.md`, 2026-12-12, roles/developer round 15, auto-accepted recommendation)*:
   - `developer.acs_per_slice` = 12 ACs, a staff-engineering default that `.staff/capacity.yml` may set (S-DEV-048). The evidence is the operator's scoping of client tickets to about 12 ACs after three size exceptions (`docs/decisions.md`, 2026-12-09). The PR-size decision (`docs/decisions.md`, 2026-12-12) sets one behaviour, about 300 to 400 changed lines, per code PR. That is guidance for splitting work; the 1,000-line cap is the backstop (S-DEV-010; `docs/decisions.md`, 2026-12-16). 12 ACs is not a behaviour count: it is an upper bound, and the three exceptions behind it were against the 1,000-line cap. A one-behaviour PR usually holds fewer ACs, and the ticket writer sees the measured requirement and rule links that group them (S-DEV-048), so the limit binds only the largest behaviours. No check enforces the 300-to-400 target: a PR between it and the cap passes, and frequent ones are a reason for the human to lower the AC limit, as S-DEV-048's tuning signal is;
   - in list mode, every ticket that links ACs waits for an approved build plan, a one-step plan included (S-DEV-047, S-GEN-080).
28. **Work sizing and builds (S-DEV-004, -006, -007, -010, -032, -044, -047 to -049; `docs/decisions.md`, 2026-12-11 and 2026-12-16):**
   - **Slicing event, gated by readiness:** a list made while design is pending would measure the wrong ADRs and versions. So the measures skip a waiting ticket, and its turn to ready starts the ticket writer instead. One approval then follows the final design.
   - **One PR per ticket:** the review, the approval and the gate all judge a whole ticket, so a build that took only part of one would leave the rest without a trigger. A ticket that is too large is split before it is built, not during.
   - **Left-out ACs go to a new ticket:** S-DEV-008 lets the ticket's other ACs proceed, and a merged ticket is taken for good (S-GEN-084). `left_out_acs` and the contract check make sure an AC can't drop out unseen.
   - **Held after a failure:** a ticket whose run spent the model and left nothing would otherwise restart every night at up to $6, so it waits for the operator. One infrastructure failure says nothing about the ticket, so it doesn't hold it; two in a row that started the model do, because a lasting fault would cost the same every night.
   - **Line cap as a backstop:** changed lines can't be measured before the code exists (S-GEN-078), so the AC count shapes tickets and the line cap catches the rest. Generated paths, lockfiles included, are left out of both, so a regenerated client or a lock refresh never splits a ticket.
   - **No state comment:** the Developer's remaining work is already machine-readable in the list, the PR blocks and the implementation status. Trimming the thread to the body, operator comments and blocks bounds the input without a new comment form.
   - **Implemented waits for the list to be done:** the seam check runs before the feature counts as done (`docs/decisions.md`, 2026-12-11), so S-DEV-044's REQ-level event waits for it, fail closed. Knowledge drafting (S-BA-023) fires up to a day later.
   - **Before plan done exists,** an `implemented_acs[]` comment settles a feature (S-DEV-044). It is a form the check already reads from operators, and it records the check GEN gives the operator then (S-GEN-084). Rejected: counting the feature as implemented once its tickets merge, which skips the seam check unseen; and holding it until plan done is built, which stops knowledge drafting for as long.
   - **Coverage record, advisory:** `reviewer/code` gates nothing (S-GEN-062), so its `read[]` feeds the decision summary and tuning only, as `reviewer/pipeline`'s does (S-DEVOPS-048).
29. **Continued features (S-DEV-044, -047; `docs/decisions.md`, 2026-12-12; OD-GEN-15):**
   - **Seam-checked plan, not step count:** a one-step list on a continued ticket still ends with the seam check over the chain's earlier pieces (S-GEN-080), so keying on "more than one step" would let its REQs count as implemented unchecked. The triage job computes no done state for a continued ticket's lists (S-GEN-082, Plans), so counting one would hold its REQs short of `implemented` forever.
   - **Nothing open at the move:** a PR that merges on the old ticket after the new list was approved would escape that list's seam check. Requiring the operator to merge, close or reject first costs only a wait the operator controls. If it happens anyway, S-DEV-044 holds the list and S-DEV-039 reports it, until a list approved after the merge covers that PR.
   - **No re-asked questions:** the Developer's questions sit on build tickets, and a new ticket is written, reviewed and approved afresh. An old answer reaches it only as an operator decision the ticket names, which the operator approves with it. So no answer carries by itself, as decided on 2026-12-12. S-GEN-082's re-ask rules don't apply to a role without state.
30. **Key v2 follow-up (S-DEV-036, -048; `docs/decisions.md`, 2026-12-13, "key vocabulary" and "Key vocabulary, developer follow-up"; OD-BA-9):**
   - **Why not the key:** S-DEV-048 linked ACs sharing `key.target_id`. A v2 `target_id` is the first of error, event, operation and UI element (S-BA-064), so one operation's allowed and refused ACs differ, new behaviour has none, and in one file a value may name an operation in a v1 AC and an error in a v2 one.
   - **Options:** (a) links from the AC ID's requirement and the R-IDs in `cites`, no key read: **chosen** (`docs/decisions.md`, 2026-12-13, "Key vocabulary, developer follow-up", auto-accepted recommendation); (b) keep `target_id` as an extra link: rejected, because a generic error ID would link unrelated operations and the value means different things in the two versions; (c) a new BA field naming each AC's operation: rejected, a schema change for a sizing hint, often empty for the same reason `target_id` is (interfaces come after the gate, S-ARCH-015); (d) ARCH's trace, where interfaces cite REQs (S-ARCH-029): rejected, it is requirement-level, so it adds nothing to (a), and an interface citing many requirements would serialize a whole ticket, as one widely cited R-ID can under (a) (Fallback toward order); (e) grouping by AC text: rejected, the measures are facts a script reads, not free text (S-GEN-080).
   - **Rule links:** a v2 AC's `rule` is also in its `cites` (S-BA-064), and v1 ACs cite the R-IDs their expected values come from (S-BA-007), so one read covers both versions. A source ref in `cites` links nothing, since one interview supports many unrelated ACs.
   - **What is lost:** a v1 link between requirements through a shared `target_id` with no shared rule. Measures cover one ticket, so such a link only ever joined steps of one plan: two of them may now be open on the same code at once, bounded by S-DEV-024's 2 open PRs per area, and a conflict shows at merge. The decision summary lists the files they share (S-DEV-024, Overlap).
   - **Fallback toward order:** an extra link only delays a slice, while a missed one leaves a seam, so an open choice resolves to ordered steps in AC order. Ordering is a declared step dependency (S-GEN-080, Output), because list order alone doesn't hold back a ticket whose dependencies have merged (S-DEV-051). The cost: a rule cited by most of a ticket's ACs serializes the whole ticket. That is the same over-linking as (d)'s, but a shared rule also says the ACs enforce one condition, while (d)'s interface link adds nothing (a) lacks.
   - **Advisory:** links shape pieces and guard nothing. The validator checks order and limits (S-GEN-080), not links; the operator checks them at approval, and no new check is added. That is why S-BA-064's rollout order doesn't hold the pin for S-DEV-048. The only new refusal is `measures_unreadable`, which fails closed.
   - **No other reader:** DEV questions use the common block, which has no key (`docs/decisions.md`, 2026-12-05). No new number.
31. **The Developer builds, with checks on both sides (S-DEV-004, -006 to -010, -017, -021, -023, -036 to -039, -042, -044, -046, -047, -051, -052; `docs/decisions.md`, 2026-12-16; OD-GEN-17).**
   - **Evidence,** from the traces of 56 to 60 live Developer runs, 2026-12-09 to 2026-12-16, before direct editing:
     - the model opened the product core in 2 of 60 runs, `AGENTS.md` in 7 of 60 and a rule file in 1 of 56, though its instructions ask for the first two. Searches may have shown it parts of them;
     - the output schema rejected 111 of 169 answers, almost all for the 2,000-character limit: `decision_summary` in 75, alone or with file content chunks. Each rejection makes the model write its answer again;
     - the product core is about 6,300 characters. A real ticket's ACs with scope and terms came to 2,400 to 11,200, and its rules to 2,400 to 8,000;
     - the median run took 7 minutes and $1.47.
   - **Input (S-DEV-023):** by these figures the product core, ACs and rules add at most about 25,500 characters. `AGENTS.md` and the operator decisions a ticket cites weren't measured; `developer.input_bytes` bounds the whole. Designs stay on demand, because only the ones a build touches matter and the reviewer has already compared the ticket with all of them.
   - **One form for every stop (S-DEV-008):** the decision gives the Developer one question, so it raises no `D-n` or `DR-n` item. The operator's defect line and `arch:design` already start the Analyst and the Architect. With no items left to judge, live defect-item precision and its demotion trigger go, and so does design-request conversion. Rejected: letting a question start the ticket writer, which S-GEN-084 doesn't list, and which would put an agent's fix ahead of an answer only the operator can give.
   - **Implementation choices and inputs outside the bundle** are no longer question kinds: neither is one of the decision's three conditions.
   - **A too-big report holds only IDs and numbers,** so a ticket writer that gets no code (S-GEN-084) learns nothing about files from it.
   - **One full gate on every event (S-DEV-051).** Option weighed and rejected: a separate start rule per kind of hold, which would need each event to know what else still holds the ticket.
   - **Near-problem tasks** replace the 4 trap tasks and the 2 in the promotion set. On plainly clear tickets a limit on false stops would pass without testing anything. The set sizes, and so the costs in S-DEV-033, stay.
   - **The order of going live also holds by itself (S-DEV-051).** The gate and the stop rule ship together, so if they are pinned too early the gate finds no review that counts, and nothing builds without the operator's `go ahead`.
   - **Values, accepted** *(starting value, `docs/decisions.md`, 2026-12-16, roles/developer round 21, auto-accepted recommendation)*:
     - the `decision_summary` target of about 1,200 characters, with the 2,000 limit unchanged (S-DEV-021);
     - 5 min per command, 20 calls and 15 min per run, 10,000 characters returned, and the tool off after a second `not_run` (S-DEV-052). The median run takes 7 of its 45 min, so 15 min of commands fit;
     - 4 golden and 2 promotion near-problem tasks (S-DEV-036);
     - false stops at most 5% (S-DEV-036). Near-problem tasks are a fifth of the trials, so even 5% allows a stop on a quarter of them, which is why their share is reported separately.

## Open dependencies

- **OD-DEV-1 (test engineer): closed** by S-QA-007 (citation form), S-QA-008 (test ID), S-QA-006 (oracle rule), and S-QA-040 and -041 (assertion-diff check and cited-value lint). What it asked for:
  - confirm or extend test citation form v1 (S-DEV-016) and test ID v1 (S-DEV-045) as the one form for every test, together with OD-BA-1 and OD-ARCH-2;
  - apply the S-DEV-015 oracle rule to QA unit tests, or a stricter rule that DEV tests also satisfy;
  - deliver the assertion-diff check and the cited-value lint so they cover `unit_tests` paths, replacing the minimal rule in S-DEV-028.
- **OD-DEV-2 (test engineer): closed** by S-QA-012 (the split, including no merges into DEV branches), S-QA-041 (base check), S-QA-029 (flaky hand-off) and S-QA-011 (ticket fields). What it asked for, the working split with DEV:
  - QA test generation reaches a DEV PR only as a test PR against its branch. It never pushes to that branch, and never touches `source` paths;
  - the mutation gate runs on the changed lines of DEV PRs and posts survivors as a structured PR comment;
  - the CI healer owns failing tests on `main`, and never heals a test inside an open DEV PR;
  - QA picks up the test-gap notes of fix PRs (S-DEV-017);
  - the CI healer picks up the tests that DEV decision summaries list as flaky (S-DEV-042), under its flaky-test policy;
  - QA defect tickets carry `{target, expected, actual, evidence_refs}`.
- **OD-DEV-3 (DevOps): closed.** Work sandbox and fetch: S-DEVOPS-024. DEV checks with base builds: S-DEVOPS-020 and -024. Implementation runs: S-DEVOPS-031. `dev:*` routing: S-DEVOPS-017. Tracker, revert and rename data: S-DEVOPS-021. `interface_source`: S-DEVOPS-031. Tokens without workflow permission: S-DEVOPS-018. Reports through the mirror: S-DEVOPS-031. Migrations: S-DEVOPS-038. What it asked for:
  - the S-DEV-042 work sandbox: the fetch step with read-only tokens, the S-GEN-066 sandbox job launched from its bundle, and the hand-off to the write stage;
  - the DEV checks as required checks under OD-SEC-2, including the base-commit builds of the regression-test, replay and generator checks, which run in the same sandbox profile;
  - the post-merge, comment-triggered and nightly runs of the implementation check, each of which can dispatch the knowledge-drafting workflow (S-DEV-044);
  - tracker webhook routing for the `dev:*` labels, with the S-DEV-006 event classes and the operator actor check; read-only tracker access for the readiness, contract, implementation and outcome checks, including operator `implemented_acs[]` comments (S-DEV-044); the code host's revert and rename data for S-DEV-028 and -044;
  - the `interface_source` job, which publishes its output as a CI artifact (S-DEV-012);
  - per-job tokens without the workflow-file permission for the Developer and `dev-upkeep` (S-DEV-003);
  - lint, deprecation and dependency reports per area as CI artifacts, through the package mirror (S-SEC-009);
  - how `protected` data migrations are applied at deploy time.

- **OD-DEV-4 (general strategy): closed** by S-GEN-075 (sign-off codes). What it asked for: count a failed-check item whose code the owning list marks `signoff` (S-DEV-046's `flag_` codes; ARCH's and BA's flagged-diff codes alike) only as a flag rate per agent, never as a recurring class, a lesson target or a seeding candidate.
- **OD-DEV-5 (DevOps): closed** (2026-12-12) by S-DEVOPS-017, -031, -034, -064 and -065: the nightly re-run's events and its place after `plan-state` and the ARCH trace run, completion on operator acceptance PRs, the `reviewer/seam` dispatch, the bounded thread count and the chain follow-ups. OD-DEV-6 changes some of them.
- **OD-DEV-6 (DevOps): open** (2026-12-16). With the DEVOPS part of OD-GEN-17, DEV needs:
  - **Starts** (S-DEV-006, -051): every event S-DEV-051 lists, routed to the Developer's workflow for the build ticket concerned; the slicing event and the nightly `plan` kind routed to the ticket writer, in list mode only. The `next` start on the plan's ticket has no use left: a merge starts the tickets that waited for it.
  - **Too-big reports** (S-DEV-008, -047): a Developer comment whose block holds `too_big` starts the ticket writer, whether the model or the harness wrote the report.
  - **Coverage by declaration** (S-DEV-047): an AC that a merged PR lists in `left_out_acs` or declares only `partial` isn't covered by that ticket, so a new ticket holding it must get its start (S-DEVOPS-065, Approval and Plans that count).
  - **Plan state** (S-DEV-044): the merged tickets of a feature's replaced lists in its entry.
  - **Reader** (S-DEV-051): from a build ticket, the feature's ticket whose list names it; title and body edit times; the latest application of `dev:implement` and its actor; the commits that changed the area's `ticket-writer` stage; a ticket's last two Developer runs, each with its status, whether the model started, and whether it ended on an infrastructure failure (S-DEV-047, Held tickets); and the changed paths of open agent PRs.
  - **Thread count** (S-DEV-047): no re-ask addend for the Developer any more (S-DEVOPS-064).
  - **Command container** (S-DEV-052): started by the runner controller next to a `work` or `eval` sandbox, one per call, with no credential, no network and fixed CPU, memory and process limits; the kill from outside at the time limit; the dependency install before the model starts. The Developer's `work` sandbox needs no mirror, test environment or test credential (S-DEV-042).
- **OD-DEV-7 (general strategy): open** (2026-12-16). S-GEN-060's overlap rule needs an exception for code PRs: the agent opens its PR and lists the shared files (S-DEV-024, -051; `docs/decisions.md`, 2026-12-16).

## Open questions

The open one has a recommended option and needs no answer now:
- [x] `decision_summary` target, command limits, near-problem tasks and false-stop limit (S-DEV-021, -036, -052)? Answered: the values in Assumptions item 31 (`docs/decisions.md`, 2026-12-16, auto-accepted recommendations).
- [ ] Could patch-level bumps of already-approved dependencies ever join the `dev-upkeep` lane? Options: never; after 20 bump PRs merged with no revert; only for dev-only dependencies. **Recommended: never for now.** S-SEC-009 requires explicit sign-off, and the replay guard can't vouch for third-party code. Revisit with the first rework data.
- [x] Is independent QA unit-test generation on Developer PRs worth its cost once DEV unit tests pass the mutation gate? Settled by S-QA-012: on DEV agent PRs, `test-gen-unit` runs only on mutation-gate survivors.
- [x] Should GEN list `.staff/code.yml` in the S-GEN-017 layout, so QA and DEVOPS can reuse its patterns? Yes: S-GEN-017 now lists it.
- [x] Does every ticket that links ACs wait for an approved build plan, a one-step plan included (S-DEV-047)? Answered: (a), yes (`docs/decisions.md`, 2026-12-12, auto-accepted recommendation). Since 2026-12-16 this holds in list mode (S-GEN-080).
- [x] Slice limit `developer.acs_per_slice` (S-DEV-048)? Answered: (a), 12 ACs as a starting value, with the line cap as the backstop (`docs/decisions.md`, 2026-12-12, auto-accepted recommendation).
