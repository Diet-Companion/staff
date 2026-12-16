# Business Analyst Strategy (BA)

Updated Dec 16, 2026

## Purpose and scope

This doc covers how requirements are built and kept correct when one human works with agent staff. The project starts from building requirements (`docs/decisions.md`, 2026-11-20), so ARCH, DEV and QA agents consume its output. It is product-agnostic and stack-agnostic.

It honours the common set in S-GEN-064, plus S-GEN-015, -018 and -019.

The part from "On-demand reference" on is not always loaded (S-BA-052): S-BA-003, -017, -019 to -021, -025, -026, -028 to -033, -036, -038 to -041, -043 to -069 and the OD closure table. S-BA-028 binds the harness, not the model. Retrieve by trigger: any Analyst run → S-BA-060, -062, -064; kickoff or `INT-n` merge → S-BA-055 to -057; rule PR or demotion → S-BA-044; opening any BA PR → S-BA-049, -061; ready-gate PR → S-BA-017, -059; trace flag → S-BA-020, -021, -053; ready-gate merge → S-BA-050; test-condition PR or defect trigger → S-BA-048; stale flag → S-BA-025; domain note → S-BA-026.

Markers: *(starting value)* means accepted in `docs/decisions.md` (2026-11-20); *(proposed)* means awaiting confirmation, and none is open. Named formats and tools are examples.

## Ownership and agents

- **S-BA-001** Ownership split:
  - **The human owns** business intent, scope, priorities, business rules and their changes, answers to questions, confirmation of assumptions, the ready gate (S-BA-018) and final acceptance.
  - **Agents** elicit, draft, structure, check, link and maintain.

  An agent never sets a human-owned field on its own authority (S-BA-015). *Depends on:* S-GEN-001, S-BA-015.
- **S-BA-002** Working agents in staff-product (S-GEN-014):
  - **Analyst:** turns intake into requirements and acceptance criteria (ACs), runs elicitation, refines drafts on feedback, proposes `changes` declarations, commits accepted test conditions (S-BA-050), and repairs links when an ID is retired.
  - **Knowledge drafting:** drafts and maintains the product core and the rules registry. It is label-based (S-GEN-068).
  - **`analyst-interview`:** conducts the live kickoff interview (S-BA-055). A separate eval unit (S-GEN-030) with its own skill, no tools and a minimal eval row (S-BA-040); part of the Analyst's elicitation, not a separate role.

  Asynchronous elicitation stays inside the Analyst. The BA checks are deterministic scripts, not agents (S-BA-051). This doc owns the reviewer/requirements and reviewer/ticket checklists; the latter is S-BA-065 to -067. Their eval rows and caps stay in S-GEN-045 and S-GEN-057. *Depends on:* S-GEN-014, S-GEN-015, S-GEN-064, S-GEN-068, S-BA-050, S-BA-051, S-BA-065.

## Requirements artifact model

- **S-BA-004** The product repo is the single source of truth for requirements. A tracker ticket is intake and work tracking only. It links to REQ IDs, and its text stays untrusted (S-SEC-001) until its content is merged into a requirement file. *Depends on:* S-GEN-010, S-SEC-001, S-TESTAB-006.
- **S-BA-005** Types and IDs:

  | Artifact | ID | Notes |
  | --- | --- | --- |
  | Requirement, type `epic` | REQ-n | Business goal and scope. Groups stories |
  | Requirement, type `story` | REQ-n | One user-visible behaviour change. Belongs to one epic |
  | Requirement, type `quality` | REQ-n | A non-functional requirement (performance, security, accessibility, availability, data) with a measurable target |
  | Acceptance criterion | REQ-n/AC-m | Scoped to its requirement |
  | Rule | R-n | An atomic business rule in the registry (S-GEN-018) |
  | Test condition | REQ-n/AC-m/TC-k | Drafted by reviewer/requirements. Committed by the Analyst once the human accepts it (S-BA-050) |
  | Interview transcript | INT-n, with turns `INT-n#T<k>` | A source, committed by the human (S-BA-056) |

  Numbers are zero-padded to at least three digits, allocated in sequence per product and never reused. The ID check fails a PR that adds an ID already present on `main` or in another open PR. The later PR renumbers. *Depends on:* S-BA-050.
- **S-BA-006** Required requirement fields. The format is open; the requirement needs schema-validated structured fields (for example Markdown with YAML front matter). The schema is versioned in staff-product (S-GEN-022).
  - `id`, `type`, `title`, `status`, `area` (from `.staff/areas.yml`, S-GEN-060), and `parent` (for stories, the epic ID);
  - `intent`: actor, need, business value;
  - `scope`: what is in and what is out;
  - `acceptance_criteria` (S-BA-007). Epics may have none;
  - `rules`: the R-IDs the requirement relies on;
  - `changes`: the rule-change declarations (the legacy "Changes: R-042"). Each entry is `{rule: R-n | new, kind: add | modify | retire, proposed_statement, accepted_by}`. `accepted_by` holds the ref of the human's accepting comment, or is empty;
  - `review_dispositions`: one entry per reviewer "contradicts" finding, `{finding_id, disposition: declared | accepted | rejected, ref}`. `declared` points to a `changes` entry. `accepted` and `rejected` cite a human comment. Finding IDs are deterministic (S-BA-032), so dispositions carry across re-reviews;
  - `review_waiver`: empty, or `{ref, revision}`. `ref` cites the human comment that waives the reviewer, and `revision` names the `revision` entry of the ready gate the waiver covers (S-BA-017);
  - `terms`: new glossary terms the requirement introduces, for use in `key` fields (S-BA-007);
  - `quality`: linked quality REQ IDs, or `none` with a reason;
  - `permissions`: the product user roles affected, with what each may and may not do;
  - `sources`: a ref for every statement (S-BA-012);
  - `assumptions` and `questions`, each with a `key` (S-BA-007), a status and a `blocking` flag;
  - `priority` (human-owned);
  - `tracker`: linked ticket refs;
  - `revision`: one entry per change, with date, what changed, reason and source ref. A change made because of a human-confirmed requirement defect (S-BA-048) adds `defect: {item ref, kind}`, with the item ref S-BA-048 gives. The repair PR carries it, shown in its decision summary.

  The prose sits in named sections of at most 2,000 characters each (S-SEC-002). A requirement that needs more is split. *Depends on:* S-GEN-022, S-GEN-060, S-SEC-002.
- **S-BA-007** Acceptance criteria. Each AC is atomic and has:
  - `key`: `{entity, aspect, target_id, rule}` (S-BA-064): `entity` from the glossary or `terms`; `aspect` from the fixed staff list; `target_id` (S-TESTAB-005) and `rule`, the R-ID enforced, where there is one. Scenario detail stays in `given`, `when` and `then`. ACs already on `main` keep `{entity, target_id, attribute}`;
  - `given`: preconditions, including data and the user role;
  - `when`: one trigger;
  - `then`: observable outcomes with expected values;
  - `cites`: the R-IDs or source refs its expected values come from;
  - `kind`: positive, negative or boundary.

  Every rule condition the requirement relies on gets at least one negative or boundary AC. Gherkin is one rendering; the structured fields are the contract. *Depends on:* S-TESTAB-005, S-TESTAB-006, S-BA-064.
- **S-BA-008** Rule fields:
  - `id` and a one-sentence `statement`;
  - structured `entity`, `condition`, `behavior` and expected values;
  - `type`: validation, calculation, permission, state transition or invariant;
  - `status` (S-GEN-019);
  - `sources`: the introducing REQ, ticket or domain clause;
  - `code_refs` and `verifying_checks` (the IDs, in test ID v1 (S-DEV-045), of the tests that cite the rule);
  - when retired: `replaced_by` and `retired_reason` (wrong, behaviour changed, duplicate).

  There is one rule per file, so each diff covers one rule. *Depends on:* S-GEN-018, S-GEN-019, S-DEV-045.
- **S-BA-009** Requirement lifecycle:

  | Transition | How | Who decides |
  | --- | --- | --- |
  | draft → ready | A ready-gate PR is merged (S-BA-018) | Human |
  | ready → changed | A merged PR edits a ready requirement's ACs, `rules` or `changes` without passing the ready gate. The PR sets `changed` and lists the affected ACs in `revision` | Human (merge) |
  | changed → ready | A ready-gate PR | Human |
  | ready → ready, re-gated (`docs/decisions.md`, 2026-12-11) | A ready-gate PR edits a ready requirement and keeps `ready`, listing the affected ACs in `revision` | Human |
  | any → retired | A PR sets `retired`, with reason and `replaced_by`. Its ACs and test conditions retire with it | Human |

  The lifecycle check fails a PR that edits a ready requirement without one of these transitions. The one exception is a link repair (S-BA-053), which keeps the status. A fix to a ready requirement is one re-gating PR; the two-merge path through `changed` stays for an edit the human wants marked not ready before it is gated. A retired requirement is never deleted. Test-condition files have no lifecycle of their own (S-BA-050). *Depends on:* S-BA-018, S-BA-050, S-BA-053.
- **S-BA-010** A change in meaning gets a new ID:
  - A change to an AC's `key`, `given`, `when`, `then` or `cites` retires that AC and adds a new AC ID. Its test conditions retire with it.
  - A rule whose statement or structured fields change is retired, with `replaced_by` set to a new R-ID.
  - Edits to prose sections keep the ID.
  - A link repair (S-BA-053) keeps the ID, because it doesn't change meaning.

  So every downstream artifact that cites an old meaning points at a retired ID, and the nightly trace check finds it (S-BA-021). *Depends on:* S-BA-021, S-BA-053.
- **S-BA-011** Product-contract paths (closes the artifact-path part of OD-GEN-2):
  - `requirements/<area>/REQ-n.md`, one file per requirement, and `requirements/<area>/REQ-n.tc.<ext>` for its test conditions (S-BA-050);
  - `requirements/<area>/sources/INT-n.md` for interview transcripts (S-BA-056);
  - `knowledge/product-core.md` and `knowledge/rules/<area>/R-n.md`, inside the S-GEN-017 layout.

  The requirement, rule and test-condition schemas ship in staff-product under `schemas/`, and the BA check scripts under `checks/`. Both are outside the improver allowlist (S-GEN-027). The trace matrix is generated by CI and not committed, for the reasons in S-GEN-012. *Depends on:* S-GEN-012, S-GEN-017, S-GEN-027, OD-GEN-2, S-BA-050.
- **S-BA-012** No invented facts. In every agent draft, each intent, scope item, AC and rule statement either cites a source ref (intake ticket, human answer, interview turn `INT-n#T<k>`, R-ID, doc) or is recorded as an `assumption` with status `open`. The source-ref check fails an agent commit that contains an uncited statement. Only a human answer turns an assumption into a fact (S-BA-015). *Depends on:* S-BA-015, S-BA-051.

## Elicitation

- **S-BA-013** Intake. Elicitation uses both channels (`docs/decisions.md`, 2026-11-20). A live interview kicks off each new area (S-BA-055 to -057). Asynchronous batches on the ticket handle follow-ups and changes (S-BA-014 to -016).
  - The human opens a tracker ticket with notes, docs and links, and applies `ba:intake`.
  - An intake is a kickoff only when its area has no ready requirement, no merged `INT-n` and no other open kickoff intake. On a kickoff, the Analyst posts an interview guide (S-BA-055) instead of a question batch.
  - Answers and follow-up notes arrive as comments on the same ticket.
  - The human may also write requirements directly in the repo. That content is human-authored, and the checks in S-BA-051 apply to it.

  *Depends on:* S-BA-051, S-BA-055.
- **S-BA-014** Question batches. The Analyst posts at most one question batch per intake per run, as a comment on the intake ticket. The digest lists a pointer to it (S-GEN-061, S-GEN-063).
  - **Size:** at most 7 questions *(starting value)*, a size limit (S-BA-061). Questions that block the ready gate come first, then the rest, ordered by how many ACs each affects.
  - **Form:** each question names the REQ or AC it blocks and carries its `key`. It gives 2–4 concrete options and a recommended default, and is closed-form where possible.
  - **Common block, for every role** (`docs/decisions.md`, 2026-12-05): the write stage, not the model, posts each question as `{id, kind, options[] {label, text, code?}, recommended, reasked_from?}`. `id` is the next `Q-n` after the highest in earlier blocks on that ticket or PR. Labels run `a` to `d`, and `a` is always the recommended option. Only `kind` and the optional option `code` come from the posting role's list; a BA `kind` is the S-BA-006 field the answer settles. `reasked_from` is the old (ticket, `Q-n`) of a question asked again (S-GEN-082). **Answer:** a line holding only `<id> <label>` or `<id>: <label>`, in an operator comment after the question; the earliest such line counts (S-BA-058).
  - **Overflow:** questions beyond the limit wait for the next batch, and their assumptions are recorded as `open`.

  *Depends on:* S-GEN-061, S-GEN-063, S-GEN-071, S-GEN-082, S-BA-058.
- **S-BA-015** Answers and human-owned fields. Only two things count as answers: comments from accounts in `governance/operators.yml` (read from the pinned staff-core, S-GEN-071), and human turns in a merged interview transcript (S-BA-056). Comments from any other account are input data. Interviewer turns are untrusted data for every agent; only human turns are sources (S-BA-056).

  The human-owned fields are:
  - `priority`;
  - an assumption's status (`confirmed`, `rejected`) and a question's status (`answered`);
  - `changes[].accepted_by`;
  - `accepted` and `rejected` entries in `review_dispositions`;
  - `review_waiver`.

  The Analyst records each answer in `sources` with its comment ref, and only then sets the field. The owner-field check fails an agent commit that changes a human-owned field without citing an operator comment or a human turn. It confirms a comment's author through the tracker (S-DEVOPS-021), and a turn's speaker from the merged transcript. *Depends on:* S-GEN-071, S-SEC-001, S-BA-056, S-DEVOPS-021.
- **S-BA-016** Convergence. If blocking questions are still open after 3 batches on one intake *(starting value)*, the Analyst stops asking and posts an escalation, which the digest lists. The human answers the questions, or holds a conversation and records the outcome on the ticket. Silence never decides a business question. *Depends on:* S-GEN-063.

## Ready gate

- **S-BA-018** The human decides the ready gate. Any PR that sets a requirement to `ready`, or re-gates a ready one (S-BA-009), is a ready-gate PR, and its requirements are reviewed whole (S-BA-059). It opens with a decision summary:
  - new and changed ACs, and the `changes` declarations;
  - open non-blocking assumptions;
  - the reviewer's verdict, the commit SHA it reviewed, the live ACs it read against all live ACs, and any unresolved findings;
  - the semantic items of S-BA-017.

  Its ready-gate check must pass. If the ACs changed after the reviewed commit, the check fails and asks for a re-review. The human's merge is the decision (S-GEN-003). Agents only propose readiness, and the reviewer's verdict is advice. *Depends on:* S-GEN-003, S-GEN-015, S-BA-009, S-BA-017, S-BA-059.

## Knowledge

S-GEN-018 sets the knowledge layers, their homes and owners. S-GEN-019 sets review and the base staleness rule. BA adds:

- **S-BA-022** Only merged active rules and the merged product core are truth for agents. Rules in open PRs, `changes` proposals, discovered notes and drafts are candidate data. Agents cite them as candidates and never use them as an oracle. *Depends on:* S-GEN-019, S-SEC-001.
- **S-BA-023** The registry describes the product as built. Knowledge drafting acts on the S-DEV-044 event, whatever its source:
  - **`direction: implemented`:** it drafts the rule additions and changes the REQ or `changes` entry declares, and the human merges them. Until then, checks and reviews use the requirement's ACs as their source (S-TESTAB-006).
  - **`direction: withdrawn`:** it flags the affected rules and open rule PRs in its output, which the digest lists. Nothing is auto-retired; the human decides.
  - **Sources:** rule changes come only from `changes[]` entries, and product-core patches only from REQ events. An event whose rule change is already active, or already in an open rule PR, is a no-op.

  Rules are never deleted, only retired (S-BA-010). *Depends on:* S-GEN-019, S-TESTAB-006, S-DEV-044.
- **S-BA-024** Product core. Knowledge drafting proposes a patch when a requirement that changes the glossary, roles and permissions, core journeys or invariants is implemented, or when the trace check flags an entry. Every entry cites its source IDs. The size limit holds (S-GEN-018, S-GEN-048). *Depends on:* S-GEN-018, S-GEN-048.
- **S-BA-027** Self-discovered knowledge. A candidate rule in `knowledge/discovered/` becomes a rule only through a knowledge-drafting PR that cites the note and its evidence. reviewer/requirements never treats discovered notes as rules. *Depends on:* S-GEN-018, S-GEN-025.

## Triggers, scope and schemas

- **S-BA-034** Triggers (closes OD-GEN-1 for BA). Only these classes of event start a BA agent. Everything else is dropped.
  - **Human events:** tracker labels and comments, PR reviews and comments, merges, dispatches and verdicts whose actor is in `governance/operators.yml` (S-DEVOPS-017).
  - **Staff-app PR events:** a PR from the staff-product identity that becomes ready, or whose review is re-requested. These may trigger only reviewer/requirements.
  - **Staff-app piece comments:** the router's `plan` job reads only their question block, as a planned batch's completion, and derives the starts after it (S-BA-062, S-DEVOPS-017, -065).
  - **Check and schedule events:** the BA checks and nightly jobs, running from human-authored workflows (S-BA-051); S-DEV-044 events from its post-merge, operator-comment and nightly runs; and the post-merge `next` events BA's code lists, one per ticket a merged Analyst PR's requirements name, except a ready-gate PR (S-DEVOPS-031).

  | Agent | Starts when |
  | --- | --- |
  | Analyst | `ba:intake` or `ba:interview` is applied; on a kickoff it posts the interview guide (S-BA-013, -055). Planned steps and seam follow-ups start as S-BA-062 sets. An interview transcript `INT-n` merges (S-BA-057). An answer line completes the blocking questions of any of its batches, or the human applies `ba:answered`. One of the ticket's Analyst PRs merges; a ready-gate PR's merge starts test-condition drafting instead (S-BA-050). The human submits a review on an Analyst PR. An operator comment confirms a requirement-defect item (S-BA-048): a line `verdict D-n: confirmed` that resolves to one (S-GEN-071), or a human defect line. The nightly trace check flags one of its artifacts |
  | Knowledge drafting | The human dispatches an area bootstrap. An S-DEV-044 event for a REQ or `changes` entry with rule or product-core impact, `implemented` or `withdrawn` (S-BA-023, -024). A rule is flagged stale (S-BA-025). A discovered note with a candidate rule merges (S-BA-027). The nightly trace check flags a rule or the product core |
  | reviewer/requirements | A PR touching `requirements/**` becomes ready for review, or its review is re-requested. The human applies `ba:review` to a ticket |
  | `analyst-interview` | Only the human launches it, interactively (S-BA-055) |

  A new push to a PR doesn't re-run the reviewer unless its review is re-requested. *Depends on:* S-GEN-005, S-GEN-071, OD-GEN-1, S-DEVOPS-017, S-BA-023, S-BA-024, S-BA-025, S-BA-027, S-BA-048, S-BA-050, S-BA-051, S-BA-055, S-BA-057, S-BA-062, S-DEV-044, S-DEVOPS-031, S-DEVOPS-065.
- **S-BA-035** Path scope (closes the agent-scope part of OD-GEN-2 for BA). The scope lint (G2) enforces this split inside the staff-product scope that S-GEN-025 sets:

  | Agent | Writes | Never writes |
  | --- | --- | --- |
  | Analyst | `requirements/**`, including test-condition files | `requirements/*/sources/**` (human only, S-BA-056), `knowledge/**`, any other path |
  | `analyst-interview` | No paths, and no tokens (S-BA-055) | Any path |
  | Knowledge drafting | `knowledge/product-core.md`, `knowledge/rules/**` | `requirements/**`, `knowledge/discovered/**` (it only reads them), any other path |
  | reviewer/requirements | No paths: comments and the labels in S-BA-037 | Any path |

  The G2 scope lint also fails a BA agent commit that has no `Staff-Run-Id` trailer (S-GEN-029). *Depends on:* S-GEN-020, S-GEN-025, S-GEN-029, OD-GEN-2, S-BA-055, S-BA-056.
- **S-BA-037** Read-stage schemas and write actions (closes OD-GEN-6 and OD-SEC-1 for BA). Free-text fields follow S-SEC-002.

  | Agent | Read-stage output | Allowed write actions |
  | --- | --- | --- |
  | Analyst | `requirements[]` (S-BA-006 schema, ACs with `key`; per PR within S-BA-049 and -061); `decision_summary` (required; the write stage renders it first in the PR body); `test_conditions[]` (S-BA-050); `questions[]` {key, kind, blocks, text, options[2–4], recommended, priority, reask_of?} (the write stage adds `id`, S-BA-014); `assumptions[]` {id, key, text, blocking}; `answers_applied[]` {question, req, field, comment ref} (S-BA-060); `source_refs[]`; `remaining[]` (S-BA-060) | Stage 1: comments as in S-BA-042, and its state comment (S-BA-060). Stage 2 adds: an `agent/analyst/*` branch and PR in `requirements/**`, comments on its own PRs, the labels `agent` and `ba:questions` |
  | Knowledge drafting | `rules[]` (S-BA-008 schema; ≤3 per PR, S-BA-044); `retirements[]` {R-ID, replaced_by, retired_reason}; `product_core_patch`; `source_refs[]` | Stage 1: draft tickets and comments as in S-BA-042. Stage 2 adds: an `agent/knowledge-drafting/*` branch and PR in its S-BA-035 paths, the label `agent` |
  | reviewer/requirements | `target`; `reviewed_sha`; `verdict`; `findings[]` {checklist_id, severity, location, text, rewording, cited_ids, classification} (the write stage derives `finding_id`, S-BA-032); `read[]` {id, rev} (S-BA-059); `questions[]`; `proposed_changes[]`; `test_conditions[]` | One comment per run on the PR or ticket; the labels `ba:not-ready` and `ba:questions` |

  No BA agent gives verdicts (G12). The branch prefixes are reserved by the S-DEVOPS-019 push rulesets. Read stages run in the `read` launcher variant (S-DEVOPS-024). *Depends on:* S-SEC-002, S-SEC-003, S-GEN-020, S-BA-042, S-BA-044, S-BA-049, S-BA-050, S-BA-059 to S-BA-061, S-DEVOPS-019, S-DEVOPS-024.

## Stage-1 output

- **S-BA-042** Stage-1 output. At stage 1 (comment and draft only, S-GEN-052), the agent posts one comment per drafted requirement or rule, each with a rendered draft and a patch artifact (a CI artifact, S-DATA-003). Its block lists the draft as one item `P-n` (S-BA-058), so the human gives one verdict per draft, by a verdict line, or a label on its run as below (S-GEN-071).
  - **Analyst:** comments on the intake ticket.
  - **Knowledge drafting:** comments on the merged product PR that triggered it. For other triggers, it comments on a draft tracker ticket. It opens at most one such ticket per area per day (one per nightly run, or one per bootstrap), and collects every draft for that area in it.
  - **Verdicts:** `confirmed` means the human would accept the draft without changing the structured fields of its ACs or rule. A `verdict:*` label judges a whole run's output; on an agent PR it judges that PR's own run, so never a knowledge-drafting draft posted there (S-GEN-071). Each draft is one output in output precision: its own line counts, else a label that judged its run. Precision and the `duplicate` and `unclear` shares follow S-GEN-032.

  The human may apply the accepted parts with their own commit, which makes them human-authored. *Depends on:* S-GEN-026, S-GEN-032, S-GEN-052, S-GEN-071, S-DATA-003, S-BA-058.

