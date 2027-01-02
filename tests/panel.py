#!/usr/bin/env python3
"""Exercise the host panel using temporary state and simulated engine responses."""

import base64
from contextlib import closing
import hashlib
import html
import http.client
import json
import os
from pathlib import Path
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "panel"))
import activity
from jobs import Jobs
import server
import stack


class PanelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("instances", "reviewer"):
            (self.root / folder).mkdir()
        (self.root / "instances/work.env").touch()
        (self.root / "reviewer/reviewer.env").touch()
        self.jobs = Jobs(self.root / "jobs.sqlite")
        repo = patch.object(stack, "ROOT", self.root)
        repo.start()
        self.addCleanup(repo.stop)

    def test_environment_name_defaults_to_host_and_allows_an_override(self):
        with patch.object(server.socket, "gethostname", return_value="vps-staging"), \
                patch.dict(os.environ, {"AGENTS_PANEL_NAME": " "}):
            self.assertEqual(server.environment_name(), "vps-staging")
            os.environ["AGENTS_PANEL_NAME"] = " Strefa północna "
            self.assertEqual(server.environment_name(), "Strefa północna")
            os.environ["AGENTS_PANEL_NAME"] = "one\ntwo"
            with self.assertRaises(ValueError):
                server.environment_name()

    def test_activity_filters_and_caps_without_reading_conversations(self):
        path = self.root / "t3.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE orchestration_v2_projection_threads (thread_id, title, deleted_at);
                CREATE TABLE orchestration_v2_projection_runs (thread_id, provider, status, requested_at, completed_at);
                INSERT INTO orchestration_v2_projection_threads VALUES (1,'Visible',NULL),(2,'Deleted',1);
                INSERT INTO orchestration_v2_projection_runs VALUES (2,'x','running',1,NULL),(1,'x','completed',1,2);
            """)
            db.executemany("INSERT INTO orchestration_v2_projection_runs VALUES (1,'codex','waiting',?,NULL)",
                           [(i,) for i in range(30)])
        result = activity.activity(path)
        self.assertEqual((result["total"], len(result["tasks"])), (30, 25))
        self.assertEqual(result["tasks"][0], dict(title="Visible", provider="codex", status="waiting", since=29))
        with self.assertRaises(sqlite3.OperationalError):
            activity.activity(self.root / "missing.db")
        self.assertFalse((self.root / "missing.db").exists())

    def test_metrics_and_unavailable_activity(self):
        def fake(*args, **_):
            if args[1] == "ps":
                return "agents-work\trunning\nreviewer\texited\nother\trunning"
            if args[1] == "stats":
                self.assertEqual(args[-1], "agents-work")
                return "agents-work\t6.2%\t1GiB / 4GiB"
            raise stack.OperationError("schema unavailable")
        with patch.object(stack, "command", side_effect=fake):
            work, = stack.snapshot()["instances"]
        self.assertEqual(work, dict(target="work", state="running", activity=None, rollback=False,
                                    stats=dict(cpu="6.2%", memory="1GiB / 4GiB")))

    def test_invalid_activity_is_isolated_to_its_container(self):
        (self.root / "instances/second.env").touch()
        task = dict(title="Przegląd", provider="codex", status="running", since="2026-12-13T10:00:00Z")
        valid = dict(total=1, tasks=[task])

        def fake(*args, **kwargs):
            if args[1] == "ps":
                return "agents-work\trunning\nagents-second\trunning\nreviewer\trunning"
            if args[1] == "stats":
                self.assertEqual(args[-2:], ("agents-second", "agents-work"))
                return "agents-second\t2%\t1GiB / 4GiB"
            if args[1] == "image":
                return "sha256:saved"
            self.assertEqual(args[3:6], ("/usr/bin/python3", "-I", "-c"))
            self.assertEqual(kwargs["limit"], stack.ACTIVITY_LIMIT)
            return json.dumps(valid) if args[2] == "agents-work" else invalid

        bad_samples = (None, dict(total=True, tasks=[]), dict(total=1, tasks=5),
                       dict(total=1, tasks=[None]), dict(total=26, tasks=[task] * 26),
                       dict(total=1, tasks=[{**task, "provider": ["unexpected"]}]),
                       dict(total=1, tasks=[{**task, "title": "a" * 201}]),
                       dict(total=1, tasks=[{**task, "title": "\ud800"}]))
        for invalid in [json.dumps(sample) for sample in bad_samples] + ["incomplete JSON"]:
            with self.subTest(invalid=invalid[:45]), patch.object(stack, "command", side_effect=fake):
                second, work = stack.snapshot()["instances"]
                self.assertIsNone(second["activity"])
                self.assertEqual((second["state"], second["stats"]["cpu"]), ("running", "2%"))
                self.assertEqual(work["activity"], valid)

    def test_bounded_subprocess_output_and_timeout(self):
        output = "print('x' * 64, end='')"
        self.assertEqual(stack.command(sys.executable, "-c", output, limit=64), "x" * 64)
        with self.assertRaisesRegex(stack.OperationError, "rozmiaru"):
            stack.command(sys.executable, "-c", output, limit=63)
        with self.assertRaisesRegex(stack.OperationError, "czasu"):
            stack.command(sys.executable, "-c", "import time; time.sleep(5)", limit=64, timeout=0.1)

    def test_fixed_update_steps_and_failure(self):
        with patch.object(stack, "command") as cmd, patch.object(stack, "fast_forward") as sync:
            sync.return_value = "b" * 40
            cmd.side_effect = lambda *args, **kw: ("id running sha256:old" if args[1] == "inspect" else "id")
            stack.update("work", lambda _: None)
            calls = [call.args for call in cmd.call_args_list]
            sync.assert_called_once()
            self.assertLess(calls.index(("docker", "image", "tag", "sha256:old", "arendai-rollback/agents-work:previous")),
                            calls.index(("./agentctl", "work", "build", "--pull", "--build-arg", "STACK_REVISION=" + "b" * 40)))
            self.assertIn(("./agentctl", "work", "up", "-d", "--force-recreate", "--no-deps",
                           "--no-build", "--pull", "never", "--wait", "--wait-timeout", "90",
                           "agents"), calls)
            self.assertEqual(calls[-1], ("docker", "exec", "agents-work", "/usr/bin/python3", "-I", "-c", stack.PROBE))
        with patch.object(stack, "command") as cmd, patch.object(stack, "fast_forward", return_value="b" * 40):
            cmd.side_effect = ["id running sha256:old", "id", "", stack.OperationError("build failed"), "id running", ""]
            with self.assertRaisesRegex(stack.OperationError, "Poprzedni kontener działa i odpowiada"):
                stack.update("work", lambda _: None)
            self.assertFalse(any("up" in c.args for c in cmd.call_args_list))
            cmd.side_effect = ["id running sha256:old", "other-id", "id running", ""]
            with self.assertRaisesRegex(stack.OperationError, "Compose"):
                stack.update("work", lambda _: None)
            cmd.reset_mock()
            with self.assertRaises(stack.OperationError):
                stack.update("list", lambda _: None)
            cmd.assert_not_called()

    def test_deploy_fast_forwards_only_a_clean_main(self):
        upstream = self.root / "upstream"
        deployment = self.root / "deployment"

        def git(*args):
            return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL, text=True).strip()

        def commit(repo, message):
            git("-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                "commit", "--allow-empty", "-m", message)

        git("init", "-b", "main", upstream)
        commit(upstream, "initial")
        git("clone", upstream, deployment)
        commit(upstream, "approved")
        with patch.object(stack, "ROOT", deployment):
            stack.fast_forward()
            self.assertEqual(git("-C", deployment, "rev-parse", "HEAD"), git("-C", upstream, "rev-parse", "HEAD"))
            pending = deployment / "operator-change"
            pending.touch()
            with self.assertRaises(stack.OperationError):
                stack.fast_forward()
            self.assertTrue(pending.exists())
            pending.unlink()
            commit(deployment, "local-only")
            with self.assertRaises(stack.OperationError):
                stack.fast_forward()

    def test_legacy_reviewer_cannot_be_updated_or_restored(self):
        self.assertEqual(stack.inventory(), {"work": "agents-work"})
        (self.root / "instances/reviewer.env").touch()
        self.assertEqual(stack.inventory(), {"work": "agents-work"})
        with patch.object(stack, "command") as command:
            for operation in (stack.update, stack.rollback):
                with self.assertRaises(stack.OperationError):
                    operation("reviewer", lambda _: None)
            command.assert_not_called()

    def test_queue_recovers_from_service_restart(self):
        self.jobs.enqueue("id1", "work")
        self.assertEqual(Jobs(self.jobs.path).take()["target"], "work")
        after = Jobs(self.jobs.path)
        self.assertIsNone(after.take())
        self.assertEqual(after.recent()[0]["state"], "interrupted")
        after.enqueue("id2", "work")
        job = after.take()
        after.stage(job["id"], "Install")
        after.finish(job["id"], "failed", "error")
        self.assertEqual(after.recent()[0]["stage"], "Install — error")

    def test_transient_database_error_does_not_repeat_deployment(self):
        self.jobs.enqueue("id", "work")
        panel = server.Panel(self.jobs)
        finish = self.jobs.finish
        job = self.jobs.take()

        def finish_on_retry(*args):
            if save.call_count == 1:
                raise sqlite3.OperationalError("database is busy")
            finish(*args)
            panel.stop.set()

        with patch.object(self.jobs, "take", side_effect=[sqlite3.OperationalError(), job]), \
                patch.object(self.jobs, "finish", side_effect=finish_on_retry) as save, \
                patch.object(panel, "wait_for_database") as retry, patch.object(stack, "update") as deploy:
            panel.work()
        self.assertEqual(self.jobs.recent()[0]["state"], "success")
        self.assertEqual(retry.call_count, 2)
        deploy.assert_called_once()

    def test_stage_write_failure_and_shutdown_preserve_completed_update(self):
        self.jobs.enqueue("id", "work")
        panel = server.Panel(self.jobs)

        def deploy(target, record_stage):
            self.assertEqual(target, "work")
            record_stage("Building")
            panel.stop.set()

        with patch.object(self.jobs, "stage", side_effect=sqlite3.OperationalError()), \
                patch.object(stack, "update", side_effect=deploy):
            panel.work()
        self.assertEqual(self.jobs.recent()[0]["state"], "success")

    def test_iphone_install_assets_and_updates_over_https(self):
        cert, key = self.root / "cert.pem", self.root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", key, "-out", cert], check=True, capture_output=True)
        context = ssl.create_default_context(cafile=str(cert))
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd:
            server.configure_transport(httpd, (cert, key))
            httpd.digest = hashlib.sha256(b"admin:test").digest()
            httpd.panel = server.Panel(self.jobs)
            name = 'Łódź & "QA" <test>'
            server.configure_display(httpd, name)
            thread = threading.Thread(target=httpd.serve_forever)
            thread.start()

            def send(method, path, body=None, **headers):
                with closing(http.client.HTTPSConnection(*httpd.server_address, context=context)) as client:
                    client.request(method, path, body, headers)
                    response = client.getresponse()
                    if response.status == 401:
                        self.assertEqual(response.getheader("WWW-Authenticate"), 'Basic realm="T3 agents", charset="UTF-8"')
                    return response.status, response.getheader("Content-Type"), response.read()

            try:
                status, mime, body = send("GET", "/manifest.webmanifest")
                self.assertEqual((status, mime), (200, "application/manifest+json"))
                manifest = json.loads(body)
                self.assertEqual((manifest["short_name"], manifest["name"]), (name, name + " · Panel agentów"))
                self.assertEqual((manifest["start_url"], manifest["display"]), ("/", "standalone"))
                icons = {icon["src"]: int(icon["sizes"].split("x")[0]) for icon in manifest["icons"]}
                self.assertEqual(set(icons.values()), {192, 512})
                for url, size in {**icons, "/apple-touch-icon.png": 180}.items():
                    status, mime, data = send("GET", url)
                    self.assertEqual((status, mime, data[:8]), (200, "image/png", b"\x89PNG\r\n\x1a\n"))
                    self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))
                status, mime, worker = send("GET", "/sw.js")
                self.assertEqual((status, mime), (200, "text/javascript; charset=utf-8"))
                self.assertIn(json.dumps(name).encode(), worker)
                self.assertEqual(send("GET", "/manifest.webmanifest", Host="unknown")[0], 403)
                for url in ("/", "/?signin"):
                    status, mime, body = send("GET", url)
                    self.assertEqual((status, mime), (401, "text/html; charset=utf-8"))
                    self.assertIn(html.escape(name).encode(), body)
                    self.assertIn(b'href="/?signin"', body)
                for url in ("/api/status", "/api/usage/work", "/api/usage/work/runs", "/pr-review"):
                    self.assertEqual(send("GET", url)[0], 401)
                headers = {"Authorization": "Basic " + base64.b64encode(b"admin:test").decode(),
                           "Content-Type": "application/json"}
                self.assertEqual(send("GET", "/?signin", **headers), send("GET", "/", **headers))
                self.assertEqual(send("GET", "/pr-review", **headers)[0], 404)
                self.assertEqual(send("GET", "/api/usage/reviewer", **headers)[0], 404)
                with patch.object(server.usage, "read", return_value={"models": []}) as reader:
                    self.assertEqual(send("GET", "/api/usage/work?target=other", **headers)[0], 404)
                    status, _, body = send("GET", "/api/usage/work", **headers)
                    reader.assert_called_once_with("work", runs=False)
                    self.assertEqual((status, json.loads(body)), (200, {"models": []}))
                    self.assertEqual(send("GET", "/api/usage/work/runs", **headers)[0], 200)
                    reader.assert_called_with("work", runs=True)
                    self.assertEqual(send("GET", "/api/usage/work/runs/other", **headers)[0], 404)
                    reader.side_effect = stack.OperationError("private path")
                    status, _, body = send("GET", "/api/usage/work", **headers)
                    self.assertEqual(status, 503)
                    self.assertNotIn(b"private path", body)
                page = send("GET", "/", **headers)[2].decode()
                self.assertNotIn("pr-review", page)
                self.assertIn(f'<title>{html.escape(name)} · Panel agentów</title>', page)
                self.assertIn(f'name="apple-mobile-web-app-title" content="{html.escape(name)}"', page)
                self.assertNotIn("{{PANEL_NAME}}", page)
                job_id = "d" * 32
                for url in ("/?job=" + job_id, "/?signin&job=" + job_id):
                    status, mime, body = send("GET", url)
                    self.assertEqual((status, mime), (401, "text/html; charset=utf-8"))
                    self.assertIn(f'href="/?signin&amp;job={job_id}"'.encode(), body)
                    self.assertEqual(send("GET", url, **headers), send("GET", "/", **headers))
                deferred = json.dumps({"target": "work", "id": job_id, "mode": "idle"})
                self.assertEqual(send("POST", "/api/updates", deferred, Origin=httpd.origin, **headers)[0], 202)
                self.assertEqual(send("POST", "/api/cancel", json.dumps({"id": job_id}),
                                      Origin="https://elsewhere", **headers)[0], 403)
                self.assertEqual(send("POST", "/api/cancel", json.dumps({"id": job_id}),
                                      Origin=httpd.origin, **headers)[0], 202)
                self.assertEqual(send("GET", "/api/jobs/" + job_id)[0], 401)
                self.assertEqual(json.loads(send("GET", "/api/jobs/" + job_id, **headers)[2])["state"], "cancelled")
                for mode in ("now", "idle", "rollback"):
                    legacy = json.dumps({"target": "reviewer", "id": "e" * 32, "mode": mode})
                    self.assertEqual(send("POST", "/api/updates", legacy, Origin=httpd.origin, **headers)[0], 400)
                sub = {"endpoint": "https://web.push.apple.com/example", "keys": {
                    "auth": base64.urlsafe_b64encode(bytes(16)).decode().rstrip("="),
                    "p256dh": base64.urlsafe_b64encode(b"\x04" + bytes(64)).decode().rstrip("=")}}
                self.assertEqual(send("POST", "/api/subscribe", json.dumps(sub), Origin=httpd.origin, **headers)[0], 503)
                httpd.panel.notifier = unittest.mock.Mock(public="example")
                for path, data in [("/api/subscribe", sub), ("/api/unsubscribe", {"endpoint": sub["endpoint"]})]:
                    self.assertEqual(send("POST", path, json.dumps(data), Origin=httpd.origin, **headers)[0], 200)
                    with self.jobs.db() as db:
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0],
                                         1 if path == "/api/subscribe" else 0)
                body = json.dumps({"target": "work", "id": "a" * 32})
                self.assertEqual(send("POST", "/api/updates", body, Origin="http://" + httpd.authority,
                                      **headers)[0], 403)
                self.assertEqual(send("POST", "/api/updates", body, Origin=httpd.origin, **headers)[0], 202)
            finally:
                httpd.shutdown()
                thread.join()

    def test_authenticated_http_and_job_retries(self):
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd:
            server.configure_transport(httpd, None)
            httpd.digest = hashlib.sha256(b"admin:test").digest()
            httpd.panel = server.Panel(self.jobs)
            httpd.assets = {}
            t = threading.Thread(target=httpd.serve_forever)
            t.start()
            def send(method, path, body=None, auth=True, **extra):
                headers = {"Content-Type": "application/json", "Origin": "http://" + httpd.authority}
                if auth:
                    headers["Authorization"] = "Basic " + base64.b64encode(b"admin:test").decode()
                client = http.client.HTTPConnection(*httpd.server_address)
                try:
                    client.request(method, path, body, {**headers, **extra})
                    response = client.getresponse()
                    response.read()
                    return response.status
                finally:
                    client.close()
            try:
                body = json.dumps({"target": "work", "id": "a" * 32})
                for period in ("1h", "24h", "7d"):
                    path = "/api/status?range=" + period
                    self.assertEqual(send("GET", path, auth=False), 401)
                    self.assertEqual(send("GET", path), 200)
                self.assertEqual(send("GET", "/api/status?range=1y"), 404)
                self.assertEqual(send("GET", "/api/status", auth=False), 401)
                self.assertEqual(send("GET", "/api/status", Host="example.org"), 403)
                self.assertEqual(send("POST", "/api/updates", body, Origin="http://example.org"), 403)
                self.assertEqual(send("POST", "/api/updates", body, **{"Content-Type": "text/plain"}), 403)
                self.assertEqual(send("POST", "/api/updates", body.replace("work", "../other")), 400)
                self.assertEqual(send("GET", "/api/status"), 200)
                self.assertEqual(send("POST", "/api/updates", body), 202)
                self.assertEqual(send("POST", "/api/updates", body), 202)
                self.assertEqual(send("POST", "/api/updates", body.replace("a" * 32, "b" * 32)), 409)
                self.assertEqual(len(self.jobs.recent()), 1)
            finally:
                httpd.shutdown()
                t.join()


if __name__ == "__main__":
    unittest.main()
