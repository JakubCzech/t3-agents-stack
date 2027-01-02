#!/usr/bin/env python3
"""Agents operations panel. Run on the Docker host with the deployment account."""

import argparse
import base64
import binascii
import fcntl
import hashlib
import hmac
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import ssl
import stat
import sys
import threading
import time

from jobs import Busy, Jobs
import stack
import push
import telemetry
import usage
import versions


INSTALL_ASSETS = {
    "/manifest.webmanifest": ("application/manifest+json", "manifest.webmanifest"),
    "/apple-touch-icon.png": ("image/png", "apple-touch-icon.png"),
    "/icon-192.png": ("image/png", "icon-192.png"),
    "/icon-512.png": ("image/png", "icon-512.png"),
    "/sw.js": ("text/javascript; charset=utf-8", "sw.js"),
}
STATUS_PATHS = {"/api/status": "1h", **{"/api/status?range=" + key: key for key in telemetry.RANGES}}
JOB_LAUNCH = re.compile(r"/\?(?:signin&)?job=([a-f0-9]{32})")
ASSETS = {**INSTALL_ASSETS, "/": ("text/html; charset=utf-8", "index.html"),
          "/app.css": ("text/css; charset=utf-8", "app.css"),
          "/operations.js": ("text/javascript; charset=utf-8", "operations.js"),
          "/app.js": ("text/javascript; charset=utf-8", "app.js")}


def disk_alert_threshold():
    raw = os.environ.get("AGENTS_DISK_ALERT", "90").strip().lower()
    if raw in {"", "0", "off"}:
        return None
    if not re.fullmatch(r"[1-9][0-9]?", raw):
        raise ValueError("AGENTS_DISK_ALERT must be an integer from 1 to 99, or 0 to disable")
    return int(raw)


def environment_name():
    alias = os.environ.get("AGENTS_PANEL_NAME", "").strip()
    name = alias or socket.gethostname() or "T3"
    if not name.isprintable():
        raise ValueError("the panel name must contain only printable characters")
    return name


def configure_display(server, name):
    server.name_html = html.escape(name)
    # The marker in the manifest and worker occurs inside double-quoted string literals.
    quoted_text = json.dumps(name)[1:-1].encode("ascii")
    replacements = {"/": server.name_html.encode(), "/manifest.webmanifest": quoted_text, "/sw.js": quoted_text}
    server.assets = {}
    for url, (mime, filename) in ASSETS.items():
        data = Path(__file__).with_name(filename).read_bytes()
        if url in replacements:
            data = data.replace(b"{{PANEL_NAME}}", replacements[url])
        server.assets[url] = mime, data