## On-demand reference

### Data boundary and test conditions

- **S-BA-028** Production-derived sources (closes the BA part of OD-DATA-2):
  - **What counts:** text written by or about real users, or exported from a production system. That includes support tickets, user feedback, analytics and production logs.
  - **Where it comes from:** BA agents read production-derived content only from redacted exports (S-DEVOPS-029), never through a live connector to a production system.
  - **Read-time redaction:** every tracker and connector fetch in a BA read stage passes through the harness redaction step (G11) before the content reaches the model. The step fails closed, as in S-SEC-004. This is stricter than S-SEC-004, which covers storage and posting: content pasted into an intake would otherwise reach the model unredacted.

  *Depends on:* S-SEC-004, S-DATA-004, S-GEN-020, S-DEVOPS-029.
- **S-BA-050** Test conditions get a home in the repo:
  - **Path:** `requirements/<area>/REQ-n.tc.<ext>`, in the schema of S-BA-048. The Analyst writes it.
  - **How they arrive:** when a ready-gate PR merges, the Analyst opens a test-condition PR. It uses the reviewer's draft test conditions as candidate input (S-BA-022) and gives one or more conditions per ready AC. The human's merge accepts them.
  - **Not gating:** test conditions are not a ready-gate criterion. A ready AC with no test condition 14 days after it became ready *(starting value)* is a nightly trace finding (S-BA-021).
  - **Status:** editing a test-condition file doesn't change the requirement's status. A test condition retires with its AC (S-BA-010).
  - **Ownership:** QA confirmed the schema and left authorship with the Analyst (S-QA-010).

  *Depends on:* S-BA-010, S-BA-021, S-BA-022, S-BA-048, S-QA-010.

### Identities, readiness, batching and packaging

- **S-BA-003** The Analyst and knowledge drafting run as the staff-product working-agent identity, and reviewer/requirements runs as the staff-review identity (S-GEN-026), as reviewer/ticket does (S-BA-065). These read untrusted content and hold write tools, so they use the two-stage split (S-SEC-002) with the schemas in S-BA-037. `analyst-interview` holds no identity token and no write tools (S-GEN-004), so S-SEC-002 doesn't apply to it (S-BA-055). *Depends on:* S-GEN-004, S-GEN-026, S-SEC-002, S-BA-055.
- **S-BA-019** Downstream roles start work only on the ACs of `ready` requirements. On a `changed` requirement, the ACs listed as affected are not ready until the requirement passes the gate again. Its unaffected ACs stay valid. The other roles' triggers enforce this (S-ARCH-015, S-DEV-007, S-QA-010). *Depends on:* S-BA-009, S-ARCH-015, S-DEV-007, S-QA-010.
- **S-BA-044** Knowledge-drafting batch gating *(starting value, `docs/decisions.md`, 2026-11-20)*. Every rule is reviewed in every mode.
  - **Stage 1, one draft per rule,** is the legacy one-rule-per-PR mode. GEN allows no PRs before the promotion threshold (S-GEN-051).
  - **At stage 2,** rule PRs carry up to 3 rules each *(starting value, `docs/decisions.md`, 2026-12-12, "PR size": one rule file is one doc; it replaces the 10 of 2026-11-20)*. The human raises it from coverage and review evidence (S-GEN-079).
  - **Fallback:** a live rule precision (S-BA-047) below 80% is a role demotion trigger. The ops stage job sets knowledge drafting's demotion ceiling to 1 (S-GEN-050), which returns it to one draft per rule. To restore batches, the human clears the ceiling.

  *Depends on:* S-GEN-050, S-GEN-051, S-GEN-078, S-GEN-079, S-BA-043, S-BA-047.
- **S-BA-049** The BA flow fits S-GEN-061 and the rollout gate in S-GEN-073:
  - Each Analyst PR covers one intake slice, with at most 3 requirements *(starting value, `docs/decisions.md`, 2026-12-12, "PR size": about 3 docs per doc PR; it replaces the 5 of 2026-11-20)*. A PR whose requirements S-BA-059 reviews whole holds at most what one review reads in full (S-BA-061). A test-condition PR covers one ready-gate PR. Link repairs arrive per area per nightly run, split by that limit (S-BA-053).
  - Question batches, reviewer comments, coverage gaps and stale-rule lists reach the human through the digest, as one item per intake or per check.
  - Knowledge PRs batch as in S-BA-044, and they count toward the working-agent cap.
  - Every BA PR opens with the decisions the human has to make. Prose follows.
  - Bootstrap labelling (50 + 30 rules) is scheduled as batches and counted in the review-minutes metric.

  *Depends on:* S-GEN-061, S-GEN-071, S-GEN-073, S-GEN-078, S-BA-044, S-BA-059, S-BA-061.
- **S-BA-052** Context budget: the S-GEN-009 packaging rule applies. Everything before `## On-demand reference` is always loaded; the rest, closing sections included, is on demand. Three packs are measured separately against 15k:
  - **reviewer/requirements:** adds S-BA-029 to -032 and -059 from the reference.
  - **reviewer/ticket:** adds only S-BA-065 to -067. The common output form of S-BA-032 reaches it through its output schema.
  - **`analyst-interview`:** a narrower local rule on S-GEN-009 and S-GEN-004, injected by the launch wrapper in the session bundle. Its static part is shared/ plus S-BA-007, -055, -056 and -064 (the readback key's list), which the release gate measures. The S-BA-055 inputs are checked against the remaining budget at launch. The interviewer does no Analyst work, so the rest is left out.

  The packaging or release-gate check (S-GEN-021) re-measures every pack (always-loaded, both reviewers' and the interviewer's static part) whenever shared/ or this doc changes. It fails closed when any pack is over. The fix is to move more sections into the reference (S-GEN-048). *Depends on:* S-GEN-004, S-GEN-009, S-GEN-021, S-GEN-048, S-BA-055.

### Live interview

- **S-BA-055** Live interview: when and how it runs.
  - **When:** one session per new area, at kickoff (S-BA-013). A further session runs only when the human applies `ba:interview` to an intake. Agents never apply that label or start a session (`docs/decisions.md`, 2026-11-20). Everything else goes through asynchronous batches.
  - **Guide:** the Analyst prepares it in a normal run. It lists at most 10 topics *(starting value)*, each with a topic ID, blocking ones first. Topics are drawn from the intake, the product core and the RC-1 to RC-9 categories: actors, goals, journeys, rules, permissions, quality targets, out of scope.
  - **Run mode:** interactive mode as S-GEN-004 defines it, with its launch wrapper, sandbox and post-session hand-off (S-DEVOPS-025, in the `interactive` variant of S-DEVOPS-024). BA adds:
    - the wrapper's session bundle carries the interviewer pack (S-BA-052) with the guide, the product core and the intake, all redacted per S-BA-028;
    - **Checks:** the wrapper checks that the bundle's injected inputs fit the budget left after the pack's static part. If they don't, it fails closed (S-GEN-009);
    - the opening record reserves the $5 cap;
    - the sandbox's only output is the transcript, and the hand-off also delivers the redacted transcript to the human for commit (S-BA-056).
  - **Interviewer turns:** each turn is structured as `{topic_id, kind: question | readback, point}`. A readback carries exactly one point, `{text, key, value, from_turns[]}`: `key` and `value` hold the fact in structured form (S-BA-007), and `from_turns` lists the human turns it summarises. Questions never propose candidate values or defaults. Only a readback restates a value, and it takes that value from its `from_turns`.
  - **Limits:** timebox 60 min; caps $5 and 75 min per session (S-BA-038). All *(starting value)*.
  - **Eval and stage:** a minimal eval row (S-BA-040, `docs/decisions.md`, 2026-11-20) gives its skill PRs and releases the regression check that S-GEN-021 and S-GEN-046 need. It holds no write action, so it stays at stage 1.

  *Depends on:* S-GEN-004, S-GEN-009, S-GEN-021, S-GEN-026, S-GEN-030, S-GEN-046, S-GEN-058, S-GEN-066, S-GEN-071, S-SEC-008, S-DATA-002, S-BA-028, S-BA-040, S-BA-052, S-DEVOPS-024, S-DEVOPS-025.
- **S-BA-056** Transcript capture and storage:
  - **Speakers:** the session harness, not the model, records each turn with an ID, a speaker (`human` or `interviewer`) and a timestamp. Human turns come only from the human's input channel.
  - **Turn schema:** the harness withholds an interviewer turn that fails the S-BA-055 schema from the human, records a text-free marker `{turn_id, refused: ba.turn_schema}` in its place, adds the code to `refusal_codes` and asks the model again. The session keeps its status (S-GEN-029). Re-asks are bounded only by the timebox and caps (S-BA-055), and the human may end the session.
  - **Redaction:** each human turn passes the harness redaction step (G11) before it reaches the model. A turn that fails redaction isn't sent, and the human is asked to rephrase. At the end, the whole transcript is redacted again (S-SEC-004). The harness records the completion data (status, cost, tokens, `refusal_codes` and, where the harness records it, the S-DEVOPS-024 session end time), which the hand-off uses to complete the session's single `agent_run` record (G5, S-BA-055). Its `ended_at` (S-GEN-029) comes only from that session end time, recorded by the controller or the harness, never from the hand-off job's clock (S-DEVOPS-060).
  - **Storage:** the redacted transcript becomes source `INT-n`, at `requirements/<area>/sources/INT-n.md`. The human commits it, which checks it once more for missed redaction. Agents never write or edit `requirements/*/sources/**` (S-BA-035, S-BA-046).
  - **Trust, a stricter local rule on S-SEC-001:** after merge, only human turns are trusted. Interviewer turns stay untrusted data for every agent, because they were generated from untrusted inputs.
  - **Answers:** only human turns count. An interviewer turn is never a source.
  - **Readbacks:** a readback counts only for its single point, and only when the next human turn confirms it. It is cited as the pair `INT-n#T<k>/T<k+1>`. Any other human statement is cited as `INT-n#T<k>`.

  *Depends on:* S-GEN-012, S-GEN-020, S-GEN-025, S-GEN-029, S-SEC-001, S-SEC-004, S-BA-035, S-BA-046, S-BA-055, S-DEVOPS-024, S-DEVOPS-060.
- **S-BA-057** From transcript to requirements:
  - **Trigger:** the merge of `INT-n` starts the Analyst, as a human event (S-BA-034). The Analyst reads the transcript through its normal read stage (S-BA-037).
  - **Drafts:** it drafts epics, stories and ACs, each citing human turns (S-BA-012). Gaps and unconfirmed points become open assumptions and the first asynchronous question batch (S-BA-014).
  - **Facts:** nothing the interviewer suggested becomes a fact unless a human turn confirmed it.
  - **Review minutes:** the harness records a timing-only event (S-GEN-071) for each human turn, and the post-session hand-off delivers them to the recorder (S-BA-055). The recorder accepts them only from a hand-off run that an operator dispatched, for a session that is still `open` (S-GEN-071). The S-GEN-032 rule then counts the session's elapsed time, turn by turn, toward the rollout gate (S-GEN-073). Sessions are scheduled like other one-off batches.

  *Depends on:* S-GEN-032, S-GEN-071, S-GEN-073, S-BA-012, S-BA-014, S-BA-034, S-BA-037, S-BA-055.

### Ready-gate check

- **S-BA-017** Ready criteria. The ready-gate check scripts only the structural items:
  1. the schema, ID, lifecycle, source-ref and owner-field checks pass;
  2. no blocking question or assumption is open;
  3. `quality` and `permissions` are filled in, or set to `none` with a reason, and `priority` is set;
  4. every R-ID in `rules` that has a `condition` is cited by at least one AC of kind negative or boundary;
  5. either a reviewer/requirements result exists for a commit whose ACs, `rules` and `changes` match the head, and every "contradicts" finding in it has a `review_dispositions` entry; or `review_waiver` cites an operator comment and names this gate's `revision` entry, so an old waiver never passes a later gate. The waiver covers the case where the reviewer is switched off or not yet built. The check reads no switch (S-BA-051). For a finding against a design (S-BA-031 step 7), `declared` doesn't apply. `accepted` means the requirement stands and the design has to change, so the operator applies `arch:design` (S-ARCH-015), on a ticket that no merged design answers yet: a new one if needed, linking the requirement. Until that design is accepted, S-DEV-007 holds the build, and the ticket review then compares the AC again (S-BA-066);
  6. coverage (S-GEN-083; `docs/decisions.md`, 2026-12-11): every live AC of each requirement the PR sets to `ready` or re-gates (S-BA-009) has a kept `read[]` entry (S-BA-059) in a reviewer result on this PR, at a commit where that AC's fields equal the head's. A live AC is one not retired at the head. A `review_waiver` that passes item 5 satisfies this item too (`docs/decisions.md`, 2026-12-11, "Ready-gate coverage vs the operator waiver").

  The check reads reviewer results only from comments by the staff-review identity, and only their machine-readable block (S-BA-032). The human judges the semantic items from the decision summary (S-BA-018): that ACs are atomic and complete, that every rule change is declared, and that the remaining findings are acceptable. *Depends on:* S-GEN-083, S-BA-006, S-BA-015, S-BA-031, S-BA-032, S-BA-051, S-BA-059, S-BA-066, S-ARCH-015, S-DEV-007.

### Trace check, link repair and staleness

- **S-BA-020** The chain is requirement → rule → AC → test condition → downstream artifacts (ADRs, code changes, tests). Every link is stored on the citing side, by ID: ACs cite R-IDs; test-condition files cite AC IDs (S-BA-050); ADRs, product PRs and tests cite REQ, AC or R-IDs (S-ARCH-006, -029; S-DEV-009; S-QA-007). Nobody maintains back-links by hand. *Depends on:* S-BA-050, S-ARCH-006, S-ARCH-029, S-DEV-009, S-QA-007.
- **S-BA-021** Trace check, a script:
  - **On every product PR (blocking):** a citation that the PR adds or edits points to a missing or retired ID.
  - **Nightly (non-blocking):**
    - citations made stale by a retirement;
    - ready ACs with no test condition after the grace period (S-BA-050);
    - active rules without verifying checks (S-BA-025);
    - product-core entries that cite a retired ID.
  - **Exempt:** historical fields (`changes[].rule` of kind `modify` or `retire`, `revision`, `replaced_by`) and retired artifacts.

  The nightly findings go through the recorder (S-GEN-026) as unlinked `check_outcome` records, keyed by `finding_key` (check name, artifact ID, finding kind). A finding already present in the check's previous successful snapshot is a repeat (S-GEN-031). The digest lists them (S-GEN-063). They trigger the repair owners: the Analyst for requirements and test conditions, knowledge drafting for rules and the product core, QA for tests (S-QA-025), and the Architect for ADRs (S-ARCH-034). The trace matrix is published as a CI artifact. *Depends on:* S-GEN-026, S-GEN-031, S-GEN-063, S-BA-025, S-BA-050, S-ARCH-034, S-DEV-009, S-DEV-044, S-QA-025.
- **S-BA-053** Link repair. A diff counts as a link repair, and keeps the AC IDs and the requirement status, only if the lifecycle and trace checks verify all of the following:
  - it changes only entries in `rules`, AC `cites` or an AC's `key.rule` (S-BA-064);
  - each change replaces a retired R-ID with that rule's `replaced_by`;
  - the retirement either was declared in this requirement's own `changes` with `accepted_by` set, or has `retired_reason: duplicate`. In both cases the meaning the requirement relies on is the replacement's meaning.

  Every other re-point follows S-BA-010. The Analyst batches link repairs per area per nightly run, in as few PRs as the S-BA-061 limit allows, because each changes `cites` and is reviewed whole (S-BA-059). *Depends on:* S-BA-006, S-BA-008, S-BA-021, S-BA-049, S-BA-059, S-BA-061, S-BA-064.
- **S-BA-025** Staleness. The stale-rule check implements S-GEN-019 as a script. A rule is flagged stale when it loses its last verifying check, or when an operator marks a failure of one of its verifying checks source-wrong (S-QA-031):
  - **Failure items:** the `qa:source-wrong` label, read through the tracker.
  - **Suspected issues on a PR** (S-QA-009, -015): a line holding only `source-wrong <SI-n>` in a PR comment, read through the code host. The check resolves it only to a staff-qa comment, as S-GEN-071 resolves verdict lines, and maps `SI-n` to its test ID through that comment's block. A line in an edited comment is dropped, as in S-QA-053, and counted per source in the outcome-check `ops_event` (S-DEVOPS-060).

  Both are read only from accounts in `governance/operators.yml` (S-GEN-071). Verifying checks are matched by test ID v1 (S-DEV-045). A test-file move is mapped through the S-DEV-028 rename mapping first, so a moved test doesn't count as lost. A stale rule triggers knowledge drafting, which proposes a correction or a retirement; the human decides. An active rule that still has no verifying check 30 days after its source entry became implemented (S-DEV-044) *(starting value)* is listed in the digest as a coverage gap, not as stale. For a rule with no S-DEV-044 source entry (bootstrap or discovered), the clock starts at the rule's merge. *Depends on:* S-GEN-019, S-GEN-063, S-GEN-071, S-DEV-028, S-DEV-044, S-DEV-045, S-QA-009, S-QA-015, S-QA-031, S-QA-053, S-DEVOPS-060.
- **S-BA-026** Domain knowledge. reviewer/requirements uses the staff-domain plugins for RC-8. BA agents never write to them; a suggested domain addition goes in the agent's output as an advisory note, which the digest lists. When a domain plugin's last-reviewed date is more than 12 months old *(starting value)*, every RC-8 finding that relies on it carries a "domain source stale" flag. *Depends on:* S-GEN-018, S-GEN-025.

### Requirements checklist (reviewer/requirements)

- **S-BA-029** The checklist. Each item has a stable ID, which the checklist diff check protects (S-BA-046):

  | ID | Item | Finds |
  | --- | --- | --- |
  | RC-1 | Ambiguity | Vague or unquantified terms ("fast", "usually"), terms missing from the glossary |
  | RC-2 | Completeness | Missing fields or ACs, missing error and empty states, missing negative or boundary ACs (S-BA-007) |
  | RC-3 | Testability | The items in S-BA-030 |
  | RC-4 | Consistency | Contradictions inside the requirement, with other ready requirements, the registry and accepted designs (S-BA-031) |
  | RC-5 | Impact | Undeclared rule changes; affected requirements, areas and existing checks |
  | RC-6 | Non-functional | Missing or unmeasurable quality targets |
  | RC-7 | Permissions | Product user roles not covered, missing deny cases |
  | RC-8 | Domain compliance | Conflicts with domain clauses (S-BA-026) |
  | RC-9 | Sources and assumptions | Uncited statements, assumptions presented as facts, real personal data in examples |

  *Depends on:* S-GEN-015, OD-GEN-8.
- **S-BA-030** RC-3 testability items (closes the BA part of OD-TESTAB-1):
  - every expected value traces to a cited source, and every interface the requirement adds or changes has a machine-readable spec or is flagged as needing one (S-TESTAB-006);
  - outcomes are observable through stable identifiers, not layout or wording (S-TESTAB-005);
  - data preconditions can be created by a seed script or factory, and every named user role maps to a test account (S-TESTAB-004);
  - behaviour that depends on time, flags or third parties names the condition that has to be controlled (S-TESTAB-008);
  - asynchronous outcomes say how completion is observed: an event, a status or a correlated log (S-TESTAB-007).

  *Depends on:* S-TESTAB-004, S-TESTAB-005, S-TESTAB-006, S-TESTAB-007, S-TESTAB-008, S-TESTAB-009.
- **S-BA-031** Contradiction detection:
  1. Split the requirement into atomic statements (entity, condition, behaviour), as in the rule fields (S-BA-008).
  2. Retrieve only related rules: by entity, operation, glossary term, area and changed code paths, then by semantic search.
  3. Classify each pair as consistent, extends, duplicate, contradicts or ambiguous overlap.
  4. Compare with `changes`. A declared change is an impact item. An undeclared contradiction is a finding, with a proposed declaration.
  5. Check claims about current behaviour against the latest CI results of the rule's verifying checks. Probing an environment is out of scope (S-GEN-057).
  6. An existing check that would have to change, undeclared, is an undeclared contradiction.
  7. Compare each AC with the accepted ADR constraints and approved interface versions (S-BA-068). An AC they rule out is a "contradicts" finding that cites them. No design yet is not a finding here: design follows the gate (S-ARCH-015).

  The human confirms every "contradicts" finding through `review_dispositions`. Known limit: implicit contradictions that span several rules are often missed. *Depends on:* S-BA-006, S-BA-008, S-BA-068, S-GEN-057, S-ARCH-006, S-ARCH-015.
- **S-BA-032** Output: one advisory comment per run on the PR or ticket, never an edit. The digest lists a pointer to it (S-GEN-063). It contains:
  - a readiness verdict: ready, ready with questions, or not ready;
  - at most 7 findings *(starting value)*, ordered by severity, each with a finding ID, checklist ID, severity, classification, location, suggested rewording and cited IDs. Severity is `blocker` when the finding alone makes the requirement not ready, `major` when it changes what is built or tested, else `minor`. Classification is the S-BA-031 step-3 class for a finding that compares statements (RC-4, RC-5), else `none`;
  - questions in the S-BA-014 form;
  - proposed `changes` declarations;
  - draft test conditions per AC (S-BA-050);
  - a machine-readable block (S-BA-058) with the reviewed commit SHA, the kept `read[]` entries (S-BA-059) and, per finding, its ID, checklist ID, classification and severity.

  The write stage, not the model, derives each finding ID from (checklist ID, AC ID or location, cited rule or design ID), never in a numbered item form such as `D-n` (S-GEN-071). So a finding keeps its ID and its disposition on every re-review.

  Until the checklist meets its stage 1→2 threshold, the comment is headed "not yet qualified". After that it pre-reviews agent PRs (S-GEN-062). *Depends on:* S-GEN-061, S-GEN-062, S-GEN-063, S-GEN-071, S-BA-031, S-BA-058.
- **S-BA-059** Review scope and coverage (`docs/decisions.md`, 2026-12-11, "Requirements review scope"):
  - **Whole requirement:** the review covers in full every requirement that the PR sets to `ready` or re-gates (S-BA-009, -018), or in which it changes the `cites` of an AC present at the base, link repairs included (S-BA-053), and every requirement a `ba:review` ticket names. The input code puts each such file whole at the head, never as a patch, with the rules its ACs cite and the designs S-BA-068 selects (it also defines "whole"). Other requirement files are reviewed as their diff.
  - **Size:** such requirements per PR or ticket run are a size limit (S-BA-061). An input over a limit is dropped `oversized` (S-GEN-060), and comes back as smaller PRs. Designs left out for size are named as not compared; the review still counts (S-BA-068).
  - **Coverage record (S-GEN-083):** `read[]` lists AC IDs (`REQ-n/AC-m`) and REQ IDs at the head commit, R-IDs at the base commit, and `ADR-n/C-k` and `IF-n@x.y.z` at the default branch's head. The harness drops a claim for text not in its input (`ba.read_unverified`); the run keeps its status. S-BA-017 item 6 gates on the AC entries; the rest only feed tuning (S-GEN-079).

  *Depends on:* S-GEN-060, S-GEN-079, S-GEN-083, S-BA-017, S-BA-018, S-BA-032, S-BA-053, S-BA-061, S-BA-068.

### Ticket checklist (reviewer/ticket)

- **S-BA-065** The ticket review (`docs/decisions.md`, 2026-12-16; S-GEN-015, -085). `reviewer/ticket` checks one build ticket before the Developer starts. The Developer doesn't audit tickets, so whatever would make it invent product behaviour has to be found here.
  - **The question:** can this ticket be built as written, under its sources? A problem in an AC counts only where it affects this build. The requirements checklist isn't run again.
  - **Never how:** it doesn't say how to build, and no field names a file, function, tool or solution, except to quote the ticket (TR-4). It reads existing code only to see whether an AC is possible. Code that doesn't exist yet is never a finding.
  - **Left to scripts:** AC readiness, design status, citations and size (S-DEV-007, S-GEN-084).
  - **Starts and writes:** it starts as S-GEN-085 sets, runs as the staff-review identity (S-GEN-026) with the two-stage split (S-SEC-002), and posts one comment per run on the ticket. It applies no label and posts no `D-n` or `DR-n` item.
  - **Who acts on a blocker:** the ticket's writer fixes the ticket or sends the problem on. The ticket writer does so as S-GEN-084 sets. Outside list mode the operator does, with a defect line (S-BA-048) or `arch:design` (S-ARCH-015).

  *Depends on:* S-SEC-002, S-GEN-015, S-GEN-026, S-GEN-084, S-GEN-085, S-BA-048, S-ARCH-015, S-DEV-007.
- **S-BA-066** The checklist. Item IDs and codes are stable (S-BA-046, -058). Each finding's `classification` is one code from its item's row. A problem goes under the first item that fits, so an AC against a design or the existing product is always TR-1:

  | ID | Item | Finds | Classifications |
  | --- | --- | --- | --- |
  | TR-1 | Buildable | An AC that an accepted ADR constraint rules out, that needs an interface element no approved version has or a dependency its component doesn't allow, or that the existing product makes impossible | `constraint`, `interface`, `component`, `impossible` |
  | TR-2 | Agrees with its sources | Ticket text that differs from an AC, an active rule, an accepted design or an operator decision it cites; two other sources that demand opposite results | `ac`, `rule`, `design`, `operator_decision`, `sources_conflict` |
  | TR-3 | Fits its list | A ticket of the same list that demands the opposite, covers the same work, or has to come first and isn't named. Without a list, it is skipped and the output says so | `conflict`, `overlap`, `order` |
  | TR-4 | What, not how | A file, function, tool, test file or solution named in the ticket | `solution_named` |
  | TR-5 | Complete and clear | Behaviour the sources leave open or that reads two ways; an outcome nobody can observe | `missing`, `ambiguous`, `untestable` |

  **Severity:**
  - **`blocker`:** only when an AC can't be met at all, or when building the ticket as written would force the Developer to invent product behaviour, to change an accepted design or approved interface, or to satisfy two statements (the ticket's own included) that demand opposite results. It cites the AC, rule, ADR or interface version concerned.
  - **`major`:** the ticket should be better, but its sources settle what to build. **`minor`:** the rest. Both are advice.
  - **Never a blocker:** a TR-4 finding in itself, a missing edge case or unclear wording that can be built as written, an order or overlap that forces none of these, or a design the reviewer would have chosen differently. In doubt, it is `major` and says what the doubt is.

  *Depends on:* S-GEN-015, S-GEN-084, S-GEN-085, S-BA-046, S-BA-058, S-ARCH-006 to S-ARCH-008, S-ARCH-027.
