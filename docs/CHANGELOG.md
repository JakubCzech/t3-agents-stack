# Changelog

## Unreleased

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
