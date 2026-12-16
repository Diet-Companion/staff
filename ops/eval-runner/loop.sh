#!/bin/bash
# One runner slot: a fresh container per job until stop.sh leaves the stop file. Started by start.sh.
set -uo pipefail
n=$1
kind=${2:-}              # "docker": the job also gets a Docker engine of its own
label="eval-local${kind:+-$kind}"
here=$(cd "$(dirname "$0")" && pwd)
repo=Diet-Companion/staff-evals-private
state="$HOME/.eval-runner"
while [ ! -f "$state/stop" ]; do
  token=$(gh api -X POST "repos/$repo/actions/runners/registration-token" -q .token 2> /dev/null)
  if [ -z "$token" ]; then
    echo "$(date -u +%FT%TZ) no registration token (gh login or network); retrying in 60 s"
    sleep 60
    continue
  fi
  engine=()
  if [ "$kind" = docker ]; then
    if ! bash "$here/engine.sh" up "$n"; then
      echo "$(date -u +%FT%TZ) the Docker engine didn't start; retrying in 60 s"
      sleep 60
      continue
    fi
    engine=(-v "$label-$n:/run/engine:ro" -e DOCKER_HOST=unix:///run/engine/docker.sock)
  fi
  echo "$(date -u +%FT%TZ) container up"
  # No socket of the machine's own Docker and no folder of the machine, whatever the kind.
  REG_TOKEN="$token" docker run --rm --name "$label-$n" ${engine[@]+"${engine[@]}"} \
    --cpus 4 --memory 8g --pids-limit 4096 \
    -e REG_TOKEN -e REPO_URL="https://github.com/$repo" -e RUNNER_NAME="$label-$n" -e RUNNER_LABEL="$label" \
    diet-companion/eval-runner:local
  echo "$(date -u +%FT%TZ) container exited ($?)"
  [ -z "$kind" ] || bash "$here/engine.sh" down "$n"
  unset token
  sleep 5
done
echo "$(date -u +%FT%TZ) stopped"
