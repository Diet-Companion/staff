# The container a model session runs in (S-DEVOPS-023, S-DEVOPS-024). Nothing but Node and Claude Code, both exact.
# Built on the runner by build_model_image.py; model_container.py starts it with no network but its proxy.
ARG BASE=node@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
FROM ${BASE}
ARG CLAUDE_CODE_VERSION
RUN npm install --global --no-fund --no-audit "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" && npm cache clean --force
RUN mkdir -p /work /home/agent && chown 10001:10001 /home/agent
ENV HOME=/home/agent
USER 10001:10001
WORKDIR /work
