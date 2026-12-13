# T3 Agents Stack status

Source snapshot on 2026-12-13 at [bb1638dd](https://github.com/JakubCzech/t3-agents-stack/commit/bb1638dd9674778878030f2bbad12fc815e01b44).

## Implemented scope

T3 Agents Stack runs isolated agent instances, a reviewer and an operations panel on a Docker Compose host. Host update instructions and component pins live in the update guide. The operations panel is installed and managed separately from the agent instances.

## Verification

`tests/run.sh` runs the same harness as CI. The [CI definition](../.github/workflows/tests.yml) records the automated checks.

## Supporting documentation

- [Host and component updates](../UPDATING.md)
- [Operations panel](../panel/README.md)
- [Instance management](../agentctl)
- [CI test harness](../tests/run.sh)
