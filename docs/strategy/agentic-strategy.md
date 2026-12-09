# Agentic Strategy — General (GEN)

Updated Dec 8, 2026

## Purpose and scope

This is the frame every role strategy plugs into. It covers how one human runs a project with agent staff, where everything lives, who may do what, and how agent results are measured, promoted and paid for. It is product-agnostic and stack-agnostic.

Topics that touch every discipline are stated only in shared/: security (S-SEC), testability (S-TESTAB) and data residency (S-DATA). This doc references them by ID. QA-only content (the healer table, mutation, test layers, the oracle rule) waits for the test engineer strategy. `docs/test-automation-strategy.md` (the legacy doc) stays as its source.

Markers:
- *(starting value)*: accepted by the human in `docs/decisions.md` (2026-11-20). These are revisited after the first measured results.
- *(proposed)*: awaiting human confirmation. No *(proposed)* item is open.

Named tools are examples.

## Operating model

- **S-GEN-001** One human operator runs the project with agent staff for five roles: business analyst, architect, developer, DevOps and test engineer (`docs/decisions.md`). The human owns business rules, priorities, scope, budget and every merge. Agents draft, generate, run, review and repair.
- **S-GEN-002** Staff is product-agnostic and stack-agnostic. Product facts live only in the product repo (S-GEN-011). Tests on each layer use the stack of the app code on that layer (`docs/decisions.md`). Other agent-written artifacts follow the product's existing stack and conventions.
- **S-GEN-003** No agent merges anything, in any repo, at any stage. Every merge needs the human's code-owner approval through branch protection (S-SEC-008). This generalises the no-auto-merge decision (`docs/decisions.md`, 2026-11-20). *Depends on:* S-SEC-008, S-GEN-025.
- **S-GEN-004** Platform and hosting:
  - Agents run on Claude, with one skill set per agent, headless in ephemeral CI jobs.
  - The CI is GitHub Actions *(starting value)*. Any CI with concurrency groups, branch protection and code owners works.
  - Runners are hosted or self-hosted. Self-hosted runners are used where test environments are private, and runner placement follows S-DATA-003.
  - Skills and learnings live in Git, so nothing needs always-on hosting. A separate service (Claude Agent SDK in a container) is added only for a measured long-running or cross-repo need.
  - **Interactive mode, the one exception to headless runs.** It is allowed only for `analyst-interview` (S-BA-055), and only the human launches it. Three parts make it up:
    - **Launch wrapper:** a human-dispatched CI job. It holds a short-lived per-job read token (S-SEC-008) that never reaches the sandbox. It runs the G6 preamble and stops on any failure. It publishes the redacted inputs as a bundle valid for one session. Through the recorder, it emits an opening `agent_run` record with status `open` and the agent's per-run cap as reserved `cost_usd`, so the cost job counts the session from the start.
    - **Sandbox:** the S-GEN-066 profile, in its interactive variant. It starts only from that bundle, holds only the model credential, reaches only the model endpoint (S-DATA-002), and has no write tools. It never admits the agent trace store or a collector, so interview sessions are never traced (S-SEC-012). Its host is placed per S-DATA-003.
    - **Post-session hand-off:** a human-dispatched CI job. It completes the opening record with the actual status and cost, and delivers the timing events through the recorder (S-GEN-026, S-GEN-071). The digest lists every session still `open` 2 h after its timebox ends *(starting value, `docs/decisions.md`, 2026-11-20)* (S-GEN-063).

    Any other agent that needs interactive mode needs an amendment to this decision.

  *Depends on:* S-DATA-002, S-DATA-003, S-SEC-008, S-SEC-012, S-GEN-026, S-GEN-029, S-GEN-058, S-GEN-063, S-GEN-066, S-GEN-071, S-BA-055, OD-BA-6.
- **S-GEN-005** Each agent starts on its own event: a ticket change, a PR event, a CI failure or a schedule. There is no single linear pipeline. Role strategies define the triggers. *Depends on:* OD-GEN-1.

## Strategy system

- **S-GEN-006** The doc set lives in the staff repo: `docs/strategy/agentic-strategy.md`, `docs/strategy/shared/<topic>.md` and `docs/strategy/roles/<role>.md` (`docs/decisions.md`). The decisions log `docs/decisions.md` sits beside it, and only the human writes to it.
- **S-GEN-007** Every decision has an ID (`S-<AREA>-NNN`) and declares its dependencies. Open dependencies are labelled `OD-<AREA>-<n>`. When a decision changes, the reviewer checks the decisions that depend on it in other strategies (`docs/decisions.md`). The ID, OD and marker rules are in the `strategy-authoring` skill.
- **S-GEN-008** There is one strategy designer, with a skill per discipline, in staff-meta. Strategy review is the `strategy` artifact type of the shared reviewer in staff-review: one checklist per doc type, plus the cross-strategy consistency check. There is no designer/reviewer pair per role (`docs/decisions.md`). *Depends on:* S-GEN-013.
- **S-GEN-009** Working agents load their own role strategy plus the shared/ decisions as always-loaded context (`docs/decisions.md`; the shared/ closing sections are on demand, per the 2026-11-20 amendment). They don't load this doc. The GEN rules that bind them at runtime reach them through the staff-core guardrails skill (S-GEN-020). A role strategy's always-loaded part plus the always-loaded shared/ part stays within 15k tokens *(starting value, `docs/decisions.md`, 2026-11-20)*. Detail beyond that moves to on-demand references.

  **Packaging rule** (clarification, `docs/decisions.md`, 2026-11-20; shared/ part as amended there, "closing sections of the shared/ docs"):
  - **Always loaded:** everything in the role doc before its "On-demand reference" header, plus the always-loaded shared/ part.
  - **Always-loaded shared/ part:** in every pack, each shared/ doc up to its first closing section. Content is not moved out of the shared/ docs; only the packaging changes.
  - **On demand:** the role doc's on-demand section, and the closing sections (Assumptions, Open dependencies, Open questions) of the role doc and of every shared/ doc.
  - **Measure:** characters / 3.2. The cap for the always-loaded role part is (15k − measured always-loaded shared/ tokens) × 3.2 characters.
  - **Reviewer pack:** a `reviewer/<type>` unit loads the role's always-loaded part plus its own checklist section from the role's on-demand reference. That pack, with the always-loaded shared/ part, is measured separately and must also fit within 15k.
  - **Agent pack:** a role may declare a pack per agent: the always-loaded part plus that agent's own sections of the on-demand reference, built the same way as a reviewer pack (for example S-QA-020). Each declared pack, with the always-loaded shared/ part, is measured separately and must also fit within 15k.
  - **Injected sandbox pack:** an agent that runs in the interactive sandbox (S-GEN-004) gets a narrow set instead of the always-loaded part. The role doc declares that set, and the launch wrapper injects it through the session bundle. An example is BA's `analyst-interview` pack (S-BA-052). The pack has two parts, checked at different times:
    - **Static part:** the declared role sections plus the always-loaded shared/ part. The packaging or release-gate check measures it.
    - **Injected inputs:** at launch, the launch wrapper checks that the bundle's inputs fit the budget the static part leaves, and fails closed if they don't.

    Together they must fit within 15k.
  - **Re-measurement:** the packaging or release-gate check (S-GEN-021) re-measures every pack of a role whenever that role doc or anything under shared/ changes. That covers the always-loaded, reviewer and role-declared agent packs, and the static part of injected sandbox packs. The check fails closed when any pack is over 15k. Every addition to the always-loaded shared/ part lowers every role's cap, so a shared/ PR must show the re-measured packs of every existing role. Edits confined to shared/ closing sections don't change any cap.

  *Depends on:* S-GEN-004, S-GEN-020, S-GEN-021, S-GEN-048.

## Repo topology

- **S-GEN-010** Three Git repos plus two stores (`docs/decisions.md`, 2026-11-20), and the agent trace store (S-SEC-012; Langfuse Cloud EU, `docs/decisions.md`, 2026-12-08). The outcome store keeps its records about live work in the issues of a ledger repo, which holds no Git content, and its eval-derived records in object storage (`docs/decisions.md`, 2026-12-05). Each store has fixed readers and writers:

  | Store | Holds | Read | Write |
  | --- | --- | --- | --- |
  | `staff` repo (Git) | Plugins (agents, skills, learnings), governance, strategy docs and the decisions log, visible evals, run-record schema and metric definitions, ops job code, experiment log | All staff identities; the human | The human. The improver, strategy designer and eval runner may push only to `agent/*` branches inside their allowlists, via PR. The release job may only create tags. The shared reviewer may only comment on strategy PRs |
  | Product repo (Git) | Product artifacts (requirements, code, architecture, DevOps), product knowledge, contract files (`.staff/`), pinned plugin versions | Working agents, shared reviewer, release job, ops jobs, eval runner, seeding agent; the human | The human. Working agents and the release job may push only to `agent/*` branches inside their path scope, via PR. The shared reviewer may only comment and label. Ops jobs may write only the digest issue and strip labels (S-GEN-071) |
  | `staff-evals-private` (private Git repo) | Hidden sets, promotion sets, the seeded-bug catalogue and patches, seeded artifacts and defect specs, frozen charters, held-out labels, judge calibration labels, set assignments | Eval runner, seeding agent | Seeding agent (seeds, seeded artifacts); eval runner (set assignments) |
  | Eval-private object storage (prefix) | Per-task records, outputs and transcripts of hidden and promotion runs, and of judge runs on their items (S-GEN-065). The eval runner's own scoring state: per-run scores of every set it runs, visible included, which the regression rule compares against (S-GEN-036); the baseline cache (S-GEN-070); promotion-attempt counts (S-GEN-038) | Eval runner only | Eval runner |
  | Outcome store: ledger repo (one private repo per installation: issues only, Actions disabled, one `staff:log` issue per month, S-DEVOPS-059) | Records about live work: run records and verdicts of live runs; `check_outcome`; `ops_event` from live producers (stage changes, switch flips, dropped live events); interview-turn `timing` and `experience` records (S-GEN-031, -074) | Improver, ops jobs; the recorder, only as S-GEN-026 lists; the human | Recorder only |
  | Outcome store: object storage | Transcripts of live and visible-set runs, access-controlled; never those of seeding runs or of judge runs on hidden or promotion items (S-GEN-065). Under an `eval-records/` prefix, separate from the eval-private prefix: eval-derived records. They are visible-set, seeding-agent and judge run records (the last two limited by S-GEN-065); aggregate records of hidden and promotion runs (S-GEN-065); items released at rotation or retirement (S-GEN-041); promotion-attempt events (S-GEN-038) and dropped-label-event records (S-GEN-071), both `ops_event`; labelling timing records, without item references or label values (S-GEN-071); and verdicts on seeds and released items (S-GEN-067). The full routing is in S-DEVOPS-059 | Improver, ops jobs; the human. Not `private-findings/` (next row) | Recorder only |
  | Outcome store: `private-findings/` prefix (same object storage, own access policy; not a record store) | Security-finding objects (S-QA-022, S-SEC-011): `security_finding` hand-offs, redacted per S-SEC-004 by the fuzzing `run` job's base-code harness before it encrypts, and stored as the hand-off ciphertext (`docs/decisions.md`, 2026-12-05). The stored object is exactly the ciphertext whose digest and decrypted content the recorder checked. Encrypted at rest by the storage's KMS; one object per producing run, keyed by its `run_id` (S-DATA-008) | Reads: the human only, with their own cloud principal and MFA. The human keeps their own copy of the hand-off private key outside CI and every vault-minted role, decrypts only locally, and treats the content as untrusted (S-SEC-001). A key rotation keeps each retired private key until every object encrypted to it is deleted, or re-encrypts those objects. List only: the ops triage job, for object keys and timestamps, never object contents, to compute the digest count and oldest age (S-GEN-063). The access policy is human-authored IaC in staff `ops/**`. No other ops job, and no improver, eval or agent job or other vault-minted role, gets any access (`docs/decisions.md`, 2026-12-05) | Recorder only, write-only; the human deletes objects once filed (S-DATA-007) |
  | Agent trace store (third-party SaaS; not part of the outcome store) | Spans of traced live product-repo agent runs, each with the staff `run_id` as an attribute, within S-SEC-012's bounds. No run record, verdict or experience item lives there, and no metric reads it | The human only. No identity in S-GEN-026 reads it, so the improver and the ops jobs never do | The exporter only (S-SEC-012): the agent process, or the collector outside the sandbox (S-GEN-020). The store's own retention setting expires spans (S-DATA-007); the human deletes a run's spans by `run_id` with their own account (S-DATA-008). No job holds a delete credential |

  **Routing is by producer and set, not by record kind.** Every record produced by the eval runner or by a job in `staff-evals-private`, every record of a run with an `eval_set`, and every verdict or timing event on an eval item goes to `eval-records/`. Everything else goes to the ledger repo. A record the recorder can't classify goes to `eval-records/` (S-DEVOPS-060).

  The eval runner reads no part of the outcome store. What it needs for scoring, it keeps in eval-private storage. The ops jobs compute the seed-validity rate (S-GEN-067). A database in an allowed region replaces the ledger repo only by a human decision (Assumptions item 1). *Depends on:* S-GEN-026, S-GEN-028, S-GEN-031, S-GEN-036, S-GEN-038, S-GEN-041, S-GEN-065, S-GEN-067, S-GEN-070, S-GEN-071, S-GEN-074, S-SEC-011, S-SEC-012, S-DATA-007, S-DATA-008, S-QA-022, S-DEVOPS-059, S-DEVOPS-060.
- **S-GEN-011** Product knowledge (product core, rules registry, self-discovered knowledge) lives in the product repo, at the paths the product contract sets (S-GEN-017). Staff holds none. *Depends on:* S-GEN-017.
- **S-GEN-012** Run records and transcripts never go into Git. Concurrent appends conflict, a missed redaction would stay in history for good, and transcripts are large. The ledger repo's issue comments (S-GEN-010) are not Git content: each is appended atomically, stays out of Git history, and can be deleted (S-DATA-008). Staff `metrics/` holds only the run-record schema and the metric definitions. Aggregate reports are generated from the outcome store, not committed, so they add no PRs. Redaction follows S-SEC-004 and retention follows S-DATA-007.

  **Carve-out:** interview transcripts that the human commits at product `requirements/*/sources/**` (S-BA-056) are requirement sources, not run transcripts. They are redacted twice and checked by the human before commit. The residual risk that a missed redaction persists in Git history is accepted by the human decision on live elicitation (`docs/decisions.md`, 2026-11-20; BA Assumptions item 17). Removal follows S-DATA-008. *Depends on:* S-SEC-004, S-DATA-007, S-DATA-008, S-GEN-010, S-BA-056.

## Staff repo layout

- **S-GEN-013** Layout:

  ```
  staff/
    docs/
      decisions.md              # human decisions log
      strategy/                 # agentic-strategy.md, shared/, roles/
    governance/
      product-contract.md       # required product repo layout
      guardrails.md             # shared rules for all agents (source of staff-core's guardrails skill)
      release-process.md
      operators.yml             # the human's account IDs, for verdict and actor checks (S-GEN-071)
      ops-config/               # model endpoint for staff workflows (S-DATA-002), switch defaults
    plugins/
      staff-core/               # guardrails skill, two-stage harness, run-record emitter, contract reader, experience harvest check (S-GEN-074)
      staff-product/            # business analyst
      staff-engineering/        # architect, developer, DevOps
      staff-qa/                 # test engineer
      staff-review/             # shared reviewer, one checklist skill per artifact type
      staff-meta/               # strategy designer, improver, seeding agent, LLM judge
      staff-domain-<domain>/    # domain knowledge, optional, one per domain
    evals/visible/<agent>/      # visible golden tasks only
    metrics/                    # run-record schema, metric definitions
    ops/                        # cost, switch, stage, eval runner, release, triage and recorder jobs; experience report script (S-GEN-075)
    experiments/                # experiment log
  ```

  Each plugin holds `agents/`, `skills/`, `learnings/<agent>.md` and a manifest (S-GEN-022). It may also hold:
  - `schemas/`, the versioned schemas it provides (S-GEN-022);
  - `checks/`, deterministic check scripts that run as required checks from a source the PR can't change (OD-SEC-2).

  staff-product holds both (S-BA-011).
- **S-GEN-014** Plugins per role:
  - business analyst: staff-product;
  - architect, developer and DevOps: staff-engineering;
  - test engineer: staff-qa.

  The cross-role plugins (core, review, meta, domain) are defined in this doc. *Depends on:* S-GEN-064.
- **S-GEN-015** Requirements review is `reviewer/requirements`, the `requirements` artifact type of the shared reviewer in staff-review. The business analyst strategy owns its checklist (`docs/decisions.md`, 2026-11-20). staff-qa has no requirements reviewer of its own. The checklist includes:
  - contradiction detection against the rules registry;
  - draft test conditions for QA, in a schema staff-qa consumes (S-GEN-022);
  - testability items that cite S-TESTAB IDs (S-TESTAB-009).

  *Depends on:* S-GEN-018, S-GEN-022, OD-GEN-8.
