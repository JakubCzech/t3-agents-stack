#!/usr/bin/env bash
# Run the same checks locally and in CI from any working directory.
set -euo pipefail
cd "$(dirname "$0")/.."

shellcheck agentctl bin/start-agents reviewer/bin/* tests/*.sh
tests/start-agents.sh
tests/install-pr-review.sh
python3 tests/set-aws-credentials.py
