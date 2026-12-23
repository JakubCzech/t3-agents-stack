# T3 instances

Run these commands from the deployment checkout on the Docker host.

## Usage
```sh
./agentctl list
./agentctl work ps
./agentctl work logs -f
./agentctl work exec claude           # or, from zsh: agents claude / agents @work claude
./agentctl work pair minis            # T3 pairing token (5 min) with the published address (BIND_IP:T3_PORT)
```

## New instance

Choose an unused decimal port in the range 1–65535 and an instance name other than `list`, `new` or `reviewer`. Concurrent `agentctl new` commands reserve names and configured numeric ports under the same lock. The command publishes the settings after creating the project directory.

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
Open `http://10.8.0.1:<port>` over the VPN and pair with `./agentctl <name> pair`.

Grok in T3 is the **Grok Build** provider (driver `cursor`, built into T3; it does not use the `grok` CLI).
It is off by default and the mobile app cannot toggle it, so enable it on the server, then sign in from the app:
```sh
./agentctl <name> exec sh -c 'printf "%s\n" "{\"providerInstances\":{\"cursor\":{\"driver\":\"cursor\",\"enabled\":true}}}" > ~/.t3/userdata/settings.json'
docker restart agents-<name>
```
The 0.1.14 setup guide recorded the plain "Grok" entry as disabled. This stack pins 0.1.17.
Inside a new instance create its GitHub key once:
`ssh-keygen -t ed25519 -N "" -C agents-<name>@vps -f ~/.ssh/id_ed25519 && ssh-keyscan -t ed25519 github.com > ~/.ssh/known_hosts`

Antigravity CLI (`agy`) has no login subcommand: the first interactive `agy` prints an authorization URL; open
it, sign in with the Google account and paste the code back. Settings and state live in `~/.gemini` (home volume).
Google's docs keep the token in the OS keyring (Secret Service), which the container does not run; if sign-in
fails with a keyring error, use an API key instead: `{"modelProvider": "gemini"}` in
`~/.gemini/antigravity-cli/settings.json` plus `GEMINI_API_KEY` in the environment. Not tested in this image yet.
Headless use: `agy -p "<prompt>" --model <model>` (`agy models` lists them). It is not a T3 provider.

## Image and development tools

The shared image defaults to `agents:latest`. It includes T3 Code, the agent CLIs, Python 3.13
via uv, pre-commit, pylint, Node, Bun, ShellCheck, actionlint, yq and the AWS CLI.
The [Dockerfile](../Dockerfile) lists the version pins. See the [update guide](../UPDATING.md)
for rebuild and rollback commands.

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
produces a warning and T3 starts. The repository skill `skills/pr-review` is mounted read-only at
`/etc/agents-skills` and linked to `~/.claude/skills/pr-review`, `~/.agents/skills/pr-review` and
`~/.gemini/antigravity-cli/skills/pr-review`. A missing skill file or a directory already at one of those
paths stops T3. Antigravity's loader for that path is the one named in this guide; it has not been executed here.

`skills/pr-review-requested`, for reviews other people request from the user, is linked to
`~/.claude/skills/pr-review-requested` and `~/.agents/skills/pr-review-requested`. If it is missing or cannot be
linked, T3 starts with a warning. The skill can run without a person when a T3 webhook task starts it for a GitHub
`review_requested` event. Use [task-prompt.txt](../skills/pr-review-requested/task-prompt.txt) as the text of that
task. The webhook endpoint and the T3 task itself are not set up by this repository.

`claude/managed-settings.json` is mounted read-only at `/etc/claude-code/managed-settings.json`.
Claude Code reads that managed file in addition to `~/.claude/settings.json`, which stays a normal
writable file. The managed file denies reads of `.env`, `.env.*` and `secrets/**`. A `Read` deny does
not stop a script that opens the file, and Codex, Copilot, Grok and `agy` do not read it. An instance
that has not been recreated yet does not have the skills mount or this managed file. It warns about the
skill and still starts T3; recreate it to pick both up. The shared rules file itself updates on the
next read after `git pull`, before that recreate. A mount that exists without `skills/pr-review/SKILL.md`
stops startup.

