# Updating T3 Code and the agent CLIs

All instances share one image (`agents:latest`). Versions are pinned as defaults in
`compose.yml` (`T3_VERSION`, `CLAUDE_CODE_VERSION`, `CODEX_VERSION`, `GROK_VERSION`).
Do not override versions in `instances/*.env`: the image tag is shared, so the last build would win.

Logins, GitHub keys, T3 state/pairings live in the `agents-<name>-home` volumes and projects in
`/home/dev/projects/<name>`, so they survive an update. Running agent sessions are interrupted
(~1 min downtime per instance).

## 1. Check for updates
```sh
cd ~/agents
grep -E '_VERSION:-' compose.yml
docker run --rm node:lts-bookworm-slim sh -c \
  'for p in t3 @anthropic-ai/claude-code @openai/codex @xai-official/grok; do echo "$p $(npm view $p version)"; done'
```
Before bumping, skim the release notes:
- T3 Code: https://github.com/pingdotgg/t3code/releases
- Claude Code: https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md
- Codex: https://github.com/openai/codex/releases
- Grok: `@xai-official/grok` on npm (check the scope: look-alike packages exist)

Toolchain (bump less often; versions and SHA-256 sums are build args in `compose.yml`):
```sh
gh api repos/astral-sh/uv/releases/latest --jq .tag_name          # UV_VERSION
gh api repos/rhysd/actionlint/releases/latest --jq .tag_name      # ACTIONLINT_VERSION
gh api repos/mikefarah/yq/releases/latest --jq .tag_name          # YQ_VERSION
gh api 'repos/aws/aws-cli/tags?per_page=30' --jq '[.[].name|select(startswith("2."))][0]'   # AWSCLI_VERSION
docker run --rm node:lts-bookworm-slim npm view bun version       # BUN_VERSION
docker run --rm agents:latest uv pip index versions pre-commit 2>/dev/null || pip index versions pre-commit   # PRE_COMMIT_VERSION
```
New checksums (never copy them from anywhere but the official release):
```sh
gh release download vX.Y.Z -R rhysd/actionlint -p 'actionlint_X.Y.Z_checksums.txt' -O - | grep linux_amd64.tar.gz
gh release download vX.Y.Z -R mikefarah/yq -p checksums -O - | awk '$1=="yq_linux_amd64"{print $19}'   # SHA-256 column
curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64-X.Y.Z.zip | sha256sum
```
`PYTHON_VERSION` is the default `python3` (managed by uv); projects need >=3.13.

## 2. Bump versions
Edit the defaults in `compose.yml`, e.g. `T3_VERSION:-0.1.14`.

## 3. Keep the current image for rollback
```sh
docker tag agents:latest agents:prev
```

## 4. Rebuild and recreate every instance
```sh
./agentctl work up -d --build --pull always     # builds agents:latest with a fresh base image
./agentctl list                                    # then for each other instance:
./agentctl <name> up -d                            # recreate on the new image
```
On first start T3 downloads its runtime for the new version into the volume (10-30 s).

## 5. Verify (per instance)
```sh
./agentctl work exec sh -c 't3 --version; claude --version; codex --version; grok --version; python3 --version; uv --version; bun --version; pre-commit --version; aws --version'
./agentctl work exec claude auth status | grep loggedIn
./agentctl work exec codex login status
./agentctl work exec ssh -T git@github.com
curl -s -o /dev/null -w '%{http_code}\n' http://10.8.0.1:3773/       # expect 200 (port from instances/<name>.env)
./agentctl work exec t3 auth session list | grep client           # paired devices still listed
```

## 6. Commit
```sh
git commit -am "Update T3 to x.y.z, Grok to x.y.z"
```

## Rollback
```sh
git checkout HEAD~1 -- compose.yml        # or revert the version bump
docker tag agents:prev agents:latest
./agentctl <name> up -d                    # for every instance
```
Remove the rollback image once the new one has run fine for a while: `docker image rm agents:prev`.

## Housekeeping
- Old T3 runtimes accumulate in each volume (`~/.t3/runtime/versions`); `t3 doctor` can repair/clean the data dir.
- Reclaim build cache and dangling images: `docker builder prune -f && docker image prune -f`.