class Panel:
    def __init__(self, jobs, notifier=None, disk_alert=90):
        self.jobs = jobs
        self.notifier = notifier
        self.disk_alert = disk_alert
        self.versions = {}
        self.refresh_versions = threading.Event()
        self.status = {"instances": [], "sampled": None, "issue": "Pobieranie danych z hosta…"}
        self.stop = threading.Event()

    def sample(self):
        try:
            status = stack.snapshot()
        except (stack.OperationError, OSError, ValueError):
            status = {**self.status, "issue": "Brak świeżych danych z Dockera."}
        disk = telemetry.host_disk(stack.ROOT)
        status = {**status, "disk": disk, "diskSampled": int(time.time())}
        above = False
        try:
            telemetry.record(self.jobs, status)
            above = telemetry.note_disk(self.jobs, disk, self.disk_alert)
        except sqlite3.Error:
            # The live percentage is still worth showing when the history store is busy.
            if disk is not None and self.disk_alert is not None:
                above = disk["percent"] >= self.disk_alert
        status["diskAlert"] = {"threshold": self.disk_alert, "above": bool(above)}
        self.status = status

    def prepare(self):
        """Drop queued disk alerts before any sender starts when the alert is off."""
        if self.disk_alert is None:
            telemetry.note_disk(self.jobs, None, None)

    def observe(self):
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(12)

    def observe_versions(self):
        while not self.stop.is_set():
            self.refresh_versions.clear()
            try:
                self.versions = versions.versions()
            except (stack.OperationError, OSError, ValueError):
                self.versions = {}
            self.refresh_versions.wait(300)

    def next_job(self):
        waiting = self.jobs.waiting()
        if not waiting:
            return self.jobs.take()
        try:
            container = stack.configured_container(waiting["target"], idle=True)
            if not container:
                raise stack.NotIdle("Instancja jest niedostępna.")
            stack.require_idle(container)
        except stack.NotIdle as exc:
            self.jobs.defer(waiting["id"], str(exc))
            self.stop.wait(10)
            return None
        return self.jobs.take(waiting["id"])

    def work(self):
        while not self.stop.is_set():
            try:
                job = self.next_job()
            except sqlite3.Error:
                self.wait_for_database()
                continue
            if not job:
                self.stop.wait(1)
                continue
            def record_stage(stage):
                try:
                    self.jobs.stage(job["id"], stage)
                except sqlite3.Error:
                    print("Could not save update progress.", file=sys.stderr, flush=True)

            success = "Usługa odpowiada po aktualizacji."
            try:
                if job["mode"] == "rollback":
                    stack.rollback(job["target"], record_stage)
                    success = "Instancja działa na poprzednim obrazie. Wspólny tag obrazu nie został zmieniony."
                elif job["mode"] == "idle":
                    stack.update(job["target"], record_stage, idle=True)
                else:
                    stack.update(job["target"], record_stage)
            except stack.NotIdle as exc:
                state, message = "queued", str(exc)
            except stack.OperationError as exc:
                state, message = "failed", str(exc)
            except Exception:
                state, message = "failed", "Nieoczekiwany błąd aktualizacji."
            else:
                state, message = "success", success
            # Retry persisting the result, never the deployment itself.
            while True:
                try:
                    if state == "queued":
                        self.jobs.defer(job["id"], message)
                        self.stop.wait(10)
                    else:
                        self.jobs.finish(job["id"], state, message)
                        self.refresh_versions.set()
                    break
                except sqlite3.Error:
                    if self.stop.is_set():
                        return
                    self.wait_for_database()

    def wait_for_database(self):
        print("Update queue unavailable; retrying in 5 seconds.", file=sys.stderr, flush=True)
        self.stop.wait(5)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *_):
        pass  # URLs and authorization headers must never reach the access log.

    def reply(self, code, body=b"", content_type="application/json; charset=utf-8", headers=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'; object-src 'none'; img-src 'self' data:")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        if self.headers.get("Host") != self.server.authority:
            self.reply(403)
            return False
        # iOS may retrieve install metadata in a separate, unauthenticated session.
        if self.command == "GET" and self.path in INSTALL_ASSETS:
            return True
        method, _, encoded = self.headers.get("Authorization", "").partition(" ")
        try:
            credentials = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            credentials = b""
        if method.lower() == "basic" and hmac.compare_digest(
                hashlib.sha256(credentials).digest(), self.server.digest):
            return True
        challenge = [("WWW-Authenticate", 'Basic realm="T3 agents", charset="UTF-8"')]
        launch = JOB_LAUNCH.fullmatch(self.path)
        if self.command == "GET" and (self.path in ("/", "/?signin") or launch):
            retry = "/?signin" + ("&amp;job=" + launch[1] if launch else "")
            body = f"""<!doctype html><html lang="pl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="dark">
<title>{self.server.name_html} · Logowanie</title><main><h1>Zaloguj się do panelu {self.server.name_html}</h1>
<p><a href="{retry}">Zaloguj ponownie</a></p></main></html>"""
            self.reply(401, body.encode(), "text/html; charset=utf-8", challenge)
        else:
            self.reply(401, headers=challenge)
        return False

    def do_GET(self):
        if not self.authorized():
            return
        asset = "/" if self.path == "/?signin" or JOB_LAUNCH.fullmatch(self.path) else self.path
        if asset in self.server.assets:
            mime, data = self.server.assets[asset]
            self.reply(200, data, mime)
        elif self.path in STATUS_PATHS:
            period = STATUS_PATHS[self.path]
            panel = self.server.panel
            try:
                jobs = panel.jobs.recent()
                now = int(time.time())
                history = telemetry.history(panel.jobs, now, period)
                disk_history = telemetry.disk_history(panel.jobs, now, period)
            except sqlite3.Error:
                self.reply(503, {"error": "Historia aktualizacji jest chwilowo niedostępna."})
                return
            self.reply(200, {**panel.status, "jobs": jobs, "versions": panel.versions,
                             "history": history, "diskHistory": disk_history, "window": telemetry.window(now, period),
                             "pushKey": panel.notifier.public if panel.notifier else None})
        elif match := re.fullmatch(r"/api/usage/([a-z0-9][a-z0-9-]*)(/runs)?", self.path):
            try:
                data = usage.read(match[1], runs=bool(match[2]))
            except KeyError:
                self.reply(404)
            except (stack.OperationError, OSError):
                self.reply(503, {"error": "Dane o użyciu modeli są chwilowo niedostępne."})
            else:
                self.reply(200, data)
        elif re.fullmatch(r"/api/jobs/[a-f0-9]{32}", self.path):
            try:
                job = self.server.panel.jobs.get(self.path.rsplit("/", 1)[1])
            except sqlite3.Error:
                self.reply(503)
                return
            self.reply(200 if job else 404, job or {})
        else:
            self.reply(404)

    def do_POST(self):
        if not self.authorized():
            return
        if self.path not in ("/api/updates", "/api/cancel", "/api/subscribe", "/api/unsubscribe"):
            self.reply(404)
            return
        if (self.headers.get("Origin") != self.server.origin
                or self.headers.get_content_type() != "application/json"):
            self.reply(403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (4096 if self.path in ("/api/subscribe", "/api/unsubscribe") else 512):
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
            panel = self.server.panel
            if self.path in ("/api/subscribe", "/api/unsubscribe"):
                if not panel.notifier:
                    self.reply(503, {"error": "Powiadomienia nie są skonfigurowane."})
                    return
                with panel.jobs.db() as db:
                    if self.path == "/api/subscribe":
                        sub = push.subscription(body)
                        db.execute("""INSERT INTO subscriptions VALUES (?,?) ON CONFLICT(endpoint)
                                      DO UPDATE SET subscription=excluded.subscription""",
                                   (sub["endpoint"], json.dumps(sub)))
                    else:
                        db.execute("DELETE FROM subscriptions WHERE endpoint=?", (push.endpoint(body.get("endpoint")),))
                self.reply(200, {})
                return
            job_id = body.get("id")
            if not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{32}", job_id):
                raise ValueError
            if self.path == "/api/cancel":
                if set(body) != {"id"}:
                    raise ValueError
                panel.jobs.cancel(job_id)
            else:
                if set(body) not in ({"target", "id"}, {"target", "id", "mode"}):
                    raise ValueError
                target, mode = body["target"], body.get("mode", "now")
                if (not isinstance(target, str) or target not in stack.inventory()
                        or mode not in ("now", "idle", "rollback")):
                    raise ValueError
                panel.jobs.enqueue(job_id, target, mode)
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "Niepoprawne zlecenie lub nieznana instancja."})
        except Busy as exc:
            self.reply(409, {"error": str(exc)})
        except sqlite3.Error:
            self.reply(503, {"error": "Kolejka jest chwilowo niedostępna. Ponów to samo zlecenie."})
        else:
            self.reply(202, {"id": job_id})


