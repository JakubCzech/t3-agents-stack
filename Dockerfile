ARG UV_VERSION=0.13.13
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM node:lts-bookworm-slim

ARG T3_VERSION=0.1.14
ARG CLAUDE_CODE_VERSION=2.1.337
ARG CODEX_VERSION=0.174.0
ARG GROK_VERSION=1.0.104
ARG COPILOT_VERSION=1.0.121
ARG PYTHON_VERSION=3.13
ARG PRE_COMMIT_VERSION=4.7.0
ARG PYLINT_VERSION=4.1.5
ARG BUN_VERSION=1.4.5
ARG ACTIONLINT_VERSION=1.7.12
ARG ACTIONLINT_SHA256=8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8
ARG YQ_VERSION=4.54.3
ARG YQ_SHA256=129534601871538efe0ba4c5e62a34fb1d5f469bcb975c4fddeb467d82974973
ARG AWSCLI_VERSION=2.43.3
ARG AWSCLI_SHA256=9308a3d27aa5f34985ed59ff79bfd29b5378d407eee9d507f86e8f8da5a17919
ARG USER_UID=1001
ARG USER_GID=100

# Base tooling for coding agents. fonts-dejavu-core: tests that render PDFs with Polish text (harmony-logistics)
# look for DejaVu, as CI runners and the services' images have it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git openssh-client gnupg less procps jq ripgrep unzip \
      python3 build-essential tini shellcheck libssl3 \
      fonts-dejavu-core \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/*

# Python toolchain: uv, managed Python (default python3, pip/pip3), pre-commit and pylint (repos whose
# pre-commit runs pylint as a `language: system` hook need it on PATH).
# The shared install lives read-only under /opt/uv; the directory variables are set for this
# step only, so uv run as "dev" keeps its defaults in the home directory.
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_LINK_MODE=copy
RUN export UV_PYTHON_INSTALL_DIR=/opt/uv/python UV_PYTHON_BIN_DIR=/usr/local/bin \
           UV_TOOL_DIR=/opt/uv/tools UV_TOOL_BIN_DIR=/usr/local/bin \
 && uv python install ${PYTHON_VERSION} --default \
 && rm -f "$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')/EXTERNALLY-MANAGED" \
 && python3 -m ensurepip --upgrade >/dev/null \
 && printf '#!/bin/sh\nexec python3 -m pip "$@"\n' > /usr/local/bin/pip \
 && chmod 755 /usr/local/bin/pip && ln -sf pip /usr/local/bin/pip3 \
 && uv tool install pre-commit==${PRE_COMMIT_VERSION} \
 && uv tool install pylint==${PYLINT_VERSION} \
 && chmod -R a+rX /opt/uv

# CI linters (pinned, checksum-verified)
RUN curl -fsSL -o /tmp/actionlint.tgz \
      https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_amd64.tar.gz \
 && echo "${ACTIONLINT_SHA256}  /tmp/actionlint.tgz" | sha256sum -c - \
 && tar -xzf /tmp/actionlint.tgz -C /usr/local/bin actionlint \
 && curl -fsSL -o /usr/local/bin/yq \
      https://github.com/mikefarah/yq/releases/download/v${YQ_VERSION}/yq_linux_amd64 \
 && echo "${YQ_SHA256}  /usr/local/bin/yq" | sha256sum -c - \
 && chmod 755 /usr/local/bin/yq /usr/local/bin/actionlint \
 && rm /tmp/actionlint.tgz

# AWS CLI v2 (no credentials are provided to the container)
RUN curl -fsSL -o /tmp/awscli.zip https://awscli.amazonaws.com/awscli-exe-linux-x86_64-${AWSCLI_VERSION}.zip \
 && echo "${AWSCLI_SHA256}  /tmp/awscli.zip" | sha256sum -c - \
 && unzip -q /tmp/awscli.zip -d /tmp \
 && /tmp/aws/install --bin-dir /usr/local/bin --install-dir /usr/local/aws-cli \
 && rm -rf /tmp/aws /tmp/awscli.zip

# JS runtime for bun-based projects
RUN npm install -g bun@${BUN_VERSION} && npm cache clean --force

# Agent CLIs, pinned (last: bumped most often)
RUN npm install -g \
      t3@${T3_VERSION} \
      @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
      @openai/codex@${CODEX_VERSION} \
      @xai-official/grok@${GROK_VERSION} \
      @github/copilot@${COPILOT_VERSION} \
 && npm cache clean --force

# Non-root user matching host user "dev" (uid 1001, gid 100)
RUN useradd -m -u ${USER_UID} -g ${USER_GID} -s /bin/bash dev \
 && mkdir -p /home/dev/projects /home/dev/.ssh /home/dev/.claude /home/dev/.codex \
 && chmod 700 /home/dev/.ssh \
 && chown -R ${USER_UID}:${USER_GID} /home/dev

USER dev
WORKDIR /home/dev/projects
ENV HOME=/home/dev \
    PATH=/home/dev/.local/bin:$PATH

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
