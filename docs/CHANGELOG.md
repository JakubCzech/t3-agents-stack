# Changelog

## Unreleased

- T3 updates can wait for idle agents and be cancelled while queued. A fresh activity check
  before recreation catches work submitted during a build.
- The panel displays installed and available T3 versions, Git revisions and recent changes on main.
- CPU and RAM charts cover the last hour per instance. Failed updates include a container identity
  and HTTP readiness check when the target can be inspected.
- An optional Web Push sender delivers terminal update results to subscribed devices. Tapping the
  notification opens that job in the authenticated panel.
- The root README now leads to setup, operations, upgrade and release documentation in this directory.

## 2026-12-13

- Added the host-side VPN operations panel, activity sampling and serialized per-service updates.
  [PR #24](https://github.com/JakubCzech/t3-agents-stack/pull/24)
- Added the iPhone Home Screen app, direct HTTPS and offline launch recovery.
  [PR #25](https://github.com/JakubCzech/t3-agents-stack/pull/25)