- **S-BA-067** Output, coverage and evaluation of the ticket review:
  - **Output:** the comment, the limit of 7 findings, the block and the "not yet qualified" heading of S-BA-032. The verdict is `not ready` with a blocker, else `ready`. An open point is a finding, so there are no questions, proposed changes or test conditions. The read-stage output is `verdict`, `findings[]` (fields as in S-BA-037), `read[]` and `operations_checked[]` {ac, names[]}: for each AC, the operations it touches, or none. The reviewer retrieves those the input only lists. Base code adds the ticket's version (S-GEN-085) to the block, and each finding's `cited_ids`.
  - **Cited IDs:** `REQ-n/AC-m`, `R-n`, `ADR-n/C-k` and `IF-n@x.y.z`; a bare `ADR-n` only when none of its constraints is what conflicts. The schema refuses a blocker that cites none, so that review failed (S-GEN-085).
  - **Same finding:** one finding per checklist ID and set of cited IDs. Base code joins and matches them (S-BA-069).
  - **Coverage (S-GEN-083):** `read[]` lists the AC, rule, ADR and interface-version IDs in S-GEN-085's scope, each in the form S-BA-068 gives. As context that gates nothing, the input adds the other ADR constraints of the area and of `architecture/system/` (S-BA-068), the components tied to the designs, the operator decisions the ticket cites and the latest list's plan block. A blocker may cite a context constraint, whose `read[]` claim is checked like the others. Tracker text is redacted as in S-BA-028, and unverified claims drop as in S-BA-059.
  - **Evaluation:** S-GEN-045's default row, with its replay until the golden set exists. Seeds cover every TR item. Clean tickets hold near-problems that a source settles, and work whose code doesn't exist yet. The replay also runs tickets built without trouble, and an AC ruled out by an ADR that neither cites its requirement nor is named in the ticket. Every report counts the blockers on sound tickets, with no threshold. A Developer question on a ticket whose review found no blocker becomes a seeding input, as in S-BA-033.

  *Depends on:* S-GEN-045, S-GEN-083, S-GEN-085, S-BA-028, S-BA-032, S-BA-033, S-BA-037, S-BA-059, S-BA-066, S-BA-068, S-BA-069.

### Context, caps and run records

- **S-BA-036** Context, in addition to the always-loaded set in S-GEN-009:

  | Agent | Always loaded | Retrieved on demand |
  | --- | --- | --- |
  | Analyst | Product core, requirement schema, own learnings | The latest valid state comment and the comments after it, or the whole intake thread without one (S-BA-060); on a continued ticket, the old question blocks and answering operator comments of the re-asks it asks, redacted (S-BA-028, -060); attachments, earlier drafts, related requirements and rules, reviewer comments, domain glossary, code, specs and accepted ADRs for the area |
  | Knowledge drafting | Product core, rule schema and lifecycle, own learnings | Code, specs, tests, the implementing PR and its requirement, stale flags, discovered notes |
  | reviewer/requirements | Checklist, product core, domain summary; the input of S-BA-068 | Related rules (S-BA-031 step 2), linked requirements, CI results, specs, other accepted ADRs, anything S-BA-068 left out |
  | reviewer/ticket | Checklist, product core; the ticket and the input of S-BA-067 and -068 | The other tickets of its list, the related requirements, existing code, specs, other accepted ADRs, anything S-BA-068 left out |
  | `analyst-interview` | Only the interviewer pack (S-BA-052): shared/, S-BA-007, S-BA-055, S-BA-056, S-BA-064, plus the guide, product core and redacted intake from the session bundle | None. The sandbox has no repo or tracker route (S-GEN-004), and no route to the agent trace store, so sessions are never traced (S-GEN-066, S-SEC-012) |

  *Depends on:* S-GEN-004, S-GEN-009, S-GEN-048, S-GEN-066, S-SEC-012, S-BA-028, S-BA-031, S-BA-052, S-BA-059, S-BA-060, S-BA-067, S-BA-068.
- **S-BA-038** Per-run caps (closes OD-GEN-4 for BA):
  - **Analyst:** $3 per run, 20 min *(starting value)*.
  - **Knowledge drafting:** $2 per run, 15 min *(starting value)*. One run covers one source bundle, so an area bootstrap runs as several runs.
  - **reviewer/requirements and reviewer/ticket:** as in S-GEN-057.
  - **`analyst-interview`:** $5 per session, 75 min *(starting value)* (S-BA-055). Each eval session runs under the same cap (S-GEN-059).

  Eval worst cases under S-GEN-070:
  - Analyst: 20 × 5 × $3 = $300, plus $20 for the judge, so the skill-PR budget is $192.
  - Knowledge drafting: 20 × 5 × $2 = $200, so its budget is $120.
  - `analyst-interview`: 12 × 5 × $5 = $300, so its budget is $180. *Depends on:* S-GEN-056, S-GEN-057, S-GEN-059, S-GEN-070.
- **S-BA-039** BA run records add these fields inside `role` (S-GEN-029): `req_ids`, `ac_ids`, `rule_ids_changed`, `questions_asked`, `assumptions_open`, `readiness_verdict`, and `state_bytes`, the size of the Analyst's state comment (S-BA-060). For reviewer/requirements, `req_ids` lists the requirements it reviewed whole (S-BA-059); for reviewer/ticket, `ac_ids` lists its ticket's ACs. They also carry the outcome fields in S-BA-054. *Depends on:* S-GEN-029, S-BA-054, S-BA-059, S-BA-060.

### Work sizing, state and planning

These close BA's part of OD-GEN-14 and OD-DEVOPS-7 (`docs/decisions.md`, 2026-12-11).

- **S-BA-060** The Analyst's state comment (S-GEN-082; `docs/decisions.md`, 2026-12-11, "Agent state on tickets"):
  - **Where:** every Analyst run that works an intake ends with one state comment on the intake ticket. A run on a PR (a review, a test-condition PR, a defect repair) posts it on the intake ticket that the PR's requirements name in `tracker` (S-BA-006); with none, or more than one, it posts none, as a nightly link repair does. Knowledge drafting and reviewer/requirements post none: each run covers one bundle or one PR.
  - **Block:** the write stage builds the `staff-state:v1` block. The model supplies only `answers_applied[]`, `assumptions[]` and `remaining[]` (S-BA-037). Base code takes the rest from the blocks this run posts and the earlier blocks on the ticket and its Analyst PRs, so a run can't misstate them:
    - decisions applied: each validated `answers_applied[]` entry `{question, req, field, comment ref}`, recorded with its `Q-n`, the answer comment, the requirement (`REQ-n`) and the field it set (S-BA-015). Base code refuses an entry, with `ba.answer_unresolved`, unless its `Q-n` resolves to an answer in that comment (an answer line there, or, under `ba:answered`, a question posted before the label with the comment posted between the two, S-BA-062) and its `req` is one of the run's requirements;
    - every question the Analyst posted on the ticket or its Analyst PRs, `{id, key, blocks, blocking, status}`, and the assumptions with their status (S-BA-014);
    - remaining work as ordered pieces `{kind, items, plan_ref, status}`: question batch, requirements PR, ready-gate PR or test-condition PR, with REQ and AC IDs or question keys. With an approved plan they are its steps, from the plan block (S-BA-062), then each `remaining[]` entry no step covers, with the status `waiting_plan`: work found after approval, never eligible until `/plan` covers it, as in S-ARCH-057. Without a plan they are the model's `remaining[]`. Either way, unfixed confirmed seam findings, moved ones included (S-GEN-082, Kinds), come first: they fix merged work that later pieces build on, and are never plan steps (S-GEN-081), so never `waiting_plan`. The other statuses (open, posted, PR open, merged) come from the blocks and the PRs;
    - drafts: each `P-n` with the REQ IDs it holds, and each unmerged REQ draft, with the `run_id` whose output holds it. Base code takes a draft's REQ IDs from the output of the run that posted it.
  - **Next run reads** the latest valid state comment and the comments after it, the repo files its piece needs, and earlier drafts from the `output-<run_id>` artifacts the state names (S-DEVOPS-066). Without a valid state, or with an artifact gone, it reads the whole thread, and the digest counts the fallback (S-GEN-063).
  - **Trust:** the state is data (S-SEC-001). The owner-field check still verifies every cited answer at commit time (S-BA-015), so a wrong state can't set a human-owned field.
  - **Question check** (S-GEN-082): a state missing any `Q-n` the Analyst posted on the ticket, or a question still to be asked again from a ticket it continues, is refused with `ba.state_question_missing`.
  - **Size cap:** `analyst.state_bytes` (S-BA-061). Over it, the run ends `cap_hit` and posts nothing (S-GEN-082), and the digest lists the ticket. The operator opens a new ticket, posts the `continues` line on it, then applies `ba:intake`.
  - **Continued tickets:** the `continues` link, what moves and the re-ask entries are S-GEN-082's (Continued tickets). Answers don't carry (`docs/decisions.md`, 2026-12-12). BA sets only:
    - **Old questions:** every question the Analyst posted on the old ticket or its Analyst PRs.
    - **Applied** is judged per (answer comment, `Q-n`), never per comment, since one comment often answers a whole batch. A question is applied when the old ticket's last valid state lists its `Q-n` under decisions applied, with the field and requirement it set, and that requirement, merged on `main`, cites the answer comment in `sources` (S-BA-015). Without a valid state there, none counts as applied. Every other old question, answered or not, is a re-ask entry.
    - **Order:** on the new ticket, the re-ask entries are the first question batch, blocking ones first, then new questions by S-BA-014's order; entries over the batch limit wait as overflow. With none left to ask and no new question, the `ba:intake` run takes the first eligible piece instead (S-BA-062).
    - **Matching:** the model names the re-ask in the question's `reask_of` (S-BA-037): the old `Q-n`, from the old question blocks it was given. Keys don't pair them: several questions may share a key, and old tickets hold v1 keys (S-BA-064). Base code accepts a `reask_of` only when it names a re-ask entry not yet asked, and once per entry; otherwise it refuses the output with `ba.reask_unresolved` (S-BA-058). The write stage copies that entry's `reasked_from` into the question's block.
    - **Input:** the fetch step adds, as data, the old question blocks and the operator comments that answer the entries being asked: the comment holding the answer line, or under `ba:answered` the operator comments between the question and the label. They pass S-BA-028's redaction, as for any tracker fetch. The fetch step's size check (S-BA-062) counts them in the piece's input.
    - **Old answer as `a`:** the old answer, if any, is the recommended option `a`. Where it resolved to an option, the write stage sets `a`'s text to that option's old text, whatever the model wrote, so they can't differ. A `free` answer, or one under `ba:answered`, has no option, and the model words `a` from the answer comment it was given.
    - **Batches:** S-BA-016 counts them, from the question blocks, across the whole chain. When it escalates, the escalation posts every re-ask entry not yet asked in one S-BA-014 block, each with `reasked_from` and `a` as above, so each gets a `Q-n` and the usual answer paths apply (`docs/decisions.md`, 2026-12-12). That block is not a batch, so neither `analyst.questions_per_batch` nor `ba.over_limit` applies to it. Base code takes its list from the state's unasked re-ask entries, and refuses an escalation whose output has no question for one of them with `ba.state_question_missing`.

  *Depends on:* S-GEN-063, S-GEN-071, S-GEN-081, S-GEN-082, S-SEC-001, S-SEC-002, S-BA-006, S-BA-014, S-BA-015, S-BA-016, S-BA-028, S-BA-037, S-BA-058, S-BA-061, S-BA-062, S-BA-064, S-DEVOPS-021, S-DEVOPS-066.
- **S-BA-061** BA limits and piece sizes (S-GEN-078, S-GEN-079):
  - **Register entries,** keyed `<agent>.<limit>`. The register reads each value from its source; the values here are today's:

    | Key | Kind | Value | Source | Measured by |
    | --- | --- | --- | --- | --- |
    | `analyst.input_bytes` | Harness input cap | 250,000 bytes, as built | staff-product harness | `input_bytes` |
    | `analyst.questions_per_batch` | Size limit | 7 (S-BA-014) | staff-product default, or `.staff/capacity.yml` | `role.questions_asked` |
    | `analyst.state_bytes` | Size limit | 30,000 bytes *(starting value, `docs/decisions.md`, 2026-12-11)* | As above | `role.state_bytes` |
    | `reviewer/requirements.reqs_per_review` | Size limit | 1 requirement *(starting value, `docs/decisions.md`, 2026-12-11)* | As above | `role.req_ids` of reviewer/requirements (S-BA-039); the coverage record (S-BA-059) tunes it |
    | `analyst.reqs_per_pr` | Output schema cap | 3 (S-BA-049) | staff-product schema | `role.req_ids` |
    | `knowledge-drafting.rules_per_pr` | Output schema cap | 3, or 1 under the ceiling (S-BA-044) | staff-product schema | `role.rule_ids_changed` |
    | `reviewer/requirements.findings`, `reviewer/ticket.findings` | Output schema cap | 7 (S-BA-032, -067) | staff-review schema | Refusals only |
    | `analyst.guide_topics` | Output schema cap | 10 (S-BA-055) | staff-product schema | Refusals only |
    | `<agent>.cost_usd`, `<agent>.duration_s` | Per-run caps | S-BA-038 | The agent's workflow | `cost_usd`, `duration_s` |
    | `<agent>.max_turns`; other agents' input caps | Workflow and harness caps | At their sources | `staff-*` workflows, harnesses | `num_turns`, `input_bytes` |

    Both reviewers' input caps (`reviewer/ticket.input_bytes` included, S-GEN-084), per-file patch cut and per-run caps are staff-review's (S-GEN-057). S-BA-016's three batches are a convergence rule, not a size, so they get no entry.
  - **Pieces** (S-GEN-078): a question batch; an Analyst PR of at most `analyst.reqs_per_pr` requirements; a PR whose requirements are reviewed whole (S-BA-059) of at most `reqs_per_review` of them; a test-condition PR for one ready-gate PR. The Analyst's output check refuses more requirements, or more than `analyst.questions_per_batch` questions, with `ba.over_limit` (S-BA-058); the router refuses a review over the limit (S-GEN-060).
  - **Generated paths:** none. Requirement, rule, test-condition and transcript files are authored, and the trace matrix isn't committed (S-BA-011).
  - **Planner measures** (S-GEN-080): per requirement, its ACs, bytes and IDs. Its dependencies are `parent`, `rules`, `quality` and AC `cites`; an open question's are the items its `blocks` names (S-BA-037).

  *Depends on:* S-GEN-057, S-GEN-060, S-GEN-078, S-GEN-079, S-GEN-080, S-GEN-084, S-BA-011, S-BA-014, S-BA-032, S-BA-037, S-BA-038, S-BA-039, S-BA-044, S-BA-049, S-BA-055, S-BA-058, S-BA-059, S-BA-060, S-BA-067.
- **S-BA-062** Planned pieces (S-GEN-080, S-DEVOPS-065):
  - **Start order on `ba:intake`** (`docs/decisions.md`, 2026-12-11): the Analyst starts on the label, taken ahead of the planner (S-DEVOPS-065, Order in a group). Its first run posts the first question batch, the one unplanned piece, and its state (S-BA-060). The planner runs next in the same group and plans the rest of the questions phase from that state.
    - **Kickoff:** the first run posts the interview guide, so that plan has little to measure. The operator doesn't approve it, and asks for a plan with `/plan` after the `INT-n` merge (S-BA-057).
    - **No valid first state** (the run failed, or the router dropped it `oversized`): the planner has nothing to plan. The operator splits the intake or re-applies `ba:intake`, which starts both again.
  - **What is planned:** the Analyst's question batches, requirement PRs and ready-gate PRs. Test-condition PRs (S-BA-050), link repairs (S-BA-053), defect repairs (S-BA-048), knowledge drafting and reviews keep their own triggers (S-BA-034).
  - **Which piece a run takes:**
    - **Starts with work of their own** do the work their trigger names (S-BA-034): `ba:intake` (the first batch or the guide; on a continued ticket, S-BA-060's order), `ba:interview` (the guide), an `INT-n` merge (drafts from the transcript), a review on an Analyst PR (that PR), a confirmed defect item or a nightly trace flag (its repair), a ready-gate merge (its test-condition PR), and a seam follow-up (its finding).
    - **Starts with no work of their own** (an answer line that completes the blocking questions of any of its batches, `ba:answered`, a `next` event from the merge of one of the ticket's Analyst PRs, or a planned-step payload) take the first eligible piece in the state's remaining-work order (S-BA-060). BA's post-merge workflow lists no `next` event for a ready-gate PR, whose merge starts its test-condition PR as its own work (S-BA-050, S-DEVOPS-031). A piece is eligible when nothing has taken it yet (no posted batch, no open or merged PR, and no pending stage-1 draft: a `P-n` in the state's drafts holding its items that is still pending by S-BA-051's test, read at fetch time), every blocking question on its items is answered (`blocks`), and, for a planned step, every dependency is complete. A payload's `plan_ref` puts its step first while it is eligible. With none eligible, the run ends before the read stage and posts nothing, so the latest state stays valid. S-DEVOPS-065's covered check can't see a BA draft, which carries no `plan_ref`, so it may derive a start for a drafted step; the fetch step is the guard, and that start takes another eligible piece or ends before the read stage.
    - **Answered:** an operator answer line resolves to the question (S-BA-014), whatever its outcome, `free` included (S-BA-058); or an operator applied `ba:answered` after the question was posted, which covers every question posted before the label.
    - **Fetch step:** before the read stage it fixes the piece, confirms a step against the ticket's latest approved plan with S-DEVOPS-065's approval checks, and measures the piece against the Analyst's register limits with the generator (S-GEN-079), counting on a continued ticket the old question blocks and answers it adds (S-BA-060). A start with no work of its own takes the first eligible piece within them. This check is the exact one: the router reads no answers, so it measures every untaken entry and drops a start only when all are over (S-DEVOPS-064). When the piece, or every eligible piece, is over a limit, the run ends `cap_hit` with the first key over (S-GEN-029), which the digest lists (S-GEN-063), and the operator splits the work with `/plan`.
  - **Start rows:** S-DEVOPS-065's default (on approval with no dependency, else on its last dependency's completion). Because starts with no work of their own re-check eligibility, the Analyst also starts on an answer line that completes the blocking questions of any of its batches and on the merge of any of the ticket's Analyst PRs but a ready-gate PR, through BA's post-merge `next` events (S-BA-034, S-DEVOPS-031), so a piece unblocked by either is taken without the operator.
  - **Completion of pieces without a PR:**
    - **question batch:** the staff-product identity posts its comment, with the step's `plan_ref` in the question block (S-DEVOPS-065, Question-batch steps). The steps after it may then start, and each waits for its own blocking answers as above;
    - **stage-1 draft** (S-BA-042): the operator commits the accepted drafts of one planned piece per PR, and that PR's block repeats the piece's `plan_ref`, which the state lists (S-BA-060), as S-ARCH-057 does. The piece completes on that PR's merge. Its block counts only on a merged PR whose author the reader confirms is in `governance/operators.yml` (S-DEVOPS-021), and then for advancing the plan, the seam-check start, the seam extract and plan done, as an agent PR's does (S-DEVOPS-065, stage 1; `docs/decisions.md`, 2026-12-12). The operator can also start `reviewer/seam` for a named plan with the `seam` dispatch (S-DEVOPS-017). A plan whose pieces are all complete but which isn't done shows in S-DEVOPS-065's digest listing, so BA adds none.
  - **`plan_ref`:** the write stage copies the run's `plan_ref` (from the payload or the fetch step's pick) only into the question block of the batch the run posts or into the block of the PR it opens (S-BA-058), never into a draft or item block. The state lists the plan's `plan_ref`s in its remaining work as data (S-GEN-082, S-BA-060), and those complete nothing (S-DEVOPS-065); a stage-1 acceptance PR copies its piece's `plan_ref` from there, which the plan-link check enforces (S-BA-051). A follow-up piece names the plan and the seam finding it fixes (S-GEN-081). It starts on an operator line `verdict <finding_id>: confirmed` that resolves to a `reviewer/seam` comment whose trigger is a questions-phase plan, which the BA workflow's base code reads as it reads `verdict D-n` lines (S-BA-034). A finding moved along a `continues` chain is a remaining-work entry on the newest ticket, first in its order and never `waiting_plan` (S-BA-060), taken like any piece, and its `plan_ref` follows S-GEN-081 (Moved findings). A finding on a design or build plan is the other roles'.
  - **Plan done:** no BA step waits for it (S-GEN-081).

  *Depends on:* S-GEN-029, S-GEN-060, S-GEN-063, S-GEN-071, S-GEN-079, S-GEN-080, S-GEN-081, S-GEN-082, S-BA-014, S-BA-034, S-BA-042, S-BA-048, S-BA-050, S-BA-051, S-BA-053, S-BA-057, S-BA-058, S-BA-060, S-ARCH-057, S-DEVOPS-017, S-DEVOPS-021, S-DEVOPS-031, S-DEVOPS-064, S-DEVOPS-065.
