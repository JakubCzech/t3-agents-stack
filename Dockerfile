FROM node:lts-bookworm-slim

ARG T3_VERSION=0.1.13
ARG CLAUDE_CODE_VERSION=2.1.337
ARG CODEX_VERSION=0.174.0
ARG GROK_VERSION=1.0.100
ARG USER_UID=1001
ARG USER_GID=100

# Base tooling for coding agents
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git openssh-client gnupg less procps jq ripgrep \
      python3 python3-pip python3-venv build-essential tini \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/*

# Agent CLIs, pinned
RUN npm install -g \
      t3@${T3_VERSION} \
      @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
      @openai/codex@${CODEX_VERSION} \
      @xai-official/grok@${GROK_VERSION} \
 && npm cache clean --force

# Non-root user matching host user "dev" (uid 1001, gid 100)
RUN useradd -m -u ${USER_UID} -g ${USER_GID} -s /bin/bash dev \
 && mkdir -p /home/dev/projects /home/dev/.ssh \
 && chmod 700 /home/dev/.ssh \
 && chown -R ${USER_UID}:${USER_GID} /home/dev

USER dev
WORKDIR /home/dev/projects
ENV HOME=/home/dev

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
