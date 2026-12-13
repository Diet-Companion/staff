#!/bin/bash
# One runner slot: a fresh container per job until stop.sh leaves the stop file. Started by start.sh.
set -uo pipefail
n=$1
repo=Diet-Companion/staff-evals-private
state="$HOME/.eval-runner"
while [ ! -f "$state/stop" ]; do
  token=$(gh api -X POST "repos/$repo/actions/runners/registration-token" -q .token 2> /dev/null)
  if [ -z "$token" ]; then
    echo "$(date -u +%FT%TZ) no registration token (gh login or network); retrying in 60 s"
    sleep 60
    continue
  fi
  echo "$(date -u +%FT%TZ) container up"
  # No Docker socket, no host mounts: a job cannot reach the host or other containers.
  REG_TOKEN="$token" docker run --rm --name "eval-local-$n" \
    --cpus 4 --memory 8g --pids-limit 4096 \
    -e REG_TOKEN -e REPO_URL="https://github.com/$repo" -e RUNNER_NAME="eval-local-$n" -e RUNNER_LABEL=eval-local \
    diet-companion/eval-runner:local
  echo "$(date -u +%FT%TZ) container exited ($?)"
  unset token
  sleep 5
done
echo "$(date -u +%FT%TZ) stopped"
