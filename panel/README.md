# Arendai operations panel

Open `http://10.8.0.1:8780` on a phone connected to WireGuard and sign in as `admin`.
The panel runs on the Docker host and stays available while an agent container restarts.

## Set up the host

Use the deployment account that normally runs `agentctl`. It needs Python 3.9 or later, Git 2.29
or later with access to `origin`, Docker with Compose v2 supporting `ps --no-trunc` and
`up --wait-timeout`, and `jq`.
Anyone with the panel password can read task titles,
open the authenticated review dashboard and interrupt a running service by updating it.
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
(umask 077; systemd-ask-password 'Arendai panel password' > ~/.config/agents-panel/password)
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

To enable the **Open pr-review** button (`Otwórz pr-review`), set `DASHBOARD_BIND=10.8.0.1` in the host's
`reviewer/reviewer.env`, apply it with `./agentctl reviewer up -d`, and restrict the published reviewer
port to VPN peers as described in the [reviewer setup](../README.md#reviewer-pr-review).
The panel resolves the published port and asks the running reviewer for its usual signed-in URL
only when an authenticated operator opens it. The URL is never stored in the job history or logs.

## Install on iPhone

The panel opens from the Home Screen in its own window, with an Arendai icon and space for the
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

3. Join the Arendai VPN on the iPhone and open `https://10.8.0.1:8780` in Safari. Sign in, open
   **Share → Add to Home Screen**, enable **Open as Web App** if shown, then tap **Add**.
   Launch **Arendai** once while connected. The Home Screen app may ask for the panel login again.
   [Apple's iPhone guide](https://support.apple.com/guide/iphone/iphea86e5236/ios)

After the first successful service worker registration, a failed connection or eight seconds
without a response at launch shows a retry link. Task titles, telemetry, review links and update requests always come from the live
panel. The app does not cache those responses or queue updates on the phone.

## What the phone shows

The host samples the configured instances every 12 seconds plus collection time. It uses
`docker ps` for lifecycle state and `docker stats --no-stream` for CPU and memory usage/limit.
T3 activity comes from a read-only query on the T3 0.1.15 projections inside each running
agent container. The view shows an active run count and up to 25 recent active tasks per instance
with title, provider, run state and request time. It does not read conversation messages.
The host limits and validates each activity response. If one instance returns unusable data,
its task count is shown as unknown and the other instances keep their readings and controls.
Run states come from T3: a run can still appear active after a crash until T3 records its end.
The timestamp identifies the last successful host sample.

## Updates

Select **Update** (`Aktualizuj`), check the target in the confirmation dialog, and select **Queue update** (`Zleć aktualizację`).
The host keeps the queue and the last results in `~/.local/state/agents-panel/jobs.sqlite`.
The phone can disconnect after a job is accepted. If the panel receives no response within 12 seconds, retry the same request in the open confirmation dialog. It retains its job id. One update at a time is allowed across the stack.
The panel resumes queued work after a service restart and marks a previously running job as
interrupted. Check the target before submitting it again.

- **T3 instance.** The worker fast-forwards a clean deployment checkout on `main` to the fetched
  `origin/main`. It tags the selected container's current image as
  `arendai-rollback/agents-<name>:previous`, builds the image with the committed version pins,
  recreates just that running instance and checks the T3 HTTP response. Other running containers
  continue on their current image. The new image tag and deployment checkout are shared, so other
  instances can pick them up on their next recreation and shared bind-mounted files can change immediately.
  Active sessions on the selected instance can be interrupted. For recovery, follow the [per-instance image rollback](../UPDATING.md#after-an-operations-panel-update).
- **pr-review.** The worker applies the reviewer's configured local image, runs the existing
  `install-pr-review` installer against its configured repository's default branch, restarts the
  service and checks its key-protected HTTP endpoint. Active reviews can be interrupted. If the
  host times out waiting for the installer, check the reviewer before retrying: Docker can leave
  the installer running inside the container. Its own lock prevents parallel installs.

For a failed job the phone shows the last stage and error. Use `./agentctl <name> ps` and
`./agentctl <name> logs --tail 50` on the host for container diagnostics. To load a new panel
release or password, restart `agents-panel` after the current update finishes.
