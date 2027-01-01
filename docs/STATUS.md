# T3 Agents Stack status

Status of the default branch. The [changelog](CHANGELOG.md) lists the 2026-12-14 panel release and later work. The [code review](CODE_REVIEW.md) records the instance-creation and panel-request fixes from that release.

## Implemented scope

T3 Agents Stack runs isolated agent instances and an operations panel on a Docker Compose host. The Compose build arguments and Dockerfile contain the default pins. The update guide covers manual rebuilds and recovery from panel updates. The operations panel is installed and managed separately from the agent instances.

The host panel can defer an update until tasks finish, cancel a queued update, compare builds, show alerts, filter active tasks, display up to seven days of instance CPU/RAM and host disk metrics, send optional Web Push notifications, warn when VPS disk usage crosses a threshold, and recreate one instance from its saved image. [Panel operations](panel.md)

Agents follow [the T3 review procedure](review.md) in a separate thread before pushing.
The stack runs no review service and does not intercept Git. The incoming review skill can
also run from a configured T3 webhook task and produces draft feedback for the user.

Agent sessions load `rules/AGENTS.md`. Claude deny rules for workspace dotenv files are Claude Code managed settings and do not replace `~/.claude/settings.json`. [Instance management](instances.md)

A new agent instance uses the template limits of 6 GiB and 4 CPUs. When these settings are omitted, Compose defaults to 8 GiB and 6 CPUs. Account for all instances and host overhead when sizing a deployment.

## Not in this tree

Default-deny egress is a later design. The [allowlist note](adr/0001-default-deny-egress.md) does not filter packets.

## Verification

`tests/run.sh` runs the same harness as CI. The [CI definition](../.github/workflows/tests.yml) records the automated checks.

## Supporting documentation

- [Host and component updates](../UPDATING.md)
- [Operations panel](panel.md)
- [Instance management](instances.md)
- [CI test harness](../tests/run.sh)
- [Roadmap](ROADMAP.md)
