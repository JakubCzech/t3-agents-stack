# Package index configuration (empty by default)

`compose.yml` mounts `PACKAGE_INDEX_DIR` (default: this directory) read-only into every agents container as
`/etc/package-index`, with `XDG_CONFIG_DIRS=/etc/package-index:/etc/xdg`: pip reads `pip/pip.conf` and uv reads
`uv/uv.toml` from there as their system configuration (a user's own configuration still takes precedence).

This directory holds neither, so pip and uv use PyPI. To use a private index, point `PACKAGE_INDEX_DIR` in
`instances/<name>.env` at a directory a host job keeps current (e.g. `/var/lib/agents-package-index`, written
by `agents-package-index` on the AWS agents host, with a short-lived token in the index URL), then
`./agentctl <name> up -d --force-recreate`. Never put a token in this repository.