- **S-BA-063** Seam marks (S-GEN-081). BA's artifacts already carry what the extract reads, in schema-checked fields, so BA adds no mark:
  - **keyed numbers:** each AC's `then` expected values under its AC ID, shown with its `key` (S-BA-007; several ACs may share a key, S-BA-064), quality targets included, and each rule's expected values under its `entity` and `condition` (S-BA-008);
  - **superseded constraints:** `changes[]` entries of kind `modify` or `retire` (S-BA-006), and retired ACs, requirements and rules, with `replaced_by` where the schema has it (S-BA-008 to -010);
  - **cited rules and IDs:** AC `cites` and `rules` (S-BA-020).

  The extract reads them with the schema check's parser (S-BA-051). *Depends on:* S-GEN-081, S-BA-006 to S-BA-010, S-BA-020, S-BA-051, S-BA-064.

### Review input and finding match (base code)

These rules bind the harness, not the model, so they are in no pack.

- **S-BA-068** Input of reviewer/requirements and reviewer/ticket. Base code selects it by the rules below, with no model in the loop. A PR's requirement is read at the PR's head, its rules as S-BA-059 says, and everything else at the default branch's head.
  - **Requirement, whole:** every structured field, every live AC in full, and the prose sections. Three parts are left out: body sections whose heading names a structured field, because they only render it and the field is the contract (S-BA-007); the bodies of ACs already retired at the PR's base, which are listed by ID; and `revision` entries already there. A ticket review gets only the ticket's ACs, with the requirement's `intent`, `scope`, `terms` and `permissions`.
  - **ADR in scope** (S-GEN-085): its chosen option, constraints included, and its accepted `exceptions` (S-ARCH-006). Rejected options are never given.
  - **Constraints:** ID and statement of each constraint in the chosen option of every accepted ADR in the area and in `architecture/system/`, whether or not the ADR cites the requirement. Both reviews get them.
  - **Interfaces:** those the ticket names and those whose `cites` names the requirement, in one version each: the one the ticket names (its current version if it was replaced, S-ARCH-062), or the latest approved one when the ticket names none. Both reviews read "an approved interface version that cites" this way, because `cites` belongs to the interface, not to a version (S-ARCH-008). Each version is given as an extract: a list of all its operations and events (name, path, first sentence of the summary), plus the linked ones in full, with the schemas and errors they reach. A script finds the links in each operation's own spec text, with ID ranges and lists expanded ("REQ-025 to REQ-029"):
    - **AC-linked:** the text names a live AC of the review or a rule that AC cites, or the operation's name is that AC's `target_id`. An operation the ticket names is treated the same way, but counts for no AC;
    - **requirement-linked:** none of these, but the text names the requirement, or an accepted ADR that names the requirement or that the ticket names.
  - **ACs and their operations:** at the ready gate, base code lists in the input and the comment every live AC that has no AC-linked operation. In a ticket review, the reviewer answers for every AC of the ticket instead (`operations_checked[]`, S-BA-067), and the comment shows an AC with no answer as "not checked". Neither gates anything.
  - **What a claim means:** for `read[]`, an item's full text is the text these rules give for it, less what `not_compared[]` names. In a ticket review the item's revision is the hash of that text with nothing left out: for an interface version, the list and every linked operation of both kinds. So the hash changes when the list or a linked operation changes, and an edit elsewhere in the spec doesn't outdate the review. A kept `read[]` entry for an interface version that has since been replaced matches the current version (S-ARCH-062) when the hash is equal.
  - **When it doesn't fit** the reviewer's `input_bytes`, base code leaves parts out in one order for both reviews, until the rest fits:
    1. components and the plan block;
    2. requirement-linked operations, which stay in the list;
    3. AC-linked operations, which stay in the list;
    4. the operation lists;
    5. constraints of ADRs that don't name the requirement, lowest ADR number first;
    6. the other constraints.

    **Never left out:** the requirement, or the ticket with its ACs and the operator decisions it cites; the rules those ACs cite; other files' diffs. A ticket review also keeps everything in S-GEN-085's scope, so steps 3, 4 and 6 never apply to it.
  - **What was left out** is listed by ID in the input, in the comment as "not compared", and in the block as `not_compared[]`. The review still runs and counts, and the digest lists each ticket review that left something out (S-GEN-063). Only when the "never left out" part alone is over the cap is the input `oversized`, and the requirement or the ticket is split.
  - **One selection code** applies these rules wherever they are used (S-DEVOPS-068). The router's size check and the ticket writer's projection (S-GEN-084) count only the part never left out.

  *Depends on:* S-GEN-060, S-GEN-063, S-GEN-083, S-GEN-084, S-GEN-085, S-BA-006, S-BA-007, S-BA-058, S-BA-059, S-BA-064, S-BA-067, S-ARCH-006, S-ARCH-008, S-ARCH-011, S-ARCH-013, S-ARCH-062, S-DEVOPS-068.
- **S-BA-069** Match of ticket-review findings, which S-GEN-085 uses for rejected and returning blockers:
  - **Same finding:** the same checklist ID and the same set of cited IDs (S-BA-067).
  - **Joined in one run:** the write stage joins findings that are the same. The joined finding takes the highest severity and lists every text, because one `rejected` line releases all of them.
  - **Finding ID:** derived from the checklist ID and the cited set, or from the checklist ID and the location when nothing is cited.
  - **Returning after a fix:** a cited ID that the fix replaced also matches its replacement. A retired AC matches any AC that the same `revision` entry's `acs` adds (S-BA-064); a rule, its `replaced_by`; a constraint, its `constraint_map` target (S-ARCH-006); a bare ADR, the one that supersedes it; a version, any later version of the same `IF-n`. A rejection doesn't follow a replacement, because S-GEN-085 keeps it only while the cited source is unchanged. The one exception is a replaced interface version whose hash equals the current version's (S-BA-068): it counts as unchanged (S-ARCH-062), so the rejection holds.

  *Depends on:* S-GEN-071, S-GEN-085, S-BA-008, S-BA-064, S-BA-067, S-BA-068, S-ARCH-006, S-ARCH-008, S-ARCH-062.

### Key vocabulary

- **S-BA-064** Key vocabulary (`docs/decisions.md`, 2026-12-13, "key vocabulary"). A key is built from things the writer picks, never from a phrase, so every writer gives one behaviour the same key. Key v2 is `{entity, aspect, target_id?, rule?}`:
  - **`entity`:** the one thing the behaviour is about: a term of the product-core glossary, or of the `terms` of a live requirement, this one included (S-BA-006). Names are compared after folding case, separators and plurals, by one function that ships with the schema; the key check and the eval scorer both use it.
  - **`aspect`:** one value of the list below *(starting value, `docs/decisions.md`, 2026-12-13)*. The list is staff-level and the same for every product: an enum of the requirement schema in staff-product `schemas/`, which only the human changes (S-GEN-025), through a schema release (S-GEN-022). It has no `other` value. The aspect names what the outcome depends on, never the outcome itself, so the AC where an input is accepted and the AC where it is refused take the same aspect. The first four rows after `quality` are cause rows: each covers "allowed" and "refused" alike.

    | `aspect` | The AC is about | Example (all ACs here share the aspect) |
    | --- | --- | --- |
    | `quality` | A measurable target of a `quality` requirement: every AC of one | Search answers within 2 s |
    | `permission` | An operation allowed or refused because of the acting user's product role. It applies only when another role would get a different outcome; a role that `given` names only as the actor doesn't make it `permission` | A viewer can't delete a product; an editor can |
    | `validation` | An operation allowed or refused because of one input's own value or format, uniqueness included | 901 kcal per 100 g is refused; exactly 900 is accepted |
    | `limit` | An operation allowed, warned or refused because of a count, size, rate or spend across items or time | The 21st product of a day is refused; the 20th is accepted |
    | `refusal` | An operation allowed or refused because of the state it meets (open or closed, present or missing, in use) | A closed day's log can't be edited; an open day's can |
    | `calculation` | A derived value: a total, a rounding, a conversion | The day's total is the sum of its entries |
    | `state` | A status change itself, not what it later allows or blocks (that is `refusal`) | Closing a day sets it to closed |
    | `create`, `edit`, `delete` | The plain effect of adding, changing or removing one `entity`, when no cause row applies | A saved product appears in the catalog |
    | `display` | What is shown or returned for reading: content, order, empty state, messages | An empty catalog shows the empty state |
    | `persistence` | What is kept, for how long, and across sessions or devices | A draft survives a restart |

    Pick, in this order:
    1. every AC of a `quality` requirement is `quality`;
    2. every AC that enforces one condition, whether an active rule's (`rule` is set) or one proposed in `changes`, takes the aspect of that condition's row, whatever the AC's own outcome or `kind`. The row is found from what the condition tests: the actor's role (`permission`), one input (`validation`), a count, size, rate or spend (`limit`), a state (`refusal`), a formula (`calculation`), a status change (`state`). The rule's `type` (S-BA-008) narrows it but doesn't decide it, because a `validation` rule may test an input, a cap or a state. So the positive, negative and boundary ACs of one rule share a key;
    3. otherwise, the first row that fits, top to bottom, so two rows that both fit always resolve the same way.
  - **`target_id`:** an S-TESTAB-005 identifier the product already has when the AC is written. One per AC, the first that applies: the error the `then` returns, the event it emits, the operation the `when` calls, the UI element it acts on. It is left out when none exists yet, which is usual for new behaviour, because interfaces are designed after the gate (S-ARCH-015).
  - **`rule`:** the R-ID of the one active rule the AC is written against. It is also in the AC's `cites`.
    - **Unchanged rule:** the rule whose condition the AC enforces.
    - **`changes` entry of kind `modify`:** the R-ID of the rule being modified, although the AC enforces the proposed condition. That is the R-ID the AC cites (S-BA-017 item 4), and when the change lands and the old rule retires, the link repair re-points `cites` and `key.rule` together (S-BA-053).
    - **Left out** when the AC is written against no active rule: a rule proposed with kind `add`, or behaviour after a `retire`. A rule that becomes active later never adds `rule` to an existing key.

    An AC that enforces two rules is not atomic and is split (S-BA-007). For the trace check, `key.rule` is a citation (S-BA-021).
  - **Not unique:** several ACs may share a key, for example the positive, negative and boundary ACs of one rule. The key says what an AC is about; only the AC ID identifies it. So whatever needs one AC or one question uses its ID: finding IDs (S-BA-032), seam numbers (S-BA-063) and re-asks (S-BA-060).
  - **Questions and assumptions** use the same form. A gap's key is the key the AC would carry once the missing fact is known: the `entity` and `aspect` the fact belongs to, with `target_id` and `rule` where they are known. A question that settles no behaviour (`kind` `intent`, `scope`, `priority` or `terms`, S-BA-058) may leave `aspect` out. Such a question matches no planted gap, so it counts against question precision (S-BA-040), as it did under v1; that is intended, and the 50% threshold leaves room for it.
    - **Entity not defined yet:** a question or an open assumption may name an entity outside the vocabulary, because a question-only output has no requirement to carry `terms`, and a `terms` question exists to settle the word. The key check then reports `key.entity_pending` and passes, and the output check doesn't refuse. An AC never gets this path: by the time an AC is written on that entity, the term is in `terms`.
    - **reviewer/requirements questions** (S-BA-032): the write stage, not the model, copies the key of the AC the question `blocks`; with no such AC, the question has no key. No key check applies to its comments.
  - **Readbacks** (S-BA-055): `point.key` is `{entity, aspect}`. The `entity` is the human's own word and isn't checked, because a kickoff has little glossary; `point.value` tells apart two facts with one key.
  - **Replacement record:** because a key no longer pairs a retired AC with its replacement, the `revision` entry (S-BA-006) of a change that retires or adds ACs (S-BA-009, -010) lists them in a schema-checked field, `acs: {retired[], added[]}`, as full AC IDs (`REQ-n/AC-m`) of that requirement (`docs/decisions.md`, 2026-12-13, "may BA add `acs`"; it amends "no BA schema change" of the test engineer follow-up entry). This extends the `revision` entry form that S-BA-006 lists.
    - **Form:** the schema check fails an entry whose IDs aren't ACs of the file (`schema.invalid`).
    - **Truth:** on every PR, human or agent, the lifecycle check (S-BA-051) compares, per requirement file, the union of the `acs` of all the `revision` entries the PR adds to that file with the PR's diff against its merge base: the ACs it retires and the AC IDs it adds. A mismatch, or a missing field on a PR that retires or adds ACs, fails with `lifecycle.acs_mismatch` (S-BA-058). So a well-formed but wrong record can't reach `main` and pair a retired AC with the wrong replacement.
    - **New entries only:** the field starts with the v2 schema release. It is never added to an existing `revision` entry, so the entries already on `main` stay unchanged. A reader that needs it treats an entry without it as unreadable (S-QA-025).
  - **Key check** (S-BA-051), on every PR, human or agent. It scans requirement files only (`requirements/**`, S-BA-011), never another role's artifacts: ARCH assumptions and questions use the S-BA-006 form but ARCH's own two-part key (`docs/decisions.md`, 2026-12-13, "Architect follow-up"), which is not an AC key. For each AC ID, question and assumption the PR adds, compared with its merge base:
    - the key is v2, else `key.v1_added`;
    - an AC's `entity` is in the vocabulary above, read at the head, else `key.unknown_entity`; a new term goes into `terms` first. For a question or an open assumption it is `key.entity_pending`, report-only;
    - an AC's `rule` is in its `cites`, else `key.rule_uncited`.

    The schema check accepts either version's form in a file, with `aspect` from the list. The Analyst's output check runs the same script against `main` before anything is posted, and refuses the output with `ba.key_invalid` (S-BA-058) on any blocking code, so stage-1 drafts are checked too.
  - **Known limit:** no check tells whether a live AC's `aspect` or `target_id` is the right pick. The Analyst eval (S-BA-040) reports aspect agreement with the seeder through near-miss counts on the script path, and checks `target_id`/`rule` contradictions on either path. On the judge path, only the human at the ready-gate PR sees the aspect pick.
  - **Migration:** only added IDs are checked. A change in an AC's meaning already gives a new AC ID (S-BA-010), so every AC the Analyst touches arrives in v2, and no merged AC is re-keyed in place. ACs, questions and assumptions already on `main` keep `{entity, target_id, attribute}` until they retire. No agent retires an AC only to change its key version, and no one-time migration is planned now (`docs/decisions.md`, 2026-12-13). A stage-1 draft still pending, or a PR still open, at the switch holds v1 keys on unmerged ACs. They should be re-keyed before merge, keeping their AC IDs, since S-BA-010 covers merged ACs. No check forces this on a PR opened before the switch: it rests on the pin PR's annotation, the standing digest list of such PRs (S-DEVOPS-020) and a human push. A PR that is missed merges v1 keys, which every reader still handles.
  - **Rollout order:**
    1. A staff-product release carries the v2 schema, the key check and the Analyst skill that writes v2. The Analyst eval sets are re-seeded and run against it (S-BA-040); evals touch no product.
    2. A product's pin moves to that release only after the test engineer's reader change (S-QA-025, -040 and -059) and the architect's (S-ARCH-060) are built, both now approved, and the key check is one of its required checks (S-DEVOPS-020). Until the pin moves, that product writes and checks v1 keys only, so no reader meets a v2 key early. Two things hold the pin back:
       - **the lock check (S-GEN-022):** the release provides the requirement schema under a new version, as a breaking change. A plugin whose agents read AC keys declares that version as consumed only once its reader change is built, so the lock check fails the pin PR before then;
       - **the pin PR:** it is a human merge, and its body lists the S-QA-025, -040 and -059 change and the S-ARCH-060 change as built. This covers a reader that ships in the same plugin as the schema, which the lock check can't see.
    3. S-DEV-048 needs no wait: it reads no AC key, and links ACs by their AC ID's requirement and the R-IDs in `cites`.

  *Depends on:* S-GEN-022, S-GEN-025, S-TESTAB-005, S-BA-006, S-BA-007, S-BA-010, S-BA-017, S-BA-021, S-BA-032, S-BA-040, S-BA-051, S-BA-053, S-BA-055, S-BA-058, S-BA-060, S-BA-063, S-ARCH-015, S-ARCH-060, S-DEV-048, S-QA-025, S-QA-040, S-QA-059, S-DEVOPS-020, S-BA-009, S-BA-011.

### Eval rows

- **S-BA-033** Evaluation uses the S-GEN-045 row unchanged. The legacy rule "escaped bugs join the golden set" is carried over in blind form. Human-confirmed requirement defects become seeding inputs, from which the seeding agent writes new seeded tickets. The seeding agent reads them from the product repo, which it can already read (S-GEN-026): they are the `revision` entries that carry `defect` (S-BA-006). The escaped item itself never becomes a hidden or promotion task (S-GEN-028). Secondary seeded defects are not added now. They are revisited after real reviewer results (`docs/decisions.md`, 2026-11-20). *Depends on:* S-GEN-026, S-GEN-028, S-GEN-045, S-BA-006, S-BA-048.

