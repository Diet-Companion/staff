#!/bin/bash
# Stops the runner loops and containers, and removes their registrations from staff-evals-private.
# A job still running on one is cancelled; run evals again with complete_run to finish its cells.
set -uo pipefail
repo=Diet-Companion/staff-evals-private
state="$HOME/.eval-runner"
mkdir -p "$state"
touch "$state/stop"
for f in "$state"/loop-*.pid; do
  [ -f "$f" ] || continue
  kill "$(cat "$f")" 2> /dev/null
  rm -f "$f"
done
for c in $(docker ps -aq --filter name=eval-local- 2> /dev/null); do docker rm -f -v "$c" > /dev/null; done
for v in $(docker volume ls -q --filter name=eval-local-docker- 2> /dev/null); do docker volume rm "$v" > /dev/null; done
for id in $(gh api "repos/$repo/actions/runners" -q '.runners[] | select(.name | startswith("eval-local-")) | .id'); do
  gh api -X DELETE "repos/$repo/actions/runners/$id" > /dev/null && echo "removed runner $id"
done
echo "Stopped. To send evals back to GitHub's runners: gh variable delete EVAL_RUNNER -R $repo (and EVAL_DOCKER_RUNNER, if set)"
