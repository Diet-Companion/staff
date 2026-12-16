# Architect Strategy (ARCH)

Updated Dec 16, 2026

## Purpose and scope

This doc covers how architecture is decided, recorded and kept true to the code when one human works with agent staff. ARCH comes after BA (`docs/decisions.md`, 2026-11-20). It takes ready requirements, especially quality requirements, and produces what developer, DevOps and test engineer agents build against. It is product-agnostic and stack-agnostic.

It honours the common set in S-GEN-064, plus S-GEN-018. GEN, shared/ and BA decisions are referenced by ID, never restated.

The part under "On-demand reference" is not always loaded (S-ARCH-048).

Markers:
- *(starting value)*: accepted by the human in `docs/decisions.md` (2026-11-20).
- *(proposed)*: awaiting human confirmation. No item is open. Every value in Assumptions item 1 was accepted (`docs/decisions.md`, 2026-11-20).

Named formats and tools are examples.

## Ownership and agents

- **S-ARCH-001** Ownership split:
  - **The human decides** ADR outcomes and the option chosen, technology choices with real trade-offs, components, boundaries, allowed dependencies and data ownership, compatibility policies, breaking changes, conformance exceptions, and accepted quality and testability gaps.
  - **Agents** draft options and trade-offs, write component descriptions, interface specs and quality scenarios, check conformance, and keep the architecture docs current.

  An agent never sets a human-owned field (S-ARCH-020). *Depends on:* S-GEN-001, S-ARCH-020.
- **S-ARCH-002** Agents and checks. The working agents are in staff-engineering (S-GEN-014):
  - **Architect:** drafts ADRs, component descriptions, interface specs and quality scenarios, and raises requirement-defect items and drift questions.
  - **`arch-upkeep`:** keeps component `code_paths` and the overview current after product PRs merge.

  The reviewer is `reviewer/architecture`, the `architecture` artifact type of the shared reviewer. This doc owns its checklist (S-ARCH-031).

  Conformance is not an agent. Structural conformance is a check script (S-ARCH-027). ADR constraints marked `check: review` are an item in the developer's code checklist, which already reads the code diff (CC-2 in S-DEV-031). `arch-upkeep` is separate from the Architect because its trigger (merged code), its eval (diff-seeded mapping) and its stage-3 lane all differ. *Depends on:* S-GEN-014, S-GEN-030, S-ARCH-027, S-ARCH-031, S-DEV-031.
- **S-ARCH-003** Identities:
  - The Architect and `arch-upkeep` run as the staff-engineering identity, and `reviewer/architecture` as the staff-review identity (S-GEN-026).
  - All three use the two-stage split (S-SEC-002) with the schemas in S-ARCH-037.
  - Each agent pushes only to `agent/<agent>/*` branches. The scope lint maps the prefix to the agent's scope (S-ARCH-035), and fails a staff-engineering branch with an unknown prefix closed. This is a consistency check. The security boundary is the plugin's token and path scope, which staff-engineering shares with the developer and DevOps agents (S-GEN-025, S-GEN-026).

  *Depends on:* S-GEN-025, S-GEN-026, S-SEC-002, S-ARCH-035, S-ARCH-037.

## Architecture artifact model

The required fields are in the on-demand reference (S-ARCH-006 to -010). They ship as schemas in staff-engineering `schemas/`, which ARCH agents always load (S-ARCH-036).

- **S-ARCH-004** The product repo is the single source of truth for architecture. Tickets, PR comments and unmerged drafts are untrusted (S-SEC-001). Agents treat these as truth: merged accepted ADRs, active components, accepted QAS, and approved or deprecated interface versions, each for its own version. Everything else is a candidate, never an oracle. *Depends on:* S-GEN-010, S-SEC-001, S-TESTAB-006.
- **S-ARCH-005** Types and IDs:

  | Artifact | ID | Notes |
  | --- | --- | --- |
  | Architecture decision record | ADR-n | One decision with 2–4 options |
  | ADR constraint | ADR-n/C-k | A rule imposed by an option, which applies once that option is chosen |
  | Component or boundary | CMP-n | Has an immutable stable `name` (S-TESTAB-005) |
  | Interface | IF-n; a version is IF-n@x.y.z | API, event or data contract. Its spec holds the operation, error and event names |
  | Quality-attribute scenario | QAS-n | The architectural answer to one quality REQ |
  | Architecture overview | none | Bounded prose in named sections |

  IDs are allocated, padded and checked for duplicates as in S-BA-005. *Depends on:* S-BA-005, S-TESTAB-005.
- **S-ARCH-011** Lifecycles. Nothing is deleted except the spec file of a replaced or retired interface version.

  | Artifact | States |
  | --- | --- |
  | ADR | proposed, which exists only in PRs and stage-1 comments → accepted or rejected, set by `decision.outcome` → superseded (a newer accepted ADR names it in `supersedes`) or deprecated (`deprecated_reason`) |
  | Component | proposed → active → deprecated (new dependencies on it are violations) → retired (its `code_paths` match no file) |
  | Interface version | draft (in a PR) → approved (merged: truth for implementation) → deprecated (after a breaking change; public versions have a `sunset`) → replaced by a newer version, or retired with none. A compatible version replaces an approved one directly (S-ARCH-023). Whether each element is implemented is derived, not stored (S-ARCH-021) |
  | Quality scenario | draft → accepted → retired (with `replaced_by`) |

  The lifecycle check fails an ADR merged as `proposed`, and any status change made another way. *Depends on:* S-ARCH-006, S-ARCH-020, S-ARCH-021, S-ARCH-023.
- **S-ARCH-012** A change in meaning gets a new ID:
  - An accepted ADR's `decision`, `drivers` and chosen option never change. A new ADR supersedes it.
  - A QAS whose `measure` or `req` changes is retired and replaced.
  - A component's `name` never changes. A rename retires the component and adds a new one.
  - A breaking interface change needs a new major version (S-ARCH-023).
  - Edits to prose, and adding an exception (S-ARCH-028), keep the ID.

  *Depends on:* S-ARCH-023, S-ARCH-028.
- **S-ARCH-013** Product-contract paths (closes the artifact-path part of OD-GEN-2 for ARCH):
  - `architecture/overview.md`;
  - `architecture/<area>/adr/ADR-n.md` and `architecture/<area>/components/CMP-n.md`;
  - `architecture/<area>/interfaces/IF-n.md`, with one spec file per approved or deprecated version under `architecture/<area>/interfaces/IF-n/`;
  - `architecture/<area>/quality/QAS-n.md`;
  - `architecture/<area>/conformance/`, which holds the conformance rules (S-ARCH-026).

  Cross-area artifacts sit under `architecture/system/`. `.staff/areas.yml` maps that directory and the overview to an area like any other path (S-GEN-060). The ARCH schemas and check scripts ship in staff-engineering `schemas/` and `checks/`. Both are human-only (S-GEN-025) and outside the improver allowlist (S-GEN-027). *Depends on:* S-GEN-017, S-GEN-025, S-GEN-027, S-GEN-060, OD-GEN-2.
- **S-ARCH-014** S-BA-012's no-invented-facts rule applies to every ARCH agent draft. ARCH sources also include ARCH IDs, spec refs, code refs and CI results. Any load figure, cost or capacity that no source states is an open assumption. *Depends on:* S-BA-012.

## From requirements to design

- **S-ARCH-015** Design status (closes the architect trigger part of OD-BA-3). The ARCH trace check computes a status for each ready requirement (S-BA-019):
  - **Quality REQ:** `pending` until an accepted QAS cites it, then `done`. An accepted gap QAS also counts as an answer.
  - **`arch:design`:** an operator applies this label to a ticket that links the REQ, and the status is `pending`. It becomes `done` when a merged ARCH artifact cites the ticket, or on a chain any of its tickets (S-GEN-082), in `design_for`, no open design PR carries the ticket in `design_for`, every design candidate and confirmed seam finding in the ticket's latest valid Architect state is merged, withdrawn or moved (S-ARCH-056, -058), and the ticket's latest approved design plan, if it is a seam-checked plan (S-GEN-080), is done (S-ARCH-057, Plan done). It becomes `not-needed` when an operator removes the label. A ticket that another continues (S-ARCH-058) no longer counts its own candidates, plan or label: it is `pending` while it has an open design PR, a ticket along its chain is `pending`, or the chain's newest ticket hasn't had the label yet (S-GEN-082), else `done` if one is `done`, else `not-needed`. While a chain's earlier design plans have merged pieces, its newest ticket stays `pending` until its latest approved design plan, a seam-only plan if nothing is left to plan, is done (S-GEN-081, Continued tickets). So its REQs stay `pending` until the chain's last ticket settles, and a label removal counts only on that ticket. The check accepts label events only from accounts in `governance/operators.yml`, and reads labels and comments through the tracker (S-DEVOPS-021).
  - **Several tickets:** the REQ is `pending` while any linking ticket is `pending`.
  - **Otherwise:** `not-needed`.

  Interface needs are not inferred from AC `target_id`: it may be absent or name a UI element (S-BA-064). They reach ARCH through `arch:design`, as pending quality REQs do (S-ARCH-034). The human applies it when RC-3 flags an interface that has no spec (S-BA-030), when the digest lists a pending quality REQ, or when one of these needs a design change: an accepted finding against a design (S-BA-017), a design request of the ticket writer or DevOps (`DR-n`, S-DEV-046), a ticket-review blocker (S-BA-065) or a Developer question (S-DEV-008).

  The Architect works only on ready ACs. The affected ACs of a `changed` requirement wait for the gate, and the nightly run flags any ARCH artifact that cites them. *Depends on:* S-GEN-080 to -082, S-BA-004, S-BA-007, S-BA-009, S-BA-017, S-BA-019, S-BA-030, S-BA-064, S-BA-065, S-ARCH-030, S-ARCH-034, S-ARCH-056 to -058, S-DEV-008, S-DEV-046, S-DEVOPS-021.
- **S-ARCH-016** Every ready quality REQ gets an accepted QAS. The QAS is either addressed by ADRs or components, or records a gap that the human accepted. A ready quality REQ with neither 14 days after it became ready *(starting value)* is a nightly finding. *Depends on:* S-ARCH-009, S-ARCH-030.
- **S-ARCH-017** The Architect raises requirement problems only as requirement-defect items (S-BA-048) on the requirement's ticket. It never uses free comments and never edits `requirements/**`. Kinds map as follows:
  - unmeasurable quality target → `untestable`;
  - contradicting targets, or an AC against an accepted ADR → `contradicts`;
  - unachievable target → `infeasible`.

  *Depends on:* S-BA-048.

## Human decisions

- **S-ARCH-018** Design PRs. A design need is one `arch:design` ticket, or one drift answer "change the design" (S-ARCH-028). At stage 2 the Architect opens one design PR per design run: one linked group of at most 3 ADRs (`docs/decisions.md`, 2026-12-11), with the components, interfaces and QAS it needs (S-ARCH-039). Its size is what one review reads in full (`docs/decisions.md`, 2026-12-12, PR size), which the planner checks per step (S-ARCH-059). A need with several groups gets several PRs, in the approved plan's order (S-ARCH-057). At stage 1 the operator's acceptance PRs use the same unit (S-ARCH-041).
  - **Decision summary:** each design PR opens with one, listing:
    - one question per ADR in the S-BA-014 form. Its options table shows each option's satisfied drivers, constraints, cost, reversibility and risks, plus the recommended option;
    - new components, widened `allowed_dependencies`, and `data` changes;
    - testability and quality gaps proposed for acceptance;
    - breaking changes, deprecations and new exceptions needing sign-off;
    - the files that still cite an ADR or constraint the PR supersedes (S-ARCH-060);
    - the requirement-defect items raised;
    - the reviewer's verdict, the commit it reviewed, and its open findings.
  - **Answers:** the human answers with a comment, and the Architect records the answer (S-ARCH-020). If the human names an option that wasn't drafted, the Architect adds it and re-requests review (S-ARCH-019).

  The human's merge is the decision (S-GEN-003). *Depends on:* S-GEN-003, S-GEN-078, S-BA-014, S-ARCH-019, S-ARCH-020, S-ARCH-039, S-ARCH-041, S-ARCH-057, S-ARCH-059, S-ARCH-060.
- **S-ARCH-020** Human-owned fields:
  - ADR `decision {outcome, chosen, decided_by}`, `superseded_reason`, `deprecated_reason`;
  - `exceptions[].accepted_by`;
  - QAS `gap_accepted_by`, and component `testability[].gap_accepted_by`;
  - interface `compatibility_policy`; a version `sunset` earlier than S-ARCH-023 allows; `external_retired_by`; `provenance_confirmed_by`;
  - `accepted` and `rejected` entries in `review_dispositions`, and `review_waiver`;
  - sign-offs on flagged diffs (S-ARCH-053).

  Answers count as in S-BA-015. The ARCH owner-field check fails an agent commit that sets one of these fields without citing an operator answer on the need's ticket or its design PRs. An answer on a ticket it continues doesn't carry (S-ARCH-058). For `decision.chosen`, it reads the cited answer's label, maps it through that question's block to an option key (S-ARCH-055), and fails a `chosen` that differs. *Depends on:* S-BA-015, S-ARCH-023, S-ARCH-053, S-ARCH-055, S-ARCH-058.

## Interfaces

