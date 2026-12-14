#!/usr/bin/env bash
# Run the same checks locally and in CI from any working directory.
set -euo pipefail
unset CDPATH
cd "$(dirname "$0")/.."

shellcheck --version
shellcheck agentctl bin/start-agents reviewer/bin/* tests/*.sh
tests/start-agents.sh
python3 tests/agentctl.py
tests/install-pr-review.sh
python3 tests/set-aws-credentials.py
python3 tests/panel.py
python3 tests/panel-operations.py
node --test tests/panel-worker.cjs tests/panel-app.cjs
