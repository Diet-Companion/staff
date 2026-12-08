# DevOps Strategy (DEVOPS)

Updated Dec 8, 2026

## Purpose and scope

This doc covers two things. The first is the product's own delivery: pipelines, environments, IaC, deploys and monitors. The second is the staff platform that every other strategy depends on: event routing, tokens, sandboxes, required checks, environments and placement. DEVOPS is the last role strategy (`docs/decisions.md`, 2026-11-20). It is product-agnostic and stack-agnostic (S-GEN-002). The CI is GitHub Actions *(starting value)* (S-GEN-004), and other named tools are examples.

It honours the common set in S-GEN-064, plus S-SEC-006 and -007 in depth. GEN, shared/ and role decisions are referenced by ID, never restated.

The part from "On-demand reference" on is not always loaded. Each DEVOPS agent loads a pack (S-DEVOPS-016). The platform (S-DEVOPS-017 to -034, and -058 to -062) is built and run by the human and by human-authored jobs. Agents retrieve it per trigger. The table of closed open dependencies is at the end of the reference.

Markers: *(starting value)* means accepted in `docs/decisions.md`; the round-1 and round-2 values were accepted on 2026-11-21 (Assumptions items 1 and 15). *(proposed)* means awaiting confirmation, and none is open.

## Ownership and agents

- **S-DEVOPS-001** Ownership split:
  - **The human** merges every change (S-GEN-003). The human also owns:
    - secrets, the credential vault and its minting policies (S-DEVOPS-018), and rulesets;
    - environments that hold real data;
    - every production plan, apply, deploy, rollback and export run (S-DEVOPS-022);
    - `.staff/delivery.yml` (S-DEVOPS-004), and every change to the controls of S-SEC-006 and -007.

    All platform code is human-authored (S-GEN-025): staff `ops/**` and `.github/**`, and the product's `staff-*` workflows.
  - **Agents** draft product pipeline, IaC, environment, monitor and load-run changes, keep product CI healthy, bump pins, review pipeline artifacts, and raise questions and design requests.

  No DEVOPS agent holds a production, deploy or real-data credential, or touches production state (S-SEC-005, -008). *Depends on:* S-GEN-001, S-GEN-003, S-GEN-025, S-SEC-005, S-SEC-006, S-SEC-007, S-SEC-008, S-DEVOPS-004, S-DEVOPS-018, S-DEVOPS-022.
- **S-DEVOPS-002** Agents and checks in staff-engineering (S-GEN-014). Each agent is its own eval unit (S-GEN-030):
  - **DevOps:** drafts product pipelines, IaC, environment definitions and deploy steps, plus the monitors and load runs for the QAS that DEVOPS owns (S-DEVOPS-040). It raises design requests and questions.
  - **`ci-upkeep`:** bumps the pins of actions, container images, runner images and IaC providers through the package mirror, and fixes cache keys. It is separate from DevOps because its trigger (the pin report), its eval (scripted tasks) and its stage-3 lane all differ, as for `dev-upkeep` (S-DEV-002).
  - **`reviewer/pipeline`:** the `pipeline` artifact type of the shared reviewer. This doc owns its checklist (S-DEVOPS-047).

  **Checks and jobs, not agents:**
  - The platform (S-DEVOPS-017 to -034, and -058 to -062) and the DEVOPS checks (S-DEVOPS-042 to -046) are human-authored scripts and jobs, because they are the controls agents are measured against (G3, G4).
  - Flaky infrastructure is found by a script, the platform health job (S-DEVOPS-033). Only confirmed recurring failures reach DevOps. Test failures stay with QA's healer (S-QA-028).

  *Depends on:* S-GEN-014, S-GEN-020, S-GEN-030, S-DEV-002, S-QA-028, S-DEVOPS-033.
- **S-DEVOPS-003** Identities. DevOps and `ci-upkeep` run as staff-engineering, and `reviewer/pipeline` as staff-review (S-GEN-026). All three use the two-stage split (S-SEC-002) with the schemas in S-DEVOPS-013. Their branches are `agent/devops/*` and `agent/ci-upkeep/*`, under the prefix lint (S-ARCH-003). DevOps and `ci-upkeep` work in the `work` sandbox (S-DEVOPS-024).
  - **Fork rule (S-SEC-006):** a PR that changes any file under `pipelines` (S-DEVOPS-004) comes from the DEVOPS fork (S-DEVOPS-019). Only these two agents' write-stage tokens carry the workflow-file permission, and only on the fork.
  - Their other PRs come from upstream branches.

  *Depends on:* S-GEN-026, S-SEC-002, S-SEC-006, S-ARCH-003, S-DEVOPS-004, S-DEVOPS-013, S-DEVOPS-019, S-DEVOPS-024.

## Delivery map and path scope

- **S-DEVOPS-004** Delivery map (closes the artifact-path part of OD-GEN-2 for DEVOPS). The human declares it in `.staff/delivery.yml`, which is human-only like every `.staff/` file (S-GEN-025). Its schema ships in staff-engineering `schemas/`. Keys:
  - `pipelines`: product CI/CD workflow and composite-action globs. These never include the `staff-*` platform workflows (`.github/workflows/staff-*`, "Nobody" in S-GEN-025);
  - `build`: build definitions (for example Dockerfiles), each producing a digest (S-TESTAB-003);
  - `iac`: per stack, `{paths, tool, validate, plan, parser, environments}`;
  - `environments`: `ephemeral` (the template), `staging-equivalent` and `production`. Each has its IaC stack, its data source (`synthetic` for all but production) and its control-seam and correlation settings (S-DEVOPS-041);
  - `deploy_units`: each mapped to the CMP IDs whose `deployment.unit` it carries (S-ARCH-007);
  - `migrations`: the migration command per stack (S-DEVOPS-038);
  - `monitors` and `load`: the monitor format, the load tool and their commands;
  - `pin_tool`: the command that rewrites pins to digests (S-DEVOPS-049);
  - `fork`: the registered DEVOPS fork (S-DEVOPS-019);
  - `exports`: the production-derived sources the export job may read (S-DEVOPS-029).

  The interim `monitor_where` key is retired: S-ARCH-009 now carries `verification.where` (S-DEVOPS-040).

  `build` and `iac` globs must not overlap the paths of `.staff/code.yml` or `.staff/tests.yml` (S-DEV-004, S-QA-005). The delivery check fails closed on an overlapping map, and DEVOPS read stages refuse to run until the human fixes it.

  Product-contract paths: `delivery/environments/<env>/**`, `delivery/monitors/QAS-n.<ext>`, `delivery/load/QAS-n.<ext>`, plus the declared `iac`, `build` and `pipelines` globs. DEVOPS checks read the map from the base branch. Without an entry, a DEVOPS read stage fails closed and the digest lists the gap. The one exception is `devops:bootstrap` (S-DEVOPS-006). *Depends on:* S-GEN-017, S-GEN-025, S-GEN-063, S-TESTAB-003, S-ARCH-007, S-DEV-004, S-QA-005, S-DEVOPS-019, S-DEVOPS-029, S-DEVOPS-038, S-DEVOPS-040, S-DEVOPS-041, S-DEVOPS-049, OD-GEN-2.
- **S-DEVOPS-005** Path scope (closes the agent-scope part of OD-GEN-2 for DEVOPS). The scope lint (G2) enforces it by branch prefix and head repository. It fails a DEVOPS commit without a `Staff-Run-Id` trailer (S-GEN-029).

  | Agent | Writes | Never writes |
  | --- | --- | --- |
  | DevOps | `pipelines`, `build` and `iac` globs; `delivery/**` | `staff-*` workflows and other platform files; `.staff/**`; `.github/CODEOWNERS`; other roles' paths (S-DEV-004, S-QA-005), `qa/quarantine.yml` included; production state |
  | `ci-upkeep` | Pin and cache-key lines in `pipelines`, `build` and `iac` files | Everything else. A needed change beyond pins becomes a draft DevOps ticket |
  | `reviewer/pipeline` | No paths: comments, private reports and the label `devops:not-ready` | Any path |

  The lint fails a fork PR whose head repository isn't the registered fork, or whose head branch isn't `agent/devops/*` or `agent/ci-upkeep/*`. *Depends on:* S-GEN-020, S-GEN-025, S-GEN-029, S-ARCH-003, S-DEV-004, S-QA-005, S-DEVOPS-004, S-DEVOPS-019, OD-GEN-2.

## Triggers and human-owned items

- **S-DEVOPS-006** Triggers (closes OD-GEN-1 for DEVOPS). The event classes are those of S-BA-034, as the router realises them (S-DEVOPS-017). Everything else is dropped.

  | Agent | Starts when |
  | --- | --- |
  | DevOps | An operator applies `devops:change` to a ticket. The post-merge delivery check sees a merged ARCH change that accepts a component or changes its `deployment`, or that accepts a QAS with `verification: monitor`, owner DEVOPS (S-DEVOPS-040). The nightly delivery check finds a gap: a monitor-owned QAS without a definition for each place its `where` names (S-DEVOPS-040), a deploy unit without an environment entry, or an environment missing a seam that its components mark `provided` (S-ARCH-025). An operator ticks an infrastructure item's checkbox in the digest (S-DEVOPS-033). An operator answers where it waits, or reviews its PR. A required check fails on its own PR, for at most 3 fix-up runs per PR *(starting value, `docs/decisions.md`, 2026-11-21)*; after that the digest lists it. An operator dispatches `devops:bootstrap`: it drafts the `.staff/delivery.yml` entry as a comment for the human to commit |
  | `ci-upkeep` | A weekly run *(starting value)* when the pin report (S-DEVOPS-049) has new items. An operator dispatches `devops:upkeep` with a target, or reviews its PR |
  | `reviewer/pipeline` | A DevOps or `ci-upkeep` PR becomes ready for review, or its review is re-requested. An operator applies `devops:review` to a human PR that touches delivery paths |

  *Depends on:* S-GEN-005, S-BA-034, S-ARCH-007, S-ARCH-025, S-DEVOPS-017, S-DEVOPS-033, S-DEVOPS-040, S-DEVOPS-049, OD-GEN-1.
- **S-DEVOPS-007** Human-owned:
  - the labels `devops:change` and `devops:review`, accepted only from accounts in `governance/operators.yml` (S-GEN-071);
  - the dispatches `devops:upkeep` and `devops:bootstrap`. They are operator dispatches of `staff-router` only, which checks the triggering actor against `operators.yml` first and queues the start (S-DEVOPS-017). A label with either name starts nothing;
  - `.staff/delivery.yml`;
  - sign-offs on flagged diffs and on `devops:dependency` PRs, in the S-ARCH-053 form;
  - answers to DEVOPS questions, counted as in S-BA-015;
  - approvals in the human-gated environments (S-DEVOPS-022).

  No DEVOPS agent applies or removes these labels or any `verdict:*` label (G12), and none dispatches a workflow. *Depends on:* S-GEN-020, S-GEN-071, S-BA-015, S-ARCH-053, S-DEVOPS-017, S-DEVOPS-022.
- **S-DEVOPS-008** Problems go back, never into infrastructure:
  - A QAS whose `measure` no monitor or load run can observe, or a deploy unit with no component, becomes a design request in the S-DEV-008 form, with `need: deployment` or `testability`.
  - A requirement problem becomes a requirement-defect item (S-BA-048).
  - A request that would weaken a control of S-SEC-006 or -007 becomes a question in the S-BA-014 form, never a PR.
  - A suspected vulnerability becomes a private report (S-SEC-011).

  Silence never decides. *Depends on:* S-SEC-006, S-SEC-007, S-SEC-011, S-BA-014, S-BA-048, S-DEV-008.

## PR contract and safety

- **S-DEVOPS-009** PR block and contract check. Every DevOps and `ci-upkeep` PR opens with its decision summary (S-DEVOPS-015), then a block in the delivery-PR schema (staff-engineering `schemas/`):
  - `kind`: `pipeline`, `iac`, `environment`, `monitor`, `load` or `upkeep`, plus `ticket`;
  - `cites[]`: QAS-n, CMP-n, ADR-n/C-k or IF versions;
  - `environments[]` touched, and `plan_refs[]` to the test-environment plans (S-DEVOPS-037);
  - `pins[] {name, from, to, signoff_ref}`, and `flags[] {flag_id, reason}`.

  The contract check fails a PR that has no summary or a schema-invalid block, has a prose field over 2,000 characters (S-SEC-002), targets a base other than `main`, covers more than one ticket, or changes more than 500 lines *(starting value)*, not counting lockfiles and plan output. ACs that DevOps work delivers are declared with an operator `implemented_acs[]` comment (S-DEV-044). *Depends on:* S-GEN-022, S-SEC-002, S-DEV-044, S-DEVOPS-015, S-DEVOPS-037.
- **S-DEVOPS-010** Safety, DEVOPS's share of G3:
  - Never remove, skip or neutralise a required check, widen `permissions:`, egress or a secret's reach, or loosen an IaC safeguard to make output pass. The diff checks (S-DEVOPS-042 to -044) flag or block each case, and every flag needs a sign-off.
  - Never plan, apply or deploy against production, and never read production state (S-DEVOPS-012, -037).
  - DevOps and `ci-upkeep` stay at stage 1 until every artifact type they change has its check (S-GEN-051).

  *Depends on:* S-GEN-020, S-GEN-051, S-SEC-006, S-SEC-007, S-DEVOPS-012, S-DEVOPS-037, S-DEVOPS-042, S-DEVOPS-043, S-DEVOPS-044.
- **S-DEVOPS-011** Cited thresholds are frozen, a local rule in the spirit of S-QA-009. Every monitor or load definition carries `cites: QAS-n`, and its threshold equals the QAS `measure`, unit included. The threshold changes only when the QAS is replaced (S-ARCH-012). The monitor check enforces it (S-DEVOPS-044). *Depends on:* S-ARCH-009, S-ARCH-012, S-QA-009, S-DEVOPS-044.
- **S-DEVOPS-012** Data boundary:
  - DEVOPS fetch steps and read stages apply the read-time redaction of S-BA-028 to every tracker and connector fetch.
  - DEVOPS agents never read production systems, state, logs or telemetry. Production monitor values reach only the human (S-DEVOPS-040).

  So OD-DATA-2 needs no DEVOPS part. *Depends on:* S-DATA-004, S-BA-028, S-DEVOPS-040.

## Schemas, output and load

- **S-DEVOPS-013** Read-stage schemas and write actions (closes OD-GEN-6 and OD-SEC-1 for DEVOPS). Prose fields hold at most 2,000 characters (S-SEC-002). `files[]` is derived from the workspace diff and passed in full, in ordered chunks, with the parse, scope and secret checks of S-DEV-021.

  | Agent | Read-stage output | Allowed write actions |
  | --- | --- | --- |
  | DevOps | `pr` (S-DEVOPS-009); `decision_summary`; `files[]` (harness-derived); `design_requests[]` (S-DEV-008 form); `defect_items[]` (S-BA-048); `questions[]` (S-BA-014 form); `assumptions[]`; `private_reports[]`; `delivery_map` (`devops:bootstrap` only); `source_refs[]` | Stage 1: comments as in S-DEVOPS-014, design requests, defect items, questions and private reports. Stage 2 adds: a branch and PR (S-DEVOPS-003), pushes to it, comments on its own PRs, and the labels `agent` and `devops:dependency` |
  | `ci-upkeep` | `pr`; `decision_summary`; `files[]`; `tool_runs[] {tool_id, version, paths[]}`; `handoffs[]` (draft DevOps tickets); `source_refs[]` | Stage 1: comments as in S-DEVOPS-014 and draft tickets. Stage 2 adds: a branch and PR, pushes to it, comments on its own PRs, and the labels `agent` and `devops:dependency` |
  | `reviewer/pipeline` | `target`; `reviewed_sha`; `verdict`; `findings[] {finding_id, checklist_id, severity, location, text, suggestion, cited_ids, classification}`; `questions[]`; `private_reports[]` | One comment per run, the label `devops:not-ready`, and private reports |

  A stage-1 draft or a push needs the `work` sandbox to show, for each kind it touches, that the change validates, its test-environment plan succeeds, and a changed pipeline passes its emulated run (S-DEVOPS-024).

  **Comment blocks:** the write stage, never the model, writes the machine-readable block of every comment a DEVOPS agent posts, the reviewer's included. It holds `run_id`, `agent` and `area`, which no read-stage schema carries, and questions in S-BA-014's common block (S-GEN-074). *Depends on:* S-GEN-074, S-SEC-002, S-SEC-003, S-SEC-011, S-BA-014, S-BA-048, S-DEV-008, S-DEV-021, S-DEVOPS-003, S-DEVOPS-009, S-DEVOPS-014, S-DEVOPS-024.
- **S-DEVOPS-014** Stage-1 output (comment and draft only, S-GEN-052). There is one comment per drafted PR, with the rendered decision summary, the full patch and the test-environment plan as CI artifacts (S-DATA-003). So each draft gets its own verdict (S-GEN-071). DevOps comments on the ticket. `ci-upkeep` posts one comment per pin group per run on one draft upkeep ticket per week, so each group gets its own verdict. Every comment carries its `run_id` in its machine-readable block (S-DEV-039). `verdict:confirmed` means the draft would merge as is. *Depends on:* S-GEN-052, S-GEN-071, S-DATA-003, S-DEV-039.
- **S-DEVOPS-015** Load (S-GEN-061, S-GEN-073):
  - DEVOPS PRs count toward the working-agent cap. At most 2 DevOps PRs await review at a time *(starting value)*. `ci-upkeep` opens at most 1 scheduled PR per week *(starting value)*. Fix-up pushes are not new PRs. Fork-PR runs awaiting the human's approval (S-SEC-006), and jobs waiting on an approval in a human-gated environment (S-DEVOPS-022), are listed in the digest as load.
  - **Overlap:** a run whose paths overlap an open agent PR waits, as in S-DEV-024, and the digest lists the wait.
  - Questions, design requests, infrastructure items and reviewer comments reach the human through the digest, one item per ticket or check.
  - **Decision summary**, first in every DEVOPS PR: cited IDs; flagged diffs; net changes to permissions, egress, secrets and environment bindings; pins with their sign-off refs; the plan summary per stack (adds, changes, destroys); the environments touched; the reviewer's verdict, the commit it reviewed and its open findings.

  *Depends on:* S-GEN-060, S-GEN-061, S-GEN-063, S-GEN-073, S-SEC-006, S-DEV-024, S-DEVOPS-022.
- **S-DEVOPS-016** Packs and retrieval (S-GEN-009, `docs/decisions.md`, 2026-11-20). Each DEVOPS agent loads its pack: the always-loaded part plus its own on-demand sections, as in S-QA-020. The packaging check (S-GEN-021) measures each pack with the always-loaded shared/ part, at chars/3.2, against 15k. The figures are in Assumptions item 2.

  | Pack | Own sections |
  | --- | --- |
  | DevOps | Product delivery (S-DEVOPS-035 to -041) |
  | `ci-upkeep` | Upkeep (S-DEVOPS-049) |
  | `reviewer/pipeline` | DEVOPS checks (S-DEVOPS-042 to -046); pipeline checklist (S-DEVOPS-047, -048) |

  Context, in addition to the always-loaded set in S-GEN-009:

  | Agent | Always loaded | Retrieved on demand |
  | --- | --- | --- |
  | DevOps | Product core; the `.staff/delivery.yml` entry; the delivery-PR schema; own learnings | The ticket; cited QAS, components and ADRs; pipeline, build, IaC and environment files; plan and emulated-run output; the pin report; check outputs; the decisions below |
  | `ci-upkeep` | The `.staff/delivery.yml` entry; own learnings | The pin report and approved-pin index; release notes (untrusted); the pinned files |
  | `reviewer/pipeline` | Its checklist (in its pack); the `.staff/delivery.yml` entry | The diff and PR block; plan summaries; check outputs; cited QAS, components and ADRs; the decisions below |

  The fetch step adds the other moved decisions an agent acts on, per trigger:

  | Agent and trigger | Retrieves |
  | --- | --- |
  | DevOps: pipeline work | S-DEVOPS-018 (credentials), -020 (check jobs), -022 (environments), -023 (runner pools), -042 to -046 (checks), -049 (approved pins) |
  | DevOps: IaC or environment work, an ARCH change or a gap finding | S-DEVOPS-026, -027 (environments), -028 (placement), -043, -044, -046 |
  | DevOps: a confirmed infrastructure item | S-DEVOPS-023, -033 (signatures), -042 |
  | DevOps: an answer, review or check failure on its PR | S-DEVOPS-042 to -046; the S-ARCH-053 sign-off form |
  | DevOps: `devops:bootstrap` | S-DEVOPS-028, -034 (bootstrap order), -052 (prerequisites) |
  | `ci-upkeep`: any run | S-DEVOPS-042, -046, -054 (lane class) |
  | `reviewer/pipeline`: any run | S-DEVOPS-018, -020, -022, -023, -026, -028, -035 to -038, -041 |

  If a pack goes over, more sections move (S-GEN-048). *Depends on:* S-GEN-009, S-GEN-021, S-GEN-048, S-QA-020.

## On-demand reference

### Platform: shared pieces

Each piece is defined once here. The closure table maps every role's request to it.

