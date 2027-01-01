# Updating T3 Code and the agent CLIs

Requires `docker`, `git` and `jq` on the host. All instances share one image (`agents:latest`). Versions are pinned as defaults in
`compose.yml` (`T3_VERSION`, `CLAUDE_CODE_VERSION`, `CODEX_VERSION`, `GROK_VERSION`, `COPILOT_VERSION`,
`AGY_VERSION` with `AGY_BUILD` and `AGY_SHA512`).
Do not override versions in `instances/*.env`: the image tag is shared, so the last build would win.

Logins, GitHub keys, T3 state/pairings live in the `agents-<name>-home` volumes and projects in
`/home/dev/projects/<name>`, so they survive an update. Running agent sessions are interrupted
(~1 min downtime per instance).

## 1. Check for updates
```sh
cd ~/agents
grep -E '_VERSION:-' compose.yml
docker run --rm node:lts-bookworm-slim sh -c \
  'for p in t3 @anthropic-ai/claude-code @openai/codex @xai-official/grok @github/copilot; do echo "$p $(npm view $p version)"; done'
# Antigravity CLI: Google's update manifest (the one its install script reads) gives version, URL and SHA-512.
# Its url must end in .../<version>-<build>/linux-x64/cli_linux_x64.tar.gz (the path the Dockerfile builds):
# <version> is AGY_VERSION, <build> AGY_BUILD. Its sha512 (128 hex digits) is that file's: AGY_SHA512.
# Any other URL shape means the release layout changed: update the Dockerfile's download line too.
curl -fsSL https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_amd64.json
```
Before bumping, skim the release notes:
- T3 Code: https://github.com/pingdotgg/t3code/releases
- Claude Code: https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md
- Codex: https://github.com/openai/codex/releases
- Grok: `@xai-official/grok` on npm (check the scope: look-alike packages exist)
- Copilot CLI: https://github.com/github/copilot-cli/releases (`@github/copilot` on npm)
- Antigravity CLI: `agy changelog` in a running instance, or https://antigravity.google/docs/cli

When an agent CLI version changes, check the shared rules and both review skills for stale model IDs,
flags and commands. After a T3 bump, verify [review delegation](docs/review.md) and confirm
`panel/activity.py` still matches the projection tables it reads. For deployments with the standalone
reviewer, follow the [migration steps](docs/release-notes.md) before updating the checkout.

Toolchain (bump less often; versions and SHA-256 sums are build args in `compose.yml`):
```sh
# Version args take the bare number (X.Y.Z); the Dockerfile adds any "v" prefix itself.
gh api repos/astral-sh/uv/releases/latest --jq '.tag_name | ltrimstr("v")'       # UV_VERSION
gh api repos/rhysd/actionlint/releases/latest --jq '.tag_name | ltrimstr("v")'   # ACTIONLINT_VERSION
gh api repos/mikefarah/yq/releases/latest --jq '.tag_name | ltrimstr("v")'       # YQ_VERSION
gh api 'repos/aws/aws-cli/tags?per_page=30' --jq '[.[].name|select(startswith("2."))][0]'   # AWSCLI_VERSION
docker run --rm node:lts-bookworm-slim npm view bun version                       # BUN_VERSION
docker run --rm agents:latest pip index versions pre-commit                       # PRE_COMMIT_VERSION
docker run --rm agents:latest pip index versions pylint                           # PYLINT_VERSION
```
New checksums (never copy them from anywhere but the official release):
```sh
V=X.Y.Z   # bare version number
gh release download "v$V" -R rhysd/actionlint -p "actionlint_${V}_checksums.txt" -O - | grep linux_amd64.tar.gz
gh release download "v$V" -R mikefarah/yq -p checksums -O - | awk '$1=="yq_linux_amd64"{print $19}'   # SHA-256 column
# AWS CLI: download to a file first, so a failed download cannot produce a checksum
curl -fsSL -o /tmp/awscli.zip "https://awscli.amazonaws.com/awscli-exe-linux-x86_64-$V.zip" && sha256sum /tmp/awscli.zip
```
`PYTHON_VERSION` is the default `python3`/`pip` (managed by uv); projects need >=3.13.
The image is amd64-only (downloaded binaries are x86_64).

## 2. Bump versions
Edit the build argument defaults in `compose.yml` and the corresponding standalone defaults in `Dockerfile`. Check the current values in those files before selecting a release.
Before rebuilding, run `tests/run.sh` to run the same checks as CI. It uses Bash, Git, ShellCheck,
Python 3, Node.js 18.1 or later, OpenSSL 1.1.1 or later (for the temporary HTTPS test certificate) and util-linux
(`flock` and `setsid`) on Linux.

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
./agentctl work exec sh -ec 't3 --version; claude --version; codex --version; grok --version; copilot --version; agy --version
  python3 --version; pip3 --version; uv --version; bun --version; pre-commit --version
  shellcheck --version; actionlint -version; yq --version; aws --version
  python3 -c "import sys; assert sys.version_info >= (3, 13), sys.version"
  test "$(pip3 --version)" = "$(python3 -m pip --version)"
  case "$(uv tool dir)" in /home/dev/*) ;; *) echo "uv tool dir outside home" >&2; exit 1;; esac'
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

### After an operations panel update

The panel preserves the previously running agent image under a per-instance tag. If its readiness probe fails or the job is interrupted, inspect the affected instance. The worker does not automatically roll it back. To recreate only the instance named `work` using its saved image, run on the host:

```sh
docker image inspect arendai-rollback/agents-work:previous --format '{{.Id}}'
IMAGE=arendai-rollback/agents-work:previous ./agentctl work up -d --no-build --pull never --force-recreate --no-deps --wait agents
./agentctl work ps
```

This one invocation overrides the image for that instance and leaves the shared tag and deployment checkout intact. Subsequent recreations use the configured image again. Shared bind mounts still use the host checkout. If the deployed configuration also needs reverting, land a reviewed revert on the deployment branch before the next panel update. The panel requires a clean `main`.

### After the manual image backup in step 3

```sh
git checkout HEAD~1 -- compose.yml        # or revert the version bump
docker tag agents:prev agents:latest
./agentctl <name> up -d                    # for every instance
```
Remove the rollback image once the new one has run fine for a while: `docker image rm agents:prev`.

## Housekeeping
- Old T3 runtimes accumulate in each volume (`~/.t3/runtime/versions`); `t3 doctor` can repair/clean the data dir.
- Reclaim build cache and dangling images: `docker builder prune -f && docker image prune -f`.
