# Release notes

## v2027.01.02 · T3 thread reviews (candidate)

The [review workflow](review.md) uses T3 delegation and the instance's existing providers.
The author checks the verdict in T3. The stack no longer wraps Git. The thread that opens a PR
waits for Codex and Cursor Bugbot on the latest commit and skips Copilot. The release removes
the separate review container, its dashboard, the GitHub comment watcher and their panel controls.
Incoming GitHub review requests still use `pr-review-requested`.

The optional [Harmony reports skill](harmony-reports.md) brings three Control Tower workflows
into T3. Restart the instance to discover it. The upgrade creates no scheduled tasks, moves no
historical data and leaves the existing Control Tower jobs running.
On a running T3 0.1.18 instance, open **Użycie modeli** and switch between **Tokeny i koszty**
and **Praca w T3** to verify the seven-day [usage summary](panel.md#model-usage) after the
panel restart.

### Before pulling on an existing host

1. Schedule a maintenance window across **all** instances. Finish agent tasks and panel jobs,
   then stop the panel with `systemctl --user stop agents-panel`. Keep the old deployment commit,
   image and a private backup of the panel state (default `~/.local/state/agents-panel`).
   Pulling changes the live `bin/`, `skills/` and `rules/` mounts before any container is recreated.
2. Check any custom `RULES_DIR`, repository instructions and scheduled tasks for old review commands.
   In checkouts where an operator separately installed the old pre-push hook, inspect
   `pr-review hook status` with the old client. Use `pr-review hook uninstall` for that managed
   hook only. Preserve project hooks. An existing hook that invokes the old client can still block Git.
3. If this host runs the separate reviewer, let active reviews finish. From the **old checkout**,
   run `./agentctl reviewer down` without `-v`. Keep the `reviewer-home` volume and ignored
   `reviewer/reviewer.env` for rollback. The new checkout cannot manage the service.
   Disable any external job that restarts it. No service is stopped by a Git update alone.
4. Check for local directories at the new `t3-review` skill paths listed in
   [instance management](instances.md#agent-rules). Move conflicting copies aside. Startup replaces
   only the old stack-managed `pr-review` symlinks during migration. Keep the optional incoming
   review skill linked to the stack if using its webhook.

### Upgrade and verify

1. Fast-forward the clean deployment checkout on `main` after merge. Update any custom shared rules
   to match [the new instructions](../rules/AGENTS.md). Rebuild and recreate the first instance
   with `./agentctl <name> up -d --build --force-recreate`, then recreate the others with
   `./agentctl <name> up -d --force-recreate`. Projects and logins stay on their volumes.
2. Start the panel with `systemctl --user start agents-panel` and reload open tabs. Confirm the
   panel lists only T3 instances. Queued jobs for the retired service are cancelled, and their
   previous notification links still resolve. Check the disk alert and saved-image restore controls.
3. In a fresh session run `bash -lc 'command -v git && review-context --help'` and
   `/usr/local/lib/agents/review-context --help`. The stock image resolves Git to `/usr/bin/git`.
   Ask T3 to review a committed test branch without pushing. Verify that
   a separate child reports the correct head and target and that the parent reports the verdict.
4. Retire access reserved for the old service, including its SSH forced commands, firewall exceptions,
   dashboard exposure and dedicated permissions. Keep restrictions on instance metadata. Preserve
   unrelated accounts and project configuration. Nothing in this release edits logins or Git settings.

### Rollback

Stop the panel and finish agent work. Restore the previous deployment commit, image, panel state
and custom rules. Recreate the instances to relink the previous skill. Restore any retired access
and managed review hooks required by the old deployment, then recreate the reviewer against its
retained volume if it was in use. Restart the old panel. Restoring an image alone leaves the new
bind mounts in place.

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
