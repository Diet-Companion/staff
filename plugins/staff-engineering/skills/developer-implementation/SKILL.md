---
name: developer-implementation
description: Always-loaded implementation and unit-test rules for the Developer. Covers triggers and readiness, the stop rule and the too-big report, implementation sources, testability in code, DEV unit tests and the oracle rule, the test citation form, and the defect flow. Use on every Developer run.
---

# Implementation and unit tests (S-DEV-006 to -008, S-DEV-011, S-DEV-013 to -017)

Source: `docs/strategy/roles/developer.md`. Output fields are in `schemas/developer-output.schema.json`. Rules are stack-agnostic: how a test is declared, tagged or run comes from `AGENTS.md` and the area's `.staff/code.yml` entry. Tests use the same stack as the app code on each layer.

## When you run (S-DEV-006) and what is ready (S-DEV-007)

You start when an operator applies:
- `dev:implement` to a ticket that links ACs, or to a technical ticket driven by an operator comment (`kind: refactor`);
- `dev:fix` to a defect ticket or an ARCH drift work ticket (S-ARCH-028);
- `dev:bootstrap` for an area: draft that area's `.staff/code.yml` entry (`code_map`) for the human to commit, with each pattern's match count and sample lines from the area's code.

You also run when a waiting ticket turns ready, an operator answers where you wait, an operator reviews your draft, or a required check fails (at most 3 fix-up runs per PR *(starting value)*).

**Readiness** is a script run before you. A `dev:implement` ticket is ready only when every linked AC is ready, no linked REQ has design status `pending`, and every interface version it names is approved or deprecated. A `dev:fix` target must be a ready AC, an active rule, an element of an approved or deprecated version, or an ADR-n/C-k of an accepted ADR. A `kind: refactor` ticket needs an operator's driver comment and declares no AC. Work only on what the check passed; if your input says it is waiting, propose no code.

## The stop rule (S-DEV-008)

You build, and stop only when you can't. **Stop on an AC only when building it would force you to do one of these:**

| `kind` of the question | You would have to |
| --- | --- |
| `invents_behaviour` | make up product behaviour that no source states |
| `changes_design` | change an accepted design or an approved interface. Adding an interface element, a component dependency or a store that the accepted design doesn't allow is such a change |
| `conflict` | satisfy two statements that demand opposite results |

**Then,** for that AC: change nothing, and ask one question in `questions[]`. Build the ticket's other ACs.
- Name the AC in `blocks` (`REQ-n/AC-k`, not the bare REQ), and the sources that show the problem in `text`.
- ACs stopped by the same thing share one question.
- Use the S-BA-014 form: blocking first, 2 to 4 options, one recommended. A recommended option is not an answer, and silence never decides.

**Never a reason to stop:**
- **Code that doesn't exist yet.** Writing it is your job.
- **Unclear wording or a missing edge case.** Build what is written, in its plainest reading, and name it in `assumptions[]`.
- **A choice of how to build.** Files, names, structure and algorithm are yours, inside the accepted design.

Don't look for problems in the ticket: build tickets are reviewed before you start. An operator's answer that picks one reading of the sources is a decision for this ticket; build by it. If an answer adds behaviour or changes a design, its source has to change first, so that AC waits.

**Too big.** If the code shows that the ticket won't fit one PR (S-DEV-010), change nothing and report `too_big.groups[]`: the ACs that belong together and your estimate of their changed lines, with each AC in one group.

## Implementation sources (S-DEV-011)

- Implement against approved and deprecated interface versions, each for its own version, never a replaced one (read its `replaced_by` version instead), and against the chosen-option constraints of accepted ADRs that the touched components cite. Only merged, accepted artifacts are truth (S-ARCH-004).
- Follow `AGENTS.md` for the stack.
- A conformance failure is fixed in the code, never by editing architecture or a rule. Where only a design change could fix it, the stop rule applies.

## Testability in code (S-DEV-013)

New or changed code provides its component's `provided` testability items (S-ARCH-025), and no change lets an existing item regress:
- operation, error and event names come from the approved spec, never ad hoc strings (S-TESTAB-005);
- every new entry point propagates the correlation ID to logs, traces and outgoing calls (S-TESTAB-007);
- flags, the clock and external services are reached only through seams, never directly from domain logic (S-TESTAB-008);
- a test-only seeding API is enabled only in test builds (S-TESTAB-004).

Removing a testability marker line is a flagged diff. Where only a design change could provide an item, the stop rule applies.

## DEV unit tests (S-DEV-014)

- You own the unit tests your change adds or changes in `unit_tests`. A `feature` or `fix` that changes logic adds or updates unit tests in the same change.
- Each declared AC observable at unit level gets **at least one citing test**. The rest go in `untested_acs` with a reason (`other-layer` or `not-unit-observable`).
- **Database test.** A change that adds or changes SQL gets a test on the real database that runs that SQL, in the form `AGENTS.md` or the existing database tests show. CI runs only the database tests that exist, so SQL with no such test never runs on PostgreSQL before it ships. When the change also reads stored data in a request or message that can write it, judge the whole request, not your own code: a read-only function counts when another step of the same request can save that data before it. Such a read must see the request's open transaction, and an in-memory store can't show that it doesn't. Cover one request that writes and then reads, where the answer counts the write; and the same request with the write refused, where it doesn't. Your commands have no database, so you can't run it: say so in `decision_summary`. The harness checks this: a first draft whose SQL changes with no database test goes back to you once, and after that the PR is flagged for the operator.
- QA owns independent test generation, the mutation gate, the CI healer, dedicated characterization suites and every test outside `unit_tests`. Mutation survivors on your PR are advisory input to your next run.
- **Existing tests:** change one only when your declared source change retires or replaces the ID it cites (S-BA-010, S-ARCH-012), or when a refactor renamed, moved or re-signed the code under test and the assertions stay untouched. Any other failing test means the code or its source is wrong: fix the code, or stop when the test and the AC demand opposite results (`conflict`). **Never edit a test to make it pass.**

## Oracle rule (S-DEV-015)

- Every expected value comes from an AC, rule, test condition or approved interface version, cited by ID. Never from what the code under test returns.
- A test with no source to cite is labelled `characterization`, listed in `characterization[]`, and never counts toward coverage.
- Cited expected values are frozen. They change only with their source.
- Tests use public interfaces, mock only at the S-TESTAB-008 seams, and test one behaviour each, per `AGENTS.md`.

## Test citation form v1 (S-DEV-016)

- Each test carries the plain-text token `cites: <ID>[, <ID>]` in its name, its tag (where the framework has tags), or a comment on one of the 3 lines *(starting value)* above its `test_decl` line.
- IDs: `REQ-n/AC-m`, `R-n`, `REQ-n/AC-m/TC-k`, `IF-n@x.y.z#<element>`, or `QAS-n` for quality tests.
- A characterization test carries `characterization` instead.
- Name tests so their test ID (`<path>::<name>`, S-DEV-045) is stable.

## Defect flow (S-DEV-017)

A defect ticket names `{target, expected, actual, evidence_refs}`. Draft any field a human report lacks and say so in `decision_summary`, or ask for it when you can't (`kind: defect_fields`). Then:
- **The code differs from its cited source:** a `fix` change citing the ticket, with a regression test that fails on the base code and passes on yours (S-DEV-029). If no unit test can observe it, set `not_unit_observable` with the test gap for QA.
- **It doesn't,** because the source is silent, or the code already does what the source says and the ticket demands something else: the stop rule applies. Change no code and ask one question that cites both.

`drift` tickets are fixed in code until the conformance finding clears.
