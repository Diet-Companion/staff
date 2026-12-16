#!/bin/bash
# Starts COUNT ephemeral runners (default 3) for staff-evals-private in Docker, each in a background loop:
# mint a registration token with your gh login, run one container for one job, repeat. stop.sh ends them.
# `start.sh COUNT docker` starts runners labelled eval-local-docker instead, each with a Docker engine of its own per job.
# Needs: Docker running, and gh logged in as a repo admin (`gh auth status`).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
count=${1:-3}
kind=${2:-}
case "$kind" in ""|docker) ;; *) echo "the second argument is \"docker\" or nothing" >&2; exit 1 ;; esac
slot="loop${kind:+-$kind}"
label="eval-local${kind:+-$kind}"
case "$count" in [1-6]) ;; *) echo "count is 1 to 6" >&2; exit 1 ;; esac
state="$HOME/.eval-runner"
mkdir -p "$state"
rm -f "$state/stop"

docker info > /dev/null 2>&1 || { echo "Docker is not running: start Docker Desktop first." >&2; exit 1; }
gh auth status > /dev/null 2>&1 || { echo "gh is not logged in." >&2; exit 1; }
docker build --quiet -t diet-companion/eval-runner:local "$here" > /dev/null

i=1
while [ "$i" -le "$count" ]; do
  if [ -f "$state/$slot-$i.pid" ] && kill -0 "$(cat "$state/$slot-$i.pid")" 2> /dev/null; then
    echo "runner $label-$i is already running"
  else
    nohup bash "$here/loop.sh" "$i" "$kind" > "$state/$slot-$i.log" 2>&1 &
    echo $! > "$state/$slot-$i.pid"
    echo "runner $label-$i started (log: $state/$slot-$i.log)"
  fi
  i=$((i + 1))
done
variable=EVAL_RUNNER
[ -z "$kind" ] || variable=EVAL_DOCKER_RUNNER
echo "Point the eval workflows at it: gh variable set $variable --body $label -R Diet-Companion/staff-evals-private"
