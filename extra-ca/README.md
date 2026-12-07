# Extra CA certificates (none by default)

`compose.yml` mounts `EXTRA_CA_DIR` (default: this directory) read-only into every agents container as
`/etc/agents-ca`, for private services with their own certificate authority (e.g. the Control Tower MCP server).
The agents' tools trust the certificates in `ca.pem` there in addition to the system ones:

- Node tools (Claude Code, Copilot CLI, T3) through `NODE_EXTRA_CA_CERTS=/etc/agents-ca/ca.pem`;
- tools with their own TLS stack (Grok, Codex) through `SSL_CERT_DIR=/etc/ssl/certs:/etc/agents-ca`, which keeps
  the system directory first.

`ca.pem` here is empty, so nothing is added. To add CAs, point `EXTRA_CA_DIR` in `instances/<name>.env` at a
directory with a `ca.pem` holding them (PEM, public certificates only, never keys), then
`./agentctl <name> up -d --force-recreate`. Check each CA's fingerprint over a trusted channel before adding it.
