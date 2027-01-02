# Harmony reports in T3

The [skill](../skills/harmony-reports/SKILL.md) runs in the requesting T3 instance. The agent
in the thread writes a Polish Markdown report. Choose a dedicated instance with access limited
to the report audience. Other agents sharing that project volume can read its files.

| T3 request | Input | Result |
| --- | --- | --- |
| `$harmony-reports fleet` | Read-only Harmony Control Tower MCP | Active issues, SLA, rollouts, changes since the previous review and actions |
| `$harmony-reports demo /home/dev/projects/demo-results/2027-01-02_040000` | A trusted export of one run, including the targeted retry if available | Original verdict, failures per instance and scenario, retry outcomes and timing budgets |
| `$harmony-reports audit` with demo/dev instance IDs, local repository paths and target refs | Scoped MCP observations and pinned local commits | Three independent T3 reviews, a merged result, evidence, coverage gaps and comparison with the last audit |

Use **preview only** to keep a report in the conversation. To read the last 30 alert flags for
a mode, ask for its history or run the following command inside the instance.

```sh
python3 -I /etc/agents-skills/harmony-reports/scripts/reports.py fleet history
```

By default the parent saves one file under `/home/dev/projects/.harmony-reports/<mode>/reports/`
per run. UTC filenames sort chronologically. History marks damaged reports as `unreadable`.
If the latest report is damaged, restore it before comparing or saving another run.
The first line is `<!-- alert: tak -->` or
`<!-- alert: nie -->`, as in Control Tower's AI reports. Reports stay on the projects volume
until the operator removes them. Each file is limited to 256 KiB. Concurrent writers must
compare against the latest saved report before publishing. Use one consistent scope per mode
in an instance. A new scope needs a separate history for meaningful comparisons.

## Migrate a job

1. Restart the instance to link the installed skill. Check for an existing personal skill with
   this name. To select the stack copy explicitly, refer to
   `/etc/agents-skills/harmony-reports/SKILL.md` in the T3 task.
2. Provide only the required inputs. For fleet and audit use the existing read-only MCP
   connection in the target instance. Configure an independent read-only account with appropriate
   instance scope if needed. The audit uses T3 model providers and requires no AWS keys.
   Record any model requirements in the task. An unavailable reviewer reduces coverage.
3. For demo analysis provide the test runner's `results.json` and optional
   `rerun/results.json` in a dedicated run directory. The analyzer accepts regular files up to
   2 MB each. It extracts the four demo IDs, 32 scenario outcomes, times and UTC timestamps.
   Control Tower's MCP cannot read private AI, demo or audit archives. The browser test runner
   can stay where it runs today. Provision a fresh export before each analysis or use an
   already configured test runner when explicitly requested. Do not copy its credentials.
4. Run each mode manually first. Compare the scope, timestamps, failures and alerts with the
   existing job. Missing input should produce an incomplete report. Check that a second run
   uses the intended baseline and that no reports enter version control.
5. To switch over, configure T3 tasks for the validated modes, with fresh sessions. Include
   the mode, approved scope, expected reporting window and input location. Check the T3 time
   zone and next run against the original schedule. Retire only the matching old AI job once
   the new one produces a complete report. Retain the data collector and any test producer
   still needed. A rollback pauses that T3 task and resumes the previous job.

| Original job | Timing to check during migration |
| --- | --- |
| Fleet review | Weekdays at 07:15 and 13:15, two fixed-time tasks |
| Demo tests | Daily at 04:00, run the analysis after the export is complete |
| Operational audit | Sunday at 01:00 |

The stack does not create schedules, mail reports, post to chat or modify Control Tower.
The report flag is visible in the local history. Existing permissions on historical Control
Tower reports continue to apply.
