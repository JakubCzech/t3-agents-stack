# T3 agent stack

Run T3 Code, Claude Code, Codex, Grok, Copilot CLI and Antigravity in separate per-instance
Docker environments on an amd64 host. Each instance has its own home volume, project directory,
logins and WireGuard port. The operations panel runs on the host so you can follow an update
while the selected container restarts.

## New instance

From the deployment checkout, choose an unused port on the VPN, create an instance, review its
settings in `instances/<name>.env` and start it. The host needs Docker Compose v2, `jq` and util-linux `flock`.

```sh
./agentctl new work 3774
./agentctl work up -d --build
./agentctl work pair phone
```

Open the pairing address over WireGuard. See the [instance guide](docs/instances.md#new-instance)
for the VPN firewall, CLI logins and per-instance settings.

## Usage

```sh
./agentctl list
./agentctl work ps
./agentctl work logs --tail 50
./agentctl work exec claude
```

## VPN operations panel

From your phone, check alerts, search active tasks and view up to seven days of
instance CPU, RAM and VPS disk usage. Open [model usage](docs/panel.md#model-usage) for tokens,
estimated API costs, elapsed time, tool steps and subagent counts by model. Compare the deployed
build with `main`. Queue a T3 update now or after tasks finish, cancel a waiting update,
or restore one instance from its saved image. The iPhone app can send a notification when a job
finishes or when VPS disk usage crosses its threshold.

After [host setup](docs/panel.md#set-up-the-host), open `http://10.8.0.1:8780` over WireGuard.
For the Home Screen app and notifications, use the [HTTPS setup](docs/panel.md#install-on-iphone)
and [Web Push instructions](docs/panel.md#update-notifications).

## Code review in T3

Before pushing, the agent runs the project's checks and asks a fresh T3 child thread to review
the committed branch. The verdict stays in T3. The stack leaves Git and project hooks
unchanged. The thread that opens a pull request waits for the Codex comment and the
`Cursor Bugbot` check on the latest commit. It skips Copilot.

Read the [review workflow](docs/review.md) and the [upgrade steps](docs/release-notes.md)
before updating a host that used the standalone reviewer.

## Agent rules

The shared rules live in [rules/AGENTS.md](rules/AGENTS.md). The [t3-review skill](skills/t3-review/SKILL.md)
covers the agent's own changes. [pr-review-requested](skills/pr-review-requested/SKILL.md) handles
incoming review requests separately. Work on this repository also reads [AGENTS.md](AGENTS.md).
See [instance management](docs/instances.md#agent-rules) for mounts, overrides and Claude settings.

## Harmony reports

Use `$harmony-reports` in T3 for a read-only fleet review, analysis of demo results or an
independent multi-model audit of demo and dev deployments. [Inputs, history and migration](docs/harmony-reports.md)

## Private package index

[Configure private package sources](package-index/README.md).

## Private CAs

[Configure additional trusted certificates](extra-ca/README.md).

## Updating

Run `tests/run.sh` before proposing changes. Use the [image update and rollback guide](UPDATING.md)
for CLI version bumps. The [documentation index](docs/README.md) includes the
[project status](docs/STATUS.md), [changelog](docs/CHANGELOG.md), [release notes](docs/release-notes.md)
and [feature roadmap](docs/ROADMAP.md).
