# Agents stacks

One container per instance with T3 Code, Claude Code, Codex and Grok CLI, plus a dev toolchain
(Python 3.13 via uv, pre-commit, Node + bun, shellcheck, actionlint, yq, AWS CLI without credentials). amd64 only.
Each instance has its own logins, GitHub SSH key, T3 state (volume `agents-<name>-home`),
projects dir (`/home/dev/projects/<name>`) and T3 port on the WireGuard IP (`10.8.0.1`).

| File | Purpose |
|---|---|
| `Dockerfile` | Shared image (`agents:latest`), CLI versions as build args |
| `compose.yml` | Parametrized stack, never run directly |
| `instances/<name>.env` | Per-instance settings (name, port, projects dir, limits) |
| `instances/example.env.template` | Template for new instances |
| `agentctl` | Wrapper around `docker compose` per instance |
| `rules/AGENTS.md` | Rules for all agents, mounted read-only as `~/.claude/CLAUDE.md` (Claude Code, Grok) and `~/.codex/AGENTS.md` (Codex) |

## Usage
```sh
./agentctl list
./agentctl work ps | logs -f | restart | down
./agentctl work exec claude           # or, from zsh: agents claude / agents @work claude
./agentctl work pair minis            # T3 pairing token (5 min)
```

## New instance
```sh
./agentctl new priv 3774
sudo ufw allow in on wg0 to any port 3774 proto tcp comment "T3 priv via VPN"
./agentctl priv up -d
./agentctl priv exec claude auth login
./agentctl priv exec codex login --device-auth
./agentctl priv exec grok login --device-auth
./agentctl priv exec cat /home/dev/.ssh/id_ed25519.pub   # after creating it, add to GitHub
```
Open `http://10.8.0.1:<port>` over the VPN and pair with `./agentctl <name> pair`.

Grok in T3 is the **Grok Build** provider (driver `cursor`, built into T3; it does not use the `grok` CLI).
It is off by default and the mobile app cannot toggle it, so enable it on the server, then sign in from the app:
```sh
./agentctl <name> exec sh -c 'printf "%s\n" "{\"providerInstances\":{\"cursor\":{\"driver\":\"cursor\",\"enabled\":true}}}" > ~/.t3/userdata/settings.json'
docker restart agents-<name>
```
(The plain "Grok" provider entry is locked off in T3 0.1.14.)
Inside a new instance create its GitHub key once:
`ssh-keygen -t ed25519 -N "" -C agents-<name>@vps -f ~/.ssh/id_ed25519 && ssh-keyscan -t ed25519 github.com > ~/.ssh/known_hosts`

## Updating
See [UPDATING.md](UPDATING.md).

## Agent rules
`rules/AGENTS.md` is the single rule file for Claude Code, Codex and Grok in every instance.
Edit it here (or `git pull`), then recreate each instance so the new file is mounted:
`./agentctl <name> up -d --force-recreate` (no rebuild needed; running agent sessions are interrupted).
An instance can use its own file by setting `RULES_FILE=/path/to/rules.md` in `instances/<name>.env`;
`agentctl up` refuses to start if that path is not a regular file.
The mounts hide any `~/.claude/CLAUDE.md` or `~/.codex/AGENTS.md` already in an instance's home volume:
move rules you still need into the file `RULES_FILE` points to before updating.
Check what the agents load: `./agentctl <name> exec grok inspect` lists Grok's rule files.
