#!/bin/bash
# Registers one ephemeral runner, takes one job, and exits; start.sh then starts a fresh container.
# REG_TOKEN is a one-hour registration token that start.sh mints; it is dropped once the runner is registered.
set -euo pipefail
: "${REPO_URL:?}" "${RUNNER_NAME:?}" "${RUNNER_LABEL:?}" "${REG_TOKEN:?}"
cd /home/runner
./config.sh --url "$REPO_URL" --token "$REG_TOKEN" --name "$RUNNER_NAME" --labels "$RUNNER_LABEL" \
  --no-default-labels --ephemeral --replace --unattended --disableupdate
unset REG_TOKEN
exec ./run.sh
