# Changelog

## Unreleased

- Show seven UTC days of token counts and estimated API costs by provider and model in the
  instance panel. Mark incomplete data and leave unpriced amounts unknown. Show finished T3
  runs, elapsed time, retained tool steps and subagent counts in a separate view.
- Add Harmony fleet reviews, demo result analysis and multi-model operational audits to T3.
  Keep alert flags and report history in the instance's project volume.
- Move pre-push review to a fresh T3 child thread. The agent checks the verdict. Git runs normally
  with the project's hooks.
- Have the thread that opens a PR wait for Codex and Cursor Bugbot on the current commit. Skip Copilot.
- Replace the remote review client with `review-context` for local history scanning, commit IDs
  and private authorship markers. Keep agent signatures out of commit messages.
- Retire the separate review container, its installer, dashboard, comment watcher and panel controls.
  [Migrate an existing deployment before updating](release-notes.md).
- Show service and update problems at the top of the panel. Add active task search, filters,
  elapsed time since submission and 24-hour and 7-day resource charts.
- Pin T3 0.1.18, Claude Code 2.1.358, Codex 0.180.0, Grok 1.0.116, Copilot CLI 1.0.129,
  Antigravity CLI 1.6.4, uv 0.13.15, yq 4.55.1 and AWS CLI 2.44.0.
- Add the `pr-review-requested` skill: a multi-model review of a pull request that waits for the user's review,
  by hand or from a T3 webhook task. It drafts comments and posts nothing.
- Add `AGENTS.md` for this repository, a browser check for visible UI changes, and Claude managed
  deny rules for `.env` files.
- Send one Web Push when VPS disk usage crosses `AGENTS_DISK_ALERT`, and let the panel recreate
  one instance from its saved rollback image.

## 2026-12-14

- The panel and its installed PWA use the VPS hostname or a display name set with `AGENTS_PANEL_NAME`.
- The panel shows used and available disk space on the VPS filesystem containing the checkout,
  with one hour of usage history.
- T3 updates can wait for idle agents and be cancelled while queued. A fresh activity check
  before recreation catches work submitted during a build.
- The panel displays installed and available T3 versions, Git revisions and recent changes on main.
- CPU and RAM charts cover the last hour per instance. Failed updates include a container identity
  and HTTP readiness check when the target can be inspected.
- An optional Web Push sender delivers terminal update results to subscribed devices. Tapping the
  notification opens that job in the authenticated panel.
- The root README now leads to setup, operations, upgrade and release documentation in this directory.

- Instance creation reserves the name and port under a lock, validates the configuration and
  publishes it after creating the project directory. Listing and pairing use the same port parser.
- A stalled status or update request releases the panel controls after 12 seconds. The open
  confirmation dialog can retry an update using the original job ID. [Audit and tests](CODE_REVIEW.md)

## 2026-12-13

- Added the host-side VPN operations panel, activity sampling and serialized per-service updates.
  [PR #24](https://github.com/JakubCzech/t3-agents-stack/pull/24) · [f8e54ac6](https://github.com/JakubCzech/t3-agents-stack/commit/f8e54ac69ced8a075aa2871d2763d576c99e6979)
- Added the iPhone Home Screen app, direct HTTPS and offline launch recovery.
  [PR #25](https://github.com/JakubCzech/t3-agents-stack/pull/25) · [bb1638dd](https://github.com/JakubCzech/t3-agents-stack/commit/bb1638dd9674778878030f2bbad12fc815e01b44)

## Earlier changes

- Startup stops before launching T3 if the shared agent rules are missing, unreadable or cannot be linked. Compose retries startup under the configured restart policy. [8e5aa572](https://github.com/JakubCzech/t3-agents-stack/commit/8e5aa572ba7d5c19243fa796bcf2d3180187a2ef)
