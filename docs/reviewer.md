# Reviewer (pr-review)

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

Reviews requested on GitHub: a comment that holds exactly `/pr-review` on a pull request can ask this container for
a review, which is answered with one short comment from the account of its `gh` login. This is off by default.
`run-reviewer` starts pr-review's watcher (`pr-review github watch`) while `~/.config/pr-review/github.json` in the
`reviewer-home` volume has `"enabled": true`. While no watcher runs it looks at that file every minute; a running
watcher is not stopped by a change to it (see below). The fields, who may ask, the limits and the order of a careful rollout (a pilot repository with
`"models": false` and `"publish": false` first) are described in pr-review's
[`docs/github-manual.md`](https://github.com/JakubCzech/pr-review/blob/main/docs/github-manual.md). To turn it on:
```sh
# when no review runs: a pr-review that has the command, and the current run-reviewer of this checkout
./agentctl reviewer exec /usr/local/lib/reviewer/install-pr-review
./agentctl reviewer restart
# github.json: the configuration, written on the host first
docker exec -i reviewer sh -c 'umask 077; mkdir -p ~/.config/pr-review && cat > ~/.config/pr-review/github.json' < github.json
docker logs --since 5m reviewer                              # says why the watcher ended, if it did
./agentctl reviewer exec pr-review github status             # "Aktywne od: ..." once it runs
```
The watcher reads its configuration when it starts. After a change, `"enabled": false` included, end it, and it is
started again within a minute if it is still enabled:
```sh
docker exec reviewer pkill -TERM -f 'pr_review github'
```
`./agentctl reviewer exec pr-review github pause` stops it at once, until `resume`. Ending the watcher or restarting
the container interrupts a requested review, which is then answered `Incomplete`.

A requested review whose diff is larger than `GITHUB_REVIEW_MAX_DIFF_BYTES` is answered `Incomplete` as well. The
default is 400000 bytes; set another value in `reviewer/reviewer.env` and apply it with `./agentctl reviewer up -d`
when no review runs. `run-reviewer` gives the value to the watcher alone, as pr-review's `PR_REVIEW_MAX_DIFF_BYTES`,
so the reviews that agents send before a push keep pr-review's own limit. Every pr-review that has the `github`
command reads that variable. A value that is not a whole number above 0 is reported in the container's log and
replaced by the default.

Grok's sandbox: pr-review runs Grok with `--sandbox read-only`, which starts itself through bubblewrap and refuses
to run without it. Codex runs its commands through bubblewrap too. Bubblewrap mounts inside a user namespace, so
this container, unlike the agents, gets `seccomp/reviewer.json` (Docker's default profile plus `clone`, `unshare`,
`mount`, `umount2` and `pivot_root`) and runs without the `docker-default` AppArmor profile. It still has no
capabilities, no root and `no-new-privileges`, but more of the host kernel is reachable from code under review than
with Docker's defaults.

The host's AppArmor has to keep those mounts to `/usr/bin/bwrap`, which takes two settings and a loaded profile.
Check them on the host before creating the container:
```sh
sysctl kernel.apparmor_restrict_unprivileged_userns kernel.apparmor_restrict_unprivileged_unconfined   # both 1
sudo grep -E '^(bwrap|unpriv_bwrap) ' /sys/kernel/security/apparmor/profiles   # both, (enforce)
```
- `..._userns` refuses an unconfined process the use of a user namespace, and `..._unconfined` keeps it from moving
  itself to a profile that has one. `run-reviewer` refuses to start unless both are 1. Ubuntu 26.04 sets both;
  24.04 leaves the second at 0. They apply to the whole host, so check what else runs there, then:
  ```sh
  printf 'kernel.apparmor_restrict_unprivileged_%s = 1\n' userns unconfined | sudo tee /etc/sysctl.d/60-reviewer.conf
  sudo sysctl --system
  ```
- Without the `bwrap-userns-restrict` profile bubblewrap is refused too: the container starts, but logs a warning,
  and Grok does not review. Ubuntu 26.04 ships it in its `apparmor` package. On 24.04 it comes with
  `apparmor-profiles`, not enabled:
  ```sh
  sudo apt install apparmor-profiles
  sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
  sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
  ```

A host without these AppArmor settings (another distribution, an older kernel) cannot run this reviewer.

Docker cannot give bubblewrap alone a wider profile instead: under `no-new-privileges` a process in a confined
container cannot move to one. After a recreate, check that the sandbox starts and an ordinary process is refused
(through `sh`: a program `docker exec` starts directly stays unconfined, so bwrap would not get its profile):
```sh
docker exec reviewer sh -c 'bwrap --ro-bind / / --dev-bind /dev /dev true' && echo ok
docker exec reviewer sh -c 'unshare --user --map-root-user --mount true'   # Operation not permitted
docker exec -w /tmp reviewer grok -p 'Reply with exactly: OK' --sandbox read-only --max-turns 1
```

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
only branches you trust until the checks run under a separate user. That user stays blocked on the
pr-review repository: this image can add a uid, and only pr-review can drop to it before the test
command. Adding the user here would not change the check.
