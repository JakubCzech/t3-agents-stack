# T3 Agents Stack

One container per instance with T3 Code, Claude Code, Codex, Grok CLI, GitHub Copilot CLI and Antigravity CLI (`agy`), plus a dev toolchain
(Python 3.13 via uv, pre-commit, pylint, Node + bun, shellcheck, actionlint, yq, AWS CLI without credentials). amd64 only.
Each instance has its own logins, GitHub SSH key, T3 state (volume `agents-<name>-home`),
projects dir (`/home/dev/projects/<name>`) and T3 port on the WireGuard IP (`10.8.0.1`).

| File | Purpose |
|---|---|
| `Dockerfile` | Shared image (`agents:latest`), CLI versions as build args |
| `compose.yml` | Parametrized stack, never run directly |
| `instances/<name>.env` | Per-instance settings (name, port, projects dir, limits) |
| `instances/example.env.template` | Template for new instances |
| `agentctl` | Wrapper around `docker compose` per instance (uses `jq` and util-linux `flock` on the host) |
| `package-index/` | Default (empty) package index settings; `PACKAGE_INDEX_DIR` points an instance at a private index |
| `extra-ca/` | Default (empty) extra CA certificates; `EXTRA_CA_DIR` adds private CAs (e.g. an MCP server's) |
| `rules/AGENTS.md` | Rules for all agents: `rules/` mounted read-only as `/etc/agents-rules` (Copilot CLI), linked as `~/.claude/CLAUDE.md` (Claude Code, Grok), `~/.codex/AGENTS.md` (Codex) and `~/.gemini/GEMINI.md` (Antigravity) |
| `bin/start-agents` | The agents container's main process: links rules and skills into the home volume, then runs T3 |
| `reviewer/` | The pr-review container: `compose.yml`, helper scripts in `bin/`, settings template |
| `panel/` | VPN operations panel and its systemd user unit |
| `tests/` | `tests/run.sh` runs ShellCheck and the startup, installer, credential-input and panel tests |

## Repository guide

| Task | Where to start |
| --- | --- |
| Set up | [Create an agent instance](#new-instance) or [install the host operations panel](panel/README.md#set-up-the-host). |
| Verify | `tests/run.sh` runs the same harness as CI. |
| Find documentation | [Documentation index](docs/README.md) · [Status](docs/STATUS.md) · [Changelog](docs/CHANGELOG.md) · [Release notes](docs/RELEASE_NOTES.md) · [Roadmap](docs/ROADMAP.md) |

## Usage
```sh
./agentctl list
./agentctl work ps
./agentctl work logs -f
./agentctl work exec claude           # or, from zsh: agents claude / agents @work claude
./agentctl work pair minis            # T3 pairing token (5 min) with the published address (BIND_IP:T3_PORT)
```

## New instance
```sh
./agentctl new priv 3774
sudo ufw allow in on wg0 to any port 3774 proto tcp comment "T3 priv via VPN"
./agentctl priv up -d
./agentctl priv exec claude auth login
./agentctl priv exec codex login --device-auth
./agentctl priv exec grok login --device-auth
./agentctl priv exec copilot login --device-code   # needs a Copilot subscription; the token is kept in ~/.copilot
./agentctl priv exec agy                            # Antigravity: prints a sign-in URL, paste the code back (see below)
./agentctl priv exec cat /home/dev/.ssh/id_ed25519.pub   # after creating it, add to GitHub
./agentctl priv exec git config --global user.name "Your Name"     # commit identity for this instance;
./agentctl priv exec git config --global user.email "you@example.com"  # agents are told not to set it
```
Use an unused decimal port in the range 1–65535 and an instance name other than `list`, `new`, or `reviewer`. Concurrent `agentctl new` commands reserve names and configured numeric ports under the same lock. The command publishes the instance settings after its project directory is ready.

Open `http://10.8.0.1:<port>` over the VPN and pair with `./agentctl <name> pair`.

Grok in T3 is the **Grok Build** provider (driver `cursor`, built into T3; it does not use the `grok` CLI).
It is off by default and the mobile app cannot toggle it, so enable it on the server, then sign in from the app:
```sh
./agentctl <name> exec sh -c 'printf "%s\n" "{\"providerInstances\":{\"cursor\":{\"driver\":\"cursor\",\"enabled\":true}}}" > ~/.t3/userdata/settings.json'
docker restart agents-<name>
```
The 0.1.14 setup guide recorded the plain "Grok" entry as disabled. The stack currently pins 0.1.15.
Inside a new instance create its GitHub key once:
`ssh-keygen -t ed25519 -N "" -C agents-<name>@vps -f ~/.ssh/id_ed25519 && ssh-keyscan -t ed25519 github.com > ~/.ssh/known_hosts`

Antigravity CLI (`agy`) has no login subcommand: the first interactive `agy` prints an authorization URL; open
it, sign in with the Google account and paste the code back. Settings and state live in `~/.gemini` (home volume).
Google's docs keep the token in the OS keyring (Secret Service), which the container does not run; if sign-in
fails with a keyring error, use an API key instead: `{"modelProvider": "gemini"}` in
`~/.gemini/antigravity-cli/settings.json` plus `GEMINI_API_KEY` in the environment. Not tested in this image yet.
Headless use: `agy -p "<prompt>" --model <model>` (`agy models` lists them). It is not a T3 provider.

## Updating
See [UPDATING.md](UPDATING.md).

## VPN operations panel

The [host panel](panel/README.md) shows active T3 tasks, container state, CPU and memory on a phone
connected to the Arendai VPN. It opens the pr-review dashboard and queues updates for one selected
instance or for pr-review. The default panel address after host setup is `http://10.8.0.1:8780`.
To install it on an iPhone, follow the [Home Screen and HTTPS setup](panel/README.md#install-on-iphone).

## Agent rules
`rules/AGENTS.md` is the single rule file for Claude Code, Codex, Grok, Copilot CLI and Antigravity CLI in every instance.
The `rules/` directory is mounted read-only as `/etc/agents-rules` (Copilot CLI reads it there); at start the
container's main process (`bin/start-agents`) links `~/.claude/CLAUDE.md` (Claude Code, Grok),
`~/.codex/AGENTS.md` (Codex) and `~/.gemini/GEMINI.md` (Antigravity CLI) to it. Edit the file here or `git pull`: running agents see the new rules at once,
no restart needed (a new session or a tool's next read of the file picks them up).
An instance can use its own rules by setting `RULES_DIR=/path/to/dir` (a directory with `AGENTS.md`) in
`instances/<name>.env`; `agentctl up` refuses to start if it has no `AGENTS.md`, or if the old `RULES_FILE`
setting is still there. At container startup, a missing or unreadable rule file or a failed rule link
stops T3 from starting. Compose retries automatically. Use `./agentctl <name> logs` to find the path
that needs repair.
A real file already at one of the linked paths in an instance's home volume is kept as `<name>.local-<date>`
(nothing is deleted); move rules you still need into `AGENTS.md`.

`start-agents` also links `~/.agents/skills/synced` to `~/.claude/skills/synced`: the skills Claude Code syncs
from claude.ai, for the tools that read `~/.agents/skills` (Codex, Copilot CLI, Grok). A failed skills link
produces a warning and T3 starts. Antigravity CLI looks for global skills elsewhere (`~/.gemini/antigravity-cli/skills`) and gets none of them.
Changing the mounts of an existing instance (e.g. this layout replacing the old file mounts) takes one
`./agentctl <name> up -d --force-recreate`; running agent sessions are interrupted.
Check what the agents load: `./agentctl <name> exec grok inspect` lists Grok's rule files.
Copilot CLI runs in a terminal: `./agentctl <name> exec copilot`. The T3 0.1.14 setup guide also describes an ACP agent provider
(driver `acpRegistry`) that recognizes a local `copilot` command; it is not set up here.

## Private package index
Every instance mounts `PACKAGE_INDEX_DIR` (default `./package-index`, empty: PyPI) read-only as
`/etc/package-index`, where pip and uv look for their system configuration (`XDG_CONFIG_DIRS`). A host job
writes `pip/pip.conf` and `uv/uv.toml` there (the index, with a short-lived token in its URL) and renews them
in place, so no restart is needed after the first `./agentctl <name> up -d --force-recreate`.
Details: [package-index/README.md](package-index/README.md). Agents never get the credentials that mint the token.

## Private CAs
Services with their own certificate authority (e.g. an MCP server on the VPN) need it trusted by every tool.
Every instance mounts `EXTRA_CA_DIR` (default `./extra-ca`, an empty `ca.pem`) read-only as `/etc/agents-ca`;
Node tools add `ca.pem` through `NODE_EXTRA_CA_CERTS`, the others find it through
`SSL_CERT_DIR=/etc/ssl/certs:/etc/agents-ca` (OpenSSL clients need the hash links of `openssl rehash <dir>`).
Details: [extra-ca/README.md](extra-ca/README.md).

## Reviewer (pr-review)
A separate container, `reviewer`, runs [pr-review](https://github.com/JakubCzech/pr-review) with its own
CLI logins (same accounts as the agents, separate sessions and tokens), its own configuration and audit
trail in the `reviewer-home` volume. It sees neither the agents' volumes nor their projects, and has no
container engine, so reviews run lint and unit tests but no Docker-based tests. It uses the agents image.

```sh
cp reviewer/reviewer.env.template reviewer/reviewer.env   # set PR_REVIEW_REPO
./agentctl <instance> build                               # the shared image (skip if an instance runs already)
# a custom IMAGE in instances/*.env must be set to the same tag in reviewer/reviewer.env
./agentctl reviewer up -d
./agentctl reviewer exec gh auth login --git-protocol https     # the reviewer's own GitHub login
./agentctl reviewer exec /usr/local/lib/reviewer/install-pr-review   # also updates; optional branch or tag
./agentctl reviewer exec claude auth login
./agentctl reviewer exec codex login --device-auth
```
The container's main process serves the pr-review dashboard (`reviewer/bin/run-reviewer`, restarted when it
stops, waiting until pr-review is installed). It is published on `DASHBOARD_BIND:DASHBOARD_PORT` from
`reviewer/reviewer.env`, by default `127.0.0.1:8765` (this host only); set `DASHBOARD_BIND` to the host's VPN
address to open it there (plain HTTP: never a public address), then `./agentctl reviewer up -d`. On a host
with ufw, a published port is reached through Docker's own rules, so filter who may reach it before it
(VPN peers, a firewall in `DOCKER-USER`). The address with the access key:
```sh
./agentctl reviewer exec sh -c 'pr-review ui --print-url --host "$REVIEWER_IP" --public "$DASHBOARD_PUBLIC"'
```
Agents can send their branches to the reviewer (pr-review remote reviews: `pr-review serve` as an SSH forced
command on the host). Their connections to the host's sshd come from the instance's network, so a host
firewall rule for them must name its range: pin it with `AGENTS_SUBNET` in `instances/<name>.env`
(`./agentctl <name> down`, then `up -d` to apply), e.g.
`sudo ufw allow proto tcp from 172.31.1.0/24 to <host VPN address> port 22 comment "pr-review: agents"`.

Each instance is a client of its own, named by the forced command of its key in the host's
`~/.ssh/authorized_keys` (`docker exec -i -u dev reviewer /home/dev/.local/bin/pr-review serve --stdio --client
agents-<name>`). The server refuses a repository its client is not allowed (`klient … nie może zlecać recenzji
repozytorium …`): the allowed ones are GitHub `owner/name` patterns (`*` matches any name) in the reviewer's
`~/.config/pr-review/serve.json`, which lives in the `reviewer-home` volume and is read at every request, so a
change needs no restart. To allow every repository of an owner:
```sh
./agentctl reviewer exec sh -c 'f=~/.config/pr-review/serve.json; cp "$f" "$f.bak" \
  && jq -c ".clients[\"agents-<name>\"].repos |= ((. // []) + [\"<owner>/*\"] | unique)" "$f.bak" > "$f.new" \
  && mv "$f.new" "$f" && cat "$f"'
```
A trusted client (`"trusted": true`) gets lint and tests of its branches run as the reviewer's account; an
untrusted one is reviewed like a pull request from a fork, without them. The reviewer's own GitHub login must
be able to read the repositories (`./agentctl reviewer exec gh repo view <owner>/<name>`).

The reviewer has its own network with a fixed bridge name and address (`br-reviewer`, `172.30.0.10` in
`172.30.0.0/24`; `REVIEWER_BRIDGE`, `REVIEWER_SUBNET`, `REVIEWER_IP` in `reviewer/reviewer.env`), so a host
firewall can tell it apart from the agents. On a cloud host this lets the reviewer alone use the instance role
(instance metadata), instead of an access key. The repository does not ship such a firewall. With IMDSv1 enabled every
container already reaches the metadata service; with IMDSv2 only (`http-tokens required`) containers need a hop
limit of 2, and then every container on the host does. Require IMDSv2 and block the metadata service for all but
the reviewer before raising the limit, matching both its bridge and its address (adjust the values if you change
`REVIEWER_BRIDGE` or `REVIEWER_IP`), e.g.:
```sh
iptables -N DOCKER-USER 2>/dev/null || true   # Docker creates the chain only when it starts; it keeps an existing one
iptables -I DOCKER-USER -d 169.254.169.254 -j DROP
iptables -I DOCKER-USER -i br-reviewer -s 172.30.0.10 -d 169.254.169.254 -j RETURN   # inserted above the DROP
```
These rules do not survive a reboot: load them from a oneshot unit (`RemainAfterExit=yes`, a script with `set -e`)
that runs before Docker, and make `docker.service` require it (`Requires=` and `After=` in a drop-in), so no
container starts when loading fails. The example is for Docker's iptables backend and IPv4; with IPv6 on the bridges
block the IPv6 metadata endpoint (`fd00:ec2::254`) the same way with `ip6tables`.

Bedrock with an access key (hosts without an instance role): create an access key for an IAM user that may only call `bedrock:InvokeModel` on the review
models (ideally limited to this host's IP) and stream it into the container, so the secret is never shown:
```sh
aws iam create-access-key --user-name <user> --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text \
  | ssh <host> 'docker exec -i reviewer /usr/local/lib/reviewer/set-aws-credentials'
./agentctl reviewer exec pr-review doctor --deep               # tools, logins, one live call per model
```
Rotate the key by creating a new one the same way and deleting the old one in IAM.

Private Python packages (AWS CodeArtifact): remote reviews of trusted clients install the branch's
requirements before its checks, with uv. Set `CODEARTIFACT_DOMAIN`, `CODEARTIFACT_OWNER`,
`CODEARTIFACT_REPOSITORY` (and `CODEARTIFACT_REGION`) in `reviewer/reviewer.env`, then
`./agentctl reviewer up -d`. `run-reviewer` then runs `reviewer/bin/refresh-codeartifact` at start and every
6 hours: it gets a token with the container's AWS identity (it needs `codeartifact:GetAuthorizationToken`,
`sts:GetServiceBearerToken` and `codeartifact:ReadFromRepository`) and writes the repository as a uv index to
`~/.config/uv/uv.toml` (mode 600). The checks of a trusted branch run with the same access, so they can read
that token, as they can already use the instance role.

Reviews run the repository's lint and tests inside this container, with access to its logins. Review
only branches you trust until the checks run under a separate user (planned with remote reviews).
