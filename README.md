# T3 agent stack

Run T3 Code, Claude Code, Codex, Grok, Copilot CLI and Antigravity in separate per-instance
Docker environments on an amd64 host. Each instance has its own home volume, project directory,
logins and WireGuard port. The optional reviewer uses a separate volume. The operations panel
runs on the host so you can follow an update while the selected container restarts.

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
instance CPU, RAM and VPS disk usage. Compare the deployed build with `main`. Queue a T3 update now or after tasks finish, cancel a waiting update,
restore one instance from its saved image, or open and update pr-review. The iPhone app can send a notification when a job
finishes or when VPS disk usage crosses its threshold.

After [host setup](docs/panel.md#set-up-the-host), open `http://10.8.0.1:8780` over WireGuard.
For the Home Screen app and notifications, use the [HTTPS setup](docs/panel.md#install-on-iphone)
and [Web Push instructions](docs/panel.md#update-notifications).

## Reviewer (pr-review)

The reviewer runs from the agents image with its own GitHub login, repository permissions and
review history. [Reviewer setup and remote review](docs/reviewer.md)

## Agent rules

The shared rules live in [rules/AGENTS.md](rules/AGENTS.md). The review procedure is
[skills/pr-review/SKILL.md](skills/pr-review/SKILL.md), and reviews requested by others follow
[skills/pr-review-requested/SKILL.md](skills/pr-review-requested/SKILL.md). Work on this repository also reads
[AGENTS.md](AGENTS.md). [Mounts and instance overrides](docs/instances.md#agent-rules)

Inside an instance, `git push` of the current branch runs `pr-review` first. The wrapper is a check
against a forgotten rule, not a sandbox: `/usr/bin/git push` skips it. The operator escape and the
Claude `.env` deny rule are described with the [agent rules](docs/instances.md#agent-rules).

## Private package index

[Configure private package sources](package-index/README.md).

## Private CAs

[Configure additional trusted certificates](extra-ca/README.md).

## Updating

Run `tests/run.sh` before proposing changes. Use the [image update and rollback guide](UPDATING.md)
for CLI version bumps. The [documentation index](docs/README.md) includes the
[project status](docs/STATUS.md), [changelog](docs/CHANGELOG.md), [release notes](docs/release-notes.md)
and [feature roadmap](docs/ROADMAP.md).
