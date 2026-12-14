# Code review

## Instance creation

Codex GPT-6.2 Astra high traced instance creation from the public CLI to the Compose settings and panel inventory. The CLI accepted the reserved command names `list` and `new`, and would write ports outside the TCP port range. The new validation rejects these before writing. It canonicalizes decimal port spellings and recognizes literal ports already assigned in the instance files, including quoted values. Two concurrent creators previously could both conclude the same port was available. A directory lock now covers the checks and publication of the complete settings. Creating the project directory must succeed before the new settings become visible.

Five regression cases exercise the real CLI in a temporary checkout. They verify reserved names and port boundaries, comparison against existing ports, two simultaneous creators and a project directory failure. They also check that the resulting settings are private. A separate concurrent run submitted 40 distinct names for one port. Exactly one complete configuration was published. The lock coordinates CLI creators on this host. Port values supplied indirectly through Compose interpolation, edits made outside the CLI, and listeners owned by other host processes still require operator coordination.

## Mobile panel

The status poll and update confirmation previously waited indefinitely for the network. A lost connection could leave the polling slot occupied or the retry button disabled. The requests now share a 12-second deadline covering the response and its body. A lost submission response enables retry with the same job id. Node tests drive the panel script through a stalled status body and a lost update response. The existing HTTP tests use real panel routes and SQLite job records.

## Dependency verification

The image has six exact npm pins. Registry versions at review time were T3 0.1.16 (pinned 0.1.15), Claude Code 2.1.346 (2.1.341), Codex 0.177.4 (0.177.1), Grok 1.0.112 (1.0.106), Copilot 1.0.125 (1.0.124) and Bun 1.4.5 (current). PyPI listed uv 0.13.15 against 0.13.14, while pre-commit 4.7.0 and Pylint 4.2.0 matched their pins. None of the three exact PyPI releases listed an active advisory at the time of the check. The npm check covers deprecation and release availability.

Upstream release indices listed Actionlint 1.7.12, AWS CLI 2.43.7 and checkout v7.0.1, matching the stack. The Google manifest listed Antigravity 1.5.30 build 6546581994995712 against 1.5.28, and the yq release was 4.55.1 against 4.54.3. Updating the image pins and their paired checksums requires an actual image build plus CLI and T3 database compatibility checks. The 19 build arguments shared between the Dockerfile and Compose have matching defaults. The Node LTS Bookworm image and distribution packages are rolling inputs.

## Independent review

Grok 4.7 high ran the harness on the working branch and identified differences between the port reservation and listing parsers, the manual and panel rollback instructions, and the guide and current build pins. Codex confirmed that a missing port match with `pipefail` actually terminated the old listing. The same literal port parser now serves creation, listing and pairing. A regression uses a local command stub to verify all configured rows remain visible during an engine outage and the listing exits with an error. Repeated assignments use the last effective literal value.

Codex checked the remaining findings against the HTTPS test and service unit, the CI workflow, Compose and the instance template. The guide now points to instance creation and host panel setup, distinguishes template limits from omitted settings, identifies the existing icon test as delivered, and records the startup rules check. A panel update backs up the running image under a per-instance tag. The new recovery example uses an invocation-local image override and leaves the deployment checkout clean. The historical notes about Grok and ACP on T3 0.1.14 have not been independently repeated against the 0.1.15 image.

## Local verification

The CI harness passed in an isolated temporary directory on Linux. It exercised the startup and installer shell fixtures, synthetic credential input, six CLI creation and listing tests, twelve host-panel tests and six Node panel and service-worker tests. The host-panel tests use real SQLite, loopback HTTP and TLS with simulated container responses. Actionlint and ShellCheck passed. No live container, release build, deployed host update or physical iPhone launch was exercised.

After integration with [the panel operations update](https://github.com/JakubCzech/t3-agents-stack/pull/26), the combined harness passed again. It ran the startup, installer and credential-input fixtures, six CLI tests, twelve host-panel tests, eight panel-operations tests and nine Node tests. The Node suite covers request deadlines, retry IDs, service-worker navigation and push notifications.