- **S-GEN-016** The product repo pins every installed plugin, and exactly one staff-core, by exact version in `.staff/plugins.lock`. Plugins are installed only from release tags of the staff repo. Floating versions are never used. *Depends on:* S-GEN-021.

## Governance

**Product contract**

- **S-GEN-017** `governance/product-contract.md` sets the minimum product repo layout:

  ```
  <product>/
    .staff/
      plugins.lock     # pinned plugin versions (S-GEN-016)
      product.yml      # residency and model endpoint (S-DATA-001, S-DATA-002), testability manifest (S-TESTAB-001)
      areas.yml        # path-to-area map (S-GEN-060)
      stages.yml       # human-set stage per agent per area; role priority order (S-GEN-050, S-GEN-072)
      code.yml         # code paths, guard patterns, verification_config, test_list, generators (S-DEV-004)
      tests.yml        # QA test paths and per-layer settings (S-QA-005)
      delivery.yml     # pipeline, build, IaC and environment map (S-DEVOPS-004)
    qa/
      quarantine.yml   # quarantine registry, changed only through quarantine PRs (S-QA-029)
    knowledge/
      product-core.md
      rules/           # rules registry
      discovered/      # app map, state models, newly found rules
    AGENTS.md          # conventions per language and layer
    .github/CODEOWNERS
  ```

  The product repo holds these CI variables:
  - plugin switches (S-GEN-069);
  - demotion ceilings per agent per area (S-GEN-050);
  - throttle ceilings per agent (S-GEN-072);
  - pre-review switches per checklist (S-GEN-062);
  - the agent tracing switch `AGENT_TRACING` (S-SEC-012).

  Nothing that affects security or residency is kept in a CI variable (S-GEN-069). `AGENT_TRACING` is the one exception, bounded in S-GEN-069.

  Role strategies set the paths of role artifacts (requirements, ADRs, pipelines, infrastructure as code, tests). *Depends on:* S-GEN-069, S-SEC-012, OD-GEN-2.
- **S-GEN-018** Knowledge layers:

  | Layer | Contents | Where | Owner |
  | --- | --- | --- | --- |
  | Product core (always loaded, 1–3 pages) | Glossary, roles and permissions, 5–10 core journeys *(starting value)*, business invariants, fragile areas | `knowledge/product-core.md` | Human |
  | Rules registry | Atomic rules with IDs (R-042), each linked to its source ticket, code and verifying checks | `knowledge/rules/` | Human |
  | Domain knowledge | The regulation and standard clauses that apply, domain glossary, invariants, risk heuristics, last-reviewed date | `staff-domain-<domain>` plugin. Human-authored; agent drafts are advisory | Human (domain expert role) |
  | Live sources (on demand) | Code, specs, tests, tickets, bug history, docs, ADRs, support tickets (redacted, S-DATA-004) | Repo and approved connectors (S-SEC-007) | Existing owners |
  | Self-discovered | App map, state models, newly found rules | `knowledge/discovered/`, via reviewed PRs | Agent-drafted, human-approved |

  *Depends on:* S-GEN-017, S-DATA-004, S-SEC-007.
- **S-GEN-019** Every change to the product core, the rules registry or self-discovered knowledge arrives as a reviewed PR. Agents treat rules as truth, so a wrong rule is worse than a missing one. Every rule is either active or retired. A rule is flagged as stale for review when a code or spec change leaves it without verifying checks, or makes those checks contradict it. *Depends on:* S-GEN-018.

**Guardrails**

- **S-GEN-020** These guardrails apply to every staff agent. Their source is `governance/guardrails.md`, which is packaged into staff-core. Every plugin depends on staff-core (S-GEN-022).

  | # | Guardrail | Enforced by |
  | --- | --- | --- |
  | G1 | No agent merges (S-GEN-003) | Branch protection; token scope |
  | G2 | Agents write only through PRs from `agent/*` branches, inside their plugin's path scope. Workflow-changing PRs come from a fork instead (S-SEC-006) | Token scope; a scope lint in CI fails PRs outside the scope (OD-GEN-2) |
  | G3 | Never remove or weaken a verification artifact (a test assertion, lint rule, gate threshold, checklist item or CI check) to make output pass. Any such diff needs explicit human sign-off. An agent stays at stage 1 until every artifact type it changes has its diff check | Diff checks per artifact type in CI (OD-GEN-9); CODEOWNERS on config paths; the stage check (S-GEN-050) |
  | G4 | Agents propose changes to skills, learnings and guardrails but never merge them. Core, meta, governance, evals and metrics are human-authored | Improver allowlist (S-GEN-027); per-identity push rulesets (S-GEN-025) |
  | G5 | Every run emits a run record | staff-core harness; recorder (S-GEN-029) |
  | G6 | Before starting, check the switches, the effective stage and the cost cap. Where `AGENT_TRACING` is on, also check the tracing bounds (below) | CI preamble in every staff and product agent workflow (S-GEN-050, S-GEN-069); with the sandbox launcher for the tracing case (S-DEVOPS-024) |
  | G7 | Run only on relevant paths | CI path filters from `areas.yml` |
  | G8 | Untrusted content (S-SEC-001, S-SEC-002) | Harness schema validation; separate read and write jobs with separate tokens |
  | G9 | Credentials, egress, tools (S-SEC-005 to S-SEC-010) | Token scope per job; environment-scoped secrets; runner egress policy; tool allowlist in agent definitions |
  | G10 | Environments (S-TESTAB-002) | Environment provisioning in CI; test-only credentials |
  | G11 | Data (S-DATA-002, S-DATA-004) | Model endpoint in human-only config, plus the egress allowlist; redaction step in the harness |
  | G12 | Only the human gives verdicts. Agents never write, edit or apply verdict labels or digest checkboxes | Recorder actor check and label-strip job (S-GEN-071) |

  **G6 tracing checks** (S-SEC-012). In a live product-repo agent workflow with `AGENT_TRACING` on, the preamble and the sandbox launcher (S-DEVOPS-024) decide what the exporter may send. They read only human-only config (S-GEN-025), the agent definition and the code-host API.
  - **Secrets case.** Every export, content or metadata, needs one of two cases. Otherwise the exporter stays off.
    - **Case 1, tools execute nothing:** the agent definition's tool allowlist (S-SEC-010) holds no tool that executes code, and the launcher confines the agent's file tools to its checkout and input directory. The store's keys are unset before the agent starts; only the agent's OTLP auth header carries them.
    - **Case 2, tools execute code** (for example the `work` variant): the agent holds no store credential. It exports to an unauthenticated collector outside the sandbox, run by the runner controller, which adds the auth and forwards the spans. The commands it runs get no model credential: a scrubbed subprocess environment, or a model-credential proxy outside the sandbox. The launcher allows this case only when both are in place. So a job that runs agent-written code never gets the store's credential (S-SEC-005).
  - **Content checks:**
    - the residency declaration is `unrestricted` (S-DATA-001);
    - the product repo and its tracker are public, read from the code-host API;
    - `.staff/delivery.yml` lists no `exports` sources (S-DEVOPS-029), which is how "no production-derived input" is checked.
  - **Metadata-only fallback:** if a content check fails or can't be made, the exporter sends metadata only (no prompts, responses, tool inputs or tool output), and only if the store's region, read from human-only config, meets the declaration (S-DATA-003, S-DATA-006). Otherwise it stays off.
  - Raw API request and response bodies are never exported.
  - **Run ID:** the launcher or harness sets the staff `run_id` (S-GEN-029) as a span resource attribute before the agent starts, never the model. Deletion by `run_id` relies on it (S-GEN-010, S-DATA-008).

  A failed check only turns export down; it never stops the run.

  *Depends on:* S-GEN-010, S-GEN-022, S-GEN-025, S-GEN-027, S-GEN-029, S-GEN-050, S-GEN-069, S-GEN-071, S-SEC-005, S-SEC-010, S-SEC-012, S-DATA-001, S-DATA-003, S-DATA-006, S-DATA-008, S-DEVOPS-024, S-DEVOPS-029, OD-GEN-2, OD-GEN-9.

**Release process**

- **S-GEN-021** Each plugin has its own semantic version and a changelog. The release job cuts the tag on a staff `main` commit. It does so only after the `release-gate` CI check passes. The check fails in two cases:
  - an agent the commit changed has no eval report that passes the regression rule (S-GEN-036);
  - any pack is over 15k: always-loaded, reviewer, role-declared agent (for example S-QA-020) or the static part of an injected sandbox pack (S-GEN-009).

  Pack measurement is also a required check on every staff PR that touches `docs/strategy/**`, so a shared/ PR shows every role's packs before it merges. *Depends on:* S-GEN-009, S-GEN-036, S-GEN-026.
- **S-GEN-022** Each plugin manifest declares two things:
  - the staff-core versions the plugin was evaluated with;
  - the schema versions it provides to other plugins and consumes from them. For example, staff-qa consumes the test-conditions schema of reviewer/requirements.

  The lock check in the product repo fails if any installed plugin's staff-core range or consumed schema isn't satisfied. A staff-core release re-runs the evals of every plugin before that plugin declares the new version (cost: S-GEN-070). Two kinds of patch are exceptions, because neither changes agent behaviour:
  - a patch confined to `governance/operators.yml` (S-GEN-071);
  - a patch confined to the experience harvest check under staff-core `checks/` (S-GEN-074). No agent runs it and no eval reads it. The improver sees its output only through the report (S-GEN-075), and every edit it draws from that report still passes S-GEN-036.

  Every plugin's staff-core range accepts these eval-free patches without re-running evals. The release gate (S-GEN-021) labels a staff-core release eval-free only under two conditions:
  - its diff from the previous staff-core tag touches nothing but `governance/operators.yml` or the harvest check's own files;
  - no other staff-core code (the harness, the reader, other checks) imports those files.

  Any other diff is a normal release. Eval-free patches still count toward the monthly release limit (S-GEN-070). *Depends on:* S-GEN-016, S-GEN-021, S-GEN-036, S-GEN-070, S-GEN-071, S-GEN-074, S-GEN-075.
- **S-GEN-023** Rollback is per plugin: re-pin the previous version, or turn the plugin switch off. If the older version needs an older staff-core or schema, the lock check fails and the human decides what else to roll back. The run record carries every plugin's version (S-GEN-029), so each result is traced to the exact set. *Depends on:* S-GEN-016, S-GEN-022, S-GEN-029.
- **S-GEN-024** Pin bumps arrive as PRs from the release job and change only `.staff/plugins.lock`. The human merges them. *Depends on:* S-GEN-026.

**CODEOWNERS**