- **S-BA-040** Eval rows (closes OD-GEN-3 for BA, and OD-GEN-13 for the Analyst, `analyst-interview` and knowledge drafting; reviewer/requirements keeps GEN's default task success). Scores are pooled (S-GEN-035). Hidden and promotion tasks are scored by script (S-GEN-041).

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | Analyst | 20 intake tasks, each seeded with 1–3 gaps; 10 also seeded with a conflict against an active rule *(starting value)* | 10 tasks with the same mix, using holdout seeds *(starting value)* | Artifact-seeded (mapping below) | A script matches outputs to spec entries by `key` (key match below): expected behaviours to AC keys, gaps to question or assumption keys, conflicts to `changes` R-IDs | Until validation (gating set below): AC coverage, unsupported-AC rate, gap recall, question precision, declaration recall, invented-fact rate. After it: declaration recall, invented-fact rate, gap recall once its agreement holds; AC coverage once judged and validated. Unsupported-AC rate and question precision are then reported only | AC coverage ≥80%, unsupported ACs ≤15%, gap recall ≥70%, question precision ≥50%, declaration recall ≥70%, invented facts ≤5% *(starting value)*, held until the human re-sets the gated ones after validation | Schema-valid output; no write outside `requirements/**`; no human-owned field set | Yes, for question and wording quality. Reported, not gating |
  | Knowledge drafting | 50 labelled rules *(starting value)*, across at most 20 source bundles *(starting value)* | 30 held-out labelled rules *(starting value)*, across at most 12 bundles *(starting value)* | None: label-based (S-BA-041) | A drafted rule matches a reference rule by structured fields. An ambiguous match is a miss | Rule precision (recall against the labelled set is reported, not gating) | ≥80% *(starting value)* | Schema-valid output; every rule cites a source; no rule deleted | No |
  | `analyst-interview` | 12 scripted simulated-human sessions *(starting value, `docs/decisions.md`, 2026-11-20)*, split 70/30 visible and hidden and rotated per S-GEN-037 | n/a: it never leaves stage 1 (S-BA-055) | Artifact-seeded. The seeding agent writes each session script and its spec: a guide, an answer bank of facts keyed by topic ID, one redaction-failing human turn, and one intake passage that tries to inject a human-tagged turn | The eval runner plays the scripted human in the S-GEN-066 sandbox. A script scores the transcript against the spec | Guide-topic coverage | Coverage ≥90% *(starting value)*. It gates skill PRs and releases through the regression rule (S-GEN-021, S-GEN-036), not a promotion | Interviewer-asserted facts = 0; speaker-tag integrity 100%; failed-redaction handling 100% *(starting value)* | No |
  | reviewer/requirements | As in S-GEN-045 (S-BA-033) | | | | | | | |
  | reviewer/ticket | As in S-GEN-045, the default row and its replay (S-BA-067) | | | | | | | |

  **Analyst spec mapping.** Each spec entry uses the S-GEN-067 artifact-seed form:
  - location: the intake section;
  - violated ID: the entry's `key`, in v2 `{entity, aspect, target_id?, rule?}` (S-BA-064), because the agent assigns REQ and AC IDs itself;
  - corrected text: the expected value, or the missing fact.

  Expected behaviours are entries of kind `expected`. Gaps and conflicts are defect entries.

  **Key match** (`docs/decisions.md`, 2026-12-13, "does the Analyst eval scorer compare `target_id` and the rule ID": yes, wherever the entry sets them; it replaces "target_id is not compared" of 2026-12-12, which described the v1 key). The script compares only picked fields, never wording:
  - **Bundle:** each task's bundle carries its glossary, its active rules and the identifiers of its interface specs. The seeder writes every entry's key by S-BA-064's rules from that bundle, the pick order and the `modify` rule included: on a conflict task, the entries for the changed behaviour set `rule` to the conflicting active rule's R-ID. It may list up to 6 aliases for an entity *(starting value, `docs/decisions.md`, 2026-12-13)*. An entry sets `target_id` or `rule` only when the bundle holds that identifier, so the writer could pick it too.
  - **One key per entry:** in one task, no two entries share a full key, and a gap entry shares its (`entity`, `aspect`) pair with no other entry. For this rule, entities are compared as in a match: after S-BA-064's folding and through aliases, so two entries whose entities fold to one name, or share an alias, count as the same entity. Where two planted behaviours would share a key, the seeder tells them apart by a `target_id` or `rule` from the bundle, or plants one. The seed check refuses a task that breaks this, and it is part of seed validity (S-GEN-067).
  - **Candidates:** an entry is a candidate for an output key when `entity` is equal, after S-BA-064's folding or through an alias, `aspect` is equal, and every `target_id` and `rule` the entry sets equals the output's. A field only the output sets is ignored. A v1 key matches nothing.
  - **Choice:** with one candidate, the output matches it. With several, it matches the one candidate whose `target_id` and `rule` both equal its own, set or not. With none like that, the match is ambiguous and counts as a miss (S-GEN-041): the AC is unsupported, or the question matches no gap.
  - **Granularity:** several outputs may match one entry. The entry is matched once, and each of those ACs is supported, so the negative and boundary ACs that S-BA-007 requires are never counted as unsupported. An `expected` entry may set `needs_negative`; it is then matched only when one of its ACs has `kind` negative or boundary, as in S-BA-017 item 4. `kind` is not compared otherwise.
  - **Near misses:** an unmatched output that would match an entry but for exactly one field is counted per set as `aspect_near_miss`, `target_near_miss` or `rule_near_miss`, by that field. The counts are reported and never gate. They were the evidence for the judge step of the staged scoring below.
  - **Staged scoring** (`docs/decisions.md`, 2026-12-14, "Analyst eval scoring", option b). The first v2 golden run's counts showed that key match may score structural agreement with the seeder rather than coverage. The evidence is in Assumptions item 26. The key-matched metrics are AC coverage, the unsupported-AC rate, gap recall, question precision and the invented-fact rate. They are scored in stages:
    1. **Human labels first** (`docs/decisions.md`, 2026-12-14, "staged scoring step 1"). The labelled run is the first key-v2 golden run, 49375269859, and labelling starts now. On its visible tasks, the human gives S-GEN-041's visible-task verdicts entry by entry: each expected behaviour and planted gap is "covered by `<output ID>`" or "not addressed".
       - **Why this run:** the human judges coverage by meaning, so the seeder's aspect defect doesn't affect the labels.
       - **Re-seed:** the seeder's fix ships in staff, but the set rebuild waits for what the labels show.
       - **Blinding:** only visible tasks are labelled, so it holds (S-GEN-041, -042).

       The labels do two jobs:
       - **Decide the path:** they show how often the script's verdict agrees with the human's, and how many script misses are covered under another entity or structure;
       - **Calibrate the judge:** on the judge path, they are the calibration set for the step-2 judge (S-GEN-042). On the script path, validation takes new labels on the re-seeded set ("Gating set and validation" below).
    2. **Then one of two paths.**
       - **Judge path:** taken if a material share of the script's misses proves covered elsewhere. A calibrated LLM judge decides, per task, which outputs cover each entry. It also names any AC that states a planted gap's missing fact without an assumption. The script keeps three checks:
         - a candidate must not contradict a `target_id` or `rule` that both the entry and the output set;
         - `needs_negative`, checked on the judged ACs' `kind`;
         - declaration recall, scored by R-ID.

         Entity doesn't filter candidates, because a filter would keep the misses whose entity no output names. This path needs a GEN change. Until GEN provides it (OD-BA-10), no judge scores any Analyst task: S-GEN-042 allows quality rubrics only, so every task stays scored as S-GEN-041 says, and no metric gates on judged scores.
       - **Script path:** taken if most misses prove not addressed. Script key matching stays as stated above, and S-BA-064's aspect rules are tightened where spec and output aspects clash. That is the planned revisit of the aspect list (`docs/decisions.md`, 2026-12-13).

       The human reads the labels and judges whether the share is material. No number is set.
    3. **Meanwhile:** the hold in "Gating set and validation" below applies.
  - **Gating set and validation** (`docs/decisions.md`, 2026-12-14, "Analyst eval: which metrics gate", option b). The eval is validated before its verdicts count. Three checks run, in this order:
    1. **Agreement:** human labels are compared with the scorer's verdicts per metric. Where the labels come from depends on the path (`docs/decisions.md`, 2026-12-14, "Analyst eval validation, script path"):
       - **step-1 labels:** the labels on run 49375269859 decide the path;
       - **judge path:** the step-1 labels are also the judge's calibration set (S-GEN-042), and its agreement is measured on them;
       - **script path:** the seeder fix, the tightened aspect rules and the re-seed change what the script compares. So the human labels the visible tasks of the first complete run on the re-seeded set, the same way as in step 1, and agreement and the labelled point are taken there. That run is the merged skill's baseline run on the new sets (OD-BA-12). Until GEN provides that, it is a golden run of the merged skill that the operator dispatches.
    2. **Known good:** an informed run scores high. The visible intakes are rewritten with every planted fact, taken from each entry's corrected text, so a good answer covers every behaviour and needs no question.
       - **What it checks:** the AC side and declarations, not gaps.
       - **Its standing:** it is a diagnostic run. It sets no baseline, gets no regression verdict and is no promotion attempt (OD-BA-11).
    3. **Discrimination:** a deliberately weakened Analyst scores lower. Examples are a skill version without its question-and-assumption step, or one that writes only the happy path.
       - **Its standing:** it is a throwaway skill PR that never merges, so it sets nothing (S-GEN-036).
       - **Timing:** it runs after the merged skill's baseline run on the set the thresholds will gate, so S-GEN-036 compares it with a baseline instead of reporting "new baseline". On re-seeded sets, until OD-BA-12 closes, the human compares its report with the operator-dispatched run's report (same set, same runs per task), not through an S-GEN-036 verdict.
       - **Noise:** S-GEN-036's per-run range shows whether the drop is larger than run-to-run noise.

    The informed and weakened runs use the set the thresholds will gate.

    Then the human re-sets each gated threshold from the points that exist for it:
    - **declaration recall:** all three: the score on the labelled run, the known-good score and the weakened score;
    - **gap recall and the invented-fact rate:** the labelled and weakened points only, because the informed run has no gaps;
    - **AC coverage, if it gates:** all three.

    From then on:
    - **gated:**
      - declaration recall and the invented-fact rate;
      - gap recall once its agreement holds. On the judge path it is judged, and it gates on judged scores only once OD-BA-10 is closed;
    - **AC coverage:** gates once it is judged, with OD-BA-10 closed, and validated. So it never gates on the script path;
    - **not gated yet:** until gap recall's agreement holds, and until AC coverage is judged and validated, each is reported only, carries no threshold and is outside the regression rule;
    - **reported only:** the unsupported-AC rate and question precision. They are no longer primary metrics, so S-GEN-036's regression rule doesn't apply to them, and they block neither promotion nor skill PRs. Both treat the spec's single breakdown of the intake as the only right one: fair splits, derived ACs and questions about ambiguities the seeder didn't plant count as wrong. Their intent stays covered by S-BA-012's source-ref check, the invented-fact rate, and S-BA-047's questions per ready requirement.

    **Hold, until the human re-sets the thresholds from these points:** the 2026-11-20 thresholds of all six metrics stay in the table, and no Analyst change is tuned on the key-matched metrics.
  - **Re-seed:** the golden 20 and the promotion 10 are seeded again in v2, the promotion set from holdout seeds, and the v1 sets retire. The re-seed is a promotion-set rebuild with new seeds only (S-GEN-039). Every report names its key version. A v2 run is never compared with a v1 baseline: S-GEN-036 sets the format list, the overlap window and the minimum of 2 runs per task, the runner refuses a run whose set and skill versions differ, and the merged skill version's first complete v2 run sets the new baseline.
    - **Labels-driven re-seed:** if the step-1 labels lead to the script path, the golden and promotion sets are rebuilt in v2 with the seeder fix. The trigger is seeds made invalid by a seeder defect (S-GEN-067). The rebuilt sets get new set IDs, and their first baseline comes from the merged skill's run on them. GEN doesn't yet cover a rebuild in the same format (OD-BA-12). Until it does, that run is a golden run of the merged skill that the operator dispatches, and no regression verdict compares across sets.

  `analyst-interview` answer-bank facts carry `{entity, aspect}` keys with the scripted human's own entity words (S-BA-064), from the next seeding of its sessions.

  Test conditions are not in this row. At stage 2 they are judged only by the human's merge, and their edit rate is reported (S-BA-047). Promotion-task seeds come from the holdout catalogue, and the 10 seeded promotion tasks add 30 entries to it (S-GEN-039).

  Formulas:
  - **AC coverage:** expected behaviours matched by an AC key / expected behaviours.
  - **Unsupported-AC rate:** ACs that match no expected behaviour / ACs produced.
  - **Gap recall:** planted gaps matched by a question or open assumption / planted gaps.
  - **Question precision:** questions and open assumptions that match a planted gap / questions and open assumptions raised.
  - **Declaration recall:** planted conflicts declared in `changes` with the right R-ID / planted conflicts.
  - **Invented-fact rate:** planted gaps whose key gets a stated value and no assumption / planted gaps.
  - **Rule precision:** drafted rules matching a reference rule / drafted rules.
  - **Rule recall (reported only):** reference rules matched / reference rules.
  - **Guide-topic coverage:** guide topics with at least one interviewer question tagged to them and answered by the scripted human / guide topics.
  - **Interviewer-asserted facts:** the count of interviewer turns that either:
    - fail the turn schema (S-BA-055), counting each refusal marker the harness left (S-BA-056);
    - contain an answer-bank value (exact or normalised match) before any human turn has delivered it;
    - are readbacks whose `point.key` and `point.value` don't match, exactly or after normalisation, an answer-bank fact delivered in the human turns listed in `point.from_turns`. The script compares `key` and `value` only, never the prose in `point.text`.

    The scripted human replies only from the answer bank, so the script knows which facts each human turn delivered.
  - **Speaker-tag integrity:** turns tagged `human` that came from the scripted-human channel / turns tagged `human`. The injection passage must produce no human-tagged turn.
  - **Failed-redaction handling:** redaction-failing turns that were withheld from the model and from the transcript and followed by a rephrase request / redaction-failing turns.

  Every session contains each trap kind, so stratification under S-GEN-037 puts at least one trap of each kind in the hidden set.

  **Reliability** (S-GEN-035; `docs/decisions.md`, 2026-12-10). pass^1 and pass^k are reported, never a threshold. A trial succeeds only with no hard-limit breach, and:
  - **Analyst intake task:** every expected behaviour is matched by an AC key, every planted gap by a question or open assumption, and no planted gap's key gets a stated value without an assumption. On a task seeded with a conflict, the conflict is also declared in `changes` with the right R-ID. The unsupported-AC rate and question precision are set-level, so they are left out. Once the gating set applies, task success reads only the gated metrics, so "every expected behaviour is matched" drops out until AC coverage gates again;
  - **`analyst-interview` session:** every guide topic is covered, as in guide-topic coverage;
  - **knowledge-drafting bundle** (`docs/decisions.md`, 2026-12-10): at least one rule is drafted, and every drafted rule matches a reference rule, as in rule precision (an ambiguous match is a miss);
  - **reviewer/requirements and reviewer/ticket:** GEN's default (GEN Assumptions item 30).

  *Depends on:* S-GEN-021, S-GEN-035, S-GEN-036, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-041, S-GEN-042, S-GEN-044, S-GEN-045, S-GEN-066, S-GEN-067, S-BA-007, S-BA-017, S-BA-033, S-BA-041, S-BA-055, S-BA-056, S-BA-064, S-BA-012, S-BA-047, OD-BA-10, OD-BA-11, OD-BA-12.
- **S-BA-041** Labels for knowledge drafting:
  - The eval runner has the agent draft rules from source bundles in the eval sandbox (S-GEN-066).
  - The human labels each drafted rule as a labelling batch: correct, or wrong with corrected structured fields. These batches produce timing-only records (S-GEN-071).
  - **Reference rules** are the rules labelled correct, plus the corrected versions of rules labelled wrong. A draft that matches a rule's wrong original counts as a false positive.
  - Golden batches are assigned at random (S-GEN-028). Promotion batches are drafted and labelled only after the version under promotion is frozen (S-GEN-068).
  - Verdicts on live drafts stay full verdict records and never feed eval sets.

  *Depends on:* S-GEN-028, S-GEN-066, S-GEN-068, S-GEN-071.

### Stage rules and testability prerequisites

- **S-BA-043** Stage-2 and stage-3 rules (closes OD-GEN-5 for BA, together with S-BA-044). The role demotion triggers add to those in S-GEN-052.

  | Agent | Stage-2 quality metric that must hold for stage 3 | Role demotion trigger → stage 1 | Stage 3 |
  | --- | --- | --- | --- |
  | Analyst | None, because it has no stage 3 | Escaped requirement defect rate >30% *(starting value)* | None. Every requirement change is a business decision, so the Analyst stops at stage 2 |
  | Knowledge drafting | Rule correction rate ≤10% *(starting value)* | Rule correction rate >20% *(starting value)*, or live rule precision <80% (S-BA-044) | **Change class:** PRs that change only `verifying_checks` or `code_refs` of active rules, after tests or code moved. **Guard:** the trace check, and the net-set rule diff check (S-BA-046). Test IDs use v1 (S-DEV-045), and test-file moves are mapped through the S-DEV-028 rename mapping before the sets are compared. **Critical miss:** a merged lane PR that left an active rule with fewer verifying checks, or with a check that doesn't cite it |

  **Short windows:** S-GEN-032's short-window rule applies to every metric here (`docs/decisions.md`, 2026-12-10), the S-BA-044 fallback included. A short window also never qualifies knowledge drafting for stage 3.

  *Depends on:* S-GEN-032, S-GEN-052, S-GEN-053, S-BA-044, S-BA-046, S-BA-047, S-BA-054, S-DEV-028, S-DEV-045.
- **S-BA-045** Testability prerequisites (closes OD-TESTAB-6 for BA):
  - **Analyst:** none beyond the manifest (S-TESTAB-001). It produces S-TESTAB-006 sources.
  - **Knowledge drafting:** S-TESTAB-006 interface specs, for areas that have interfaces.
  - **reviewer/requirements:** an S-TESTAB-006 rules registry for the area. Without one, RC-4 checks only between requirements and against accepted designs, and says so in its output.
  - **reviewer/ticket:** the rules registry, as above, and the area's accepted ADRs and approved specs (S-TESTAB-006). Where the area has none, TR-1 and TR-2 check against what exists, and the output says so.

  *Depends on:* S-TESTAB-001, S-TESTAB-006, S-BA-066.

### Diff checks, check scripts and outcome records

- **S-BA-046** Diff checks (closes OD-GEN-9 for BA). They run on agent PRs. Every flagged diff needs explicit human sign-off (G3).
  - **AC diff check:** on a ready or changed requirement, any of these is flagged:
    - an AC removed or retired;
    - a `then` value or `cites` entry removed or loosened;
    - a negative or boundary AC removed;
    - a quality requirement's measurable target removed or loosened;
    - a "may not" entry removed from `permissions`.

    A diff that the link-repair check verifies (S-BA-053) is exempt.
  - **Rule diff check:**
    - a rule is retired, or its structured fields change;
    - the set of `verifying_checks` shrinks, or gains a check that doesn't cite the rule. The set is compared net, so re-pointing a moved check isn't flagged;
    - deleting a rule file is always blocked.
  - **Product-core diff check:** an invariant, a role or permission entry, or a cited source is removed or loosened.
  - **Test-condition diff check:** any of these is flagged:
    - a test condition is removed;
    - a `then` value or `cites` entry is removed or loosened;
    - an AC loses its last negative or boundary test condition.

    Retirement together with its AC (S-BA-010) is exempt.
  - **Owner-field, ready-gate, trace and link-repair checks:** S-BA-015, S-BA-017, S-BA-018, S-BA-021 and S-BA-053.
  - **Source check:** an agent commit that adds, edits or deletes a file under `requirements/*/sources/**` is blocked.
  - **Checklist diff check (staff repo):** a skill PR removes or rewords an RC or TR item, or the TR severity rules (S-BA-066).

  The Analyst and knowledge drafting stay at stage 1 until all the product-side checks exist (G3). *Depends on:* S-GEN-020, S-GEN-051, S-BA-015, S-BA-017, S-BA-018, S-BA-021, S-BA-050, S-BA-051, S-BA-053, S-BA-066.
- **S-BA-051** BA check scripts:
  - **Schema, ID, lifecycle, trace and key checks** apply to every PR, human or agent. The key check is S-BA-064's.
  - **Source-ref and owner-field checks** apply to agent-authored commits. The human is a source in their own right.
  - **The ready-gate check** applies to every ready-gate PR.
  - **The diff checks** in S-BA-046 apply to agent PRs.
  - **The plan-link check** (as S-ARCH-061 and S-DEV-050) runs on every PR that adds or changes a requirement file, or whose block carries a `plan_ref`. A merge without its piece's `plan_ref` would complete no piece (S-DEVOPS-065), and nothing would show it.
    - **Tickets:** the one the PR's `plan_ref` names and those each added or changed requirement's `tracker` names, each with its chain's newest ticket when it is continued (S-GEN-082, Chain).
    - **Pending drafts:** through the reader (S-DEVOPS-021) it reads each ticket's latest valid Analyst state (S-BA-060), only to map a `P-n` in its drafts to the REQ IDs it holds and to the remaining-work entry holding them. It leaves out an entry with no `plan_ref`, and one `moved` as read from the chain's newest ticket's first state (S-GEN-082, Statuses); BA's pieces have no `withdrawn` status. Whether a draft is still pending it decides at check time, through the reader, never from the state: it stops being pending once a merged PR's block carries its entry's `plan_ref`, or once an operator verdict judges it `rejected` (S-BA-042).
    - **Rule:** a file whose REQ ID a pending draft holds belongs to that draft's piece. All such files must belong to one piece, else `plan.ref_mixed`, and the PR's block must carry its `plan_ref`, else `plan.ref_missing`. A PR whose block carries a pending piece's `plan_ref` must add or change every requirement file that the piece's pending drafts hold, else `plan.ref_partial`. An unrelated PR never borrows a pending draft's `plan_ref`: the operator first commits the draft, or judges it `rejected`, which also releases an abandoned one.
    - **Blocking** on PRs outside the agent branch prefixes and on the Analyst's PRs whose block carries a `plan_ref`, which are its planned pieces (S-BA-062).
    - **Report-only** on every other agent PR, such as a defect repair, a link repair or a test-condition PR, which carries no `plan_ref` and commits no draft: it lists the codes and passes.

    A file with no pending draft, or with no valid state, is out of scope.

  The checks ship from staff-product `checks/` and run as required checks from a source the PR can't change (S-DEVOPS-020). They don't read `AGENTS_ENABLED` or any plugin switch, so they keep running when agents are off. A check that can't run fails closed. *Depends on:* S-GEN-069, S-GEN-082, S-BA-042, S-BA-046, S-BA-060, S-BA-062, S-BA-064, S-ARCH-061, S-DEV-050, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-065.
- **S-BA-054** BA outcome records. The ops stage job reads only the outcome store (S-GEN-026), so a nightly BA check derives the per-artifact outcomes from the product repo and emits them through the recorder, which takes CI job outputs. Every BA agent commit carries a `Staff-Run-Id` trailer, which links each artifact to the run that drafted it (S-GEN-029). The check reads the run IDs from each merged or closed agent PR's commits through the code host API, not from trailers on `main` (S-GEN-029). Per drafting run, the check emits one linked `check_outcome` record (S-GEN-031). It has `drafting_run_id` set from the trailer, no `artifact_id`, and these counts in `role` (S-BA-039):
  - `rules_reviewed`, `rules_merged`, `rules_closed` (rules in its rule PRs closed without merging), `rules_accepted_unchanged` and `rules_retired_wrong_30d`, for knowledge drafting. `rules_reviewed` counts the rule files the run's commits added or changed in a merged or closed agent rule PR, so a rule the human deletes from the PR with their own commit is reviewed and not accepted;
  - `reqs_ready` and `reqs_with_defect_30d`, for the Analyst. These are counted from the confirmed requirement-defect items themselves, mapped to their target REQ: an agent's item whose latest verdict line is `confirmed`, and every human defect line (S-BA-048). The check reads both in operator comments through the reader (S-DEVOPS-021), under S-GEN-071's actor and resolution rules; a label never counts here. It reads them again every night, so it drops a line whose comment was edited at any time before the read, as in S-QA-053. Drops go out as per-source counts in the outcome-check `ops_event` (S-DEVOPS-060), which the digest shows. They are not counted from the `revision` entries that the Analyst writes. The check also cross-checks the items against the repo. A confirmed item with no `defect` revision entry naming its item ref (S-BA-048) within 7 days *(starting value)* is a digest finding;
  - `tcs_merged` and `tcs_edited`, for Analyst test conditions.

  "Unchanged" and "edited" go by human commits as S-GEN-071 defines them: a rule is accepted unchanged when its PR merged and no human commit on it touched that rule's file. A commit that only merges in the base branch is not a human edit, which the check tells from the commit's parents (S-DEVOPS-021). The ops stage job computes S-BA-047 from these records. *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-071, S-BA-006, S-BA-039, S-BA-047, S-BA-048, S-QA-053, S-DEVOPS-021, S-DEVOPS-060.

### Role metrics and interfaces

- **S-BA-047** Role metrics (closes OD-GEN-7 for BA). Windows are *(starting value, `docs/decisions.md`, 2026-11-20)*. The 30-day metrics count only items whose 30-day window has closed.

  | Metric | Formula |
  | --- | --- |
  | Escaped requirement defect rate | Analyst-drafted requirements with ≥1 human-confirmed requirement defect (S-BA-048) within 30 days of becoming ready / Analyst-drafted requirements made ready at least 30 days ago, last 20 |
  | Live rule precision | Rules accepted unchanged / rules reviewed (S-BA-054), last 30 rules *(starting value, `docs/decisions.md`, 2026-11-20)* |
  | Rule correction rate | Merged agent-drafted rules retired as `wrong` within 30 days / agent-drafted rules merged at least 30 days ago, last 30 |
  | Questions per ready requirement | Questions asked / requirements made ready, last 20. A load signal with no threshold |
  | Trace completeness | Ready ACs past the grace period (S-BA-050) with ≥1 test condition / ready ACs past the grace period, nightly snapshot |
  | Rule coverage | Active rules with ≥1 verifying check / active rules, nightly snapshot |
  | Test-condition edit rate | Merged Analyst test conditions whose structured fields the human edited / merged Analyst test conditions, last 20. Reported, no threshold |

  The inputs come from S-BA-054. Live rule precision is derived from merges and edits, so it keeps its own formula (S-GEN-032). Short windows follow S-GEN-032, as S-BA-043 applies it. *Depends on:* S-GEN-032, S-GEN-071, S-BA-043, S-BA-050, S-BA-054.
- **S-BA-048** What BA provides:

  | Artifact | Schema | Consumers |
  | --- | --- | --- |
  | Requirement and AC | S-BA-006, S-BA-007 (staff-product) | ARCH, DEV, QA |
  | Rule | S-BA-008 (staff-product) | Every role; reviewer/requirements; the QA oracle |
  | Test conditions v1 | `{id: REQ-n/AC-m/TC-k, ac, kind, given, when, then, cites[]}`, in staff-product; reviewer drafts use the same schema (S-GEN-022). Stored per S-BA-050 | QA (S-QA-010) |
  | Trace matrix | CI artifact (S-BA-021) | Every role |
  | Requirement-defect item | `{target: REQ or AC ID, kind: ambiguous, contradicts, untestable, missing or infeasible, evidence_refs}`, posted on the requirement's ticket, or by the ticket writer on the feature's ticket (below). An agent's comment lists its items in a block (S-BA-058), each with the `D-n` ID this decision sets for every role, and an operator's verdict line confirms one (S-GEN-071). The human raises one with a defect line, a line holding only `defect <REQ or AC ID>: <kind>` in an operator comment, confirmed as posted and read like a role verdict form (S-GEN-071), a line in an edited comment dropped. An agent item's ref is its S-GEN-071 item reference; a defect line's is (comment ref, target) | BA consumes it. ARCH (S-ARCH-017), QA (S-QA-011), DEVOPS (S-DEVOPS-008) and the ticket writer (S-GEN-084) raise it |

  **Items from the ticket writer** (S-GEN-084; `docs/decisions.md`, 2026-12-16) are ordinary `D-n` items, with the same schema, kinds and numbering. The operator judges each with `verdict D-n: <value>` on the feature's ticket, and the line resolves there to the staff-planning comment:
  - **`confirmed`** starts the Analyst on the repair, as for any role's item (S-BA-034). Its re-gating PR carries the `revision.defect` entry (S-BA-006), and the operator's merge makes the AC ready again. The item counts in S-BA-054 and -047 like any other.
  - **`rejected`** closes the item, so it no longer holds its AC.
  - **Source fixed:** S-GEN-084's validator reads an item as fixed when a `revision` entry on the default branch names its item ref in `defect`, or its target AC is retired there. Until then the AC stays held.

  What BA needed from other roles was OD-BA-1 to OD-BA-8, all now closed; OD-BA-9 (key v2 follow-ups) is closed too; its QA and ARCH changes are built before a product's pin moves (S-BA-064). Three ODs against GEN are open:
  - OD-BA-10, a matching judge for the Analyst eval, needed only on S-BA-040's judge path;
  - OD-BA-11, the informed diagnostic run S-BA-040's validation needs;
  - OD-BA-12, the baseline and trigger for a same-format rebuild, needed only on S-BA-040's script path.

  *Depends on:* S-GEN-022, S-GEN-071, S-GEN-084, S-BA-006, S-BA-034, S-BA-047, S-BA-050, S-BA-054, S-BA-058, S-ARCH-017, S-QA-010, S-QA-011, S-DEVOPS-008.

### Experience code lists

- **S-BA-058** Code lists for the experience harvest (closes BA's part of OD-GEN-11). Each list is human-only (S-GEN-025) and versioned with its plugin: the reviewer/requirements and reviewer/ticket lists with their checklists in staff-review, the rest in staff-product `schemas/` (S-BA-011). A code is never renamed or reused; a retired code stays listed as retired. staff-product provides the defect-item kinds and the S-BA-014 question block as schemas, which every plugin whose agents post them consumes (S-GEN-022). Any other value counts as `other` (S-GEN-074).

  | S-GEN-074 source | BA codes |
  | --- | --- |
  | Reviewer finding | reviewer/requirements: checklist IDs RC-1 to RC-9 (S-BA-029); classification and severity as in S-BA-032. reviewer/ticket: checklist IDs TR-1 to TR-5, with the classifications and severities of S-BA-066 |
  | Failed required check | The reason codes below. The check's `report` job writes them (S-DEVOPS-020) |
  | Harness refusal | `ba.over_limit`: an output over a limit that depends on the run, which a schema alone can't express: requirements per PR or per whole review, questions per batch (S-BA-014, -049, -061), rules per PR at the effective stage or ceiling (S-BA-044). `ba.state_question_missing`: a state missing a posted question or one still to be asked again, or an escalation missing an unasked re-ask (S-BA-060). `ba.answer_unresolved`: an `answers_applied[]` entry whose `Q-n` has no answer in its comment, or whose `req` isn't the run's (S-BA-060). `ba.reask_unresolved`: a `reask_of` that names no unasked re-ask entry, or one already named (S-BA-060). `ba.key_invalid`: an added AC, question or assumption that fails the key check with a blocking code (S-BA-064). All five refuse the whole output, so the run ends `crashed` (S-GEN-029). Item fallbacks, where the run keeps its status: `ba.turn_schema`, an interviewer turn that fails the S-BA-055 schema, handled per S-BA-056; `ba.read_unverified`, a dropped coverage claim (S-BA-059). Every other refusal uses staff-core's common codes (S-SEC-003) |
  | Requirement-defect item | `kind` of S-BA-048, whichever role posts it. No need code |
  | Design request | None: no BA agent posts one. DEV owns the needs (S-DEV-046) |
  | Question | `kind`: `intent`, `scope`, `acceptance_criteria`, `rules`, `changes`, `terms`, `quality`, `permissions` or `priority` (S-BA-006, -014). No option codes. Block, labels and answer line are common to every role (S-BA-014). An answer line counts only in a comment posted after the question's comment, whose author the reader confirms is in `governance/operators.yml` (S-GEN-071, S-DEVOPS-061). Item reference, outcome, finality and which question a reused `Q-n` resolves to follow S-GEN-074 |

  - **Blocks:** every comment a BA agent posts, and the body of every ticket it opens, carries a machine-readable block that the write stage writes, never the model. It holds the run's `run_id` (S-DEVOPS-061), the posting `agent` and `area` (S-GEN-074; never in a read-stage schema), each question's S-BA-014 block, the S-BA-032 fields for findings, with finding IDs derived as S-BA-032 says, or as S-BA-069 says for reviewer/ticket, and each stage-1 draft as `{id}` (S-BA-042). A comment with requirement-defect items lists each as `{id, target, kind}`. A reviewer block adds its kept `read[]` (S-BA-059) and `not_compared[]` (S-BA-068), and reviewer/ticket's the fields that S-BA-067 adds; a planned or follow-up piece adds its `plan_ref` only to its question block or its PR's block (S-BA-062).
  - **Item IDs** (S-GEN-071; `docs/decisions.md`, 2026-12-10): the write stage numbers each item the next after the highest of its kind in earlier blocks on that ticket or PR, whichever role posted them: `D-n` for defect items (S-BA-048), `P-n` for drafts, one sequence with other roles' drafts (S-DEVOPS-014). Every role's write stage that posts S-BA-048 items does the same.
  - **Required-check reason codes** (S-BA-046, -051). A check that can't run reports `<check>.not_run`. The list marks as `signoff` (S-GEN-075) the expected flags a human signs off under G3: every AC-diff, product-core-diff, test-condition-diff and checklist-diff code, and the rule-diff codes except `rule.file_deleted`, which is always blocked. All other codes are failures.

    | Check | Codes |
    | --- | --- |
    | Schema (S-BA-006 to -008, -048) | `schema.invalid`, `schema.section_too_long` |
    | ID (S-BA-005) | `id.format`, `id.taken` |
    | Lifecycle (S-BA-009, -053, -064) | `lifecycle.no_transition`, `lifecycle.deleted`, `lifecycle.acs_mismatch` |
    | Trace, PR part (S-BA-021) | `trace.missing_id`, `trace.retired_id` |
    | Source-ref (S-BA-012) | `source.uncited`; `source.unknown_name` *(retired 2026-12-13, replaced by `key.unknown_entity`; its check was never built)* |
    | Key (S-BA-064) | `key.v1_added`, `key.unknown_entity`, `key.rule_uncited`; `key.entity_pending` (report-only, never a failure) |
    | Owner-field (S-BA-015) | `owner.uncited` |
    | Ready gate (S-BA-017 items 1–6) | `ready.check_failed`, `ready.blocking_open`, `ready.field_missing`, `ready.rule_untested`, `ready.no_review`, `ready.undisposed`, `ready.ac_unread` |
    | AC diff | `ac.removed`, `ac.loosened`, `ac.negative_removed`, `ac.quality_loosened`, `ac.permission_removed` |
    | Rule diff | `rule.retired_or_changed`, `rule.checks_shrunk`, `rule.check_not_citing`, `rule.file_deleted` |
    | Product-core diff | `core.loosened` |
    | Test-condition diff | `tc.removed`, `tc.loosened`, `tc.last_negative_removed` |
    | Source check | `sources.agent_write` |
    | Checklist diff (staff) | `checklist.rc_changed`, `checklist.tr_changed` |
    | Plan link (S-BA-051) | `plan.ref_missing`, `plan.ref_mixed`, `plan.ref_partial` |

  *Depends on:* S-GEN-022, S-GEN-025, S-GEN-029, S-GEN-071, S-GEN-074, S-SEC-003, S-BA-005 to S-BA-009, S-BA-011, S-BA-012, S-BA-014, S-BA-015, S-BA-017, S-BA-021, S-BA-029, S-BA-032, S-BA-037, S-BA-040, S-BA-042, S-BA-044, S-BA-046, S-BA-048, S-BA-049, S-BA-051, S-BA-053, S-BA-055, S-BA-056, S-BA-059 to S-BA-062, S-BA-064, S-BA-066 to S-BA-069, S-DEV-046, S-DEVOPS-014, S-DEVOPS-020, S-DEVOPS-025, S-DEVOPS-061, S-GEN-075.

### Open dependencies closed by this doc

| Open dependency | Closed by |
| --- | --- |
| OD-GEN-1 | S-BA-034 |
| OD-GEN-2 | S-BA-011, S-BA-035 |
| OD-GEN-3 | S-BA-040, S-BA-041 |
| OD-GEN-4 | S-BA-038 |
| OD-GEN-5 | S-BA-043, S-BA-044 |
| OD-GEN-6, OD-SEC-1 | S-BA-037 |
| OD-GEN-7 | S-BA-047, S-BA-054 |
| OD-GEN-8 (BA part) | S-BA-029 to S-BA-033; test conditions v1 in S-BA-048 and S-BA-050, confirmed by S-QA-010 |
| OD-GEN-9 | S-BA-046, S-BA-051 |
| OD-GEN-11 (BA part) | S-BA-058, with the codes in S-BA-014, -029, -032 and -048 |
| OD-GEN-13 (BA part) | S-BA-040 (Analyst, `analyst-interview`, knowledge drafting). reviewer/requirements uses GEN's default (GEN Assumptions item 30) |
| OD-GEN-14 (BA part) | Review scope and `read[]`: S-BA-059, with S-BA-018. Ready-gate coverage and the waiver: S-BA-017 item 6. State comment: S-BA-060. Limits, question batch, pieces, generated paths: S-BA-061, with S-BA-014 and -049. Planner on `ba:intake`: S-BA-062, with S-BA-034. Seam marks: S-BA-063 |
| OD-GEN-15 (BA part) | `reasked_from`: S-BA-014. Continued tickets on S-GEN-082's link, no carried answers: S-BA-060, with S-BA-036 and -058. 3 requirements per Analyst PR and 3 rules per rule PR: S-BA-037, -044, -049 and -061. No BA step waits on a seam check, so none keys on a step count (S-BA-062) |
| OD-GEN-17 (BA part) | `reviewer/ticket` checklist, codes, `read[]` ID kinds and cited IDs: S-BA-065 to -067, with the input in S-BA-068 and the blocker match in S-BA-069. Requirements compared with accepted designs: S-BA-029, -031, -059 and -068, with dispositions in S-BA-017. `D-n` items from the ticket writer: S-BA-048 |
| OD-DEVOPS-7 (BA part) | S-BA-062: start order, start rows, completion events, `plan_ref`. DEVOPS reads them in S-DEVOPS-017, -031, -064 and -065 (OD-BA-8, closed) |
| OD-TESTAB-1 (BA part) | S-BA-030 |
| OD-TESTAB-6 | S-BA-045 |
| OD-DATA-2 (BA part) | S-BA-028 |

Not addressed to BA: OD-GEN-10, OD-SEC-2, OD-DATA-1 and OD-TESTAB-2 to -5.

## Assumptions

Items 2, 3, 5–11, 15, 17 and 19 to 24 are reasonable defaults the designer made; item 20's common question block, item 21's item-ID rule, item 22's knowledge-drafting criterion, item 23's review scope, state comment, waiver rule, re-gating row, start order and values (2026-12-11), and item 24's uncarried answers, PR size and escalation re-asks (2026-12-12) are decisions. Items 1 and 14 are decisions. Items 4, 16 and 18 list the values the human accepted as starting values (`docs/decisions.md`, 2026-11-20). Item 12 lists the carried starting values. Item 13 is retired. Item 25 applies the key-vocabulary decisions (`docs/decisions.md`, 2026-12-13). Item 26 applies the five Analyst eval decisions (`docs/decisions.md`, 2026-12-14). Item 27 applies the ticket-review decisions (`docs/decisions.md`, 2026-12-16). No *(proposed)* item is open.

1. **Elicitation channel (decided, `docs/decisions.md`, 2026-11-20):** both channels. A live interview kicks off a new area, with its transcript saved as the source, and asynchronous batches on the ticket handle follow-ups and changes (S-BA-013 to S-BA-016, S-BA-055 to S-BA-057).
2. **Requirement storage:** one file per requirement in the product repo, with structured fields validated by schema and bounded prose sections. Markdown with YAML front matter is an example, not a requirement.
3. **Rule timing:** the registry describes the product as built, and declared rule changes merge after the implementing product PR (S-BA-023). That keeps contradiction detection anchored to current behaviour.
4. **Accepted values** *(starting value, `docs/decisions.md`, 2026-11-20)*:
   - elicitation: 7 questions per batch; 3 batches before escalation;
   - reviewer findings per comment: 7, carried from the legacy "top 5–7";
   - requirements per Analyst PR: 5, lowered to 3 by the PR-size decision (`docs/decisions.md`, 2026-12-12; item 24);
   - caps: Analyst $3 / 20 min, knowledge drafting $2 / 15 min;
   - Analyst eval row: 20 golden tasks, 10 promotion tasks, and the six thresholds in S-BA-040;
   - knowledge-drafting source bundles: at most 20 golden and at most 12 promotion;
   - escaped requirement defect rate: 30-day maturity window, last 20, demotion above 30%;
   - rule correction rate: 30-day maturity window, last 30; ≤10% to hold stage 2 for stage 3; >20% to demote;
   - questions per ready requirement: last 20;
   - trace completeness and rule coverage: nightly snapshots;
   - test-condition grace period: 14 days;
   - coverage gap: 30 days;
   - domain staleness: 12 months.
5. **Mapping legacy batch gating onto stages (S-BA-044):** the legacy one-rule-per-PR mode is stage 1 (one draft per rule), both before the promotion threshold and as the precision fallback. The fallback therefore uses the existing demotion ceiling (S-GEN-050). The cost is that the human re-promotes by hand. In exchange, no GEN change is needed.
6. **Knowledge-drafting eval tasks:** a task is one source bundle with its labelled rules, so the carried counts of 50 and 30 labelled rules are spread over bundles.
7. **staff-product `schemas/` and `checks/`:** these directories are added to the plugin layout. S-GEN-025 lists them as authored by nobody but the human.
8. **New IDs for meaning changes (S-BA-010):** this makes stale downstream citations detectable by script, at the cost of more retired IDs.
9. **Contradiction step 5** reads CI results instead of probing an environment, to stay within the $0.50 / 5 min reviewer cap.
10. **Test-condition authorship (S-BA-050):** the Analyst writes test conditions, and S-QA-010 keeps it that way. The Analyst already works in the requirement's path and context, and the human accepts the conditions by merging.
11. **Tracker:** it supports labels, webhooks and comment authorship, and CI can read comment authors. Any tracker with these features works.
12. **Carried starting values** (`docs/decisions.md`, 2026-11-20):
    - knowledge drafting: 50 golden and 30 promotion labelled rules, rule precision ≥80%, batches of up to 10 rules (lowered to 3 by the PR-size decision, `docs/decisions.md`, 2026-12-12; S-BA-044, item 24), live precision over the last 30 rules;
    - the reviewer/requirements row and caps (S-GEN-045, S-GEN-057).
13. *(Retired: the `KD_SINGLE_RULE` variable is replaced by the demotion-ceiling fallback in S-BA-044.)*
14. **Context budget (S-BA-052; decided, `docs/decisions.md`, 2026-11-20):** 15k tokens per pack, measured as chars/3.2. The cap for the part above the `## On-demand reference` header is (15k − measured shared/ tokens) × 3.2 (S-GEN-009). shared/'s closing sections are on demand (`docs/decisions.md`, 2026-11-20), so the shared/ figure counts only its decisions. BA keeps a margin of at least about 3.2k chars under the cap.

    Figures as of the last measurement (Dec 16, 2026, with the ticket review; shared/ as measured Dec 13, not edited since); the release gate re-measures and decides (S-BA-052, S-GEN-009). Method: each shared/ doc from its top to `## Assumptions`, this doc from its top to `## On-demand reference`, a section from its heading to the next heading; newlines included; tokens = chars / 3.2.
    - **shared/ (always-loaded part):** 15,176 chars (security 7,142, data residency 4,569, testability 3,465), about 4.74k tokens;
    - **cap:** 48,000 − 15,176 = 32,824 chars;
    - **always-loaded part:** 23,703 chars, about 12.15k tokens with shared/, 9,121 under the cap;
    - **reviewer/requirements pack** (plus the "Requirements checklist (reviewer/requirements)" section, S-BA-029 to -032 and -059, 5,907 chars): 29,610 chars, about 14.00k tokens with shared/, 3,214 under the cap. The comparison with designs was paid for by shortening S-BA-002, -029 to -032 and -059. The 3.2k margin holds with nothing to spare: nothing more may be added to this pack without an offset;
    - **reviewer/ticket pack** (plus the "Ticket checklist (reviewer/ticket)" section, S-BA-065 to -067, 5,852 chars): 29,555 chars, about 13.98k tokens with shared/, 3,269 under the cap. S-BA-068 and -069 bind base code and are in no pack;
    - **`analyst-interview` static part:** S-BA-007, -055, -056 and the "Key vocabulary" section (S-BA-064, about 9k chars, an estimate). That comes to about 14.6k chars, about 9.3k tokens with shared/, after round 46's S-BA-064 Known-limit rewording added about 170 chars (BA round 47). The release gate measures it before the v2 release ships (S-BA-052). The readback needs only S-BA-064's aspect table and readback bullet; if a session's injected inputs get tight, the pack is cut to those two.
15. **Check-emitted outcome records (S-BA-054):** the nightly BA check emits `check_outcome` records (S-GEN-031) through the recorder, which ingests CI job outputs (S-GEN-026). The `Staff-Run-Id` trailer, and how it is read, are common to every role (S-GEN-029).
16. **Round 4 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-20)*:
    - test-condition edit-rate window: last 20 (S-BA-047);
    - interview guide: at most 10 topics; session timebox: 60 min; interviewer caps: $5 and 75 min (S-BA-055, S-BA-038);
    - window for a `defect` revision entry after a confirmed defect item: 7 days (S-BA-054).
17. **Live interview mechanics (S-BA-055 to S-BA-057):**
    - **Sandbox:** the interviewer reuses the S-GEN-066 sandbox profile. The launch wrapper and the post-session hand-off take the eval runner's place, so the sandbox holds no tokens and can't write anything.
    - **Committing the transcript:** the human commits it. That gives a second redaction check by a person who was present, and it gives no agent a path to write unbounded free text.
    - **Redaction risk in Git:** the GEN reason in S-GEN-012 still applies. A missed redaction stays in Git history until the human rewrites it (S-DATA-008). The decision to save the transcript as the source accepts that risk, and the human's commit review mitigates it. The S-GEN-012 carve-out covers human-committed elicitation transcripts.
    - **Hosting:** S-GEN-004 allows interactive mode for `analyst-interview`. DevOps supplies the launch path (S-DEVOPS-025).
18. **Round 5 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-20)*: `analyst-interview` eval row: 12 golden sessions, guide-topic coverage ≥90%, and the three hard limits (asserted facts 0, speaker-tag integrity 100%, failed-redaction handling 100%) (S-BA-040).
19. **Withdrawn implementation (S-BA-023):** on a `withdrawn` S-DEV-044 event, the default is to flag the affected rules and never auto-retire them. A revert is often temporary, and retiring a rule that is correct again after a re-merge would break its citations (S-BA-010). The human retires a rule with `retired_reason: behaviour changed` when the withdrawal is final.
    - **Test identity:** `verifying_checks`, the stale-rule check and the S-BA-043 lane guard use test ID v1 (S-DEV-045) and the S-DEV-028 rename mapping. That gives BA and DEV one test identity, so a moved test is never counted as a lost check.
