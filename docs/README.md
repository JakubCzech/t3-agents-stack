# T3 Agents Stack documentation

| Task | Guide |
| --- | --- |
| Create an instance, pair a device, configure provider logins or shared rules | [T3 instances](instances.md) |
| Review a branch in a separate T3 thread | [Review workflow](review.md) |
| Review Harmony fleet health, demo results and deployment consistency | [Harmony reports](harmony-reports.md) |
| Install the host service and iPhone app | [Operations panel](panel.md) |
| Schedule an update, read metrics and diagnose failures | [Panel operations](panel.md#waiting-for-t3-tasks) |
| Configure notifications for an installed PWA | [Web Push](panel.md#update-notifications) |
| Change pinned tool versions, rebuild or roll back an image | [Image maintenance](../UPDATING.md) |
| See what changed | [Changelog](CHANGELOG.md) |
| Upgrade an existing deployment and verify it | [Release notes](release-notes.md) |

## Project records

- [Status and verification](STATUS.md)
- [Code review and regression tests](CODE_REVIEW.md)
- [Feature roadmap and proposal template](ROADMAP.md)
- [Recovery after a panel update](../UPDATING.md#after-an-operations-panel-update)

## Repository layout

| Path | Role |
| --- | --- |
| [Dockerfile](../Dockerfile) and [compose.yml](../compose.yml) | Shared agent image, build arguments, mounts and resource limits |
| [agentctl](../agentctl) and [instances](../instances/) | Compose entry point and per-instance settings template |
| [rules](../rules/), [skills](../skills/) and [startup script](../bin/start-agents) | Shared agent instructions, the review skills, and links created at container startup |
| [AGENTS.md](../AGENTS.md) | Commands and constraints for editing this repository |
| [Egress allowlist](adr/0001-default-deny-egress.md) | Proposed network policy; no proxy in this tree |
| [review-context](../bin/review-context) | Local review snapshot, history scan and private authorship markers |
| [panel](../panel/) | Host service, SQLite queue and mobile PWA |
| [tests/run.sh](../tests/run.sh) | Local and CI regression suites |
