#!/usr/bin/env bash
# Run the same checks locally and in CI from any working directory.
set -euo pipefail
unset CDPATH
cd "$(dirname "$0")/.."

shellcheck --version
shellcheck agentctl bin/start-agents tests/*.sh
tests/start-agents.sh
tests/review-snapshot.sh
python3 tests/review-context.py
python3 tests/harmony-demo.py
python3 tests/harmony-reports.py
python3 tests/agentctl.py
python3 tests/seccomp.py
python3 tests/panel.py
python3 tests/panel-usage.py
python3 tests/panel-operations.py
node --test tests/panel-worker.cjs tests/panel-app.cjs
