# A self-hosted GitHub Actions runner for staff-evals-private, run on the operator's machine so evals use no
# hosted minutes. The official runner image is Ubuntu 24.04 (ImageOS=ubuntu24), as the hosted ubuntu-24.04 the
# eval workflows were written for. Pinned by digest (S-SEC-009): actions-runner 2.339.0.
FROM ghcr.io/actions/actions-runner:2.339.0@sha256:10b27a808cadac719f97ba54e0aad3f97de2809fae33a9d7c0e7173147952359

# What the eval workflows use from the hosted image beyond the runner image's own curl, git, jq and unzip:
# gh (artifact downloads, dispatching the next seeding round), python3 with PyYAML for the gate steps that run
# before setup-python, and xz/zstd for the tool downloads of setup-node and setup-python.
# PostgreSQL 16 binaries, at the same path as the hosted ubuntu-24.04 image (/usr/lib/postgresql/16/bin), for the
# jobs that run the product's API tests (the QA eval). Not started here: such a job runs initdb and pg_ctl itself in
# its temp directory, as the runner user, on 127.0.0.1 only, so the database lives and dies with the one job. The
# package's own cluster is dropped and its service never runs.
USER root
RUN apt-get update -y \
    && apt-get install -y --no-install-recommends gh python3 python3-yaml xz-utils zstd ca-certificates postgresql-16 \
    && pg_dropcluster 16 main \
    && rm -rf /var/lib/apt/lists/*

# As on the hosted image. Without it initdb makes a SQL_ASCII database, where char_length counts bytes, not characters.
ENV LANG=C.UTF-8

COPY --chmod=755 entrypoint.sh /home/runner/entrypoint.sh
USER runner
ENTRYPOINT ["/home/runner/entrypoint.sh"]
