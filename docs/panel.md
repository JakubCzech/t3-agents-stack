# T3 operations panel

Open `http://10.8.0.1:8780` on a phone connected to WireGuard and sign in as `admin`.
The panel runs on the Docker host and stays available while an agent container restarts.

The panel reads the VPS hostname at startup. It uses that name for the header, iPhone Home
Screen label, sign-in and offline pages, and push notifications. To give this deployment a
different display name, run `systemctl --user edit agents-panel` and add a service override:

```ini
[Service]
Environment="AGENTS_PANEL_NAME=Production EU"
```

Restart the panel between updates with `systemctl --user restart agents-panel`. An empty
`AGENTS_PANEL_NAME` selects the hostname. Choose a name suitable for the public install manifest.

## Set up the host

Use the deployment account that normally runs `agentctl`. It needs Python 3.9 or later, Git 2.29
or later with access to `origin`, Docker with Compose v2 supporting `ps --no-trunc` and
`up --wait-timeout`, and `jq`.
Anyone with the panel password can read task titles and interrupt an instance by updating it.
Keep the deployment checkout and instance configuration writable only by trusted host operators.
Keep this checkout outside directories mounted writable into agent containers.

The supplied systemd **user** unit assumes the deployment checkout is `~/agents` on `main`.
Adjust both paths in the unit if the checkout lives elsewhere. Create the password interactively
(at least 16 characters, store it in your password manager), then start the service:

```sh
cd ~/agents
git switch main
git pull --ff-only
install -d -m 700 ~/.config/agents-panel ~/.config/systemd/user
(umask 077; systemd-ask-password 'Agents panel password' > ~/.config/agents-panel/password)
install -m 644 panel/agents-panel.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agents-panel
systemctl --user status agents-panel
```

For startup before login, a host administrator enables lingering for this account, e.g.
`loginctl enable-linger <deployment-user>`. Bind to the host's WireGuard IPv4 address and allow
TCP 8780 only on the VPN interface in the host firewall (e.g. `ufw allow in on wg0 to 10.8.0.1 port 8780 proto tcp`).
The phone must use the exact IP and port selected in the unit. HTTP Basic authentication here relies
on the WireGuard tunnel for transport encryption. For local testing, use `--bind 127.0.0.1`.

When upgrading from a deployment with a standalone reviewer, restart the panel between updates
and reload any open tabs. The panel ignores the retired service and its metrics. It cancels queued
updates for that service at startup and keeps old jobs accessible through their notification links.
The name `reviewer` stays reserved for that history.

## Install on iPhone

The panel opens from the Home Screen in its own window, with a launcher icon and space for the
Dynamic Island and the home indicator. For the offline launch screen, serve it over HTTPS.
Safari requires a secure origin to run the service worker, even over WireGuard.

