# staff

Product-agnostic agent staff for one human operator, packaged as [Claude Code](https://code.claude.com/docs) plugins. A product repo installs the plugins from this repo, which is a Claude Code plugin marketplace. The agents run as Claude Code in headless mode in the product repo's GitHub Actions.

This repo holds no product facts. Requirements, rules, code and architecture live in the product repo, at the paths in [`governance/product-contract.md`](governance/product-contract.md) (S-GEN-002, S-GEN-011).

The strategy behind it is in [`docs/strategy/`](docs/strategy/). That folder is a copy; the source of truth is designed elsewhere.

## Current stage

Five agents run on the product [Diet-Companion/diet-companion](https://github.com/Diet-Companion/diet-companion). Each run is a GitHub Actions workflow started by a label or a comment.

| Agent | Plugin | Stage |
|---|---|---|
| Analyst (requirements from intake tickets) | staff-product | 1, advisory |
| Architect (ADRs, interfaces, components) | staff-engineering | 1, advisory |
| Developer (code and unit tests, one PR per ticket) | staff-engineering | **2, proposing** |
| Test engineer, `test-gen-api` | staff-qa | 1, advisory |
| Reviewer (one agent, a checklist per artifact: requirements, architecture, code, pipeline, tests) | staff-review | advisory at every stage |

- **Advisory** agents post drafts as comments; the human commits what they accept.
- **Proposing** agents open PRs that a human reviews and merges. Nothing merges on its own.
- Every output is schema-validated by the harness before anything is posted.
- PRs pass scripted checks (contract, code diff, citation scan, ready gate) as required statuses.

Promotion between stages is gated on evals: see [EVALS.md](EVALS.md) for the method and results.

## Observability

Every agent run leaves two kinds of trace, joined by its run ID:
- **A run record** (S-GEN-029): agent, model, plugin versions, status, refusal codes, tokens, cost and duration. It holds IDs and fixed codes only, never model text, and goes to a private ledger repo. The experience report rolls these up per agent.
- **An OpenTelemetry trace** of the run, from Claude Code's tracing (beta), exported to [Langfuse](https://langfuse.com): a span per model call (model, tokens, cost, latency) and per tool call (tool, input, output, duration), with the prompts and answers. Live runs on the product only, behind the `AGENT_TRACING` switch; eval, seeding and judge runs are never exported, so hidden tasks don't leave the eval stores. Full content is a logged operator decision: the product repo and its tickets are public and the agents see synthetic data only. [`governance/guardrails.md`](governance/guardrails.md) lists the guardrails and how each is enforced.

## Layout

```
staff/
  .claude-plugin/marketplace.json      # plugin marketplace: staff-core, staff-product, staff-review
  plugins/
    staff-core/
      .claude-plugin/plugin.json
      skills/strategy-shared/SKILL.md  # shared rules and guardrails G1-G12, loaded by every agent
    staff-product/                     # business analyst
      .claude-plugin/plugin.json
      agents/analyst.md                # Analyst read stage (stage 1)
      agents/analyst-interview.md      # tool-less live kickoff interviewer, human-launched (S-BA-055)
      skills/requirements/SKILL.md     # requirement, AC and rule model, IDs, paths
      skills/elicitation/SKILL.md      # question batches, stage-1 output
      skills/analyst-interview/SKILL.md  # interviewer rules, INT-n format (S-BA-055 to S-BA-057)
      templates/INT-n.md               # interview transcript template (S-BA-056)
      schemas/analyst-output.schema.json
    staff-review/                      # shared reviewer, advisory (S-GEN-013, S-GEN-014)
      .claude-plugin/plugin.json
      agents/reviewer.md               # reviewer read stage; one artifact type per run
      skills/review-<type>/SKILL.md    # one checklist per type; only requirements is wired
      schemas/review-output.schema.json
  harness/                             # read/write-stage harness for headless runs (Python 3.12)
    build_input.py                     # issue + operator comments -> untrusted input file (analyst, architect, developer)
    dev_bundle.py                      # Developer fetch step: readiness (S-DEV-007) and the area's code-map entry
    build_review_input.py              # PR + changed files + comments -> reviewer input file
    prepare_agent.py                   # agent + preloaded skills -> system prompt; CLI schema
    validate_output.py                 # envelope, cost, schema and harness checks (analyst, reviewer, architect, developer)
    redact_check.py                    # fail-closed secret and email scan (S-SEC-004)
    render_comment.py                  # deterministic Markdown comments (Analyst)
    render_review.py                   # one review comment, labels, machine-readable block
    render_architect.py                # Architect: main comment, one comment per draft, defect items
    render_developer.py                # Developer: one comment per draft change, with the sandbox result
    work_sandbox.py                    # Developer work sandbox: apply the proposed files, then build and test (S-DEV-042)
    code_map.py                        # .staff/code.yml loader and path scope (S-DEV-004, -005)
    dev_diff_check.py                  # Developer code diff check: flags, blocks, operator sign-offs (S-DEV-018, -028), no model
    dev_contract_check.py              # Developer PR contract check: block, ticket, size, declared and cited ACs (S-DEV-010), no model
    ready_gate.py                      # ready-gate (S-BA-017) and lifecycle (S-BA-009) check, no model
    run_record.py                      # run record (S-GEN-029); `seal` hands it to the record job
    handoff.py                         # encrypted record hand-off: seal, open, keygen (S-DEVOPS-060)
    keys/handoff-public.txt            # hand-off public key (placeholder until the human runs keygen)
    record.py                          # record level: open a hand-off, check, route, append (S-DEVOPS-060)
    experience_harvest.py              # nightly experience harvest: window, sources, codes, counts (S-GEN-074, S-DEVOPS-061)
    review-reasons.json                # the review-reason list operators use on changes-requested reviews (S-GEN-074), human-only
    append_run_log.py                  # outcome store in the ledger repo: append and export entries (S-DEVOPS-059)
    log_review.py                      # /review comments -> verdict and review-minutes entries (S-GEN-032, S-GEN-071)
    report.py                          # daily and weekly summary: runs, cost, review minutes, verdicts
    schemas/run-log-entry.schema.json  # outcome-store entry schema
    contract.py                        # operators.yml, identities.yml, areas.yml, product.yml readers
    check_transcript.py                # INT-n transcript lint, run by the human before commit
    tests/                             # unittest; run by .github/workflows/harness-tests.yml
  governance/
    guardrails.md                      # G1-G12 and how each is enforced
    product-contract.md                # what a product repo must contain
    operators.yml                      # the human's accounts (login and account ID), for actor checks
    identities.yml                     # S-GEN-026 identity -> bot account IDs, for author checks (S-DEVOPS-021)
  templates/record-job.yml             # record-level job each producing workflow pastes (S-DEVOPS-060)
  docs/interview-kickoff.md            # operator how-to: run a kickoff interview, commit INT-n
  docs/measurement.md                  # what is recorded, the outcome store, /review, the report, workflow snippets
  docs/strategy/                       # copy of the approved strategy and decisions log
  CODEOWNERS                           # the human owns every path
```

The full target layout (more plugins, `evals/`, `metrics/`, `ops/`, `experiments/`) is in S-GEN-013. It is added as the matching parts are built.

## Installing in a product repo

1. Add the contract files the lean slice needs: `.staff/product.yml`, `.staff/areas.yml`, `requirements/` and `knowledge/` (see [`governance/product-contract.md`](governance/product-contract.md)).

2. Register this marketplace and enable the plugins in the product repo's `.claude/settings.json`. Pin a release tag, never a branch (S-GEN-016):

   ```json
   {
     "extraKnownMarketplaces": {
       "staff": {
         "source": { "source": "github", "repo": "Diet-Companion/staff", "ref": "v0.1.0" }
       }
     },
     "enabledPlugins": {
       "staff-core@staff": true,
       "staff-product@staff": true
     }
   }
   ```

3. In CI, install before running. Pinning the marketplace to the tag pins both plugins:

   ```sh
   claude plugin marketplace add Diet-Companion/staff@v0.1.0 --scope project
   claude plugin install staff-core@staff --scope project
   claude plugin install staff-product@staff --scope project
   ```

   Interactively, the same steps are `/plugin marketplace add Diet-Companion/staff@v0.1.0` and `/plugin install staff-product@staff`.

4. Run the Analyst through the harness in [`harness/`](harness/), from a human-authored product workflow (for example `diet-companion`'s `.github/workflows/staff-analyst.yml`). The harness builds the input file, the system prompt and the CLI schema, then validates, redaction-checks, renders and records:

   ```sh
   python harness/prepare_agent.py --agent plugins/staff-product/agents/analyst.md \
     --plugins-root plugins --schema plugins/staff-product/schemas/analyst-output.schema.json \
     --out-prompt system-prompt.md --out-schema cli-schema.json
   claude -p --restricted --tools Read,Glob,Grep --allowedTools Read,Glob,Grep \
     --append-system-prompt-file system-prompt.md --json-schema "$(cat cli-schema.json)" \
     --add-dir <input dir> --max-turns 15 --max-budget-usd 3 --output-format json \
     "Work the intake in the JSON file <input dir>/input.json. ..."
   ```

   `claude --agent staff-product:analyst` is not used headlessly. In Claude Code 2.1.329 a main-session agent gets no `skills:` preload, and its `tools:` list also removes the tool that `--json-schema` needs. See `harness/prepare_agent.py`. Feed the validated JSON, never the raw ticket, to a separate comment-only step (S-SEC-002).

5. Run the shared reviewer the same way, for a PR that touches `requirements/**` (for example `diet-companion`'s `.github/workflows/staff-review.yml`). Check the PR head out into its own directory, build the input from the PR, and preload the checklist for the type:

   ```sh
   python harness/build_review_input.py --repo <owner/name> --pr <n> --head-sha <sha> \
     --head-dir <head dir> --artifact-type requirements --operators governance/operators.yml \
     --areas <product>/.staff/areas.yml --bot-login <reviewer app>[bot] --run-id <id> \
     --trigger comment --out <input dir>/input.json
   python harness/prepare_agent.py --agent plugins/staff-review/agents/reviewer.md \
     --skill staff-review:review-requirements --contract reviewer --artifact-type requirements \
     --plugins-root plugins --schema plugins/staff-review/schemas/review-output.schema.json \
     --out-prompt system-prompt.md --out-schema cli-schema.json
   ```

   Then run `claude -p` from the base checkout with `--add-dir` for the input and head directories, validate with `validate_output.py --agent reviewer --input <input dir>/input.json`, and post `render_review.py`'s one comment and labels from a separate step that holds the reviewer App's token.

6. Record runs and reviews in the outcome store and read the report: see [`docs/measurement.md`](docs/measurement.md).

## Changing this repo

The human is the code owner of every path (S-GEN-025) and the only one who merges (G1). Strategy changes are made at the source and copied into `docs/strategy/`. Skill, agent, schema and governance changes come through reviewed PRs.