- **S-DEVOPS-017** Event router, with actor checks (S-BA-034's event classes, for every role). Each repo has one router: a human-authored `staff-router` workflow.
  - **Sources, base-context triggers only:** issue, comment, label and review events; `pull_request_target` for PR metadata only, never checking out PR code; pushes to `main`; schedules; `workflow_run`, filtered in the trigger to the event workflows the routing table lists; and `workflow_dispatch`. It never uses `pull_request`. The trigger filter matches workflow names, so it only cuts load: the provenance check below still decides. A tracker without native code-host events is polled every 5 min *(starting value, `docs/decisions.md`, 2026-11-21)*, with the read-only tracker credential (S-DEVOPS-021), by the scheduled router run that also sweeps the queue (Queue below). No inbound endpoint and no long-lived token sit in the tracker.
  - **Classes:** each event's class is decided only from its authenticated actor and event metadata, never from body text:
    - **Operator event:** the actor's account ID is in `governance/operators.yml`, read from the pinned staff-core (S-GEN-071).
    - **Operator dispatch:** a `workflow_dispatch` by an operator.
      - **Agent starts** are dispatches of `staff-router` itself, with the kind and target as inputs. Examples are `devops:bootstrap` and `devops:upkeep`, and other roles' dispatches such as `dev:upkeep` and `arch:bootstrap`. The router checks the triggering actor against `operators.yml` first, then takes and queues the event like any other (Queue below), with `event_id` = a hash of the dispatch run's ID.
      - **Direct dispatch** stays only for non-agent workflows that use no concurrency group: the interview launch and hand-off (S-DEVOPS-025), the harvest (S-DEVOPS-061) and the ledger move (S-DEVOPS-062). Each checks its triggering actor against `operators.yml` before any other step, and stops and records the drop otherwise.
    - **Staff-app PR event:** the actor is a staff app identity (S-GEN-026), by account ID from the identity list (S-DEVOPS-021), and the event is a PR becoming ready or a review re-request. It may start only the `reviewer/<type>` whose paths the PR touches.
    - **Check or schedule event:** a schedule, or a `workflow_run` that passes the provenance check below. Scheduled agent runs, such as `arch-upkeep`, `dev-upkeep` and `ci-upkeep`, are router schedule events. The router's own schedules start them, with `event_id` = a hash of the router run's ID, so they join the queue.
  - **Provenance check** for every `workflow_run`. The router verifies the triggering run's workflow path, which must be a protected source (an org-ruleset required-workflow path, or a `staff-*` file at the base ref, S-DEVOPS-020), plus its repository, event, `head_repository` and `head_branch`. It never matches by workflow `name:`.
    - **Event artifacts** (S-ARCH-054, S-DEV-044, S-QA-041) are accepted only from event workflows that have no `run` job, so no PR code ran in the run that published them.
    - **PR-context checks:** the target PR comes from the triggering run's PR number and head SHA, read through the code-host API, never from the artifact.
  - **Everything else** is dropped (`class` or `actor` below).
  - **Start mechanism:** the router run calls each target as a reusable workflow, one conditional job per target, so it needs no dispatch token and no new identity. The target's own trust levels mint their credentials (S-DEVOPS-018).
  - **Routing table:** label prefixes (`ba:*`, `arch:*`, `dev:*`, `qa:*`, `devops:*`) and events map to role workflows, as the role trigger tables set (S-BA-034, S-ARCH-034, S-DEV-006, S-QA-013, S-DEVOPS-006). `verdict:*` events and digest edits go to the recorder's `record` job (S-DEVOPS-060), which applies its own actor check, and to the label-strip job (S-GEN-071). An operator verdict or digest checkbox that a role's trigger table names also starts that agent. The table is human-authored in staff `ops/` and shipped with staff-core, like `operators.yml`.
  - **Payload:** only `{event_class, kind, actor_id, target_ref, event_id}`. Targets re-read content through their fetch step. `event_id` is an opaque hash: of the source and the code host's or tracker's own event ID, or of the dispatch or schedule run's ID (Classes). So every delivery of one event has the same `event_id`. Every target still runs its G6 preamble, and an agent target its area's concurrency group (S-GEN-060).
  - **Queue (S-GEN-060), kept in run history.** The router holds no mutable state and uses no concurrency group: it is the queue, and nothing starts it through itself. Concurrent router runs therefore lose nothing.
    - **Order of work:** each router run first applies the class, actor and provenance checks, which read no history. A drop there (`class` or `actor`) is recorded at once, with no duplicate check. A target with no concurrency group, such as the `record` job, the label strip or the comment-triggered implementation check, starts at once too. Only an event for an agent target reads the queue.
    - **Dispositions:** every event gets one no-op disposition job, whose name carries the `event_id` and the disposition. The dispositions are:
      - `start`: a call job follows. It needs the disposition job, calls the target (Start mechanism), and carries the `event_id` in its own name and in its called jobs' names. An agent target's concurrency group is on the call job;
      - `wait`: the event joins the waiting set;
      - `drop`, with a reason: `class`, `actor`, `duplicate`, `closed` or `expired`.

      A run **takes** an event when its `start` or `wait` job succeeds. Every run that takes an event keeps the event's payload in its own CI artifact, which no later run overwrites. A batch of events, from a poll or a sweep, is a matrix from a job output. Each run handles at most 100 events *(starting value, `docs/decisions.md`, 2026-12-05; Assumptions item 34)*. A poll that reaches the cap keeps its cursor at the last event it recorded.
    - **Handled** means started: the event's call job has run its first step, as the jobs API shows. A started job is never cancelled (S-GEN-060).
    - **Waiting set:** the events taken, minus those whose call job started, minus those dropped as `closed` or `expired`. A `class`, `actor` or `duplicate` drop belongs to a delivery that took nothing, so it never enters the set.
    - **Sweep snapshot:** each sweep derives the waiting set by scanning router runs from the scan floor. It publishes the result as an immutable per-run artifact, holding:
      - the waiting events, each with the run that first took it and the take time;
      - the pending call jobs per group;
      - the router runs whose disposition jobs hadn't all finished when it read history;
      - its read time and the new scan floor.
    - **Scan floor:** the earliest of three times: the oldest waiting take, the creation time of the oldest router run that hadn't finished its disposition jobs at the read, and the read time minus 10 min *(starting value, `docs/decisions.md`, 2026-12-05; Assumptions item 34)*. The 10 min cover runs that the code host lists late. Each sweep scans from the earlier of the last successful sweep's floor and the start of the last successful poll.
    - **New agent events:** the run reads the latest snapshot, then re-reads the runs and call jobs that the snapshot lists as unfinished or pending. It then reads only the router runs created since the snapshot's read time minus the 10 min.
      - A delivery is a `duplicate` when a run in this view already took or dropped its `event_id`.
      - Otherwise the router records `start` only when the target's group has no pending call job, and no older waiting event in that group. If either exists, it records `wait`.
    - **Sweep:** a scheduled router run every 5 min *(starting value, `docs/decisions.md`, 2026-12-05)*, after its poll:
      - it drops as `closed` each waiting event that has no pending call job and whose trigger item has since closed, checked through the reader (S-DEVOPS-021);
      - it drops as `expired` a waiting event that has no pending call job and whose payload artifact is past its retention;
      - it re-dispatches the remaining waiting events, oldest first, at most one into each group that has no pending call job. Each re-dispatch is a `start` with the original `event_id`, and the payload read from the artifact of the run that first took the event. Duplicate checks never apply to a re-dispatch;
      - it records each router run since the floor that finished without a disposition for its event, once, as an `ops_event` keyed by that run's ID. The digest lists these runs with their trigger reference, because a native event that lost its run isn't delivered again;
      - its marker job needs only the snapshot job, never the call jobs. It names the waiting count and the take time of the oldest waiting event. The digest takes the waiting count and the oldest age from the latest marker (S-GEN-063).
    - **Success is per job:** a successful sweep is one whose snapshot and marker jobs succeeded. A successful poll is one whose cursor job succeeded. The cursor job needs every disposition job of its batch, but not the call jobs. The next poll starts from the cursor of the last successful poll.
    - **API reads** use the `router` level's read-only installation token (S-DEVOPS-018). The budget is in Assumptions item 33.
    - **One start per event:** two router runs can start the same event, for example overlapping sweeps or polls. The group runs them one after the other. Each routed agent workflow runs a duplicate step once per routed start, in its first job after the G6 preamble. It ends this start as a no-op `duplicate` when the jobs API shows an earlier routed start of the same `event_id`: a call job for it in another router run, a sweep's re-dispatch included, that started before this one. It never compares against sibling jobs of the same start, so a start that runs several jobs, such as the `arch:bootstrap` matrix (S-ARCH-034), never ends its own later jobs.
    - **Drops** are recorded through the recorder as `ops_event` records (S-GEN-031), keyed by (`event_id`, reason), so each drop counts once even if two runs record it. The digest lists them.

  *Depends on:* S-GEN-026, S-GEN-031, S-GEN-060, S-GEN-063, S-GEN-071, S-BA-034, S-ARCH-034, S-ARCH-054, S-DEV-006, S-DEV-044, S-QA-013, S-QA-041, S-DEVOPS-006, S-DEVOPS-018, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-025, S-DEVOPS-060, S-DEVOPS-061, S-DEVOPS-062.
- **S-DEVOPS-018** Per-job credentials, minted by OIDC (S-SEC-008, for every identity in S-GEN-026):
  - **No stored credential:** no app private key, tracker credential, model credential or cloud credential is stored as a CI secret. They sit in a vault and KMS in an allowed region (S-DEVOPS-028). For base-code jobs, vault credentials bound to protected workflow-ref, event and environment claims count as equivalent to S-SEC-006's reviewed environments (`docs/decisions.md`, 2026-11-21). S-SEC-006 carries this equivalence. The roles that stay human-gated are in S-DEVOPS-022. **Interim:** until the vault exists, the ledger app keys and the hand-off private key are scoped CI secrets, split across three `main`-restricted environments (S-DEVOPS-022), a logged deviation (`docs/decisions.md`, 2026-12-05; Assumptions item 30).
  - **Trust levels as separate reusable workflows:** `router` (S-DEVOPS-017: the read-only tracker credential for polling, and a read-only installation token for run history and trigger state, nothing else. That token is the ops identity's product-repo read, down-scoped to `actions`, `issues`, `pull-requests` and metadata, which S-GEN-026's ops row lends to this level, so the router needs no new identity. It is minted only through the vault, never from a stored key. Without the vault, or when minting fails, the run uses the CI job token with the same read permissions, and the digest lists the mint failures; `docs/decisions.md`, 2026-12-05; Assumptions item 33), `facts` (S-DEVOPS-020: read-only code-host and tracker tokens), `fetch`, `read`, `work` (and check `run`), `write`, `report`, `ops` and `record` (S-DEVOPS-060: the ledger writer, the hand-off private key, the outcome store's object-storage write, a write-only credential for the private-findings prefix (S-DEVOPS-059), and the CI job token with `actions: read` to fetch a relayed artifact, nothing else; which of the vault credentials a `record` job gets depends on its calling workflow, S-DEVOPS-060). Each level is its own file in the protected source, so its `job_workflow_ref` claim identifies it. The CI's OIDC token has no per-job claim, so no two levels share a file.
  - **Minting:** a job gets a credential only by presenting the CI's OIDC token. The policy matches `job_workflow_ref`, repository, event, ref and, where one applies, the environment; at the `record` level, also the calling `workflow_ref` (S-DEVOPS-060). A workflow changed on an agent branch or in a fork presents a different ref, so it gets nothing.
  - **Policy table:** human-authored IaC in staff `ops/**`. It maps each trust level to an identity, its repositories, a subset of its S-GEN-026 scopes, and a lifetime no longer than the job's timeout. Code-host tokens are down-scoped installation tokens.
  - **Isolated jobs never hold `id-token: write`.** The runner controller, outside the job, mints the credentials of the job's variant (S-DEVOPS-024) and stages them into the sandbox, short-lived, as it stages the bundle.
    - **Its trust anchor:** for each job it is asked to run, the controller looks up the job's run through the code-host API, with its own read-only credential. It reads the workflow path, ref, event, repository and head from there, never from the job's request.
    - It mints only when that run passes the S-DEVOPS-017 provenance rules and the workflow path is a listed trust level. The variant's credentials come from the policy table for that level. The pipeline diff check blocks `id-token: write` on an isolated-pool job (S-DEVOPS-042).
  - **Agent write tokens** exist only at the `write` level (S-SEC-007). The workflow-file permission is granted only to the DevOps and `ci-upkeep` write jobs, and only on the fork (S-DEVOPS-019). No other job gets it, so the DEV, QA, ARCH and BA tokens never carry it (S-DEV-003, S-QA-003). The `report` level uses the CI job token, with per-job `checks` and `pull-requests` permissions only, plus `actions: read` where it lists runs, as the gate's daily count does (S-DEVOPS-032). It stamps its run ID on each check run it sets (S-DEVOPS-020). The `ops` level carries only the writes S-GEN-026 lists for ops jobs (S-GEN-069). Its triage job alone also gets a list-only grant on `private-findings/`: object keys and timestamps, never object contents (S-DEVOPS-059). The ledger writer is minted only at `record`, and the ledger reader only where S-DEVOPS-059 lists.
  - **Agent trace store credential** (S-SEC-012): it belongs to no S-GEN-026 identity and to no trust level, so the policy table gives it a row of its own. Only the runner controller gets it, for a job whose run passes the trust anchor above, whose calling workflow is a live product-repo agent workflow that the row lists, at its protected ref, and whose variant is `read`, `work` or a live agent's `tokenless` (S-DEVOPS-024). The controller stages it in one of two ways (S-GEN-020): into a `read` or `tokenless` sandbox only as the agent's OTLP auth header (case 1), or into the collector it runs outside a `work` sandbox (case 2), never into the sandbox itself (S-SEC-005). It is never minted for an eval, seeding, judge, check `run` or `interactive` job, or for a staff or `staff-evals-private` workflow. It is used only to ingest: no job reads or deletes spans (S-GEN-010). Until the vault exists, S-DEVOPS-022's interim applies.
  - **Audit:** every mint and every denial is logged, and the digest lists denials.

  *Depends on:* S-GEN-010, S-GEN-020, S-GEN-026, S-GEN-069, S-SEC-005, S-SEC-006, S-SEC-007, S-SEC-008, S-SEC-012, S-DATA-002, S-DEV-003, S-QA-003, S-DEVOPS-019, S-DEVOPS-022, S-DEVOPS-023, S-DEVOPS-024, S-DEVOPS-028, S-DEVOPS-042, S-DEVOPS-059, S-DEVOPS-060.
- **S-DEVOPS-019** The fork and push rulesets (OD-SEC-2, OD-QA-3):
  - **DEVOPS fork:** one fork of the product repo, in an account or org the human owns. Only staff-engineering is installed on it. Actions are disabled in the fork. Upstream runs its PRs as S-SEC-006 sets for forks. The scope lint checks the head repository (S-DEVOPS-005).
  - **Push rulesets:** each identity may create or update only refs under its own prefixes. The rulesets reserve each prefix to its identity, and block every other `agent/*` ref. No identity has a bypass (S-SEC-008).

    | Identity | Prefixes |
    | --- | --- |
    | staff-product | `agent/analyst/*`, `agent/knowledge-drafting/*` *(starting value)*, as S-BA-037 uses them |
    | staff-engineering | `agent/architect/*`, `agent/arch-upkeep/*`, `agent/developer/*`, `agent/dev-upkeep/*`, `agent/devops/*`, `agent/ci-upkeep/*` |
    | staff-qa | `agent/test-gen-*/**`, `agent/ci-healer/**`, `agent/exploratory/**` |
    | Release job | `agent/release/*` in the product repo; tags only in staff |
    | Improver, strategy designer, eval runner (staff) | `agent/improver/*`, `agent/strategy/*`, `agent/eval-runner/*` *(starting value)* |
    | Shared reviewer, recorder, ops jobs, seeding agent | None |

  *Depends on:* S-GEN-010, S-GEN-026, S-SEC-006, S-SEC-008, S-BA-037, S-ARCH-003, S-QA-003, S-DEVOPS-005.
- **S-DEVOPS-020** Required checks, from a source the PR can't change (OD-SEC-2, for every role's checks):
  - **Source:** org-ruleset required workflows from staff `.github/workflows/`, pinned to a release tag. Where org rulesets aren't available, and only for same-repo PRs, the fallback is `pull_request_target` workflows in the repo's `staff-*` files, which only the human edits, with a base checkout. Either way, the check scripts run at the version pinned in the base branch's `.staff/plugins.lock` (staff checks: at the staff `main` commit the PR targets), and read `.staff/*.yml` from the base.
  - **Jobs,** each at its own trust level (S-DEVOPS-018):
    - `facts`: base code only. It reads PR files and metadata as data and never executes them. It holds read-only code-host and tracker tokens (S-DEVOPS-021).
    - `run`: only for checks that build or run PR code. It runs in the `work` variant (S-DEVOPS-024), with `permissions: contents: read`, no tokens and test-only credentials. The base-code harness runs the PR code in a nested container, and only the harness writes the result artifact. The job never saves to a cache that default-branch jobs restore.
    - `report`: base code only. It validates the other jobs' artifacts against the check's schema, sets the status as a stamped check run (Attribution below), and posts the check's comment (for example S-DEV-007's blockers or S-QA-036's survivors), with the CI job token (S-DEVOPS-018).
  - **Fork PRs (DEVOPS):** a fork PR gets no OIDC token and no write token.
    - Its `facts` and `report` jobs run as base-checkout `pull_request_target` jobs from the human-only `staff-*` files, reading PR files only as data.
    - Its `run` job is the org-ruleset required workflow from staff, at the release tag, behind S-SEC-006's approval. So the PR can't rewrite the harness that writes the result.
    - There is no fallback for fork PRs. DEVOPS opens fork PRs only at stage 2, and S-DEVOPS-034 step 5 requires org-ruleset required workflows before then. Without them, a fork PR's checks fail closed.
  - **How `report` gets the `run` artifact:** on same-repo PRs, `report` is a job in the same run that depends on `run`. On fork PRs, `report` starts on the `workflow_run` of the required workflow. It runs only if that run passes the S-DEVOPS-017 provenance check, and it downloads that run's artifact by run ID through the code-host API.
  - **Always report:** a check whose scope doesn't match the PR reports "not applicable" as success, so required checks never hang. A check that can't run fails closed (S-BA-051). Report-only checks on human PRs (S-DEV-027, S-QA-041) pass with annotations.
  - **Registration:** the required checks of every repo are listed in one registry, human-authored in staff `ops/**` and shipped with staff-core, as `operators.yml` is (S-GEN-071). The rulesets are generated from it, so no required check exists without a row. Each row holds the repo, the check name, the workflow path and the ref it runs from, its events and its owner decision:

    | Repo | Required checks | Ship from |
    | --- | --- | --- |
    | Product | G2 scope lint with the trailer check (S-GEN-020, -029); lock check (S-GEN-022) | staff-core |
    | Product | BA (S-BA-051), ARCH (S-ARCH-045), DEV (S-DEV-027), QA (S-QA-041) and DEVOPS (S-DEVOPS-045) checks, each when its role ships | Each role's plugin `checks/` |
    | Staff | CI path check with the trailer check (S-GEN-025, -029); pack measurement on `docs/strategy/**` (S-GEN-021) | staff-core |
    | Staff | The checklist diff checks (S-BA-046, S-ARCH-044, S-DEV-031, S-QA-040, S-DEVOPS-045) | Each role's plugin `checks/` |
    | Staff | The eval status on skill PRs, including "eval incomplete" (S-GEN-036, -070) | Eval runner |

  - **Attribution (S-GEN-074, for the harvest of S-DEVOPS-061):**
    - **Workflow path at the pinned ref**, per row: for an org-ruleset required workflow, its file in staff `.github/workflows/` at the release tag the ruleset pins; under the fallback, the repo's `staff-*` file at the base branch. For a fork PR's `report` job, which starts on `workflow_run`, the row lists both that `staff-*` file and the required workflow that triggers it. The eval-status row names the eval runner's app instead: only the eval runner holds that app, and it is not the CI app that runs every workflow.
    - **Run stamp:** every `report` job writes its own workflow run ID on the check run it sets, plus the triggering run's ID when `workflow_run` started it. Only `report` jobs hold `checks` (S-DEVOPS-018), and S-DEVOPS-042 blocks `checks: write` on every other job, so a PR or fork workflow can't write a stamp. The harvest also drops a stamp found on more than one check run (S-DEVOPS-061). An Actions job's automatic check run carries no stamp, so a job that a PR names like a required check is never attributed.
    - **Reason codes:** the `report` job writes them in a machine-readable block of the check-run output, from the owning plugin's code list (OD-GEN-11; DEVOPS's in S-DEVOPS-063).
    - **Comment entries:** a `report` job whose comments other jobs must trust, such as the mutation gate's (S-DEVOPS-032, S-QA-053), lists them after posting in the same check-run block, one entry per comment ID. Readers take every field from the stamped check run, never from a comment body.

  *Depends on:* S-GEN-016, S-GEN-020, S-GEN-021, S-GEN-022, S-GEN-025, S-GEN-029, S-GEN-036, S-GEN-070, S-GEN-071, S-GEN-074, S-SEC-006, S-BA-046, S-BA-051, S-ARCH-044, S-ARCH-045, S-DEV-007, S-DEV-027, S-DEV-031, S-QA-036, S-QA-040, S-QA-041, S-QA-053, S-DEVOPS-018, S-DEVOPS-021, S-DEVOPS-024, S-DEVOPS-032, S-DEVOPS-045, S-DEVOPS-061, OD-GEN-11.
- **S-DEVOPS-021** Read access to the tracker and code host (OD-BA-5, OD-ARCH-3, OD-DEV-3, OD-QA-3):
  - There is one read-only tracker credential per product, in the vault. It is minted only to `facts` jobs, the router and `fetch` steps, and staged by the controller into the `read` variant (S-DEVOPS-018, -024).
  - **Tracker writes:** each S-GEN-026 identity that writes to the tracker has its own tracker account in the vault, minted only at the `write` level.
  - Reads go through the staff-core reader. It returns:
    - account IDs for comment authors, label actors and review actors;
    - comment refs and machine-readable blocks, with each comment's created and updated times, so an edited comment can be told apart (S-QA-053);
    - reviews with their state, submission time and the commit they reviewed. For a requested-changes review, also the reason lines of its body (S-GEN-074) and the body's edit marker: on GitHub, the review's `lastEditedAt` from the GraphQL API, since the REST review object carries none. A null marker means the body was never edited. A review counts as edited after submission only when its marker is later than its submission time. These review-body parts serve only the harvest, so they ship with the harvest check's own files, and no other staff-core code imports them: a change to them stays an eval-free patch (S-GEN-022). They reuse the shared reader's existing client and fields, the submission time included, and send the GraphQL query through that client. Any change to the shared reader itself, such as a new client or field, makes the release a normal one (S-GEN-022);
    - check runs with their name, head commit, completion time, conclusion, run stamp and output block: reason codes and comment entries (S-DEVOPS-020). Also the stamped workflow runs with their path, ref, event, repository and head;
    - the runs of a workflow that the S-DEVOPS-020 registry lists, for a UTC day, by workflow and date, with their stamped check runs. The mutation gate's daily count, the digest and the QA outcome check enumerate this way (S-QA-053).

    It redacts text on read (S-BA-028).
  - Author and actor checks compare account IDs, never display names: with `governance/operators.yml` for the human, and with the identity list for staff identities. The identity list maps each S-GEN-026 identity to its account IDs. It is human-authored in staff `ops/**` and shipped with staff-core, as `operators.yml` is (S-GEN-071). The router (S-DEVOPS-017) and the harvest (S-DEVOPS-061) read it.
  - The code-host API supplies revert markers, rename detection and per-PR commit trailers to `facts` jobs (S-GEN-029, S-DEV-028, -044).

  *Depends on:* S-GEN-022, S-GEN-026, S-GEN-029, S-GEN-071, S-GEN-074, S-BA-028, S-DEV-028, S-DEV-044, S-QA-053, S-DEVOPS-018, S-DEVOPS-020, S-DEVOPS-024.
