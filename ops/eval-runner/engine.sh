#!/bin/bash
# A Docker engine of its own for one runner slot (S-DEVOPS-069): `engine.sh up N` starts a fresh one, `engine.sh down N`
# deletes it with everything it held. loop.sh calls both, once per job. The job reaches it only through the socket in the
# volume eval-local-docker-N; it listens on no network address. It is privileged, which Docker in Docker needs: see README.
set -uo pipefail
n=$2
volume="eval-local-docker-$n"
box="$volume-engine"
image=docker:29.1.3-dind@sha256:173f284a4299164772a90f52b373e73e087583c0963f1334c9995f190ef6f3f5
socket=unix:///run/engine/docker.sock

down() {
  docker rm --force --volumes "$box" > /dev/null 2>&1
  docker volume rm --force "$volume" > /dev/null 2>&1
}

case "$1" in
  down) down ;;
  up)
    down
    # One command container (3 CPUs, 8 GB) plus the engine itself. 123 is the docker group of the runner image.
    docker volume create "$volume" > /dev/null && docker run --detach --rm --privileged --name "$box" \
      --cpus 4 --memory 10g --pids-limit 4096 -e DOCKER_TLS_CERTDIR= -v "$volume:/run/engine" \
      "$image" dockerd --host "$socket" --group 123 > /dev/null || { down; exit 1; }
    i=0
    while [ "$i" -lt 60 ]; do
      docker exec "$box" docker --host "$socket" info > /dev/null 2>&1 && exit 0
      sleep 1
      i=$((i + 1))
    done
    down
    exit 1 ;;
  *) echo "usage: engine.sh up|down N" >&2; exit 2 ;;
esac