1. On the host, provision a server certificate for the VPN IP (by default an IP subject alternative
   name of `10.8.0.1`) issued by a CA the iPhone trusts. Place the PEM chain and matching private
   key in `~/.config/agents-panel/tls.crt` and `tls.key`. Keep the private key readable only by the
   deployment account. For a managed private CA, follow [Apple's certificate trust guide](https://support.apple.com/en-us/102390).
2. Run `systemctl --user edit agents-panel` and add this override, adjusting the checkout path if
   needed. Restart the service with `systemctl --user restart agents-panel` after any update finishes.
   When updating the systemd unit, carry any changes to its start command into this override.

   ```ini
   [Service]
   ExecStart=
   ExecStart=/usr/bin/python3 %h/agents/panel/server.py --bind 10.8.0.1 --port 8780 --password-file %h/.config/agents-panel/password --tls %h/.config/agents-panel/tls.crt %h/.config/agents-panel/tls.key
   ```

3. Join the deployment VPN on the iPhone and open `https://10.8.0.1:8780` in Safari. Sign in, open
   **Share → Add to Home Screen**, enable **Open as Web App** if shown, then tap **Add**.
   Launch the app under its environment name once while connected. If an existing shortcut retains
   an earlier label, add it again from Safari. The Home Screen app may ask for the panel login again.
   [Apple's iPhone guide](https://support.apple.com/guide/iphone/iphea86e5236/ios)

After the first successful service worker registration, a failed connection or eight seconds
without a response at launch shows a retry link. Task titles, telemetry and update requests always come from the live
panel. The app does not cache those responses or queue updates on the phone.

## What the phone shows

The host samples the configured instances every 12 seconds plus collection time. It uses
`docker ps` for lifecycle state and `docker stats --no-stream` for CPU and memory usage/limit.
T3 activity comes from a read-only query on the T3 0.1.16 projections inside each running
agent container. The view shows an active run count and up to 25 recent active tasks per instance
with title, provider, run state and request time. It does not read conversation messages.
The host limits and validates each activity response. If one instance returns unusable data,
its task count is shown as unknown and the other instances keep their readings and controls.
Run states come from T3: a run can still appear active after a crash until T3 records its end.
The timestamp in the header identifies the last successful Docker sample.

**Wymaga uwagi** appears above the instance cards when a service is not running, readings are
missing, disk usage reaches the configured threshold or a recent update needs attention.
Select a row to go to the affected service, disk chart or job. The panel checks the 20 most
recent jobs. For each target it shows the latest failed or interrupted update or restore
until a later operation succeeds or the failure drops out of that list. When Docker is
unavailable, the panel flags the stale snapshot instead of reporting individual service
problems from old data.

Select **Aktywne zadania** to jump to the task list. Search by title or provider and combine
the instance and run state filters. Searches run on the device and cover up to the 25 most
recent active tasks per instance. The result count refers to the downloaded tasks for the
selected instances. The filters survive automatic refreshes. **Wyczyść** clears them.
Elapsed time is measured from the request and includes time spent in the queue or waiting.

### Model usage

Select **Użycie modeli** on a running instance for the current UTC day and the preceding
six days. Each view loads on demand and works independently.

**Tokeny i koszty** groups tokens and estimated API costs by provider and model, largest
token counts first. Input includes cache writes and reads. The separate cache read figure is
already included in input. Reasoning tokens are already included in output.

The figures come from that instance's `t3 usage cost` command. They may include CLI activity
outside T3 threads. They cannot establish a subscription bill or the cost of one report.
Missing sources and rates are marked as partial. An unpriced record hides the affected
model's cost and the overall cost. Available prices for other models stay visible.

**Praca w T3** groups finished runs by the provider instance and model selected for the run.
It reads T3 0.1.18 metadata inside the container with a read-only SQLite connection.

- The completion day determines which runs count. Failed and interrupted runs count, as do
  cancellations after start. Deleted threads, rolled-back runs and queued work are excluded.
- Elapsed time spans start to finish, including waits after start. Concurrent runs add up
  independently. A missing or invalid duration leaves the affected model and overall time unknown.
- Tool steps count retained command, file change, file search, web search and dynamic tool items.
  These include attempts that did not succeed. T3 may prune older steps, especially for subagents.
  Subagent counts come from separate records associated with each parent run.

The panel reads on demand and shares successful readings for up to five minutes within the
same UTC day. It limits concurrent scans to two. The response excludes paths, account details,
messages and raw CLI output. A failed scan leaves the regular Docker readings and idle checks
independent. If the CLI format or T3 schema is incompatible, the affected view reports an error.

## Updates

Select **Update** (`Aktualizuj`), check the target in the confirmation dialog, and select **Queue update** (`Zleć aktualizację`).
The host keeps the queue and the last results in `~/.local/state/agents-panel/jobs.sqlite`.
The phone can disconnect after a job is accepted. If the panel receives no response within 12 seconds, retry in the open confirmation dialog to keep the same job ID. One update at a time is allowed across the stack.
The panel resumes queued work after a service restart and marks a previously running job as
interrupted. Check the target before submitting it again.

The worker fast-forwards a clean deployment checkout on `main` to the fetched
`origin/main`. It tags the selected container's current image as
`arendai-rollback/agents-<name>:previous`, builds the image with the committed version pins,
recreates just that running instance and checks the T3 HTTP response. Other running containers
continue on their current image. The new image tag and deployment checkout are shared, so other
instances can pick them up on their next recreation and shared bind-mounted files can change immediately.
Active sessions on the selected instance can be interrupted. For recovery use the
[panel rollback tag](#recover-a-t3-instance).

For a failed job the phone shows the last stage and error. Use `./agentctl <name> ps` and
`./agentctl <name> logs --tail 50` on the host for container diagnostics. To load a new panel
release or password, restart `agents-panel` after the current update finishes.

## Waiting for T3 tasks

In the update confirmation, select **Update after tasks finish** (`Aktualizuj po zakończeniu zadań`). The host keeps this request
after the phone disconnects. It checks active runs before starting and reads the selected container
again immediately before recreation. Active runs, a missing instance or unavailable activity data
keep the request in the queue. If work starts during the build, the panel returns the same request
to the queue. At that point the checkout and shared image tag already contain the new build.
Other running containers keep their images until recreated. Once the instance is idle again,
the worker fetches main and runs the build with `--pull` again.

Select **Cancel waiting** (`Anuluj oczekiwanie`) while the request is queued. Cancelling after a build leaves its
checkout and shared image tag in place and releases the update slot. A running build or recreation cannot
be cancelled from the panel. One waiting request reserves the stack's single update slot. There
is a small interval between the final check and Compose recreation in which T3 can accept new work.
For an absolute maintenance window, pause submission of new tasks at the source.

## Build versions and metrics

The panel fetches approved `main` to a separate Git reference every five minutes and after a job
finishes. This check leaves the deployment checkout in place. Run `git fetch origin` to refresh
the host's local `origin/main` before a manual comparison. Each T3 card shows the installed
version and revision, the default version and revision available on main, and up to five recent
commit subjects when the deployed revision is an ancestor. Instance build arguments can override
the default version. A failed fetch makes the available version unknown.

Panel builds embed the actual T3 build argument and the fetched revision as image labels. Legacy
images still report the installed npm package version when available. Builds without a recorded
revision show an unknown commit until a labeled image is deployed.

Under **Zużycie zasobów**, choose a period for all three charts and an instance for CPU and RAM.
CPU is Docker's percentage and can exceed 100% across multiple cores. RAM is the memory in use in MiB.
The host retains the last valid reading per minute for seven days. The default hour view shows
these minute readings. The 24-hour view shows each metric's peak per 10 minutes and the 7-day
view shows its peak per hour. Empty intervals leave gaps. Older readings that expired before
the panel upgrade cannot be recovered, so the longer views fill in over time.

The **Dysk VPS** section measures the filesystem containing the deployment checkout. It shows
used and total space in GiB, space available to the deployment account, and the percentage
used (used bytes divided by total capacity). Reserved filesystem blocks may account for a
difference between total capacity and the sum of used and available space. The chart
uses a 0–100% scale. This host reading is
shared across all instances and remains available when Docker is down.

`AGENTS_DISK_ALERT` is the percentage that sends one Web Push when usage moves from below the
threshold to that percentage or higher. The default is 90. Set it to `0` or `off` to keep the
chart and skip the alert. A later sample below the threshold arms the alert again. The page
shows the threshold next to the disk reading. The alert uses the same subscriptions as update
notifications; without Web Push the threshold is still shown and nothing is sent. Put the
variable in the panel service environment:

```ini
[Service]
Environment=AGENTS_DISK_ALERT=85
```

## Failed updates

Open the job under **Recent updates** (`Ostatnie aktualizacje`). Its last stage identifies whether fetching, building,
recreating or checking HTTP failed. Where the original container ID was available, the panel
inspects the target again and probes HTTP. It reports whether the original or replacement container
responds, is stopped, or could not be verified. This is a point-in-time check. Raw logs remain on
the host. Inspect them with `./agentctl <name> logs --tail 50` before choosing a retry or rollback.

### Recover a T3 instance

The panel saves the image of the running container as `arendai-rollback/agents-<name>:previous`
before every build. Even a failed build refreshes this tag, so it identifies the image in use
when that attempt began. If diagnostics confirm that the original container still serves HTTP,
it is already running that image.

**Przywróć obraz** on that instance's card recreates only that container from the saved tag.
The button is unavailable until the tag exists. The job uses the panel's single queue, does not
fast-forward the checkout, and does not retag `agents:latest`. Later recreations that omit the
override use the shared tag again. Active sessions on that instance can stop.

The same one-time override from the host, for an instance named `work`:

```sh
IMAGE=arendai-rollback/agents-work:previous ./agentctl work up -d --no-build --pull never --force-recreate --no-deps --wait agents
```

To also restore the shared image tag for future recreations, use the following commands:

```sh
docker image tag arendai-rollback/agents-work:previous agents:latest
./agentctl work up -d --no-deps --force-recreate --no-build --pull never --wait agents
```

This recreates `work`. Other running instances keep their images, and later recreations using
the shared tag pick up the restored image.

## Update notifications

Notifications are optional. The panel works with the Python standard library when push is disabled.
On the host, use Python 3.10 or later for the notification dependencies. Keep a single VAPID key
for the lifetime of the subscriptions. For first-time setup from the checkout:

```sh
python3 -m venv ~/.local/share/agents-panel-venv
~/.local/share/agents-panel-venv/bin/pip install -r panel/requirements-push.txt
(umask 077; set -C; openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:prime256v1 > ~/.config/agents-panel/vapid.pem)
```

In the HTTPS systemd override, use the virtual environment's interpreter and add the VAPID key
and the operator's contact address. Replace the sample address. Use the same state directory
and TLS files as your existing installation.

```ini
[Service]
ExecStart=
ExecStart=%h/.local/share/agents-panel-venv/bin/python %h/agents/panel/server.py --bind 10.8.0.1 --port 8780 --password-file %h/.config/agents-panel/password --tls %h/.config/agents-panel/tls.crt %h/.config/agents-panel/tls.key --web-push %h/.config/agents-panel/vapid.pem mailto:operator@example.org
```

Reload the user units, then restart the panel between updates. On iOS 16.4 or newer, open the
installed Home Screen app, tap **Enable notifications** (`Włącz powiadomienia`) and allow notifications. Use **Disable notifications** (`Wyłącz powiadomienia`) on that device to unsubscribe. Allow outbound HTTPS to the browser's push service
(`*.push.apple.com` for iPhone). The panel and Docker stay on the VPN. [WebKit's iOS Web Push guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

Subscribed devices receive the outcome of stack updates and a disk alert when usage crosses
`AGENTS_DISK_ALERT`. An update notification contains the job ID and outcome. A disk notification
opens the panel without a job. Open either over VPN to see details after authentication. Delivery is best effort.
Pending deliveries survive a service restart. The sender makes up to six attempts within one hour,
with increasing delays between attempts. After that, the result remains in the panel history.
Expired subscriptions are removed. A push outage does not repeat a deployment.
After restoring a state backup, open the panel once on each subscribed device to register it
with the host again. If you replace the VAPID key, turn notifications off and back on on each device.