def configure_transport(server, tls):
    address, port = server.server_address
    if tls:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*tls)
        # Perform handshakes in the request threads, under the connection timeout.
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    scheme, default_port = ("https", 443) if tls else ("http", 80)
    server.authority = address if port == default_port else f"{address}:{port}"
    server.origin = f"{scheme}://{server.authority}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="10.8.0.1", help="WireGuard IPv4 address or loopback")
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--tls", nargs=2, metavar=("CERT_CHAIN", "PRIVATE_KEY"),
                        help="serve HTTPS with the specified PEM files")
    parser.add_argument("--web-push", nargs=2, metavar=("VAPID_KEY", "MAILTO"),
                        help="enable encrypted update notifications (requires HTTPS and pywebpush)")
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".local/state/agents-panel")
    args = parser.parse_args()
    try:
        name = environment_name()
        disk_alert = disk_alert_threshold()
    except (OSError, ValueError) as exc:
        parser.error(f"cannot configure the panel: {exc}")
    addr = ipaddress.IPv4Address(args.bind)
    allowed = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
    if not any(addr in ipaddress.ip_network(net) for net in allowed) or not 1 <= args.port <= 65535:
        parser.error("select an RFC 1918 or loopback IPv4 address and a valid port")
    mode = args.password_file.stat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o077:
        parser.error("the password file must be a regular file readable only by its owner")
    password = args.password_file.read_bytes().rstrip(b"\r\n")
    if len(password) < 16:
        parser.error("set a password of at least 16 bytes")
    os.umask(0o077)
    args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (args.state_dir / "service.lock").open("a") as lock, ThreadingHTTPServer((str(addr), args.port), Handler) as server:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            configure_transport(server, args.tls)
        except OSError as exc:
            parser.error(f"cannot configure panel TLS: {exc}")
        server.digest = hashlib.sha256(b"admin:" + password).digest()
        configure_display(server, name)
        notifier = None
        if args.web_push:
            if not args.tls:
                parser.error("--web-push requires --tls")
            try:
                notifier = push.Push(*args.web_push)
            except Exception:
                parser.error("cannot configure Web Push: check dependencies, VAPID key and contact")
        server.panel = Panel(Jobs(args.state_dir / "jobs.sqlite"), notifier, disk_alert)
        server.panel.prepare()
        if notifier:
            threading.Thread(target=notifier.run, args=(server.panel.jobs, server.panel.stop), daemon=True).start()
        for task in (server.panel.observe, server.panel.observe_versions, server.panel.work):
            threading.Thread(target=task, daemon=True).start()
        print(f"Agents panel listening on {server.origin}", file=sys.stderr, flush=True)
        try:
            server.serve_forever()
        finally:
            server.panel.stop.set()


if __name__ == "__main__":
    main()
