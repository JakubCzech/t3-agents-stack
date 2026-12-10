# Extra CA certificates (none by default)

`compose.yml` mounts `EXTRA_CA_DIR` (default: this directory) read-only into every agents container as
`/etc/agents-ca`, for private services with their own certificate authority (e.g. the Control Tower MCP server).
The agents' tools trust the certificates in `ca.pem` there in addition to the system ones:

- Node tools (Claude Code, Copilot CLI, T3) through `NODE_EXTRA_CA_CERTS=/etc/agents-ca/ca.pem`;
- everything that reads the system store through `SSL_CERT_DIR=/etc/ssl/certs:/etc/agents-ca` (system directory
  first): Grok and Codex read every certificate file there (Antigravity CLI should too, untested), OpenSSL clients (curl, git, Python) only files named
  after the certificate's subject hash (`<hash>.0`).

`ca.pem` here is empty, so nothing is added. To add CAs (PEM, public certificates only, never keys; check each
fingerprint over a trusted channel first), point `EXTRA_CA_DIR` in `instances/<name>.env` at a directory with:

- `ca.pem`: all of them, for Node;
- each CA in a file of its own (with one CA, `ca.pem` is that file) and the hash links next to them, which
  `openssl rehash <dir>` creates (rerun it after every change);

then `./agentctl <name> up -d --force-recreate`.