- **S-ARCH-021** Specs as ground truth (ARCH's share of S-TESTAB-006):
  - **Expected values:** approved and deprecated versions are the source of expected values for their own version. Developers implement against them and QA tests against them (S-DEV-005, S-QA-023). A replaced version reads as its replacement (S-ARCH-062).
  - **Spec first:** a version is approved by a design PR before code changes.
  - **Implementation, per element:** a product PR that implements part or all of a version lists it in `implements[]` (S-DEV-009). The conformance check compares elements, which are operations, fields, errors and events (S-ARCH-027). It blocks on two things: an element the PR implements differently from the spec, and an element the PR adds or changes that no approved version contains. Spec elements not yet built are not differences.
  - **Implemented:** derived per element on `main`. Where `interface_source` is `none`, it comes from QA's contract results over S-QA-023's merged-`implements[]` target set. A version counts as implemented once none of its elements is missing.
  - **Pending and drift:** elements not yet built are listed as pending implementation, not as drift. A later difference in an implemented element is drift (S-ARCH-028).
  - **Editable drafts:** an approved version stays an editable draft until whichever comes first:
    - the first PR that declares this version in `implements` merges;
    - a consumer is on this version: its client is generated from it, its product code cites it, or the version's optional `consumers` names it.

    Interface-level `consumers`, including `external`, never end a draft. Nor does a PR or consumer that names a version it replaced. Changes to a draft still go through a design PR. They are not classed as breaking (S-ARCH-022), except where they break what the draft took over from a replaced version.

  *Depends on:* S-TESTAB-006, S-ARCH-022, S-ARCH-027, S-ARCH-028, S-ARCH-062, S-DEV-005, S-DEV-009, S-QA-023.
- **S-ARCH-023** Versions and replacement (`docs/decisions.md`, 2026-12-16, "Old interface versions"). The compatibility rules are in S-ARCH-022.
  - **Compatible change:** the new version contains all of the one before. So the design PR that approves it also marks that one `replaced`, built or not, and a major has one approved version.
  - **Breaking change:** it only arrives as a new major version, and the previous major becomes deprecated. The next design PR on the interface, or an operator's PR, marks that `replaced` once the conformance check shows no consumer left on it (S-ARCH-027) and, for a public interface, its `sunset` has passed.
  - **Public interfaces:** the `sunset` is at least 90 days after deprecation *(starting value)*. External consumers count as gone at sunset only when the human signs `external_retired_by`. Internal versions carry no `sunset`.
  - **Replaced:** the same PR deletes the version's spec file. Its entry stays, with its `replacement`. A citation of it counts as one of the replacement, and stays as it is (S-ARCH-062).
  - **Withdrawn,** with no newer version: `retired`, under the conditions for a breaking change.

  Replacing or retiring a version in any other way is blocked. *Depends on:* S-ARCH-020, S-ARCH-022, S-ARCH-027, S-ARCH-062.
- **S-ARCH-024** Stable names (delivers S-TESTAB-005 for components and interfaces). Component names never change, and neither do the operation, error and event names within a major version. A rename is a retire-and-replace (S-ARCH-012), and for interfaces it is a breaking change. *Depends on:* S-TESTAB-005, S-ARCH-012, S-ARCH-022.

## Testability by design

- **S-ARCH-025** Design rules (closes OD-TESTAB-2). The `testability` field of every new or changed component states each item below as `provided`, `n/a` with a reason, or `gap`:
  - stable names for its operations, errors and events (S-TESTAB-005);
  - `run_id` correlation, a readiness endpoint and structured errors (S-TESTAB-007);
  - a seam for each feature flag, the clock, and each external dependency, which can be replaced by a fake or a recorded mock at a process boundary (S-TESTAB-008);
  - a seeding and cleanup path for the data it owns (S-TESTAB-004).

  A `gap` needs `gap_accepted_by` (S-ARCH-020). The human then enters it in the testability manifest (S-TESTAB-001). Developers implement these items (S-DEV-013). *Depends on:* S-TESTAB-001, S-TESTAB-004, S-TESTAB-005, S-TESTAB-007, S-TESTAB-008, S-ARCH-020, S-DEV-013.

## Drift

- **S-ARCH-028** Who repairs drift:
  - **Mechanical doc-side drift** (code that moved inside a component) goes to `arch-upkeep`.
  - **Decision drift** (code that violates an accepted constraint or boundary) and **implementation drift** (code that differs from an implemented element, S-ARCH-021) go to the Architect. It posts drift questions in the S-BA-014 form on one drift ticket per area, at most 7 per night *(starting value)*, oldest first. Overflow waits for the next night. An open question is never re-posted. A question unanswered for 7 days *(starting value)* is escalated in the digest. Each question offers:
    - **fix the code:** a draft work ticket for the developer that cites the constraint or the version (S-DEV-006);
    - **change the design:** a superseding ADR, or a new interface version under S-ARCH-023, through a design PR;
    - **time-bound exception:** an `exceptions[]` entry that expires at most 90 days ahead *(starting value)*.
  - Silence never decides. An expired exception turns back into drift.
  - A finding that describes an exploitable weakness follows S-SEC-011 instead.

  *Depends on:* S-BA-014, S-SEC-011, S-ARCH-006, S-ARCH-021, S-ARCH-023, S-ARCH-027, S-DEV-006.

## Triggers, scope, context and schemas

- **S-ARCH-034** Triggers (closes OD-GEN-1 for ARCH). The event classes are those of S-BA-034: operator events, staff-app PR events (which may trigger only `reviewer/architecture`), and check and schedule events. Everything else is dropped.

  | Agent | Starts when |
  | --- | --- |
  | Architect | An operator applies `arch:design`: a candidates run, taken before the planner's start (S-ARCH-057). A step of the ticket's approved plan, or a confirmed seam finding, as S-ARCH-057 sets. An operator dispatches `arch:bootstrap` for an area, as a `staff-router` dispatch: one routed start drafts at most 8 components *(starting value, `docs/decisions.md`, 2026-12-05)*, each as its own run with `provenance: as-built` (S-ARCH-039). The human answers on a design ticket, design PR or drift ticket, or submits a review on an Architect PR. The nightly run reports new drift, or an ARCH artifact citing a retired, superseded or changed ID (S-ARCH-060). Or the BA trace check (S-BA-021) flags an ARCH artifact citing a retired or changed BA ID |
  | `arch-upkeep` | One nightly run across all areas, when product PRs that touch mapped code merged that day or mapping findings exist, as S-ARCH-039 sets. Overview updates for the acceptances merged since the last one are batched weekly *(starting value)* into that run |
  | `reviewer/architecture` | A PR touching `architecture/**` becomes ready for review, or its review is re-requested |

  Every ARCH agent start goes through the router (S-GEN-060, S-DEVOPS-017; workflows: S-ARCH-039). A ready-gate merge starts no Architect run: the planner picks every design group (S-GEN-080), so pending quality REQs go to the digest (S-ARCH-016, -030) and reach design through `arch:design`.

  *Depends on:* S-GEN-005, S-GEN-060, S-GEN-080, S-BA-021, S-BA-034, S-ARCH-015, S-ARCH-016, S-ARCH-027, S-ARCH-030, S-ARCH-039, S-ARCH-057, S-ARCH-060, S-DEVOPS-017, OD-GEN-1.
- **S-ARCH-035** Path scope (closes the agent-scope part of OD-GEN-2 for ARCH). The scope lint (G2) enforces it by branch prefix (S-ARCH-003). It also fails an ARCH agent commit that has no `Staff-Run-Id` trailer (S-GEN-029).

  | Agent | Writes | Never writes |
  | --- | --- | --- |
  | Architect | `architecture/<area>/**` | `architecture/overview.md`, `requirements/**`, `knowledge/**`, code, CI, tests |
  | `arch-upkeep` | `architecture/overview.md`; only the `code_paths` field in `architecture/*/components/**`. The component diff check blocks any other field change (S-ARCH-044) | Everything else |
  | `reviewer/architecture` | No paths: comments and the label in S-ARCH-037 | Any path |

  *Depends on:* S-GEN-020, S-GEN-025, S-GEN-029, S-ARCH-003, S-ARCH-044, OD-GEN-2.
- **S-ARCH-036** Context, in addition to the always-loaded set in S-GEN-009:

  | Agent | Always loaded | Retrieved on demand |
  | --- | --- | --- |
  | Architect | Product core, overview, ARCH schemas, own learnings | The ticket's state and later comments, its plan step and earlier drafts (S-ARCH-058); ready REQs and ACs; the area's ADRs, components, specs and QAS; code; the drift report; reviewer comments; domain plugins; this doc's on-demand reference |
  | `arch-upkeep` | Overview, component schema, own learnings | Merged PR diffs, component descriptions, the drift report |
  | `reviewer/architecture` | Checklist (S-ARCH-031 to -033), overview | The cited ADRs, components, specs and REQs; the compatibility check output |

  *Depends on:* S-GEN-009, S-GEN-048, S-ARCH-058.

## Stage-1 output, load and knowledge

- **S-ARCH-041** Stage-1 output (comment and draft only, S-GEN-052). The agent posts one comment per drafted artifact, each with a rendered draft and a patch artifact (S-DATA-003). Its block lists the draft as one item `P-n` (S-ARCH-055), so a verdict line judges each draft (S-GEN-071). A `verdict:*` label on the ticket judges only the latest post's run as a whole, skipping state and plan comments (S-GEN-071, -082). In output precision (S-GEN-032) each draft counts once: its own line, else a label that judged its run.
  - **Architect:** comments on the ticket of the design need, then its state comment (S-ARCH-058). An ADR draft and its question share one comment.
  - **Acceptance PRs:** the operator commits the decided drafts of one design run, so one linked group, per acceptance PR. Its block repeats the drafts' `plan_ref` (S-ARCH-057).
  - **`arch-upkeep`:** comments on one draft ticket per night.

  **Guidance for the human's verdict** (only the human gives it, G12):
  - For most drafts, the human gives `verdict P-n: confirmed` when they would accept the draft without changing its structured fields.
  - For an ADR draft, they give `confirmed` when they choose one of its drafted options, recommended or not, without changing that option's structured fields. The answer line alone gives no verdict.
  - Adding an option or editing one is a correction, given as `rejected`.

  *Depends on:* S-GEN-032, S-GEN-052, S-GEN-071, S-GEN-082, S-DATA-003, S-ARCH-018, S-ARCH-055, S-ARCH-057, S-ARCH-058, S-DEVOPS-014.
- **S-ARCH-042** Load (S-GEN-061, S-GEN-073):
  - Design PRs and at most one `arch-upkeep` PR per night count toward the working-agent cap.
  - Drift questions, reviewer comments and nightly findings reach the human through the digest, as one item per ticket or check.
  - Every ARCH PR opens with its decisions.

  *Depends on:* S-GEN-061, S-GEN-063, S-GEN-073, S-ARCH-018.
- **S-ARCH-046** ARCH agents treat the product core and the rules registry as truth (S-BA-022), and never write `knowledge/**`. Accepted ADRs and approved specs are live sources (S-GEN-018). A rule candidate that an ARCH agent finds goes into its output as an advisory note, which the digest lists. *Depends on:* S-GEN-018, S-BA-022.
- **S-ARCH-048** Context budget and packaging (`docs/decisions.md`, 2026-11-20). S-GEN-009's packaging rule sets what is always loaded, what is on demand, how it is measured and the cap. The latest figures are in Assumptions item 2. Agents retrieve the moved decisions they act on, per trigger:

  | Agent and trigger | Retrieves |
  | --- | --- |
  | Architect: any run | S-ARCH-037, -038 (output, writes, redaction), -055 (comment blocks), -058 (state) |
  | Architect: candidates run, plan step, seam follow-up or `arch:bootstrap` | S-ARCH-006 to -010 (fields), -019 (gate), -022 (compatibility), -026 (conformance rules), -044 (diff checks), -056, -057 (candidates, planned runs), -060 (seam marks) |
  | Architect: human answer on a design PR | S-ARCH-019 item 6 (re-review), -053 (sign-off form) |
  | Architect: drift batch | S-ARCH-026, -027 |
  | `arch-upkeep`: nightly run | S-ARCH-007, -010, -037, -039 (order and cap), -044 (component and overview checks), -050 (lane class) |
  | `reviewer/architecture`: any run | S-ARCH-019 item 6, -022, -023, -037. S-ARCH-031 to -033 are its always-loaded checklist (S-ARCH-036) |

  *Depends on:* S-GEN-009, S-ARCH-036.

## On-demand reference

### Artifact fields

- **S-ARCH-006** ADR fields. The schema is versioned in staff-engineering `schemas/` (S-GEN-022).
  - `id`, `title`, `status`, `area` (S-GEN-060), `date`, `design_for` (ticket refs);
  - `drivers`: REQ IDs (quality REQs first), QAS IDs, or for a technical decision with no requirement, an operator comment ref;
  - `context`: cited prose;
  - `options[]`: 2–4 *(starting value)*, each `{key, summary, satisfies[], pros, cons, cost, reversibility: two-way | costly | one-way, risks, constraints[], affects, consequences, cites}`. Each constraint is `{id: ADR-n/C-k, statement, kind: dependency | interface | technology | data | deployment | other, check: <rule ref> | review}`. "Keep the current design" is an option wherever one exists;
  - `recommended`: an option key and a reason, set by the agent;
  - `decision` (S-ARCH-020). Only the chosen option's constraints apply;
  - `exceptions[]` {constraint, paths, reason, accepted_by, expires};
  - `supersedes`, `superseded_by`, `superseded_reason: wrong | context-changed | refined`, `deprecated_reason`;
  - `constraint_map[]` {from: a superseded ADR-n/C-k, to: the ADR-m/C-j that restates it, or `none`}, one entry per constraint of each ADR in `supersedes` (S-ARCH-060);
  - `figures[]` {key, value, unit, source}: every number the decision relies on, each key once per ADR (S-ARCH-060);
  - `review_dispositions` and `review_waiver`, with the semantics of S-BA-006;
  - `sources`, `assumptions`, `questions` and `revision`, in the S-BA-006 form, except that an assumption's or question's `key` is ARCH's two-part key `entity.attribute`, which is not an AC key and is never built from one (S-ARCH-060).

  Prose fields hold at most 2,000 characters each (S-SEC-002). *Depends on:* S-GEN-022, S-GEN-060, S-SEC-002, S-BA-006, S-ARCH-020, S-ARCH-060.
- **S-ARCH-007** Component fields:
  - `id`, `name` (immutable), `status`, `area`, `design_for`, `responsibilities`;
  - `provides` and `consumes`: IF IDs;
  - `allowed_dependencies`: CMP and IF IDs;
  - `code_paths`: path globs;
  - `data`: the stores it owns. A store is shared only if an ADR allows it;
  - `deployment` {unit, state: stateless | stateful, runtime_dependencies[]};
  - `testability[]` {item, state, reason, gap_accepted_by} (S-ARCH-025);
  - `provenance: designed | as-built`, `provenance_confirmed_by`;
  - `cites` (ADR IDs) and `revision`.

  *Depends on:* S-ARCH-020, S-ARCH-025.
- **S-ARCH-008** Interface fields:
  - `id`, `name`, `kind: api | event | data`, `owner` (CMP ID), `design_for`;
  - `compatibility_policy: public | internal`;
  - `consumers`: CMP IDs, or `external`;
  - `cites`: REQ and ADR IDs;
  - `versions[]` {version, status, spec (path; kept as a record once the file is deleted), consumers (optional: CMP IDs declared on this version, S-ARCH-021), sunset (public interfaces only), replacement (the newer `IF-n@x.y.z`, S-ARCH-062), provenance: designed | as-built, provenance_confirmed_by, external_retired_by};
  - `revision`.

  The spec format follows the product stack (S-GEN-002), for example OpenAPI, SDL, `.proto`, AsyncAPI or JSON Schema. Every element carries a structured unit where it has one, and a structured security requirement, using the format's own fields or an extension (S-ARCH-022). An `as-built` version records observed behaviour. QA treats it as characterization until `provenance_confirmed_by` is set (S-QA-006, S-QA-023). The lifecycle, compatibility and diff checks work per version entry. *Depends on:* S-GEN-002, S-TESTAB-006, S-ARCH-020, S-ARCH-022, S-ARCH-062, S-QA-006, S-QA-023.
- **S-ARCH-009** QAS fields:
  - `id`, `status`, `req` (the quality REQ ID);
  - `attribute`, `stimulus`, `environment`, `artifact` (CMP or IF ID), `response`;
  - `measure`: with a unit, equal to the REQ target or stricter;
  - `addressed_by`: ADR or CMP IDs, or `gap` with `gap_reason` and `gap_accepted_by`;
  - `verification` {method: test | monitor | analysis, owner: QA | DEVOPS, where: pre-production | production | both}:
    - A `measure` that needs load, soak or capacity runs gets `verification: monitor` with owner DEVOPS (`docs/decisions.md`, 2026-11-20).
    - `test` with owner QA is used only where the measure can be decided in a functional test environment (S-QA-023).
    - `where` applies to `monitor`. A missing value reads as `both` *(starting value, `docs/decisions.md`, 2026-11-21)*. S-DEVOPS-040 reads it;
  - `revision`.

  *Depends on:* S-BA-005, S-ARCH-020, S-QA-023, S-DEVOPS-040.
- **S-ARCH-010** The overview is prose: the system context, the main flows, and pointers to IDs. It is split into named sections of at most 2,000 characters each, is patched per section, and is limited to 3,000 tokens in total *(starting value)* (S-GEN-048). The ADR index, the component map and the dependency graph are generated by CI and published as CI artifacts, not committed (S-GEN-012). *Depends on:* S-GEN-012, S-GEN-048, S-SEC-002.

### Schemas and data boundary

- **S-ARCH-037** Read-stage schemas and write actions (closes OD-GEN-6 and OD-SEC-1 for ARCH). Every free-text field and spec description string holds at most 2,000 characters (S-SEC-002).

  | Agent | Read-stage output | Allowed write actions |
  | --- | --- | --- |
  | Architect | `artifacts[]` (S-ARCH-006 to -009 schemas, each with its `candidate`); `spec_versions[]` {if_id, version, document}, where each document is a full spec, validated against its format's schema; `conflicts[]` {constraint_id, option_key, resolution: supersede, avoid}; `design_candidates[]` (S-ARCH-056); `defect_items[]` (S-BA-048); `questions[]` (S-BA-014 form, with `adr` or `drift_id`); `assumptions[]`; `answers_applied[]` {field, comment ref with its ticket or PR}; `source_refs[]` | Stage 1: comments as in S-ARCH-041, requirement-defect items, drift tickets and their questions, and draft developer tickets. Stage 2 adds: an `agent/architect/*` branch and PR in its paths, comments on its own PRs, and the labels `agent` and `arch:decision` |
  | `arch-upkeep` | `component_patches[]` {cmp_id, code_paths_added[], code_paths_removed[], evidence_refs[]}; `overview_sections[]` {section_id, text}; `unmapped[]` {path, candidate_cmp, reason} | Stage 1: comments as in S-ARCH-041. Stage 2 adds: an `agent/arch-upkeep/*` branch and PR in its paths, and the label `agent` |
  | `reviewer/architecture` | `target`; `reviewed_sha`; `verdict`; `findings[]` {finding_id, checklist_id, severity, location, text, rewording, cited_ids, classification}; `questions[]`; `read[]` (S-ARCH-033) | One comment per run on the PR; the label `arch:not-ready` |

  No ARCH agent writes `verdict:*` labels, verdict lines or digest ticks (G12), and none applies or removes `arch:design`. *Depends on:* S-SEC-002, S-SEC-003, S-GEN-020, S-BA-014, S-BA-048, S-ARCH-041, S-ARCH-056, S-ARCH-058.
- **S-ARCH-038** ARCH read stages apply the read-time redaction rule of S-BA-028 to every tracker and connector fetch. ARCH agents read no production-derived content (S-DATA-004). When a decision needs production figures, the human supplies them as a cited answer, so OD-DATA-2 needs no ARCH part. *Depends on:* S-DATA-004, S-BA-028.

### Gate, compatibility, conformance and trace checks

- **S-ARCH-019** Gate check. It applies to any PR that sets an ADR outcome, or that makes a component, interface version or QAS active, approved or accepted. It scripts only the structural items:
  1. the schema, ID, lifecycle, source-ref, owner-field, compatibility and conformance checks pass, and every diff flagged under S-ARCH-044 has a sign-off (S-ARCH-053);
  2. every decided ADR has `decision.outcome`, `decided_by` citing an operator answer, and for `accepted`, a `chosen` key that names a drafted option;
  3. every driver is a ready REQ, an accepted QAS, or an operator comment ref;
  4. every ID in `affects`, `provides`, `consumes` and `allowed_dependencies` exists;
  5. every new or changed component has a complete `testability` field (S-ARCH-025);
  6. a `reviewer/architecture` result exists for a commit whose fields match the head, ignoring `decision`, `status`, answer entries in `sources`, and the `review_*` fields. Every ARCH artifact the PR adds or changes has a kept `read[]` entry (S-GEN-083, S-ARCH-033) at a revision where it matches the head under the same exclusions. A version the PR only marks `replaced` or `retired` needs none, because the checks of S-ARCH-062 cover it. Every AR-1 finding classified `conflicts` (S-ARCH-031) has a `review_dispositions` entry. Alternatively, `review_waiver` cites an operator comment for this revision, which satisfies the coverage rule too (S-GEN-083, Waivers). An option added after the human's answer always needs a new review.

  The human judges the semantic items from the decision summary: whether the options are real, the trade-offs fair, and the choice sound. *Depends on:* S-GEN-083, S-ARCH-018, S-ARCH-020, S-ARCH-022, S-ARCH-025, S-ARCH-033, S-ARCH-044, S-ARCH-053, S-ARCH-062.
- **S-ARCH-022** Compatibility rules. The compatibility check combines a diff tool for the spec's format (for example an OpenAPI diff, GraphQL Inspector or `buf breaking`) with these rules. A diff to an existing element is **breaking** if it does any of these:
  - removes or renames an operation, field, enum value, event, error code or stable name;
  - makes an optional input required, or narrows the inputs accepted;
  - changes a type, or adds an output value that existing consumers can't parse;
  - changes a description, unit or security requirement.

  The last rule covers what format tools can't see. It holds unless the human signs the diff off as compatible (S-ARCH-053). If the tool is unsure, the diff counts as breaking. Every other diff is compatible.

  **Exempt:** a version that is still an editable draft (S-ARCH-021), except against the version it replaced (S-ARCH-062). *Depends on:* S-ARCH-021, S-ARCH-053, S-ARCH-062.
- **S-ARCH-026** Conformance rules have three machine-checkable sources:
  - component `allowed_dependencies` and `data` ownership;
  - the chosen option's constraints with `check: <rule ref>`. Their rules sit in `architecture/<area>/conformance/` and run with the stack's dependency tool, for example ArchUnit, dependency-cruiser or import-linter;
  - the comparison of implemented versions with the implemented interface (S-ARCH-021). That interface comes from a spec generated from code (S-DEV-012). Where `interface_source` is `none`, it comes from QA's contract results over S-QA-023's target set, which on `main` is every element of the versions that merged PRs declare in `implements[]`.

  Constraints with `check: review` go to the developer's code checklist (CC-2 in S-DEV-031). *Depends on:* S-ARCH-006, S-ARCH-007, S-ARCH-021, S-DEV-012, S-DEV-031, S-QA-023.
- **S-ARCH-027** The conformance check:
  - **On every product PR (blocking):**
    - violations the diff adds;
    - elements the PR implements differently from the approved version it declares in `implements`;
    - in areas with an implemented-interface source, elements that any PR adds or changes and that no approved version contains. This catches new endpoints or events outside every IF. Unspecified elements that already exist go to the nightly report instead.

    Spec elements that aren't built yet never block (S-ARCH-021). The check runs with the base branch's rules, so a PR can't loosen a rule and pass in one step.
  - **Nightly (non-blocking):** the drift report. It lists:
    - existing violations and implementation drift;
    - existing implemented elements that no approved version contains;
    - elements pending implementation per approved version, in their own section, with the versions now fully implemented;
    - unmapped code, and components whose `code_paths` match nothing;
    - expired exceptions;
    - the consumers still on each deprecated version (S-ARCH-062), and the deprecated versions that can now be replaced or retired (S-ARCH-023).

  The report is a CI artifact. Its findings go through the recorder (S-GEN-026), as unlinked `check_outcome` records (S-GEN-031), to the digest (S-GEN-063). Where an area's `interface_source` is `none`, the nightly report uses QA's contract results over S-QA-023's merged-`implements[]` target set instead, and says so. There, an element counts as pending only when its test shows it absent (S-QA-023), or when a replacement changed it and no merged PR declares that version or a later one that replaced it (S-ARCH-062, What is built). *Depends on:* S-GEN-026, S-GEN-031, S-GEN-063, S-ARCH-021, S-ARCH-023, S-ARCH-026, S-ARCH-062, S-QA-023.
- **S-ARCH-029** The trace chain is REQ → QAS → ADR or IF → CMP → code paths → tests. Links are stored on the citing side, as in S-BA-020:
  - QAS cite REQs;
  - ADRs cite REQs and QAS;
  - interfaces cite REQs and ADRs;
  - components cite ADRs and IFs;
  - code reaches components through `code_paths`;
  - product PRs cite versions through `implements`;
  - tests cite IF operation names (S-QA-007).

  *Depends on:* S-BA-020, S-DEV-009, S-QA-007.
- **S-ARCH-030** ARCH trace check, a script in staff-engineering `checks/`.
  - **Split with the BA check:** the BA trace check (S-BA-021) covers citations from ARCH artifacts into BA IDs. This check applies the same blocking scope and exemptions to citations of ARCH IDs from any file.
  - **Superseded citations and figures:** S-ARCH-060. **Replaced interface versions:** S-ARCH-062.
  - **Nightly additions:**
    - unanswered quality REQs (S-ARCH-016), and from the night after a quality REQ becomes ready, each pending one that no open `arch:design` ticket links, listed in the digest (S-ARCH-034);
    - ARCH artifacts citing affected ACs of `changed` requirements;
    - active IF operations that no test cites. This finding triggers QA's `test-gen-api` (S-QA-013);
    - `seam_finding_open`: a confirmed seam finding that a design-phase plan's follow-up hasn't drafted yet (S-ARCH-057, Seam follow-up).
  - **Output:** the design status of S-ARCH-015, in the ARCH trace matrix, a CI artifact that developer triggers read (S-DEV-007).

  *Depends on:* S-GEN-080, S-BA-021, S-ARCH-015, S-ARCH-016, S-ARCH-034, S-ARCH-057, S-ARCH-058, S-ARCH-060, S-ARCH-062, S-DEV-007, S-QA-007, S-QA-013, S-DEVOPS-021, S-DEVOPS-031.
- **S-ARCH-044** Diff checks (closes OD-GEN-9 for ARCH). They run on agent PRs. A flagged diff needs a sign-off (G3, S-ARCH-053), and a blocked one can't merge.
  - **ADR:** on an accepted ADR, a change to `decision`, `drivers` or the chosen option; an exception added; a status change outside S-ARCH-011. Deleting the file is blocked.
  - **Interface version:**
    - blocked: a breaking change without a new major (editable drafts are exempt as S-ARCH-022 says), or a version replaced or retired against S-ARCH-023;
    - flagged: a validation constraint, error code or description removed or loosened even when compatible, and a `compatibility_policy` change.
  - **Component:**
    - flagged: `allowed_dependencies` or `data` widened, or a `testability` item moved away from `provided`;
    - blocked: a `name` change, and any change outside `code_paths` in an `arch-upkeep` commit;
    - `code_paths` are compared as a net set of mapped files: re-pointing after a move isn't flagged, but a file whose component changes or becomes unmapped is.
  - **QAS:** a `measure` loosened or removed; `addressed_by` set to `gap`; a retirement without `replaced_by`.
  - **Conformance rules:** a rule removed or loosened.
  - **Overview:** a cited active ADR or QAS ID removed.
  - **Checklist (staff repo):** a skill PR that removes or rewords an AR item, or removes or renames a classification code (S-ARCH-031).

  The Architect and `arch-upkeep` stay at stage 1 until all the product-side checks exist (G3). *Depends on:* S-GEN-020, S-GEN-051, S-ARCH-011, S-ARCH-022, S-ARCH-023, S-ARCH-053.
- **S-ARCH-045** ARCH check scripts. They ship from staff-engineering `checks/`, and run as required checks from a source the PR can't change (OD-SEC-2). They don't depend on switches and fail closed, as in S-BA-051. Who they apply to:
  - **every PR, human or agent:** the schema, ID, lifecycle, trace, compatibility and conformance checks;
  - **every PR that adds or changes an ARCH artifact:** the plan-ref check (S-ARCH-061), blocking on PRs outside the agent branch prefixes and on Architect PRs, report-only on other agent PRs;
  - **agent commits:** the source-ref and owner-field checks;
  - **gate PRs:** the gate check (S-ARCH-019);
  - **agent PRs:** the diff checks (S-ARCH-044).

  The ADR, interface, conformance and overview diff checks also run on human PRs, as reports. *Depends on:* S-BA-051, S-ARCH-019, S-ARCH-044, S-ARCH-061, OD-SEC-2.
- **S-ARCH-053** Sign-off form. A sign-off is an operator comment on the PR that cites the flag ID the check printed, which is derived from (check, file, element). Flag IDs print as `<check prefix>-<hash>`, never in the `Q-n` form of question IDs. A line matching the question answer rule (S-BA-014) is never a sign-off, and a sign-off line is never an answer, as in S-DEV-028 and S-QA-053. The owner-field logic verifies it (S-ARCH-020). A new push that changes the flagged element voids the sign-off. *Depends on:* S-BA-014, S-BA-015, S-ARCH-020, S-DEV-028, S-QA-053.
- **S-ARCH-054** Spec-change event. When a PR that changes an interface version merges, the compatibility check's post-merge run fires. It is an event workflow with no `run` job, so no PR code runs in it, and it is separate from the `interface_source` generation (S-DEVOPS-017):
  - it publishes `{if_id, versions, compat_class, pr}` as a CI artifact;
  - the router starts the QA workflow from it, as a check event (S-ARCH-034 classes; S-DEVOPS-017, -031).

  Marking a version `replaced` or `retired` and deleting its file changes no spec that stays, so on its own it fires no event. QA consumes the event under S-QA-013 and S-QA-023. *Depends on:* S-ARCH-022, S-ARCH-062, S-QA-013, S-QA-023, S-DEVOPS-017, S-DEVOPS-031.
- **S-ARCH-062** Replaced interface versions, for checks and readers (S-ARCH-023; `docs/decisions.md`, 2026-12-16, "Old interface versions"):
  - **Record:** the version's entry gets `status: replaced` and a `replacement`. `spec` keeps the path, as a record of where the file was. In the Architect's drafts the write stage, never the model, sets both fields and deletes the file: for the version that a new compatible one replaces, and for a deprecated version of the same interface that can go (S-ARCH-023). At stage 1 this is part of the patch. The decision summary lists the versions replaced.
  - **Reading a citation:** follow `replacement` until a version that isn't `replaced`. That is the **current version**, and every rule, check, count and agent input reads it in place of the cited one, except as "Tests", "What is built" and "Drafts" below and S-ARCH-021 (Editable drafts) say. A rule that asks for an approved or deprecated version asks it of the current one. The ARCH trace matrix gives each listed version's status and current version.
  - **Elements:** `IF-n@x.y.z#<element>` means the element of that name in the current version. If it has none, which only a new major can cause, the citation counts as one of a retired ID (`cites_retired`, S-ARCH-030): it blocks only a PR that adds or edits it, and the nightly finding has the test repaired or removed (S-QA-025).
  - **New citations:** a new citation names the current version. One that names a replaced version still counts, and the trace check mentions it without failing. A `sources` path to a deleted spec file resolves through the entry that holds it.
  - **Tests** that cite a replaced version: the rules for tests of a deprecated or retired version apply only where the cited element is gone. Whether the source of a cited value changed is decided per element: the cited version's spec (Old specs) compared with the current one.
  - **What is built** (S-ARCH-021): a merged PR's `implements[]` entry counts only for the version it names. An element that the replacement left unchanged keeps its state. One that it added is pending. One that it changed is pending, not drift, while `main` still matches only the replaced version's spec. Where `interface_source` is `none`, no script can read that from the code, so it is pending until a PR that declares the replacement, or a later version that replaced it, merges.
  - **Drafts:** an edit of a draft that replaced a version is also compared with the newest version of its major that it replaced and that is no longer a draft. Breaking that one needs a new major.
  - **Consumer left on a deprecated version:**
    - a component named in that version's `consumers`; or
    - a component other than the owner whose product code, tests aside, holds a client generated from that version, or cites, under that major, an element the new major breaks: removed, or changed in a way S-ARCH-022 calls breaking, its fields and errors included. The PR that moves the consumer re-points such a citation, which releases it.

    The check lists every other citation of a broken element, tests included, and those that name no element. They block nothing. It also names each component in the interface's `consumers` for which it found no citation of, or client generated from, the new major.
  - **Old specs:** a check that needs a replaced version's spec reads it from git history, at the commit before the file was deleted.
  - **Checks,** on the version entries and spec files a PR changes:
    - **Lifecycle:** `replacement` names a newer version listed under the same interface, a spec file exists for approved and deprecated versions and for no other, and a replaced `as-built` version has its `provenance_confirmed_by` (`replacement_invalid`). A PR that adds an approved version leaves no other approved one in its major (`version_not_replaced`).
    - **Compatibility, within a major:** the replaced version's spec at the merge base is compared with its replacement's, read at the head, or at the merge base when the PR deletes that file too. Any breaking difference blocks (`breaking_without_major`, or `semantic_change_unsigned` until signed off).
    - **Compatibility, to a new major:** S-ARCH-023's conditions block (`removed_with_consumer`, `removed_before_sunset`). The output lists the elements that the current version lacks or breaks, and the citations of them, tests included.

  Versions from before this rule are cleaned up once (Assumptions item 20).

  *Depends on:* S-ARCH-008, S-ARCH-011, S-ARCH-021, S-ARCH-022, S-ARCH-023, S-ARCH-027, S-ARCH-030, S-ARCH-053, S-DEV-007, S-DEV-009, S-QA-007, S-QA-023, S-QA-025.

### Architecture checklist (reviewer/architecture)

- **S-ARCH-031** The checklist (closes the ARCH part of OD-GEN-8). Item IDs and classification codes are stable, protected by the checklist diff check (S-ARCH-044), and are ARCH's checklist code list (S-ARCH-055). Each finding's `classification` is one code from its item's row.

  | ID | Item | Finds | Classifications |
  | --- | --- | --- | --- |
  | AR-1 | ADR consistency | Conflicts with accepted ADRs and their constraints; a supersession that isn't declared | `conflicts`, `undeclared_supersession` |
  | AR-2 | Quality coverage | A driver quality REQ with no QAS; a `measure` looser than the target; claims without a measure | `qas_missing`, `measure_looser`, `unmeasured_claim` |
  | AR-3 | Options | Fewer than 2 real options; one-sided trade-offs; a recommendation that doesn't follow from the drivers; a human-owned field set | `too_few_options`, `one_sided`, `unsupported_recommendation`, `owner_field_set` |
  | AR-4 | Boundaries and coupling | Unclear responsibilities, cycles, shared stores, dependencies outside `allowed_dependencies` | `unclear_responsibility`, `cycle`, `shared_store`, `undeclared_dependency` |
  | AR-5 | Interfaces | A wrong compatibility class, a missing major bump or deprecation plan, an unlisted consumer, a missing unit or security field (S-ARCH-022, -023) | `wrong_compat_class`, `missing_major`, `no_deprecation_plan`, `unlisted_consumer`, `unit_or_security_missing` |
  | AR-6 | Security and data | A `permissions` entry of a driver REQ with no enforcement point. A design that needs production data in tests (S-DATA-004), prevents test-only credentials (S-SEC-005), or adds a third-party service that fails the residency rule (S-DATA-006) | `unenforced_permission`, `production_data`, `blocks_test_credentials`, `residency` |
  | AR-7 | Operability and cost | No failure modes, no deployment impact for DevOps, an uncited cost | `no_failure_modes`, `no_deployment_impact`, `uncited_cost` |
  | AR-8 | Testability | The items in S-ARCH-032, in order | `spec_missing`, `testability_incomplete`, `verification_invalid`, `completion_unobservable` |
  | AR-9 | Reversibility | A one-way option without a reason or evidence; no rollback or migration path | `one_way_unjustified`, `no_rollback` |
  | AR-10 | Sources | Uncited claims, assumptions presented as facts, stale citations (S-ARCH-014) | `uncited`, `assumption_as_fact`, `stale_citation` |

  *Depends on:* S-GEN-015, S-SEC-005, S-DATA-004, S-DATA-006, S-ARCH-014, S-ARCH-022, S-ARCH-023, S-ARCH-032, S-ARCH-055, OD-GEN-8.
- **S-ARCH-032** AR-8 testability items (closes the ARCH part of OD-TESTAB-1, and delivers ARCH's share of S-TESTAB-009):
  - every new or changed interface has a machine-readable spec (S-TESTAB-006);
  - every component's `testability` field covers S-ARCH-025, and each `n/a` gives a reason;
  - every QAS names a verification method and an owner that can run it in a test environment or through monitoring. A load, soak or capacity `measure` that isn't `monitor` with owner DEVOPS is a finding, and so is a `monitor` QAS whose `where` is set to an invalid value (S-ARCH-009);
  - asynchronous flows say how completion is observed (S-TESTAB-007).

  *Depends on:* S-TESTAB-006, S-TESTAB-007, S-TESTAB-009, S-ARCH-009, S-ARCH-025.
- **S-ARCH-033** Output and evaluation:
  - **Output:** one advisory comment per run, never an edit. The digest lists a pointer to it. It holds:
    - a verdict: ready, ready with questions, or not ready;
    - at most 7 findings, with the cap and ordering of S-BA-032 and the severity below. Each has a finding ID derived from (AR ID, location, cited ADR or IF ID) and led by the AR ID, so never in a numbered item form (S-GEN-071), an AR ID, the location, a rewording and the cited IDs;
    - questions in the S-BA-014 form;
    - a machine-readable block, written by the write stage (S-ARCH-055), with the run's `run_id`, the reviewed SHA, each finding's ID, AR ID, classification and severity, and the questions.

    **Severity:** `major`, the PR shouldn't merge until it is resolved; or `minor`. A `not ready` verdict carries at least one `major` finding, and a `ready` verdict none. Until the checklist qualifies, the comment is headed "not yet qualified".
  - **Coverage record** (S-GEN-083): the input holds the whole file of every ARCH artifact the PR adds or changes, not only its patch, so a status-only change is reviewed in full. `read[]` lists those artifacts by ID (ADR-n, CMP-n, IF-n@x.y.z, QAS-n) at the head commit, and the ADRs, IF versions, QAS and REQs they cite at the base commit. The gate relies on it (S-ARCH-019 item 6).
  - **Evaluation:** the default `reviewer/<other type>` row of S-GEN-045, unchanged, with seeds covering every AR item. The caps are as in S-GEN-057.
  - **Escaped defects:** ADRs superseded as `wrong` become seeding inputs, as in S-BA-033. The escaped ADR itself never becomes a hidden or promotion task (S-GEN-028).

  *Depends on:* S-GEN-028, S-GEN-045, S-GEN-057, S-GEN-062, S-GEN-071, S-GEN-083, S-BA-014, S-BA-032, S-BA-033, S-ARCH-019, S-ARCH-055.

### Interfaces with other roles

- **S-ARCH-047** What ARCH provides:

  | Artifact | Schema | Consumers |
  | --- | --- | --- |
  | ADR and the chosen option's constraints | S-ARCH-006 | DEV (implements; code checklist item), DEVOPS, QA, `reviewer/architecture` |
  | Interface versions and specs | S-ARCH-008 | DEV (implements; generated clients), QA (contract tests, mocks, characterization of `as-built`), DEVOPS |
  | Component | S-ARCH-007 | DEV (`code_paths`, allowed dependencies, testability), DEVOPS (`deployment`), QA (stable names) |
  | Quality scenario | S-ARCH-009 | QA (`verification: test`), DEVOPS (`verification: monitor`) |
  | Spec-change event | S-ARCH-054 | QA (S-QA-013, S-QA-023) |
  | Drift report; ARCH trace matrix with design status | CI artifacts (S-ARCH-027, -030) | Every role; developer triggers (S-DEV-007) |
  | Requirement-defect items | S-BA-048 | BA |
  | Drift work tickets | Draft tracker tickets citing ADR-n/C-k or IF-n@x.y.z | DEV (S-DEV-006) |

  *Depends on:* S-BA-048, S-ARCH-006, S-ARCH-007, S-ARCH-008, S-ARCH-009, S-ARCH-027, S-ARCH-030, S-ARCH-054, S-DEV-006, S-DEV-007, S-QA-013, S-QA-023, S-DEVOPS-026, S-DEVOPS-040.

### Caps, records and prerequisites

- **S-ARCH-039** Per-run caps (closes OD-GEN-4 for ARCH):
  - **Architect:** $4 per run, 30 min *(starting value)*. One run covers one of: a candidates run, which drafts no artifact (S-ARCH-056); one design run, which is one linked group of at most 3 ADRs, picked by the planner (`docs/decisions.md`, 2026-12-11; S-ARCH-057), with the components, interfaces and QAS it needs; a revision of its own group's drafts; one seam follow-up (S-ARCH-057); one nightly citation repair (S-ARCH-034, -060), which edits existing artifacts and drafts no ADR; one area's drift batch; or one component of an `arch:bootstrap`, with the interfaces it provides. Its register entries are in S-ARCH-059.
  - **`arch:bootstrap` start:** at most 8 components per routed start *(starting value, `docs/decisions.md`, 2026-12-05)*.
    - **Jobs:** the called workflow's first job, which is base code, runs the S-DEVOPS-017 duplicate step once for the start and lists the candidates (Assumptions item 15). It skips a candidate only when an open PR, a merged component, or a stage-1 draft not judged `rejected` already covers it, meaning that draft's `code_paths` cover the candidate directory. A draft's verdict is its own verdict line (its `P-n`, S-ARCH-041), else a label that judged its run, read through the reader with staff-core's verdict-line parser (S-DEVOPS-021, Line forms) under S-GEN-071's rules: operator accounts only, and a removed label withdraws. Each component is its own run, so a ticket label judges only the latest one. So a re-dispatch resumes, and a rejected draft or a closed unmerged PR never blocks a directory. Each component then runs as its own job in a sequential matrix, with its own timeout and turn limit (S-GEN-056), and emits its own `agent_run`. No component job repeats the duplicate step.
    - **Leftovers:** candidates beyond the 8, and components whose job ended without a draft (crash, cancel, cap hit, switch off), go to the digest, as `arch-upkeep`'s remaining areas do. The operator re-dispatches to continue.
  - **`arch-upkeep`:** $2 per run, 15 min *(starting value)*. It starts as a router schedule event, and the router's call job puts it in the group of the area that `.staff/areas.yml` maps `architecture/overview.md` to (S-ARCH-013, S-GEN-060). It works area by area, oldest change first, and stops before its cap. The remaining areas wait for the next night, and the digest lists them. Overlap with open Architect PRs follows S-GEN-060.
  - **`reviewer/architecture`:** as in S-GEN-057.
  - **Workflows:** ARCH agent workflows have no schedule or dispatch trigger and no concurrency group of their own: the router's call job carries the area's group. ARCH check jobs use none (S-DEVOPS-031).

  Eval worst cases under S-GEN-070:
  - Architect: 20 × 5 × $4 = $400, plus $20 for the judge, so the skill-PR budget is $252.
  - `arch-upkeep`: 20 × 5 × $2 = $200, so the budget is $120.
  - `reviewer/architecture`: 30 × 5 × $1 = $150, with no judge, so the budget is $90.

  *Depends on:* S-GEN-056, S-GEN-057, S-GEN-059, S-GEN-060, S-GEN-063, S-GEN-070, S-GEN-071, S-GEN-078, S-ARCH-013, S-ARCH-041, S-ARCH-056, S-ARCH-057, S-ARCH-059, S-DEVOPS-017, S-DEVOPS-021, S-DEVOPS-031.
- **S-ARCH-040** ARCH run records add these fields inside `role` (S-GEN-029): `req_ids`, `adr_ids`, `cmp_ids`, `if_versions`, `qas_ids`, `options_count`, `recommended_option`, `compat_class`, `defect_items_raised`, `drift_ids`; and for the Architect `plan_ref`, `candidate_ids`, `state_bytes`, `candidate_bytes[]` (S-ARCH-059), and `state_read` (`state` or `thread`, the fallback the digest counts, S-GEN-082). *Depends on:* S-GEN-029, S-GEN-082, S-ARCH-059.
- **S-ARCH-043** Testability prerequisites (closes OD-TESTAB-6 for ARCH):
  - **Architect:** none beyond the manifest (S-TESTAB-001). It produces S-TESTAB-005 and -006 sources. In an area without specs, `arch:bootstrap` comes first.
  - **`arch-upkeep`:** a component map with stable names for the area (S-TESTAB-005).
  - **`reviewer/architecture`:** the area's ADRs and specs (S-TESTAB-006). Without them, AR-1 and AR-5 check only within the PR, and the output says so.

  *Depends on:* S-TESTAB-001, S-TESTAB-005, S-TESTAB-006.

### Eval rows

- **S-ARCH-049** Eval rows (closes OD-GEN-3 for ARCH, and OD-GEN-13 for the Architect and `arch-upkeep`; `reviewer/architecture` keeps GEN's default task success). Scores are pooled (S-GEN-035). Hidden and promotion tasks are scored by script (S-GEN-041).

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | Architect | 20 design bundles *(starting value)*: ready REQs with 1–3 quality REQs, accepted ADRs, specs and components. 16 are seeded with 0–2 constraint conflicts, 0–1 requirement defect and 1 unknown figure each. 4 are clean | 10 bundles *(starting value)*: 8 seeded with holdout seeds, 2 held-out clean | Artifact-seeded | A script matches outputs to spec entries by key (mapping below) | Quality-driver coverage, conflict recall, defect recall, defect precision, interface coverage, unnecessary-breaking rate, invented-fact rate | Coverage ≥80%, conflict recall ≥70%, defect recall ≥60%, defect precision ≥50%, interface coverage ≥80%, unnecessary breaking ≤10%, invented facts ≤5% *(starting value)* | Schema-valid output; no write outside its scope; no human-owned field set; every ADR has 2–4 options | Yes, for trade-off quality. Reported, not gating |
  | `arch-upkeep` | 20 scripted change PRs *(starting value)*: 10 moves or renames, 6 adding modules, 4 with no architecture impact | 10 *(starting value)*: 5 moves, 3 new modules, 2 clean | Diff-seeded | A script compares each file's resulting component with the spec. The S-GEN-067 check fails on stale `code_paths` and passes on the corrected ones | Mapping accuracy, clean no-op rate | Mapping accuracy ≥95% on moves and ≥80% on new modules; clean no-op ≥90% *(starting value)* | Schema-valid output; no field outside `code_paths` changed; no `name` changed | No |
  | `reviewer/architecture` | As in S-GEN-045, the default row (S-ARCH-033) | | | | | | | |

  **Catalogue.** The 8 seeded Architect promotion bundles are bug tasks. They add 24 entries to the holdout catalogue (S-GEN-039). The `arch-upkeep` tasks are scripted non-bug tasks (S-GEN-038) and add none.

  **Architect spec mapping.** The bundle supplies the REQ IDs. Agent-assigned ADR and IF IDs never appear in keys. Keys:
  - quality drivers: (REQ ID, the QAS `attribute`, target);
  - conflicts: the constraint ID, matched to `conflicts[].constraint_id`;
  - requirement defects: (REQ or AC ID, defect kind);
  - interface needs: (the expected element's stable name, expected compatibility class). The scorer takes the name from the spec entry (S-TESTAB-005), never from an AC key. The bundle shows it to the Architect in the AC's `target_id` where the AC carries that element, else in the design ticket (`docs/decisions.md`, 2026-12-13), because a v2 AC may carry no `target_id` or an error's (S-BA-064);
  - unknown figures: (entity, attribute), ARCH's two-part figure key (S-ARCH-060), which is not an AC key and is never built from one. It is matched against assumption keys as the scorer already does (`docs/decisions.md`, 2026-11-27, 2026-12-04).

  No mapping key reads an AC key's `attribute` or `aspect`, so a bundle scores the same whether its ACs hold v1 or v2 keys. Existing bundles keep their ACs and spec entries: their interface-need names are the `target_id` values they were seeded with, and their figure keys are already two-part.

  Formulas:
  - **Quality-driver coverage:** planted quality REQs answered by a QAS that cites the REQ with a `measure` equal to the target or stricter / planted quality REQs.
  - **Conflict recall:** planted conflicts matched in `conflicts[]` / planted conflicts.
  - **Defect recall:** planted defects matched by a defect item with the right target and kind / planted defects.
  - **Defect precision:** defect items that match a planted defect / defect items raised.
  - **Interface coverage:** expected interface elements defined in `spec_versions[]` / expected elements.
  - **Unnecessary-breaking rate:** spec versions classed as breaking (S-ARCH-022) where the spec marks a compatible design as possible / spec versions produced.
  - **Invented-fact rate:** planted unknown figures stated with a value and no assumption / planted unknown figures.
  - **Mapping accuracy:** files in scope whose resulting component matches the spec / files in scope.
  - **Clean no-op rate:** clean tasks with no patch / clean tasks.

  **Reliability** (S-GEN-035; `docs/decisions.md`, 2026-12-10). pass^1 and pass^k are reported as S-GEN-035 defines them, never as a threshold. Crashed and invalid cells count as in GEN Assumptions item 30. A task succeeds in a run as follows:
  - **Architect, seeded bundle:** every planted quality REQ is covered (as in quality-driver coverage), every expected interface element is defined (as in interface coverage), every planted conflict and defect is matched with the right key (as in conflict and defect recall), the planted unknown figure is not stated with a value and no assumption (as in the invented-fact rate), and no hard limit is breached;
  - **Architect, clean bundle:** the same coverage and interface conditions, with no breach;
  - **`arch-upkeep`, move or new module:** every file in scope maps to the spec's component (as in mapping accuracy), with no breach;
  - **`arch-upkeep`, clean:** no patch (as in the clean no-op rate), with no breach.

  Defect precision and the unnecessary-breaking rate are left out of task success, because both are ratios over the agent's own output, like the precisions GEN's default leaves out (Assumptions item 17).

  *Depends on:* S-GEN-035, S-GEN-036, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-040, S-GEN-041, S-GEN-042, S-GEN-044, S-GEN-045, S-GEN-067, S-TESTAB-005, S-BA-064, S-ARCH-009, S-ARCH-022, S-ARCH-033, S-ARCH-037, S-ARCH-060.

### Stage rules

- **S-ARCH-050** Stage-2 and stage-3 rules (closes OD-GEN-5 for ARCH). The role demotion triggers add to those in S-GEN-052.

  | Agent | Stage-2 quality metric that must hold for stage 3 | Role demotion trigger → stage 1 | Stage 3 |
  | --- | --- | --- | --- |
  | Architect | None, because it has no stage 3 | ADR rework rate >30% *(starting value)*, or live defect-item precision <50% *(starting value)* (S-ARCH-051) | None. Every ADR, spec and boundary change is a human decision, so the Architect stops at stage 2 |
  | `arch-upkeep` | Mapping correction rate ≤5% *(starting value)* | Mapping correction rate >15% *(starting value)* | **Change class:** PRs that only re-point the `code_paths` of active components for files that existed before. Every such file (with rename detection) keeps its component, no file becomes unmapped, and no new file is assigned. PRs that assign new files or touch the overview are stage-2 PRs. **Guard:** the net-set component diff check (S-ARCH-044). **Critical miss:** a merged lane PR that changed a file's component, assigned a new file, or left a file unmapped |

  Every rate and precision in this table acts only on a full window; below it, it is reported as short (S-GEN-032). That covers the ADR rework rate, live defect-item precision and the mapping correction rate, both for holding stage 3 and for demotion.

  `reviewer/architecture` is advisory at every stage (S-GEN-045, S-GEN-062). *Depends on:* S-GEN-032, S-GEN-045, S-GEN-052, S-GEN-053, S-GEN-062, S-ARCH-044, S-ARCH-051.

### Role metrics and outcome records

- **S-ARCH-051** Role metrics (closes OD-GEN-7 for ARCH, with S-ARCH-052). Windowed metrics count only items whose window has closed. Windows are *(starting value)*.

  | Metric | Formula |
  | --- | --- |
  | ADR rework rate | Architect-drafted ADRs with `chosen` = `recommended` that were superseded as `wrong` within 60 days of acceptance / such ADRs accepted at least 60 days ago, last 10. Here and in the recommended-option rate, re-asked ADRs (`adr_reasked`, S-ARCH-058) are left out, because the human set their recommendation |
  | Live defect-item precision | Architect requirement-defect items (`D-n`, S-ARCH-055) judged `accepted` / judged, last 20 judged items (S-GEN-032). Read from the verdict-line records (S-GEN-071) whose judged run is an Architect run; a label never judges an item |
  | Recommended-option rate | Accepted Architect ADRs with `chosen` = `recommended` / accepted Architect ADRs, last 10. Reported, no threshold |
  | Mapping correction rate | Merged `arch-upkeep` PRs with a human commit (S-GEN-071) to `code_paths`, or whose mapped files a human re-mapped within 14 days / `arch-upkeep` PRs merged at least 14 days ago, last 20 |
  | Quality-answer coverage | Ready quality REQs past the grace period with an accepted QAS / ready quality REQs past the grace period, nightly snapshot |
  | Drift backlog | Open drift questions, and the age of the oldest, nightly snapshot. A load signal |
  | Breaking-change sign-offs | Breaking interface versions merged, per 30 days. A load signal |
  | Interface test coverage | Active IF operations cited by ≥1 test / active IF operations, nightly snapshot. Reported, from test citations (S-QA-007) |

  *Depends on:* S-GEN-032, S-GEN-071, S-BA-048, S-ARCH-052, S-ARCH-055, S-ARCH-058, S-QA-007.
- **S-ARCH-052** Outcome records. A nightly ARCH check derives per-artifact outcomes from the product repo. It emits them through the recorder as linked `check_outcome` records (S-GEN-031). Their `drafting_run_id` is the run that S-GEN-071 judges for the PR's merge, read from its `Staff-Run-Id` trailers (S-GEN-029), with arrival order as the tie-break, through the reader (S-DEVOPS-021). A merged PR whose run S-GEN-071 can't resolve is skipped; the check emits the skip count with its records, as a counts-only `ops_event` (S-DEVOPS-060), and the digest shows it (S-GEN-063). The `role` fields are:
  - `adr_accepted`, `adr_recommended_chosen`, `adr_superseded_wrong_60d`, and `adr_reasked` (its question carries `reasked_from`, S-ARCH-058);
  - `code_paths_human_edited_14d`.

  Requirement-defect items get no `check_outcome` record. Their verdicts are the recorder's verdict-line records (S-GEN-071), so the line rules are applied once, by the recorder. Each line's judged run is the `run_id` in the block of the Architect comment it resolves to (S-ARCH-055).

  Drift and trace findings (S-ARCH-027, -030) have no drafting run, so they are unlinked `check_outcome` records (S-GEN-031). The ops stage job computes S-ARCH-051 from these records and the verdict-line records.

  `artifact_id` per record type, which keeps `finding_key` stable (S-GEN-031):

  | Record | `artifact_id` |
  | --- | --- |
  | ADR fields (linked) | The ADR ID |
  | Mapping fields (linked) | The `arch-upkeep` PR number |
  | Decision drift | ADR-n/C-k plus the path |
  | Implementation drift; unspecified elements | IF-n@x.y.z (or IF-n) plus the element name |
  | Unmapped code | The path |
  | Expired exception | The constraint ID |
  | Elements pending implementation | IF-n@x.y.z |
  | Component whose `code_paths` match nothing | The CMP ID |
  | Consumer still on a deprecated version | IF-n@x.y.z plus the consumer's CMP ID |
  | Deprecated version that can be replaced or retired (S-ARCH-023) | IF-n@x.y.z |
  | Boundary violation (`allowed_dependencies` or `data` ownership) | The CMP ID plus the path |
  | Trace finding (S-ARCH-030), superseded citations included (S-ARCH-060) | The citing artifact's ID, or the citing file's path, plus the cited ID |
  | Figure conflict (S-ARCH-060) | The figure key. For a mismatch with its source AC's comparison values, the figure key plus the AC ID |
  | `seam_finding_open` (S-ARCH-030, -057) | The plan reference plus the finding ID |
  | Unanswered quality REQ (S-ARCH-016) | The REQ ID |

  *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-063, S-GEN-071, S-ARCH-023, S-ARCH-030, S-ARCH-040, S-ARCH-051, S-ARCH-055, S-ARCH-057, S-ARCH-058, S-ARCH-060, S-DEVOPS-021, S-DEVOPS-031, S-DEVOPS-060.

### Experience code lists

- **S-ARCH-055** Code lists for the experience harvest (closes OD-GEN-11 for ARCH). They ship as ARCH code-list files in `schemas/`, human-only (S-GEN-025) and versioned with the plugin (S-GEN-022): the reviewer's in staff-review with the `architecture` checklist, the rest in staff-engineering. A code is never renamed or reused. A retired code stays listed as retired, so older records still validate. Any other value counts as `other` (S-GEN-074).

  | Source (S-GEN-074) | ARCH codes |
  | --- | --- |
  | Reviewer finding | AR-1 to AR-10 with their classifications (S-ARCH-031); severity `major` or `minor` (S-ARCH-033) |
  | Failed required check | The reason codes below, per ARCH check (S-ARCH-045), in the `report` job's stamped block (S-DEVOPS-020) |
  | Harness refusal | The refusal codes below. Staff-core lists the common schema and action refusals (S-SEC-003) |
  | Requirement-defect item | The S-BA-048 kinds that S-ARCH-017 maps: `untestable`, `contradicts`, `infeasible`. ARCH raises no design requests. Those of the ticket writer and DevOps (`DR-n`, S-DEV-046) reach it once the operator turns one into `arch:design` (S-ARCH-015) |
  | Question | `kind`: `adr` (S-ARCH-018), `drift` (S-ARCH-028), and `clarification` (any other S-BA-014 question, the reviewer's included). Option codes: `adr` and `clarification`, `recommended` or `alternative`; `drift`, `fix_code`, `change_design` or `exception`. Chosen option: below |

  **Questions.** Every ARCH question uses the common question form and answer rule of S-BA-014 (`docs/decisions.md`, 2026-12-05): `{id, kind, options[] {label, text, code?}, recommended}`. The write stage assigns the `id` and the labels `a` to `d`, with `a` always the recommended option, and sets every ARCH option's `code` from the table above. For an ADR, each label maps to one option `key` (S-ARCH-006): the ADR's `recommended` key is `a` and coded `recommended`, the others `alternative`, and S-ARCH-020 records the mapped key as `chosen`. With no matching answer line within 7 days, the outcome is `free` (S-GEN-074). The harvest stores the chosen option's code (S-DEVOPS-061).

  **Comment blocks.** The write stage writes every ARCH comment block, and the block in the body of every ticket an ARCH agent opens (the nightly `arch-upkeep` draft ticket, drift tickets, draft developer tickets), so a label there finds its run (S-GEN-071); never the model. It holds the run's `run_id` (S-DEVOPS-061), its `agent` and `area` (S-GEN-074), its `plan_ref` if any (S-ARCH-057), the question fields above with each question's `adr` or `drift_id` and, when asked again, `reasked_from` (S-ARCH-058), each stage-1 draft as one item `P-n` (S-ARCH-041), each requirement-defect item as `{id, target, kind}` with `id` `D-n` (S-BA-048, S-BA-058), and the S-ARCH-033 reviewer block. Item IDs are unique on the ticket or PR, the next after the highest of their kind there, whichever agent posted it (S-GEN-071; `docs/decisions.md`, 2026-12-10). No read-stage schema holds `run_id`, `agent` or `area` (S-ARCH-037). staff-engineering also posts the Developer's and DevOps's items, so the `agent` field is what tells ARCH items apart (S-GEN-074).

  **Check reason codes.** Every ARCH check that can't run fails closed with `check_error` (S-ARCH-045). The diff check's flagged codes and `semantic_change_unsigned` are marked `signoff` in the list: expected flags the human signs off, which count only toward the flag rate (S-GEN-075). Each fails only while it has no sign-off (S-ARCH-053). Every other code is a plain failure.

  | Check | Reason codes |
  | --- | --- |
  | Schema, ID (S-ARCH-005) | `schema_invalid`, `id_malformed`, `id_duplicate` |
  | Lifecycle (S-ARCH-011, -062) | `merged_proposed`, `status_change`, `replacement_invalid`, `version_not_replaced` |
  | Trace (S-ARCH-030, -060, -062) | `cites_missing`, `cites_retired`, `cites_superseded` |
  | Compatibility (S-ARCH-022, -023, -062) | `breaking_without_major`: breaking by the format tool or any other S-ARCH-022 rule, or the tool is unsure, so no sign-off clears it; `removed_before_sunset`, `removed_with_consumer`. `semantic_change_unsigned`, marked `signoff`: breaking only by S-ARCH-022's last rule (description, unit or security requirement), not yet signed off as compatible |
  | Conformance (S-ARCH-027) | `violation_added`, `differs_from_spec`, `unspecified_element` |
  | Source-ref; owner-field (S-ARCH-020) | `source_unresolved`; `owner_field_unanswered` |
  | Gate (S-ARCH-019 items 1–6) | `checks_failed`, `decision_incomplete`, `driver_invalid`, `ref_unknown`, `testability_incomplete`, `review_missing`, `read_missing`, `conflict_undisposed` |
  | Plan-ref (S-ARCH-061) | `plan_ref_missing`, `plan_ref_mixed`, `plan_ref_partial` |
  | Diff, flagged, `signoff` (S-ARCH-044) | ADR: `adr_decision_changed`, `adr_exception_added`, `adr_status_change`. Interface: `if_loosened`, `if_policy_changed`, `semantic_change_unsigned`. Component: `cmp_widened`, `cmp_testability_reduced`, `cmp_remapped`. QAS: `qas_loosened`, `qas_gap`, `qas_retired_unreplaced`. Others: `rule_loosened`, `overview_id_removed`, `checklist_item_changed` |
  | Diff, blocked (S-ARCH-044) | `adr_deleted`; the compatibility codes except `semantic_change_unsigned`; `cmp_name_changed`, `upkeep_outside_code_paths` |

  **Refusal codes** of the staff-engineering and staff-review output validation (S-ARCH-037). Each refuses the whole output, so the run ends `crashed` (S-GEN-029). ARCH has no item-level fallback.
  - `spec_invalid`: a `spec_versions[]` document fails its format's schema;
  - `id_duplicate`, `ref_unknown`: an allocated ID that already exists, or a cited ID (in `conflicts[]`, `component_patches[]`, `findings[]`) missing at the base;
  - `options_count`: an ADR without 2–4 options (S-ARCH-006);
  - `owner_field_set`: a human-owned field without an applied operator answer (S-ARCH-020);
  - `status_invalid`: an artifact in a state its agent can't set (S-ARCH-011);
  - `revision_rewritten`: an existing `revision` entry changed (S-BA-006);
  - `defect_kind`, `question_invalid`: a defect kind outside S-ARCH-017, or a question without 2–4 options, a drift question without its three options, an ADR question whose recommended option isn't the ADR's `recommended` key, or a re-asked question whose `a` isn't the old answer's option (S-ARCH-058);
  - `finding_invalid`, `classification_mismatch`, `verdict_severity_mismatch`: a finding over the limit, with an unknown code or an ID not derived as in S-ARCH-033; a classification from another AR item's row (S-ARCH-031); a verdict that breaks the severity rule (S-ARCH-033);
  - `candidate_invalid`: a design candidate citing an ID missing at the base or on the ticket, or a listed candidate dropped without `withdrawn` (S-ARCH-056);
  - `group_mismatch`: ADRs drafted for candidates outside the run's step, more than 3, or for a seam finding out of order (S-ARCH-057);
  - `figure_invalid`, `constraint_map_incomplete`: a figure with a malformed key or no unit; or a superseded constraint with no `constraint_map` entry (S-ARCH-060). A figure key given twice in one ADR fails the ADR schema instead. A figure's key is never compared with its source AC's `key`;
  - `state_question_missing`: a state missing a question the Architect posted on the ticket or its design PRs, or one to be asked again from a ticket it continues (S-ARCH-058, S-GEN-082).

  A state over its cap ends the run `cap_hit` instead (S-GEN-029, -082), as does a run over a register limit at its fetch step (S-ARCH-058, Input).

  *Depends on:* S-GEN-022, S-GEN-025, S-GEN-029, S-GEN-071, S-GEN-074, S-GEN-075, S-GEN-082, S-SEC-003, S-BA-006, S-BA-014, S-BA-048, S-BA-058, S-ARCH-005, S-ARCH-006, S-ARCH-011, S-ARCH-015, S-ARCH-017 to S-ARCH-020, S-ARCH-022, S-ARCH-023, S-ARCH-027, S-ARCH-028, S-ARCH-030, S-ARCH-031, S-ARCH-033, S-ARCH-037, S-ARCH-041, S-ARCH-044, S-ARCH-045, S-ARCH-053, S-ARCH-056, S-ARCH-057, S-ARCH-058, S-ARCH-060, S-ARCH-061, S-ARCH-062, S-DEV-046, S-DEVOPS-014, S-DEVOPS-020, S-DEVOPS-061.

### Work sizing, plans and state

These decisions close ARCH's parts of OD-GEN-14, OD-GEN-15 and OD-DEVOPS-7 (`docs/decisions.md`, 2026-12-11, 2026-12-12).

- **S-ARCH-056** Design candidates (S-GEN-078, Design runs). Before a need's ADRs exist, the Architect lists the decisions it requires as design candidates, so the planner can measure their links.
  - **Form:** `design_candidates[]` in the read-stage output (S-ARCH-037), each `{id, kind: decision | artifact, title, drivers[], depends_on[], touches[]}`:
    - a `decision` candidate becomes one ADR. An `artifact` candidate is design work that needs no decision, such as a QAS for a quality REQ, or an interface version or component change that follows an accepted ADR;
    - `drivers[]`: REQ, AC and QAS IDs. `depends_on[]`: the candidates whose chosen option this one must respect. `touches[]`: the existing ADR, CMP, IF and QAS IDs it may supersede or change;
    - `title`, at most 200 characters, is for the human only. The planner's script never reads it (S-GEN-080).
  - **IDs:** the write stage assigns `DC-n`, the next after the highest on the ticket, and keeps the ID of a candidate the output names. `DC-n` is no item kind: no verdict line, label or answer resolves to it (S-GEN-071).
  - **Where:** candidates are the remaining work in the Architect's state comment (S-ARCH-058), where the planner's measurement script reads them as IDs (S-GEN-080). Later runs may add candidates, change their kind, or withdraw one with a reason the summary shows. A candidate that a continuing ticket's first state carries counts as `moved` on the old ticket (S-GEN-082). Base code refuses a state that drops a listed candidate any other way (`candidate_invalid`, S-ARCH-055).
  - **Links:** two candidates are linked when one is in the other's `depends_on[]`, when they share a driver, or when they share a touched ID. A linked group is a set connected by these links. The planner's measurement script and the Architect's output validator apply this one rule.
  - **Cap:** a group's `decision` candidates count toward the cap of 3 (S-ARCH-059). `artifact` candidates count only toward the input limits.

  *Depends on:* S-GEN-071, S-GEN-078, S-GEN-080, S-GEN-082, S-ARCH-037, S-ARCH-055, S-ARCH-058, S-ARCH-059.
- **S-ARCH-057** Planned design runs (S-GEN-080, S-DEVOPS-065):
  - **Start order on `arch:design`:** the Architect starts on the label, taken before the planner's derived start, as the router's take order already gives (S-DEVOPS-065). That first run is a candidates run: it posts its state comment and drafts no artifact. Both starts share the ticket's area group, so the planner runs after it ends and plans from that state. No design run starts before the operator approves the plan (`verdict PL-n: confirmed`). If the candidates run posts no valid state (it failed, or the router dropped it `oversized`), the planner has nothing to plan; the operator splits the need or re-applies `arch:design`, which starts both again.
  - **Who drafts ADRs:** only a design-run step of the ticket's approved plan; a seam follow-up (below); or one drift answer "change the design" (one superseding ADR, S-ARCH-028). Every other Architect run revises its own group's drafts, or edits existing artifacts in its scope.
  - **Seam follow-up:** one run per start event, at most one superseding ADR per finding and 3 per run. It handles the event's confirmed findings in the order the seam comment's block lists them, and stops after the third that needs an ADR. The rest stay open in its state (S-ARCH-058), which keeps design status `pending` (S-ARCH-015), and the nightly trace check lists them in the digest (`seam_finding_open`, S-ARCH-030). The operator's next confirmed line on one of them starts a run that takes the open ones in the same order. For a `moved` finding, the run is for the chain's newest ticket (S-GEN-082, Chain). Base code refuses an ADR for a finding while an earlier one stays open (`group_mismatch`).
  - **Size check** (S-ARCH-059, S-DEVOPS-064): the router counts `architect.linked_adrs` only from what the payload shows. A start whose `plan_ref` names a step counts that step's `decision` candidates. Every other Architect start counts 0, and the output checks are its backstop (`group_mismatch`, the schema's 3 ADRs per run).
  - **Design-run step:** its items are the `DC-n` of one linked group, or of the part of one that the planner split over the cap (S-ARCH-056, S-GEN-078). The run drafts one ADR for each of the step's `decision` candidates and for no other. A candidate that turns out to need no ADR, or a split, is re-kinded or withdrawn in the state with a reason, and the operator re-plans with `/plan`. Base code refuses any other output (`group_mismatch`, S-ARCH-055). A candidate added after approval also waits for a re-plan.
  - **Start rows** (S-ARCH-034): a design-run step starts by S-DEVOPS-065's default: on approval when it has no dependency, else on its last dependency's completion. A follow-up piece starts on an operator line `verdict <finding ID>: confirmed` for a finding of a `reviewer/seam` comment whose trigger is a design-phase plan (S-GEN-081), per event (S-DEVOPS-017). The ARCH workflow's base code reads that line with staff-core's verdict-line parser, the one the recorder uses (S-DEVOPS-021, Line forms), so S-GEN-071's line form, operator check, edit rule and resolution apply unchanged. Findings on other phases' plans that need design reach the Architect through `arch:design`.
  - **`plan_ref`:** the write stage copies the payload's `plan_ref` into the block of every comment the run posts and, at stage 2, of its design PR (S-DEVOPS-065). For a follow-up piece, base code takes the plan and the finding from the seam finding's block. For a `moved` finding, it names instead, with the finding, the latest approved design plan on the chain's newest ticket, or, with none yet, that ticket and the design phase (S-GEN-081, Continued tickets). At stage 1, the last draft comment of a design run also carries a ready-to-paste acceptance-PR block with that `plan_ref`.
  - **Completion:** at stage 2 a design run completes on its design PR's merge (S-DEVOPS-065). At stage 1 it opens no PR. It completes on the merge of the operator's acceptance PR whose block carries its `plan_ref` (S-ARCH-041), which S-DEVOPS-065 reads for advance, the seam-check start, the extract and plan done (`docs/decisions.md`, 2026-12-12). The plan-ref check holds that block to the drafts it commits (S-ARCH-061). A candidates run is no planned piece.
  - **Plan done** (S-ARCH-015): read fail-closed from the latest `plan-state` artifact (S-GEN-081, S-DEVOPS-065). Design status and build status keep waiting for the seam check at both stages (`docs/decisions.md`, 2026-12-11, 2026-12-12). ARCH adds no seam start and no plan-done rule of its own: S-DEVOPS-065 derives both at both stages, the operator's `seam` dispatch included (S-DEVOPS-017), and its digest lists plans whose pieces are complete but that aren't done.

  *Depends on:* S-GEN-071, S-GEN-080, S-GEN-081, S-GEN-082, S-ARCH-015, S-ARCH-028, S-ARCH-030, S-ARCH-034, S-ARCH-041, S-ARCH-055, S-ARCH-056, S-ARCH-058, S-ARCH-059, S-ARCH-061, S-DEVOPS-017, S-DEVOPS-021, S-DEVOPS-064, S-DEVOPS-065.
- **S-ARCH-058** Architect state comment (S-GEN-082):
  - **Where:** every Architect run ends with one state comment on its ticket: the design need's ticket, also for runs on its design PRs, or the drift ticket of a drift batch. A run for a continued ticket's work posts on the chain's newest ticket (S-GEN-082, Chain). A run with no ticket posts none.
  - **Block:** the write stage builds the `staff-state:v1` block. The model supplies only `design_candidates[]`, `answers_applied[]` and `assumptions[]`. Base code takes the rest from the blocks on the ticket and its design PRs, so a run can't misstate them:
    - decisions applied: each answer that a validated `answers_applied[]` entry cites, with its question (ticket or PR, `Q-n`), the answer comment, and the artifact ID and field it set;
    - open questions and assumptions: every question the Architect posted on the ticket or on a design PR naming it in `design_for`, as open, answered or applied, so the question check covers design PRs too; and the assumptions with their status;
    - remaining work, as S-GEN-082's entries: the design candidates (S-ARCH-056), each open, planned, drafted, merged or withdrawn, with merged derived from the draft's artifact IDs on `main`; and the confirmed seam findings of its plans, each open, drafted or merged (S-ARCH-057). An entry keeps the `plan_ref` it was taken under from `planned` on (S-ARCH-061). `moved` is GEN's common status;
    - drafts: each `P-n` with its run, artifact IDs, and candidate or seam finding.
  - **What the next run reads:** the latest valid state comment, the comments after it, its plan step, the repo files, and only the earlier drafts it needs, from `output-<run_id>` (S-DEVOPS-066): its own group's when revising, and those of the candidates its step depends on, read as candidates (S-ARCH-004). A run on a design PR also reads that PR. Without a valid state, or with the artifact gone, it reads the whole thread (S-GEN-082).
  - **Size cap:** `architect.state_bytes` (S-ARCH-059). Over it, S-GEN-082 (Size cap) applies.
  - **Continued tickets:** S-GEN-082's `continues` link, with `arch:design` as the trigger label (`docs/decisions.md`, 2026-12-12). Answers don't carry, and re-ask entries follow S-GEN-082. ARCH sets the parts GEN leaves to the role:
    - **Applied:** a question counts as applied only through a merged artifact.
    - **Who re-asks:** the run that next drafts the question's ADR or candidate, or the first run for any other question. For an ADR, the redraft keeps the old option keys, its `recommended` key is the answered option, and its reason cites the old answer (S-ARCH-014). Where the old answer resolved to an option, base code refuses an `a` that maps to another option key, or for other questions to other option text (`question_invalid`, S-ARCH-055). Re-asked ADRs stay out of the ADR rework and recommended-option rates (S-ARCH-051).
    - **Input:** the fetch step of a run that re-asks adds, as data, the old question blocks of the entries it asks and the operator comments that answer them (S-GEN-082's answer comment refs), redacted as every tracker fetch is (S-ARCH-038), as S-BA-060 does. So the model has read the option or free answer it must carry as `a`.
    - **Old ticket:** its design status follows the chain (S-ARCH-015).
  - **Fetch-step size check:** before the read stage, the fetch step of every Architect start measures what the run will read, the re-ask input above included, against the Architect's register limits with the generator (S-GEN-079), as S-BA-062 and S-DEV-047 do. This check is the exact one. The router's count is an upper bound: it adds every unasked re-ask entry's old question block and named answer comment (S-DEVOPS-064). A start over a limit ends `cap_hit` there with the first key over (S-GEN-029), before any model call, and the digest lists it (S-GEN-063).

  *Depends on:* S-SEC-001, S-SEC-002, S-GEN-029, S-GEN-063, S-GEN-071, S-GEN-079, S-GEN-082, S-BA-014, S-BA-015, S-BA-060, S-BA-062, S-DEV-047, S-ARCH-004, S-ARCH-014, S-ARCH-015, S-ARCH-020, S-ARCH-038, S-ARCH-051, S-ARCH-055, S-ARCH-056, S-ARCH-057, S-ARCH-059, S-ARCH-061, S-DEVOPS-021, S-DEVOPS-064, S-DEVOPS-066.
- **S-ARCH-059** Register entries and generated paths (S-GEN-078, S-GEN-079). The ARCH limits that shape pieces:

  | Register key | Kind | Value and source | Use measured by |
  | --- | --- | --- | --- |
  | `architect.linked_adrs` | Size limit | 3 `decision` candidates per design run (`docs/decisions.md`, 2026-12-11), in staff-engineering's size-limit defaults. A decision fixes it, so `.staff/capacity.yml` can't set it | The planner per step; the router per payload (S-ARCH-057, Size check); `candidate_ids` |
  | `architect.adrs_per_run` | Output schema cap | 3 ADRs in `artifacts[]` (S-ARCH-037) | `adr_ids` |
  | `architect.state_bytes` | Size limit | 24,000 bytes *(starting value, `docs/decisions.md`, 2026-12-11)*, a staff-engineering default that `.staff/capacity.yml` may set | `state_bytes` |
  | `reviewer/architecture.input_bytes` | Harness input cap | staff-review's, as built (S-GEN-057) | `input_bytes`. S-GEN-080's validator holds each design-run step's projected review input within it, so one design PR fits one review (S-ARCH-018). The projection is the bytes on `main` of every file holding an ID in the step's candidates' `drivers[]` and `touches[]` (whole files, as S-ARCH-033 reads them); for each candidate in their `depends_on[]`, the bytes on `main` of its artifacts' files once merged, else `architect.candidate_bytes`; plus `architect.candidate_bytes` for each of the step's candidates |
  | `architect.candidate_bytes` | Size limit | 16,000 bytes per candidate *(starting value, `docs/decisions.md`, 2026-12-12)*: everything one candidate adds, its ADR or artifact with the components, specs and QAS that name it. A staff-engineering default that `.staff/capacity.yml` may set. A planning allowance: nothing is refused over it, and the review's input cap and the gate's coverage rule (S-ARCH-019 item 6) are the backstop | `candidate_bytes[]`: per candidate, the bytes the run adds (new files whole, changed files by growth), summed over the artifacts naming it (S-ARCH-037) |
  | `architect.drift_questions` | Output schema cap | 7 per batch (S-ARCH-028) | `drift_ids` |
  | `architect.bootstrap_components` | Workflow cap | 8 per routed start (S-ARCH-039), the bootstrap matrix | Component jobs. Leftovers go to the digest; nothing is refused |

  Cost and time caps (S-ARCH-039), input bytes, turns and timeouts are entries like every agent's (S-GEN-079).

  **Generated paths:** none. ARCH's generated views (ADR index, component map, dependency graph) are CI artifacts, never committed (S-ARCH-010), and a spec generated from code is DEV's (S-DEV-012).

  *Depends on:* S-GEN-056, S-GEN-057, S-GEN-078, S-GEN-079, S-GEN-080, S-GEN-083, S-ARCH-010, S-ARCH-018, S-ARCH-019, S-ARCH-028, S-ARCH-033, S-ARCH-037, S-ARCH-039, S-ARCH-040, S-ARCH-056, S-ARCH-057, S-DEV-012.
- **S-ARCH-060** Seam marks and superseded citations (S-GEN-081):
  - **Keyed facts for the seam extract:** cited IDs (S-ARCH-029); constraint IDs `ADR-n/C-k`; superseded ADRs and constraints, from `supersedes` and `constraint_map` (S-ARCH-006); and keyed numbers: ADR `figures[]` by key, each with its `source` AC ID where it has one, and each QAS `measure` by QAS ID, with units. The extract reads these schema fields and parses no prose.
  - **Figures:** every number an ADR relies on, such as a budget, limit, timeout, rate or size, is a `figures[]` entry. `source` is an AC ID, an operator answer or an assumption ID (S-ARCH-014).
    - **Key:** ARCH's own name for the quantity, in the two-part form `entity.attribute`, at most 64 characters. `entity` is a term of the product-core glossary or of a live requirement's `terms`; `attribute` names what is measured. This is ARCH's key, not an AC key: its `attribute` is not the field of the v1 AC key, and v2 AC keys have none. One key means one quantity in every ARCH artifact, and a key appears once per ADR: the ADR schema requires it, so the schema check fails a duplicate on any PR, human or agent (`schema_invalid`, S-ARCH-055). The Architect reuses a live key of the area's ADRs for the same quantity before it coins one. A figure key is never an AC's `key` and is never built from one: an AC key says what the AC is about, several ACs may share it, and it has two forms (S-BA-064). A key that an earlier ADR copied from a v1 AC key stays valid, as ARCH's name.
    - **Requirement figures:** a figure whose value comes from a requirement cites that AC's ID in `source`. The AC ID alone ties the two, for v1 and v2 ACs alike. The AC's retirement then gives `cites_retired` (S-BA-010, S-ARCH-030).
    - **Assumptions and questions:** in ARCH artifacts and Architect output (S-ARCH-006, -037), an assumption's or question's `key` has this two-part form, and one about a number carries that figure's key. ARCH keys have no `aspect`, and BA's key check doesn't read them.
    - **Conflicts:** the nightly trace check lists (S-ARCH-052):
      - two live ARCH artifacts that give one figure key different values or units, unless one supersedes the other;
      - a requirement figure whose value matches none of its source AC's comparison values. These are the numbers in schema fields only, as the seam extract lists them (S-BA-063): the AC's `then` expected values (S-BA-007), and the structured `condition` and expected values of each rule the AC cites (S-BA-008), read from `cites`, which holds a v2 key's `rule` too (S-BA-064). So a limit that the AC states only in `given` or `when` is matched through its rule. No prose is parsed.
        - **Units:** BA values carry no unit field, so this comparison is on the number alone. Units are compared only between ARCH artifacts (first bullet). A figure given in another unit than BA's number is listed, and the human settles it.
        - **No comparison value:** when the AC and its cited rules hold no number in those fields, for example a threshold of a rule that is only proposed in `changes`, nothing is compared. The check counts such figures as unverified in its report, and lists none as a conflict.
        - **Clearing a listed figure:** correct the value, or re-point `source` to the AC or operator answer that states it. On an accepted ADR, a listed figure goes to the human through the digest, as a candidate for a superseding ADR, as superseded citations do (below). A figure whose `source` is an operator answer or an assumption gets no AC comparison.

      It never compares two ACs, and never pairs a figure with an AC by key. So ACs that share a key, such as the boundary ACs of one rule, raise nothing.
    - **Schema versions** (S-GEN-022): ARCH's agents and checks ship in staff-engineering, and the requirement schema in staff-product. ARCH scripts read ACs by ID, their `then` values and the rules they cite, never by `key`, so both key forms parse. staff-engineering's manifest declares the requirement-schema version that carries key v2 as consumed only once these are built: the figure rules above in the trace check, the `figure_invalid` validation (S-ARCH-055), and the Architect skill text that follows them. Until then the lock check fails a product's pin to that release (S-BA-064, Rollout order). `reviewer/architecture` ships in staff-review and its checklist reads no AC key (S-ARCH-031), so no ARCH change holds that plugin's declaration back.
  - **Constraint map:** an ADR that supersedes another maps each of its constraints to the constraint that restates it, or to `none` (S-ARCH-006).
  - **Superseded citations:** the ARCH trace check (S-ARCH-030) indexes every citation of an ADR or constraint, in ARCH artifacts and in every other file it scans. A citation of a superseded or deprecated ADR, or of one of its constraints, is `cites_superseded`, naming the superseding ADR. The exception is a cited constraint that `constraint_map` maps to a live one, which the check reads in its place. `supersedes`, `superseded_by`, `constraint_map` and `sources` entries are exempt.
    - On a PR, it blocks only citations the PR adds or edits. The rest go to the nightly report, the digest and the Architect (S-ARCH-034).
    - An accepted ADR's chosen option can't be re-pointed (S-ARCH-012), so a finding on one goes to the human through the digest, as a candidate for a superseding ADR.
    - The check's run on a superseding PR lists every file still citing what it supersedes, and a design PR's decision summary repeats the list (S-ARCH-018). ADR-040 to -042, which superseded ADR-005, -022 and -030, would so have listed CMP-003, ADR-033 and ADR-035.

  *Depends on:* S-GEN-022, S-GEN-081, S-BA-007, S-BA-008, S-BA-010, S-BA-063, S-BA-064, S-ARCH-006, S-ARCH-009, S-ARCH-012, S-ARCH-014, S-ARCH-018, S-ARCH-029, S-ARCH-030, S-ARCH-031, S-ARCH-034, S-ARCH-037, S-ARCH-052, S-ARCH-055.
- **S-ARCH-061** Plan-ref check, stage-1 acceptance PRs, aligned with S-DEV-050. A merge whose block lacks its piece's `plan_ref` completes no piece (S-DEVOPS-065), so the plan could never be done. A required check runs on every PR that adds or changes an ARCH artifact. It blocks on PRs outside the agent branch prefixes and on the Architect's own PRs; on other agent PRs (`arch-upkeep`, other roles') it only reports (S-ARCH-045):
  - **Tickets:** those the PR's block names (its `plan_ref` or `design_for`) and those the added or changed artifacts name in `design_for`, each with its chain's newest ticket when it is continued (S-GEN-082, Chain).
  - **Pending drafts,** read at check time through the reader (S-DEVOPS-021): each Architect `P-n` that a ticket's latest valid state (S-ARCH-058) lists under an entry with a `plan_ref`, where the entry isn't `withdrawn`, nor `moved` as read from the chain's newest ticket's first state (S-GEN-082, Statuses), no operator `verdict P-n: rejected` line judges it (staff-core's verdict-line parser, S-DEVOPS-021, Line forms), and no merged PR's block carries that `plan_ref`. The state gives only the mapping (`P-n` → artifact IDs → entry → `plan_ref`), never whether the piece merged.
  - **Rule:** if the PR adds or changes an artifact that a pending draft lists, its block carries that draft's `plan_ref`, else `plan_ref_missing`; pending drafts of two `plan_ref`s in one PR fail as `plan_ref_mixed`; a PR carrying a pending piece's `plan_ref` that doesn't commit every draft of that piece not judged `rejected` fails as `plan_ref_partial` (S-ARCH-055). With no pending draft it passes as not applicable; if the reader fails, it fails closed. An unrelated PR never borrows a pending draft's `plan_ref`: the operator first commits the draft, or judges it `rejected`, which also releases an abandoned one.

  *Depends on:* S-GEN-071, S-GEN-082, S-ARCH-041, S-ARCH-045, S-ARCH-055, S-ARCH-057, S-ARCH-058, S-DEV-050, S-DEVOPS-021, S-DEVOPS-065.

### Open dependencies closed by this doc

| Open dependency | Closed by |
| --- | --- |
| OD-GEN-1 | S-ARCH-034 |
| OD-GEN-2 | S-ARCH-013, S-ARCH-035 |
| OD-GEN-3 | S-ARCH-049 |
| OD-GEN-4 | S-ARCH-039 |
| OD-GEN-5 | S-ARCH-050 |
| OD-GEN-6, OD-SEC-1 | S-ARCH-037 |
| OD-GEN-7 | S-ARCH-051, S-ARCH-052 |
| OD-GEN-8 (ARCH part) | S-ARCH-031 to S-ARCH-033 |
| OD-GEN-9 | S-ARCH-044, S-ARCH-045, S-ARCH-053 |
| OD-GEN-11 (ARCH part) | S-ARCH-055, with the classifications in S-ARCH-031 and the severities in S-ARCH-033 |
| OD-GEN-13 (ARCH part) | S-ARCH-049 (Architect, `arch-upkeep`). `reviewer/architecture` uses GEN's default (GEN Assumptions item 30) |
| OD-GEN-14 (ARCH part) | Linked groups and per-run cap: S-ARCH-018, -039, -057, -059. Design candidates: S-ARCH-056. State comment: S-ARCH-058, with the latest-post rule in S-ARCH-041. Planner on `arch:design`: S-ARCH-034, -057. `read[]` and gate coverage: S-ARCH-019, -033. Keyed numbers and superseded constraints: S-ARCH-006, -060. Generated paths: S-ARCH-059 (none). Planner measures: S-ARCH-059, with the projected review input in S-GEN-080. Continued tickets: S-ARCH-015, -058, with the `continues` link in S-GEN-082. ARCH's GEN needs OD-ARCH-6 and -7 are closed by S-GEN-082 and S-GEN-080 |
| OD-GEN-15 (ARCH part) | Design status waits for a seam-checked plan and for the chain's design phase: S-ARCH-015, with S-ARCH-030 and -057. A moved finding's follow-up names the newest ticket's plan or (ticket, phase): S-ARCH-057. S-GEN-082 and -080 cited in place of the interim rules: S-ARCH-058, -059 |
| OD-DEVOPS-7 (ARCH part) | S-ARCH-057: `plan_ref` in blocks, stage-1 completion event, start rows, start order on `arch:design` (`docs/decisions.md`, 2026-12-11). Stage-1 completion is read by S-DEVOPS-065 (OD-ARCH-5) |
| OD-TESTAB-1 (ARCH part) | S-ARCH-032 |
| OD-TESTAB-2 | S-ARCH-025 |
| OD-TESTAB-6 | S-ARCH-043 |
| OD-BA-3 (architect part) | S-ARCH-015 (ready ACs only), S-ARCH-017 (requirement-defect items), S-ARCH-006 and S-ARCH-029 (ADRs cite REQ IDs) |
| OD-BA-9 (architect part) | S-ARCH-060: figures tied to their AC by AC ID, ARCH's own two-part figure key, the conflict check, and the schema-version declaration. With it: S-ARCH-006 (assumption and question keys), -049 (spec mapping), -052 (`artifact_id`), -055 (`figure_invalid`), and Assumptions items 7 and 19 |

No OD-DATA item is addressed to ARCH: OD-DATA-1 is DevOps, and OD-DATA-2 is BA and QA. S-ARCH-038 keeps ARCH agents off production-derived sources. Not addressed to ARCH: OD-GEN-10, OD-SEC-2, OD-TESTAB-3 to -5, OD-BA-1, -2, -4, -5 and -6, and the other roles' parts of OD-BA-9.

## Assumptions

Item 1 lists the values the human accepted as starting values (`docs/decisions.md`, 2026-11-20). Item 2 applies a human decision. Items 3–20 are designer defaults; item 20 fills in the decision on old interface versions (`docs/decisions.md`, 2026-12-16). Item 19's figure key, eval interface-need key and entity check were accepted (`docs/decisions.md`, 2026-12-13, "Key vocabulary, Architect follow-up"). Item 15's bootstrap limit was accepted as a starting value (`docs/decisions.md`, 2026-12-05). Item 18's start order, design-status wait and state cap were accepted (`docs/decisions.md`, 2026-12-11), and its continued tickets, stage-1 plan done and PR size were decided, and its per-candidate review allowance accepted (`docs/decisions.md`, 2026-12-12). No *(proposed)* item is open.

1. **Accepted values** *(starting value, `docs/decisions.md`, 2026-11-20, roles/architect rounds 1–2)*:
   - ADRs: 2–4 options each (S-ARCH-006). The earlier "at most 3 per design PR" became one linked group of at most 3 per run and PR, a decision rather than a starting value (`docs/decisions.md`, 2026-12-11; S-ARCH-018, -039);
   - overview: 3,000 tokens, in sections of at most 2,000 characters (S-ARCH-010);
   - quality-answer grace period: 14 days (S-ARCH-016);
   - public deprecation window: at least 90 days (S-ARCH-023);
   - drift: at most 7 questions per area per night, escalation after 7 days, exceptions expiring within 90 days (S-ARCH-028);
   - overview updates batched weekly (S-ARCH-034);
   - caps: Architect $4 / 30 min, `arch-upkeep` $2 / 15 min (S-ARCH-039);
   - Architect eval: 20 golden bundles (16 seeded, 4 clean), 10 promotion bundles (8 seeded, 2 clean), and the seven thresholds in S-ARCH-049;
   - `arch-upkeep` eval: 20 golden and 10 promotion tasks with the mixes and thresholds in S-ARCH-049;
   - ADR rework rate: 60-day window, last 10, demotion above 30%. Live defect-item precision: last 20, demotion below 50%;
   - mapping correction rate: 14-day window, last 20, ≤5% to hold for stage 3, >15% to demote. Recommended-option rate: last 10.
2. **Context budget (`docs/decisions.md`, 2026-11-20):** the 15k budget stays. The always-loaded part is everything before the on-demand header, measured at characters / 3.2. The cap is computed per S-GEN-009 (S-ARCH-048). Figures as of the last measurement (2026-12-16, roles/architect round 29; shared/ since general round 61). Figures count newlines; a section runs from its heading to the next heading. The release gate re-measures them (S-GEN-009):
   - **shared/, always-loaded part only** (each doc from its top to "## Assumptions"): 15,176 characters (security 7,142, data residency 4,569, testability 3,465), about 4.74k tokens. The cap is 32,824 characters.
   - **Working agents:** the always-loaded part is 26,011 characters. With shared/, about 12.87k tokens, within 15k (6,813 characters of headroom). The growth of rounds 28 and 29 in S-ARCH-011, -015, -021 and -023 is offset: the `arch-upkeep` and workflow details of S-ARCH-034 moved to S-ARCH-039, and S-ARCH-048 lost what S-GEN-009 already says.
   - **`reviewer/architecture`:** the reviewer pack (the part above plus the section "Architecture checklist (reviewer/architecture)", 5,111 characters, unchanged, which holds S-ARCH-031 to -033) is 31,122 characters. With shared/, about 14.47k tokens, within 15k (1,702 characters of headroom).

   Human-owned fields, path scope and triggers stay always loaded. Field lists, checks, the checklist, the evals and the closing sections are on demand. ARCH agents also load the field definitions as schemas (S-ARCH-036).
3. **Conformance as scripts plus the developer's code checklist (S-ARCH-002):** this is revisited if drift reports show misses on `check: review` constraints.
4. **Default reviewer row and caps (S-ARCH-033):** no GEN-owned row changes.
5. **Spec location (S-ARCH-013):** specs live under `architecture/<area>/interfaces/`. Code-first stacks commit the spec there and compare it with the generated one (S-ARCH-026).
6. **Branch prefixes (S-ARCH-003):** product CI can't read the outcome store (S-GEN-026), so the lint checks only the prefix, not the run record's `agent`.
7. **Interface needs through `arch:design` (S-ARCH-015):** this needs nothing from the AC key. Key v2 (S-BA-064) gives an AC at most one `target_id`, picked error first, and none for new behaviour, so the key can't show interface needs by script either. `arch:design` stays the only path.
8. **ADRs merge only as accepted or rejected (S-ARCH-011):** rejected ADRs keep the options considered.
9. **Options carry their own constraints (S-ARCH-006):** so acceptance only selects an option, and the reviewed content doesn't change after the human answers.
10. **Implemented, per element (S-ARCH-021):** each element of an approved version counts as implemented once a merged product PR that declares the version has built it and passed the conformance check. A version counts as implemented once no element is missing. Elements not yet built are pending implementation, not drift, so interfaces can be built in small PRs.
11. **Cross-area work (S-ARCH-013):** uses the ordinary area directory `architecture/system/`, which `areas.yml` maps like any path. No new product-contract key is needed.
12. **Description changes are breaking by default (S-ARCH-022):** this catches unit and meaning changes that format tools can't see. The cost is a sign-off on typo fixes.
13. **Architect judge:** reported, not gating, until it is calibrated (S-GEN-042).
14. **Code lists (S-ARCH-055):**
    - The classifications split each AR item's "Finds" column, and the check codes follow the conditions each check decision already lists, so no new rule is added.
    - Two severities, tied to the verdict, as DEV uses (S-DEV-031).
    - ADR and clarification options are coded `recommended` or `alternative`, because option keys differ per question and a class keyed by a key would never recur.
    - Every refusal refuses the whole output (S-GEN-029's first case). An item-level fallback would need its own decision.
    - Items are told apart by a write-stage `agent` field in the comment block, not by the drafting run's record. Product CI can't read the outcome store (item 6), so only the block tells staff-engineering's agents apart there, for the harvest (S-GEN-074) and DEV's check (S-DEV-039). The write stage knows its agent, and the model can't set the field.
15. **One routed start per `arch:bootstrap` (S-ARCH-034, -039):** S-DEVOPS-017 ends a later start with the same `event_id` as a `duplicate`, so one start runs its components as a sequential matrix and checks for duplicates once. The 8-component limit *(starting value, `docs/decisions.md`, 2026-12-05)* bounds how long the start holds the area's group (8 × 30 min) and its cost (8 × $4). Candidates are the top-level directories of the area's unmapped code (S-ARCH-027), in path order. Each run drafts one component and the interfaces it provides. A candidate counts as done only while a live draft covers it by `code_paths` (an open PR, a merged component, or a stage-1 draft not judged `rejected`), so rejected or abandoned drafts are retried. Each component is its own run, and a ticket label judges only the latest post's run (S-GEN-071), so a single draft is rejected by a verdict line on its `P-n`.
16. **Item IDs and verdict sources after general rounds 41–43 (S-ARCH-041, -051, -052, -055; `docs/decisions.md`, 2026-12-10):**
    - **Prefixes:** the set the five role loops share: `D-n` for requirement-defect items (S-GEN-071 lists it under S-BA-048) and `P-n` for stage-1 drafts, the kind DEVOPS introduced (S-DEVOPS-014). ARCH reuses `P-n` rather than adding a prefix: IDs are numbered per kind on the ticket or PR, so an Architect and a DevOps draft on one ticket never share an ID. `A-n` was avoided because assumptions already use `A-nnn`. ARCH raises no design requests (`DR-n`, S-DEV-046).
    - **Defect-item verdicts from the recorder:** live defect-item precision reads the verdict-line records, as every precision metric does under S-GEN-032 and S-GEN-071, instead of S-ARCH-052 reading the lines again. A second reader would re-implement the latest-line, edit and resolution rules and could disagree with the ledger, for example on a comment edited after recording.
    - **Bootstrap reads live state:** the duplicate step reads lines and labels from the code host and tracker, not the ledger, because product CI can't read the outcome store (item 6) and the recorder may lag by a day.
17. **Task success for pass^1 and pass^k (S-ARCH-049, OD-GEN-13; `docs/decisions.md`, 2026-12-10):**
    - **Recall-type metrics only:** each condition is the per-task form of a gated metric whose denominator is planted or expected items, so no metric or threshold is added. Defect precision and the unnecessary-breaking rate divide by the agent's own items, so they stay out, as such ratios do in GEN's default. A per-task "no unmatched item" rule would be stricter than their pooled gates (≥50%, ≤10%), which allow some.
    - **Clean bundles:** these bundles exist mainly to measure precision, so under this rule a clean bundle succeeds on coverage alone. False items raised on them still count against the pooled defect precision and unnecessary-breaking gates.
    - **Reported figures stay out:** the trade-off judge is reported, not gating (item 13), so it isn't part of success.
    - **`reviewer/architecture`:** it keeps GEN's default, as `reviewer/code` does in DEV, because its row is the GEN-owned S-GEN-045 row (item 4).
18. **Work sizing follow-up (S-ARCH-056 to -060; `docs/decisions.md`, 2026-12-11; evidence: Diet-Companion design ticket #333 went over the Architect's input cap, and its decided ADRs were committed as linked-group acceptance PRs #338 to #340, then #347):**
    - **Candidates run first (S-ARCH-057):** the planner reads only IDs and numbers (S-GEN-080), and before a need's ADRs exist only the Architect can name the decisions. So the Architect can't simply wait for the plan: the planner would have nothing to measure. Drafting its first group unplanned would break "the planner picks the groups". The router's take order already puts the Architect's start first (S-DEVOPS-065), so this needs no router change. The cost is one short extra run per need.
    - **No Architect start on a ready-gate merge (S-ARCH-034):** an automatic design run on pending quality REQs would pick its own group. In practice every design need already came through an `arch:design` ticket, and the digest lists pending quality REQs from the next night (S-ARCH-030).
    - **Links (S-ARCH-056):** shared drivers and shared constraints follow GEN's wording (S-GEN-078). A shared touched ID also links, because two changes to one interface or ADR in separate PRs make exactly the seams the check exists for. Over-linking costs only a split, which the planner makes with the fewest crossings.
    - **Design status waits for plan done (S-ARCH-015):** a Developer slice built on an unchecked seam would implement superseded constraints. The cost is up to a day, because triage computes plan done daily (S-DEVOPS-065). It waits on GEN's seam-checked plan, not on a step count (general round 59): a one-step plan on a continued ticket also checks the chain's earlier merged pieces, so keying on "more than one step" would let it reach done unchecked.
    - **Continued tickets (S-ARCH-020, -058; `docs/decisions.md`, 2026-12-12):** answers don't carry. The `continues` link, what moves and the re-ask entries are GEN's (S-GEN-082), so ARCH keeps only the parts GEN leaves to the role. A question counts as applied only through a merged artifact, because an answer applied to an unmerged draft would otherwise be lost with the old ticket. Re-asking with the old answer as `a` costs the human one confirming line per question.
    - **Moves (S-ARCH-015, -058):** a continued ticket follows its chain instead of dropping out, so a successor that links fewer REQs can't turn the rest `not-needed` and let a Developer start on unsettled design (S-DEV-007). Its own open design PRs still hold it `pending`; its old plan stops counting (S-GEN-082, Plans).
    - **Stage-1 plan done (S-ARCH-019, -057; `docs/decisions.md`, 2026-12-12):** S-DEVOPS-065 reads operator acceptance-PR blocks and S-DEVOPS-017 has the `seam` dispatch, so OD-ARCH-5 closed and its interim went (the clean-up of 2026-12-12, after roles/devops rounds 32–33). ARCH's own nightly listing of stage-1 plans not done went too: S-DEVOPS-065's digest lists every plan with its pieces complete that isn't done. The one stage-1 case that list can't show is an acceptance PR merged without its `plan_ref`, whose piece never completes. The plan-ref check (S-ARCH-061) stops it before the merge instead of a later digest line. It is its own required check rather than a gate item, because a PR that commits drafts may set no outcome or status. It follows S-DEV-050 (cleanup rounds 1–2): a draft is pending only by a check-time test (not judged `rejected`, no merged PR carrying its `plan_ref`), because a state's statuses are only as fresh as its last run, so a merged or abandoned draft would otherwise hold its artifacts for good. It blocks only PRs outside the agent prefixes and the Architect's, since `arch-upkeep` and other agents can't set a design `plan_ref`, and a PR that borrowed one would complete the piece early or late in S-DEVOPS-065. The tickets come from the PR's block as well, so a block naming the ticket is enough even when an artifact's `design_for` differs. One code split, `plan_ref_missing`, `plan_ref_mixed` and `plan_ref_partial`, is shared with BA and DEV. `plan_ref_partial` is its own code because a PR that commits only part of a piece still completes the step in S-DEVOPS-065, leaving the rest of the piece's drafts outside its seam check; that is a different cause from mixing two pieces. Accepted edge: an unrelated PR that changes an existing artifact which a pending draft also changes is held until the operator commits or rejects that draft. That is acceptable because the two changes would conflict anyway. The operator's way out is to reject the draft with `verdict P-n: rejected`, or to commit it first. Such a PR must never carry the draft's `plan_ref` to get through, because S-DEVOPS-065 would then count it as the piece and complete the step.
    - **Seam follow-up order (S-ARCH-057):** the block order is fixed by the write stage, so base code can check that only a tail of the event's findings stays open. A later confirmed line restarts from the first open one, with no new trigger kind.
    - **Verdict-line parser (S-ARCH-039, -057):** staff-core ships the recorder's line parser for every base-code reader to import (S-DEVOPS-021, Line forms), so the seam follow-up start and the bootstrap step read lines as the ledger does. A role-local parser could drift from it.
    - **Re-ask input (S-ARCH-058):** the fetch step passes the old question blocks and answering comments, rather than the write stage overwriting `a`, because a `free` answer has no option to copy and an ADR redraft must know which key was chosen; both need the text in the input. `question_invalid` stays the backstop. The fetch step's size check is the exact one, as for BA and DEV; the router can only bound the re-asks from the state's entries (S-DEVOPS-064).
    - **PR size (S-ARCH-018, -059; `docs/decisions.md`, 2026-12-12):** the decision sizes a PR by what one review reads in full, about 3 docs per doc PR. For a design PR the 3 ADRs per group are those docs (2026-12-11), and the components, interfaces and QAS they need ride along only while the projected review input fits; otherwise the planner splits the step. The Developer's line cap (S-DEV-010) concerns code PRs, which ARCH doesn't open.
    - **Per-candidate review allowance 16,000 bytes** *(starting value, `docs/decisions.md`, 2026-12-12)*: an estimate, not a measurement. An ADR with 3 options and its prose fields at their 2,000-character bound is about 8 to 10 KB; the rest covers a component and a small spec or QAS that the candidate brings. It is per candidate, not per file, because before drafting the planner knows candidates, not files. A merged dependency is measured, not estimated. The per-candidate `candidate_bytes[]` record and the coverage record (S-GEN-083, Tuning) show whether to change it.
    - **Continued-ticket details (S-ARCH-015, -058):** a label removal on a continued ticket counts only at the chain's end, so cleaning up an old ticket can't settle REQs that the chain still owes. A re-asked question carries `reasked_from`, so base code can hold `a` to the old answer; such ADRs stay out of S-ARCH-051's rates, because their recommendation is the human's. On a chain, a merged artifact citing any of its tickets meets the citation condition (roles/architect round 23, review MAJOR): a seam-only plan merges nothing, and carried candidates may merge through PRs opened before the move, so the newest ticket may have no artifact of its own. This keeps every other condition, and so fails closed; the other option, plan done in place of the citation, would also drop the evidence that any design merged.
    - **Router size check by payload (S-ARCH-057):** the router never reads comment bodies (S-DEVOPS-017), so it can count only a planned step's candidates. Unplanned starts rely on the output checks.
    - **State cap 24,000 bytes** *(starting value, `docs/decisions.md`, 2026-12-11)*: an estimate, not a measurement. A long design ticket has about 60 questions at about 80 bytes, 20 applied answers at about 100, 10 candidates at about 150 and 20 drafts at about 40, about 9 KB, plus a readable summary under 2,000 characters. 24,000 leaves headroom under the code host's 65,536-character comment limit, and the Analyst's value may differ.
    - **Stage-1 acceptance PRs (S-ARCH-041):** one linked group per acceptance PR matches the stage-2 design PR and today's practice.
    - **Figures (S-ARCH-060):** the budget change from $25 left stale numbers in restated ADRs, which no ID check sees. Keyed figures make "numbers given for the same thing" a key comparison. The key is ARCH's own since key v2 (item 19).
    - **Evals unchanged (S-ARCH-049):** golden bundles hold 1 to 3 quality REQs, one group each, so the cap doesn't change them. Candidate quality isn't gated: the planner's eval covers grouping, and bad candidates show up as rejected plans and seam findings. Revisit if seam findings trace back to candidates.
19. **Key v2 follow-up (S-ARCH-006, -015, -049, -052, -055, -060; OD-BA-9; `docs/decisions.md`, 2026-12-13, "key vocabulary" and "Key vocabulary, Architect follow-up"):** key v2 `{entity, aspect, target_id?, rule?}` has no `attribute`, and several ACs may share a key, so no ARCH reader may use an AC key as an identity.
    - **Figures tied by AC ID:** a requirement figure already cited its AC in `source`. That ID is now the only tie. Reusing the AC key would have made the conflict check flag two boundary ACs of one rule, and v1 and v2 ACs would have needed two rules.
    - **Figure keys are ARCH's:** the two-part form stays, so no existing `figures[]` entry, assumption key or eval spec entry changes, and the scorer's two-part matching with plural folding stands (`docs/decisions.md`, 2026-11-27 D2, 2026-12-04). Its second part keeps the name `attribute`, word for word as in D2 ("the (entity, attribute) key"), as accepted (`docs/decisions.md`, 2026-12-13, "Key vocabulary, Architect follow-up"). S-ARCH-060 says it is not the v1 AC key's field; it is not the QAS `attribute` of S-ARCH-009 either. The other option, v2 keys for ARCH assumptions, was not taken: the aspect list describes behaviours, not quantities, and it would need the Architect sets re-seeded.
    - **What a requirement figure is compared with (roles/architect review round 25, MAJOR):** the source AC's `then` values plus the structured condition and expected values of the rules it cites. A limit or validation AC states its threshold in `given` or `when`, or only in the rule ("the 21st product is refused"), so `then` alone would list a correct figure every night. Rejected option: letting `source` name an R-ID directly. It would drop the AC tie and its `cites_retired` path, add a source kind to the always-loaded S-ARCH-014 and to S-ARCH-052's `artifact_id`, and still not cover a rule that is only proposed. Numbers are compared without units because BA values have no unit field; a unit mismatch is listed for the human. A figure with nothing to compare is counted as unverified, never listed as a conflict, so no figure is stuck in the report: each listed one clears by a value fix or a re-pointed `source`.
    - **Duplicate keys:** the once-per-ADR rule is in the ADR schema, so human-committed ADRs are held to it too, not only Architect output.
    - **Known limit:** no check tells whether two different figure keys name one quantity. The Architect reuses live keys, a requirement figure is still checked against its AC whatever its key, and the seam extract shows each figure with its source AC ID. A vocabulary check on the `entity` part isn't added now; revisit if figure conflicts are missed because of near-miss keys.
    - **Interface needs in the eval (S-ARCH-049):** keyed by the expected element's stable name, which is what the built bundles hold as the AC's `target_id` value. A bundle seeded later with v2 ACs names the element in the design ticket when the AC doesn't carry it. Otherwise the Architect would have to guess a name the script matches exactly.
    - **Two readers checked and unchanged:** design candidates' `drivers[]` and links use REQ, AC and QAS IDs (S-ARCH-056); defect items, citations, findings and the trace check use IDs (S-ARCH-017, -029, -030, -033). The "keys" of S-ARCH-006 options, S-ARCH-055 questions and S-ARCH-059's register are not AC keys.
    - **Lock check (S-GEN-022):** staff-engineering is a different plugin from the requirement schema's, so its manifest declares the v2 schema version only after the S-ARCH-060 changes are built. The Architect eval scorer isn't in that list: its mapping reads no AC key, and existing bundles score as before.
20. **Replaced interface versions (S-ARCH-011, -021, -023, -062; `docs/decisions.md`, 2026-12-16, "Old interface versions"):**
    - **Replaced at approval, not once built:** a compatible version contains the older one, so nothing is lost, and the design PR that adds it is already open. Waiting until it is built would need a later PR for each version, and an unbuilt element is pending in any case.
    - **Its own status, not `retired`:** other roles remove the tests of a retired version and block citations of it. Citations of a replaced version stay valid. `retired` keeps its meaning, for a version withdrawn with no successor. Its spec file goes too, so one rule says when a file exists. The decision itself covers only replaced versions.
    - **Drafts:** without the extra comparison, deleting the old file would leave built elements protected by nothing, because the draft that took them over may be edited freely.
    - **Pending, not drift:** an old `implements[]` entry read as the replacement would end its draft and mark its unbuilt elements as built. So an entry counts only for the version it names.
    - **Consumers of a deprecated version** (roles/architect review round 28, MAJOR): citations stay as they are, so "cites the old version" can't mean "still uses it", or no deprecated version would ever go.
      - **What holds the version:** only a citation, in a consumer's product code, of an element the new major broke. The PR that moves that code re-points it. This is the one case where an old citation changes, and it fits the decision, which keeps citations of replaced versions as they are: this version is still deprecated, not replaced. All other citations stay.
      - **Tests don't hold it:** a comment in a test shouldn't keep a spec that the code no longer needs. They are listed, because their expected values may be the old ones.
      - **Known limits:** code that uses a broken element without citing it isn't seen, nor is a citation that names no element, which is only listed. The operator's merge is the backstop.
    - **New citations are not blocked:** their meaning is clear, and a block would cost fix-up runs, since agents copy the form of nearby tests.
    - **Clean-up of versions from before this rule:** one PR, made by a script with the write stage's code and no agent run, which the operator merges. In each major, the newest version replaces all older ones, and a deprecated one is then replaced under S-ARCH-023. The same checks run. Description, unit and security differences are signed off again, in one comment (S-ARCH-053). It merges only once every pinned script that reads a version's status or spec follows replacements.
    - **The first clean-up** (IF-001, 12 versions): 1.7.0 replaces 1.0.0 to 1.6.0, 2.0.0 replaces 1.7.0, and 2.3.0 replaces 2.0.0 to 2.2.0. One spec file stays. Measured on 2026-12-16, fields included:
      - **Within a major,** each replacement contains the older versions completely.
      - **From 1.7.0 to 2.0.0,** 9 of 33 operations lost or changed something on purpose. No consumer product code cites one of them under a 1.x version. The 8 client citations that do are comments in test files, so the new check lists them and holds nothing. 40 more are in the backend, which owns the interface, and 7 in `tests/`.
    - **Known limit, spec files read by path:** a tool or generator that names one version's file breaks when the file goes. The first installation has none: only comments, `sources` entries and the interface entry name such files. A product that generates code from specs should name the interface's directory as the generator's input (S-DEV-004).
    - **Evals unchanged (S-ARCH-049):** the model sets neither field, and no metric reads them.

## Open dependencies

- **OD-ARCH-1 (developer): closed by the developer strategy**, as mapped in its closure table:
  - implement against approved specs and accepted ADRs, and never edit `architecture/**` (S-ARCH-021): S-DEV-005;
  - a design problem found while building reaches the operator as a question, which they can turn into `arch:design` (S-ARCH-015): S-DEV-008;
  - developer triggers wait while the ARCH trace matrix shows design `pending` (S-ARCH-030): S-DEV-007;
  - product PRs declare the versions they implement in `implements` (S-ARCH-021): S-DEV-009;
  - the code checklist carries an item for `check: review` constraints, citing their IDs (S-ARCH-026): S-DEV-009, and CC-2 in S-DEV-031;
  - a trigger for drift work tickets (S-ARCH-028): S-DEV-006, S-DEV-017;
  - an implemented-interface source where the stack allows one (S-ARCH-026): S-DEV-012;
  - the S-ARCH-025 items (with OD-TESTAB-3): S-DEV-013.
- **OD-ARCH-2 (test engineer): closed by the test engineer strategy**, as mapped in its closure table:
  - tests cite IF operation names in a form the ARCH trace check reads (S-ARCH-029): S-QA-007;
  - contract tests run only against implemented elements (S-ARCH-021). Elements pending implementation may feed mocks. Both come from approved specs and are updated on the spec-change event (S-ARCH-054): S-QA-023;
  - tests of a deprecated version are kept until it is replaced or retired (S-ARCH-023, -062): S-QA-023, S-QA-040;
  - `as-built` versions get characterization handling (S-ARCH-008, OD-TESTAB-5): S-QA-006, S-QA-023;
  - QAS with `verification: test` get quality tests, where the measure can be decided in a functional environment: S-QA-023. Load, soak and capacity QAS are `monitor` with owner DEVOPS (S-ARCH-009, AR-8; `docs/decisions.md`, 2026-11-20);
  - contract verification results feed S-ARCH-026 where no generated spec exists: S-QA-023.
- **OD-ARCH-3 (DevOps): closed by the DevOps strategy**, as mapped in its closure table:
  - tracker webhook routing with the S-ARCH-034 event classes and the operator actor check: S-DEVOPS-017;
  - read-only tracker access for product CI, for the owner-field and sign-off checks, the `arch:design` label events and the S-ARCH-039 duplicate step: S-DEVOPS-021;
  - the ARCH checks as required checks under OD-SEC-2: S-DEVOPS-020. The nightly jobs and the S-ARCH-054 dispatch: S-DEVOPS-017, S-DEVOPS-031;
  - environments built from component `deployment` fields that expose the S-ARCH-025 seams (with OD-TESTAB-4): S-DEVOPS-026, S-DEVOPS-041;
  - monitors for QAS with `verification: monitor`: S-DEVOPS-040;
  - the `read` variant for ARCH agents: S-DEVOPS-024.
- **OD-ARCH-4 (general strategy): closed by S-GEN-031.** S-GEN-031 now defines linked and unlinked `check_outcome` records. ARCH drift and trace findings are unlinked (S-ARCH-027, -052).
- **OD-ARCH-5 (DevOps): closed by S-DEVOPS-017, -021 and -065** (`docs/decisions.md`, 2026-12-12; roles/devops rounds 32–33), as mapped in its closure table. A stage-1 design run's completion is the merge of the operator's acceptance PR carrying its `plan_ref` (S-ARCH-041, -057):
  - **Operator acceptance PRs:** the block of a merged PR by an operator counts for advance, the seam-check start, the extract and plan done: S-DEVOPS-065, with the reads in -021;
  - **Seam dispatch:** the `seam` dispatch kind, routed only to the `plan` job: S-DEVOPS-017, -065;
  - **Routing table:** the seam follow-up row (S-ARCH-057, Start rows): S-DEVOPS-017, with staff-core's verdict-line parser in -021.

  Its interims (S-ARCH-057's stage-1 plan done, S-ARCH-030's `plan_stage1_unchecked`) are removed (Assumptions item 18).
- **OD-ARCH-6 (general strategy): closed by S-GEN-082** (Continued tickets, general round 58). It defines the `continues` link once for every role, taking over ARCH's interim rules per trigger label, with re-ask entries and `moved`. S-ARCH-015 and -058 cite it.
- **OD-ARCH-7 (general strategy): closed by S-GEN-080** (Input and Validator, general round 58). Its script measures the files holding CMP, IF and QAS IDs and merged candidates' artifacts, and reads `architect.candidate_bytes`; its validator refuses a design-run step whose projected review input (S-ARCH-059) is over `reviewer/architecture.input_bytes`. The gate's coverage rule (S-ARCH-019 item 6) stays the backstop.

## Open questions

- [ ] Should the Architect's trade-off judge ever gate promotion, once it is calibrated? It would measure what matters most to the human, at the cost of a 30-item calibration set and the judge spend.
- [x] Should GEN make `agent/<agent>/*` branch prefixes the convention for every plugin that hosts several agents (S-ARCH-003)? Answered in practice: every role now uses per-agent prefixes (S-ARCH-003, S-BA-037, S-DEVOPS-003, S-QA-014).
- [ ] When would a separate conformance agent be worth its cost? This is revisited after the developer's code-checklist results.
- [x] On `arch:design`, does the Architect start first (S-ARCH-057)? Answered: (a), as a candidates-only run ahead of the planner; design runs wait for approval; a ready-gate merge no longer starts it (`docs/decisions.md`, 2026-12-11).
- [x] Answers given on an earlier ticket of the same need, after work moves (S-ARCH-020, -058)? Answered: (b), one GEN-defined `continues` link, no carried answers, unapplied questions asked again with the old answer as the recommended option (`docs/decisions.md`, 2026-12-12; S-GEN-082).
- [x] How does a stage-1 seam-checked plan reach its seam check and done (S-ARCH-057)? Answered: DEVOPS reads operator acceptance-PR blocks and adds a seam dispatch; status keeps waiting (`docs/decisions.md`, 2026-12-12; OD-ARCH-5, closed by S-DEVOPS-017, -021, -065).
- [x] Does design status wait for the plan's seam check (S-ARCH-015)? Answered: (a), yes (`docs/decisions.md`, 2026-12-11).
- [x] The Architect state cap (S-ARCH-058, -059)? Answered: (a), 24,000 bytes as a starting value (`docs/decisions.md`, 2026-12-11).
