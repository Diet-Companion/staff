# staff

**An AI agent team that builds and maintains a real product, run by one person.** Analyst, architect, developer, test engineer and reviewer agents are packaged as [Claude Code](https://code.claude.com/docs) plugins and run headless in GitHub Actions on the product repo, [Diet-Companion/diet-companion](https://github.com/Diet-Companion/diet-companion). The human decides and merges; the agents draft everything else.

Three ideas hold it together:
- **Nothing an agent writes is trusted until a script has checked it.** Every output is validated against a schema and a set of rules before anything is posted, and every pull request passes scripted checks before a human sees it.
- **Autonomy is earned with evidence.** An agent starts by only commenting. It may open pull requests only after passing a private eval set twice in a row and collecting enough confirmed human verdicts on live work.
- **The tests stay hidden from the tuner.** Eval tasks live in a private repo, scored by script, and only aggregates are published, so prompt tuning can't drift toward the tests.

## Results

| Agent | Stage | Evidence |
|---|---|---|
| **Developer** | **Opens pull requests** that a human reviews and merges | On a 20-task eval set with hidden acceptance tests: 100% of acceptance criteria built, 100% of seeded bugs fixed, 75% of planted spec defects reported instead of coded around, 0% false escalations, about $0.40 and 2 minutes per task. Passed its promotion set twice in a row. **40 pull requests merged** into the product so far. |
| **Architect** | Comments only | On a 20-task eval set: all 7 thresholds met, with 94% conflict recall, 100% defect recall and precision, and no invented facts, at about $1.03 per task. Passed its promotion set twice; promotion waits for 20 human verdicts on live work. |
| **Code-quality judge** (LLM) | Gates nothing | **Failed calibration:** 55% agreement with blind human labels against an 80% bar. It stays out of every gate until it passes. |
| Analyst, test engineer, reviewer | Comment only | Every output is reviewed by a human. Their eval sets aren't built yet. |

The method, the thresholds and the full tables are in **[EVALS.md](EVALS.md)**.

A recent example from the product: the weekly shopping feature went from one architecture design (three decision records and an OpenAPI interface) through 14 Developer pull requests and one test-only follow-up to production. Every pull request came from an agent, and every merge from the human.

## How a change flows

1. The human labels a ticket, for example `dev:implement`. A GitHub Actions workflow starts the agent.
2. **Read stage:** the agent runs with read-only tools and no write token, and returns JSON only. Ticket and comment text reach it as untrusted data, never inside the prompt or a script.
3. **Checks:** the harness validates the JSON against the agent's schema and rules and scans it for secrets. A refused output posts nothing.
4. **Work sandbox (Developer):** the proposed files are applied to a copy of `main` and built and tested there, with no secrets and no write token.
5. **Write stage:** a separate job with a narrowly scoped GitHub App token posts comments or opens the pull request. It never sees raw ticket text or the model's raw output.
6. **Pull-request checks:** a contract check (size cap, declared and cited acceptance criteria), a code diff check that needs the human's sign-off on risky changes such as edited tests or removed access checks, a citation scan and a requirements ready gate, plus the product's unit and integration tests.
7. **The human** reviews, merges and approves the deploy. A review asking for changes, or a failed test job, sends the pull request back to the agent for another round.

## Current stage

| Agent | Plugin | Stage |
|---|---|---|
| Analyst (requirements from intake tickets) | staff-product | 1, comments only |
| Architect (decision records, interfaces, components) | staff-engineering | 1, comments only |
| Developer (code and unit tests, one pull request per ticket) | staff-engineering | **2, opens pull requests** |
| Test engineer (API tests) | staff-qa | 1, comments only |
| Reviewer (one agent, a checklist per artifact: requirements, architecture, code, pipeline, tests) | staff-review | comments only, at every stage |

This repo holds no product facts. Requirements, rules, code and architecture live in the product repo, at the paths in [`governance/product-contract.md`](governance/product-contract.md).

## Observability

Every agent run leaves two traces, joined by its run ID:
- **A run record:** agent, model, plugin versions, status, refusal codes, tokens, cost and duration. It holds IDs and fixed codes only, never model text, and goes to a private ledger repo. A daily and weekly report rolls these up per agent.
- **An OpenTelemetry trace** from Claude Code's tracing (beta), exported to [Langfuse](https://langfuse.com): a span per model call (model, tokens, cost, latency) and per tool call. Only live product runs are traced. Eval, seeding and judge runs never are, so hidden tasks don't leave the eval stores. The product repo is public and the agents see synthetic data only, so full content is traced.

[`governance/guardrails.md`](governance/guardrails.md) lists the guardrails and how each is enforced.

## Layout

```
staff/
  .claude-plugin/marketplace.json   # this repo is a Claude Code plugin marketplace
  plugins/
    staff-core/          # shared rules and guardrails, loaded by every agent
    staff-product/       # Analyst, and the live kickoff interviewer
    staff-engineering/   # Architect, Developer, DevOps and upkeep agents
    staff-qa/            # Test engineer (API tests)
    staff-review/        # Reviewer, one checklist per artifact type
    staff-meta/          # eval task seeders and the code-quality judge
    # each plugin: agents/*.md, skills/*/SKILL.md, schemas/*.json
  harness/               # Python 3.12: builds agent input, validates output, renders comments,
                         # runs the work sandbox, the pull-request checks, run records and the eval scorer
  evals/                 # eval task format and runner; the tasks themselves are private
  governance/            # guardrails, the product contract, operator and bot identities
  docs/                  # how-tos, measurement, and a copy of the strategy in docs/strategy/
  templates/             # workflow snippets products paste in
  CODEOWNERS             # the human owns every path
```

The design decisions behind each rule are numbered in [`docs/strategy/`](docs/strategy/), for example `S-DEV-010` for the pull-request size cap. Code comments cite them. That folder is a copy; the strategy is designed in a separate repo.

## Installing in a product repo

1. Add the minimum contract files: `.staff/product.yml`, `.staff/areas.yml`, `requirements/` and `knowledge/` (see [`governance/product-contract.md`](governance/product-contract.md)).

2. Register this marketplace and enable the plugins in the product repo's `.claude/settings.json`. Pin a release tag, never a branch:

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

4. Run the Analyst through the harness in [`harness/`](harness/), from a product workflow that the human writes (for example `diet-companion`'s `.github/workflows/staff-analyst.yml`). The harness builds the input file, the system prompt and the CLI schema, then validates, redaction-checks, renders and records:

   ```sh
   python harness/prepare_agent.py --agent plugins/staff-product/agents/analyst.md \
     --plugins-root plugins --schema plugins/staff-product/schemas/analyst-output.schema.json \
     --out-prompt system-prompt.md --out-schema cli-schema.json
   claude -p --restricted --tools Read,Glob,Grep --allowedTools Read,Glob,Grep \
     --append-system-prompt-file system-prompt.md --json-schema "$(cat cli-schema.json)" \
     --add-dir <input dir> --max-turns 15 --max-budget-usd 3 --output-format json \
     "Work the intake in the JSON file <input dir>/input.json. ..."
   ```

   `claude --agent staff-product:analyst` is not used headlessly. In Claude Code 2.1.329 a main-session agent gets no `skills:` preload, and its `tools:` list also removes the tool that `--json-schema` needs. See `harness/prepare_agent.py`. Feed the validated JSON, never the raw ticket, to a separate comment-only step.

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

The human owns every path and is the only one who merges. Strategy changes are made at the source and copied into `docs/strategy/`. Skill, agent, schema and governance changes come through reviewed pull requests.

## About

Built and run by **Heorhii Kurtanidze** ([LinkedIn](https://www.linkedin.com/in/georgekurtanidze/)): the delivery strategy, the agent team and its evaluation method, and every product decision and merge.