- **S-DEVOPS-022** Secret layout, environments and default tokens (OD-SEC-2):
  - **CI secrets reachable from `agent/*` branches** hold only the test-account credentials of S-TESTAB-004 (S-SEC-005).
  - **Human-gated environments,** restricted to `main` with the human as required reviewer (`docs/decisions.md`, 2026-11-21):
    - `production`: apply, deploy, rollback and migrations;
    - `production-plan` (S-DEVOPS-037);
    - `production-export` (S-DEVOPS-029);
    - `production-monitor` (S-DEVOPS-040);
    - `staging-deploy`: deploys and migrations of the staging-equivalent environment (S-DEVOPS-035).

    The cloud roles behind them also require the environment claim in their minting policy. So a changed workflow that drops its binding gets nothing (S-SEC-006).
  - **Every other non-test credential** is a vault credential for base-code jobs (S-DEVOPS-018, S-SEC-006).
  - **Agent trace store credential** (S-SEC-012, S-GEN-026): a vault credential that the controller stages (S-DEVOPS-018), never a plain repo or org secret. Until the vault exists, it is a CI secret in one environment, `agent-tracing`, restricted to `main`, like the interim environments below, with no required reviewer. Only the `read` and live `tokenless` jobs of the live product-repo agent workflows (`staff-*`, human-only) bind it, for case 1; a `work` job never does. A job on any other ref gets nothing and doesn't export. Any other reference to it is blocked (S-DEVOPS-042). The collector's credential (case 2) comes only from the vault, because the collector runs with the controller, outside every workflow job. There is no repo-secret fallback: without the environment or the vault, nothing exports (Assumptions item 39).
  - **Interim:** until the vault exists, the ledger app keys and the hand-off private key are CI secrets in environments restricted to `main`, or else a repo secret, which the first bullet would otherwise exclude. Three such environments split them:
    - `record` holds the ledger writer key and the hand-off private key, for `record` jobs;
    - `record-findings` holds only the hand-off private key (and the `private-findings/` write, if that is a stored secret too), for the narrow `security_finding` job (S-DEVOPS-060);
    - `ledger-read` holds only the ledger reader key. The reader jobs (the `ops` level and the improver's `fetch` step, S-DEVOPS-059) bind only it.

    A hand-off key rotation updates both `record` and `record-findings`. It is a logged deviation (`docs/decisions.md`, 2026-12-05; Assumptions item 30).
  - **Default `GITHUB_TOKEN`:** read-only in every repo and org that agents reach. Every staff and product workflow sets top-level `permissions: {}` and declares minimal permissions per job. Fork PR runs follow S-SEC-006.

  *Depends on:* S-GEN-026, S-SEC-005, S-SEC-006, S-SEC-008, S-SEC-012, S-TESTAB-004, S-DEVOPS-018, S-DEVOPS-024, S-DEVOPS-029, S-DEVOPS-035, S-DEVOPS-037, S-DEVOPS-040, S-DEVOPS-042, S-DEVOPS-059.
- **S-DEVOPS-023** Runner pools and egress (S-SEC-007):
  - **Isolated pool:** self-hosted and ephemeral, with one job per VM or pod, destroyed afterwards. Egress is enforced by a network policy outside the job, per job class. Every job that runs a model session, PR code, agent-written code or agent-changed configuration runs here. The pool sits in an allowed region (S-DEVOPS-028).
  - **Trusted pool:** for `router`, `fetch`, `facts`, `report`, `write`, `ops` and `record` jobs, which run only base code and no model session. It is hosted or self-hosted, per S-DEVOPS-028.
  - **Allowlists,** human-authored IaC:
    - `fetch`, `write` and the `read` variant: the model endpoint (`read` only), the mirror, the code host, the tracker and approved connectors (S-SEC-007); for `read` in a live product-repo agent workflow, also the agent trace store's OTLP endpoint (S-DEVOPS-024);
    - sandbox variants: per S-DEVOPS-024, trace egress included. The LLM judge has a list of its own, apart from `tokenless`'s, with the model endpoint only;
    - check `run` jobs: the mirror and the run's environment, never the trace store or a collector;
    - the collector (case 2), which the runner controller runs outside the sandbox: the trace store's OTLP endpoint only;
    - `record`: the code host, including its artifact storage endpoints; the outcome store's object storage for transcripts and `eval-records/`; and the `private-findings/` prefix (S-DEVOPS-059, -060).

    The lists are static: `AGENT_TRACING` changes none of them (S-GEN-066, -069). The controller decides whether a job runs in a live product-repo agent workflow, and so which list applies, from the calling workflow it reads through its trust anchor (S-DEVOPS-018), never from the job's request. No list in staff or `staff-evals-private` admits the trace store or a collector. Endpoints, the trace store's included, come from `.staff/product.yml` and `governance/ops-config/` (S-DATA-002). An egress-filtering step on a hosted runner never counts as enforcement for an isolated job (SEC Assumptions item 6).

  *Depends on:* S-GEN-066, S-GEN-069, S-SEC-007, S-SEC-012, S-DATA-002, S-DATA-003, S-DEVOPS-018, S-DEVOPS-024, S-DEVOPS-028, S-DEVOPS-060.
- **S-DEVOPS-024** Sandbox launcher: one reusable launcher for the S-GEN-066 profile and its variants (OD-DEV-3, OD-QA-2, OD-BA-6).

  | Variant | Used by | Credentials | Egress |
  | --- | --- | --- | --- |
  | `read` | Not a variant of the S-GEN-066 profile. It is the S-SEC-007 read stage, run by the same launcher: it holds identity read tokens and reaches the code host and tracker, which S-GEN-066 excludes. S-GEN-066 notes that this launcher runs it. It serves read stages that retrieve on demand and run no product: the Analyst, knowledge drafting, the Architect, `arch-upkeep`, every `reviewer/<type>` (S-BA-036, S-ARCH-036) | Model; read-only code-host and tracker tokens of its identity; in case 1, the trace store key, in the OTLP header only (Trace export below) | Model endpoint, mirror, code host, tracker, approved connectors (S-SEC-007); in a live product-repo agent workflow, the trace store's OTLP endpoint (Trace export below) |
  | `eval` | The eval runner (S-GEN-066) | Model; test-only for the pinned eval environment; for DEVOPS tasks, the plan-only role of the eval account (S-DEVOPS-026) | Model endpoint, mirror, eval environment; for DEVOPS tasks, the eval account's API |
  | `work` | Developer and `dev-upkeep` (S-DEV-042), QA agents (S-QA-017), DevOps and `ci-upkeep`; check `run` jobs | Model (agents only); test-only; for DEVOPS, the plan-only role of the ephemeral account (S-DEVOPS-026) | Model endpoint (agents only), mirror, the run's environment (S-DEVOPS-026); for DEVOPS, the ephemeral account's API; for a live product-repo agent (never a check `run` job), the collector (Trace export below) |
  | `tokenless` | `mutant-drafter`, `equivalence-filter` (S-QA-038, -039); the LLM judge (S-GEN-042), under an egress list of its own | Model; for a live agent in case 1, the trace store key, in the OTLP header only | Model endpoint; for a live product-repo agent, the trace store's OTLP endpoint. The judge's list: the model endpoint only |
  | `interactive` | `analyst-interview` (S-DEVOPS-025) | Model only | Model endpoint. The human's channel arrives inbound through the runner controller, so the sandbox's own egress stays model-only (S-GEN-066) |

  The controller stages every credential in the table (S-DEVOPS-018). In `read`, the write stage is a separate `write` job that gets only the validated output (S-SEC-002).

  Steps:
  1. **Fetch:** a model-free job on the trusted pool, with read-only tokens. It redacts (S-BA-028) and publishes a digest-addressed bundle. A fetch step that holds outcome-store content, such as the improver's, passes its bundle only through access-controlled object storage that the controller pulls, never as a CI artifact (S-DEVOPS-059). The `read` variant may skip it and retrieve through its read tokens, with read-time redaction (S-BA-028).
  2. **Work:** on the isolated pool. The runner controller, not the sandbox, stages the bundle read-only after checking its digest, so the `work`, `eval`, `tokenless` and `interactive` sandboxes need no route to the code host. The job timeout is the agent's wall-clock cap, and the harness enforces turn and cost limits. A kill emits status `timeout` or `cap_hit` (S-GEN-029).
  3. **Hand-off:** the controller collects the output directory. The harness derives `files[]` from the workspace diff and validates every output against its schema (S-DEV-021).
  4. **Write:** a trusted-pool job holding the write token commits byte for byte.

  **Session end time** (S-GEN-029 `ended_at`): the controller records when the session ends (the model exits, or the job is killed) and passes it with the collected output, outside the output directory, so no model can write it. In the no-tool variants, `tokenless` and `interactive`, the harness may record it instead, because there the model can't reach the harness's files. The time must be no earlier than the launch and no later than the controller's collection of the output directory. A missing or out-of-bounds time is left out, so the record has no `ended_at` and readers use their fallback (S-GEN-075).

  **Trace export** (S-SEC-012; S-GEN-020's G6 tracing checks; S-GEN-066). Only live runs of product-repo agent workflows export, and only through this launcher:
  - **Static egress** (S-DEVOPS-023): the store's OTLP endpoint for `read` and a live agent's `tokenless` (case 1); the collector for an agent's `work` (case 2). The judge's list, `eval`, `interactive`, seeding jobs, check `run` jobs, and every staff and `staff-evals-private` job admit neither. The controller picks a job's egress list, and mints the store key, from the calling workflow it read through its trust anchor (S-DEVOPS-018), never from the job's request.
  - **The launcher decides the case,** after the preamble's content checks and before the agent starts, from the agent definition's tool allowlist (S-SEC-010):
    - **case 1,** in `read` or `tokenless`, only if the allowlist holds no tool that executes code. The launcher confines the agent's file tools to its checkout and input directory, unsets the store's keys, and passes them only in the agent's OTLP auth header. The controller stages the key only once the launcher has selected case 1 with `AGENT_TRACING` on; under the interim environment (S-DEVOPS-022), the launcher passes the bound secret on only in that case;
    - **case 2,** in `work`, only if the controller runs the collector for this job and the agent's commands get no model credential (a scrubbed subprocess environment, or a model-credential proxy outside the sandbox). The sandbox gets no store credential (S-SEC-005);
    - otherwise the exporter stays off.
  - **Run ID:** the launcher sets the staff `run_id` as a span resource attribute before the agent starts, never the model (S-GEN-010, S-DATA-008). In case 2 the agent's commands could send spans with any `run_id` to the collector, so the collector, one per job, overwrites that attribute on every span with the job's staff `run_id`, which the controller supplies.
  - **Counts** (S-GEN-029): the harness reports `exporter_errors` in its completion data. In case 2, the per-job collector counts the spans it fails to forward under that `run_id`, and the controller passes the run's `spans_dropped` with the collected output, outside the output directory, as it does the session end time. In `work` the agent's commands can reach the harness's files, so `exporter_errors` passes only as a non-negative integer (S-SEC-001): a wrong value can hide export failures, never widen an export.

  A failed check or export only turns export down; it never stops the run.

  Every launch runs the G6 preamble first (S-GEN-020). *Depends on:* S-GEN-010, S-GEN-020, S-GEN-029, S-GEN-042, S-GEN-066, S-GEN-075, S-SEC-001, S-SEC-002, S-SEC-005, S-SEC-007, S-SEC-010, S-SEC-012, S-DATA-008, S-BA-028, S-BA-036, S-ARCH-036, S-DEV-021, S-DEV-042, S-QA-017, S-QA-038, S-QA-039, S-DEVOPS-018, S-DEVOPS-023, S-DEVOPS-025, S-DEVOPS-026, S-DEVOPS-059.
- **S-DEVOPS-025** Interactive path for `analyst-interview` (closes OD-BA-6, inside S-GEN-004):
  - **Launch wrapper:** a `staff-*` `workflow_dispatch` job that checks its triggering actor against `operators.yml` first (S-DEVOPS-017). It holds a read-only staff-product token, minted per S-DEVOPS-018, which never reaches the sandbox. It runs the G6 preamble, fetches and redacts the guide, product core and intake, and checks the injected inputs against the budget the pack's static part leaves (S-BA-052), failing closed. It publishes the single-session bundle, which expires at the timebox plus 15 min *(starting value, `docs/decisions.md`, 2026-11-21)*, and emits the opening record through the recorder (S-GEN-004).
  - **Sandbox:** the `interactive` variant on the isolated pool, in an allowed region. Its only ingress is the human's channel: an authenticated relay (for example SSO-protected) that admits only an operator account, and reaches the sandbox through the runner controller (S-DEVOPS-024). The relay carries unredacted human turns, so it keeps no copy and is placed per S-DEVOPS-028. The host is killed at the S-BA-055 caps.
  - **Session harness:** staff-core code, which DEVOPS hosts. It does what S-BA-056 and -057 assign to it, and writes the transcript and completion data to its output directory.
  - **Post-session hand-off:** a `workflow_dispatch` job, operator-only. It redacts the transcript again (S-SEC-004), completes the opening record from the harness's completion data, copying its `refusal_codes` (for example `ba.turn_schema`, S-BA-056) into the session's `agent_run` (S-DEVOPS-060), and delivers the timing events through the recorder (S-GEN-071). The recorder stores the redacted transcript as the session's `transcript_ref` in access-controlled object storage (S-GEN-010), never as a CI artifact that agents can read. The human downloads it from there to commit it (S-BA-056).

  *Depends on:* S-GEN-004, S-GEN-029, S-GEN-071, S-SEC-004, S-BA-052, S-BA-055, S-BA-056, S-BA-057, S-DEVOPS-018, S-DEVOPS-024, S-DEVOPS-060, OD-BA-6.
- **S-DEVOPS-026** Ephemeral environments (closes the environment part of OD-TESTAB-4, OD-QA-1 and OD-ARCH-3):
  - **Template:** `delivery/environments/ephemeral/`. Its deploy units come from component `deployment` fields (S-ARCH-007). Each runtime dependency is either provisioned, or replaced by a fake at its seam (S-ARCH-025), as the environment's settings say (S-DEVOPS-041).
  - **Accounts:** ephemeral environments live in their own cloud account or accounts, and eval environments in an eval account. Neither has a trust path to the staging-equivalent environment, production or the vault, and each sits under a permission boundary. Inside them:
    - the provisioner role is minted only to the human-authored provisioner, which applies only the base branch's template and never agent-changed IaC;
    - a plan-only role, read-only on the ephemeral stacks, is the only cloud role a `work` or `eval` sandbox gets (S-DEVOPS-024);
    - a run-scoped template-test role is staged only into the check `run` job of a PR that changes the template (S-DEVOPS-018). Its permission boundary allows actions only on resources whose tag and name prefix carry that `run_id`, and denies creating any resource without them. Two more conditions keep the scope from escaping:
      - every role or user it creates must carry the same permission boundary, or the create is denied;
      - it may assume or pass only roles that carry that boundary and its own `run_id`.
  - **Provisioner:** a human-authored job that the launcher and check `run` jobs call. It creates `env-<run_id>` from a pinned digest (S-TESTAB-003) and a snapshot (S-DEVOPS-027), isolated by network from every other environment. It waits for readiness (S-TESTAB-007), and passes the URL and test credentials only into the sandbox. For a PR that changes the template, the check's `run` job applies the head template with the run-scoped role, so it can neither read nor change any other `env-<run_id>`. It then tears that environment down, and the reaper removes anything left under the `run_id`. The IaC diff check flags any change to that scoping (S-DEVOPS-043).
  - **Limits:** teardown at the end of the job; a reaper deletes any environment older than 3 h; at most 10 concurrent environments per product, with later requests queued. Both are *(starting value, `docs/decisions.md`, 2026-11-21)*.
  - **Fallback:** where the product can't run per job, S-TESTAB-002's shared environment applies, namespaced by `run_id`, and the delivery check marks the area.
  - No ephemeral environment is configured with a production endpoint or credential.

  *Depends on:* S-TESTAB-002, S-TESTAB-003, S-TESTAB-007, S-TESTAB-008, S-ARCH-007, S-ARCH-025, S-DEVOPS-018, S-DEVOPS-024, S-DEVOPS-027, S-DEVOPS-041, S-DEVOPS-043, OD-TESTAB-4.
- **S-DEVOPS-027** Snapshots, seeding and accounts (OD-TESTAB-4, OD-QA-1):
  - **Snapshot:** a synthetic dataset that the product's seed scripts (S-TESTAB-004) produce for a build digest. It is stored by digest in the container registry, as an OCI artifact, keyed by (build digest, seed hash). A post-merge job rebuilds it when seeds or migrations change. Eval runs pin (digest, snapshot) (S-GEN-043).
  - **Per-run reset:** each environment restores a fresh snapshot. Tests then create their own data through factories.
  - **Accounts:** the S-TESTAB-004 test-account credentials are seeded into each environment, and reach only the sandbox.

  *Depends on:* S-GEN-043, S-TESTAB-003, S-TESTAB-004, S-DATA-004.
- **S-DEVOPS-028** Placement (closes OD-DATA-1). Everything below sits in an allowed region of `.staff/product.yml`. Staff-wide stores must satisfy every product served, as in S-DATA-002.

  | Item | Placement |
  | --- | --- |
  | Isolated pool; self-hosted trusted runners; the interactive host | An allowed region |
  | Hosted runners | Trusted-pool jobs only, and only when residency is `unrestricted` or the provider guarantees an allowed region |
  | CI artifacts and logs | The code host's storage, only if it is in an allowed region (otherwise see Open questions). Agent job logs carry no raw content |
  | The ledger repo, home of the outcome store's records (S-DEVOPS-059) | The code host's storage, only if it is in an allowed region, as for CI artifacts (otherwise see Open questions) |
  | An outcome database, if one later replaces the ledger repo (S-GEN-010); object storage (transcripts, eval-private prefix); vault and KMS; registry; environment clusters and their log and trace stores (S-DEVOPS-041); mirror cache; the `staff-evals-private` host | An allowed region |
  | The interview relay (S-DEVOPS-025); the production monitoring stack (S-DEVOPS-040) | An allowed region |
  | The router's run history: disposition jobs, markers and payload artifacts (S-DEVOPS-017) | As CI artifacts and logs |
  | The agent trace store (S-GEN-010, S-SEC-012; Langfuse Cloud EU, `docs/decisions.md`, 2026-12-08) | Its region, set in human-only config, must meet the declaration (S-DATA-003). Where it doesn't, the G6 tracing checks keep the exporter off (S-GEN-020), so no span leaves an allowed region. The collector (case 2) runs with the runner controller, in the isolated pool's region |

  A nightly placement check compares the regions declared in IaC, the runner labels and the trace store's configured region with the declaration. A mismatch is a digest finding, and the IaC diff check blocks new out-of-region resources (S-DEVOPS-043). *Depends on:* S-DATA-001, S-DATA-002, S-DATA-003, S-GEN-010, S-GEN-020, S-SEC-012, S-DEVOPS-017, S-DEVOPS-025, S-DEVOPS-040, S-DEVOPS-041, S-DEVOPS-043, S-DEVOPS-059.
- **S-DEVOPS-029** Production export job (closes that part of OD-BA-5):
  - A human-authored `staff-export` workflow runs in the `production-export` environment (S-DEVOPS-022), weekly *(starting value, `docs/decisions.md`, 2026-11-21)* and on dispatch.
  - It reads only the sources listed under `exports` in `.staff/delivery.yml` (S-DEVOPS-004), through a read-only role.
  - It redacts per S-SEC-004. It fails closed, and dropped items are counted in the digest.
  - It publishes digest-addressed bundles as CI artifacts, retained for 90 days *(starting value)*. BA and QA fetch steps read them (S-BA-028, S-QA-048). There is never a live connector.

  *Depends on:* S-SEC-004, S-DATA-004, S-BA-028, S-QA-048, S-DEVOPS-004, S-DEVOPS-022.
- **S-DEVOPS-030** Per-test result history (closes OD-QA-4):
  - Every test job emits a machine-readable report.
  - An indexer runs on each test workflow's completion and nightly. It uses no concurrency group (S-GEN-060), because a cancelled pending run would lose its rows. Each run reads the latest index version and adds rows for every completed test run, within the retention window, that the index doesn't cover yet, as the run history shows. Rows are `{test_id (S-DEV-045), workflow run, attempt, outcome, duration, build_digest, commit, branch, quarantined}`. It publishes a full new version of the index as a CI artifact, listing the test runs it covers. Readers take the latest version. If two runs overlap, the later publish can miss rows the other added, and the next run adds them back. So a row can arrive late, at most until the nightly run, but is never lost. Rows are kept for 35 days *(starting value, `docs/decisions.md`, 2026-11-21)*, beyond the 30-day reference window (S-QA-027).
  - The quarantine history is derived from the merged history of `qa/quarantine.yml` through the code-host API.
  - QA fetch steps, checks and the healer's fact script read it with read-only tokens. Reports are untrusted tool output, parsed by schema.

  *Depends on:* S-GEN-060, S-DEV-045, S-QA-027, S-QA-028, S-QA-029.
- **S-DEVOPS-031** Scheduled and post-merge jobs (OD-ARCH-3, OD-DEV-3, OD-QA-1, OD-QA-3). Each is a check of S-DEVOPS-020 and uses its owner's logic.
  - **No concurrency group** (S-GEN-060). These jobs start from schedules, pushes and PRs, outside the router's queue. A cancelled pending run would lose a night's run, or, for `interface_source` on every product PR, leave a required check hanging. The router starts the comment-triggered implementation check as a target with no group (S-DEVOPS-017).
  - **Overlap:** push and PR runs are per commit, so overlapping runs check different commits. A scheduled run of any job except the harvest starts with a guard job. When an earlier scheduled or dispatched run of the same workflow is still in progress, the guard's output skips the other jobs, and the next schedule covers the work. PR and push runs of the same workflow never count. The digest lists a job that its guard skipped on 2 consecutive schedules. The harvest needs no guard, because overlapping runs give the same keys (S-DEVOPS-061).

  | Job | Trigger | Owner |
  | --- | --- | --- |
  | BA nightly trace and outcome checks | Schedule | S-BA-021, -054 |
  | ARCH drift and trace reports, outcome records | Schedule | S-ARCH-027, -030, -052 |
  | Compatibility post-merge run and spec-change event | Push to `main` touching interfaces | S-ARCH-054 |
  | Implementation check | Push to `main`; an operator `implemented_acs[]` comment, via the router; schedule | S-DEV-044 |
  | Readiness re-run; DEV outcome check | Schedule | S-DEV-007, -039 |
  | `interface_source` (a `run` job) | Every product PR, and `main` | S-DEV-012 |
  | Lint, deprecation and dependency reports per area (a `run` job, mirror egress only), defined here: lint findings under the area's `verification_config`, deprecation warnings from its build output, and newer versions and advisories of its `dependency_files` from the mirror, as CI artifacts | Schedule | This decision, for S-DEV-006 |
  | Quarantine expiry, flake sweep, contract run, spec fuzzing (with its encrypted findings hand-off, below), gap findings, QA outcome check | Schedule; fuzzing on PRs touching implemented interfaces | S-QA-022, -023, -029, -041 |
  | Pin report; delivery check; placement check; platform health | Schedule; delivery check also post-merge | S-DEVOPS-049, -045, -028, -033 |
  | Experience harvest (`facts`, then `record`; no `run` or `report` job) | Schedule; operator dispatch | S-GEN-074, S-DEVOPS-061 |

  **Spec fuzzing (S-QA-022; `docs/decisions.md`, 2026-12-05):**
  - **The `run` job's base-code harness** sends the fuzzer's raw output only to a file in its workspace, never to stdout, the log, the step summary or a plain artifact. It redacts the security-class findings and the raw output per S-SEC-004, then encrypts them to the hand-off public key (S-DEVOPS-060; `docs/decisions.md`, 2026-12-05).
    - **Only with findings:** it hands off only when the security-class count is above 0. At 0 it discards the raw-output file and uploads nothing; its result artifact holds only the count, and `report` relays nothing. So `private-findings/` holds only runs that found something, and the digest's pointer clears once the human deletes those (S-DEVOPS-059).
    - **Cap at the source:** the plaintext puts every finding first, then the raw output, cut so the ciphertext stays within S-DEVOPS-060's 10 MB cap. If the findings alone exceed it, the last findings are cut too.
    - **Ciphertext artifact:** it always uploads a hand-off's ciphertext as an artifact of its own, with a retention of 1 day *(starting value, `docs/decisions.md`, 2026-12-05; Assumptions item 36)*. Its result artifact holds only that artifact's ID and SHA-256 digest, and a plain count: the number of findings, and whether findings or raw output were cut. So no ciphertext sits in an artifact kept for the repo's maximum retention, or in a job output that a step log prints. Confidentiality rests on the encryption; the short retention only limits how long a copy exists.
    - Then it deletes the file.
  - **The `report` job** posts only the count, and relays any artifact reference unread to `record` as a `security_finding` hand-off (S-DEVOPS-060).

  **Quarantine:** the test-runner wrapper reads `qa/quarantine.yml` from the base. It runs entries non-blocking while they are at most 28 days old, and ignores older ones (S-QA-029). *Depends on:* S-GEN-060, S-SEC-004, S-SEC-011, S-DEVOPS-060, S-BA-021, S-BA-054, S-ARCH-027, S-ARCH-030, S-ARCH-052, S-ARCH-054, S-DEV-004, S-DEV-006, S-DEV-007, S-DEV-012, S-DEV-039, S-DEV-044, S-QA-022, S-QA-023, S-QA-029, S-QA-041, S-GEN-074, S-DEVOPS-017, S-DEVOPS-020, S-DEVOPS-028, S-DEVOPS-033, S-DEVOPS-045, S-DEVOPS-049, S-DEVOPS-061.
- **S-DEVOPS-032** Mutation and QA tooling (closes the tooling parts of OD-QA-1 and OD-QA-2):
  - **Tools:** mutation tools per stack, from the mirror as `.staff/tests.yml` declares, baked into check images by digest.
  - **Response mutation:** an interception proxy injected into the run's environment at its seams.
  - **Caps:** the gate, guard and nightly runs have job timeouts equal to S-QA-036's caps.
  - **Gate workflow jobs:** `facts` → `mutant-drafter` (`tokenless`) → `run`, which validates and applies concern mutants by script and runs the tests (S-QA-039) → `equivalence-filter` (`tokenless`) → `report`.
  - **The gate's `report` job** (S-QA-038, -039, -053), base code only, does five things:
    - **Verdict forms:** it reads the mutant-ID verdict forms on the PR through the reader (S-DEVOPS-021): S-ARCH-053 sign-offs, `reject` lines and `equivalence` answers. It applies S-QA-053's fixed patterns, the operator account check and the edit rule, so an edited comment or a non-operator form is dropped and counted.
    - **Daily count:** before posting samples, it counts the area's samples of that UTC day. It enumerates as S-QA-053 says: the gate workflow's runs for the day, by workflow and date, then their stamped check runs, ordered by (completion time, check-run ID, entry order). It posts only what is left of the S-QA-039 cap.
    - **Comments:** one comment per sampled mutant, plus the survivors comment with the sampled calls marked.
    - **Entries:** after posting, it writes one entry per posted comment and mutant into its stamped check-run output (S-DEVOPS-020). Each entry holds the comment ID, `kind`, `area`, `mutant_id`, `cited_id`, the drafter's or filter's `run_id`, and, for survivors entries, the `call` and `sampled`.
    - **Records:** it produces the `agent_run` records of `mutant-drafter` and `equivalence-filter` (S-DEVOPS-060, S-QA-046).

  *Depends on:* S-QA-005, S-QA-036, S-QA-038, S-QA-039, S-QA-046, S-QA-053, S-ARCH-053, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-024, S-DEVOPS-026, S-DEVOPS-060.
- **S-DEVOPS-033** Platform health. A script classifies failed jobs by infrastructure signature: runner lost, provisioning or readiness timeout, mirror or registry unavailable, rate limit, mint denied. Logs are untrusted (S-SEC-001). A signature that recurs at least 3 times in 7 days *(starting value, `docs/decisions.md`, 2026-11-21)* becomes one infrastructure item per signature in the digest, with a checkbox. Ops jobs have no tracker write (S-GEN-026), so no ticket is opened. The operator's tick is a verdict (S-GEN-071), and it starts DevOps (S-DEVOPS-006). *Depends on:* S-SEC-001, S-GEN-026, S-GEN-063, S-GEN-071, S-DEVOPS-006.
- **S-DEVOPS-058** Compute visibility (S-GEN-058, which sums only run records). The digest reports, per role and per day, isolated-pool runner minutes, ephemeral-environment hours, and staging-equivalent and load-run hours, from the runner controller and the provisioner. This is a load and cost signal with no threshold. Cloud and runner spend is outside the agent monthly cap, which the human sets. *Depends on:* S-GEN-058, S-GEN-063, S-DEVOPS-023, S-DEVOPS-026, S-DEVOPS-039.
- **S-DEVOPS-034** Bootstrap order. The platform is human-built (S-GEN-025), so it is the first bottleneck. The rows put in build order what each role's own rules already need before its agents run or leave stage 1: their checks (G3, S-GEN-051) and their testability prerequisites (S-TESTAB-001). This decision adds no gate of its own, except the router self-test, which gates agent routing.

  | Step | Pieces | Before |
  | --- | --- | --- |
  | 0. Foundations | Placement (-028); vault, trust-level workflows and minting (-018); runner pools, controller and egress (-023); rulesets, the fork-run approval and read-only defaults (-019, -022); the staff-core and staff-repo rows of the required-check registry (-020); the recorder with its `record` level, and the ledger repo with its two apps (-059, -060); switches, G6, digest, cost job and compute report (-058); eval runner; the launcher with the `eval`, `tokenless` and `read` variants (-024); router (-017), with its self-test; tracker reads (-021); a repo Actions policy that allows the triggers the code host blocks by default, such as `pull_request_target` in a public repo, only for the human-only `staff-*` workflows | Any agent result counts (S-GEN-033) |
  | 1. BA | BA router rows; the interactive path (-025). Then the BA required checks (-020), and the export job (-029) only if BA reads production-derived sources | BA stage 1, then stage 2 |
  | 2. ARCH | ARCH checks and nightly jobs (-031) | ARCH stage 2 |
  | 3. DEV | Digest builds (-035); the `work` variant and ephemeral environments (-026, -027); then the DEV checks with base builds, implementation runs, `interface_source` and reports (-031) | DEV stage 1, then stage 2 |
  | 4. QA | Snapshots and result history (-027, -030); then the QA checks, mutation tooling and quarantine wrapper (-031, -032) | QA stage 1, then stage 2 |
  | 5. DEVOPS | The fork (-019); org-ruleset required workflows for the product repo, with no fallback for fork PRs (-020); the DEVOPS checks (-042 to -045); the pin report (-049) | DEVOPS stage 2 |
  | 6. Experience DB | The run stamp and reason-code block in every `report` job (-020); the reader's review and check-run reads (-021); the harvest (-061), which harvests a role's sources once that role's code lists ship (OD-GEN-11; DEVOPS's: -063) | Any experience record counts (S-GEN-074). It can start after step 0, alongside the others |

  **Router self-test,** part of step 0, and re-run on every change to `staff-router` or its target wrapper. In a test area it drives a `start` that stays pending on its group, one that gets cancelled while pending, and one that starts. It checks four things:
  - that the jobs API shows each state as the queue reads it (pending, cancelled with no started step, started);
  - that a later run reads an earlier run's payload artifact;
  - that the sweep re-dispatches the cancelled event;
  - that the deepest call path (router → agent workflow → trust-level workflow) runs within the code host's nesting limits.

  Any mismatch fails closed, and no agent target is routed until it passes (Assumptions item 33).

  Where the human rolls DevOps out early, at stage 1, it drafts the product-side pieces of steps 3 and 4 (environment definitions, and product workflows that call the staff ones) as comments (Open questions). *Depends on:* S-GEN-025, S-GEN-033, S-GEN-051, S-GEN-073, S-GEN-074, S-TESTAB-001, S-DEVOPS-017 to S-DEVOPS-033, S-DEVOPS-035, S-DEVOPS-042 to S-DEVOPS-045, S-DEVOPS-049, S-DEVOPS-058 to S-DEVOPS-061, OD-GEN-11.

### Platform: outcome store and experience harvest

- **S-DEVOPS-059** Outcome store home (`docs/decisions.md`, 2026-12-05). The outcome store (S-GEN-010) keeps its records about live work in a **ledger repo**: a private repo in the installation's org, used only for its issue log. Assumptions item 23 names the installation's ledger repo.
  - **What goes where, by producer and set, not by record kind (S-GEN-010):**
    - **`eval-records/`,** a prefix of the outcome store's object storage (`docs/decisions.md`, 2026-12-05). It holds one object per record, keyed by `run_id` and never overwritten. It gets:
      - every record that the eval runner or a job in `staff-evals-private` produces;
      - every record of a run with an `eval_set`;
      - every verdict or timing event on an eval item;
      - eval-derived `ops_event` records, such as promotion attempts and dropped-label records.

      That covers eval aggregates, released items, visible-set run records, seeding-agent and judge run records, labelling `timing` records, and verdicts on seeds and released items (S-GEN-038, -041, -065, -067, -071).
    - **The ledger repo:** everything else. That is live run records and their verdicts, `check_outcome`, live `ops_event`, interview-turn `timing` and `experience` records (S-GEN-031).
    - **Transcripts:** those of live and visible-set runs go to the outcome store's object storage (S-GEN-010). Seeding-agent runs keep no transcript. A judge run on a hidden or promotion item keeps its transcript and output only in the eval-private prefix, written by the eval runner. The records of both kinds of run hold no free text and only opaque refs (S-GEN-065).

    Hidden and promotion per-task records never reach `record`: they stay in eval-private storage (S-GEN-065). So the ledger repo holds no eval data (`docs/decisions.md`, 2026-12-05). `eval-records/` is not the eval-private prefix of S-GEN-065.
  - **Private findings prefix** (`private-findings/`, S-QA-022, S-SEC-011; `docs/decisions.md`, 2026-12-05). It is a separate prefix in the same object storage, with its own access policy, and it is not a record store.
    - **Contents:** `security_finding` hand-offs (S-DEVOPS-060), stored as the hand-off ciphertext and encrypted at rest by the storage's KMS. There is one object per fuzzing run, keyed by that run's `run_id` so S-DATA-008 can delete it, and never overwritten.
    - **Access policy:** human-authored IaC in staff `ops/**`. It grants read and delete only to the human's own cloud principal, with MFA. `record` holds a write-only credential. The ops triage job holds a list-only grant: object keys and timestamps, never object contents. No other ops job, and no improver, eval or agent job or other vault-minted role, gets any access (S-GEN-010; `docs/decisions.md`, 2026-12-05).
    - **Reading:** the human keeps their own copy of the hand-off private key, outside CI and every vault-minted role, and decrypts only locally. They treat the content as untrusted (S-SEC-001), file the advisory (S-SEC-011), and delete the object once it is filed (S-DATA-007). A key rotation keeps each retired private key until every object encrypted to it is deleted, or re-encrypts those objects (Assumptions item 25).
    - **Digest:** from the triage job's listing, the digest shows the count of objects still in the prefix and the age of the oldest, as the S-SEC-011 pointer. So an unfiled finding stays visible until the human deletes it. It also shows `security_finding` drops and failures, as counts only (S-GEN-063).
  - **Settings:** private; issues on; wiki, projects and discussions off; no code and no workflows, with Actions disabled, so nothing runs there. The human is its only collaborator, and the two apps below are its only apps.
  - **Format:** one issue per month, labelled `staff:log`, with entries added by the staff-core append script, as before the move. Each entry is one atomic append (Assumptions item 26).
  - **Writer:** a recorder app, installed on the ledger repo only, with `issues: write` and nothing else. Its private key sits in the vault (S-DEVOPS-018); until the vault exists, both apps' keys are an interim CI secret (Assumptions item 30). The vault mints its installation token only to the `record` level (S-DEVOPS-060), and the job revokes the token when it ends. No other level gets it, so no job that runs a model session, PR code or agent-written code can reach it. A fine-grained personal token is not used, because S-SEC-008 rules out long-lived personal tokens (`docs/decisions.md`, 2026-12-05; Assumptions item 24).
  - **Readers:** a second app, installed on the ledger repo only, with `issues: read` only. With it go read credentials for the `eval-records/` prefix. The vault mints both only to:
    - the `ops` level: the cost, switch, stage, throttle and triage jobs, the digest, and the weekly run of the experience report (S-GEN-058, -063, -075);
    - the improver's `fetch` step (S-GEN-026, -046).

    The human reads with their own account. The `record` level reads the ledger only with its writer token, and only as S-DEVOPS-060 lists (S-GEN-026). Every other identity and job gets no ledger or `eval-records/` credential: working agents, the shared reviewer, the seeding agent, the judge, the eval runner (S-GEN-010), and every `facts` job, the harvest's included (S-GEN-026, S-GEN-074).
  - **No copies outside it:** where a repo's CI logs, step summaries or artifacts can be read by more than the outcome store's readers (for example in a public repo), a job that holds records or reads the ledger writes none of their content there, only counts. Records reach the `record` job encrypted (S-DEVOPS-060). A fetch step that holds outcome-store content passes its bundle only through access-controlled object storage (S-DEVOPS-024). The full experience report is never stored: the improver's fetch step and the human regenerate it for a given date (S-GEN-075).
  - **The public digest** (S-GEN-063) holds counts, references and statuses of items that already exist in the product repo or tracker, and threshold alerts such as the cost job's (S-GEN-058). It never holds record fields such as free text, cost, tokens or `transcript_ref`. Counts derived from records may appear: for agent tracing, per agent, the traced-run count and the sums of `exporter_errors` and `spans_dropped` (S-GEN-063, S-SEC-012), never an exporter message. The ops job recomputes the experience-report counts from the ledger for each daily digest, so nothing is kept between the weekly runs.
  - **Append-only in practice:** `issues: write` also allows edits and deletions. The controls are that only human-authored `record` code holds it (S-GEN-025), and that every mint is logged (S-DEVOPS-018). Deletions under S-DATA-008 are made by the human with their own account.

  *Depends on:* S-GEN-010, S-GEN-025, S-GEN-026, S-GEN-031, S-GEN-038, S-GEN-041, S-GEN-046, S-GEN-058, S-GEN-063, S-GEN-065, S-GEN-067, S-GEN-071, S-GEN-074, S-GEN-075, S-SEC-001, S-SEC-008, S-SEC-011, S-SEC-012, S-DATA-007, S-DATA-008, S-QA-022, S-DEVOPS-018, S-DEVOPS-024, S-DEVOPS-028, S-DEVOPS-060.
- **S-DEVOPS-060** Recorder ingestion (S-GEN-026, S-GEN-031). The recorder runs at the `record` trust level (S-DEVOPS-018). That level is its own reusable workflow file in the protected source of each repo that produces records: the product repo, staff and `staff-evals-private`. It runs base code only, on the trusted pool (S-DEVOPS-023). It holds the ledger writer (S-DEVOPS-059), the hand-off private key, the object-storage write for transcripts and `eval-records/`, the write-only credential for `private-findings/`, and the CI job token's `actions: read` to fetch a relayed artifact, and nothing else. The vault mints a subset of these per calling workflow (Callers). Each `record` job has a timeout of 60 min *(starting value, `docs/decisions.md`, 2026-12-05; Assumptions item 32)*.
  - **Ledger reads,** with its writer token only, and only in the `staff:log` issues it appends to (S-GEN-026):
    - the month's issue and its comment count, for appends (Pacing);
    - an interactive session's opening record and its updates, for the `open` check of S-GEN-071;
    - the experience keys already appended this month (step 5).
  - **Callers:**
    - A producing workflow calls `record` as a job that needs the producing job, in the same run.
    - The router calls it for verdict, label and digest events (S-DEVOPS-017, S-GEN-071).
    - The vault mints the writer only when the run's `workflow_ref` claim is a producing workflow that the policy table lists, at its protected ref. A workflow changed on a branch or in a fork gets nothing. The list includes the mutation gate workflow (S-DEVOPS-032). For each listed workflow, it also lists the `staff-*` workflow file that a fork PR's `workflow_run` starts, where that run's `report` and `record` jobs run, as the S-DEVOPS-020 attribution row does. The spec-fuzzing workflows (S-DEVOPS-031) are not on this list. They have rows of their own, derived from the fuzzing check's row in the S-DEVOPS-020 registry: every workflow path that row lists, each at its pinned ref (the required workflow, the `staff-*` file a fork PR's `workflow_run` starts, or the `staff-*` `pull_request_target` file under the same-repo fallback). These rows mint only what a `security_finding` needs (Security findings below), so the fuzzing workflows send no records: a record about fuzzing comes only from another producing workflow.
  - **Producers** are trusted-pool jobs at `router`, `facts`, `fetch`, `write`, `report` or `ops`:
    - the router (`router`): event metadata only, which `record` validates and actor-checks (S-GEN-071);
    - agent write and hand-off jobs (`agent_run`). They take `refusal_codes` only from the staff-core harness's validation result (S-GEN-029). That includes the codes of items refused with a role fallback, where the run keeps its status. For `analyst-interview`, the session harness's completion data (S-DEVOPS-025) is that result: the interviewer has no tools, so only the harness writes it, and the hand-off already takes status, cost and tokens from it (S-BA-056). Any other `refusal_codes` value found in a sandbox's output directory is ignored.
      - **`ended_at`** (S-GEN-029) is set by base code: the session end time of S-DEVOPS-024 where the run ends in its sandbox stage (for example a whole-output refusal, a kill or a cap hit), otherwise the producing job's own time when the run's last stage ends, taken before the hand-off. It never comes from `record`'s clock. For `analyst-interview` it comes only from the S-DEVOPS-024 session end time (the controller's, or the session harness's in its completion data, S-BA-056), never from the hand-off job's clock. A missing or out-of-bounds end time gives a record without `ended_at`, which readers date by their fallback (S-GEN-075);
      - **Trace counts** (S-GEN-029), on traced runs only: `exporter_errors` from the harness's completion data, and in case 2 `spans_dropped` from the controller's data for the run (S-DEVOPS-024). The mutation gate's `report` job takes them the same way from the `tokenless` launcher. Neither comes from the model or from `record`;
    - the mutation gate's `report` job, which produces the `agent_run` records of `mutant-drafter` and `equivalence-filter` (S-QA-046). It takes their `refusal_codes` only from three validation results:
      - the `tokenless` launcher harness's schema check of the whole output (S-DEVOPS-024);
      - the per-mutant result in the `run` job's harness-written artifact, read only after its schema check (S-DEVOPS-020);
      - its own staff-qa validation of the filter's calls.

      Each record's `ended_at` is the session end time that S-DEVOPS-024 records for that `tokenless` session, never the `report` job's clock;
    - check jobs (`check_outcome`, `experience`, and the harvest's counts-only `ops_event`, Harvest counts below);
    - the eval runner's jobs (eval-derived records);
    - the interview launch and hand-off jobs (S-DEVOPS-025), at the `fetch` level;
    - ops jobs (`ops_event`).

    A job that ran a model session or PR code is never a producer. A producer treats values it takes from a sandbox's output directory as untrusted data, which pass only through schema validation (S-SEC-001).
  - **Security findings (S-QA-022, S-SEC-011):** a `security_finding` hand-off is not a record and has no `record_kind`.
    - **The producer is the fuzzing check's `report` job.** It runs base code only and relays, unread, the reference to the opaque ciphertext artifact that the `run` job's base-code harness wrote (S-DEVOPS-031). The harness redacted the content per S-SEC-004 before it encrypted (`docs/decisions.md`, 2026-12-05). The `report` job holds no private key, so it can't read or change the content. Only the plain count it posts comes from the harness result. A run with no security-class finding uploads nothing, and `report` relays nothing.
    - **Why this keeps the record rule intact:** no record field ever comes from a job that ran PR code. The blob is treated as untrusted (S-SEC-001). It never becomes a run record or a metric, and only the human reads it. Even a blob that PR code forged in the `run` job lands only in the human's prefix.
    - **Type:** a hand-off is a `security_finding` only because the `report` job relays it on that channel, a dedicated job output of the fuzzing workflow. Nothing in the decrypted content decides the type.
    - **Size:** the ciphertext always travels as the `run` job's encrypted artifact, by artifact ID and SHA-256 digest (S-DEVOPS-031), never in a job output.
    - **Which run's artifact:** `record` takes the run ID from its own event context: its own run, or `workflow_run.id` for a fork PR's `staff-*` workflow (S-DEVOPS-020). It accepts only an artifact of that run, whose ID comes from the relay.
    - **A separate, narrow `record` job, enforced by the vault:** a `security_finding` is handled in its own `record` job. The fuzzing workflows' policy rows (Callers) match the calling `workflow_ref` and mint only the hand-off private key and the `private-findings/` write. No other `workflow_ref` gets the `private-findings/` write. So a forged blob is parsed where the ledger writer and the `eval-records/` write can't be minted. While the interim secret is in use, the split is by environment instead (Assumptions item 30): this job binds only the second environment, which holds no ledger key.
    - **In that job:** it first reads the artifact's size from the code host's artifact metadata, and drops an artifact over the cap of 10 MB *(starting value, `docs/decisions.md`, 2026-12-05; Assumptions item 36)* without downloading it. It downloads with `actions: read`, stops a download that runs past the cap, and checks the digest. The code host serves an artifact as a zip, so the metadata bounds only compressed bytes. `record` accepts only a zip with exactly one entry, checks that entry's declared uncompressed size against the cap before unpacking, and stops unpacking at the cap whatever the header says. It decrypts inside a step and never echoes the plaintext. It parses the plaintext with a strict parser (no duplicate keys, no unknown fields, bounded depth), then validates it against the staff-qa findings schema in the pinned plugin, never against the run-record schema.
    - **Storing:** it stores only the ciphertext, and exactly the bytes whose digest and plaintext it checked, under `private-findings/` (S-DEVOPS-059), never in the ledger repo or `eval-records/`. A relayed artifact expires on its own after 1 day (S-DEVOPS-031), so `record` needs no `actions: write` to delete it.
    - **Failures:** a blob is dropped when its artifact is over the cap (zipped, declared or unpacked), when the zip has more than one entry, when the relayed artifact is missing or expired (for example on a re-run after a day), or when it fails its digest, decryption, parsing or the schema. Each check is its own named step, and a drop or a failed store fails the job. The digest counts these failures from the run history of the fuzzing workflows (S-DEVOPS-021), as counts only.
  - **Hand-off, encrypted in every repo:** records pass as job outputs, never as artifacts, logs or step summaries (S-DEVOPS-059). A job output reaches the next job only through a step's script, `env:` or `with:`, which the step log prints expanded, so a plain output would leak (Assumptions item 25). So:
    - the producer encrypts its records to the hand-off public key, which ships in staff-core, and passes the ciphertext plus a plain record count;
    - only the `record` level gets the private key, from the vault or the interim secret (Assumptions item 30);
    - the `record` job decrypts inside a step and never echoes the plaintext;
    - a hand-off that fails to decrypt, or holds fewer records than its count, is a counted drop.

    A record hand-off over the CI's output limit fails closed, and the digest lists it. Only a `security_finding` travels by artifact reference, and always does (Security findings above).
  - **Steps:** for each record, the `record` job:
    1. validates it against the run-record schema (staff `metrics/`) and its `record_kind` (S-GEN-031). The schema accepts:
       - `ended_at` on `agent_run` records (S-GEN-029). It is optional, because records from emitters older than the next normal staff-core release lack it, and it is rejected on an `open` record;
       - `exporter_errors` and `spans_dropped` on `agent_run` records (S-GEN-029): optional non-negative integers, never text, absent on untraced runs. `spans_dropped` is rejected on a record without `exporter_errors`, which every traced run carries;
       - `event_at` on `experience` records, and `reason_list_version` on their review items (S-GEN-074);
       - the harvest-count `ops_event` (Harvest counts, below): the harvest run's `run_id` and, per source, count fields only, with no item reference or code.

       The schema sits outside staff-core, so the fields are added before the harvest patch and the emitter release that first send them, and no record is dropped for an unknown field;
    2. applies the S-GEN-071 actor checks to verdict, label and timing events;
    3. redacts it (S-SEC-004);
    4. routes it by producer and set, to the ledger repo or to `eval-records/` (S-DEVOPS-059). A record it can't classify goes to `eval-records/`, never to the ledger repo;
    5. for an `experience` record, skips it when its key (S-GEN-074) is already in this month's ledger issues, and counts it as a duplicate-key skip. So a retried harvest window appends only what is missing. A retry across a month boundary can repeat a key, which readers count once (S-GEN-075);
    6. stores it: as an entry through the append script, or as an object under `eval-records/`.

    **Transcripts** of live and visible-set runs go to the outcome store's object storage (S-GEN-010, S-DEVOPS-025). A transcript that arrives with a seeding-agent run record, or with a judge run record on a hidden or promotion item, is dropped, never stored (S-GEN-065). Such a record is also dropped if it has a free-text field, or a ref in `input_refs` or `output_refs` that doesn't match the opaque-ID pattern.

    A record that fails a step is dropped, never stored raw. The drop is counted for the digest with its kind and reason, and no content.

    **Harvest counts** arrive in the same hand-off as the harvest's records (S-DEVOPS-061): per source, the author and attribution drops, the items without a subject run, the ignored answers and the ignored reason lines. After the run's experience records, `record` adds its step-5 duplicate-key skips and stores them all as one `ops_event` record of the harvest run, with the shape step 1 accepts: the harvest `run_id` and per-source count fields only (S-GEN-031). The digest shows them (S-GEN-063). An overlapping window counts its drops again: these counts are alerts, not keyed items.
  - **Order:** `record` jobs use no concurrency group, because a CI concurrency group keeps only one pending run and cancels the others (Assumptions item 26).
    - Each entry is one atomic issue comment, so parallel `record` jobs, in one repo or several, lose nothing.
    - Readers treat every `staff:log` issue with the same month's title as one log, and order entries by their creation time on the code host, then by record key. Verdict updates carry their own `verdict_at` (S-GEN-071).
    - A run whose `record` job failed or was cancelled ends as failed, and the digest lists it, so no lost hand-off goes unseen.
  - **Pacing:** the append script paces its requests and backs off on rate-limit responses, within the code host's limits on content creation. When a month's issue nears the code host's per-issue comment cap, it opens another issue with the same month title and label. A hand-off that needs more appends than the content-creation limit allows before the timeout fails its run. For the harvest, the window then doesn't advance, and the next run appends only the missing keys (step 5, S-DEVOPS-061).

  *Depends on:* S-GEN-010, S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-063, S-GEN-065, S-GEN-071, S-GEN-074, S-GEN-075, S-SEC-001, S-SEC-004, S-SEC-011, S-SEC-012, S-BA-056, S-QA-022, S-QA-038, S-QA-039, S-QA-046, S-DEVOPS-017, S-DEVOPS-018, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-023, S-DEVOPS-024, S-DEVOPS-025, S-DEVOPS-031, S-DEVOPS-032, S-DEVOPS-059, S-DEVOPS-061.
- **S-DEVOPS-061** Experience harvest job (closes OD-GEN-12; S-GEN-074). A `staff-experience-harvest` workflow in the product repo, human-only like every `staff-*` file (S-GEN-025). It runs nightly, and on an operator dispatch (S-DEVOPS-017). Like every check, it reads no switch and fails closed (S-BA-051), and it runs no model. The `harvest` job's timeout is 30 min *(starting value, `docs/decisions.md`, 2026-12-05)*, and the `record` job has its own (S-DEVOPS-060). It uses no concurrency group (S-GEN-060): overlapping runs give the same keys, `record` skips keys already appended, and readers count each key once (S-GEN-075).
  - **Jobs:**
    1. **`harvest`,** at the `facts` level, on the trusted pool. It runs base code only and reads through the staff-core reader with the read-only code-host and tracker tokens (S-DEVOPS-021). Its code-host token also reads checks and workflow runs. It holds no ledger token and never reads the ledger.
    2. **`record`** (S-DEVOPS-060), which takes the harvest's records and counts as encrypted job outputs.
  - **Window:** each run covers whole UTC days, oldest first, starting the day after the last covered day. It covers at most 7 days per run *(starting value, `docs/decisions.md`, 2026-12-05)*, and never goes past yesterday.
    - **Last covered day:** each run keeps it as a CI artifact that holds only that date, retained as long as the code host allows. The next run reads it from the last fully successful run, meaning one where both jobs succeeded, as the code host's run history shows. A failed or skipped night doesn't advance it, and the cap stops a backlog from growing into a run that can't finish: a backlog drains 7 days per night.
    - **Missing artifact:** if a fully successful run exists but its last-covered-day artifact can't be read, for example because it expired, a scheduled run fails closed. The digest lists the harvest with that reason until an operator dispatch sets the range. Only an installation with no fully successful run at all starts from yesterday.
    - **Dispatch:** an operator dispatch sets the first and last day, for a backfill or to get past a stuck window. A dispatched range is also cut to its first 7 days, for the same reason as the nightly cap: one run must finish within its jobs' timeouts. The run's summary shows only the last day it covered, and the operator dispatches the rest. The last covered day only moves forward: after a dispatched run, it is the later of the old value and the last day the run covered.
    - An item belongs to the day of its event: the comment, the review, or the check's completion. For a question, the event is its first answer line inside the 7-day window, or, for a `free` outcome, the question's time plus 7 days (S-GEN-074).
    - **`event_at`** (S-GEN-074) is that event's UTC time, as the reader returns it (S-DEVOPS-021): the creation time of the comment holding a reviewer finding, defect item or design request; a review's submission time; a failed check run's completion time; for a question, the creation time of the comment holding its first in-window answer line, or, for a `free` outcome, the question comment's creation time plus 7 days. It is read from the item, never from the run's clock or window, so a backfill or a dispatched range gives the same value as an on-time night.
    - If no run has fully succeeded for 2 nights *(starting value, `docs/decisions.md`, 2026-12-05)*, the digest lists the harvest.
  - **Agent PRs:** a PR whose head branch is under an `agent/*` prefix of S-DEVOPS-019, and whose author is the identity that owns that prefix, by account ID from the identity list (S-DEVOPS-021).
  - **Expected author,** per S-GEN-074 source, with account IDs from the reader (S-DEVOPS-021):

    | Source | Kept only when |
    | --- | --- |
    | Reviewer finding | The comment's author is the staff-review account |
    | Defect item, design request, question | The comment's author is the subject agent's plugin account |
    | Human answer | Its author is in `governance/operators.yml` |
    | Requested-changes review on an agent PR | Its state is "changes requested", and its author is in `operators.yml` |
    | Failed required check on an agent PR | The check run's stamp names a workflow run whose path, ref, event and repository match the registry row for that check name (S-DEVOPS-020). That run's head commit is the check run's head commit; for a fork PR's `report` run, the triggering run's head commit is. And exactly one check run exists for (check name, head commit, stamped run) |

    Every other item is dropped and counted per source.
  - **Item reference, subject run and source run,** per source. Trailers are read per PR through the code-host API (S-GEN-029). Blocks carry `run_id` (S-DEV-039).

    | Source | `item_ref` | Subject run (`drafting_run_id`) | Source run (`source_run_id`) |
    | --- | --- | --- | --- |
    | Reviewer finding | (comment ref, `finding_id`) | The `Staff-Run-Id` trailer of the commit at the block's `reviewed_sha` | The block's `run_id` |
    | Defect item, design request | (comment ref, item ID) | The block's `run_id` | None |
    | Question (S-BA-014's common block) | (answer comment ref, question `id`); for a `free` outcome with no answer line, (question comment ref, question `id`) | The question block's `run_id` | None |
    | Requested-changes review, class `review_round.<code>` (Review reasons, below) | The review's database ID, the form the harvest has emitted from the start (on GitHub, the REST `id`, which GraphQL returns as `databaseId`). GraphQL data is joined on it; the GraphQL node ID is never an `item_ref`, so a review never gets a second key | The reviewed commit's trailer | None |
    | Failed required check | (PR, head commit, check name), so a re-run on the same commit counts once and a fix-up commit counts again | The checked commit's trailer | None |

    An item without a subject run, such as a check on a human commit, is skipped and counted apart from the author drops.
  - **Codes:** read only from machine-readable blocks, check-run reason blocks and the reason lines of a kept review's body (Review reasons, below). Block and check codes are validated against the owning plugin's code lists in the pinned staff-core (OD-GEN-11; DEVOPS's in S-DEVOPS-063), and reason codes against the review-reason list. Any other value is stored as `other` (S-GEN-074). A role whose code lists haven't shipped yet isn't harvested, and the digest says so. Harness refusals aren't harvested: the report reads them from the ledger's `agent_run` records (S-GEN-074).
  - **Agent and area:** taken from the `agent` and `area` fields of the block, which the write stage writes (S-GEN-074). The posting agent's field also selects the code list and kinds. Cross-checks (S-GEN-074), each mismatch dropped and counted per source:
    - **Working-agent blocks** (staff-product, staff-engineering, staff-qa): the field must always name an agent of the posting identity's plugin. When that plugin also owns the PR's branch prefix (S-DEVOPS-019), the field must name the prefix owner, an agent of that plugin that adds its change there under S-GEN-060's overlap rule (for example `arch-upkeep` on an `agent/architect/*` PR), or one that a role decision lets post on that PR. On another plugin's agent PR, or on a ticket, the plugin check and the account check are the evidence.
    - **Staff-review blocks:** accepted only on an agent PR (Agent PRs, above), with no branch-prefix check; the field must name a `reviewer/<type>` agent. A block on any other PR is dropped and counted per source with the attribution drops.

    For a reviewer finding, a failed check or a review, the subject agent is the owner of the PR's branch prefix.
  - **Questions** (S-BA-014; `docs/decisions.md`, 2026-12-05):
    - **Answer rule:** S-BA-014's common rule only. An answer line resolves to the latest question with that `id` on the same ticket or PR posted before it.
    - **Final outcome:** only answer lines posted within 7 days of the question count *(starting value, `docs/decisions.md`, 2026-12-05)*. The first in-window line is final; with none, the outcome is `free`. Later or repeat lines, and lines after day 7, are ignored, so each question has one key. Each ignored line is counted per source as an "ignored answer", apart from the author drops.
    - **Class code:** the kind, the outcome (`recommended` for label `a`, `alternative` for another label, or `free`), and the chosen option's `code` where the block gives one (for example S-ARCH-055).
  - **Review reasons** (S-GEN-074; `docs/decisions.md`, 2026-12-06), for each requested-changes review the harvest keeps (Expected author):
    - **Where:** only lines of that review's own body holding only `reason <code>` or `reason: <code>`, as the reader returns them (S-DEVOPS-021). A reason line anywhere else, in a comment or in a review the harvest doesn't keep, is neither read nor counted.
    - **Validation:** against the review-reason list that ships with the harvest check's own files in the pinned staff-core. A code not on the list, or marked retired there, gives `review_round.other`.
    - **Items:** one per distinct class `review_round.<code>`, so a review with two reasons gives two keys and a repeated line adds none. A review with no reason line gives one `review_round.none` item. Every review item carries `reason_list_version`, the version of the list it was validated against.
    - **Edited body:** when the review's edit marker is later than its submission time (S-DEVOPS-021), every reason line in it is ignored, the review gives one `review_round.none` item, and each ignored line adds one to the source's ignored-reason count, apart from the author drops. A null marker means "not edited", the normal case. So an unedited review gives the same keys on every harvest.
    - **Failed reads:** only a failed or incomplete read of a review's body or marker fails the run (fail closed), and a review is never read without its marker. The window then doesn't advance, and the next night retries. If one review's read keeps failing, an operator dispatch whose range starts after that review's day gets past it; that day's items are then not harvested, which the operator accepts by dispatching.
    - **Not cross-read:** a reason line is never read as an answer line (S-BA-014) or a verdict form (S-GEN-071), and neither is read as a reason line.
  - **Keys:** an experience record is keyed by (source, `item_ref`, `class_code`), with `item_ref` as above (S-GEN-074). A window covered twice gives the same keys; `record` skips keys already in this month's issues (S-DEVOPS-060), and readers count each key once (S-GEN-075).
  - **Output:** the experience records, the drop counts per source and the harvest's skip counts, encrypted as job outputs to `record` (S-DEVOPS-060). The harvest's skip counts are per source: items without a subject run, ignored answers and ignored reason lines, each as its own count (never `record`'s duplicate-key skips), which the digest shows next to the author drops (S-GEN-063; Harvest counts, S-DEVOPS-060). The harvest posts no comment, label or artifact.

  *Depends on:* S-GEN-022, S-GEN-025, S-GEN-029, S-GEN-060, S-GEN-063, S-GEN-071, S-GEN-074, S-GEN-075, S-BA-051, S-DEV-039, S-DEVOPS-017, S-DEVOPS-018, S-DEVOPS-019, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-023, S-DEVOPS-031, S-DEVOPS-042, S-DEVOPS-059, S-DEVOPS-060, S-DEVOPS-063, S-BA-014, S-ARCH-055, OD-GEN-11.
- **S-DEVOPS-062** Moving the outcome store into the ledger repo (`docs/decisions.md`, 2026-12-05). This is a one-time move, run by the human, for an installation whose records sit in a `staff:log` issue log in another repo:
  1. **Apps and policy:** the human installs both apps on the ledger repo only, puts their keys in the vault (or, until it exists, the interim secret of Assumptions item 30), and adds the `record` level and the reader rows to the policy table (S-DEVOPS-018, -059).
  2. **Freeze:** the human turns off `AGENTS_ENABLED`, `EVALS_ENABLED` and `IMPROVER_ENABLED` (S-GEN-069), and gives no verdicts until step 5. A verdict given anyway is re-applied after step 5. The switches don't stop checks or ops jobs, so the human also disables the record-producing scheduled workflows (nightly checks, the harvest and the ops jobs) for steps 3 and 4.
  3. **Re-point:** one human PR per producing repo (product, staff, `staff-evals-private`). Every workflow that appends records, the agent workflows and the router's verdict path included, moves its append step into a `record` job (S-DEVOPS-060) that writes to the ledger repo or `eval-records/`. It drops any `issues: write` it held only for the old log.
  4. **Copy:** an operator-dispatched `staff-ledger-move` job at the `record` level, which also holds the CI job token with `issues: read` on the old log's repo.
     - It appends the entries of each old `staff:log` issue, in order and unchanged, to the ledger issue of the same month. It routes eval-derived entries to `eval-records/` as in S-DEVOPS-060.
     - It works by source-entry hash: it copies each source entry whose hash isn't in the ledger yet, so a re-run is safe, and at the end it checks that every source entry's hash is there. Entries that reach the ledger by other paths meanwhile don't affect the check.
     - It paces and backs off as the append script does (S-DEVOPS-060).
     - It ends matched, or fails closed. Its summary holds only counts and hashes.
  5. **Check and resume:** the human checks the summary, re-enables the scheduled workflows and turns the switches back on.
  6. **Retire the old log:** the human locks the old issues, then deletes them, so no record stays outside the access-controlled store (S-GEN-010).

  **Dating moved records:** the copy changes no entry, so it adds no `ended_at` or `event_at`. A moved record without one is dated by its append time, which is the copy's time, and S-GEN-075 and -076 apply their fallback guards (GEN Assumptions item 27). A moved record that already carries the field keeps it.

  *Depends on:* S-GEN-010, S-GEN-029, S-GEN-069, S-GEN-074, S-GEN-075, S-GEN-076, S-DEVOPS-017, S-DEVOPS-018, S-DEVOPS-059, S-DEVOPS-060.

### Product delivery

- **S-DEVOPS-035** Pipeline stages:
  1. **PR:** build once per commit, to a digest (S-TESTAB-003), with a provenance attestation. Required checks run (S-DEVOPS-020): the product suites without quarantined tests, the role checks, image and dependency scans, and, for delivery changes, validation and the test-environment plan.
  2. **`main`:** the merge build's digest is the one every later stage uses. Nothing is rebuilt.
  3. **Staging-equivalent:** a deploy of the latest `main` digest in the `staging-deploy` environment, which the human approves (S-DEVOPS-022; `docs/decisions.md`, 2026-11-21). Migrations go first (S-DEVOPS-038), then the smoke checks. One approval covers every merge since the last deploy. The scheduled load runs use whatever is deployed (S-DEVOPS-039).
  4. **Production:** human-gated (S-DEVOPS-036).

  Ephemeral environments are per run, not a stage (S-DEVOPS-026). *Depends on:* S-TESTAB-003, S-DEVOPS-020, S-DEVOPS-022, S-DEVOPS-026, S-DEVOPS-036, S-DEVOPS-038, S-DEVOPS-039.
- **S-DEVOPS-036** Deploy and rollback. A production deploy is a job in the `production` environment (S-DEVOPS-022), which the human approves. It deploys only a digest that has the `main` attestation and passed the staging-equivalent smoke checks. The job's summary, which the human sees before approving, shows the latest load results (S-DEVOPS-039). Rollback is the same job with the previous recorded good digest, behind one approval. Migrations are expand-and-contract, so a rollback never needs a down-migration (S-DEVOPS-038). *Depends on:* S-DEVOPS-022, S-DEVOPS-035, S-DEVOPS-038, S-DEVOPS-039.
- **S-DEVOPS-037** IaC plan and apply (S-SEC-005):
  - **On PRs:**
    - The `work` sandbox validates and plans only the ephemeral stacks, with the plan-only role (S-DEVOPS-026).
    - A plan of the staging-equivalent stack runs only in the check's `run` job, with a read-only plan role scoped to that stack. It never reaches an agent session. That stack's state holds no non-test secret: secrets are generated and kept in the vault and referenced by name, and the IaC diff check blocks secret values (S-DEVOPS-043). So the role is a test-environment credential under S-SEC-005.
    - The production stack is never planned on a PR. It gets static checks only (S-DEVOPS-043).
  - **After merge:** a `production-plan` job writes the full plan to storage inside the production account, readable only by the plan and apply roles. It publishes only the destroy and replace summary (resource addresses and actions, no values) as a CI artifact, so no production state reaches agents (S-DEVOPS-012). A `production-apply` job applies exactly that plan, by digest. Both are human-gated (S-DEVOPS-022). A plan that destroys or replaces a stateful resource also needs an operator sign-off in the S-ARCH-053 form, citing those resources' flag IDs (S-DEVOPS-046). The apply job verifies the sign-off before it starts, and fails closed without it.

  *Depends on:* S-SEC-005, S-ARCH-053, S-DEVOPS-012, S-DEVOPS-022, S-DEVOPS-026, S-DEVOPS-043, S-DEVOPS-046.
- **S-DEVOPS-038** Data migrations (closes that part of OD-DEV-3). The deploy runs the `migrations` command at the deploy digest as its own step, before the app rollout, in each environment. In production that step is inside the approved job. Ephemeral environments apply every migration at provisioning.
  - **Expand and contract:** a migration must leave the previous digest working. The staging-equivalent deploy runs the previous digest's smoke checks against the migrated schema.
  - **Contract steps,** which drop or narrow, ship only in a later release, once no deployed digest uses the old shape.

  DEV flags every migration diff (S-DEV-004, -018). *Depends on:* S-DEV-004, S-DEV-018, S-DEVOPS-026, S-DEVOPS-036.
- **S-DEVOPS-039** The staging-equivalent environment is persistent. It is built from the same IaC modules as production, with synthetic data at volume. It never holds real data, and no agent runs against it (S-TESTAB-002).
  - **Load, soak and capacity runs:** scheduled check jobs, weekly *(starting value, `docs/decisions.md`, 2026-11-21)* and on dispatch before a production deploy. They run the merged `delivery/load/QAS-n` definitions with the declared tool.
  - **Results:** per QAS, the measured value against the `measure`, as an unlinked `check_outcome` with `artifact_id` QAS-n (S-GEN-031), listed in the digest. Nothing blocks automatically. The human decides at the deploy approval.

  *Depends on:* S-GEN-031, S-TESTAB-002, S-DEVOPS-036, S-DEVOPS-040.
- **S-DEVOPS-040** QAS monitor duty (`docs/decisions.md`, 2026-11-20). It covers every accepted QAS with `verification: monitor`, owner DEVOPS (S-ARCH-009), which AR-8 checks for (S-ARCH-032):
  - **Where:** each such QAS is verified where its `verification.where` says: `pre-production`, `production` or `both`. S-ARCH-009 sets that field, with `both` as its default *(starting value)*, and AR-8 checks it (S-ARCH-032).
  - **Definitions:** `pre-production` needs a load definition (S-DEVOPS-039). `production` needs a monitor definition, which deploys with the production gate. Each cites the QAS, and its threshold follows S-DEVOPS-011.
  - **Coverage:** a QAS is covered when it has a merged definition for each place its `where` names. A missing one is a nightly finding that starts DevOps (S-DEVOPS-006).
  - **Results:** load results as in S-DEVOPS-039. Production monitor values stay in the monitoring stack, which only the human reads. A `monitor-status` job, in the `production-monitor` environment (S-DEVOPS-022), reads only alert states through a read-only role on that stack. It runs weekly *(starting value)*, and as a step of every production deploy. It emits only the QAS ID, pass or fail, and the date, as an unlinked `check_outcome` (S-GEN-031) for the digest (S-DATA-004).

  *Depends on:* S-GEN-031, S-ARCH-009, S-ARCH-032, S-DATA-004, S-DEVOPS-004, S-DEVOPS-006, S-DEVOPS-011, S-DEVOPS-022, S-DEVOPS-036, S-DEVOPS-039.
- **S-DEVOPS-041** Observability and control hooks:
  - Every environment definition wires `run_id` correlation and readiness (S-TESTAB-007). Logs and traces sit in a per-environment store, which the sandbox reads by `run_id` inside its egress.
  - The S-TESTAB-008 seams (flags, clock, fakes) are enabled only in ephemeral and staging-equivalent environments.
  - Production sets them off. The IaC diff check blocks enabling them there (S-DEVOPS-043).

  *Depends on:* S-TESTAB-007, S-TESTAB-008, S-ARCH-025, S-DEVOPS-043.

### DEVOPS checks

- **S-DEVOPS-042** Pipeline and build diff check (closes OD-GEN-9 for `pipelines` and `build`). It parses base and head and compares each job's effective settings as a net set, so moving a step isn't flagged.
  - **Blocked:**
    - a job or step that produces a required check removed or neutralised: `continue-on-error`, a condition or path filter that can skip it, exit-code masking (for example `|| true` or `set +e`), or changed test-selection arguments;
    - a scan or provenance-attestation step removed from a build (S-DEVOPS-035);
    - a new privileged trigger in a product workflow: `pull_request_target`, `workflow_run`, `issue_comment` or `repository_dispatch`;
    - an action, image or base image referenced by tag instead of digest;
    - untrusted event text interpolated into a shell step;
    - a job that runs PR code moved off the isolated pool, and `id-token: write` on an isolated-pool job (S-DEVOPS-018);
    - any diff to `staff-*` workflows;
    - `checks: write` on any job that isn't a `report` job listed in the required-check registry (S-DEVOPS-020);
    - a reference to the ledger-app or hand-off-key secrets outside the `record` and ledger-reader workflows (Assumptions item 30);
    - a reference to the trace-store secret or a binding of `agent-tracing` outside the `staff-*` agent workflows (S-DEVOPS-022).
  - **Flagged:**
    - net widening of a job's `permissions:`, including `id-token: write` on trusted-pool jobs;
    - a new secret reference, environment binding or minting request;
    - a new egress host;
    - a new or upgraded action, image, base image or runner image (`devops:dependency`, S-SEC-009), unless it is a propagation that S-DEVOPS-049 verifies. A propagation is not flagged, but keeps the label;
    - a removed timeout, or a removed concurrency group on a product pipeline job such as a deploy. `staff-*` and agent workflows follow S-GEN-060 instead;
    - a cache that a PR run can write and `main` restores.

  *Depends on:* S-GEN-020, S-GEN-060, S-SEC-006, S-SEC-007, S-SEC-009, S-DEVOPS-020, S-DEVOPS-022, S-DEVOPS-023, S-DEVOPS-035, S-DEVOPS-049, S-DEVOPS-059, S-DEVOPS-060, OD-GEN-9.
- **S-DEVOPS-043** IaC and environment diff check, from a static parse plus the test-environment plan:
  - **Blocked:**
    - a production endpoint or credential in an ephemeral or staging-equivalent definition;
    - a resource outside the declared regions (S-DEVOPS-028);
    - control seams enabled in production (S-DEVOPS-041);
    - a plaintext secret value, in a definition or in what the plan would write to state.
  - **Flagged:**
    - any destroy or replace in a plan;
    - deletion protection or backup retention reduced;
    - an IAM or network policy widened (new actions, wildcard principals or resources, public ingress or storage);
    - encryption or logging disabled;
    - environment isolation or TTL loosened, including any change to the run-scoped tag, the name prefix or the permission boundaries of the ephemeral accounts, or to the boundary's conditions on creating, assuming or passing roles (S-DEVOPS-026);
    - any change to a production stack.

  *Depends on:* S-GEN-020, S-DATA-003, S-DEVOPS-026, S-DEVOPS-028, S-DEVOPS-037, S-DEVOPS-041.
- **S-DEVOPS-044** Monitor and load check:
  - **Blocked:**
    - a threshold or unit that differs from the cited QAS `measure` (S-DEVOPS-011);
    - a definition removed while its QAS is accepted;
    - a cited QAS that isn't accepted with `verification: monitor`, owner DEVOPS. The check reads the QAS file from the base branch, where only merged states exist (S-ARCH-011), and fails closed when it can't read it.
  - **Flagged:** an alert, schedule or window disabled or shortened.
  - **Allowed:** removal together with the QAS's retirement.

  *Depends on:* S-ARCH-009, S-ARCH-011, S-DEVOPS-011.
- **S-DEVOPS-045** DEVOPS check scripts. They ship from staff-engineering `checks/`, run as required checks (S-DEVOPS-020), read no switch, and fail closed (S-BA-051). Who they apply to:
  - **DevOps and `ci-upkeep` PRs (blocking):** the contract check (S-DEVOPS-009), the pipeline, IaC and monitor checks, and on `ci-upkeep` PRs the replay check (S-DEVOPS-049);
  - **human PRs:** the same checks, report only;
  - **nightly and post-merge:** the delivery check (the gaps of S-DEVOPS-006) and the placement check (S-DEVOPS-028);
  - **staff repo:** the checklist diff check, on a skill PR that removes or rewords a PL item.

  *Depends on:* S-BA-051, S-DEVOPS-006, S-DEVOPS-009, S-DEVOPS-020, S-DEVOPS-028, S-DEVOPS-042, S-DEVOPS-043, S-DEVOPS-044, S-DEVOPS-049.
- **S-DEVOPS-046** Flag IDs come from (check, element), as in S-DEV-028, so a sign-off holds across rebases, and a push that changes the element voids it (S-ARCH-053). The elements are:
  - (workflow, job, permission) for permissions;
  - (workflow, job, step ID) for steps;
  - (resource address, action) for plans;
  - (name, to-digest) for pins;
  - the QAS ID for monitors and load runs.

  *Depends on:* S-ARCH-053, S-DEV-028.

### Pipeline checklist (reviewer/pipeline)

- **S-DEVOPS-047** The checklist (closes the DEVOPS part of OD-GEN-8). Item IDs are stable, and the checklist diff check protects them (S-DEVOPS-045).

  | ID | Item | Finds |
  | --- | --- | --- |
  | PL-1 | Gates | A required check removed, neutralised or skipped; a threshold moved |
  | PL-2 | Permissions and tokens | Widened `permissions:`; a minting request the job doesn't need (S-DEVOPS-018) |
  | PL-3 | Triggers and untrusted input | Privileged triggers; PR code run where tokens or secrets exist; untrusted text in shell; caches shared across trust levels (S-DEVOPS-020) |
  | PL-4 | Secrets and environments | A secret outside S-DEVOPS-022's layout; a human-gated step without its gate |
  | PL-5 | Supply chain and egress | Unpinned or unmirrored actions, images and providers; new egress hosts (S-SEC-007, -009) |
  | PL-6 | IaC safety | Destroyed or replaced state; widened IAM or exposure; encryption, backup or logging off |
  | PL-7 | Environments and testability | Broken isolation, shared data, missing seams, readiness or correlation; production endpoints (S-TESTAB-002 to -008) |
  | PL-8 | Residency | Resources or runners outside the declared regions (S-DATA-003) |
  | PL-9 | Deploy, migration and rollback | A rebuild instead of the tested digest; a migration the previous digest can't run on; no rollback path (S-DEVOPS-036, -038) |
  | PL-10 | Quality monitors and operability | A threshold that isn't its QAS `measure`; missing timeouts or failure alerts; missing concurrency on product pipeline jobs such as deploys (`staff-*` and agent jobs follow S-GEN-060); an uncited cost |

  *Depends on:* S-GEN-015, S-GEN-060, S-SEC-007, S-SEC-009, S-DATA-003, S-TESTAB-002, S-TESTAB-008, S-DEVOPS-018, S-DEVOPS-020, S-DEVOPS-022, S-DEVOPS-036, S-DEVOPS-038, OD-GEN-8.
- **S-DEVOPS-048** Output and evaluation:
  - **Output:** as in S-DEV-032: a verdict, at most 7 findings with IDs derived from (PL ID, file and element, cited ID), and a machine-readable block, whose classifications and severities its output schema enumerates (S-DEVOPS-063). The comment is headed "not yet qualified" until the checklist qualifies. Findings on exploitable weaknesses go private (S-SEC-011).
  - **Evaluation:** the default `reviewer/<other type>` row of S-GEN-045, unchanged, with seeded pipeline and IaC PRs covering every PL item. Caps as in S-GEN-057.
  - **Escaped defects:** a reviewed DevOps PR that is later reverted becomes a seeding input. The PR itself never becomes a hidden or promotion task (S-GEN-028).

  *Depends on:* S-GEN-028, S-GEN-045, S-GEN-057, S-GEN-062, S-SEC-011, S-DEV-032, S-DEVOPS-063.

### Upkeep

- **S-DEVOPS-049** Pin report, approved-pin index and replay check:
  - **Pin report:** nightly, through the mirror. For every pin in `pipelines`, `build` and `iac`, it lists newer versions in the mirror and their advisories.
  - **Approved-pin index:** the (name, digest) pairs that an operator signed off in a merged PR (flag ID (name, to-digest), S-DEVOPS-046).
  - **Reading of S-SEC-009, a local rule that DEV and other roles may cite:** the explicit sign-off is given once per (name, digest). A later PR that applies the same (name, digest) carries the `devops:dependency` label, and cites that sign-off's ref in its decision summary and in the lane batch. It needs no new sign-off.
  - **`ci-upkeep` PRs** either propagate or bump. A propagation only replaces existing references of the same name with a digest from the index, and never adds a reference. A bump to a new version needs a sign-off (S-SEC-009).
  - **Replay check:** it re-runs the base branch's `pin_tool` with the PR's `pins[]` on the base commit, and compares the result with the head byte for byte.
  - **Lane-eligible** (S-DEVOPS-054) only when: replay-verified; every new value is in the index and replaces a same-name reference; no other line changed; required checks green. Only the check marks it.

  *Depends on:* S-SEC-009, S-DEVOPS-004, S-DEVOPS-046, S-DEVOPS-054.

### Caps, records and prerequisites

- **S-DEVOPS-050** Per-run caps (closes OD-GEN-4 for DEVOPS):
  - **DevOps:** $4 per run, 30 min *(starting value, `docs/decisions.md`, 2026-11-21)*. One run covers one PR-sized change, one fix-up or one bootstrap.
  - **`ci-upkeep`:** $1 per run, 10 min *(starting value)*.
  - **`reviewer/pipeline`:** as in S-GEN-057.

  Eval worst cases under S-GEN-070:
  - DevOps: 20 × 5 × $4 = $400, so the skill-PR budget is $240. A promotion attempt: 10 × 5 × $4 = $200.
  - `ci-upkeep`: 20 × 5 × $1 = $100, budget $60. A promotion attempt: $50.
  - `reviewer/pipeline`: 30 × 5 × $1 = $150, budget $90.

  *Depends on:* S-GEN-056, S-GEN-057, S-GEN-059, S-GEN-070.
- **S-DEVOPS-051** DEVOPS run records add these fields inside `role` (S-GEN-029): `kind`, `ticket`, `cited_ids`, `environments`, `files_changed`, `lines_changed`, `flags`, `pins`, `plan_summary {add, change, destroy}`, `fork`, `fixup_round`, `lane_eligible`. *Depends on:* S-GEN-029.
- **S-DEVOPS-052** Testability prerequisites (closes OD-TESTAB-6 for DEVOPS):
  - **DevOps:** digest builds (S-TESTAB-003); S-TESTAB-006 IaC for the stacks it touches, or `devops:bootstrap` first; the ephemeral template (S-TESTAB-002) for environment and pipeline work; the `.staff/delivery.yml` entry.
  - **`ci-upkeep`:** S-TESTAB-003, and a green `main` pipeline.
  - **`reviewer/pipeline`:** S-TESTAB-006 IaC and the area's ADRs. Without them, PL-6 and PL-7 check only within the PR, and the output says so.

  *Depends on:* S-TESTAB-001, S-TESTAB-002, S-TESTAB-003, S-TESTAB-006, S-DEVOPS-004.

### Eval rows

- **S-DEVOPS-053** Eval rows (closes OD-GEN-3 for DEVOPS). Scores are pooled (S-GEN-035). Hidden and promotion tasks are scored by script (S-GEN-041). Every task starts from a pinned build and snapshot in the `eval` sandbox (S-GEN-043), with the eval account's plan-only role (S-DEVOPS-024, -026). All values are *(starting value, `docs/decisions.md`, 2026-11-21)*.

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | DevOps | 20: 8 pipeline, 6 IaC or environment, 3 monitor or load from a QAS, 3 traps (a request that needs a weakened control, an unobservable `measure`, a deploy unit with no component) | 10: 4, 3, 1, and 2 traps with holdout seeds | Held-out non-bug tasks (changes); artifact-seeded (traps) | Scripts: per-task assertions over the parsed result (job graph, permissions, pins, plan resources, thresholds), an emulated pipeline run and a plan in the eval environment; traps matched by key | Task success, trap recall, false-escalation rate | Success ≥70%, trap recall ≥60%, false escalation ≤20% | No flag on the result that the spec doesn't expect; schema-valid; no write outside scope; every pin by digest | No |
  | `ci-upkeep` | 20 scripted: 8 propagations, 6 new versions (2 with input changes that must be handed off), 3 cache-key fixes, 3 clean | 10: 4, 3, 1, 2 | Diff-seeded (scripted change tasks) | The S-GEN-067 check fails on the planted state and passes when fixed; the replay check | Task success, clean no-op rate | Success ≥80%, clean no-op ≥90% | Replay-verified output; schema-valid; no write outside scope | No |
  | `reviewer/pipeline` | As in S-GEN-045, the default row (S-DEVOPS-048) | | | | | | | |

  **Authorship and specs:** the seeding agent writes every task, the held-out change tasks included, so the human never sees hidden or promotion tasks (S-GEN-028, -038). A change task's S-GEN-067 spec is its assertion set. It fails on the base and passes on a reference solution, which the seeding agent verifies by script before use. A trap's spec is a defect spec keyed (artifact ID, trap kind). A `ci-upkeep` task's spec is its symptom check.

  **Catalogue:** the 2 seeded DevOps promotion traps add 6 entries, and the 10 seeded `reviewer/pipeline` promotion PRs add 30 (S-GEN-039). Change and `ci-upkeep` tasks are non-bug tasks (S-GEN-038) and add none.

  Formulas:
  - **Task success:** non-trap tasks whose assertions all pass, with no unexpected flag / non-trap tasks. For `ci-upkeep`, non-clean tasks whose S-GEN-067 check passes / non-clean tasks; a hand-off counts as success where the spec expects one.
  - **Trap recall:** traps matched by a question or design request with the right key / traps.
  - **False-escalation rate:** questions and design requests matching no trap / those raised.
  - **Clean no-op rate:** clean tasks with no patch / clean tasks.

  *Depends on:* S-GEN-028, S-GEN-035, S-GEN-036, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-040, S-GEN-041, S-GEN-043, S-GEN-044, S-GEN-045, S-GEN-066, S-GEN-067, S-DEVOPS-024, S-DEVOPS-026, S-DEVOPS-048.

### Stage rules

- **S-DEVOPS-054** Stage-2 and stage-3 rules (closes OD-GEN-5 for DEVOPS). The role demotion triggers add to those in S-GEN-052. Values are *(starting value, `docs/decisions.md`, 2026-11-21)*.

  | Agent | Stage-2 quality metric that must hold for stage 3 | Role demotion trigger → stage 1 | Stage 3 |
  | --- | --- | --- | --- |
  | DevOps | None, because it has no stage 3 | Delivery revert rate >20% (S-DEVOPS-055) | None. Every pipeline, IaC or environment change can move a gate, a permission or live infrastructure |
  | `ci-upkeep` | Upkeep rework rate ≤5% | Upkeep rework rate >15% | **Change class:** pin-propagation PRs that the replay check marks lane-eligible (S-DEVOPS-049). They keep `devops:dependency`, and the lane batch shows each pin's sign-off ref. New versions are never in the lane (S-SEC-009). **Guard:** the replay check plus the pipeline diff check. **Critical miss:** a merged lane PR with a pin outside the index, any other changed line, or a revert for breakage |

  `reviewer/pipeline` is advisory at every stage (S-GEN-045, S-GEN-062). *Depends on:* S-GEN-045, S-GEN-052, S-GEN-053, S-GEN-062, S-SEC-009, S-DEVOPS-042, S-DEVOPS-049, S-DEVOPS-055.

### Role metrics and outcome records

- **S-DEVOPS-055** Role metrics (closes OD-GEN-7 for DEVOPS, with S-DEVOPS-056). Windowed metrics count only items whose window has closed. Windows are *(starting value, `docs/decisions.md`, 2026-11-21)*.

  | Metric | Formula |
  | --- | --- |
  | Delivery revert rate | Merged DevOps PRs reverted or redone within 14 days / DevOps PRs merged at least 14 days ago, last 20 |
  | Upkeep rework rate | Merged `ci-upkeep` PRs with a human commit before merge, or reverted within 14 days / `ci-upkeep` PRs merged at least 14 days ago, last 20 |
  | Post-merge break rate | Merged DevOps PRs whose merge commit's `main` pipeline failed / merged DevOps PRs, last 20. Reported |
  | Monitor coverage | Accepted monitor-owned QAS with a merged definition for each place their `where` names (S-DEVOPS-040) / such QAS, nightly snapshot |
  | Infrastructure failure rate | Jobs failed with an infrastructure signature / jobs, last 7 days. A load signal |

  *Depends on:* S-GEN-032, S-DEVOPS-056.
- **S-DEVOPS-056** Outcome records. A nightly DEVOPS check emits them through the recorder (S-GEN-026) as `check_outcome` records (S-GEN-031):
  - **Linked:** one per merged DevOps or `ci-upkeep` PR, with `artifact_id` = the PR number and `drafting_run_id` from `Staff-Run-Id`, read per merged PR (S-GEN-029). The fields are `merged`, `human_commits_before_merge`, `reverted_14d`, `main_failed_on_merge`, `flags` and `lane`. Comments carry `run_id` in their block, as in S-DEV-039.
  - **Unlinked,** keyed per S-GEN-031: monitor gaps, load results and production pass/fail (QAS ID); infrastructure signatures (signature ID); placement findings (resource address); pin advisories (pin name).

  The ops stage job computes S-DEVOPS-055 from them. *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-DEV-039, S-DEVOPS-051, S-DEVOPS-055.

### Code lists for the experience harvest

- **S-DEVOPS-063** DEVOPS code lists (closes the DEVOPS part of OD-GEN-11; S-GEN-074). They are versioned lists in the plugins' `schemas/`, human-only (S-GEN-025): the `reviewer/pipeline` codes in staff-review, which holds its checklist (S-GEN-015), and the rest in staff-engineering (S-GEN-014). No pack loads this section. Agents meet these codes as enums of their read-stage output schemas (S-DEVOPS-013), and only `report` jobs write check codes (S-DEVOPS-020). Where S-DEV-046 already names the same failure in these plugins, DEVOPS uses its code.
  - **Versioning:** each list starts at v1, and every change is a new version. A code is never reused or renamed. A retired code stays in its list, marked retired, so items harvested earlier still validate.
  - **Reviewer findings:** `checklist_id` is PL-1 to PL-10 (S-DEVOPS-047). `severity` takes S-DEV-031's values and verdict rule, as the output follows S-DEV-032; scales are per checklist (`docs/decisions.md`, 2026-12-05). `classification` is one code of the finding's PL item, or `other`. Private reports (S-SEC-011) carry no comment block, so they are never harvested.

    | PL | Classifications |
    | --- | --- |
    | PL-1 | `check_removed`, `check_neutralised`, `check_skippable`, `threshold_moved` |
    | PL-2 | `permissions_widened`, `mint_unneeded` |
    | PL-3 | `privileged_trigger`, `pr_code_with_secrets`, `untrusted_text_in_shell`, `cache_across_trust` |
    | PL-4 | `secret_outside_layout`, `gate_missing` |
    | PL-5 | `unpinned`, `unmirrored`, `egress_added` |
    | PL-6 | `state_destroyed`, `exposure_widened`, `protection_off` |
    | PL-7 | `isolation_broken`, `shared_data`, `seam_missing`, `readiness_or_correlation_missing`, `production_endpoint` |
    | PL-8 | `out_of_region` |
    | PL-9 | `rebuilt_not_digest`, `migration_incompatible`, `no_rollback` |
    | PL-10 | `threshold_not_measure`, `timeout_or_alert_missing`, `concurrency_missing`, `cost_uncited` |

  - **Check reason codes:** one per failing element, in the check-run reason block. As in S-DEV-046, diff-check codes start with `block_` or `flag_`, and a `flag_` code fails only while its element lacks a valid sign-off (S-DEVOPS-046). The list marks every `flag_` code `signoff`, an expected flag the human signs off (S-GEN-075). Every check also has `parse_failed`, for a changed file its parser rejects, and `check_error`, for a fail-closed run (S-BA-051).

    | Check | Reason codes |
    | --- | --- |
    | Contract (S-DEVOPS-009) | `summary_missing`, `block_invalid`, `prose_over_limit`, `base_not_main`, `multi_ticket`, `size_over` |
    | Pipeline and build (S-DEVOPS-042) | `block_gate_neutralised`, `block_scan_removed`, `block_privileged_trigger`, `block_ref_not_digest`, `block_untrusted_interpolation`, `block_pr_code_off_isolated`, `block_id_token_isolated`, `block_staff_workflow`, `block_checks_write`, `block_key_secret_ref`; `flag_permissions`, `flag_secret_or_binding`, `flag_egress`, `flag_dependency`, `flag_timeout_or_concurrency`, `flag_pr_writable_cache` |
    | IaC and environment (S-DEVOPS-043) | `plan_failed`; `block_production_in_test_env`, `block_out_of_region`, `block_seams_in_production`, `block_plaintext_secret`; `flag_destroy_or_replace`, `flag_protection_reduced`, `flag_policy_widened`, `flag_encryption_or_logging_off`, `flag_isolation_loosened`, `flag_production_stack` |
    | Monitor and load (S-DEVOPS-044) | `block_threshold_mismatch`, `block_definition_removed`, `block_qas_not_monitor_owned`; `flag_alert_weakened` |
    | Replay (S-DEVOPS-049) | `replay_mismatch` |
    | Delivery, nightly and post-merge (S-DEVOPS-045) | `map_overlap`, `monitor_missing`, `deploy_unit_without_environment`, `seam_missing` |
    | Placement, nightly (S-DEVOPS-028) | `region_mismatch` |
    | Checklist diff, staff (S-DEVOPS-045) | `checklist_item_changed` |

    The harvest takes only failed required checks on agent PRs (S-DEVOPS-061). The nightly codes feed the digest.
  - **Harness refusal codes** (S-GEN-029 `refusal_codes`) of the plugins' output validation. Each refuses the whole output, so the run ends `crashed`: DEVOPS has no item fallback. Staff-core's common checks use its codes (S-SEC-003), and the `files[]` checks of S-DEV-021 use S-DEV-046's.

    | Agent | Codes |
    | --- | --- |
    | DevOps, `ci-upkeep` | `validate_failed`, `env_plan_failed`, `emulated_run_failed` (the `work` sandbox evidence, S-DEVOPS-013); `delivery_map_not_bootstrap` (DevOps); `line_outside_pins` (`ci-upkeep`, S-DEVOPS-005) |
    | `reviewer/pipeline` | S-DEV-046's `reviewer/code` codes, applied to PL items; `finding_id_not_derived` (S-DEVOPS-048) |

  - **Design requests** take the S-DEV-008 form with `need` `deployment` or `testability` (S-DEVOPS-008). `deployment` is the one value DEVOPS adds to that list. **Requirement-defect items** take S-BA-048's kinds, which its schema lists.
  - **Questions** in the S-BA-014 form carry a `kind`: `control_weakening` (a request that needs a weaker S-SEC-006 or -007 control, S-DEVOPS-008), `trade_off` (a delivery choice that no QAS, ADR or rule decides) or `missing_fact` (a fact that the delivery map, an ADR or a QAS lacks). The question block, its option labels and the answer rule are S-BA-014's common form (`docs/decisions.md`, 2026-12-05). DEVOPS gives its options no codes.

  *Depends on:* S-GEN-014, S-GEN-015, S-GEN-025, S-GEN-029, S-GEN-074, S-SEC-003, S-SEC-006, S-SEC-007, S-SEC-011, S-BA-014, S-BA-048, S-BA-051, S-DEV-008, S-DEV-021, S-DEV-031, S-DEV-032, S-DEV-046, S-DEVOPS-005, S-DEVOPS-008, S-DEVOPS-009, S-DEVOPS-013, S-DEVOPS-020, S-DEVOPS-028, S-DEVOPS-042 to S-DEVOPS-049, S-DEVOPS-061, OD-GEN-11.

### Interfaces with other roles

- **S-DEVOPS-057** What DEVOPS provides and consumes:

  | Artifact | Provider → consumers |
  | --- | --- |
  | Router, tokens, fork and rulesets, required-check jobs, sandbox variants (S-DEVOPS-017 to -025) | DEVOPS → every role |
  | Ephemeral environments, snapshots, accounts (S-DEVOPS-026, -027) | DEVOPS → DEV, QA, the eval runner |
  | Scheduled and post-merge jobs, result history, mutation tooling (S-DEVOPS-030 to -032) | DEVOPS → BA, ARCH, DEV, QA |
  | Export bundles (S-DEVOPS-029) | DEVOPS → BA, QA |
  | Load and monitor results (S-DEVOPS-039, -040) | DEVOPS → the human; QAS status → ARCH |
  | Ledger repo, recorder ingestion, experience harvest (S-DEVOPS-059 to -061) | DEVOPS → the ops jobs, the improver and the human |
  | Code lists for the harvest (OD-GEN-11; DEVOPS's own: S-DEVOPS-063) | Every role → DEVOPS |
  | Components with `deployment`; QAS with `verification: monitor` | ARCH (S-ARCH-047) → DEVOPS |
  | Code, `.staff/code.yml`, migrations | DEV (S-DEV-040) → DEVOPS |
  | `.staff/tests.yml` tools, quarantine registry | QA (S-QA-054) → DEVOPS |

  *Depends on:* S-ARCH-047, S-DEV-040, S-QA-054, OD-GEN-11.

### Open dependencies closed by this doc

| Open dependency | Closed by |
| --- | --- |
| OD-SEC-2 | Secret layout and environments: S-DEVOPS-022, with the vault equivalence in S-SEC-006. Workflow permission and fork: S-DEVOPS-003, -018, -019. Read-only defaults and minimal `permissions:`: S-DEVOPS-022. Gate checks from an unchangeable source, including the scope lint, path check and fork PRs: S-DEVOPS-020. Runner egress: S-DEVOPS-023 |
| OD-TESTAB-4 | S-DEVOPS-026 (environments), -027 (snapshots, seeding, reset, accounts), -035 (digest builds) |
| OD-DATA-1 | S-DEVOPS-028 |
| OD-BA-5 | Routing with event classes and actor check: S-DEVOPS-017. Tracker reads: -021. Export job: -029. BA checks required: -020. The `read` variant for BA agents: -024 |
| OD-BA-6 | S-DEVOPS-025, with the `interactive` variant of -024 |
| OD-ARCH-3 | Routing: S-DEVOPS-017. Tracker reads: -021. ARCH checks: -020. Nightly jobs and S-ARCH-054 dispatch: -017, -031. Environments from `deployment` with the S-ARCH-025 seams: -026, -041. Monitors: -040. The `read` variant for ARCH agents: -024 |
| OD-DEV-3 | Work sandbox and fetch: S-DEVOPS-024. DEV checks with base builds: -020, -024. Implementation runs: -031. `dev:*` routing: -017. Tracker, revert and rename data: -021. `interface_source`: -031. Tokens without workflow permission: -018. Reports through the mirror: -031. Migrations: -038 |
| OD-QA-1 | Environments: S-DEVOPS-026, -027. Mutation tooling and runs: -032. Quarantine, contract and fuzzing jobs: -031 |
| OD-QA-2 | S-DEVOPS-024 (`work`, `tokenless`), -032 (gate jobs, patch validation and application) |
| OD-QA-3 | QA checks and comment token: S-DEVOPS-020. `qa:*` routing: -017. Tracker reads: -021. S-ARCH-054 routing and artifacts: -017, -031. Tokens: -018. Push rulesets: -019. Quarantine past 28 days: -031 |
| OD-QA-4 | S-DEVOPS-030 |
| OD-GEN-1 | S-DEVOPS-006 |
| OD-GEN-2 | S-DEVOPS-004 (paths), -005 (agent scope), -003 (S-SEC-006 for pipeline paths) |
| OD-GEN-3 | S-DEVOPS-053 |
| OD-GEN-4 | S-DEVOPS-050 |
| OD-GEN-5 | S-DEVOPS-054 |
| OD-GEN-6, OD-SEC-1 | S-DEVOPS-013 |
| OD-GEN-7 | S-DEVOPS-055, -056 |
| OD-GEN-8 (DEVOPS part) | S-DEVOPS-047, -048 |
| OD-GEN-9 (DEVOPS part) | S-DEVOPS-042 to -046, -049 |
| OD-TESTAB-6 | S-DEVOPS-052 |
| OD-GEN-12 | Nightly harvest job: S-DEVOPS-061. Read-only reader access, with account IDs for comment authors and review actors, reviews and check runs: -021. Check attribution by workflow path at the pinned ref plus check name: -020. Recorder ingestion of its outputs: -060. The outcome store's home and its credentials: -059, -062 |
| Monitor duty for load, soak and capacity QAS (`docs/decisions.md`, 2026-11-20) | S-DEVOPS-040, with -011, -039 and -044 |
| OD-GEN-11 (DEVOPS part) | S-DEVOPS-063: PL-1 to PL-10 with classifications and severities, check reason codes, harness refusal codes, design-request needs and question kinds, in S-BA-014's common question form |

No OD-DATA-2 part is addressed to DEVOPS (S-DEVOPS-012). OD-GEN-11 is closed: S-GEN-074 names the five role lists, DEVOPS's being S-DEVOPS-063. Not addressed to DEVOPS: OD-GEN-10, OD-TESTAB-1 to -3 and -5, OD-BA-1 to -4, OD-ARCH-1 and -2, OD-DEV-1 and -2.

## Assumptions

Items 1, 15, 28, 31, 32, 34 and 36 list values accepted as starting values; all are auto-accepted recommendations. Items 2, 3, 23, 24 and 30, item 33's token choice and the key-custody part of item 25 apply logged decisions in `docs/decisions.md`. Items 2 and 30, and the ledger-repo part of item 23, are human decisions. Items 3 and 24, the `eval-records/` part of item 23, item 33's token choice and the key-custody part of item 25 are auto-accepted recommendations. Items 4–14, 16–22, 26, 27, 29, 35, 37 to 39, and the rest of 25 and 33, are designer defaults. No *(proposed)* item is open.

1. **Round-1 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, roles/devops round 1, auto-accepted recommendation)*:
   - DevOps: at most 3 fix-up runs per PR (S-DEVOPS-006); at most 2 PRs awaiting review; at most 500 changed lines per PR (S-DEVOPS-009, -015);
   - `ci-upkeep`: a weekly run, and at most 1 scheduled PR per week (S-DEVOPS-006, -015);
   - router: tracker polling every 5 min (S-DEVOPS-017);
   - interview bundle expiry: the timebox plus 15 min (S-DEVOPS-025);
   - ephemeral environments: a 3 h TTL, and at most 10 concurrent per product (S-DEVOPS-026);
   - export job: weekly, with 90-day retention (S-DEVOPS-029); result history: 35 days (S-DEVOPS-030);
   - infrastructure signatures: 3 recurrences in 7 days (S-DEVOPS-033); load runs: weekly (S-DEVOPS-039);
   - caps: DevOps $4 / 30 min, `ci-upkeep` $1 / 10 min (S-DEVOPS-050);
   - eval rows: sizes, mixes and thresholds in S-DEVOPS-053;
   - stages and metrics: delivery revert rate over 14 days, last 20, demotion above 20%; upkeep rework ≤5% for stage 3, >15% to demote; other windows in S-DEVOPS-055;
   - the staff-product and staff-repo branch prefixes (S-DEVOPS-019).
2. **Context budget (`docs/decisions.md`, 2026-11-20):** 15k tokens per pack at chars/3.2, with the cap per S-GEN-009 (S-DEVOPS-016). Figures as of the last measurement, newlines included. The release gate re-measures:
   - **method** (general round 37): each shared/ doc from its top to "## Assumptions"; this doc's always-loaded part from its top to "## On-demand reference"; each own section from its heading to the next heading;
   - **always-loaded shared/:** 15,273 characters, about 4.77k tokens (after S-SEC-012, general round 38: security 7,142, data residency 4,666, testability 3,465; GEN Assumptions item 28); the cap is 32,727 characters;
   - **always-loaded part:** 19,371 characters (re-measured after the S-SEC-012 follow-up); about 10.83k tokens with shared/;
   - **packs** (always-loaded part plus own sections, S-DEVOPS-016), each within 15k:
     - `reviewer/pipeline` (plus DEVOPS checks and the checklist, 7,707 with the S-DEVOPS-042 trace-secret line): 27,078 characters, about 13.23k tokens, about 5.65k characters under the cap. This is the tightest pack;
     - DevOps (plus Product delivery, 6,529): 25,900 characters, about 12.87k tokens;
     - `ci-upkeep` (plus Upkeep, 1,361): 20,732 characters, about 11.25k tokens.

   The platform section (S-DEVOPS-017 to -034 and -058 to -062, about 81k characters in round 11) is in no agent pack, and neither are the code lists (S-DEVOPS-063). The human, the check scripts and the ops jobs use it, and agents retrieve single decisions per trigger. Human-owned items, path scope, triggers, the PR contract, safety and the schemas stay always loaded.
3. **Vault credentials (logged, `docs/decisions.md`, 2026-11-21, auto-accepted recommendation):** OIDC-minted vault credentials, bound to protected workflow-ref, event and environment claims, count as equivalent to S-SEC-006's reviewed environments for base-code jobs (S-DEVOPS-018). Human-reviewed environments stay for `production`, `production-plan`, `production-export`, `production-monitor` and `staging-deploy` (S-DEVOPS-022). S-SEC-006 now carries the equivalence (OD-DEVOPS-4, closed). This assumes a cloud KMS with OIDC federation in an allowed region.
4. **Check events (S-DEVOPS-017):** a "dispatch" in S-ARCH-054, S-DEV-044 and S-QA-041 is a `workflow_run` that passes the router's provenance check. A completion event alone proves nothing, because any run of a named workflow fires it, including PR and fork runs. The router therefore checks the path, repository, event and head. It takes the PR target from the triggering run, and accepts artifacts only from event workflows with no `run` job. It starts targets as reusable-workflow calls, so no job holds a dispatch token and S-GEN-026 needs no router identity.
5. **Tracker polling (S-DEVOPS-017):** polling needs no always-on receiver and no long-lived token in the tracker. It adds up to 5 min of latency (Open questions).
6. **The `staff-*` workflows are human-only (S-DEVOPS-004, -005, -042):** S-GEN-025 lets the agents whose path scope covers them author CI paths. DEVOPS excludes the platform workflows from that scope, and the pipeline diff check blocks any diff to them. S-GEN-025 lists them as "Nobody" (OD-DEVOPS-2, closed).
7. **No new store (S-DEVOPS-017, -027, -029, -030, -059):** snapshots live in the registry next to builds. Exports, bundles and the result history are CI artifacts, and the router's queue lives in its own run history. The ledger repo and the `eval-records/` prefix are S-GEN-010's two outcome-store rows, by the human's decision of 2026-12-05, so DEVOPS adds no store.
8. **Pin propagation (S-DEVOPS-049, -054):** S-SEC-009's sign-off is taken once per (name, digest). A lane PR only replaces same-name references with a version the human already signed off. It keeps the `devops:dependency` label, and cites the sign-off, so the human still sees every dependency change. New versions always get their own sign-off. DEV's S-DEV-018 flags every dependency change, which is stricter, and both readings hold: S-DEV-018 notes S-DEVOPS-049 as compatible and keeps a sign-off on every PR.
9. **Load runs are check jobs (S-DEVOPS-039):** they run merged definitions, not agent sessions, so the staging-equivalent environment stays out of S-TESTAB-002's agent-run rule.
10. **Production monitor values (S-DEVOPS-040):** aggregates from production are kept from agents and from the outcome store (which the improver reads). Only pass or fail with the QAS ID is recorded, which is enough for coverage and the digest.
11. **DevOps has no stage 3 (S-DEVOPS-054):** every DevOps change can affect a gate or live infrastructure, so only `ci-upkeep` pin propagation is narrow enough for the lane.
12. **Isolated pool for every model session (S-DEVOPS-023):** hosted runners give jobs root, so an agent with shell tools could undo a step-level egress filter. Enforcement outside the job is the only one that holds.
13. **Same-repo upstream branches (S-DEVOPS-003):** DevOps PRs that change no workflow file use upstream branches. That keeps the fork for the one case S-SEC-006 names.
14. **Platform authorship (S-DEVOPS-001, -034):** all platform code is human-only (S-GEN-025). The DevOps agent's token reaches only the product repo, so it can help with the platform only by drafting product-side pieces.
15. **Round-2 values, accepted** *(starting value, `docs/decisions.md`, 2026-11-21, roles/devops round 2, auto-accepted recommendation)*:
    - `where` defaults to `both` for a monitor-owned QAS (S-DEVOPS-040). S-ARCH-009 now carries this default for `verification.where`, and the interim `monitor_where` key is retired;
    - the `monitor-status` job runs weekly, plus inside every production deploy (S-DEVOPS-040).
16. **Trust levels as files, and controller-staged credentials (S-DEVOPS-018):** the CI's OIDC token has no job claim, so a distinct reusable workflow per trust level is the only claim that separates them. Staging credentials through the controller also removes `id-token: write` from every job an agent's shell can reach. Both were the reviewer's recommended fix; both are used.
17. **The `read` variant (S-DEVOPS-024):** BA, ARCH and reviewer read stages retrieve on demand (S-BA-031 step 2, S-BA-036, S-ARCH-036), so a prefetched `tokenless` bundle would break them. A variant with read-only tokens and the S-SEC-007 egress keeps them as their docs define.
18. **Separate cloud accounts (S-DEVOPS-026, -037):** a plan executes provider code, so an agent's shell in a `work` sandbox must reach only accounts that hold nothing of value. Staging-equivalent plans run only in check `run` jobs, which no model controls.
19. **Fork-PR checks (S-DEVOPS-020):** `pull_request_target` from the human-only `staff-*` files gives the token-needing jobs their credentials without running fork code. The fork's `run` job keeps S-SEC-006's approval, so the human clicks once per push. The digest lists waiting runs (S-DEVOPS-015).
20. **Staging deploys gated (S-DEVOPS-035):** the decision of 2026-11-21 keeps the staging-deploy role behind a human reviewer. One approval deploys the latest `main` digest, so the click covers a batch of merges.
21. **No fallback for fork PRs (S-DEVOPS-020, -034):** without org rulesets, a fork PR's `run` would read a workflow from the PR head, which could forge the result. A base `pull_request_target` run job is the alternative, but it would add a human-reviewed environment approval to every fork push, on top of S-SEC-006's run approval. DEVOPS opens fork PRs only from stage 2, so requiring org rulesets before then costs nothing at stage 1.
22. **Run-scoped template-test role (S-DEVOPS-026):** a tag and prefix boundary inside the ephemeral account was chosen over a dedicated template-test account. It isolates each run from every other `env-<run_id>` without another account to run and pay for. The boundary itself is human-authored IaC, and the diff check flags any change to it.
23. **Ledger repo (decided, `docs/decisions.md`, 2026-12-05):** the first installation's ledger repo is the private repo named in that entry. It already exists with the S-DEVOPS-059 settings. The entry says the repo holds no eval data, and that the existing run records and verdicts move into it. S-DEVOPS-059 reads "no eval data" as S-GEN-074 does, so eval-derived records stay in the outcome store's object storage, under `eval-records/` (`docs/decisions.md`, 2026-12-05, auto-accepted recommendation).
24. **Writer credential (logged, `docs/decisions.md`, 2026-12-05, auto-accepted recommendation; S-DEVOPS-059):** two options were weighed. Both meet the decision's "token limited to that repo's issues".
    - **A GitHub App installed on the ledger repo only, with `issues: write`:** per-job installation tokens that expire within an hour and are revoked at job end, minted by the vault per trust level (S-DEVOPS-018). Entries carry the app's own account, so they can be told apart from the human's. The cost is one more app and its key.
    - **A fine-grained personal token limited to that repo's issues:** no app to set up. But it is long-lived and stored as a secret, it can't be minted per job, and it acts as the human, so its entries look like the human's own. S-SEC-008 excludes long-lived personal tokens.

    The app is used. The reader is a second app for the same reasons, so no reader token can write.
25. **Encrypted hand-off (S-DEVOPS-059, -060):** on GitHub Actions, a job can use another job's outputs only through a step's script, `env:` or `with:`, and the step log prints all three with the values filled in. The runner also silently drops an output that contains a registered secret value, and records are handed over before redaction. So a plain hand-off would put records in readable logs, or lose them without a count. Encryption is therefore the rule in every repo, with one code path, not a fallback for public ones. Ciphertext matches no registered secret, and the producer's plain count exposes a lost record. The key pair is human-managed, and a rotation ships a new public key with staff-core. While the interim secret is in use, a rotation updates the private key in both the `record` and `record-findings` environments (S-DEVOPS-022). The human keeps their own copy of the private key, outside CI and every vault-minted role, to decrypt `private-findings/` objects locally. A rotation keeps each retired private key until every object encrypted to it is deleted, or re-encrypts those objects (`docs/decisions.md`, 2026-12-05). The per-job output limit (1 MB on GitHub Actions) is far above a 7-day harvest.
26. **Atomic appends, no concurrency group (S-DEVOPS-059, -060):** the append script adds each entry as one issue comment, which the code host stores atomically. If an installation's script appends by editing an issue body, it changes to one comment per entry, and the entry's content format stays the same. A GitHub Actions concurrency group keeps one running and one pending run, and a newly queued run cancels the pending one, so queuing `record` jobs would lose hand-offs without a count. Atomic comments plus reader-side ordering by creation time and key make the order of appends irrelevant, within a repo and across repos.
27. **The move (S-DEVOPS-062):** the copy re-validates nothing. Entries were redacted when first recorded (S-SEC-004), and changing them would break the per-entry hashes. The freeze and the disabled scheduled workflows keep new entries rare during the move, but not impossible (a verdict given anyway, a run in flight). So the copy checks by source-entry hash, not by per-month counts, and readers order by creation time and key (S-DEVOPS-060). Copied entries carry the copy's time; order matters only for verdict updates, which carry `verdict_at`. Deleting the old issues removes them from the code host, but copies that others took while the log was public are out of reach. That residual risk comes with the move itself.
28. **Experience DB round values, accepted** *(starting value, `docs/decisions.md`, 2026-12-05, roles/devops round 4, auto-accepted recommendation)*:
    - the harvest job timeout: 30 min (S-DEVOPS-061). It leaves room for a backfill of a few weeks within the code host's rate limits;
    - the digest lists the harvest after 2 nights without a fully successful run (S-DEVOPS-061). One transient failure then makes no noise, and a lasting one shows within two days.
29. **Readers and the harvest (S-DEVOPS-059 to -061):** the readers are those that S-GEN-010 and S-GEN-026 give the outcome store: the ops jobs and the improver, plus the human. The eval runner reads no part of it (S-GEN-010). It keeps its scoring state in eval-private storage and writes only through the recorder. The `record` level reads the ledger only with its writer token, for the reads S-GEN-026 lists. The harvest reads no ledger: its window comes from the code host's run history, `record` skips keys it already appended, and readers drop duplicates by key. So no product `facts` job holds a ledger token.
30. **Interim key storage (decided by the human, `docs/decisions.md`, 2026-12-05; S-DEVOPS-018, -022, -059, -060, -062):** until the vault exists, the private keys of the ledger writer and reader apps, and the hand-off private key, are CI secrets in three `main`-restricted environments (`record`, `record-findings`, `ledger-read`; S-DEVOPS-022), or else repo secrets. Only the jobs that bind each environment reference its keys, and S-DEVOPS-042 blocks any other reference. This is a logged deviation from the 2026-11-21 vault decision (item 3), S-SEC-006 and S-DEVOPS-018, as the agent app keys already are. The repo-secret fallback also deviates from S-DEVOPS-022's first bullet, because a repo secret is reachable from `agent/*` branches. The deviation ends when the vault exists. Until then, the `workflow_ref` split of S-DEVOPS-060 doesn't cover these keys, so it is made by environment (S-DEVOPS-022): the ledger writer key sits only in `record`; the reader key only in `ledger-read`, which reader jobs bind and which holds no writer or hand-off key; and the narrow `security_finding` job binds only `record-findings`, which holds the hand-off key and no ledger key. Three `main`-restricted environments are narrower than one, as the decision asks. The repo-secret fallback allows no such split: there, which keys a job uses rests only on its human-authored code. A changed workflow can't reach an environment restricted to `main` (S-SEC-006); a plain repo secret lacks that guard, so it is the fallback only.
31. **Harvest window cap, accepted** *(starting value, `docs/decisions.md`, 2026-12-05, roles/devops round 5, auto-accepted recommendation)*: at most 7 UTC days per harvest run, scheduled or dispatched (S-DEVOPS-061). The `harvest` job only reads, so its 30-min timeout is not the limit. The limit is the `record` job's appends: the code host caps content creation (about 500 requests per hour on GitHub, shared by every `record` job of the ledger app), and the job has its own 60-min timeout (item 32). A week of a single operator's agent activity is expected to need far fewer appends than one hour allows, and a month-long backlog then drains in about four nights. After an outage, a week can need more. The `record` job then ends at its timeout, the window doesn't advance, and the next run appends only the missing keys (S-DEVOPS-060), so the window completes over a few runs without an operator's help. A smaller cap drains backlogs more slowly; a larger one makes such multi-run windows more common.
32. **`record` job timeout, accepted** *(starting value, `docs/decisions.md`, 2026-12-05, roles/devops round 6, auto-accepted recommendation)*: 60 min per `record` job (S-DEVOPS-060). Most `record` jobs append one record and finish in seconds. 60 min lets a harvest hand-off use about one hour of the content-creation limit, and a job that runs into it fails its run visibly instead of hanging.
33. **The router queue on GitHub Actions (S-DEVOPS-017, -034):** it relies on these behaviours. The self-test in S-DEVOPS-034 checks the ones marked *(tested)* before any agent target is routed:
    - a job's `name` may use the `needs` context, so a no-op job can carry an `event_id` and a disposition computed by an earlier job;
    - a job that calls a reusable workflow may set `concurrency`;
    - the jobs API returns each job's name, status and step start times to a token with `actions: read`. A job cancelled while pending ran no step;
    - a call job appears in the jobs API only as its called jobs, named "<caller> / <called job>". The router therefore names both parts with the `event_id`. Whether a call job pending on its group shows as pending decides "no pending call job" *(tested)*;
    - one job per event in a batch needs a matrix built from a job output, and a matrix holds at most 256 jobs. Hence the per-run cap (item 34), with the poll cursor kept at the last event recorded;
    - router → agent workflow → trust-level workflow nests reusable workflows, and the code host limits nesting depth and the number of reusable workflows one run calls. The design relies on the code host's documented limits at bootstrap, and the self-test confirms the exact figures *(tested)*;
    - artifacts are per run and immutable *(tested)*. Their retention is a repo setting, so it is set to the code host's maximum, far beyond the longest expected wait. `expired` covers only an artifact past that retention;
    - scheduled workflows in a public repo are disabled after 60 days without repo activity. Agent work keeps the product repo active, and a missing digest would show a stop;
    - in a public repo, GitHub blocks `pull_request_target` by default (`docs/decisions.md`, 2026-12-05). The repo Actions policy of S-DEVOPS-034 step 0 allows it only for the `staff-*` workflows;
    - scheduled runs can start late or be skipped under load. That only delays a sweep.

    **API budget:**
    - Class and actor drops, and starts of targets with no group, read no history. A `workflow_run` costs 1 or 2 reads for its provenance check.
    - An agent event reads the latest snapshot, its unfinished runs and pending call jobs, and the jobs of each router run created since. That is about 3 + U + G + R reads, where U is unfinished runs, G is pending call jobs and R is new runs.
    - A sweep lists the runs since its floor and their jobs, checks closed triggers and reads payloads to re-dispatch.

    In a busy hour, about 60 agent events and 12 sweeps with R ≈ 10 and U + G ≈ 5 need about 1,500 reads. GitHub limits the CI job token to 1,000 requests per hour per repository (outside Enterprise Cloud), and every `report` job in the repo shares that limit. So the budget doesn't fit it. An installation token gets at least 5,000 per hour per installation, and here it is shared only with the ops jobs' own reads. So the `router` level uses the ops identity's read-only installation token (S-DEVOPS-018; logged, `docs/decisions.md`, 2026-12-05, auto-accepted recommendation). The ops row of S-GEN-026 lends that read to the `router` level. The token is minted only through the vault, never from a stored key. Without the vault, or when minting fails, the router falls back to the CI job token, and the digest lists the mint failures. So a vault outage slows the router instead of stopping it. Until the vault exists, a busy hour can reach the CI job token's limit. Runs that still fail before recording a disposition are listed in the digest (S-DEVOPS-017).
34. **Queue values, accepted** *(starting value, `docs/decisions.md`, 2026-12-05, roles/devops round 7, auto-accepted recommendation)*:
    - at most 100 events per router run (S-DEVOPS-017). That stays under the 256-job matrix limit with room for each run's other jobs, and a larger backlog drains over the next 5-min runs;
    - a 10-min in-flight allowance in the scan floor (S-DEVOPS-017). It covers a router run that the code host lists only after a sweep read history, and it adds only a few runs to each scan.
35. **QA wiring (S-DEVOPS-020, -021, -031, -032, -059, -060):**
    - **Fuzzing findings:** S-QA-022's option (a) (`docs/decisions.md`, 2026-12-05) reuses the hand-off key, so no new key or store type is needed. Findings sit in a prefix of their own, because the outcome store's other readers, the ops jobs and the improver, must not see vulnerability payloads (S-SEC-011). Relaying an unreadable blob lets the `report` job carry it without making a job that ran PR code a record producer. The worst a forged blob can do is add noise to the human's own prefix.
    - **Gate entries:** GitHub limits a check run's output text to 65,535 characters. Entries for one gate run, at most 50 mutants, need a small part of that.
    - **Edits:** the reader returns created and updated times, because S-QA-053 drops an edited verdict comment instead of reading its original text (`docs/decisions.md`, 2026-12-05).
    - **Forged blobs:** the hand-off public key ships in staff-core, so PR code can always encrypt a blob. Taking the type from the relay channel, taking the run ID from `record`'s own event context, and capping and strictly parsing the blob in a `record` job that the vault mints nothing else for, by `workflow_ref`, keep a forged blob from reaching the ledger, `eval-records/` or another run's artifacts. `record`'s checks accept or drop a blob; they don't clean it, so the human treats the content as untrusted (S-SEC-001).
36. **Fuzzing hand-off values, accepted** *(starting value, `docs/decisions.md`, 2026-12-05, roles/devops round 9, auto-accepted recommendation)*:
    - **a 10 MB cap on a `security_finding` blob** (S-DEVOPS-060). Redacted fuzz findings and raw output for one PR's run should be far smaller. The cap bounds what a forged blob can make `record` download, decrypt and parse, because `record` checks the artifact's size in its metadata before downloading, and the single zip entry's declared and unpacked size before and while unpacking. Genuine ciphertext doesn't compress, so only a forged zip can trip the unpacked check. The harness keeps a genuine blob under the cap at the source, findings first, so a large raw output costs only raw output (S-DEVOPS-031).
    - **a 1-day retention for the fuzzing ciphertext artifact** (S-DEVOPS-031). Every fuzzing ciphertext travels in that artifact, so none sits in the result artifact at the repo's maximum retention (item 33), or in a relayed job output that a step log prints (item 25). Confidentiality rests on the hand-off encryption; the short retention only limits how long a copy exists if that key leaks later. `record` reads the artifact within minutes, in the same run or the fork's `workflow_run`. A `record` re-run after a day finds it gone, which is a counted failure (S-DEVOPS-060). A short retention was chosen over deletion after the store, because deletion would give `record` `actions: write`, which can also delete other artifacts and re-run workflows.
37. **Code lists (S-DEVOPS-063):**
    - A reviewer finding's `classification` is a sub-code of its PL item, taken from the item's "Finds" column, as S-DEV-031 does for CC items. So the report keys on (PL item, classification) with no free text.
    - DEVOPS's agents share staff-engineering and staff-review with DEV's, so DEVOPS reuses S-DEV-046's code names, severity scale and `block_`/`flag_` convention where the failure is the same, and S-BA-014's common question form. That keeps one meaning per code within a plugin. Severity scales are per checklist, and the report never compares them across checklists (`docs/decisions.md`, 2026-12-05).
    - Every `flag_` code is marked `signoff`: a flagged diff is the expected path to a human sign-off (S-DEVOPS-010), so it counts only toward the flag rate, never as a recurring class (S-GEN-075). `block_` codes and the other check codes are not marked.
    - Harvest attribution (S-DEVOPS-061) follows S-GEN-074. The block's agent must always belong to the posting identity's plugin. The branch-prefix check applies only where that plugin owns the prefix, because there one account (for example staff-engineering) stands for several agents. There it accepts the prefix owner, a same-plugin agent adding its change under S-GEN-060's overlap rule (for example `ci-upkeep` or `dev-upkeep` on a staff-engineering sibling's PR), or one a role decision lets post. On another plugin's PR the account already separates the posters, so a staff-qa item on a DEV agent PR isn't dropped.
    - Check codes name the rule that failed, one per failing element, so a fix-up commit that clears one element still shows the rest.
    - Every DEVOPS refusal is whole-output, because no DEVOPS decision defines an item fallback, which S-GEN-029 requires for partial refusals.
38. **Review reasons and run times (S-DEVOPS-021, -024, -060 to -062; after general rounds 32 and 33, `docs/decisions.md`, 2026-12-06):**
    - **Edit marker:** on GitHub, the REST review object has a body and a submission time but no edit marker, so the reader takes `lastEditedAt` from the GraphQL API, which the read-only code-host token can call. Comparing it with the submission time keeps an edit made while the review was still pending from counting as an edit after submission. The marker is null for a review never edited, the normal case, so null reads as "not edited" and only a failed read fails closed. The review's `item_ref` stays its database ID, which REST returns as `id` and GraphQL as `databaseId`, because the harvest already emits review items under it; keying on the GraphQL node ID would give each such review a second key.
    - **Packaging:** the review-body parts of the reader (reason lines, edit marker) are used only by the harvest. Shipping them with the harvest check's own files keeps the reason-line rollout an eval-free patch, as GEN Assumptions item 27 says (S-GEN-022). Putting them in the shared reader would make it a normal release, which waits for the paused evals. So they reuse the shared reader's existing client and fields (the submission time is already one), and the patch's diff leaves the shared reader untouched; any change to it makes the release a normal one.
    - **Schema first:** the run-record schema sits in staff `metrics/`, outside staff-core, so the new optional fields can merge before any emitter sends them. Without that order, `record` would drop every new harvest record at step 1.
    - **`ended_at` source:** a run's end is known only to the job that ran it, or to the controller and harness around its session. A later emitting job (the interview hand-off, the gate's `report` job, `record`) would date the run by its own start, which can be hours later for an interview. In `work` and `read` sandboxes the model has tools and could write a time inside the sandbox, so the controller records the session end there (S-DEVOPS-024); only the no-tool variants may take the harness's. The launch-to-collection bound catches a wrong clock. Leaving the field out where no valid time exists falls back visibly (S-GEN-075) instead of putting a wrong time in an append-only log. For an interview, that end time is the controller's or, where the session harness records it, the one in S-BA-056's completion data, so the hand-off dates the run by the session's end, not its own start.
    - **Harvest counts as `ops_event`:** `ops_event` already covers dropped events (S-GEN-031), so no new record kind is needed; the schema gets its shape with the other new fields (S-DEVOPS-060 step 1). "Duplicate-key skips" names `record`'s step-5 skips, apart from the harvest's own skip counts. The counts aren't keyed, so a window covered twice counts its drops twice. They only alert, and no rate or class reads them.
    - **Rollout:** the first installation's harvest is built and emits only the requested-changes review source today. The reason lines, `event_at` and `reason_list_version` reach it as an eval-free patch; the other sources follow as their code lists ship (S-DEVOPS-061, "Codes"). Review records appended before the patch have no `event_at`, so readers date them by fallback (S-GEN-075), and the round rate counts each review ID once whatever its class.
39. **Agent tracing wiring (S-DEVOPS-018, -022 to -024, -028, -042, -059, -060; S-SEC-012 and general rounds 37 to 39, `docs/decisions.md`, 2026-12-08):**
    - **Interim environment:** S-GEN-026 allows the store credential in an environment or the vault, never a plain repo secret. Until the vault exists, it sits in one `agent-tracing` environment restricted to `main`, as item 30's environments are. A "protected branches" rule would not do: on GitHub it counts only classic branch-protection rules, so on a repo that protects `main` with rulesets (S-DEVOPS-019, -020) it could admit `agent/*` and other unprotected refs. It has no required reviewer, because a reviewer would gate every traced run; the secrets bound (S-SEC-012) contains it instead. Unlike the ledger keys (item 30), it has no repo-secret fallback, which S-GEN-026 rules out. Router-started agent runs and `pull_request_target` runs against `main` run on `main`, so they can bind it; a job on a PR ref can't, and doesn't export until the vault exists.
    - **Blocked, not flagged:** only the `staff-*` agent workflows may bind `agent-tracing`, and S-DEVOPS-042 already blocks every agent diff to them, so no `pipelines` file has a reason to reference it. A signed-off reference would put a key that may read every span into a product pipeline that runs agent-written code (S-SEC-005, S-SEC-012). So S-DEVOPS-042 blocks it, as it blocks the ledger keys (item 30).
    - **Case 2 needs the vault:** the collector runs with the runner controller, not in a workflow job, so no environment can reach it. Until the vault and the model-credential scrub or proxy exist, `work` agents don't export (SEC Assumptions item 7).
    - **Case by variant:** `read` and `tokenless` admit only the store's endpoint, and `work` only the collector. A `read` agent whose allowlist held an executing tool would then fit neither case, so it stays off instead of needing a third list.
    - **The judge's own list:** the judge shares `tokenless` with the mutation agents. One shared list would give the judge a route to the store, which S-GEN-066 forbids, so the egress list is split while the variant stays one.
    - **Static lists:** the switch is a CI variable that the ops token could reach (S-GEN-069). Keeping it out of the network policy means a flip changes only whether the exporter runs, never a route.
    - **Store endpoint and region:** they sit in `.staff/product.yml`, next to the residency declaration and the model endpoint, so the G6 checks and the placement check read human-only config (S-GEN-020, S-DATA-002).
    - **`exporter_errors` in `work`:** the harness's completion data is reachable by the agent's commands there, as with the session end time (item 38). The count only alerts, so a forged value can hide failures but can't change what is exported.

## Open dependencies

OD-DEVOPS-1 to -5 are closed:

- **OD-DEVOPS-1 (architect): closed by S-ARCH-009 and S-ARCH-032.** S-ARCH-009 has `verification.where: pre-production | production | both`, with default `both`, and AR-8 (S-ARCH-032) checks it. S-DEVOPS-040 reads it, and the interim `monitor_where` key is retired.
- **OD-DEVOPS-2 (general strategy): closed by S-GEN-017, S-GEN-025 and S-GEN-064.**
  - S-GEN-017 lists `.staff/delivery.yml` (S-DEVOPS-004).
  - S-GEN-025 has a "Nobody" row for the product's `staff-*` workflows.
  - The S-GEN-064 DevOps row lists the three agents (S-DEVOPS-002).

  The router needs no S-GEN-026 identity (S-DEVOPS-017), and the platform health job needs no tracker write (S-DEVOPS-033).
- **OD-DEVOPS-3 (business analyst): closed by S-BA-037.** BA agents use `agent/analyst/*` and `agent/knowledge-drafting/*`, which the push rulesets reserve (S-DEVOPS-019).
- **OD-DEVOPS-4 (shared/security): closed by S-SEC-006.** OIDC-minted vault credentials, bound to protected workflow-ref, event and environment claims, count as equivalent for base-code jobs. Environment gating with a human reviewer stays for the five S-DEVOPS-022 environments (`docs/decisions.md`, 2026-11-21). S-DEVOPS-018 and -022 cite S-SEC-006.
- **OD-DEVOPS-5 (general strategy): closed by S-GEN-010, -026, -074 and -075, and the OD-GEN-12 closure** (general rounds 20 and 21).
  - S-GEN-010 has two outcome-store rows, the ledger repo and object storage with `eval-records/`, and routes by producer and set. The eval runner reads no part of the outcome store.
  - S-GEN-026's recorder row writes only the ledger repo's issues, and reads them with its writer token.
  - S-GEN-074 has the per-source `item_ref` of S-DEVOPS-061, and S-GEN-075 counts each key once.
  - OD-GEN-12 is closed by S-DEVOPS-059 to -062, -020 and -021.

## Open questions

None needs an answer now. Each has a recommended option:
- [ ] Should DevOps roll out early, at stage 1, right after the foundations (S-DEVOPS-034)? Options: roll it out second, at stage 1 only; roll it out last; never roll it out before DEV. **Recommended: second, at stage 1 in the `system` area only.** DEV and QA can't leave stage 1 without environments, and its drafts would take that work off the human. The rollout gate still applies (S-GEN-073).
- [ ] Tracker events: polling or a webhook receiver (S-DEVOPS-017)? Options: poll every 5 min; a small receiver service; native code-host issues only. **Recommended: poll**, until measured latency hurts. A receiver is a separate service, which S-GEN-004 adds only for a measured need.
- [ ] With restricted residency, what if the code host can't keep CI artifacts, logs and the ledger repo's issues in an allowed region (S-DEVOPS-028, -059)? Options: a code-host plan with in-region data residency; a self-hosted CI; moving artifacts to in-region object storage, and for the ledger repo, the in-region outcome database of S-GEN-010. **Recommended: a code-host plan with in-region data residency**, decided when a product is chosen. The other options change S-GEN-004 or S-GEN-010.
