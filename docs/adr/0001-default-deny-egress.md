# Default-deny egress

Status: proposed. This note does not install a firewall, a proxy or a Compose `internal` network. Packets are unchanged.

## Context

Each agent container runs as `dev` with CLI logins and a GitHub SSH key in its home volume. Compose attaches the container to a normal Docker network. The only packet filter written in this repository is the example that drops the instance-metadata addresses `169.254.169.254` and `fd00:ec2::254` for the reviewer. An allowlisted HTTPS host has been used as an exfiltration sink in published agent evaluations, so a prompt that says not to upload secrets is not the control.

A wrong allowlist breaks the product. Customer repositories' tests call hosts this image cannot know. The extra CA mount trusts certificates; it is not an allowlist, and a stdio MCP server started inside the container runs as `dev` next to the GitHub key.

## Decision

Do not ship a proxy or a default-deny rule in this change. Record the categories that a later allowlist has to decide, and which names are already pinned by this repository. Hosts below that are not fetched from a CLI's own documentation are candidates, not a filter to copy into `iptables`.

| Category | What has to be allowed | Where this repo already names it |
| --- | --- | --- |
| Git and GitHub | `github.com`, `ssh.github.com`, `api.github.com`, and the release and codeload hosts `git` and `gh` use | Agent rules and the reviewer SSH setup |
| Package indexes | `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org`, and any private index an operator mounts | `package-index/README.md`; the default directory has no token |
| Container base and tools | `ghcr.io` for the uv image, the Antigravity download host in `UPDATING.md` | `Dockerfile`, `UPDATING.md` |
| Model APIs | The endpoints of Claude Code, Codex, the Grok CLI, Copilot CLI and `agy` at the pinned versions | Not captured here. Read each CLI's own docs at the next bump before writing a rule. |
| Reviewer AWS | `sts` and CodeArtifact in the configured region, for the reviewer container only | `docs/reviewer.md` |
| Panel push, on the host | `*.push.apple.com`, `fcm.googleapis.com`, `updates.push.services.mozilla.com` | `panel/push.py`. This is the host, not the agent network. |
| Denied | Instance metadata, as in the existing reviewer example | `docs/reviewer.md` |
| Per instance | Extra hosts that one customer's tests call | Not in git. A later design needs an operator list, not one global list. |

## Consequences

Operators who add a firewall before this list is checked will break logins, package installs or reviews. The git push wrapper, the read-only rules mount and the Claude dotenv deny do not limit egress. A proxy remains a separate project.
