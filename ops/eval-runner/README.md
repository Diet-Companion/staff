# Eval runner on the operator's machine

The org's 2,000 free Actions minutes a month are used only by the private repo staff-evals-private: the product
and staff repos are public, and their minutes are free. This runs that repo's eval jobs on the operator's machine
instead, in Linux containers, so evals use no hosted minutes. The jobs, their record and their artifacts are the
same as on GitHub's runners: only the machine changes.

## What runs here

The jobs of `eval-architect.yml`, `seed-architect.yml`, `eval-analyst.yml`, `seed-analyst.yml` and `judge.yml`, when
the repo variable `EVAL_RUNNER` is set to `eval-local`. Their `runs-on` is `${{ vars.EVAL_RUNNER || 'ubuntu-24.04' }}`,
so with the variable unset they run on GitHub's runners as before.

The Developer's `eval.yml` and `seed.yml` stay on GitHub's runners. Their score and check jobs use service
containers (PostgreSQL), which a runner inside Docker could start only with the host's Docker socket. That would
give the product code those jobs run full control of the host, so service containers don't run here.

**PostgreSQL inside the job instead.** The image carries the PostgreSQL 16 binaries at the path the hosted
ubuntu-24.04 image has them (`/usr/lib/postgresql/16/bin`). A job that needs a database starts its own, in the same
way on both kinds of runner:

```bash
B=/usr/lib/postgresql/16/bin; d="$RUNNER_TEMP/pg"
"$B/initdb" -D "$d/data" -A trust -U "$(id -un)" > /dev/null
"$B/pg_ctl" -D "$d/data" -o "-c listen_addresses=127.0.0.1 -c unix_socket_directories=$d" -l "$d/log" -w start
echo "DATABASE_URL=postgresql://$(id -un)@127.0.0.1:5432/postgres" >> "$GITHUB_ENV"
```

It listens on 127.0.0.1 only, inside the one job's container, and is gone when the container exits. The QA eval
uses it. The Developer's eval could move here the same way, by replacing its service containers with this step.

## Safety

- **One job per container.** Each runner is ephemeral: it registers, takes one job and exits, and the next job
  gets a fresh container. Nothing a job leaves behind reaches the next one.
- **No host access.** No socket of the machine's own Docker and no host folders are mounted. Each container is capped at 4 CPUs, 8 GB
  and 4,096 processes.
- **Private repo only.** The runners are registered to staff-evals-private alone. Only operators can start its
  workflows (each gate checks `governance/operators.yml`). GitHub's warning about self-hosted runners is for
  public repos, where anyone can open a pull request.
- **Secrets.** A job receives the same secrets it gets on GitHub's runners. The registration token is minted
  by `loop.sh` with your `gh` login, used once at registration and dropped. It is never written to disk.
- **Blinding (S-GEN-038).** Task files exist only inside a container while its job runs. Don't open the
  containers' logs or files: the same rule as for the hosted jobs' artifacts.

## Runners with a Docker engine

The Developer's agent job starts its build and test commands in containers (S-DEV-052, S-DEVOPS-069), so it needs a
Docker engine. `start.sh 3 docker` starts runners for it, with the label `eval-local-docker`.

- **An engine per job.** `engine.sh` starts a fresh one before the runner registers, and deletes it with its images,
  containers and volumes after the job. The job reaches it through a socket, and it listens on no network address.
  The job can't see or use the machine's own Docker.
- **The engine is privileged.** Docker in Docker needs that. Code that controlled this engine could break out into
  Docker Desktop's virtual machine, and from there reach the machine's Docker and the folders shared with it.
- **So only the agent job may use this label.** In that job the model has no shell, and its commands run in containers
  without privileges, network or the socket. Never give the label to a job that runs product or agent-written code
  straight on the runner, as the scoring jobs do: those stay on `eval-local`, which has no engine.

## Use

Needs Docker Desktop running and `gh` logged in as an admin of staff-evals-private.

```bash
bash ops/eval-runner/start.sh        # three runners, matching the agent job's max-parallel 3
gh variable set EVAL_RUNNER --body eval-local -R Diet-Companion/staff-evals-private
# ... dispatch evals as usual ...
bash ops/eval-runner/stop.sh         # stops both kinds
gh variable delete EVAL_RUNNER -R Diet-Companion/staff-evals-private   # back to GitHub's runners
```

- **Leave the variable unset while the runners are down.** With it set and no runner up, jobs wait for a runner,
  for up to a day.
- **The machine must stay awake during an eval.** A sleeping machine stalls its jobs. A cancelled or failed cell
  is an infrastructure failure, so a golden run's `complete_run` runs it again.
- **Loop logs** are in `~/.eval-runner/loop-N.log`: container start and exit times, plus the runner's own status lines (registration, "Listening for Jobs", job names and results). No step output or task content: that stays in each job's log on GitHub.

## Upkeep

The runner version is pinned (`--disableupdate`). GitHub stops sending jobs to a runner more than 30 days behind
the latest release, so move the image to the latest `ghcr.io/actions/actions-runner` release and its digest
about once a month. When `start.sh` runs, it rebuilds the image.
