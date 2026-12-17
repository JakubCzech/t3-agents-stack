# Release notes

## Unreleased

This change pins the current agent CLIs and toolchain, moves the review procedure into a skill, runs `pr-review` before `git push` inside an instance, and adds a disk alert plus a one-instance image restore to the panel.

### Upgrade an existing host

1. Finish or cancel panel jobs. Stop the panel with `systemctl --user stop agents-panel`. Back up its state directory under the same account with owner-only permissions. The default is `~/.local/state/agents-panel`. Keep that copy for the rollback below.
   With a reviewer on the host, also check the two AppArmor settings and the `bwrap-userns-restrict` profile now, as described under *Grok's sandbox* in [the reviewer guide](reviewer.md). Its new security options rely on them, and it refuses to start when a setting is 0 or missing. Set them as described there first, or leave the checkout where it is.
2. In the clean deployment checkout, fast-forward `main` after this change is merged.
3. Rebuild the shared image and recreate each instance so the new mounts and `PATH` are applied: `./agentctl <name> up -d --build` for the first, then `./agentctl <name> up -d` for the others. Running sessions stop. Logins and projects stay on their volumes. An instance that restarts before that recreate warns and still starts. Until then it does not get the review skill or the managed deny file, and the shortened rules file is already what a new session reads. A directory already at `~/.claude/skills/pr-review` (or the Codex or Antigravity path) stops that start until it is moved aside.
   If `pr-review-requested` was copied into the home volume by hand, move the directories `~/.agents/skills/pr-review-requested` and `~/.claude/skills/pr-review-requested` aside before the recreate (a link there is replaced). A directory left there keeps the old copy in use, with a warning in the log.
   Recreate the reviewer too, when no review runs: `./agentctl reviewer up -d`, then the three checks under *Grok's sandbox* in [the reviewer guide](reviewer.md) before sending it reviews.
4. Start the panel. To change the disk alert, set `AGENTS_DISK_ALERT` in the service environment (default 90, `0` disables the push). Subscribed phones keep their existing VAPID key.
5. From inside a test instance, push a feature branch and confirm `pr-review` runs before the push. On the phone, confirm **Przywróć obraz** stays disabled until a rollback tag exists.

### Rollback

The panel button restores one container image and leaves the checkout and `agents:latest` alone. To return the panel service itself, restore the previous deployment commit and state backup as in the 2026-12-14 notes below.

## v2026.12.14 · Panel operations

The previously untagged main revision is [573812f](https://github.com/JakubCzech/t3-agents-stack/commit/573812fe39d6d2428f22cf274678f0b7c97299c7). Tag that commit `v2026.12.14`. It extends the VPN panel from PRs 24 and 25: operators can leave a T3 update waiting on the host, compare deployed and available builds, inspect an hour of resource usage, and opt into job notifications. Existing HTTP clients can still submit an immediate update.

### Upgrade an existing host

1. Check the update history and wait for any active deployment to finish. Stop the panel with
   `systemctl --user stop agents-panel`. Back up its state directory under the same account with
   owner-only permissions. The default is `~/.local/state/agents-panel`. Include the entire SQLite
   state and retain the current deployment commit for rollback.
2. In the clean deployment checkout, run `git switch main` and `git pull --ff-only` after the PR
   is merged. Start the existing unit with `systemctl --user start agents-panel`. The first start
   migrates previous jobs as immediate updates and retains their history. Waiting jobs survive a
   subsequent panel restart. Running jobs are marked interrupted for operator inspection.
3. For push, complete the [optional host and phone setup](panel.md#update-notifications).
   For the image revision label, deploy one T3 instance from the updated panel when convenient.
   Other instances continue using their current image.

### Acceptance checks

On first launch, verify the environment name in the page header and available space under
**Dysk VPS**. The name defaults to the VPS hostname. Set `AGENTS_PANEL_NAME` in the panel
service for a custom label. The updated Basic authentication realm may prompt for the existing
panel credentials again. Disk history starts with the first sample after upgrade.

Open the panel over VPN. Confirm container state and CPU/RAM readings. Allow two minutes for a
chart segment and up to five minutes for the main comparison. Submit a deferred update on a test
instance with an active task, cancel it and confirm the container ID is unchanged. For the next
test update, allow the queue to finish and open its notification from a subscribed iPhone.

### Rollback

Finish any active job, stop the panel, and keep a separate copy of the current state. Restore the
deployment account's local `main` branch to the saved commit and keep that branch checked out.
Restore the service override and pre-upgrade state backup before starting the older panel. Its
queue cannot insert new requests into the migrated schema and would treat a queued idle-only
request as an immediate update.
Jobs created after that backup are present only in the saved newer state. Rolling back an individual
container image is a separate operation. [Rollback after a panel update](panel.md#recover-a-t3-instance)

## Previous release · iPhone Home Screen panel

The main revision of 2026-12-13 introduced standalone launch from the web manifest and direct HTTPS. [PR #25](https://github.com/JakubCzech/t3-agents-stack/pull/25) · [bb1638dd](https://github.com/JakubCzech/t3-agents-stack/commit/bb1638dd9674778878030f2bbad12fc815e01b44)

### Upgrade verification

From Safari on an iPhone connected to the VPN, open the panel over HTTPS using a certificate trusted for the VPN IP. Install it on the Home Screen, check the icon, launch it as a standalone app and sign in. The default HTTP service does not exercise the service-worker path. [iPhone setup](panel.md#install-on-iphone) · [Change history](CHANGELOG.md)
