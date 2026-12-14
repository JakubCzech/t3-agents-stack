# T3 Agents Stack status

Upstream snapshot at [7cf05d0](https://github.com/JakubCzech/t3-agents-stack/commit/7cf05d02046b060345547a23b8c33ee679a3a093). The [code review](CODE_REVIEW.md) records the additional instance-creation and panel-request fixes on this branch.

## Implemented scope

T3 Agents Stack runs isolated agent instances, a reviewer and an operations panel on a Docker Compose host. The Compose build arguments and Dockerfile contain the default pins. The update guide covers manual rebuilds and recovery from panel updates. The operations panel is installed and managed separately from the agent instances.

The host panel can defer an update until tasks finish, cancel a queued update, compare builds, display one hour of instance CPU/RAM and host disk metrics, and send optional Web Push notifications. [Panel operations](panel.md)

A new agent instance uses the template limits of 6 GiB and 4 CPUs. When these settings are omitted, Compose defaults to 8 GiB and 6 CPUs. The reviewer defaults to 4 GiB and 4 CPUs. Account for all instances and host overhead when sizing a deployment.

## Verification

`tests/run.sh` runs the same harness as CI. The [CI definition](../.github/workflows/tests.yml) records the automated checks.

## Supporting documentation

- [Host and component updates](../UPDATING.md)
- [Operations panel](panel.md)
- [Instance management](instances.md)
- [CI test harness](../tests/run.sh)
