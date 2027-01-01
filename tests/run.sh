#!/usr/bin/env bash
# Run the same checks locally and in CI from any working directory.
set -euo pipefail
unset CDPATH
cd "$(dirname "$0")/.."

shellcheck --version
shellcheck agentctl bin/start-agents reviewer/bin/* tests/*.sh
tests/start-agents.sh
tests/review-snapshot.sh
python3 tests/review-context.py
python3 tests/agentctl.py
python3 tests/seccomp.py
tests/run-reviewer.sh
tests/install-pr-review.sh
python3 tests/set-aws-credentials.py
python3 tests/panel.py
python3 tests/panel-operations.py
node --test tests/panel-worker.cjs tests/panel-app.cjs