`/usr/local/lib/agents` is first on `PATH`, including for `./agentctl <name> exec`, so `bin/git` is ahead of
`/usr/bin/git`. Pushing the current branch runs `pr-review` and continues
only when that command exits 0 and its report ends with `VERDICT: APPROVE`. A push with no branch, a delete,
a tag, or `main`/`master` is refused. Other git commands are unchanged, and `core.hooksPath` is not set.
This is not a sandbox: `/usr/bin/git push` skips the wrapper, and so does a `pr-review` earlier on `PATH`.
During a review-server outage, an operator can allow one push of the current branch by writing one line,
`origin my-branch`, to `~/.config/agents/push-once` inside that instance. The file is removed when the push
starts. Do not put that path in an agent prompt.
Changing the mounts of an existing instance (e.g. this layout replacing the old file mounts) takes one
`./agentctl <name> up -d --force-recreate`; running agent sessions are interrupted.
Check what the agents load: `./agentctl <name> exec grok inspect` lists Grok's rule files.
Copilot CLI runs in a terminal: `./agentctl <name> exec copilot`. The T3 0.1.14 setup guide also describes an ACP agent provider
(driver `acpRegistry`) that recognizes a local `copilot` command; it is not set up here.

### Commit authorship

Install the version of [pr-review](https://github.com/JakubCzech/pr-review/blob/main/docs/review.md)
that supports `record-author` on the [review server](reviewer.md) first, then in each agent instance.
Check with `./agentctl <name> exec pr-review record-author --help` before updating the shared rules.
Restart the GitHub watcher after updating it if you use comment-triggered reviews.

The shared rules tell agents to omit AI signatures and retain human co-authors. After a successful
commit the agent runs, for example, `pr-review record-author claude`. Each family gets a private
marker for the full commit ID under the common Git directory. SSH reviews send the matching markers
to the reviewer, where trusted clients can contribute to judge selection. A regular push carries
only the Git history. A fresh clone or a rewritten commit needs its own markers.

- [Claude Code](https://code.claude.com/docs/en/settings-reference#attribution) gets an empty commit
  attribution and no session link from managed settings. Pull request text keeps its own setting.
- For [Codex](https://github.com/openai/codex/pull/34769), turn off attribution in the Codex account
  or workspace settings and start a new session. The workspace policy also covers pull requests.
  The stack cannot change this account setting through `config.toml`.
- [Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference)
  gets `includeCoAuthoredBy: false` on startup if its settings file is missing. Existing files and
  symlinks are preserved. For an existing profile, set this key to `false` in `~/.copilot/settings.json`
  or run `./agentctl <name> exec copilot config --global includeCoAuthoredBy false` (the CLI reformats
  the file and may remove comments). Repository settings can override the user setting.
- Grok and Antigravity rely on the shared instructions. Git itself passes commit messages through
  unchanged. Check the first new commit with `git log -1 --format=%B` after switching providers.

## Private package index
Every instance mounts `PACKAGE_INDEX_DIR` (default `./package-index`, empty: PyPI) read-only as
`/etc/package-index`, where pip and uv look for their system configuration (`XDG_CONFIG_DIRS`). A host job
writes `pip/pip.conf` and `uv/uv.toml` there (the index, with a short-lived token in its URL) and renews them
in place, so no restart is needed after the first `./agentctl <name> up -d --force-recreate`.
Details: [package-index/README.md](../package-index/README.md). Agents never get the credentials that mint the token.

## Private CAs
Services with their own certificate authority (e.g. an MCP server on the VPN) need it trusted by every tool.
Every instance mounts `EXTRA_CA_DIR` (default `./extra-ca`, an empty `ca.pem`) read-only as `/etc/agents-ca`;
Node tools add `ca.pem` through `NODE_EXTRA_CA_CERTS`, the others find it through
`SSL_CERT_DIR=/etc/ssl/certs:/etc/agents-ca` (OpenSSL clients need the hash links of `openssl rehash <dir>`).
Details: [extra-ca/README.md](../extra-ca/README.md).
