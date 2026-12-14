ARG UV_VERSION=0.13.14
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM node:lts-bookworm-slim

ARG T3_VERSION=0.1.15
ARG CLAUDE_CODE_VERSION=2.1.341
ARG CODEX_VERSION=0.177.1
ARG GROK_VERSION=1.0.106
ARG COPILOT_VERSION=1.0.124
ARG AGY_VERSION=1.5.28
ARG AGY_BUILD=5974023193100288
ARG AGY_SHA512=011437903a2f6ecd91e7ad84730a8601429ae143efdbd3ffe1878147674bd5d083a692d6af5324dd85bb81806d7e78deacf0b97b2cb24e5a75711699597ebc11
ARG PYTHON_VERSION=3.13
ARG PRE_COMMIT_VERSION=4.7.0
ARG PYLINT_VERSION=4.2.0
ARG BUN_VERSION=1.4.5
ARG ACTIONLINT_VERSION=1.7.12
ARG ACTIONLINT_SHA256=8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8
ARG YQ_VERSION=4.54.3
ARG YQ_SHA256=129534601871538efe0ba4c5e62a34fb1d5f469bcb975c4fddeb467d82974973
ARG AWSCLI_VERSION=2.43.7
ARG AWSCLI_SHA256=392c068dbe744158b8d78b799d45ce2cab314718a59c52ca87f1a023351260c7
ARG USER_UID=1001
ARG USER_GID=100

# Base tooling for coding agents. fonts-dejavu-core: tests that render PDFs with Polish text (harmony-logistics)
# look for DejaVu, as CI runners and the services' images have it.
# fonts-liberation and the libraries after it: what T3's browser (chrome-headless-shell, ~/.t3/tools) links
# against; `t3 browser setup` would install them, but it needs root, which the agents do not have.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git openssh-client gnupg less procps jq ripgrep unzip \
      python3 build-essential tini shellcheck libssl3 \
      fonts-dejavu-core \
      fonts-liberation libasound2 libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 libdbus-1-3 libgbm1 \
      libglib2.0-0 libnspr4 libnss3 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 \
      libxkbcommon0 libxrandr2 \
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

# Agent CLIs, pinned (near the end: bumped most often)
RUN npm install -g \
      t3@${T3_VERSION} \
      @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
      @openai/codex@${CODEX_VERSION} \
      @xai-official/grok@${GROK_VERSION} \
      @github/copilot@${COPILOT_VERSION} \
 && npm cache clean --force

# Antigravity CLI (agy): a native binary, not on npm. Pinned release from Google's update manifest
# (UPDATING.md), checksum-verified. Self-update is off: the image pins the version.
RUN curl -fsSL -o /tmp/agy.tgz \
      https://storage.googleapis.com/antigravity-public/antigravity-cli/${AGY_VERSION}-${AGY_BUILD}/linux-x64/cli_linux_x64.tar.gz \
 && echo "${AGY_SHA512}  /tmp/agy.tgz" | sha512sum -c - \
 && tar -xzf /tmp/agy.tgz -C /tmp antigravity \
 && [ -f /tmp/antigravity ] && [ ! -L /tmp/antigravity ] \
 && install -m 755 /tmp/antigravity /usr/local/bin/agy \
 && rm /tmp/agy.tgz /tmp/antigravity
ENV AGY_CLI_DISABLE_AUTO_UPDATE=true

# Non-root user matching host user "dev" (uid 1001, gid 100)
RUN useradd -m -u ${USER_UID} -g ${USER_GID} -s /bin/bash dev \
 && mkdir -p /home/dev/projects /home/dev/.ssh /home/dev/.claude /home/dev/.codex /home/dev/.gemini \
 && chmod 700 /home/dev/.ssh \
 && chown -R ${USER_UID}:${USER_GID} /home/dev

USER dev
WORKDIR /home/dev/projects
ENV HOME=/home/dev \
    PATH=/home/dev/.local/bin:$PATH

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]

# Record the build inputs on the immutable image used by this container.
ARG STACK_REVISION
LABEL org.opencontainers.image.revision="${STACK_REVISION}" io.arendai.t3.version="${T3_VERSION}"
