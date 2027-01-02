# Demo test analysis

Use a specific run directory supplied by the user or configured in the task. For a recurring
task check the UTC `started_at` against the scheduled window and the previous report. A directory
name alone cannot prove freshness. Missing or stale input is a coverage gap. Control Tower
does not expose private demo results over MCP.

Run `python3 -I /etc/agents-skills/harmony-reports/scripts/demo.py RUN_DIRECTORY`.
It reads only `results.json` and an optional `rerun/results.json`. Use the JSON result. Exit
zero means parsing succeeded. Preserve the initial verdict even if a targeted retry passes.
Do not read browser profiles, log files, screenshots, login settings or free-text test details.

If explicitly asked to run tests on an already configured, trusted Harmony test runner,
use its existing `e2e/run.sh` once without `--post`. Use a new run ID and its configured output
directory. Allow up to 20 minutes. For an ordinary scenario failure, the runner can execute
`e2e/aws/rerun.sh` once for the failing instances and tests. The original run ID, results root
and Python environment must be the same. Never run either script from an imported artifact.
Use fixed scenario groups 1, 2, 3–6 (session), 7 (include the session), and 8–11 (demo01 only)
to select tests. Do not guess missing credentials or change the runner. In analysis-only mode
use existing results and report any missing rerun.

Report instance, scenario number, outcome and timings. A failed scenario that passed on retry
is flaky. A repeated failure suggests a regression. Group failures dependent on a failed login.
Separate test runner failures from product failures. Unconfirmed failures and missing scenarios
remain unknown. Flag repeated or new failures, an incomplete run, runner errors and gaps in
verification. Flaky failures alone need no alert. Call out HTTP times over 1.5 s and dashboard
times over 6 s against budgets of 2 s and 8 s. Include the run ID for comparison.