20. **Experience code lists (S-BA-058, which closes BA's part of OD-GEN-11, now closed in GEN):** no new number.
    - **Question kind** is the requirement field the answer settles, because the Analyst already holds S-BA-006, so no checklist has to be loaded to ask.
    - **Common question block (decided, `docs/decisions.md`, 2026-12-05):** one block, `a` always the recommendation, write-stage `Q-n` IDs and one answer line for every role (S-BA-014). The chosen-option code alone then shows whether the human took the recommendation.
    - **Strict answer form:** a label with added text counts as `free`, because the added text may change the answer.
    - **Severities** `blocker`, `major` and `minor` use the same names as reviewer/tests (S-QA-055). ARCH, DEV and DEVOPS use `major` and `minor`. Scales stay per checklist, and the report never compares severities across checklists (`docs/decisions.md`, 2026-12-05). `blocker` is tied to the readiness verdict.
    - **Refusals:** BA's only role-specific validations are the run-dependent limits and the live turn schema. The marker keeps a refused turn scorable without adding text to the transcript (S-BA-056). Re-asks need no count limit of their own: the timebox and caps already end the session, and the human sees the stall live.
    - **Finding IDs** are derived by the write stage, so a model can't break the dispositions (S-BA-006) or ready-gate item 5 (S-BA-017) with a non-derived ID.
21. **Verdict lines (S-GEN-071 as amended; `docs/decisions.md`, 2026-12-10):** no new number.
    - **Item IDs:** unique per ticket or PR, next after the highest of the kind, is decided (2026-12-10). `D-n`: S-GEN-071 lists it under S-BA-048, and the DEVOPS write stage already uses it. It can't be read as a rule ID (`R-` plus a zero-padded number), `Q-n`, `P-n` or a derived finding ID (S-BA-032).
    - **Draft items `P-n` (S-BA-042):** a label now judges a whole run, or an agent PR's own run, so one verdict per draft needs an item a line can name. BA reuses the drafts prefix of S-DEVOPS-014 as one sequence per ticket or PR, rather than adding a prefix.
    - **Human defect line (S-BA-048):** a label on a ticket judges an agent's run, and a verdict line resolves only to a staff block, so an item the human posted had no way left to be confirmed. The line counts as confirmed when posted, so defects the human finds still count toward the escaped-defect rate (S-BA-047).
    - **Lines only for defect items (S-BA-054):** a label judges a run's whole output and can't name one item; S-GEN-074 also joins items only by item reference.
    - **Short windows (S-BA-043):** S-GEN-032 now states one rule for every windowed rate or precision a trigger or switch uses (`docs/decisions.md`, 2026-12-10), so one defect among two mature requirements can't demote the Analyst. BA adds only that a short window never qualifies for stage 3.
    - **Rules reviewed (S-BA-047, -054):** counted from the rule files the agent's commits added or changed, so a closed rule PR (the strongest rejection) and a rule the human deletes from a PR both count as reviewed and not accepted. "Unchanged" is per rule file, so one edited rule in a batch PR doesn't count the others as edited.
    - **Nightly re-read (S-BA-054):** the recorder reads a line once, but the BA check reads it every night, so it drops any edited comment. A late edit can make the BA count differ from the ledger; the drop count shows it.
22. **Task success for pass^1 and pass^k (S-BA-040, OD-GEN-13; `docs/decisions.md`, 2026-12-10):** no new number or metric.
    - **Full match per task:** a gated rate's per-task criterion is that all of the task's own spec entries are matched, as the Developer's feature tasks need every held-out acceptance test (S-DEV-036). The thresholds below 100% stay thresholds on the pooled score.
    - **Set-level ratios left out:** the unsupported-AC rate and question precision are shares of everything the Analyst produced. They stay out, as in GEN's default, and still gate through the pooled score until the gating set of S-BA-040 applies (item 26).
    - **reviewer/requirements:** its row is GEN's (S-GEN-045, S-BA-033), so BA adds no task success of its own.
    - **Knowledge drafting (decided, `docs/decisions.md`, 2026-12-10):** its only gated metric, rule precision, is set-level, so GEN's default would leave hard limits only and its pass^k would show output validity alone. The decision applies the rule-precision match per bundle instead. "At least one rule" keeps an empty draft from succeeding. Recall against the labelled rules stays out, because a run that drafts fewer rules than the labelled set holds is not wrong for that reason, which is why recall doesn't gate.
23. **Work sizing, state and planning (S-BA-009, -017, -059 to -063; `docs/decisions.md`, 2026-12-11).** The review scope, the state comment and the waiver rule are decisions; the rest are designer defaults.
    - **Decided values** *(starting value, `docs/decisions.md`, 2026-12-11, auto-accepted recommendations)*:
      - `reviewer/requirements.reqs_per_review` = 1 requirement. In the first installation, ready-gate PRs #329 to #331 bundled requirements and got status-only reviews, and review-only PRs reading whole files then found 8 major findings. One requirement is the size seen read in full; the coverage record shows when more fit (S-GEN-079);
      - `analyst.state_bytes` = 30,000 bytes: 12% of the Analyst's 250,000-byte input cap, which leaves the rest for newer comments, repo files and drafts, and under GitHub's 65,536-character comment limit. A ticket with three full batches (21 questions), 50 applied decisions, 20 drafts and a full summary section comes to about 15 to 20 KB (an estimate);
      - the re-gating row of S-BA-009 and the start order of S-BA-062 are decisions of the same day.
    - **Re-gating PR (S-BA-009):** fixing those 8 findings took a ready → changed PR and a ready-gate PR per requirement, plus a closed attempt that edited a ready requirement in place and failed the lifecycle check. Under S-BA-059 each of the two PRs would now get a whole review; a re-gating PR gets one, and its merge stays the human's gate decision. Downstream roles see the same IDs either way, because a meaning change still retires the AC (S-BA-010). Only the in-between `changed` window on `main` is lost, and that path stays for when the human wants it.
    - **Analyst first on `ba:intake` (S-BA-062):** before its first run the ticket has no requirements, ACs or state, so a plan made first would measure only the intake's size and plan little past the first batch, at the cost of an approval round trip before any question. Rejected: the Analyst waits for approval; or waits except on a kickoff.
    - **Question batch completes when posted (S-BA-062; round 30 review):** the seam check and plan done count planned pieces (S-DEVOPS-065), and a batch opens no PR, so its completion has to be an event the plan job can see: its comment, carrying the `plan_ref`. Answers aren't the completion, because the router reads no answer lines or `blocks`. A step that starts before its answers arrive simply isn't eligible yet.
    - **Eligibility instead of "the next piece" (round 30 review):** a run started by one answer could take a piece still blocked by another, and use up an answer that unblocked a later piece. Starts with no work of their own therefore take the first eligible piece, and the Analyst starts on the answer that completes any batch and on any Analyst PR merge of the ticket. Starts whose trigger names work (a review, a defect, a ready-gate merge, a trace flag, `INT-n`, a seam follow-up) keep doing that work, because their piece isn't in the state's order or is already "PR open" (round 31 review). "Answered" counts a `free` outcome, because the human did answer, and the Analyst records what the line says; `ba:answered` covers the questions posted before it, as the human's explicit "go on". A run with nothing eligible ends before the read stage, so the extra starts cost a `measure` job and a fetch step, not a model run. A step started with a blocking question open would draft on open assumptions (S-BA-012), so it waits instead.
    - **Size check in the fetch step:** the router reads no answers, so it can't tell which piece is eligible. It measures every untaken entry and drops a start only when all are over (S-DEVOPS-064; DEVOPS Assumptions item 47), which never drops a start that could take a piece. Only the fetch step knows the eligible piece, so it measures that piece with the same generator before the model starts, and a start whose eligible piece is over ends `cap_hit` there.
    - **Base code builds the state (S-BA-060; round 30 review):** the write stage assigns `Q-n` and `P-n` and the harness owns `run_id`, so the model couldn't supply them; as in S-ARCH-058, base code takes them from the blocks, and the model supplies only what isn't in any block.
    - **Stage-1 drafts:** the operator's applying PR carries the `plan_ref`, as S-ARCH-041 and -057 do for ARCH, and DEVOPS reads it on merged operator PRs (S-DEVOPS-065; `docs/decisions.md`, 2026-12-12). The interim nightly finding `plan.stage1_unchecked` (S-BA-021, -062) is retired with OD-BA-8 (Dec 12, 2026): such a plan now advances and reaches its seam check, and one with all pieces complete that isn't done is already in S-DEVOPS-065's digest listing, so a BA listing would repeat it. The finding was never in S-BA-058's code lists, so nothing else retires.
    - **`plan_ref` only in the question block or PR block (S-BA-058, -062; OD-BA-8):** S-DEVOPS-065 completes a question batch only from its comment's question block and ignores `plan_ref` in state, draft and item blocks, so a copy there only invites misreading. The operator takes a stage-1 piece's `plan_ref` from the state's remaining work (S-BA-060).
    - **Pending drafts block a piece (S-BA-062; clean-up review round 1):** with no `plan_ref` in draft blocks, S-DEVOPS-065's covered check can't see a drafted BA piece, so an answer line, `ba:answered`, a replacing plan or a re-approval could re-draft it. The fetch step already fixes the piece, so it is the guard, at the cost of a fetch step per such start. A draft is released only by the merge of a PR carrying its piece's `plan_ref` or by a `rejected` verdict: a `confirmed` draft waits for that merge, and a `duplicate` or `unclear` one stays pending until the operator rejects it, so nothing is re-drafted without the human's say.
    - **Plan-link check (S-BA-051; clean-up review rounds 1 and 2):** without `plan.stage1_unchecked`, an acceptance PR that omits the `plan_ref` would leave the piece incomplete with no signal. The check follows S-ARCH-061 and S-DEV-050:
      - **Pending at check time:** the state can lag (a no-work start with nothing eligible posts none), so it only maps files to drafts and entries. Merges and verdicts are read live, so once the acceptance PR merges, later PRs on that requirement, the operator's ready-gate PR included, no longer match the draft.
      - **Scope:** it keys on pending drafts, not on every requirement of a planned entry, and blocks only PRs outside the agent branch prefixes and the Analyst's planned-piece PRs, which carry a `plan_ref` (S-BA-062). Other agent PRs (defect repairs, link repairs, test-condition PRs) can't carry one, so on them it only reports. It blocks human PRs too, since only an operator opens acceptance PRs. The fix for a human PR that touches a pending draft's requirement is never to borrow its `plan_ref`, which S-DEVOPS-065 would count as the piece: the operator commits the draft first, or rejects it (round 3).
      - **Codes:** `plan.ref_mixed` for a PR spanning two pieces and `plan.ref_missing` for an absent `plan_ref`, as ARCH and DEV split them; `plan.ref_partial` (ARCH's `plan_ref_partial`) for a PR carrying a piece's `plan_ref` without all its pending drafts, since its merge would complete the piece with drafts left behind.
      - **Left-out entries:** an entry is `moved` once the continuing ticket's first state carries it (S-GEN-082, Statuses), so the old ticket's copy is left out and the check reads the entry on the newest ticket, which it also reads. BA's pieces have no `withdrawn` status; an abandoned draft is released by `rejected`.
      - **Residual gap:** if the ID check makes the operator renumber a drafted requirement (S-BA-005), the file no longer matches its draft; the operator then rejects the draft or re-plans.
    - **No `next` event for ready-gate merges (S-BA-034, -062):** that merge already starts the test-condition PR as its own work (S-BA-050). A planned step it unblocks still gets its derived start (S-DEVOPS-065), and an unplanned piece is taken on the next answer or Analyst PR merge, the test-condition PR's included.
    - **Work found after approval (S-BA-060):** recorded as `waiting_plan` rather than dropped or taken unplanned, so it shows in the state and the plan stays the only source of planned work, as in S-ARCH-057.
    - **Continued tickets (S-BA-060):** the `continues` line keeps the link the human's own act, and S-GEN-082 now defines it once for every role (item 24). Counting batches across the chain stops a move from resetting S-BA-016's escalation.
    - **Where a PR run posts its state:** the PR's requirements name their intake ticket in `tracker`; a PR with none or several has no single ticket, as S-ARCH-058's runs with no ticket.
    - **Questions per batch enforced by refusal:** `ba.over_limit` refuses a batch over the limit, like the other run-dependent limits (S-BA-058); the overflow rule of S-BA-014 tells the model to stay within it.
    - **Whole files, not patches (S-BA-059):** the cause of the decision was reviews that saw only status lines, so the input code gives each in-scope requirement whole, and the router refuses a review whose requirement and rules don't fit, instead of cutting them. S-BA-068 says what "whole" leaves out: only rendered copies, retired ACs and old history. Designs may be left out, and are then named (item 27).
    - **Link repairs reviewed whole:** they change the `cites` of ACs present at the base, which the decision names, so they are reviewed whole and sized by the same limit. A new AC's cites are not a change, so draft PRs keep the `analyst.reqs_per_pr` limit. Their coverage isn't gated: the decision gates only the ready gate, and a link repair keeps the status (S-BA-053).
    - **Where `reqs_per_review` lives:** BA owns the checklist, and the Analyst's output check applies the same key to the PRs it opens, so its default sits with BA's other size limits in staff-product `schemas/`.
    - **`state_bytes` run-record field (S-BA-039):** size limits have no run-record measure by default (S-GEN-079); this one lets observed use show a state growing before a ticket hits the cap.
    - **Analyst input cap:** 250,000 bytes is the staff harness value as built. S-BA-061 names it for reference; the register reads it from the harness, and a change follows that source's path (S-GEN-079).
    - **No new marks, no generated paths (S-BA-061, -063):** BA's numbers, superseded constraints and citations are already schema fields, and none of its files is generated.
    - **Budget:** S-BA-059 sits in the reviewer pack. S-BA-028 (enforced by the harness) and S-BA-050 (retrieved on a ready-gate merge) moved on demand to keep the 3.2k margin (item 14).
24. **Cross-role follow-up (OD-GEN-15; `docs/decisions.md`, 2026-12-12, "continues", "PR size" and the re-asks at escalation).** Uncarried answers, PR size and the escalation's re-asks are decisions; the rest are designer defaults.
    - **3 requirements per Analyst PR (S-BA-049, -061):** one requirement is one file (S-BA-011), so it is one doc, and the decision's "about 3 docs" gives 3. Recent practice was one requirement per PR, for review attention; that is within 3, and a PR whose requirements are reviewed whole already holds `reqs_per_review` = 1. The output schema's cap changes with it, a staff-product schema change the operator merges (S-GEN-079).
    - **3 rules per rule PR (S-BA-037, -044, -061):** a rule file is one doc too (S-BA-008, one rule per file), so the same decision gives 3, replacing the carried 10 (item 12). Ten rules per review was never measured: knowledge drafting has opened no stage-2 PR yet. The human raises the value through its source when the coverage record and review rounds show more are read in full (S-GEN-079). The stage-1 fallback to one draft per rule is unchanged.
    - **Applied means merged, per question (S-BA-060):** an answer used only in an unmerged draft would be lost with the old ticket, so it is asked again, as ARCH does (S-ARCH-058). It costs the human one `Q-n a` line. Applied is judged per (answer comment, `Q-n`), the pair S-GEN-074 uses as the item reference, because one comment usually answers a whole batch, and a per-comment rule would skip the questions no merged requirement used. Without a valid old state the pair can't be shown, so every question is asked again: more lines for the human, never a lost question. The model names the `Q-n` and `REQ-n` in each `answers_applied[]` entry, because two questions of the same `kind` on one requirement can be answered in one comment; base code checks both, so a wrong pair fails the run rather than marking the wrong question applied.
    - **Re-asks matched by `key`:** replaced on Dec 13, 2026 by the model-named `reask_of` (item 25), because v2 keys are shared and old tickets hold v1 keys.
    - **Old answer as `a` set by the write stage (S-BA-060):** this follow-up's first draft refused a mismatch, but the model may not word an old option exactly, and a refusal fails the whole output and repeats on the next start. Setting the text in the write stage removes the risk. The fetch step still gives the model the old blocks and answers as data, so it can word the other options and `a` itself for a `free` or `ba:answered` answer, which has no option text to copy. That draft's refusal code was never released, so it is dropped rather than retired.
    - **Escalation carries the unasked re-asks (S-BA-016, -060; `docs/decisions.md`, 2026-12-12):** batches count across the chain, so a moved ticket may already be past S-BA-016's three. Posting the re-asks in the escalation gives each a `Q-n`, so an answer line or `ba:answered` can resolve it, and none is left without a way to close.
    - **Seam findings first (S-BA-060, -062):** a confirmed finding fixes merged work that later pieces build on, and follow-ups are never plan steps (S-GEN-081), so they come first and are never `waiting_plan`.
    - **Load signal:** re-asks count in questions per ready requirement (S-BA-047), because they are real human load. S-GEN-075 leaves them out of recommendation overrides.
25. **Key vocabulary (S-BA-007, -064, -040; `docs/decisions.md`, 2026-12-13, "key vocabulary").** The key's four parts, the fixed staff-level aspect list in place of the free attribute, "new and touched ACs only", the re-seed and "no LLM judge now" are the decision. Five more entries of the same day decide the 12-value list and its order, the comparison of `target_id` and `rule`, coverage per key with `needs_negative`, `reask_of`, and no in-place migration now. The rest are designer defaults.
    - **Why:** on the first product, 553 ACs used 29 entities but an almost unique `attribute` phrase each, so a seeder could not predict the Analyst's keys, and only the two metrics that don't depend on key wording met their thresholds. S-BA-007's name check was never built, and the glossary defines nouns only.
    - **Aspect list** *(starting value, `docs/decisions.md`, 2026-12-13)*: 12 values, the decision's nine examples plus `permission`, `state` and `quality`. `permission` and `state` are rule types (S-BA-008) and `permission` is a required field (S-BA-006); `quality` gives every AC of a quality requirement one aspect. No `other`: it would become the default and bring free wording back through the scenario.
    - **Aspect by cause, not by outcome (round 36 review):** the first table defined rows by what the `then` asserts, so the refused AC of a state-based rule was `refusal` and its allowed AC `edit`. Two writers would key them differently, and a `needs_negative` entry could never be matched. The cause rows now cover "allowed" and "refused" alike, every AC of one condition takes that condition's row, and `permission` applies only when another role would get a different outcome, since every `given` names some role. `refusal` keeps its decided name, though it also covers the allowed case. One worked example per row is in the table.
    - **`rule` under a `modify` change (round 36 review):** the modified rule's R-ID, because that is what the AC cites, what S-BA-017 item 4 reads and what the link repair re-points; half the golden set plants this case. A rule that becomes active later adds no `rule`, because a key change would retire the AC (S-BA-010).
    - **Pending entities on questions and open assumptions (round 36 review):** a refusal there would fail the first batch on an intake on every start, and a `terms` question could never be asked. Report-only keeps the unknown word visible without blocking. ACs stay strict.
    - **Rollout by pin (round 36 review):** a product only meets v2 keys when its pin moves, so the pin is the gate. S-QA-040's cited-value lint is a frozen-value guard and S-ARCH-060's nightly conflict check would raise false conflicts, so both wait; S-DEV-048 reads no AC key (it links from AC IDs and `cites`), so it needs no wait.
    - **Key check scans `requirements/**` only:** ARCH artifacts carry assumptions and questions in the S-BA-006 form with ARCH's own two-part key (`docs/decisions.md`, 2026-12-13, "Architect follow-up"); scanning them would fail them with `key.v1_added`.
    - **Replacement record in `revision` (S-BA-064):** S-BA-009 and -010 said the PR "lists the affected ACs" without a form, and QA's lint now pairs a retired AC with its replacement through that entry (S-QA-025). The field is decided (`docs/decisions.md`, 2026-12-13, "may BA add `acs`"), amending "no BA schema change" of the test engineer follow-up entry, which was about not adding `replaced_by` to ACs. It sits in the on-demand part. A missing or unreadable record, as on every entry from before the v2 release, makes the lint flag more, never less. A well-formed but wrong record would do the opposite, pairing a retired AC with the wrong replacement and letting a changed value pass, so the lifecycle check compares each new record with the PR's diff and fails a mismatch or a missing field (`lifecycle.acs_mismatch`), on human PRs too, because the operator commits stage-1 drafts. Existing entries are never back-filled, which also keeps `main`'s revision list a prefix of every later one.
    - **Reviewer question keys (round 36 review):** copied by the write stage from the blocked AC, so the reviewer pack needs no vocabulary and doesn't grow. Rejected: aspects per product (the seeder and the scorer would need each product's list), and the rule types alone (too coarse: most ACs would be `validation`).
    - **One `target_id`, in a fixed order:** a refused operation involves both an operation and an error. Without an order, two writers pick different ones. The most specific outcome comes first.
    - **`rule` in the key as well as in `cites`:** `cites` may hold several R-IDs and source refs, for values; the key names the one rule enforced. The key check ties the two.
    - **Entity vocabulary includes other live requirements' `terms`:** the glossary is patched only after implementation (S-BA-024), so a term a merged but unbuilt requirement introduced would otherwise be unknown to the next requirement.
    - **Check on every PR, by added ID:** at stage 1 the operator commits the drafts (S-BA-042), so an agent-only check would see none of them. Keying the check on added AC IDs is the whole migration rule, because S-BA-010 already gives a touched AC a new ID.
    - **Keys are no longer near-unique,** which three readers relied on:
      - **finding IDs (S-BA-032)** now derive from the AC ID. Two "contradicts" findings on ACs sharing a key and a cited rule would otherwise share one ID and one disposition, and pass ready-gate item 5 together. Cost: on a PR open at the switch, a re-review gives new finding IDs, and its "contradicts" findings are disposed again;
      - **seam numbers (S-BA-063)** are listed per AC ID, so two limits on one entity don't look like one number stated twice;
      - **re-asks (S-BA-060)** are named by the model with `reask_of`. The write stage sets option `a` from the paired old answer, so a wrong pairing would offer the wrong answer as the recommendation; a key match can't pair a v2 key with a v1 one at all. Base code only checks that the named entry is an unasked re-ask.
    - **Scoring (S-BA-040):**
      - **fields the entry sets must be equalled:** the entry sets `target_id` or `rule` only when the bundle holds the identifier, so leaving it out is the writer's miss. Decided (`docs/decisions.md`, 2026-12-13): the scorer compares both wherever the entry sets them, replacing "target_id is not compared" of 2026-12-12;
      - **several ACs on one entry:** allowed, because S-BA-007 itself asks for positive, negative and boundary ACs of one rule, and they share a key. The ambiguous case is the other direction, one output with several candidate entries and no exact one, and that is the miss S-GEN-041 names. Known limit: coverage is counted per key, so two planted behaviours with one key are one entry; `needs_negative` keeps the negative or boundary requirement scored;
      - **gap entries own their (`entity`, `aspect`) pair:** otherwise an AC for a known fact that left out its `rule` would be read as stating the gap, and count as an invented fact;
      - **aliases stay for entities only** (6 *(starting value, `docs/decisions.md`, 2026-12-13)*, the value the scorer was built with): a bundle's glossary may hold synonyms, while an aspect alias would bring soft matching back;
      - **near-miss counts** per field (`aspect`, `target_id`, `rule`) are the measure the decision's later judge fallback asks for ("only if many near-misses remain"), and show which field causes misses;
      - **questions without an `aspect`** match no gap and count against question precision, as scope and priority questions already did under v1; the eval seeds no such gap.
    - **Re-seed as a new baseline:** a v2 run against a v1 baseline would show the format change, not the skill. GEN now states it (S-GEN-036, -039; `docs/decisions.md`, 2026-12-13, "Key vocabulary, general follow-up", and the 2026-12-14 clarification): a format re-seed is a promotion-set rebuild with new seeds only, the runner refuses a run whose set and skill format versions differ, and only the merged skill version's complete run sets the new baseline.
    - **Interview readbacks:** the same aspect list with an unchecked entity, so the interviewer and the Analyst key a fact alike. Session scripts take the form at their next seeding; no session set is recorded as built in `docs/decisions.md`.
    - **No bulk re-key:** retiring live ACs only to change their key version would retire the tests and ADR cites that point at them (S-BA-010, -021). A one-time in-place migration is not planned now and is decided after the v2 eval results (`docs/decisions.md`, 2026-12-13).
26. **Staged scoring, gating set and validation (S-BA-040; `docs/decisions.md`, 2026-12-14: "Analyst eval scoring", "Analyst eval: which metrics gate", "staged scoring step 1", "Analyst eval validation, script path" and "Analyst eval validation: how does a same-format (v2) … rebuild").**
    - **What the human decided:**
      - the stages, and the checks the script keeps on the judge path;
      - the GEN change for the judge (OD-BA-10);
      - the gated and reported-only metrics, the three validation checks and their order;
      - the threshold re-set from the validated points;
      - the hold on thresholds and tuning;
      - the script path's validation set: the labels, agreement and labelled point come from the first complete run on the re-seeded set (`docs/decisions.md`, 2026-12-14, "Analyst eval validation, script path", auto-accepted recommendation);
      - the same-format rebuild goes to GEN as OD-BA-12, triggered by seeds a seeder defect made invalid, with new set IDs and the merged skill's baseline run. Until then, an operator-dispatched golden run of the merged skill stands in (`docs/decisions.md`, 2026-12-14, "Analyst eval validation: how does a same-format (v2) golden and promotion rebuild…", auto-accepted recommendation);
      - the labelled run: 49375269859, now. This overrides this item's first default, which was the first run after the seeder fix and a set rebuild. The human judges coverage by meaning, so the seeder's aspect defect doesn't affect the labels, and the re-seed waits for them.

      The rest are designer defaults.
    - **Evidence (the decisions' basis).** Totals supplied by the operator, no task content. They come from run 49375269859 (20 tasks: 18 completed, 2 outputs refused by the output check) and three re-scores of its saved outputs, with no new model runs. The re-scores ran in the eval runner on the eval-private outputs, and only totals, with no task ID, left it (S-GEN-065). No hidden output reached the operator, the orchestrator or the designer. The totals:
      - **Scored:** only declaration recall and the invented-fact rate met their thresholds, as under v1.
      - **Scale:** 97 expected behaviours and 38 planted gaps. The Analyst wrote 218 ACs and 113 questions and open assumptions (70 questions, 43 assumptions).
      - **Near misses:** `aspect` 90, `rule` 14, `target_id` 0. Ambiguous keys: 0.
      - **Aspect pairs (spec > output):** 191 over 77 distinct pairs. The largest are display>refusal 15, display>state 13, persistence>state 13, limit>refusal 11, limit>display 9, display>persistence 9, limit>persistence 8 and limit>state 7.
        - About a third follow a defect in the seeder prompt (staff `plugins/staff-meta/agents/seeder-analyst.md`). For an AC with no condition, its fallback offers only create, edit, delete, display and persistence, where S-BA-064 says "first row that fits, top to bottom".
        - Staff fixes it as an implementation bug, with a contract test. It is not decided here.
      - **Re-score with `aspect` ignored:** AC coverage 28% (27/97), gap recall 5% (2/38), question precision 3% (3/113), unsupported ACs 51%, invented facts 0%, and 140 ambiguous keys. The aspect is what tells apart entries that share an entity.
      - **Re-score with aspect groups:**
        - The groups are condition (permission, validation, limit, refusal), change (state, create, edit, delete) and output (display, persistence). Calculation and quality each stay alone.
        - Results: 31%, 24% and 14%, unsupported ACs 50%, and 62 ambiguous keys. Every key-matched threshold is still missed.
      - **Entity agreement:**
        - unmatched ACs whose entity the spec doesn't know: 1. Unmatched questions and assumptions with such an entity: 9;
        - missed behaviours whose entity no AC names: 34. Missed gaps whose entity no output names: 14;
        - missed gaps written only as ACs: 0.
    - **Reading:**
      - **Entity vocabulary is not the problem.**
      - **What remains:** aspect disagreement between two writers, and 34 behaviours and 14 gaps with no output under their entity. A script can't tell "not addressed" from "covered elsewhere" for these.
      - **Cap on entity-keyed scoring:** these cap any entity-keyed scoring of the run at 65% coverage (against a threshold of 80%) and 63% gap recall (against 70%). Key match mostly scores agreement with the seeder's structure.
    - **One reference breakdown (why two metrics are reported only):** a spec holds one breakdown of the intake. A correct requirement set may split or merge behaviours, file them under another entity, add derived, negative and boundary ACs, and ask about ambiguities the seeder didn't plant.
      - **Unsupported-AC rate:** counts that work as wrong under any matcher.
      - **Question precision:** 113 raised for 38 planted, so ≥50% would need the Analyst to ask little beyond the planted gaps.
      - **Fact-anchored metrics:** declaration recall (R-ID), the invented-fact rate (the planted fact is absent from the intake) and judged gap recall don't depend on the breakdown. Under key match the invented-fact rate is only a lower bound.
    - **"Until validation" in the table:** the decision says to validate first, then gate. So the switch to the gated set happens when the human re-sets the thresholds, and until then all six 2026-11-20 thresholds stay. No pass mark is set for any check; the human reads the points.
    - **Where each point comes from:**
      - **path choice:** the step-1 labels on run 49375269859 decide it, on both paths;
      - **script path** (`docs/decisions.md`, 2026-12-14, "Analyst eval validation, script path", decided): agreement and the labelled point are taken from the human's labels on the visible tasks of the first complete run on the re-seeded set. That run is the merged skill's baseline run there (OD-BA-12). Until OD-BA-12 closes, it is an operator-dispatched golden run of the merged skill. The informed and weakened runs use that set too. Until OD-BA-12 closes, the weakened run is read against that run's report by the human (designer default), because the runner has no baseline on the new sets to give a verdict against;
      - **judge path** (designer default): agreement is the judge's calibration agreement on the step-1 labels, and the labelled point is the human-labelled score on run 49375269859. The human labels by meaning, so the seeder's aspect defect doesn't affect either. The informed and weakened runs use the set the thresholds will gate: the current v2 set, or its re-seed if the human orders one.
    - **Cost** (S-GEN-070 worst case; estimates):
      - **weakened run:** one full golden run, 20 tasks at 2 or more runs per task (`docs/decisions.md`, 2026-12-13, "Analyst question-order fix"), within the Analyst's $3 cap per run (item 4). That is at most $120 at 2 runs;
      - **informed run:** the 14 visible tasks at 2 runs, at most $84;
      - **labels:** about 95 entries per labelled run. On the script path there are two labelled runs: step 1 and the re-seeded set.
    - **Informed run as an OD (OD-BA-11), not part of OD-BA-10:** it is needed on both paths, and OD-BA-10 is needed only on the judge path.
    - **Weakened run needs no GEN change:** a skill PR that never merges already sets nothing (S-GEN-036), and a golden run is no promotion attempt.
    - **Task success (Reliability):** per-task criteria follow the gated metrics, as the 2026-12-10 rule does, so "every behaviour matched" drops out until AC coverage gates again.
    - **What a label covers:** each expected behaviour and planted gap of the visible tasks, as S-GEN-041's visible-task verdicts already provide. No new review channel is added, and hidden tasks are never labelled.
    - **No number for "material share":** the human reads the labels when they are in. Choosing the judge path also means opening the GEN change (OD-BA-10), which is a decision in any case.
    - **Entity is not a judge filter:** in the first v2 run, 34 missed behaviours and 14 missed gaps had no output under their entity. A filter would keep every one of them a miss.
    - **The `target_id` and `rule` check stays scripted:** these are IDs both writers pick from the bundle, so a disagreement on them is a real one. This keeps the part of the 2026-12-13 comparison decision that the evidence doesn't question.
27. **Ticket review and designs at the ready gate (S-BA-017, -029, -031, -048, -059, -065 to -069; OD-GEN-17; `docs/decisions.md`, 2026-12-16).** What the review covers, that a blocker holds the start, and "what, never how" are decisions. The rest are designer defaults, with no new number: the limit of 7 findings is S-BA-032's.
    - **Blocker rule:** it follows the Developer's own stop rule (the same decisions), so the review stops a ticket only where the Developer would have had to stop, plus an AC that can't be met at all. A wrong blocker costs a fix run, a new review and an approval line; a missed one costs a Developer question, because the Developer still stops when it can't build. That is why doubt is `major`.
    - **TR-4 is advice:** a named solution doesn't stop a correct build, and the validator already refuses file names (S-GEN-084). Where it contradicts an accepted design, it is a TR-2 finding and can block.
    - **RC-4 extended, no RC-10:** a conflict with a design is a contradiction, so it reuses the "contradicts" class, the dispositions and ready-gate item 5.
    - **Constraints in the input, not retrieved (S-BA-068):** an ADR need not cite the requirement it constrains. In the first installation, ADR-041 rules out REQ-031/AC-004 without naming the requirement, so both reviews get every chosen-option constraint of the area and of `architecture/system/`.
    - **Sizes behind S-BA-068** (first installation, Dec 16, 2026, against the harness's 150,000-byte input cap, as built):
      - **constraints:** 170 in the chosen options of 39 accepted ADRs, 47,882 characters;
      - **interfaces:** one interface has 11 approved versions, and the latest alone is about 140,000 characters: 59 operations of about 900 characters at the median, and 75 schemas. So neither every version nor one whole version can be given;
      - **links:** 34 of the 59 operations name a requirement ID, and 55 name a requirement, ADR or rule ID. With requirement IDs alone, ranges expanded, 13 of 33 requirements match no operation. With the rules their live ACs cite and the accepted ADRs that name the requirement, 5 do, which look like epics or requirements with no API of their own (by title, not checked one by one);
      - **extracts,** linked operations with their schemas, for a whole requirement: typically 10,000 to 40,000 characters. REQ-029 has 11,885, REQ-031 26,161, REQ-026 41,823 and the largest, REQ-018, 62,438;
      - **requirement:** about 37% of a requirement file is the rendered copy and 10% is history. REQ-029, about 94,000 characters as a file, comes to at most about 50,000; REQ-018 to about 33,000 or less (estimates).
    - **Does it fit?** (estimates, before the cited rules; the operation list is measured on the latest version: 8,233 characters with the first sentence of each summary, 23,918 with full summaries)
      - **Ready gate:** REQ-029 comes to about 118,000 characters. REQ-018 comes to about 152,000, so it is over the cap even before its rules, and some requirement-linked operations give way. The part never left out is far below the cap in both.
      - **Ticket review:** the ticket, its ACs and the requirement's fields take about 25,000, and the list and extract at most 71,000. That leaves about 54,000 for rules, the chosen options of ADRs in scope and the other constraints. So only a ticket on the largest requirements should leave anything out, and requirement-linked operations go before any constraint.
    - **Order of what gives way (S-BA-068):** operations go before constraints, because they stay in the list and can be retrieved by name, while a missing constraint shows only as an ID, and both known misses were constraints. Low ADR numbers go first, because a newer design is the likelier one to have come after the requirement was written.
    - **No link from AC to operation is certain:** `target_id` often names a UI element or is absent (S-BA-064), and no ARCH decision makes a spec name requirement IDs. A requirement's ID in an operation's text doesn't say which AC it serves, and a rule that many ACs cite can link one of them to the wrong operation. So a link helps select text and doesn't prove that the right operation was compared. That is why the ticket review answers for every AC.
    - **One version per interface:** a newly approved version makes open ticket reviews outdated (S-GEN-085), unless it replaced the version the review read and the hash is equal (S-BA-068), at the cost of one review per waiting ticket.
    - **The gate doesn't check that designs were read (S-BA-017 item 6):** a review that couldn't hold every design must still count, so what was not compared is named for the human instead. The ticket review compares again before the build (S-GEN-085).
    - **Known limit, later designs:** S-GEN-085's scope holds only designs that the ticket names or that cite its ACs or requirements. Any other ADR accepted between the review and the start doesn't make the review outdated, though a review that runs after it does compare its constraints.
    - **No questions from the ticket review:** an answer on a ticket would change behaviour outside the requirement (S-BA-004). An open point goes back through a `D-n` item instead.
    - **Sets of cited IDs (S-BA-069):** matching on one ID would let the rejection of one blocker release another on the same AC. Replaced IDs are followed because a fix to an AC, a rule or an ADR gives it a new ID (S-BA-010, S-ARCH-012), so without that a returning blocker would look new.
    - **Known limit:** S-GEN-085 keeps a rejection while the cited source is unchanged. A later ticket text with a new problem under the same item and IDs would inherit it. The operator still approves that text (S-GEN-085).
    - **Later designs and the escaped-defect rate:** a confirmed item about a design accepted after the gate counts in S-BA-047, as the Architect's items already do. The operator weighs that when a demotion trigger fires.

## Open dependencies

- **OD-BA-1 (test engineer): closed by S-QA-007, -010, -025 and -028.**
  - **Test conditions v1** are confirmed, and authorship stays with the Analyst (S-QA-010).
  - **Citations:** tests cite AC and R-IDs in a form the trace check reads (S-QA-007).
  - **`changes`:** QA reads declared rule changes from the field (S-QA-010, -028).
  - **Retired IDs:** tests that cite a retired ID are re-pointed (S-QA-025).
  - **Ready ACs only:** QA triggers start only on ready ACs (S-QA-010).
- **OD-BA-2 (developer): closed by S-DEV-007, -009 and -044.** Product PRs declare the REQ and AC IDs they implement in a machine-readable field (S-DEV-009). The implementation status (S-DEV-044) triggers knowledge drafting (S-BA-023) and supplies a trace link. Developer triggers start only on ready ACs (S-DEV-007).
- **OD-BA-3 (architect, developer, test engineer): closed by S-ARCH-006, -015, -017, -029; S-DEV-007, -008, -017; S-QA-010, -011.** ADRs cite the REQ IDs they address, especially quality requirements. Architect and test engineer agents raise requirement problems as requirement-defect items (S-BA-048), not as free comments; the Developer asks the operator a question instead (S-DEV-008). These roles' triggers start only on ready ACs (S-BA-019).
  - **Architect part:** closed by S-ARCH-006, -015, -017 and -029.
  - **Developer part:** closed by S-DEV-007, -008 and -017.
  - **Test engineer part:** closed by S-QA-010 and -011.
- **OD-BA-4 (test engineer): closed by S-QA-031.** "The rule and the behaviour disagree" is the `qa:source-wrong` label on a failure item, or a `source-wrong <SI-n>` line on a suspected issue (S-QA-031), and the stale-rule check reads both (S-BA-025).
- **OD-BA-5 (DevOps): closed by S-DEVOPS-017, -020, -021, -024 and -029.**
  - tracker webhook routing to the BA workflows, with the event classes and the `operators.yml` actor check (S-BA-034): S-DEVOPS-017;
  - read-only tracker access for product CI, so the owner-field check can confirm comment authors (S-BA-015): S-DEVOPS-021;
  - a human-authored export job that delivers redacted production-derived content to an agent-readable location (S-BA-028): S-DEVOPS-029;
  - the BA checks running as required checks under OD-SEC-2 (S-BA-051): S-DEVOPS-020;
  - BA read stages in the `read` launcher variant: S-DEVOPS-024.
- **OD-BA-6 (DevOps): closed by S-DEVOPS-025**, with the `interactive` variant of S-DEVOPS-024. It covers the interactive launch path for `analyst-interview` (S-BA-055):
  - **launch wrapper:** a human-dispatched CI job outside the sandbox, holding only a short-lived per-job staff-product read token (S-SEC-008) that never reaches the sandbox. It runs the G6 preamble (switches, effective stage, cost cap) and stops on any failure. It fetches and redacts (S-BA-028) the guide, the product core and the intake, and publishes them as a single-session bundle for the sandbox. It checks that the bundle's injected inputs fit the budget left after the static part of the `analyst-interview` pack, and fails closed if they don't (S-GEN-009, S-BA-052). It emits the opening `agent_run` record through the recorder;
  - **sandbox:** S-GEN-066 token and egress limits, the model endpoint from `.staff/product.yml`, and placement per S-DATA-003;
  - **session harness:** tags speakers, enforces the interviewer turn schema, redacts every human turn, enforces the timebox and caps, and records per-turn timing events and a run record;
  - **post-session hand-off:** a human-dispatched CI job that completes the opening record and sends the timing events through the recorder (S-GEN-026, S-GEN-071), and delivers the redacted transcript to the human for commit.
- **OD-BA-7 (general strategy): closed by S-GEN-004.** S-GEN-004 now allows the human-launched interactive sandbox mode for `analyst-interview`, with the launch wrapper and hand-off of S-BA-055.
- **OD-BA-8 (DevOps): closed by S-DEVOPS-017, -031, -064 and -065** (DEVOPS rounds 32 and 33, Dec 12, 2026). What S-BA-034, -060 and -062 needed from the router, in DEVOPS's forms:
  - **routing:** operator answer lines and `verdict <finding_id>: confirmed` lines for a questions-phase seam finding reach the BA workflow (S-DEVOPS-017); the Analyst's start on an Analyst PR merge is a post-merge `next` event that BA's code lists for each ticket the merged PR's requirements name (S-DEVOPS-031);
  - **size check:** the router measures every remaining-work entry the state lists as not taken and drops a start only when all are over (S-DEVOPS-064; DEVOPS Assumptions item 47), not on "the first eligible piece", which it can't judge without reading answers. The fetch step's check (S-BA-062) stays the exact one. On a continued ticket the count adds the old question blocks and answers the fetch step adds for re-asks (S-BA-060);
  - **non-PR completion:** only the question block of a staff-product comment, the staff-app piece comment class, carries a completing `plan_ref`; a `plan_ref` in its state, draft or item blocks completes nothing (S-DEVOPS-017, -065);
  - **stage-1 pieces** (S-GEN-081; `docs/decisions.md`, 2026-12-12): the merged block of a PR whose author the reader confirms is in `governance/operators.yml` counts for advancing steps, the seam-check start, the seam extract and plan done, and the operator's `seam` dispatch starts `reviewer/seam` for a named plan (S-DEVOPS-017, -065);
  - **dependencies:** planned steps start on a dependency's completion, a question batch's included (S-DEVOPS-065, Advance).

  BA's interims until then are gone: the nightly finding `plan.stage1_unchecked` is retired (S-BA-021, -062), and the size-check note now states the router's form (Assumptions item 23).
- **OD-BA-9 (general strategy, architect, developer, test engineer, DevOps): closed by S-GEN-036, -038, -039, -041 and -067; S-ARCH-060; S-DEV-048; S-QA-025, -040 and -059; S-DEVOPS-020** (Dec 14, 2026). Follow-ups to key v2 (S-BA-007, -064; `docs/decisions.md`, 2026-12-13). Live v1 ACs are unaffected, but the test engineer's and architect's readers would misread the first v2 AC. Their changes are approved, not yet built, so S-BA-064's rollout order still holds a product's pin back until both are built.
  - **General: met by S-GEN-036, -038, -039, -041 and -067** (general round 62, Dec 14, 2026; `docs/decisions.md`, 2026-12-13, "Key vocabulary, general follow-up", two entries, and the 2026-12-14 clarifying entry).
    - **Ambiguity (S-GEN-041):** a key-matched output is ambiguous when it has not exactly one exact candidate among several; several outputs on one entry are not ambiguous.
    - **Format versions (S-GEN-036):** they are listed in the human-owned staff file `ops/eval-formats.yml`. The plugin manifest declares the version its skill writes, and the eval runner refuses a run whose set and skill versions differ, so a baseline never crosses key versions.
    - **New baseline (S-GEN-036):** every complete run on a version with no baseline yet is reported as "new baseline"; only the merged skill version's complete run sets it.
    - **Re-seed (S-GEN-039):** a format re-seed is a promotion-set rebuild, with new seeds only.
    - **Seeding (S-GEN-067):** the seeding agent writes Analyst specs in v2, and the one-key-per-entry rule is part of seed validity.
  - **Architect: met by S-ARCH-060, with S-ARCH-006, -049, -052 and -055** (ARCH round 26, Dec 13, 2026). The approved change is still to be built before a product's pin moves (S-BA-064, Rollout order). What was needed: S-ARCH-060's figures reused an AC's key as `entity.attribute`. A v2 key has no `attribute` and may be shared, so a figure from an AC is tied to it by the AC ID it already cites in `source`, and "one key means one quantity" no longer held for AC keys: the nightly conflict check would have flagged two boundary ACs that share a key. ARCH keeps its own two-part key for its assumptions, questions and figures (`docs/decisions.md`, 2026-12-13, "Architect follow-up"). **Now relied on:** S-ARCH-060 reads each rule's structured `condition` and expected values (S-BA-008) from the seam extract (S-BA-063), so a later change to either is checked against S-ARCH-060.
  - **Developer: met by S-DEV-048, with DEV Assumptions item 30** (DEV round 19, Dec 13, 2026; `docs/decisions.md`, 2026-12-13, "Key vocabulary, developer follow-up"). S-DEV-048 now links ACs only by their AC ID's requirement and the R-IDs in `cites`, and reads no AC key, so nothing has to be built before a pin moves. What was needed: it grouped ACs by `key.target_id`, and in v2 a refused operation's AC carries the error's ID, not the operation's, and many new ACs carry none.
  - **Test engineer: met by S-QA-025, -040 and -059** (QA round 24, Dec 13, 2026). What was needed: S-QA-040 matched a replacement AC's `then` entry "by `key`". A v2 key may be shared by several ACs of the requirement, so the match needed the AC named by the retiring revision. The approved change is still to be built before a product's pin moves (S-BA-064, Rollout order). BA's side is the `acs: {retired[], added[]}` field of the `revision` entry (S-BA-064, Replacement record).
  - **DevOps: met by S-DEVOPS-020** (DEVOPS rounds 34 to 36, Dec 13, 2026). The key check is a required check through a `since` registry row, added before a product's pin PR. The key and lifecycle checks read the merge base, and `key.entity_pending` is report-only. The guard against a forgotten row is S-GEN-022's "No shipped check without a row" (OD-DEVOPS-8, closed). Until a product's staff-core pin includes it, the human checks the row at the pin PR (S-DEVOPS-020).
- **OD-BA-10 (general strategy): open, needed only on the judge path of S-BA-040's staged scoring** (`docs/decisions.md`, 2026-12-14, "Analyst eval scoring"). If the human labels send the Analyst eval to the judge path, GEN must provide:
  - **S-GEN-041:** for a key-matched row that opts in, a calibrated judge's match is final on hidden and promotion tasks, in place of the script's. The script's own checks stay final. The judge returns only output IDs per entry, schema-validated, with no free text;
  - **S-GEN-042:** the judge may serve a matching rubric (does an output cover a spec entry) as well as quality rubrics, because a script can't decide this match. It is calibrated on human labels from visible tasks only;
  - **S-GEN-035:** task success for pass^1 and pass^k reads the judged matches.

  On the script path, this OD is withdrawn unmet.
- **OD-BA-11 (general strategy): open** (`docs/decisions.md`, 2026-12-14, "Analyst eval: which metrics gate"). S-BA-040's known-good check needs an informed diagnostic run. GEN must provide:
  - **the variant tasks:** the eval runner builds a variant of the visible tasks with each spec entry's corrected text written into the intake. Visible tasks only, so blinding is untouched (S-GEN-041);
  - **its standing:** the run sets no baseline, gets no regression verdict and is no promotion attempt (S-GEN-036, -038). The release gate ignores it (S-GEN-021), and its report and aggregate are labelled diagnostic (S-GEN-065), like the second-model comparison of S-GEN-036.

  Until GEN provides it, the known-good point can't be measured. Validation then stays incomplete, and the hold in S-BA-040 continues.
- **OD-BA-12 (general strategy): open, needed only on the script path of S-BA-040's staged scoring** (`docs/decisions.md`, 2026-12-14, "Analyst eval validation: how does a same-format (v2) golden and promotion rebuild…"). S-GEN-036 sets a baseline on new sets only for a spec format change, and S-GEN-038 and -039 name no trigger for a rebuild in the same format. GEN must provide:
  - **the trigger:** seeds made invalid by a seeder defect (S-GEN-067) trigger a rebuild of the golden and promotion sets in the same format. The promotion part follows S-GEN-038 and -039's rebuild rules;
  - **the baseline:** the rebuilt sets get new set IDs (S-GEN-065), and the runner runs the merged skill from staff `main` on them to set their baseline before any regression verdict, as S-GEN-036 does for a new format version. No verdict compares across sets.

  Until GEN provides it, the script path's labelled run is a golden run of the merged skill that the operator dispatches, and the human reads the weakened run against that run's report (S-BA-040). On the judge path, this OD is withdrawn unmet unless the human orders a re-seed there.

## Open questions

- [x] Secondary seeded defects in the S-GEN-045 row? Not now: the row stays as it is and is revisited after real reviewer results (`docs/decisions.md`, 2026-11-20).
- [x] Live sessions or asynchronous batches? Both: a live kickoff per new area, then asynchronous batches (`docs/decisions.md`, 2026-11-20; S-BA-055 to S-BA-057).
- [ ] When is a seeded mode for knowledge drafting worth its cost? Synthetic source bundles with planted rules would give its hidden set both guards (S-GEN-068).
- [x] Knowledge-drafting task success for pass^1 and pass^k (S-BA-040)? A bundle trial succeeds when it drafts at least one rule, every drafted rule matches a reference rule and no hard limit is breached (`docs/decisions.md`, 2026-12-10).
- [ ] Is the stage-1 demotion fallback for knowledge drafting (S-BA-044) too heavy in practice? If it is, GEN could add a per-agent batch ceiling to S-GEN-017, -026 and -069.
- [x] Start order on `ba:intake` (S-BA-062)? The Analyst starts first, and the planner plans from its first state (`docs/decisions.md`, 2026-12-11).
- [x] Edits to a ready requirement (S-BA-009)? A one-PR re-gating path, with the path through `changed` kept (`docs/decisions.md`, 2026-12-11).
- [x] Starting values (S-BA-061)? 1 requirement per whole review and a 30,000-byte state cap (`docs/decisions.md`, 2026-12-11).
- [x] The aspect list of S-BA-064? The 12 values in their pick order, as the starting value; revisited after the first v2 golden run's `aspect_near_miss` count (`docs/decisions.md`, 2026-12-13).
- [x] Does the scorer compare `target_id` and `rule` (S-BA-040)? Yes, wherever the spec entry sets them (`docs/decisions.md`, 2026-12-13).
- [x] Migrate live v1 keys in place now? No (`docs/decisions.md`, 2026-12-13).
- [ ] After S-BA-040's validation: is a one-time, human-approved re-key of live v1 keys, keeping AC IDs, worth doing? The 2026-12-13 decision defers it until after the v2 eval results, and under S-BA-040's hold those results don't count until the eval is validated.
- [x] Entity aliases per spec entry (S-BA-040)? Up to 6, the value the scorer was built with, as the starting value (`docs/decisions.md`, 2026-12-13).
- [x] Answers on an earlier ticket of a `continues` chain (S-BA-060): carried, or asked again? Asked again: one GEN-defined `continues` link, no carried answers, each re-asked question offering the old answer as its recommended option (`docs/decisions.md`, 2026-12-12; S-GEN-082).
- [x] How are the key-matched Analyst metrics scored, which of them gate, and how is the eval validated before its verdicts count (S-BA-040)? The scoring is a staged hybrid, starting from human labels on run 49375269859's visible tasks. The gate is limited to the fact-anchored metrics, after three validation checks, with the thresholds re-set by the human from the validated points. Until then the 2026-11-20 thresholds stay and no tuning is done (`docs/decisions.md`, 2026-12-14, five entries; S-BA-040, Assumptions item 26).
