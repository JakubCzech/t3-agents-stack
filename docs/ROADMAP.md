# T3 Agents Stack roadmap

Use this roadmap to propose and track future features.

## Delivered in the current default-branch work

| Feature | User outcome | Stage |
| --- | --- | --- |
| Pinned CLI and toolchain bump | Instances build with the versions named in `compose.yml` and `Dockerfile`. | Delivered |
| Review skill | The long review procedure loads when a push or pull request needs it. The push gate stays in `rules/AGENTS.md`. | Delivered |
| `git` push wrapper | A forgotten `pr-review` blocks a branch push inside the container. Project hooks stay in place. | Delivered |
| Repository `AGENTS.md` | An agent editing this tree sees `tests/run.sh` and the pin and secret rules. | Delivered |
| Browser check | A user-visible web change is exercised in a browser. | Delivered |
| Claude dotenv deny | Managed settings deny Claude reads of `.env` and `secrets/**` without replacing user settings. | Delivered |
| Disk alert | A subscribed phone is notified once when VPS disk usage crosses the threshold. | Delivered |
| Panel image restore | **Przywróć obraz** recreates one instance from `arendai-rollback/<container>:previous`. | Delivered |
| Release record | One release-notes file, a changelog section for 2026-12-14, and this roadmap. | Delivered |

## Deferred

### Default-deny egress

| Field | What to record |
| --- | --- |
| Feature and owner | Default-deny egress for agent containers. Owner: operator of the deployment. |
| User outcome | A container cannot open arbitrary outbound connections. Allowed hosts are explicit. |
| Scope and dependencies | Host firewall or proxy in front of the instance network. Depends on the allowlist in [the egress note](adr/0001-default-deny-egress.md). Excludes building that proxy in this repository until the list is confirmed against the pinned CLIs and a customer repository's tests. |
| Stage | Deferred |
| Target | After the allowlist is checked against live CLI traffic. |
| Acceptance | A new connection to a host outside the list fails, and GitHub, package indexes and the model APIs used by the pinned CLIs still work. |
| Delivery evidence | None. The note does not change packets. |

### Separate user for reviewer checks

| Field | What to record |
| --- | --- |
| Feature and owner | Run trusted lint and tests as a user that cannot read the reviewer home. Owner: pr-review. |
| User outcome | A review command cannot read the CodeArtifact token or the Bedrock key. |
| Scope and dependencies | Blocked on pr-review. This image can add a uid; only pr-review can drop to it before the test command. A change that only adds the user does not meet the acceptance. |
| Stage | Deferred |
| Target | When pr-review can start the check as that user. |
| Acceptance | The test process cannot read `~/.config/uv/uv.toml` or `~/.aws`. The reviewer dashboard still can. |
| Delivery evidence | Documented as planned in [reviewer.md](reviewer.md). |

## Feature proposal template

Copy the fields below for each candidate. Update its stage as the decision or implementation progresses.

| Field | What to record |
| --- | --- |
| Feature and owner | Working title, owner and tracking issue, if assigned. |
| User outcome | Who needs the change and what they should be able to do. |
| Scope and dependencies | Affected interfaces, prerequisites and exclusions. |
| Stage | Proposed, accepted, in progress, delivered or deferred. |
| Target | Milestone or review date once agreed. |
| Acceptance | Observable result and the test, fixture or review that will verify it. |
| Delivery evidence | Implementation link, verification result and release reference when available. |