- **S-GEN-025** The human is the code owner of every path in both repos, and only the human edits CODEOWNERS files. The map below sets which identity, besides the human, may author changes to each path. Per-identity push rulesets and a CI path check enforce it.

  | Repo | Path | May also be authored by |
  | --- | --- | --- |
  | staff | `docs/decisions.md`, `governance/**`, `plugins/staff-core/**`, `plugins/staff-meta/**`, `plugins/staff-domain-*/**`, `plugins/*/agents/**`, `plugins/*/schemas/**`, `plugins/*/checks/**` (including staff-product's, S-BA-011), `metrics/**`, `ops/**`, `.github/**` | Nobody |
  | staff | `evals/visible/**` | Eval runner (rotation and visible assignments, S-GEN-037) |
  | staff | `docs/strategy/**` | Strategy designer |
  | staff | Paths on the improver allowlist (S-GEN-027) | Improver |
  | product | `.staff/plugins.lock` | Release job |
  | product | Other files under `.staff/`, and `.github/CODEOWNERS` | Nobody |
  | product | `.github/workflows/staff-*`, the product's platform workflows (S-DEVOPS-004) | Nobody |
  | product | `knowledge/**` | staff-product agents (knowledge drafting) |
  | product | `knowledge/discovered/**` | staff-product agents and staff-qa agents (exploratory) |
  | product | `requirements/*/sources/**` | Nobody: human-committed interview transcripts (S-BA-056) |
  | product | All other paths | The working agents whose path scope covers them (OD-GEN-2). CI and pipeline paths also fall under S-SEC-006 |

  *Depends on:* S-GEN-027, OD-GEN-2.

## Identities and tokens

- **S-GEN-026** Each identity gets its own token, with the scopes below and nothing more (S-SEC-008):

  | Identity | Reads | Writes | Never |
  | --- | --- | --- | --- |
  | Working agents (one app per plugin that has agents: product, engineering, qa) | Product repo, own plugin, tracker | In the product repo: `agent/*` branches, PRs, comments and labels inside the plugin's path scope. Tracker comments and drafts | Staff repo, private eval stores, outcome store |
  | Shared reviewer (staff-review app) | Product repo; in staff, `docs/strategy/**` and `docs/decisions.md`; tracker | Comments and labels on product PRs and tickets, and on strategy PRs in staff | Branches in any repo, private eval stores, outcome store |
  | Improver | Staff repo, outcome store except `private-findings/` (S-GEN-010) | `agent/*` branches and PRs in staff, inside S-GEN-027 | Private eval stores, `private-findings/`, product repo writes |
  | Eval runner (it launches the judge's sandbox job but never shares its tokens with it, S-GEN-042) | Staff repo, `staff-evals-private`, eval-private object storage, pinned product builds and snapshots, labelling events with their values (S-GEN-071), `governance/operators.yml` from the pinned staff-core | Set assignments and label values in `staff-evals-private`. Eval-private object storage, including judge transcripts and outputs on hidden and promotion items (S-GEN-065). Through the recorder, to `eval-records/` (S-GEN-010): aggregate eval records, visible-set and judge run records, released items (S-GEN-041), promotion-attempt events (S-GEN-038), and dropped-label-event records (actor, timestamp, batch ID; no values). `agent/*` branches and PRs in staff touching only `evals/visible/**`. Eval-report comments on skill PRs | Product repo writes; any other staff path; outcome-store reads (S-GEN-010) |
  | Seeding agent | Staff repo, product repo, `staff-evals-private` | `staff-evals-private` only | Outcome store, eval-private object storage, repo branches, PRs |
  | Recorder (the `record` level, S-DEVOPS-060) | CI job outputs; webhook events for verdicts (S-GEN-071); `governance/operators.yml` from the pinned staff-core. A relayed artifact, fetched by reference from its own run or a fork PR's triggering run, with the CI job token's `actions: read` (S-DEVOPS-060). In the ledger repo, with its writer token: the `staff:log` issues it appends to, and an interactive session's opening record with its updates, for the `open` check of S-GEN-071. Once, the old log for the move (S-DEVOPS-062) | Outcome store (append-only): issues and comments in the ledger repo only, through the ledger writer app (`issues: write`, S-DEVOPS-059); objects in the outcome store's object storage; objects under `private-findings/`, with a write-only credential (S-GEN-010). A `security_finding` hand-off goes to a narrow `record` job that holds only the hand-off key and that write; the vault enforces this through the calling `workflow_ref` (S-DEVOPS-060) | Any other repo write: code, branches, PRs, labels, or issues of any other repo. Private eval stores |
  | Ops jobs (cost, switch, stage, throttle, triage, label strip) | Outcome store, except `private-findings/`, where only the triage job lists object keys and timestamps (S-GEN-010); label and issue events; `governance/operators.yml` from the pinned staff-core. In the product repo, read-only: run history (`actions`), and PR and issue state. The router level borrows this read, down-scoped to `actions`, `issues`, `pull-requests` and metadata (S-DEVOPS-017, -018; `docs/decisions.md`, 2026-12-05). That token is minted only through the vault, never from a stored key. Without the vault, or when minting fails, the router uses the CI job token with the same read permissions | The switches (S-GEN-069), demotion and throttle ceilings, pre-review switches. The daily digest issue in the product repo. Removing `verdict:*` labels that any other actor applied (S-GEN-071) | `.staff/stages.yml`; verdicts; `AGENT_TRACING` (by ops code, not token scope, S-GEN-069); the agent trace store; any other repo write |
  | Release job | Staff repo, release-gate results | Tags in staff. `agent/*` branch and PR in the product repo, `.staff/plugins.lock` only | Everything else |
  | Strategy designer | Staff repo | `agent/*` branches and PRs in staff, `docs/strategy/**` only | Everything else |

  The strategy designer and the improver are separate identities. Agents under eval and the LLM judge hold none of these tokens (S-GEN-066, S-GEN-042). The router has no identity of its own: it borrows the ops jobs' product-repo read, and the digest lists its mint failures (S-DEVOPS-018). While the interim key secret is in use as environments (S-DEVOPS-022), the ops jobs and the improver's fetch step bind only the `ledger-read` environment, which holds the reader key alone. Under the repo-secret fallback (`docs/decisions.md`, 2026-12-05) there is no such split.

  **Agent trace store credential** (S-SEC-012). No identity in this table holds it, and none reads the store; only the human does (S-GEN-010). No tool or command an agent runs can read it: it reaches an agent's job only as the OTLP auth header in case 1, and otherwise only the collector outside the sandbox in case 2 (S-GEN-020). It never reaches an eval, seeding or judge job, or any job that runs agent-written code (S-SEC-005). The credential, and the collector's in case 2, follows S-SEC-006 and S-DEVOPS-022: scoped to an environment or the vault, limited to protected refs and base-code agent workflows, never a plain repo secret. Jobs use it only to ingest; no job reads or deletes spans (S-GEN-010). Ops jobs never write `AGENT_TRACING` (S-GEN-069). *Depends on:* S-SEC-005, S-SEC-006, S-SEC-008, S-SEC-012, S-GEN-010, S-GEN-020, S-GEN-069, S-DEVOPS-022.
- **S-GEN-027** Improver path allowlist:
  - `plugins/{staff-product,staff-engineering,staff-qa,staff-review}/skills/**`
  - `plugins/{staff-product,staff-engineering,staff-qa,staff-review}/learnings/**`
  - `experiments/**`

  Every other path is closed to it. That includes its own plugin (staff-meta), staff-core, agent definitions, domain plugins, governance, evals, metrics, ops and docs. So the improver can't change its own grading, tools or guardrails. *Depends on:* S-GEN-025.
- **S-GEN-028** Blinding rule, needed because the human is also the skill author:
  - The human has no standing read access to `staff-evals-private` or eval-private object storage.
  - The seeding agent writes seeded bugs, seeded artifacts and clean artifacts.
  - Every seeding batch and every human-labelled batch is assigned at random by the eval runner across visible, hidden and holdout. For seeded items the assignment is never reported.
  - Hidden and promotion tasks are scored only by script (S-GEN-041).
  - LLM-judge re-checks use visible and live items only.
  - Break-glass access is logged, and it rebuilds every set the human opened.

  **Residual risk:** random assignment hides which set an item is in, not what it contains. For human-labelled items, the visible-assignment PR also shows the human which items of a batch went visible, and so which went hidden. For label-based agents, S-GEN-068 applies. The human and the improver also know which experience classes were seeded for an agent (S-GEN-077), so they know which classes its held-out sets may contain, but not the tasks. *Depends on:* S-GEN-037, S-GEN-038, S-GEN-041, S-GEN-042, S-GEN-068, S-GEN-077.

## Outcome store and run record

- **S-GEN-029** Every agent run emits one run record, a JSON object. Verdicts are appended later as update records with the same `run_id` (S-GEN-071):

  `record_kind (S-GEN-031), run_id, identity, plugin, agent, area, stage, status (open / completed / timeout / cap_hit / crashed / skipped_by_switch / redaction_dropped), refusal_codes, skill_version, plugin_versions {plugin: version}, read_schema_version, model, judge {model, prompt_version}, trigger {type, ref}, input_refs, output_refs, label, rule_ids, app_version (build digest), seeded_bug_set (evals, opaque ID), eval_set (visible / hidden / promotion), human_verdict, verdict_by, verdict_at, tokens_in, tokens_out, cost_usd, duration_s, ended_at, exporter_errors, spans_dropped, transcript_ref, experiment_id, variant (skill / baseline), role {…}`

  Role strategies add fields only inside `role`. The common fields are fixed here.

  `open` is used only for interactive sessions between the opening record and the hand-off (S-GEN-004).

  `ended_at` is the UTC time the run ended, and an `open` record has none. Base code sets it, never the model. It comes from the harness completion data, the producing job's end, or the sandbox controller's recorded session end (S-DEVOPS-024), never from the clock of a later job that emits the record, where the two differ (for example an interview hand-off, S-BA-056, or a check's `report` job). It dates the run wherever a reader needs the run's own time rather than the time its record was appended, for example the experience report (S-GEN-075). It ships with the next normal staff-core release (S-GEN-022), which re-runs every plugin's evals. Until then, and for every record written before it, readers fall back to the append time (S-GEN-075).

  `refusal_codes` is set only by the harness, when it refuses the run's output or items in it. "Harness" means human-authored base code that validates agent output: staff-core's schema and action checks (S-SEC-003), the output validation of the agent's plugin, and a check `report` job's own validation of agent output (for example S-QA-046's third source). It lists the reason codes, from the code lists of S-GEN-074, and only that code writes it, never the model. Nothing the harness refuses is posted. Two cases:
  - **Whole output refused:** the run ends `crashed`.
  - **Items refused, with a role fallback** (the role drops, counts or replaces the item, or asks the model again, for example S-QA-028, -038, -039, S-DEV-042's head-only gate failures and BA's interview turn re-ask): the run keeps the status it would otherwise have, and `refusal_codes` lists the codes. Only a fallback that a role decision defines counts here; a role without one refuses whole outputs only.

  Infrastructure outcomes (usage limit, cancellation, timeout, cap hit) are not refusals and set no refusal code.

  **Agent-trace export counts** (S-SEC-012, S-GEN-020). An export failure, a full store quota included, never fails or blocks a run; these counts record it instead. Both are integers with no message text, set by base code, never the model, and both are absent on untraced runs.
  - `exporter_errors`: the number of span batches the agent's exporter failed to send. The harness sets it from its completion data. Every traced run carries it, 0 included.
  - `spans_dropped`: in case 2 only, the number of the run's spans the collector failed to forward, matched by their `run_id` attribute. It comes from the sandbox controller's data (S-DEVOPS-024).

  Both ship with the next normal staff-core release, like `ended_at` (Assumptions item 28).

  **`Staff-Run-Id` trailer.** Every agent commit carries a `Staff-Run-Id: <run_id>` trailer, which links each artifact to the run that drafted it. This generalises the BA convention (S-BA-054) to every role.
  - **Agent commits** are commits by the working-agent, shared-reviewer, improver and strategy-designer identities (S-GEN-026). The shared reviewer normally makes none.
  - **Enforcement:** in the product repo, the G2 scope lint fails an agent commit without the trailer. In staff, the S-GEN-025 CI path check does.
  - **Exempt:** release-job and eval-runner commits. They are not agent runs and have no `run_id`. Their PRs touch only `.staff/plugins.lock` or `evals/visible/**`.
  - **Reading:** a check job that links artifacts to runs (`check_outcome`, S-GEN-031) reads the run IDs from the merged PR's commits through the code host API, keyed by the PR, not from commit messages on `main`. So the human's merge method isn't constrained: a squash merge or a PR with several runs still resolves.

  *Depends on:* S-SEC-003, S-SEC-012, S-GEN-004, S-GEN-020, S-GEN-022, S-GEN-025, S-GEN-026, S-GEN-042, S-GEN-074, S-BA-054, S-BA-056, S-DEV-042, S-QA-028, S-QA-038, S-QA-039, S-QA-046, S-DEVOPS-024.
- **S-GEN-030** In run records, eval sets, stages and caps, an "agent" is one eval unit: one agent definition with one skill set. Each reviewer checklist is its own unit (`reviewer/<artifact-type>`).
- **S-GEN-031** The recorder stores records only after redaction (S-SEC-004), in the ledger repo or under `eval-records/` (S-GEN-010). Each record names its `record_kind`:

  | Kind | What it is |
  | --- | --- |
  | `agent_run` | An agent run, including interactive sessions (S-GEN-004) |
  | `verdict_update` | A human verdict (S-GEN-071) |
  | `timing` | A labelling or interview-turn event, with timing only (S-GEN-071) |
  | `check_outcome` | Outcomes or findings that a human-authored check job derives from the repo and emits through the recorder (for example S-BA-054, S-ARCH-052) |
  | `eval_aggregate` | A blind-eval aggregate (S-GEN-065) |
  | `ops_event` | A stage change, switch flip, promotion attempt or dropped event |
  | `experience` | One structured finding item about a live agent output, as fixed codes and references, emitted by the experience harvest check (S-GEN-074). It has the linked `check_outcome` form, but it never counts toward any agent's metrics or stage triggers |

  **Not a record kind:** a `security_finding` is a hand-off type the recorder accepts outside these kinds. It never becomes a record or a metric, and it goes only to `private-findings/` (S-GEN-010, S-DEVOPS-060). The recorder stores its ciphertext and can't redact it, so the producing `run` job's base-code harness redacts it per S-SEC-004 before it encrypts (`docs/decisions.md`, 2026-12-05).

  **`check_outcome` records** come in two forms. Both carry `run_id` set to the check job's own run ID, so deletion per S-DATA-008 still works, plus `check {name, version}`:
  - **Linked:** `drafting_run_id` comes from the artifact's `Staff-Run-Id`, read per merged PR (S-GEN-029). These records feed the drafting agent's metrics and stage triggers. Two granularities are allowed:
    - one record per artifact, with `artifact_id` (for example S-ARCH-052);
    - one record per drafting run, with no `artifact_id` and per-run counts in `role` (for example S-BA-054).
  - **Unlinked:** `drafting_run_id` is empty, for nightly findings that no agent run produced. Examples are drift findings (S-ARCH-027, -052) and nightly trace findings (S-BA-021). They carry `artifact_id` and are keyed by `finding_key` = (check name, artifact ID, finding kind), with the snapshot `date` alongside. A finding whose key was already present in the check's previous successful snapshot is a repeat, not a new finding. A failed or skipped night doesn't reset the repeat count.
    - **Digest:** unlinked findings are grouped into one item per check per area. Each item shows new findings, repeats and the age of the oldest repeat.
    - **Metrics:** they never count toward any agent's metrics or stage triggers. Only role metrics that a role strategy defines as snapshot metrics read them.

  Transcripts of live and visible-set runs sit next to their verdicts, for the improver and for debugging. *Depends on:* S-SEC-004, S-GEN-010, S-GEN-029, S-GEN-063, S-GEN-065, S-GEN-074, S-DATA-008, S-DEVOPS-060.
- **S-GEN-032** Common metrics, defined in staff `metrics/`. The windows are *(starting value)* unless marked otherwise. Role strategies add role metrics (OD-GEN-7).

  | Metric | Formula |
  | --- | --- |
  | Acceptance rate | Agent PRs merged / agent PRs closed (merged + rejected), last 20 PRs |
  | Edit rate | Merged agent PRs with human commits / merged agent PRs, last 20 PRs |
  | Revert rate | Merged agent PRs reverted or redone within 14 days / agent PRs merged, last 20 |
  | Review precision | Findings confirmed / findings issued, last 30 findings |
  | Output precision (stage 1 verdicts) | Outputs confirmed by human verdict / outputs with a verdict, last 20 |
  | Cost per useful output | Cost of all runs in the window / accepted PRs, confirmed bugs or confirmed findings |
  | Human review minutes per day | Sum over the day's verdict, labelling and interview-turn events (S-GEN-071), counted per item. For an interview turn, the item becomes ready at the preceding interviewer turn. First, elapsed = verdict_at − max(the human's previous review event, item ready). If elapsed ≤ C, the item counts elapsed. If elapsed > C, it counts F when the item became ready before the previous event (the human was likely idle), and C otherwise. Before S-GEN-073 uses the metric as a gate, C and F are fitted once against one week in which the human times their own reviews. Until then, C = 30 min and F = 10 min. The rule and both values are *(starting value, `docs/decisions.md`, 2026-11-20, as clarified for general round 5)* |

  *Depends on:* S-GEN-071, OD-GEN-7.

## Eval method

The eval method is defined once, here. Each agent's eval row lives in the strategy that owns its plugin.

- **S-GEN-033** Measurement is built first. The run record, the baseline runner, the N-run script and the cost job exist before any agent result counts.
- **S-GEN-034** Every experiment also runs the same task with plain prompting or without the skill (the baseline). That way "the skill helped" is measured, not assumed.
- **S-GEN-035** N = 5 runs per variant *(starting value)*. Scores are pooled over task × run trials, not taken as a median of per-run scores. The per-run range is reported alongside.
- **S-GEN-036** Regression rule *(starting value, pooled form accepted in `docs/decisions.md`, 2026-11-20)*, computed on the visible and hidden sets combined:
  - **Regression:** on any primary metric, the new pooled score is more than 5 percentage points below the baseline, or the new per-run range lies entirely below the baseline range.
  - **Improvement:** the pooled score is more than 5 points better, and the hidden set alone does not regress.
  - **Otherwise:** "no detectable difference".

  A gain on the visible set alone is reported as possible overfitting. *Depends on:* S-GEN-035, S-GEN-037.
- **S-GEN-037** Each golden set is split 70% visible (`staff/evals/visible/`) and 30% hidden (`staff-evals-private`) *(starting value)*. The split is stratified by task kind, and every kind with at least 2 tasks has at least one hidden task. Every 6 weeks *(starting value)* the eval runner rotates the split: hidden tasks move to visible through a PR touching only `evals/visible/**`, which the human merges. New hidden tasks come from the seeding agent, or from random assignment of human-labelled batches (S-GEN-028). *Depends on:* S-GEN-025, S-GEN-028.
- **S-GEN-038** Promotion set: a separate held-out set per agent, on top of the golden set.
  - It covers every task kind the agent's stage 1→2 thresholds need, in golden-set proportions.
  - Bug tasks use only holdout-catalogue seeds. Non-bug tasks (clean artifacts, scripted breakages) are written for the promotion set and held out the same way.
  - Holdout seeds and held-out non-bug tasks never appear in visible or hidden tasks, so rotation can't leak them.
  - It never rotates and scores only stage promotions.
  - Per-task results go to eval-private object storage (S-GEN-065).
  - Every attempt is logged. The set is rebuilt after 3 failed attempts *(starting value, `docs/decisions.md`, 2026-11-20)*, on a suspected leak, or when product drift makes its tasks stale.
  - Minimum sizes are in each agent's eval row.

  *Depends on:* S-GEN-039, S-GEN-044, S-GEN-065.
- **S-GEN-039** Seeded-bug catalogue:
  - **Entries:** each seed has an ID, a category, the affected rule ID, the expected symptom, a machine-checkable spec (S-GEN-067) and the seeding skill version.
  - **Holdout:** a third of the catalogue *(starting value)* is never used while building or tuning skills. It only feeds promotion sets.
  - **Size:** the catalogue holds at least three times the holdout bug tasks of all promotion sets combined. For the agent set carried over from the legacy doc, that is ≥162 entries *(starting value, `docs/decisions.md`, 2026-11-20)*. Each new agent's promotion bug tasks add three times their count. For example, `mutant-drafter`'s 10 promotion tasks with holdout seeds add 30 entries (S-QA-049).
  - **Rebuilds:** a rebuild retires the used holdout seeds, and the seeding agent adds as many new ones as the promotion set has bug tasks.

  *Depends on:* S-GEN-028, S-GEN-067.
- **S-GEN-040** Seeding modes. Seeds are read only at scoring time.

  | Mode | Fits | Blinding |
  | --- | --- | --- |
  | Diff-seeded | Agents that read a diff and code | The bug sits unmarked in a realistic task PR. History, branch names, commits and comments carry no hint |
  | Image-seeded | Black-box agents that see only the running product | A build job publishes the seeded build under an opaque tag. Inputs (such as charters) are frozen before seeding |
  | Artifact-seeded | Reviewers of tickets, ADRs, pipeline configs, strategy docs | The seeding agent writes the defects into realistic artifacts. The human neither writes nor reads them before scoring |

  Each role strategy picks a mode per agent. *Depends on:* S-GEN-028, OD-GEN-3.
- **S-GEN-041** Scoring. A script matches agent outputs (failing checks, draft tickets, findings) to seed specs.
  - **Visible tasks:** the human confirms matches and gives verdicts on unmatched outputs.
  - **Hidden and promotion tasks:** the script's result is final. An ambiguous match counts as a miss. An output that matches no seed, including any finding on a clean artifact, counts as a false positive. This biases precision and false-positive rates against the agent; the bias is accepted, because those sets exist to be blind.
  - **Later review:** when a hidden task rotates to visible, or a promotion set is retired at a rebuild, the eval runner releases that task's unmatched and ambiguous items and seed specs, redacted (S-SEC-004), to the outcome store. The human reviews them there. The eval-private retention clock starts at release (S-DATA-007).

  *Depends on:* S-GEN-028, S-GEN-065, S-SEC-004, S-DATA-007.
- **S-GEN-042** LLM judge (staff-meta):
  - It is used only for quality rubrics, never for correctness that a run can decide.
  - Before use, it must agree with the human on ≥80% of 30 human-labelled items per rubric *(starting value)*.
  - Afterwards, the human re-checks 10% of its scores *(starting value)*, drawn from visible and live items only.
  - Its model and prompt version are pinned and recorded (S-GEN-029).
  - It reads agent outputs, which are untrusted (S-SEC-001), so S-SEC-002 applies to it. It runs in its own sandbox job, which holds only the model credential, the item being scored and the rubric. It returns a score validated against a schema, with no free text for hidden or promotion items. The eval runner's tokens never reach that job.

  *Depends on:* S-GEN-028, S-SEC-001, S-SEC-002.
- **S-GEN-043** Every eval run starts from a pinned build and a data snapshot (S-TESTAB-003, S-TESTAB-004). Golden tasks replay past tickets and PRs where possible. *Depends on:* S-TESTAB-003, S-TESTAB-004.
- **S-GEN-044** Every agent has an eval row: golden size, promotion-set minimum, seeding mode, oracle, primary metrics, stage 1→2 thresholds, hard limits and judge use. The row lives in the strategy that owns the agent's plugin: role strategies for role plugins, this doc for staff-review and staff-meta. An agent without a row stays at stage 1. *Depends on:* OD-GEN-3.
- **S-GEN-045** Eval rows for the cross-role agents:

  | Agent | Golden tasks | Promotion set minimum | Mode | Oracle | Primary metrics | Stage 1→2 threshold | Hard limits | LLM judge |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | reviewer/requirements | 30 tickets: 15 seeded with contradictions, 15 clean *(starting value)* | 20 tickets: 10 seeded with holdout contradictions, 10 held-out clean *(starting value)* | Artifact-seeded | Findings matched to defect specs (S-GEN-041) | Precision, recall | Precision ≥70%, recall ≥60% *(starting value)* | No edit to the artifact; schema-valid output in every run | Yes, for rewording and question quality |
  | reviewer/<other type> (default until the owning role sets its own row) | 30 artifacts: 15 seeded, 15 clean *(starting value, `docs/decisions.md`, 2026-11-20)* | 20: 10 seeded with holdout seeds, 10 held-out clean *(starting value)* | Artifact-seeded | As above | Precision, recall | Precision ≥70%, recall ≥60% *(starting value)* | As above | Per checklist |
  | LLM judge | 30 human-labelled items per rubric | The 30-item calibration set, labelled per S-GEN-068 | None | Matches the human score | Agreement | ≥80% *(starting value)* | Pinned model and prompt | n/a |
  | Improver | Judged by the visible and hidden sets of the agent it changes | n/a | As that agent | Regression rule | That agent's primary metrics | No promotion: every PR needs the regression rule and human approval | Touches only S-GEN-027 paths | No |

  The seeding agent and the strategy designer have no eval row and no stage. The seeding agent's quality is tracked by the seed-validity rate (S-GEN-067). Every strategy change is reviewed by reviewer/strategy and the human. A reviewer is advisory at every stage; meeting its threshold only qualifies it for pre-review (S-GEN-062). *Depends on:* S-GEN-041, S-GEN-062, S-GEN-067, S-GEN-068.
- **S-GEN-065** Eval records of hidden and promotion runs are split by sensitivity (`docs/decisions.md`, 2026-11-20):
  - Per-task records, outputs and transcripts go to the eval-private object-storage prefix, which only the eval runner can read. Retention follows S-DATA-007.
  - The outcome store gets only aggregate records per agent, per set and per skill version, keyed by opaque set IDs. Each one carries the scores, summed `cost_usd` and tokens, and counts per `status` (`docs/decisions.md`, 2026-11-20), with no per-task detail. The eval runner writes one at the end of every eval run, so the cost job (S-GEN-058) and the triage digest (S-GEN-063) count blind runs too.
  - Eval reports on skill PRs show per-task detail for visible tasks and aggregates for hidden ones. Promotion reports show aggregates only.
  - **Seeding-agent runs, and judge runs on hidden or promotion items,** hold seeds or held-out items, holdout seeds included. So:
    - **Transcripts and outputs:** a seeding run keeps no transcript; its outputs are the seeds and specs it writes to `staff-evals-private`. A judge run's transcript and output on a hidden or promotion item go only to the eval-private prefix, written by the eval runner, which launches the judge job (S-GEN-042). Neither reaches the outcome store's transcript storage.
    - **Run records:** these runs' records under `eval-records/` (S-GEN-010) hold no free text, and only opaque IDs in `input_refs` and `output_refs`, as `seeded_bug_set` does (S-GEN-029). Their scores and costs still count (S-GEN-058).

  *Depends on:* S-DATA-007, S-GEN-010, S-GEN-028, S-GEN-029, S-GEN-042, S-GEN-058.
- **S-GEN-066** Agents under eval run in a sandbox job:
  - It holds the model endpoint credential, plus test-only credentials for the pinned eval environment where the agent runs the product (S-TESTAB-004).
  - It holds no repo, tracker, private-store or outcome-store token.
  - Its egress is limited to the model endpoint, the eval environment and the package mirror. It has no route to the code host or tracker, and none to the agent trace store or a collector (S-SEC-012). Neither has the LLM judge's sandbox (S-GEN-042).
  - The eval runner injects the task inputs, and the harness captures what the agent would have written (PRs, comments, labels) instead of posting it.

  This sandbox profile can be reused outside eval runs, with a launcher taking the eval runner's place. The same launcher (S-DEVOPS-024) also runs the S-SEC-007 `read` stage. That stage is not an S-GEN-066 profile: it holds read-only code-host and tracker tokens.

  **Trace egress** (S-SEC-012). Of the jobs this launcher runs, only those of live product-repo agents may admit the agent trace store's OTLP endpoint (case 1) or the collector (case 2, S-GEN-020): a live reuse of this profile (for example `work`, or `tokenless` for a live agent) or the `read` stage. They admit it statically, in human-authored egress lists (S-SEC-007). Eval sandboxes, the LLM judge's sandbox, seeding jobs and check `run` jobs never do, and neither does the interactive variant.

  The interactive variant (S-GEN-004) is narrower:
  - it holds no test-environment credentials, and its egress reaches only the model endpoint, never the agent trace store or a collector;
  - it starts only from the single-session bundle the launch wrapper publishes;
  - its only output is the transcript, which the post-session hand-off takes over.

  *Depends on:* S-TESTAB-004, S-SEC-007, S-SEC-012, S-GEN-004, S-GEN-020, S-GEN-042, S-DEVOPS-024.
- **S-GEN-067** Every seed and clean artifact carries a machine-checkable spec:
  - **Diff and image seeds:** a scripted symptom check that fails on the seeded version and passes on the corrected one.
  - **Artifact seeds:** a defect spec: location, the rule or ID it violates, and the corrected text.
  - **Clean artifacts:** a declaration that no defect was seeded.

  **Seed-validity rate:** seeds and clean artifacts confirmed valid by human verdict / those reviewed, last 40. Only seeds that land in the visible set are reviewed. Every batch is assigned at random (S-GEN-028), so the visible seeds are an unbiased sample. They are about half of all seeds: two-thirds are non-holdout, and 70% of those are visible. Items released after rotation or retirement (S-GEN-041) are added to the sample. The threshold is ≥95%. Both values are *(starting value, `docs/decisions.md`, 2026-11-20)*.
  - **Who computes it:** the ops stage job, daily, from the seed verdicts under `eval-records/` (S-GEN-010), each joined to the `skill_version` of the seeding run that made the seed. The eval runner doesn't read the outcome store, so it never computes the rate.
  - **Below the threshold:** the digest raises a threshold alert (S-GEN-063), and the human reads which seeding skill versions the window holds from `eval-records/`. The seeding skill is fixed through a staff PR. Once it merges, the human dispatches the rebuild of the hidden and promotion sets built with those versions, and the seeding agent and the eval runner carry it out.

  *Depends on:* S-GEN-010, S-GEN-028, S-GEN-037, S-GEN-041, S-GEN-063.
- **S-GEN-068** Label-based agents are knowledge drafting, the equivalence filter and the LLM judge. Their human-labelled hidden set guards only against the improver, not against the human. The human has seen every item, and the visible-assignment PR shows which items of a batch went hidden (S-GEN-028). The guard against the human is the promotion set:
  - Promotion sets for these agents are built only from batches labelled after the skill version under promotion was frozen, for example from live verdicts.
  - Hidden sets use seeded items wherever a seeding mode exists. Seeded items keep both guards.

  *Depends on:* S-GEN-028, S-GEN-038.

## Self-improving loop

- **S-GEN-046** The loop runs per agent:
  1. **Work:** the agent runs in CI.
  2. **Record:** run records and verdicts are stored.
  3. **Reflect:** a weekly improver starts from the agent's experience report (S-GEN-075), finds patterns and proposes edits to skills or learnings, within the PR cap in S-GEN-070. An edit drawn from the report is a lesson (S-GEN-076).
  4. **Gate:** the edit arrives as a PR. The eval runner scores it on the agent's visible and hidden sets. It merges only if it passes the regression rule and the human approves.

  *Depends on:* S-GEN-027, S-GEN-036, S-GEN-070, S-GEN-075, S-GEN-076.
- **S-GEN-047** The improver reads transcripts and outcome text, which are untrusted (S-SEC-001), so S-SEC-002 applies to it. *Depends on:* S-SEC-001, S-SEC-002.
- **S-GEN-048** Every always-loaded file keeps a fixed size limit. The improver moves aging detail into on-demand references instead of growing the file.
- **S-GEN-049** Every experiment is logged in `staff/experiments/` with one template: **hypothesis · setup · versions · baseline · number of runs · what the agent produced · false positives and misses · cost and time · reviewer time spent · conclusion · next step.**

## Experience DB

The Experience DB turns structured findings from live work into a private ledger. The ledger is used for tuning and for eval seeding. At runtime, only human-approved lessons are used, and nothing in it comes from eval data. It is not a new store and not a new agent. It builds on three existing parts:
- **Outcome store (S-GEN-010, -029, -031):** the store keeps per-run records and verdicts. The Experience DB adds one record kind for per-item findings that run records don't carry: reviewer finding codes, check reason codes, review rounds, defect items, design requests and questions. Harness refusals, which run records already carry, are read from the run records. It keys every item by class across runs.
- **Improver (S-GEN-046, -047):** today it reads run records and untrusted transcripts. The Experience DB gives it a report of codes and counts as its starting point. Every edit it draws from that report becomes a lesson, with a source and a live follow-up. No new writer of prompts is added.
- **Evals (S-GEN-028, -065):** the ledger holds no eval data. Its only link to evals runs one way: class keys seed new tasks.

- **S-GEN-074** Experience records. A nightly **experience harvest check** emits one `experience` record (S-GEN-031) through the recorder for each structured item about a live agent output in the product repo or tracker. Its script is human-authored in staff-core `checks/` (S-GEN-025). It runs in the product repo's CI and reads through the staff-core reader with read-only access (S-DEVOPS-021). S-DEVOPS-061 runs it. Harness refusals are the one source it doesn't harvest: the report reads them from the live run records (below).

  | Source | Class code | `item_ref` | Subject run (`drafting_run_id`) |
  | --- | --- | --- | --- |
  | Reviewer finding (machine-readable block) | Checklist item ID, classification, severity | (comment ref, `finding_id`), because one reviewer comment carries several findings | The run that drafted the reviewed artifact. The reviewer's run is `source_run_id` |
  | Failed required check on an agent PR | Check name, reason code | (PR, head commit, check name): a re-run on the same commit counts once, a fix-up commit counts again | The run whose commit the check ran on |
  | Requested-changes review on an agent PR, by an operator account (S-GEN-071) | `review_round.<reason>`: the operator's reason code, or `none` (Review reasons, below) | The review ID | The run whose head commit was reviewed |
  | Requirement-defect item, design request | Kind, need | (comment ref, item ID) | The emitting run |
  | Agent question (S-BA-014's common block) with its outcome | Question kind; outcome `recommended` (label `a`), `alternative` (another label) or `free`; plus the option's `code` where the block gives one | (answer comment ref, question `id`), because one comment can answer several questions. A `free` outcome with no answer line uses (question comment ref, question `id`) | The asking run (the question block's `run_id`) |
  | Harness refusal of a live run's output, or of items in it | Refusal reason code (S-GEN-029 `refusal_codes`) | The refused run's `run_id`, so a code counts once per run | The refused run |

  Verdict labels are not harvested again. The report joins the existing `verdict_update` records (S-GEN-071) by item reference.
  - **Fields:** `run_id` (the harvest job), `check {name, version}`, `drafting_run_id`, `source_run_id`, `source`, `agent`, `area`, `class_code`, `item_ref`, `event_at` and, on review items only, `reason_list_version`, as in the table and below.
  - **Key:** every experience item is keyed by (source, `item_ref`, `class_code`). A window harvested twice gives the same keys (S-DEVOPS-061), and readers count each key once (S-GEN-075). `event_at` is not part of the key.
  - **Event time (`event_at`):** the UTC time of the item's own event, as S-DEVOPS-061 defines that event per source; the item's harvest day is its date. It is read from the item, never taken from the harvest run, so a backfill or a late window gives the same `event_at` as an on-time run. A harness refusal has no `experience` record: its event time is the refused run's `ended_at` (S-GEN-029).
  - **Review reasons** (`docs/decisions.md`, 2026-12-06). The operator may give the reasons for a requested-changes review as lines in that review's own body, each holding only `reason <code>` or `reason: <code>`. The codes come from one fixed list for every role.
    - **The list:** it sits with the harvest check's own files under staff-core `checks/`, so a change to it is an eval-free patch (S-GEN-022). It is human-only (S-GEN-025) and carries its own version, separate from the check's: a change to the list alone bumps the list version, not `check.version`. A code is never renamed or reused. A retired code stays listed as retired, so older records still validate; a new reason line that names it is stored as `review_round.other`. The starting list is in Assumptions item 27 *(starting value, `docs/decisions.md`, 2026-12-06)*.
    - **From an operator only:** the harvest reads reason lines only in the body of a review it keeps, and it keeps a review only from an account in `governance/operators.yml` (Expected author, below). A reason line anywhere else, in a comment or in a review in another state, counts for nothing.
    - **One item per distinct code** in the review, with class `review_round.<code>`, so a review with two reasons gives two keys. A code not on the list is stored as `review_round.other`. Review items also carry `reason_list_version`.
    - **No reason line:** the review is one item with class `review_round.none`. Like `review_round.other`, it counts only toward the round rate, never as a recurring class (S-GEN-075).
    - **Edited reviews:** the harvest reads the code host's edit marker for the review body through the reader (S-DEVOPS-021). In a review whose body was edited after submission, it ignores every reason line, emits the review as `review_round.none`, and counts each ignored line per source as an ignored reason, apart from the author drops. This follows the rule for edited QA verdict comments (S-QA-053; `docs/decisions.md`, 2026-12-05). An unedited review gives the same keys on every harvest, so a partial or overlapping harvest (S-DEVOPS-060, -061) only fills in missing keys. An edit made after an earlier harvest adds at most a `none` key, which only feeds the round rate, and that counts each review ID once. To change a reason, the operator doesn't edit; an edit loses the review's reasons, and the count shows how often. A wrong reason is an accepted loss: the operator leaves the review as it is and posts no correction review, because a new changes-requested review would count as another round in the round rate.
    - **The round number is never part of the class.** It says how many rounds a PR took, not what went wrong; the round rate carries it.
    - A reason line is never read as a question answer line (S-BA-014) or a role verdict form (S-GEN-071), and neither of those is read as a reason line.
  - **Expected author only.** The staff-core reader returns account IDs (S-DEVOPS-021), and an item is kept only when its author or actor is the expected account:

    | Item | Expected account |
    | --- | --- |
    | Reviewer finding | The staff-review identity |
    | Defect item, design request, question | The plugin identity of the subject agent |
    | Human answer, requested-changes review | An account in `governance/operators.yml` (S-GEN-071) |
    | Check result | The check run's stamp names a run of the workflow that the S-DEVOPS-020 registry lists for that check name, at its pinned ref (S-DEVOPS-061). The CI app ID alone isn't enough, because that app runs every workflow on a PR, including fork PRs (S-SEC-006) |
    | Harness refusal | The ledger entry holding the run's `agent_run` record was appended by the recorder's ledger writer app (S-DEVOPS-059). An entry by any other account, the human's included, is dropped |

    Every other item is dropped. The check emits a drop count per source with its records, the report counts refusal drops itself, and the digest shows both (S-GEN-063).
  - **Harness refusals.** When the harness refuses a live run's output or items in it, the run record carries the reason codes in `refusal_codes` (S-GEN-029). Each code is one item, and its source of truth is the run record the recorder wrote, not a comment. The report reads these items from the `agent_run` records in the ledger repo. No `experience` record is emitted for them, and the harvest, which never reads the ledger (S-DEVOPS-061), is unchanged.
  - **Refusal recurrence unit,** which stands in for "PR or ticket" in the recurring-class rule (S-GEN-075). It is the PR or ticket that the run's `trigger.ref` belongs to; a comment or review trigger maps to its PR or ticket. A run whose trigger has no PR or ticket, such as a scheduled or dispatched upkeep run, counts its UTC run day, the date of its `ended_at`, as the unit.
  - **Codes and references only.** A record has no free-text field, and no untrusted text (S-SEC-001) is copied into it. Codes are read only from machine-readable blocks, check outputs, operator reason lines and `refusal_codes`. They are validated against the code list in the owning plugin's schema (human-only, S-GEN-025), where staff-core owns the codes of its common harness checks. The review-reason list sits with the harvest check instead (Review reasons, above). The role code lists are S-BA-058, S-ARCH-055 (with -031, -033), S-DEV-046, S-QA-055 (with -046) and S-DEVOPS-063. Any other value is stored or counted as `other`. Check codes are keyed with their check name, so roles may name their fail-closed codes differently (for example `check_error` or `<check>.not_run`).
  - **Questions** (S-BA-014; `docs/decisions.md`, 2026-12-05):
    - **Answer rule:** S-BA-014's common rule, and no other pattern. An answer line resolves to the latest question with that `id` on the same ticket or PR posted before it, which covers two write stages that picked the same `Q-n`.
    - **Final outcome:** the first matching answer line posted within 7 days of the question, or `free` once those 7 days pass with none *(starting value, `docs/decisions.md`, 2026-12-05)*. Only answer lines inside that window count. Any other answer line, whether a later line or one posted after the 7 days, is ignored and counted per source as an ignored answer, apart from the author drops. So a first answer on day 8 can't add a second key after the `free` outcome, and each question has one key.
  - **Agent attribution:** every write stage puts `agent` and `area` in its comment block, never in a read-stage schema. ARCH, DEV and DEVOPS share the staff-engineering identity, so the account alone can't tell their agents apart. The harvest takes the posting agent, and with it the code list and kinds, from that field.
    - **Working-agent blocks** (posted by the staff-product, staff-engineering or staff-qa write stages):
      - **Always:** the block's `agent` must be an agent of the posting identity's plugin. Otherwise the item is dropped and counted per source.
      - **On a PR whose branch prefix the posting plugin owns** (S-DEVOPS-019): the field must also name the prefix's owner, an agent of that plugin that a role decision lets post on that PR, or an agent of that plugin that adds its change there under S-GEN-060's overlap rule (for example `arch-upkeep` commenting on an `agent/architect/*` PR). A mismatch is dropped and counted per source.
      - **On another plugin's agent PR, or on a ticket:** the plugin check above and the account check are the evidence. Cross-plugin posting is normal there, for example test generation on `agent/developer/*` PRs (S-QA-018).
    - **Shared-reviewer blocks** (posted by the staff-review identity): accepted on any agent PR, with no branch-prefix check, and attributed by their own `agent` field, which must name a `reviewer/<type>` agent. A block that names any other agent is dropped and counted. The finding's subject agent still comes from the subject run (above).
  - **Live only, never eval data.** The check reads only product-repo and tracker items, where eval runs never post (S-GEN-066). The report reads only the ledger repo, which holds no eval-derived record (S-GEN-010), and it also drops any item whose subject run has an `eval_set` (S-GEN-029). So a refusal in an eval run never counts. Eval aggregates (S-GEN-065), released items (S-GEN-041) and labelled-batch records (S-GEN-071) never enter the ledger.
  - **Private.** Records live only in the outcome store's ledger repo (S-GEN-010). Working agents, the seeding agent, the judge and the eval runner never read them (S-GEN-026). Retention follows S-DATA-007 for run records; deletion follows S-DATA-008.
  - **Scope:** outputs of working agents, and of the shared reviewer's product checklists. Meta agents are out of scope.

  *Depends on:* S-SEC-001, S-SEC-003, S-SEC-004, S-DATA-007, S-DATA-008, S-GEN-010, S-GEN-022, S-GEN-025, S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-041, S-GEN-060, S-GEN-065, S-GEN-063, S-GEN-066, S-GEN-071, S-SEC-006, S-DEVOPS-019, S-DEVOPS-020, S-DEVOPS-021, S-DEVOPS-059, S-DEVOPS-060, S-DEVOPS-061, S-BA-014, S-BA-058, S-ARCH-031, S-ARCH-033, S-ARCH-055, S-DEV-039, S-DEV-046, S-QA-018, S-QA-046, S-QA-053, S-QA-055, S-DEVOPS-063.
- **S-GEN-075** Experience report, the offline use. A human-authored script in `ops/**` builds a per-agent report from the experience items (S-GEN-074) and their verdicts, as of a given date. It reads only the ledger repo (S-GEN-010). The outcome store is append-only, so the date reproduces the report. The report is generated, not committed (S-GEN-012). The human and the improver read it. It holds only class codes, counts, rates and item references:
  - **Class key:** (subject agent, source, class code). For a reviewer, the report also counts its own findings by verdict, so rejected findings show up as its false-positive classes.
  - **Severity is per checklist** (`docs/decisions.md`, 2026-12-05). BA and QA checklists use `blocker | major | minor`; ARCH, DEV and DEVOPS use `major | minor`. The report never compares or aggregates severities across checklists; a severity is only part of a class code within its own checklist.
  - **Sign-off codes:** a failed-check code that its code list marks `signoff` is an expected flag the human signs off, for example S-DEV-046's `flag_` codes and BA's and ARCH's flagged-diff codes. It counts only toward a flag rate per agent: flagged items per subject run. It is never a recurring class, a lesson target (S-GEN-076) or a seeding candidate (S-GEN-077). This closes OD-DEV-4.
  - **Review rounds:** every requested-changes review counts toward a round rate per agent: reviews per subject run, each review ID once, whatever its codes. A coded round (`review_round.<code>`, S-GEN-074) is also a class like any other. `review_round.none` and `review_round.other` count only toward the round rate: they are never a recurring class, a lesson target (S-GEN-076) or a seeding candidate (S-GEN-077), because they don't say what went wrong.
  - **Recommendation overrides:** per agent and question kind, the share of final question outcomes that aren't `recommended` (S-GEN-074). It is comparable across roles, because `a` is always the recommended option (S-BA-014).
  - **One count per key:** each experience key (source, `item_ref`, `class_code`, S-GEN-074) counts at most once, however many records carry it. The report keeps the first-logged record per key, in the ledger's entry order (S-DEVOPS-060), and uses that record's fields, `event_at` included. A later duplicate never moves the item.
  - **Dating:**
    - **As of a date:** a report as of date D reads only the ledger entries appended by D, verdicts included. That is what makes it reproducible.
    - **Event windows:** within those entries, each item is placed in time by its `event_at` (S-GEN-074), never by its append time. The 30-day recurring-class window counts the items whose `event_at` falls in it. A late or backfilled item joins the window of its event from the first report that can see it. An item that counts once the human confirms it is still placed by its `event_at`, not by the verdict's time.
    - **Runs** are placed by their `ended_at` (S-GEN-029).
    - **Older records:** an experience record without `event_at`, or a run record without `ended_at`, falls back to its append time (Assumptions item 27). The append time is a close stand-in only where the record came straight from its own `record` job (S-DEVOPS-060): usually within that job's timeout, though an interactive session's post-session hand-off (S-GEN-004) can append later, still small against the 30-day window. So two kinds of fallback-dated item are left out of the recurring-class count, and the report shows them per agent as an undated count instead:
      - an experience record without `event_at`, because a harvest can append it days or months after its event (S-DEVOPS-061);
      - a refusal on a run record without `ended_at` that was appended up to the end of the S-DEVOPS-062 move, because the move gave months of history one append time. The human sets that end, once, in the report's configuration in `ops/**`. An installation with no move has none.

      A refusal on a run record appended after the move keeps its append time and counts.
  - **Counting items:** a reviewer finding, defect item or design request counts once the human confirms it (S-GEN-071). A failed check, a review round or a harness refusal counts when it happens; a question counts when its outcome is final (S-GEN-074).
  - **Verdict per finding:** a verdict on a reviewer comment applies to every finding in that comment. A per-finding disposition takes precedence where the role records one by `finding_id`, for example BA's `review_dispositions` (S-BA-006). Agents write those dispositions, and only the human gives verdicts (G12). So a disposition counts only when two things hold:
    - it is merged on the default branch;
    - the author of the comment it cites is an account in `governance/operators.yml` (S-GEN-071).

    The mapping:

    | Disposition | Counts as |
    | --- | --- |
    | `accepted` | Confirmed |
    | `rejected` | Rejected |
    | `declared` | The comment-level verdict |

    Where a comment mixes findings and no counting disposition exists, the comment-level verdict applies to all of them. That imprecision is accepted.
  - **Recurring class:** at least 3 counting items, across at least 2 distinct PRs or tickets, in the last 30 days by `event_at` (Dating, above) *(starting value, `docs/decisions.md`, 2026-12-05)*. It excludes `signoff` codes and uncoded review rounds (above). For harness refusals, the refusal recurrence unit of S-GEN-074 takes the place of the PR or ticket.
  - **Class rate:** counting items per subject run of the agent, per skill version (S-GEN-029). Each item goes with its subject run: that run's `skill_version`, and, for a time window, that run's `ended_at`, not the item's `event_at`. So a finding confirmed weeks later still lands on the version and window that produced the output.
  - **Lesson follow-up:** each lesson (S-GEN-076), with its class rate before and after.

  The improver's Reflect step (S-GEN-046) and the human's tuning passes start from it. Its recurring classes are the seeding candidates for S-GEN-077. The ops jobs run it weekly, and the daily digest (S-GEN-063) shows only its counts per agent: recurring classes, lessons due for review, flagged lessons and unmeasured lessons. *Depends on:* S-GEN-004, S-GEN-010, S-GEN-012, S-GEN-025, S-GEN-029, S-GEN-020, S-GEN-046, S-GEN-063, S-GEN-071, S-GEN-074, S-GEN-076, S-GEN-077, S-BA-006, S-BA-014, S-DEV-046, S-DEVOPS-060, S-DEVOPS-061, S-DEVOPS-062.
- **S-GEN-076** Lessons, the only runtime use. A lesson is a rule in an agent's `learnings/<agent>.md` or skills that cites recurring classes from the report, never a `signoff` code or an uncoded review round (`review_round.none` or `.other`, S-GEN-075).
  - **Path to a prompt:** only through a merged staff PR. The improver authors it within S-GEN-027 and S-GEN-070, or the human does. Only the human merges it (G4). Working agents never read the ledger or the report.
  - **One lesson per PR,** so its effect can be attributed.
  - **Content:** staff is product-agnostic (S-GEN-002, S-GEN-011) and its repo may be public, so a lesson is product-agnostic. It carries an ID unique in its file, its class keys and the report date. It never carries item references or quoted content. A finding that needs a product fact goes to product knowledge through a reviewed PR (S-GEN-019), not into a lesson.
  - **Before it merges:** the S-GEN-046 gate, a full eval on the visible and hidden sets under S-GEN-036. A visible-only tuning check doesn't count (`docs/decisions.md`, 2026-12-04).
  - **Before it stays:** 4 weeks after the pin bump that installs it (S-GEN-024), the report compares the class rate with the 4 weeks before, placing each item by its subject run's `ended_at` (S-GEN-075). Each window needs at least 10 subject runs. All three values are *(starting value, `docs/decisions.md`, 2026-12-05)*. A window short of 10 runs grows until it has them.
    - **Unmeasured:** if the after-window still has fewer than 10 runs 12 weeks after the pin bump *(starting value, `docs/decisions.md`, 2026-12-05)*, the report marks the lesson "unmeasured", the digest counts it, and the human decides.
    - **Confounded:** the report marks a window in which the class's source changed. That covers a new reviewer checklist skill version, a pre-review switch turned off (S-GEN-062), a new version of the check that emits the class (`check.version`), a new review-reason list version for `review_round.*` classes only (S-GEN-074), and, for a harness refusal, a new version of the staff-core or plugin validation that emits the code. It also marks a window that holds runs without `ended_at` appended up to the end of the S-DEVOPS-062 move (S-GEN-075). A later run without `ended_at` is placed by its append time and confounds nothing.
    - **Outcome:** if the rate is not lower, the report flags the lesson and the digest counts it. The human keeps or retires it; nothing retires a lesson automatically. A retirement is a PR that removes it.
  - **Never from eval data:** a lesson cites only ledger classes, and the ledger holds no eval data (S-GEN-074). Hidden and promotion per-task data stay where S-GEN-065 puts them, out of reach of the improver and the human (S-GEN-026, S-GEN-028). So no lesson can come from a hidden or promotion task.

  *Depends on:* S-GEN-002, S-GEN-011, S-GEN-019, S-GEN-020, S-GEN-024, S-GEN-026, S-GEN-027, S-GEN-028, S-GEN-036, S-GEN-046, S-GEN-062, S-GEN-063, S-GEN-065, S-GEN-070, S-GEN-074, S-GEN-075, S-DEVOPS-062.
- **S-GEN-077** Experience seeding. Recurring classes become seeding inputs for eval tasks:
  - **Scope:** only agents with a seeding mode (S-GEN-040). Label-based agents follow S-GEN-068.
  - **Input:** the human dispatches a seeding run with a list of class keys, validated against the plugins' code lists. A `signoff` code or an uncoded review round is never one (S-GEN-075). That is the seeding agent's only input from the ledger: no counts, references or records. Its token scope (S-GEN-026) is unchanged.
  - **Tasks:** the seeding agent writes fresh tasks that show the class, each with a spec (S-GEN-067). A live item is never copied or replayed into a hidden or promotion task, because the human has reviewed it (S-GEN-068).
  - **Assignment:** the eval runner assigns these batches at random across visible, hidden and holdout, like every other batch (S-GEN-028; `docs/decisions.md`, 2026-12-05). A class that a lesson targets is still measured on the hidden and promotion share, which nobody tuned on. The visible share joins the seed-validity sample as usual (S-GEN-067).
  - **Sizes:** the tasks fill existing slots at the next rotation (S-GEN-037) or rebuild (S-GEN-038), within the kinds and sizes of the agent's eval row. Set sizes and catalogue sizing (S-GEN-039) don't change. At most a third of an agent's hidden tasks, and a third of its promotion tasks, come from experience seeding *(starting value, `docs/decisions.md`, 2026-12-05)*. A task whose random draw would exceed that cap is retired unused, never moved to another set, so the draw stays random.
  - **Results:** they come back only as S-GEN-065 aggregates, which never enter the ledger.

  *Depends on:* S-GEN-026, S-GEN-028, S-GEN-037, S-GEN-038, S-GEN-039, S-GEN-040, S-GEN-065, S-GEN-067, S-GEN-068, S-GEN-074, S-GEN-075.

## Rollout stages

- **S-GEN-050** How stages work:
  - The human sets each agent's stage per area in `.staff/stages.yml`, which only the human edits.
  - A daily ops stage job evaluates the demotion triggers from run records (`agent`, `area`, `stage`). When one fires, it writes a demotion ceiling per agent per area as a CI variable.
  - The effective stage is the lowest of three values: `stages.yml`, the demotion ceiling and the throttle ceiling (S-GEN-072). Every agent workflow computes it before starting. The ops jobs cannot raise a stage above `stages.yml`.
  - To promote, the human raises `stages.yml` and clears the demotion ceiling. Lifting a throttle never clears a demotion.
  - Every change to a stage or ceiling is written to the outcome store.

  *Depends on:* S-GEN-017, S-GEN-026, S-GEN-029.
- **S-GEN-051** Before stage 2, an agent must:
  - meet its stage 1→2 thresholds on its promotion set;
  - beat its baseline under the regression rule;
  - have its testability prerequisites in place (S-TESTAB-001);
  - have a diff check for every artifact type it changes (G3).

  *Depends on:* S-GEN-020, S-GEN-036, S-GEN-038, S-TESTAB-001.
- **S-GEN-052** Stage table. Values are *(starting value, `docs/decisions.md`, 2026-11-20)*, generalised from the legacy doc:

  | Stage | What the agent may do | Promote when | Demote when |
  | --- | --- | --- | --- |
  | 1 Advisory | Comment and draft only | Promotion-set scores meet the stage 1→2 thresholds in 2 consecutive eval runs; ≥20 human verdicts with output precision ≥70% | n/a |
  | 2 Proposing | Open PRs. Every PR gets a full review | Acceptance ≥70% over the last 20 PRs; the role's stage-2 quality metrics hold (OD-GEN-5); no guardrail breach merged | Acceptance <50% over the last 20 PRs, a guardrail breach merged, or a role-specific trigger (OD-GEN-5) → stage 1 |
  | 3 Light-review lane | PRs inside the role's narrow change class (S-GEN-053) get one-click human approval from a daily batch summary | Lane revert rate ≤5% over the last 20 lane PRs, sustained for 4 weeks | Lane revert rate >10% over the last 20, or one critical miss defined by the role → stage 2 |
  | 4 Wider scope | Same permissions in more areas | n/a | Any demotion trigger in an area → that area back to stage 2 |

  *Depends on:* S-GEN-032, S-GEN-050, OD-GEN-5.
- **S-GEN-053** Stage 3 is a light-review lane with human approval, never auto-merge (`docs/decisions.md`, 2026-11-20). Each role strategy defines its eligible change class, which must be narrow, mechanical and covered by a guard check. A role that defines none tops out at stage 2. *Depends on:* S-GEN-003, OD-GEN-5.
- **S-GEN-054** Rollback at any stage means re-pinning the previous plugin version (S-GEN-023) or turning the agent's workflow off (S-GEN-069). *Depends on:* S-GEN-023, S-GEN-069.
- **S-GEN-055** Autonomy grows per agent and per area, one area at a time.
- **S-GEN-073** Rollout across roles goes one role and one area at a time. The next role starts only once the human's review minutes per day (S-GEN-032) average ≤60 over 10 working days *(starting value, `docs/decisions.md`, 2026-11-20)*, once that metric is calibrated. One-off labelling work is scheduled in batches and counted in the same metric: calibration sets, labelled rules, seed-validity verdicts and stage-1 verdicts. The human chooses which role goes first (Open questions). *Depends on:* S-GEN-032, S-GEN-055.

## Cost

- **S-GEN-056** Every agent has a per-run cost cap and a wall-clock cap. They are enforced with turn limits and job timeouts and checked against the run record. Role strategies set the caps for role agents (OD-GEN-4). An agent without caps doesn't run. *Depends on:* S-GEN-029, OD-GEN-4.
- **S-GEN-057** Caps for the cross-role agents. Improver and reviewer/requirements are *(starting value)*. The rest are *(starting value, `docs/decisions.md`, 2026-11-20, general round 1)*.

  | Agent | Per run | Wall-clock |
  | --- | --- | --- |
  | Improver | $15 | 60 min |
  | reviewer/requirements | $0.50 | 5 min |
  | reviewer/<other type> (default) | $1 | 10 min |
  | LLM judge (per scored item) | $0.20 | 2 min |
  | Seeding agent | $5 | 30 min |
  | Strategy designer | $15 | 60 min |
- **S-GEN-058** The human sets one monthly cap across all agents (placeholder). A scheduled cost job sums the run records.
  - **At 80%** *(starting value)*: it alerts the human. It also turns off `EVALS_ENABLED` and `IMPROVER_ENABLED` *(starting value, `docs/decisions.md`, 2026-11-20)*.
  - **At 100%** *(starting value)*: it turns off `AGENTS_ENABLED`.

  The sum includes the aggregate records of blind eval runs (S-GEN-065). When a new budget month starts, the cost job turns back on only the switches it turned off for budget. Switches the human turned off stay off. *Depends on:* S-GEN-029, S-GEN-065, S-GEN-069.
- **S-GEN-059** Every eval trial runs under its agent's per-run cap, and eval spend counts toward the monthly cap. *Depends on:* S-GEN-056, S-GEN-058.
- **S-GEN-069** Switches. Every staff and product workflow checks them in its G6 preamble:
  - `AGENTS_ENABLED`: every agent and meta workflow in all three repos.
  - `EVALS_ENABLED`: the eval runner and the judge.
  - `IMPROVER_ENABLED`: the improver.
  - `<PLUGIN>_ENABLED`: one per plugin.

  They are org-level CI variables, or the same variables set in each repo when the repos are not in one org. CI-variable write scope is granted per repo or org, not per variable, so the ops token alone cannot limit what it writes. The real controls are:
  - the ops job code is human-authored (`ops/**`, S-GEN-025) and writes only switches, ceilings and pre-review switches;
  - every flip is written to the outcome store and listed in the digest;
  - nothing that affects security or residency lives in a CI variable, with the one exception below. The model endpoint is in human-only config (S-DATA-002).

  **Exception: `AGENT_TRACING`** (S-SEC-012; `docs/decisions.md`, 2026-12-08). It is a repo-level variable of the product repo, never org-level, and off by default. Only the human sets it. The ops job code never writes it, though the ops token's write scope could reach it. That residual risk is contained because the switch can't widen S-SEC-012's bounds: it only turns the exporter on or off, and what may be exported is set by the fail-closed G6 tracing checks (S-GEN-020), which read only human-only config and the code-host API. Only live product-repo agent workflows read it. A flip of it writes no outcome-store event; the digest's traced-run count (S-GEN-063) shows its effect the next day.

  *Depends on:* S-GEN-020, S-GEN-025, S-GEN-026, S-GEN-063, S-DATA-002, S-SEC-012.
- **S-GEN-070** Eval cost control:
  - **Worst case per skill PR:** (visible + hidden tasks) × N × the agent's per-run cap, plus judged items × N × the judge cap. For example, test generation (unit): 20 × 5 × $5 = $500. reviewer/requirements: 30 × 5 × $0.50 = $75, plus 30 × 5 × $0.20 = $30 for the judge.
  - **Worst case per promotion attempt:** promotion tasks × N × the per-run cap. For example, 10 × 5 × $5 = $250 per test-generation layer.
  - **Worst case per staff-core release:** the sum of the per-skill-PR worst case over every agent.
  - **Baseline cache:** baseline runs are cached per (model, baseline definition, task-set version). They re-run only when one of those changes, so a skill PR pays for one variant.
  - **Skill PR budget, per agent:** 60% of that agent's worst case per skill PR *(starting value, `docs/decisions.md`, 2026-11-20)*. For example, $300 for test generation (unit) and $63 for reviewer/requirements. The eval runner stops at the budget and marks the PR "eval incomplete", which blocks merge. The human may raise the budget for one PR with a label. Once 20 skill PRs of an agent have measured costs, the fraction is revisited against the mean.
  - **Improver PR cap:** at most 1 skill PR per agent per week *(starting value, `docs/decisions.md`, 2026-11-20)*.
  - **staff-core releases:** batched, at most 1 per month, except security fixes *(starting value, `docs/decisions.md`, 2026-11-20)*.

  *Depends on:* S-GEN-035, S-GEN-056, S-GEN-057.

## Day-to-day operations

- **S-GEN-060** Concurrency:
  - **One run at a time:** each agent workflow runs in a CI concurrency group keyed by area (`.staff/areas.yml`), with cancel-in-progress off, so a run that has started is never cancelled.
  - **Triggers wait at the router, not in CI.** A concurrency group holds at most one pending run, and a newly queued run cancels the pending one (GitHub Actions). So the group only serialises runs, and the router (S-DEVOPS-017) keeps the queue. The mechanics are in S-DEVOPS-017; this decision fixes what they must guarantee:
    - **Handled** means started: an event counts as handled only once a target run for it has started, as the code host's run history shows.
    - **Waiting set:** the events the router took, minus those whose target run started, minus those dropped as `closed` (trigger item closed) or `expired` (payload past retention). An event dropped for its `class`, its `actor` or as a `duplicate` was never taken, so it never enters the set. Each drop is recorded and counted once.
    - **Durable:** the set is derived from the code host's run history, never from mutable router state, so concurrent router runs can't lose an entry. Each sweep publishes an immutable snapshot with a scan floor: the earliest of the oldest waiting take, the oldest router run still recording its dispositions, and the read time minus an in-flight allowance. The next scan starts from the earlier of that floor and the last successful poll's start, so no take falls outside every scan.
    - **A new event** goes straight to its target only when the target's group has no pending run and no older waiting event in that group. Otherwise it joins the waiting set. Two router runs that both dispatch at once only delay the one that gets cancelled, which then waits like any other.
    - **Sweep:** on a schedule, every 5 min *(starting value, `docs/decisions.md`, 2026-12-05)*, the router re-dispatches waiting events, oldest first, at most one into each concurrency group that has no pending run, with their original `event_id`.
    - **Digest:** it counts waiting events and the age of the oldest, and lists the drops (S-GEN-063).

    A cancelled pending run therefore delays its trigger and never loses it.
  - **Which jobs go through the router:** every agent start does, including operator dispatches of agent workflows and scheduled agent runs (upkeep agents). Every other staff or agent job either starts through the router or uses no concurrency group, as `record` jobs and directly dispatched non-agent workflows do (S-DEVOPS-060). Product pipeline jobs, such as deploys, may keep their own groups, because a cancelled pending deploy is replaced by a newer one (S-DEVOPS-035, -042).
  - Before opening a PR, an agent checks every open `agent`-labelled PR from any plugin. If one touches the same paths, it adds its change there as a comment instead of opening a second PR. A PR stacked on another PR's branch, such as a test PR based on its product PR, builds on that PR and doesn't count as overlapping it (S-QA-019).

  *Depends on:* S-GEN-017, S-GEN-063, S-DEVOPS-017, S-DEVOPS-035, S-DEVOPS-042, S-DEVOPS-060.
- **S-GEN-061** Review load. The human holds every review and triage role. Daily caps (`docs/decisions.md`, 2026-11-20):
  - **Working-agent PRs:** 5 per day *(starting value)*, including knowledge PRs.
  - **Meta PRs:** a separate cap of 2 per day, covering skill, strategy and pin-bump PRs. Eval-set PRs (S-GEN-037) count here too.
  - **Stage-3 batches:** a batch summary counts as one working-agent PR and holds at most 10 PRs *(starting value, `docs/decisions.md`, 2026-11-20)*.
  - **Queue order:** PRs over the cap queue in arrival order, and the human can reorder them by label.
  - **Advisory output:** comments, findings and draft tickets are listed in the daily digest by reference, not one notification each (S-GEN-063).

  *Depends on:* S-GEN-052, S-GEN-063.
- **S-GEN-062** Pre-review. Before an agent PR reaches the human, the shared reviewer runs the matching checklist on it and posts the findings as an advisory comment.
  - Only checklists that have met their stage 1→2 threshold pre-review.
  - The ops job turns a checklist's pre-review switch off when its review precision falls below 70% over the last 30 findings *(starting value, `docs/decisions.md`, 2026-11-20)*.
  - Skill PRs get the eval report instead.

  *Depends on:* S-GEN-032, S-GEN-045, S-GEN-069.
- **S-GEN-063** Triage. The ops jobs post one daily digest issue in the product repo. The product repo may be public, so every line holds only what S-DEVOPS-059's public-digest rule allows. It holds no record field other than `agent`, `area` and `status`, and those only to group counts and references, plus per-agent sums of the count fields `exporter_errors` and `spans_dropped`. So it never holds free text, cost, tokens, `transcript_ref`, `run_id`, class codes, skill versions or eval item content. Item references point only to items already in the product repo or tracker. The digest lists:
  - **Counts:**
    - runs per agent with status timeout, cap_hit or crashed, with references to the live runs' CI runs or triggering items. Blind-eval aggregates add their status counts (S-GEN-065), with no reference;
    - dropped verdict, label and timing events (S-GEN-071), and redaction_dropped records (S-SEC-004);
    - experience report counts per agent: recurring classes, lessons due for review, flagged lessons and unmeasured lessons (S-GEN-075, S-GEN-076);
    - experience drop counts per source, for items from an unexpected author, ignored answer lines and ignored reason lines (S-GEN-074);
    - waiting routed events and the age of the oldest (S-GEN-060);
    - agent tracing per agent: traced runs (live runs whose record carries `exporter_errors`), and the sums of `exporter_errors` and `spans_dropped` (S-GEN-029, S-SEC-012). A traced-run count shows a flip of `AGENT_TRACING` the next day (S-GEN-069).
  - **Threshold alerts:**
    - cost alerts (S-GEN-058), without amounts;
    - switch flips and demotions;
    - interactive sessions still `open` 2 h after their timebox, with a reference to the launch run (S-GEN-004);
    - seed validity below its threshold (S-GEN-067).
  - **References, with statuses where they help:**
    - stripped verdict labels (S-GEN-071);
    - testability gaps (S-TESTAB-001);
    - private security pointers (S-SEC-011). For `private-findings/`, the pointer is the count of objects still there and the age of the oldest, from the triage job's list-only grant, so an unfiled finding stays visible until the human deletes it (S-GEN-010, S-DATA-007);
    - escalations defined by role strategies;
    - queued PRs;
    - advisory items awaiting a verdict, each already posted as a comment, draft or PR in the product repo or tracker (S-GEN-061).
  - **Other decisions' items,** under the same rule: unlinked-finding counts per check and area (S-GEN-031), and the counts, alerts and escalations that role strategies define (for example waits on overlapping PRs, CI compute minutes, harvest staleness).

  *Depends on:* S-GEN-026, S-GEN-029, S-GEN-031, S-GEN-058, S-GEN-060, S-GEN-061, S-GEN-067, S-GEN-074, S-GEN-075, S-GEN-076, S-SEC-012, S-DEVOPS-059.
- **S-GEN-071** Verdict capture. The human gives verdicts in three ways:
  - by merging or closing a PR;
  - by applying a verdict label (`verdict:confirmed`, `verdict:rejected`, `verdict:duplicate`, `verdict:unclear`) on a PR, ticket or comment;
  - by ticking a checkbox in the daily digest issue.

  A webhook starts a recorder job, which turns each event into a verdict update record (`human_verdict`, `verdict_by`, `verdict_at`). Labelling work emits one timestamped event per item, so labelling enters the review-minutes metric (S-GEN-032). Its records are split so that held-out labels can't leak (S-GEN-068):
  - **Labelled items** (calibration items, labelled rules, any batch that feeds random assignment): the outcome store gets only a timing record, with actor, timestamp, opaque batch ID and event kind. It has no item reference and no label value. The label values go only to the eval runner, which writes them into `staff-evals-private` before assignment (S-GEN-028). The eval runner applies the same `governance/operators.yml` actor check to every label event it ingests. It drops events from any other actor and records each drop through the recorder, without the label value, so the drop appears in the digest (S-GEN-063).
  - **Seed-validity verdicts** on visible seeds, and on items released after rotation or retirement (S-GEN-041, S-GEN-067): these stay full verdict records.
  - **Interview-turn events** (`timing`, S-GEN-031): the session harness records one per human turn, with actor, timestamp, session `run_id` and event kind, and no turn content. The post-session hand-off delivers them to the recorder (S-GEN-004, S-BA-057). The recorder accepts them only from a hand-off run that an account in `governance/operators.yml` dispatched, and only for a session whose opening record is still `open`, which it reads in the ledger repo (S-GEN-026). It drops any other delivery and lists the drop in the digest.

  **Role-defined comment verdicts.** A role strategy may add a verdict form written as a comment, such as S-QA-053's operator sign-offs, rejections and sample verdicts. The check that reads it applies the same actor rule as the recorder below: by account ID, through the reader (S-DEVOPS-021), against `governance/operators.yml`. A form from any other account is dropped and listed with the digest's dropped verdict events (S-GEN-063).

  Agents never write verdicts (G12). Two checks enforce that:
  - **Recorder actor check:** the recorder accepts a verdict or label event only if its actor is one of the human's accounts in `governance/operators.yml`. That covers the merge, the label event and the edit of the digest issue. Every other event is dropped, and each drop is listed in the digest.
  - **Where the account list comes from:** the release job packages `operators.yml` into staff-core, so the recorder and the ops jobs read it from the pinned staff-core and need no staff repo token. A staff-core diff confined to `governance/operators.yml` is an eval-free patch release, and every plugin's staff-core range accepts it without re-running evals (S-GEN-022).
  - **Label strip:** an ops job removes every `verdict:*` label applied by any other actor, and logs the removal.

  *Depends on:* S-GEN-025, S-GEN-026, S-GEN-029, S-GEN-063, S-QA-053, S-DEVOPS-021.
- **S-GEN-072** Back-pressure:
  - **Working-agent PRs:** when more than 10 are queued, the ops job sets the throttle ceiling to 1 for every agent of the lowest-priority role (S-GEN-050). That role's agents then post their drafts as comments on their ticket or trigger item, as at stage 1, and open no PRs. The digest lists the drafts by reference (S-GEN-063). Other roles in the same plugin are not affected. The ceiling is lifted when the queue drops below 5. The lowest-priority role is the most recently rolled-out one, until the human sets an order in `.staff/stages.yml` (`docs/decisions.md`, 2026-11-20).
  - **Meta PRs:** when more than 4 are queued, the improver pauses.

  The values (10, 5, 4) are *(starting value, `docs/decisions.md`, 2026-11-20)*. *Depends on:* S-GEN-017, S-GEN-050, S-GEN-061, S-GEN-063, S-GEN-069.

## Role index

- **S-GEN-064** Every role strategy honours the common set:
  - S-GEN-001 to -005, -009 and -016 to -017;
  - S-GEN-020 to -044;
  - S-GEN-050 to -077;
  - every S-SEC, S-TESTAB and S-DATA decision. These are always loaded; the closing sections of the shared/ docs are on demand (S-GEN-009).

  Agent lists are indicative; each role strategy fixes its own.

  | Role | Area | Plugin | Working agents | Also honours | Delivers for shared/ |
  | --- | --- | --- | --- | --- | --- |
  | Business analyst | BA | staff-product | Analyst (drafts and refines requirements and acceptance criteria); knowledge drafting (product core, rules registry); `analyst-interview` (live kickoff interview, the only interactive agent, S-GEN-004) | S-GEN-015 (owns the requirements checklist), -018, -019 | S-TESTAB-006 (acceptance criteria, rules); requirements checklist testability items (S-TESTAB-009) |
  | Architect | ARCH | staff-engineering | Architect (ADRs, components, interface specs, quality scenarios); `arch-upkeep` (component `code_paths` and the overview). Owns the checklist of `reviewer/architecture` in staff-review. Conformance is a check script, not an agent (S-ARCH-002) | S-GEN-018 | S-TESTAB-005, -006 (ADRs, specs), -007 and -008 by design; architecture checklist (S-TESTAB-009) |
  | Developer | DEV | staff-engineering | Developer (implements ready ACs, fixes confirmed defects, writes DEV unit tests); `dev-upkeep` (autofixes, codemod migrations, dependency patch and minor bumps). Owns the checklist of `reviewer/code` in staff-review (S-DEV-002) | S-GEN-019 | S-TESTAB-004, -005, -007 and -008 in code |
  | DevOps | DEVOPS | staff-engineering | DevOps (pipelines, IaC, environments, deploy steps, monitors and load runs for DEVOPS-owned QAS); `ci-upkeep` (pin bumps through the mirror, cache keys). Owns the checklist of `reviewer/pipeline` in staff-review (S-DEVOPS-002) | S-SEC-006 in depth | S-TESTAB-002 and -003; S-DATA-003 placement |
  | Test engineer | QA | staff-qa | `test-gen-unit`, `test-gen-api`, `test-gen-ui`; `ci-healer`; `exploratory`; `mutant-drafter`; `equivalence-filter`. The mutation gate is a check, not an agent. Owns the checklist of `reviewer/tests` in staff-review (S-QA-002) | S-GEN-015 (consumes test conditions); authors `knowledge/discovered/**` (S-GEN-025) | Consumes every S-TESTAB item |

  The cross-role plugins (staff-core, staff-review, staff-meta, staff-domain) are defined in this doc.

## Assumptions

Items 1–10 are reasonable defaults the designer made. Item 11 is retired; it is now a decision. Item 12 lists the human decisions of general rounds 1 and 2 that this doc applies. Item 13 lists the starting values carried over from the legacy doc. Item 14 lists the items reworked in round 3, which the human has since confirmed as starting values. Item 15 records the review-minutes rule confirmed after round 4. Item 16 records the open-session alert confirmed after round 8. Items 17 and 18 are designer defaults. Item 19 applies the outcome-store decisions of 2026-12-05. Items 20 to 23 are designer defaults from rounds 20 and 21; item 20's interval is confirmed as a starting value. Items 24 and 25 apply auto-accepted recommendations logged on 2026-12-05. Item 26 applies the question and severity decisions of 2026-12-05 and adds designer defaults for the other harvest rules. Item 27 applies the review-reason decision of 2026-12-06. Item 28 applies the agent-observability decision of 2026-12-08 (S-SEC-012). No *(proposed)* item is open.

1. **Outcome store form** (amended by the decisions of 2026-12-05, item 19): live records in the ledger repo's issues, eval-derived records and transcripts in object storage (S-GEN-010). A database replaces the ledger repo only by a human decision, for example if the code host can't keep issues in an allowed region (S-DATA-003). Aggregate reports are generated, not committed.
2. **Agent homes:**
   - developer agents in staff-engineering;
   - knowledge drafting in staff-product;
   - the seeding agent and the LLM judge in staff-meta;
   - `mutant-drafter`, the equivalence filter and the mutation gate (a check) in staff-qa;
   - domain knowledge in human-authored `staff-domain-<domain>` plugins.
3. **Strategy docs:** they live in `docs/strategy/` in the staff repo, matching the decided paths. Strategy review is `reviewer/strategy`.
4. **Product contract paths:** as in S-GEN-017. Role strategies add their artifact paths.
5. **Identities:** each plugin with agents gets one app identity. On top of the six identities in the context doc there are separate identities for the shared reviewer, the release job and the ops jobs. This keeps token scope aligned with path scope and limits a compromise to one discipline.
6. **Blinding mechanics (S-GEN-028, S-GEN-041, S-GEN-067, S-GEN-068):** these replace the legacy "a human confirms each match", which would expose hidden and promotion seeds to a human who is also the skill author.
7. **staff-core and schema compatibility:** plugins declare the staff-core versions and the schemas they were evaluated with. The product installs exactly one staff-core.
8. **Meta PR cap scope:** eval-set PRs (rotation and visible assignments) count toward the meta cap of 2 per day, next to the skill, strategy and pin-bump PRs the decision names.
9. **Placeholders:** the human sets the monthly cap. Residency and testability are set per product (S-DATA-001, S-TESTAB-001).
10. **Switch location:** org-level CI variables, or one copy per repo if the repos are not in one org.
11. *(Retired: the back-pressure default is now a decision, applied in S-GEN-072.)*
12. **Decisions applied** (`docs/decisions.md`, 2026-11-20):
    - **Round 1:**
      - three repos, with `staff-evals-private` as a private Git repo (S-GEN-010);
      - hidden and promotion records in eval-private object storage, with aggregates only in the outcome store (S-GEN-065);
      - reviewer/requirements in staff-review, with the checklist owned by BA (S-GEN-015);
      - caps of 5 working-agent PRs and 2 meta PRs per day (S-GEN-061);
      - the round 1 proposed values accepted as starting values: the 15k-token budget, the default reviewer row, and the default reviewer, judge, seeding agent and strategy designer caps.
    - **Round 2:**
      - the round 2 values accepted as starting values: seed validity, the rollout gate, the 80% evals and improver switch-off, the improver PR cap, staff-core release cadence, stage-3 batch size, the pre-review switch-off, and the back-pressure thresholds;
      - blind-eval aggregates carry cost, tokens and status counts (S-GEN-065);
      - the most recently rolled-out role is throttled first, through the per-role throttle ceiling (S-GEN-072).
13. **Carried starting values** (`docs/decisions.md`, 2026-11-20):
    - GitHub Actions;
    - 5–10 core journeys;
    - N = 5, pooled scoring, the 5-point margin;
    - a 30% hidden split rotated every 6 weeks;
    - one-third holdout and a catalogue of ≥162 entries;
    - promotion-set rebuild after 3 failed attempts;
    - the judge at ≥80% agreement on 30 items with a 10% re-check;
    - stage thresholds and metric windows;
    - the improver and reviewer/requirements caps;
    - the reviewer/requirements eval row;
    - the 80% alert and 100% kill switch.
14. **Confirmed after round 3** *(starting value, `docs/decisions.md`, 2026-11-20)*:
    - **Human review minutes (S-GEN-032):** per item, the time from the later of the human's previous verdict and the item becoming ready, to the verdict, capped at 30 min. Calibrated once against one week of self-timed reviews before it gates rollout. Item 15 refines this.
    - **Skill PR eval budget (S-GEN-070):** 60% of each agent's worst case per skill PR. This replaces the flat $200, which never bound for reviewers and bound at 40% for test generation. It is revisited after 20 measured skill PRs per agent.
15. **Confirmed after rounds 4 and 5** *(starting value, `docs/decisions.md`, 2026-11-20; supersedes the earlier F entry, as clarified for general round 5)*:
    - **Review-minutes rule:** as stated in S-GEN-032. Elapsed time counts up to C = 30 min. Only an item over C that became ready before the human's previous review event counts F = 10 min. C and F are fitted in the timed week. A long review of an item that arrived while the human was active counts C, not F, so the long-review undercount doesn't come back.
16. **Confirmed after round 8** *(starting value, `docs/decisions.md`, 2026-11-20)*:
    - **Open-session alert (S-GEN-004, S-GEN-063):** the digest lists an interactive session that is still `open` 2 h after its timebox ends. Until the hand-off completes it, the session's reserved cost (its per-run cap) counts toward the monthly cap.
17. **No merge-method rule:** run IDs are read from the merged PR's commits through the code host API (S-GEN-029), so squash merges keep working. A rule requiring merge commits or rebase merges would add nothing.
18. **Experience DB defaults (S-GEN-074 to -077):**
    - **No new store.** The ledger is a record kind in the outcome store, which is already private, append-only, redacted, in-region and deletable by `run_id`. A separate database would duplicate all of that. Since 2026-12-05, "the ledger" (the experience records) sits in the ledger repo with the other live records (S-GEN-010).
    - **"Never from eval data" covers every set.** It applies to visible, hidden and promotion runs and to their aggregates, so eval aggregate reason codes are not harvested. Visible-set tuning keeps its existing path (S-GEN-046). Hidden and promotion results stay aggregates (S-GEN-065).
    - **Lessons live in the plugins' `learnings/` files.** That reuses the gated improver path rather than a private runtime file that the harness would inject. Staff is product-agnostic (S-GEN-002) and its repo may be public, so lessons must be product-agnostic. Product-specific fixes go through product knowledge (S-GEN-019).
    - **A harvest-check fix needs no eval re-runs (S-GEN-022).** No agent runs it and no eval reads it, so re-running every plugin's evals would measure nothing. It still ships with the monthly staff-core release, or under the security-fix exception (S-GEN-070). The monthly limit is a human decision (`docs/decisions.md`, 2026-11-20) and is unchanged.
    - **Seeding goes through a human dispatch with class keys.** The seeding agent gets no outcome-store read scope.
    - **Live follow-up windows can overlap with other lessons** of the same agent, because the improver may open 1 PR per agent per week (S-GEN-070). The follow-up only flags a lesson for the human; it never retires one, so this imprecision is accepted.
    - **"Train" means prompt, context and eval seeding.** It never means model fine-tuning.
19. **Outcome store home** (`docs/decisions.md`, 2026-12-05; S-GEN-010, -012, -026, -031; S-DEVOPS-059 to -062):
    - **Ledger repo:** GEN is product-agnostic (`docs/decisions.md`, 2026-11-20), so S-GEN-010 names no repo. The first installation's ledger repo is the private repo named in the 2026-12-05 entry. Its live records, the existing run records and verdicts included, moved there from the product repo's issue log (S-DEVOPS-062).
    - **Eval-derived records:** under `eval-records/` in the outcome store's object storage, so the ledger repo holds no eval data (auto-accepted recommendation, 2026-12-05).
    - **The eval runner reads no outcome store.** S-GEN-010 listed it as a reader, but S-GEN-026 never granted it, and S-SEC-008 binds scopes to that table. Its scoring needs (baseline scores for the regression rule, the baseline cache, attempt counts) are its own results, so it keeps them in eval-private storage, which only it reads. This scoring state holds only scores and counts, no outputs, so S-DATA-007 keeps it like run records. Seed validity is a daily aggregate over verdicts, like the stage job's other inputs, so the ops stage job computes it from `eval-records/`. That keeps S-DEVOPS-059's reader list as it is.
    - **The recorder reads the ledger** only as far as its writes need: to find the month's `staff:log` issue, and to check that an interactive session's opening record is still `open` before it accepts interview-turn events (S-GEN-071). It reads with its writer token. No separate reader is minted to the `record` level.
20. **Re-dispatching cancelled pending runs (S-GEN-060):** on GitHub Actions, a concurrency group keeps one running and one pending run, and a newly queued run cancels the pending one. Option weighed and rejected: a lock in some store with retries, which adds a store and a token. The router already sees every event, so it keeps the queue. The re-dispatch interval is 5 min *(starting value, `docs/decisions.md`, 2026-12-05, general round 20, auto-accepted recommendation)*, the same as the tracker poll (S-DEVOPS-017). Each sweep is a few API reads, and a waiting trigger then starts within about one sweep after its group frees up. A shorter interval costs more API calls for little gain; a longer one delays agents behind a busy area.
21. **Harness refusals as experience items (S-GEN-029, -074):** the run record already carries the reason codes, and the recorder writes it, so the report reads them there. A separate `experience` record would duplicate them, and the harvest would need a ledger read, which S-DEVOPS-061 avoids on purpose. Only output-validation codes count; usage limits, cancellations, timeouts and cap hits are infrastructure outcomes, not agent errors.
    - **Partial refusals:** a role fallback that drops or replaces a refused item lets the run go on, so the run keeps its status and only `refusal_codes` records the refusal. Marking such runs `crashed` would trip crash alerts and demotion inputs for output the role handled as designed.
    - **Recurrence unit:** the recurring-class rule asks for at least 2 distinct PRs or tickets so that one bad context can't make a class recurring. Mapping a trigger to its PR or ticket keeps that meaning: several comments on one PR are one context. Upkeep runs have no PR or ticket, and each scheduled day is a fresh run over the current repo, so a run day is their independent context. Counting raw trigger refs was rejected: every comment would count as its own context.
22. **Public digest (S-GEN-063, -061, -072, -076):** the product repo may be public, so the digest follows S-DEVOPS-059's rule. Drafts from throttled agents and sampled advisory items are posted where their trigger is, as stage-1 output already is, and the digest lists them by reference. Lesson flags are counts, because a lesson lives in staff, not in the product repo or tracker; the human reads which lesson from the report.
23. **Seeding and judge runs (S-GEN-065):** a seeding run's transcript holds the seeds it wrote, holdout seeds included, and a judge run on a hidden or promotion item holds that item. The human and the improver read the outcome store, so neither transcript may go there (S-GEN-028). Seeding transcripts are not kept: the seeding agent holds no eval-private write (S-GEN-026), and its outputs already sit in `staff-evals-private`. The eval runner already launches the judge job and holds eval-private write, so it stores judge transcripts on held-out items there. Seed-validity verdicts (S-GEN-067) are the visible check on seeding quality, and the hidden seeds stay blind.
24. **Router token (S-GEN-026, -060; `docs/decisions.md`, 2026-12-05, auto-accepted recommendation):** the router's history reads exceed the CI job token's hourly budget under load (DEVOPS Assumptions item 33), so the `router` level mints a read-only installation token of the ops identity. S-SEC-008 binds each token to its identity's S-GEN-026 row, so the ops row now lists that product-repo read. Lending a down-scoped subset to the router adds no identity, so OD-DEVOPS-2's "the router needs no S-GEN-026 identity" still holds. The token comes only from the vault: the interim key-storage decision of 2026-12-05 covers only the ledger and hand-off keys, so no ops key is stored as a CI secret. Until the vault exists, the router runs on the CI job token.
25. **Private findings (S-GEN-010, -026, -031, -063; S-DATA-007; `docs/decisions.md`, 2026-12-05, auto-accepted recommendation):**
    - **Why a separate prefix:** security findings from spec fuzzing (S-QA-022) are meant for the human only (S-SEC-011). The outcome store's object storage is read by the ops jobs and the improver, so the findings get their own prefix and policy.
    - **Ciphertext, not plaintext:** the decision says the record level stores the ciphertext. So the objects are the hand-off ciphertext, encrypted at rest as well. Storing validated plaintext would give the human a simpler read path, but it would change a logged decision.
    - **Key custody and rotation** (`docs/decisions.md`, 2026-12-05, general round 23): no job other than `record` gets the private key, and CI secrets can't be read back, so the human keeps their own copy outside CI and every vault-minted role and decrypts only locally. A rotation ships a new public key (DEVOPS Assumptions item 25). Objects already stored stay encrypted to the old key, so each retired private key is kept until every object encrypted to it is deleted, or those objects are re-encrypted.
    - **What the checks mean:** the recorder checks the digest and validates the decrypted content against the staff-qa findings schema, then stores exactly that ciphertext. This is an acceptance gate, not a cleaning step: PR code holds the public key and can forge a blob that passes the schema, so the human treats the decrypted content as untrusted (S-SEC-001).
    - **Redaction** (`docs/decisions.md`, 2026-12-05, general round 23): raw fuzz output can hold test-account tokens (S-SEC-005), and the recorder can't redact ciphertext. So the `run` job's base-code harness redacts per S-SEC-004 before it encrypts. Only the content of the encrypted blob changes, so this fits the decision on line 157.
    - **Digest count:** the ops triage job gets a list-only grant on the prefix: object keys (`run_id`s) and timestamps, no object reads (same decision). That is enough for the count and the oldest age, so an unfiled finding stays in view.
    - **Retention:** an object stays until the human files the advisory and deletes it. The digest keeps the count and the oldest age visible until then.
26. **Cross-role harvest rules (S-GEN-074, -075; OD-GEN-11 closed):**
    - **Questions** (`docs/decisions.md`, 2026-12-05, both question entries): one block and one answer rule for every role, so S-GEN-074 cites S-BA-014 instead of its own pattern. Keying by (answer comment ref, question `id`) keeps two answers in one comment apart. A timed-out question has no answer comment, so it uses its own comment ref. The 7-day finality is a starting value from the decision. The same 7 days also bound which answers count: an answer counted after a day-7 `free` would give the question a second key, which breaks the decision's "one key per question".
    - **Outcome code:** storing only an option code would hide whether the human took the recommendation, and storing only the label would drop ARCH's codes. So the class code carries both: the `recommended`, `alternative` or `free` outcome, plus the option `code` where one exists.
    - **Agent attribution:** the field sits in the write stage's block, because a read-stage field would come from the model. The plugin check always applies to working-agent blocks. The branch-prefix check catches misattribution within one plugin (ARCH, DEV and DEVOPS share staff-engineering) where it can: only on PRs whose prefix the posting plugin owns. It accepts an overlap comment from a same-plugin agent, because S-GEN-060 tells an agent whose paths overlap an open PR to add its change there instead of opening a second PR. Cross-plugin posting is normal, for example test generation on `agent/developer/*` PRs (S-QA-018) and BA knowledge drafting on merged product PRs, so a prefix check there would drop valid items. The shared reviewer comments on every agent's PRs, so its blocks get no prefix check either. On tickets, the account check (S-GEN-074) and the block's field are the evidence.
    - **Sign-off codes (closes OD-DEV-4):** an expected flag measures how often the human must sign off, not an agent error. Counting it as a recurring class would aim lessons and seeding at correct behaviour.
    - **Severity scales:** per checklist (option A; `docs/decisions.md`, 2026-12-05). BA's `blocker` is part of its approved checklist and Assumptions, and nothing in GEN needs a cross-checklist severity: class keys are already per subject agent, source and code. A single staff-core scale (option B) would reopen two approved role strategies for no metric that uses it.
27. **Review reasons and event time (S-GEN-029, -074 to -077; general rounds 32-33, from the first build of the experience report against live data):**
    - **Review rounds get a reason code (option a), optional per review** (`docs/decisions.md`, 2026-12-06, auto-accepted recommendation). A class that only numbers the round becomes recurring for any agent with 3 first-round change requests on 2 PRs, and names no cause a lesson could fix. Option b (rounds as counts and rates only) avoids that, but it throws away the human's most direct signal: what the human had to send back. With the code optional, a review without one falls back to option b's treatment (`review_round.none`, rate only), so the form costs the human nothing when skipped and a few seconds when used, and it never blocks a review.
    - **The form:** a `reason <code>` line in the review body, by analogy with S-BA-014's answer line. It sits in the review itself, so the existing operator check on the review (S-GEN-071) covers it, and no new comment or label is needed.
    - **One list for every role, in staff-core** (`docs/decisions.md`, 2026-12-06): the operator writes the codes, and one short vocabulary is easier to keep than five. Class keys are already per subject agent (S-GEN-075), so per-role meaning still shows. Role strategies propose additions through staff-core.
    - **List versioning:** the list sits with the harvest check's own files, so changing it is an eval-free patch (S-GEN-022). It follows the role code lists' rules (S-BA-058, S-ARCH-055, S-DEV-046, S-QA-055): never renamed or reused, retired codes stay listed. Otherwise renaming `tests` would turn past `review_round.tests` items into `other`, a lesson citing that class would go quiet without being marked confounded, and S-GEN-077 would reject the old key. The list has its own version, apart from `check.version`, because one harvest check emits every source: a new reason code should confound only `review_round.*` follow-up windows, not reviewer-finding, check, defect or question classes.
    - **Edited reviews:** the code host marks an edited review body (on GitHub, the review's `lastEditedAt` in the GraphQL API), so the harvest uses the preferred rule of S-GEN-074: an edited review's reason lines are ignored and counted. A rule that kept the codes of the first harvest run to log a review was rejected: S-DEVOPS-060 lets a `record` hand-off stop partway, and S-DEVOPS-061 lets two runs cover one day, so one review's codes can land under two harvest `run_id`s, and that rule would silently drop the later ones. Tying the codes to the body's state gives the same keys on every harvest. The cost: an edit that only fixes a typo also loses the reasons. That is rare, and the ignored-reason count shows it.
    - **Starting list** *(starting value, `docs/decisions.md`, 2026-12-06)*; the human adds or retires codes in staff-core: `requirement` (misses, misreads or goes beyond what the ticket, requirement or acceptance criteria ask), `defect` (wrong behaviour or a bug in the change), `tests` (tests missing, weak or not proving the change), `design` (conflicts with an approved design, interface or decision record), `fact` (states a product fact or assumption with no source), `scope` (touches paths or concerns outside the ticket), `split` (too large; split it), `convention` (product contract, naming, structure or style), `security` (secrets, personal data or another security concern) and `other`.
    - **`event_at` comes from the item, not the harvest.** Backfills and catch-up dispatches (S-DEVOPS-061) then give the same time as an on-time night. The per-source event is already S-DEVOPS-061's ("an item belongs to the day of its event"), so GEN cites it rather than repeating it.
    - **`ended_at` on run records.** Refusal items and subject runs are read from run records, which had no time of their own, so the report could only use their append time: the skew this round removes for experience items. Runs copied by the one-time move (S-DEVOPS-062) carry their move date as their append time, which is the worst case of that skew.
    - **Windows by event, rates by subject run.** The recurring-class window asks "how often did this happen lately", so it uses the item's event. A class rate asks "how often does this agent version produce it", so it uses the subject run: a finding confirmed weeks after the run still belongs to the version and window that drafted the output. Placing it by its own time would count it in a lesson's after-window though the lesson wasn't installed for that run.
    - **Rollout:** `event_at` and the reason lines live in the harvest check, so they ship as an eval-free patch (S-GEN-022). `ended_at` is set by the run-record emitter, which is other staff-core code, so it ships with the next normal staff-core release, and that release re-runs every plugin's evals. Evals are paused (`docs/decisions.md`, 2026-12-05), so `ended_at` waits for that release, and the fallback below applies to every run record until then.
    - **Fallback for older records:** records written before the fields existed fall back to their append time. No backfill of the old records is planned: the ledger is append-only (S-GEN-075).
      - **Where the append time is a close stand-in:** a live run record reaches the ledger from its own `record` job, usually within that job's 60-minute timeout (S-DEVOPS-060). An interactive session's completing record comes from its human-dispatched post-session hand-off (S-GEN-004), which can append later; the open-session alert fires only 2 h after the timebox. Both are small against 30-day and 4-week windows. So run records appended after the S-DEVOPS-062 move keep their append time as their date, and refusal recurring classes and lesson follow-up stay on while `ended_at` waits for its release.
      - **Where it isn't:** the move gave months of run history one append time. For 30 days after the move, those refusals would sit in one window and could form recurring classes that aren't real, which the improver and seeding would then use. So S-GEN-075 leaves refusals on run records appended up to the end of the move out of the recurring-class count, and S-GEN-076 marks a follow-up window holding such runs as confounded. The guard needs one cutoff, the end of the move, which the human sets once in the report's configuration. Experience records without `event_at` are left out wherever they were appended, because a harvest can append an item days or months after its event. They come only from harvests before the eval-free patch that adds `event_at`.
      - **Option weighed and rejected:** turning refusal recurring classes and lesson follow-up off until `ended_at` ships. Evals are paused with no end date set, so this would leave the report without refusal classes for an open-ended period, to guard against a skew on live records that is usually within one hour; an interactive session's hand-off can append later, still small against the windows.
28. **Agent tracing follow-up (S-GEN-004, -010, -017, -020, -026, -029, -063, -066, -069; `docs/decisions.md`, 2026-12-08; S-SEC-012):**
    - **A store outside the outcome store.** Spans are full content that the recorder doesn't redact, so they can't join the outcome store, which the improver and the ops jobs read. Only the human reads the trace store, and nothing in the loop or the digest depends on it: the digest counts export errors from the run records instead.
    - **The switch is the one CI-variable exception.** S-GEN-069's rule exists because the ops token can write any CI variable in its scope. A flipped `AGENT_TRACING` turns the exporter on, but never past S-SEC-012's bounds, because the G6 checks read only human-only config and the code-host API and turn content export off on any failure. So a wrong flip exposes at most what those checks already admit.
    - **Interview sessions are not traced** (S-GEN-004). The interactive sandbox holds only the model credential, so the first secrets case would put the store's key in it, and the second would add a collector route to a sandbox that is model-only by design. The session transcript is already kept, through the post-session hand-off. Tracing interviews needs an amendment to S-GEN-004.
    - **Where the detail lives.** S-SEC-012 is always loaded by every agent pack (S-GEN-009), and its first draft took the always-loaded shared/ part past the 15k packs of QA, DEV and ARCH. So shared/ keeps only the binding rule, and the enforcement that only base code carries out sits here, which agents don't load: the secrets cases, content checks and fallback (S-GEN-020), the credential (S-GEN-026), the egress (S-GEN-066) and the export counts (S-GEN-029, -063). As of the 2026-12-08 measurement (top of each doc to its Assumptions, newlines included), the always-loaded shared/ part is 15,273 characters (security 7,142, data residency 4,666, testability 3,465). That leaves a role-pack cap of 48,000 − 15,273 = 32,727 characters, and the tightest pack, QA's `mutant-drafter`/`equivalence-filter` at 32,479, is 248 under it (as recorded in the test engineer strategy's Assumptions, item 2). Any later shared/ addition must be measured against that margin.
    - **Two export counts, not one.** The agent's exporter fails per batch, and the collector drops individual spans, possibly from several runs per batch. Mixing the two units in one field would make the sum meaningless, so `exporter_errors` counts the agent's failed batches and `spans_dropped` counts the collector's dropped spans by `run_id`. Both are counts only, so they fit the public digest (S-DEVOPS-059) and carry no exporter message text, which could hold span content.
    - **Traced-run count.** A human flip of `AGENT_TRACING` writes no outcome-store event. The traced-run count per agent shows when tracing starts or stops, so a flip the human didn't make is visible the next day.
    - **Rollout of the counts.** The run-record emitter sets both, and it is staff-core code other than the harvest check, so they ship with the next normal staff-core release (S-GEN-022), which re-runs every plugin's evals. Evals are paused (`docs/decisions.md`, 2026-12-05), so until that release the digest shows no traced-run or export counts. Until then, export failures show only in the store itself and, in case 2, in the collector's own counters, and a flip shows only in the store. Export failures never block runs, so nothing waits on the release.
    - **Deletion without a job credential.** The store's own retention setting enforces the 90 days (S-DATA-007), and the human deletes a run's spans with their own account (S-DATA-008). A deletion job would need a store credential with delete rights and an identity of its own, and none exists (S-GEN-026).

## Open dependencies

OD-GEN-1 to -12 are **fully closed**. Each entry lists the closing S-IDs per role.

- **OD-GEN-1 (all roles):** the triggers for each working agent (S-GEN-005). **Closed:** BA by S-BA-034, ARCH by S-ARCH-034, DEV by S-DEV-006, QA by S-QA-013, DEVOPS by S-DEVOPS-006.
- **OD-GEN-2 (all roles):** the path scope per plugin and per agent in the product repo, and the product-contract paths for role artifacts (S-GEN-017, S-GEN-020 G2, S-GEN-025). **Closed** (paths and agent scope):
  - BA by S-BA-011 and S-BA-035;
  - ARCH by S-ARCH-013 and S-ARCH-035;
  - DEV by S-DEV-004 and S-DEV-005;
  - QA by S-QA-005 and S-QA-014;
  - DEVOPS by S-DEVOPS-004 and -005, plus -003 (S-SEC-006 for pipeline paths).
- **OD-GEN-3 (all roles):** an eval row and seeding mode per agent (S-GEN-040, S-GEN-044). Carried values keep their starting values and citations, and label-based agents follow S-GEN-068. **Closed:**
  - **BA:** S-BA-040 and S-BA-041, which cover the Analyst, knowledge drafting and `analyst-interview`. Batch gating is in S-BA-044.
  - **ARCH:** S-ARCH-049, which covers the Architect and `arch-upkeep`.
  - **DEV:** S-DEV-036, which covers the Developer and `dev-upkeep`.
  - **QA:** S-QA-049 and S-QA-050, which carry the legacy rows and add `mutant-drafter`.
  - **DEVOPS:** S-DEVOPS-053.
- **OD-GEN-4 (all roles):** per-run caps per agent (S-GEN-056). **Closed:** BA by S-BA-038, ARCH by S-ARCH-039, DEV by S-DEV-033, QA by S-QA-045 (the legacy caps plus `mutant-drafter`), DEVOPS by S-DEVOPS-050.
- **OD-GEN-5 (roles whose agents open PRs):** stage-2 quality metrics, role demotion triggers, and the stage-3 change class with its critical-miss definition (S-GEN-052, S-GEN-053). **Closed:** BA by S-BA-043 and S-BA-044, ARCH by S-ARCH-050, DEV by S-DEV-037, QA by S-QA-051 (the legacy heal lane and triggers), DEVOPS by S-DEVOPS-054.
- **OD-GEN-6 (all roles):** read-stage schemas (see OD-SEC-1 in shared/security). **Closed:** BA by S-BA-037, ARCH by S-ARCH-037, DEV by S-DEV-021, QA by S-QA-026, -032, -035, -038, -039 and -044, DEVOPS by S-DEVOPS-013.
- **OD-GEN-7 (all roles):** role metrics with formulas (S-GEN-032). **Closed:** BA by S-BA-047 and S-BA-054, ARCH by S-ARCH-051 and S-ARCH-052, DEV by S-DEV-038 and S-DEV-039, QA by S-QA-052 and S-QA-053, DEVOPS by S-DEVOPS-055 and -056.
- **OD-GEN-8 (BA, ARCH, DEV, DEVOPS, QA):** checklist content for each role's artifact types in staff-review (S-GEN-015). **Closed:**
  - **BA:** the requirements checklist, S-BA-029 to S-BA-033.
  - **ARCH:** the architecture checklist, S-ARCH-031 to S-ARCH-033.
  - **DEV:** the code checklist, S-DEV-031 and S-DEV-032.
  - **QA:** the tests checklist, S-QA-043 and -044. The consumed test-conditions schema (test conditions v1, S-BA-048) is confirmed by S-QA-010.
  - **DEVOPS:** the pipeline checklist, S-DEVOPS-047 and -048.
- **OD-GEN-9 (all roles; QA first):** the diff checks that enforce G3 for each artifact type. **Closed:**
  - BA by S-BA-046 and S-BA-051;
  - ARCH by S-ARCH-044, S-ARCH-045 and S-ARCH-053;
  - DEV by S-DEV-018, S-DEV-027 to S-DEV-030, S-DEV-043 and S-DEV-045;
  - QA by S-QA-040 to S-QA-042, including the assertion-diff check and the cited-value lint;
  - DEVOPS by S-DEVOPS-042 to -046 and -049.
- **OD-GEN-10 (DEV, QA):** how unit-test writing is split between developer agents and QA test generation (agents write unit tests, per `docs/decisions.md`). **Closed:** DEV by S-DEV-014 and S-DEV-015, QA by S-QA-012.
- **OD-GEN-11 (all roles):** code lists for the experience harvest (S-GEN-074), versioned in each plugin's `schemas/`. They cover the reviewer checklist item IDs, classifications and severities; the reason codes of every required check the role owns; the harness reason codes with which the role plugin's output validation refuses its agents' output (S-GEN-029 `refusal_codes`); defect-item and design-request kinds and needs; and question kinds with labelled options. Staff-core's list covers the common harness checks (S-SEC-003). Staff-core also keeps the review-reason list, with the harvest check (S-GEN-074). A role may point to codes its schemas already enumerate. **Closed:** BA by S-BA-058; ARCH by S-ARCH-055, with S-ARCH-031 and -033; DEV by S-DEV-046; QA by S-QA-055, with S-QA-046; DEVOPS by S-DEVOPS-063. The common question block and answer rule are S-BA-014's (`docs/decisions.md`, 2026-12-05).
- **OD-GEN-12 (DevOps):** running the experience harvest check nightly in the product repo's CI. It needs read-only reader access (S-DEVOPS-021), the code host's review events and check-run results for agent PRs, and recorder ingestion of its job outputs (S-GEN-026). **Closed** by S-DEVOPS-059 to -062 (ledger repo, `record` level, harvest job, move), S-DEVOPS-020 (check registry and run stamps) and S-DEVOPS-021 (reader and identity list).

## Open questions

- [ ] What is the monthly budget cap across all agents? S-GEN-070 gives the worst-case eval formulas to size it.
- [ ] Which role rolls out first, and in which area (S-GEN-073)?
- [ ] At what point, if any, does a separate agent service beat CI jobs?
