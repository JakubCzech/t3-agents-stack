#!/usr/bin/env python3
"""Exercise durable panel operations with synthetic readings, Git and push services."""
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "panel"))
from jobs import Busy, Jobs
import push
import server
import stack
import telemetry
import versions


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "state.db"

    def test_existing_database_migration_and_atomic_claim_or_cancel(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY,target TEXT,state TEXT,stage TEXT,created INTEGER,finished INTEGER)")
            db.execute("INSERT INTO jobs VALUES ('old','work','queued','',1,NULL)")
        jobs = Jobs(self.path)
        self.assertEqual(jobs.take()["mode"], "now")
        jobs.finish("old", "success", "done")
        jobs.enqueue("idle", "work", "idle")
        jobs.enqueue("idle", "work", "idle")
        with self.assertRaises(Busy):
            jobs.enqueue("idle", "work", "now")
        after = Jobs(self.path)
        self.assertIsNone(after.take())
        self.assertEqual(after.waiting()["id"], "idle")
        gate = threading.Barrier(2)
        def cancel():
            gate.wait()
            try:
                after.cancel("idle")
            except Busy:
                pass
        thread = threading.Thread(target=cancel)
        thread.start()
        gate.wait()
        claimed = after.take("idle")
        thread.join()
        self.assertEqual(after.get("idle")["state"], "running" if claimed else "cancelled")
        if not claimed:
            after.cancel("idle")
        self.assertEqual(after.get("old")["state"], "success")

    def test_upgrade_releases_old_service_jobs_but_preserves_results_by_id(self):
        jobs = Jobs(self.path)
        jobs.enqueue("running", "reviewer")
        jobs.take()
        jobs = Jobs(self.path)
        jobs.enqueue("queued", "reviewer")
        with jobs.db() as db:
            db.execute("INSERT INTO metrics VALUES ('reviewer', 6000, 20, 128)")
        jobs = Jobs(self.path)
        self.assertIsNone(jobs.take())
        self.assertEqual(jobs.get("running")["state"], "interrupted")
        self.assertEqual(jobs.get("queued")["state"], "cancelled")
        self.assertEqual(jobs.recent(), [])
        self.assertEqual(telemetry.history(jobs, 6000), {})
        jobs.enqueue("fresh", "work")
        self.assertEqual(jobs.take()["target"], "work")

    def test_idle_waits_for_observable_zero_before_build_and_before_recreate(self):
        jobs = Jobs(self.path)
        jobs.enqueue("idle", "work", "idle")
        panel = server.Panel(jobs)
        with patch.object(stack, "inventory", side_effect=OSError()), patch.object(panel.stop, "wait"):
            self.assertIsNone(panel.next_job())
            self.assertEqual(jobs.get("idle")["state"], "queued")
        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "container_activity", side_effect=[None, {"total": 1}, {"total": 0}]), \
                patch.object(panel.stop, "wait"):
            self.assertIsNone(panel.next_job())
            self.assertIsNone(panel.next_job())
            self.assertEqual(panel.next_job()["id"], "idle")
        called = []
        def command(*args, **kwargs):
            called.append(args)
            return "cid running image" if args[1] == "inspect" else "cid"
        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "fast_forward", return_value="b" * 40), \
                patch.object(stack, "command", side_effect=command), \
                patch.object(stack, "container_activity", return_value=None) as activity:
            with self.assertRaises(stack.NotIdle) as error:
                stack.update("work", lambda _: None, idle=True)
            jobs.defer("idle", str(error.exception))
            self.assertTrue(any("build" in args for args in called))
            self.assertFalse(any("up" in args for args in called))
            activity.assert_called_once_with("cid")
        self.assertEqual(Jobs(self.path).waiting()["id"], "idle")
        jobs.cancel("idle")
        self.assertIsNone(jobs.take("idle"))

    def test_worker_returns_to_queue_when_activity_changes_during_build(self):
        jobs = Jobs(self.path)
        jobs.enqueue("idle", "work", "idle")
        panel = server.Panel(jobs)
        def finish_build(target, stage, *, idle):
            self.assertTrue(idle)
            panel.stop.set()
            raise stack.NotIdle("New task during build")
        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "container_activity", return_value={"total": 0}), \
                patch.object(stack, "update", side_effect=finish_build):
            panel.work()
        self.assertEqual(jobs.waiting()["id"], "idle")
        self.assertEqual(jobs.get("idle")["stage"], "New task during build")
        jobs.cancel("idle")

    def test_idle_job_waits_if_configuration_becomes_unreadable_after_claim(self):
        jobs = Jobs(self.path)
        jobs.enqueue("idle", "work", "idle")
        panel = server.Panel(jobs)
        def inventory():
            if jobs.get("idle")["state"] == "running":
                panel.stop.set()
                raise PermissionError()
            return {"work": "agents-work"}
        with patch.object(stack, "inventory", side_effect=inventory), patch.object(stack, "require_idle"), \
                patch.object(stack, "command") as command:
            panel.work()
        command.assert_not_called()
        self.assertEqual(jobs.waiting()["id"], "idle")

    def test_failure_diagnosis_distinguishes_new_stopped_and_unknown(self):
        for result, fragment in [
            (["old running", ""], "Poprzedni kontener działa i odpowiada"),
            (["new running", stack.OperationError()], "Nowy kontener działa, ale test HTTP"),
            (["old exited"], "Poprzedni kontener: exited"),
            ([stack.OperationError()], "Nie udało się potwierdzić"),
        ]:
            with self.subTest(fragment=fragment), patch.object(stack, "command", side_effect=result):
                self.assertIn(fragment, stack.diagnosis("agents-work", "old"))

    def test_metric_buckets_units_gaps_expiry_and_restart(self):
        jobs = Jobs(self.path)
        def record(at, cpu, memory):
            telemetry.record(jobs, {"sampled": at, "instances": [{"target": "work", "stats":
                {"cpu": cpu, "memory": memory + " / 4GiB"}}]})
        record(6000, "0%", "0B")
        record(6060, "20%", "512MiB")
        record(6085, "225%", "1GiB")
        record(6120, "NaN%", "1MB")
        record(9600, "30%", "2MB")
        self.assertEqual(telemetry.history(Jobs(self.path), 9600)["work"],
                         [[6060, 225.0, 1024.0], [9600, 30.0, 1.91]])
        self.assertEqual(telemetry.history(jobs, 14000), {})

    def test_host_disk_uses_checkout_mount_and_keeps_history_independent_of_docker(self):
        jobs = Jobs(self.path)
        panel = server.Panel(jobs)
        instance = {"target": "work", "stats": {"cpu": "10%", "memory": "32MiB / 4GiB"}}

        def sample(now, usage, docker_available=True, docker_time=None):
            with patch.object(server.time, "time", return_value=now), \
                    patch.object(stack, "snapshot", return_value={"sampled": now if docker_time is None else docker_time,
                                                                  "instances": [instance]},
                                 side_effect=None if docker_available else stack.OperationError()), \
                    patch.object(telemetry.shutil, "disk_usage", side_effect=[usage]) as read_disk:
                panel.sample()
                read_disk.assert_called_once_with(stack.ROOT)

        sample(6000, (1000, 100, 850), docker_available=False)
        self.assertIsNone(panel.status["sampled"])
        self.assertEqual(telemetry.history(jobs, 6000), {})
        self.assertEqual(telemetry.disk_history(jobs, 6000), [[6000, 10.0]])
        sample(6030, (1000, 250, 700))
        self.assertEqual(panel.status["disk"], {"total": 1000, "used": 250, "free": 700, "percent": 25.0})
        sample(6120, OSError(), docker_time=6119)
        self.assertIsNone(panel.status["disk"])
        self.assertNotIn("issue", panel.status)
        sample(6121, (1000, 900, 50), docker_available=False)
        self.assertEqual(telemetry.disk_history(Jobs(self.path), 6120), [[6000, 25.0], [6120, 90.0]])
        self.assertEqual([row[0] for row in telemetry.history(jobs, 6120)["work"]], [6000, 6060])
        self.assertEqual(telemetry.disk_history(jobs, 6045), [[6000, 25.0]])
        self.assertEqual([row[0] for row in telemetry.history(jobs, 6045)["work"]], [6000])
        sample(9600, (0, 0, 0), docker_available=False)
        self.assertIsNone(panel.status["disk"])
        self.assertEqual(telemetry.disk_history(jobs, 9600), [[6120, 90.0]])
        self.assertEqual(telemetry.disk_history(jobs, 9600, "24h"), [[5460, 25.0], [6060, 90.0]])
        sample(6000 + 7 * 86400, OSError(), docker_available=False)
        with jobs.db() as db:
            self.assertEqual([row[0] for row in db.execute("SELECT minute FROM disk_metrics")], [6120])
            self.assertEqual([row[0] for row in db.execute("SELECT minute FROM metrics")], [6060])

    def test_long_ranges_keep_peaks_gaps_and_exclude_future_samples(self):
        jobs = Jobs(self.path)
        end = 15 * 86400
        for period, duration, step in (("24h", 86400, 600), ("7d", 604800, 3600)):
            with self.subTest(period=period), jobs.db() as db:
                start = end - duration + 60
                db.execute("DELETE FROM metrics")
                db.execute("DELETE FROM disk_metrics")
                points = [(start - 60, 99, 99), (start, 5, 10), (start + step - 60, 30, 2),
                          (start + step * 2, 0, 0), (end, 15, 20), (end + 60, 99, 99)]
                db.executemany("INSERT INTO metrics VALUES ('work', ?, ?, ?)", points)
                db.execute("INSERT INTO metrics VALUES ('other', ?, 100, 200)", (start,))
                db.executemany("INSERT INTO disk_metrics VALUES (?, ?)", [(t, cpu) for t, cpu, _ in points])
                db.commit()
                expected = [[start, 30, 10], [start + step * 2, 0, 0], [end - step + 60, 15, 20]]
                self.assertEqual(telemetry.history(jobs, end + 59, period),
                                 {"work": expected, "other": [[start, 100, 200]]})
                self.assertEqual(telemetry.disk_history(jobs, end + 59, period), [row[:2] for row in expected])

    def test_versions_follow_origin_without_moving_checkout(self):
        repo, remote = self.root / "local", self.root / "origin"
        def git(*args):
            return subprocess.check_output(["git", *args], text=True, stderr=subprocess.DEVNULL).strip()
        def commit(title):
            git("-C", remote, "add", ".")
            git("-C", remote, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                "commit", "-m", title)
        git("init", "-b", "main", remote)
        (remote / "compose.yml").write_text("T3_VERSION: ${T3_VERSION:-1.0}")
        commit("First")
        git("clone", remote, repo)
        old = git("-C", repo, "rev-parse", "HEAD")
        (remote / "compose.yml").write_text("T3_VERSION: ${T3_VERSION:-2.0}")
        commit("New version")
        actual = stack.command
        def command(*args, **kwargs):
            if args[0] == "docker":
                if args[1] == "exec":
                    return "0.9"
                return old + "|1.0" if args[-1] == "agents-work" else "|"
            return actual(*args, **kwargs)
        with patch.object(stack, "ROOT", repo), patch.object(stack, "command", side_effect=command), \
                patch.object(stack, "inventory", return_value={"work": "agents-work", "legacy": "agents-old"}):
            result = versions.versions()
        self.assertEqual(result["main"], {"revision": git("-C", remote, "rev-parse", "HEAD"), "version": "2.0"})
        self.assertEqual(git("-C", repo, "rev-parse", "HEAD"), old)
        self.assertEqual(git("-C", repo, "rev-parse", "origin/main"), old)
        self.assertEqual(result["instances"]["legacy"], {"version": "0.9", "revision": None})
        self.assertIn("New version", result["instances"]["work"]["changes"][0])

    def test_push_outbox_retry_without_redeploy_and_unsubscribe(self):
        jobs = Jobs(self.path)
        endpoint = "https://web.push.apple.com/example"
        def encoded(data):
            return base64.urlsafe_b64encode(data).decode().rstrip("=")
        sub = push.subscription({"endpoint": endpoint, "keys": {"auth": encoded(bytes(16)),
                                "p256dh": encoded(b"\x04" + bytes(64))}})
        for address in ("http://web.push.apple.com/a", "https://127.0.0.1/a", "https://web.push.apple.com.example.org/a",
                        "https://u@web.push.apple.com/a", "https://web.push.apple.com:42/a"):
            with self.assertRaises(ValueError):
                push.endpoint(address)
        with jobs.db() as db:
            db.execute("INSERT INTO subscriptions VALUES (?,?)", (endpoint, json.dumps(sub)))
        jobs.enqueue("job", "work")
        jobs.take()
        jobs.finish("job", "failed", "internal diagnostic")
        sender = object.__new__(push.Push)
        sender.vapid, sender.contact, sender.session = None, "mailto:ops@example.org", None
        sender.send = Mock(side_effect=[OSError(), None])
        self.assertTrue(sender.deliver(jobs))
        self.assertFalse(sender.deliver(jobs))
        with jobs.db() as db:
            db.execute("UPDATE deliveries SET due=0")
        self.assertTrue(sender.deliver(jobs))
        self.assertFalse(sender.deliver(jobs))
        self.assertEqual(json.loads(sender.send.call_args.kwargs["data"]), {"id": "job", "state": "failed"})
        self.assertEqual(jobs.get("job")["state"], "failed")
        jobs.enqueue("another", "work")
        jobs.take()
        jobs = Jobs(self.path)
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0], 1)
        expired = RuntimeError()
        expired.response = Mock(status_code=410)
        sender.send.side_effect = expired
        self.assertTrue(sender.deliver(jobs))
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0], 0)
        self.assertFalse(sender.deliver(jobs))

    def test_disk_alert_and_reading_are_published_together(self):
        panel = server.Panel(Jobs(self.path))
        previous = panel.status
        def during_write(*args):
            self.assertIs(panel.status, previous)
            return True
        with patch.object(stack, "snapshot", return_value={"sampled": 6000, "instances": []}), \
                patch.object(telemetry, "host_disk", return_value={"percent": 97}), \
                patch.object(telemetry, "note_disk", side_effect=during_write):
            panel.sample()
        self.assertEqual(panel.status["disk"]["percent"], 97)
        self.assertTrue(panel.status["diskAlert"]["above"])

    def test_disk_alert_notifies_once_each_time_usage_crosses_the_threshold(self):
        jobs = Jobs(self.path)
        panel = server.Panel(jobs, disk_alert=80)
        endpoint = "https://web.push.apple.com/example"
        def encoded(data):
            return base64.urlsafe_b64encode(data).decode().rstrip("=")
        sub = push.subscription({"endpoint": endpoint, "keys": {"auth": encoded(bytes(16)),
                                "p256dh": encoded(b"\x04" + bytes(64))}})
        with jobs.db() as db:
            db.execute("INSERT INTO subscriptions VALUES (?,?)", (endpoint, json.dumps(sub)))

        frozen = int(time.time())

        def sample(percent, target=panel):
            used = int(percent * 10)
            with patch.object(server.time, "time", return_value=frozen), \
                    patch.object(stack, "snapshot", return_value={"sampled": frozen, "instances": []}), \
                    patch.object(telemetry.shutil, "disk_usage", return_value=(1000, used, 1000 - used)):
                target.sample()

        sample(10)
        self.assertEqual(panel.status["diskAlert"], {"threshold": 80, "above": False})
        panel.disk_alert = 5
        sample(10)
        self.assertTrue(panel.status["diskAlert"]["above"])
        panel.disk_alert = 80
        sample(10)
        self.assertFalse(panel.status["diskAlert"]["above"])
        sample(80)
        with jobs.db() as db:
            first_notice = db.execute("SELECT id FROM notices").fetchone()[0]
        sample(95)
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT id FROM notices").fetchone()[0], first_notice)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notices").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0], 1)
        sample(50)
        self.assertFalse(panel.status["diskAlert"]["above"])
        sample(81)
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0], 1)
            percent = db.execute("SELECT percent FROM notices").fetchone()[0]
        self.assertEqual(percent, 81.0)
        sender = object.__new__(push.Push)
        sender.vapid = sender.contact = sender.session = None
        sender.send = Mock()
        self.assertTrue(sender.deliver(jobs))
        self.assertEqual(json.loads(sender.send.call_args.kwargs["data"])["state"], "disk")
        self.assertEqual(json.loads(sender.send.call_args.kwargs["data"])["percent"], 81.0)
        raised = server.Panel(jobs, disk_alert=99)
        sample(99, raised)
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT percent FROM notices").fetchone()[0], 99.0)
        self.assertTrue(sender.deliver(jobs))
        stale = "cd" * 16
        with jobs.db() as db:
            db.execute("INSERT INTO notices (id,state,percent,created) VALUES (?,?,?,?)",
                       (stale, "disk", 99, int(time.time()) - 4000))
            db.execute("INSERT INTO deliveries (job,endpoint,due) VALUES (?,?,0)", (stale, endpoint))
        self.assertFalse(sender.deliver(jobs))
        with jobs.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM deliveries WHERE job=?", (stale,)).fetchone())
        quiet = server.Panel(jobs, disk_alert=None)
        sample(99, quiet)
        self.assertFalse(quiet.status["diskAlert"]["above"])
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notices").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT above FROM disk_alert").fetchone()[0], 0)
        again = server.Panel(jobs, disk_alert=80)
        sample(99, again)
        with jobs.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notices").fetchone()[0], 1)

    def test_disabled_disk_alert_is_cleared_before_push_starts(self):
        jobs = Jobs(self.path)
        endpoint = "https://web.push.apple.com/example"

        def encoded(data):
            return base64.urlsafe_b64encode(data).decode().rstrip("=")

        sub = push.subscription({"endpoint": endpoint, "keys": {"auth": encoded(bytes(16)),
                                "p256dh": encoded(b"\x04" + bytes(64))}})
        notice = "ab" * 16
        with jobs.db() as db:
            db.execute("INSERT INTO subscriptions VALUES (?,?)", (endpoint, json.dumps(sub)))
            db.execute("INSERT INTO notices (id,state,percent,created) VALUES (?,?,?,?)",
                       (notice, "disk", 95, int(time.time())))
            db.execute("INSERT INTO deliveries (job,endpoint,due) VALUES (?,?,0)", (notice, endpoint))
        panel = server.Panel(jobs, disk_alert=None)
        source = Path(server.__file__).read_text()
        self.assertLess(source.index("server.panel.prepare()"), source.index("target=notifier.run"))
        panel.prepare()
        sender = object.__new__(push.Push)
        sender.vapid = sender.contact = sender.session = None
        sender.send = Mock()
        self.assertFalse(sender.deliver(jobs))

    def test_rollback_recreates_the_saved_image_without_building(self):
        calls = []

        def command(*args, **kwargs):
            calls.append((args, kwargs.get("env")))
            if args[:3] == ("docker", "image", "inspect"):
                return "sha256:previous"
            if args[1] == "inspect":
                return "oldid"
            if args[0] == "./agentctl" and "ps" in args:
                return "oldid"
            return ""

        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "command", side_effect=command):
            stack.rollback("work", lambda _stage: None)
        self.assertEqual(calls[0][0][:3], ("docker", "image", "inspect"))
        update = next(item for item in calls if item[0][:3] == ("./agentctl", "work", "up"))
        self.assertEqual(update[1]["IMAGE"], "arendai-rollback/agents-work:previous")
        self.assertIn("--no-build", update[0])
        ps = next(args for args, _env in calls if args[0] == "./agentctl" and "ps" in args)
        self.assertIn("--all", ps)
        self.assertNotIn("--pull always", " ".join(update[0]))
        self.assertFalse(any(args[0] == "git" for args, _env in calls))

        def wrong(*args, **_kwargs):
            if args[:3] == ("docker", "image", "inspect"):
                return "sha256:previous"
            if args[1] == "inspect":
                return "oldid"
            if "ps" in args:
                return "other"
            return ""

        def stopped(*args, **_kwargs):
            if args[:3] == ("docker", "image", "inspect"):
                return "sha256:previous"
            if args[1] == "inspect":
                return "stopped-id"
            if "ps" in args:
                return "" if "--all" not in args else "stopped-id"
            return ""

        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "command", side_effect=stopped):
            stack.rollback("work", lambda _stage: None)
        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "command", side_effect=wrong):
            with self.assertRaisesRegex(stack.OperationError, "Compose"):
                stack.rollback("work", lambda _stage: None)
        def other_service(*args, **_kwargs):
            if args[:3] == ("docker", "image", "inspect"):
                return "sha256:previous"
            if args[1] == "inspect":
                raise stack.OperationError("missing")
            if "ps" in args:
                return "other-id"
            return ""

        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "command", side_effect=other_service):
            with self.assertRaisesRegex(stack.OperationError, "Compose"):
                stack.rollback("work", lambda _stage: None)
        with patch.object(stack, "inventory", return_value={"work": "agents-work"}), \
                patch.object(stack, "command", side_effect=stack.OperationError("missing")):
            with self.assertRaisesRegex(stack.OperationError, "Brak zapisanego"):
                stack.rollback("work", lambda _stage: None)

    def test_rollback_job_does_not_run_an_update(self):
        jobs = Jobs(self.path)
        jobs.enqueue("ab" * 16, "work", "rollback")
        panel = server.Panel(jobs)

        def rollback(target, stage):
            self.assertEqual(target, "work")
            stage("Odtwarzanie poprzedniego obrazu")
            panel.stop.set()

        with patch.object(stack, "rollback", side_effect=rollback) as rolled, patch.object(stack, "update") as updated:
            panel.work()
        rolled.assert_called_once()
        updated.assert_not_called()
        finished = jobs.get("ab" * 16)
        self.assertEqual(finished["state"], "success")
        self.assertIn("poprzednim obrazie", finished["stage"])

    def test_disk_alert_threshold_accepts_a_percent_or_off(self):
        with patch.dict(os.environ, {"AGENTS_DISK_ALERT": "90"}):
            self.assertEqual(server.disk_alert_threshold(), 90)
        with patch.dict(os.environ, {"AGENTS_DISK_ALERT": "0"}):
            self.assertIsNone(server.disk_alert_threshold())
        with patch.dict(os.environ, {"AGENTS_DISK_ALERT": "100"}):
            with self.assertRaises(ValueError):
                server.disk_alert_threshold()


if __name__ == "__main__":
    unittest.main()
