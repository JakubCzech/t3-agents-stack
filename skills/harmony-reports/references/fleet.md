# Fleet health

Use the configured Harmony Control Tower MCP connection. Start with `list_instances` to establish
visible coverage. For the last 24 hours read `list_alerts` (active), `list_incidents`, `get_report`,
`list_deploys` and `get_versions`. Note the sample time and truncation. For a concrete anomaly
use `get_instance`, `list_events` and `get_metrics` within scope. Avoid raw logs and account lists.
Do not connect to hosts directly. If MCP is unavailable, state which data is missing.

Compare only matching instances and measurement windows. A missing instance, a narrower token
scope or an unavailable metric cannot establish recovery. If the previous report was incomplete,
identify any changes whose timing cannot be determined. Distinguish planned maintenance and
known reachability issues from new outages.

Flag a new critical alert or warning, a new outage, a deploy regression, UI SLA crossing below
99% over 24 hours, or a new missing required account alert. On the first complete run flag
active critical alerts. Unchanged issues stay visible without repeating the notification.
Always flag incomplete collection.

Report the number of instances observed and up. Summarize urgent issues first, then changes,
deployments, SLA, resource pressure, predicted disk exhaustion and backup age. End with up to
five concrete recommendations. Include stable instance and alert identifiers, affected versions
and measured values needed for the next comparison.
