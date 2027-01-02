#!/usr/bin/env python3
"""Exercise the on-demand usage reader with synthetic T3 output only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "panel"))
import stack
import usage
import run_usage


def bucket(**values):
    row = dict(day="2027-01-02", provider="codex", model="gpt-6", records=2,
               costUsd=0.25, costSource="modelPriced", unpricedRecords=0,
               totals=dict(uncachedInputTokens=10, cachedInputTokens=5, cacheCreationTokens=3,
                           outputTokens=8, reasoningTokens=4), sourcePath="private-path")
    return {**row, **values}


def report(*rows, **values):
    data = dict(contractVersion=6, timeZone="UTC", sinceDay="2026-12-27", untilDay="2027-01-02",
                costKind="api-equivalent", buckets=rows, pricing={"status": "fresh"},
                unpricedRecords=0, costUsd=0.25 * len(rows),
                sources=[{"status": "ok", "fingerprint": {"hostId": "private-host"}}])
    return json.dumps({**data, **values})


class Usage(unittest.TestCase):
    def setUp(self):
        usage._cache.clear()
        self.addCleanup(usage._cache.clear)
        inventory = patch.object(stack, "inventory", return_value={k: "agents-" + k for k in "abc"})
        command = patch.object(stack, "command", return_value=report(bucket()))
        clock = patch.object(usage, "datetime", wraps=datetime)
        for item in (inventory, command, clock):
            self.addCleanup(item.stop)
        self.targets = inventory.start().return_value
        self.command = command.start()
        self.now = clock.start().now
        self.now.return_value = datetime(2027, 1, 2, 23, 59, tzinfo=timezone.utc)

    def test_scoped_command_and_only_aggregate_fields(self):
        self.command.return_value = report(bucket(), bucket(day="2026-12-27"),
                                           bucket(provider="claude", model="opus"))
        result = usage.read("a")
        self.command.assert_called_once_with("docker", "exec", "agents-a", "t3", "usage", "cost",
                                             "--since", "2026-12-27", "--until", "2027-01-02",
                                             timeout=35, limit=2 * 1024 * 1024)
        self.now.assert_called_once_with(timezone.utc)
        self.assertEqual(result, dict(since="2026-12-27", until="2027-01-02", partial=False, unpriced=0,
                                      models=[dict(provider="claude", model="opus", input=18, cached=5,
                                                   output=8, records=2, cost=0.25),
                                              dict(provider="codex", model="gpt-6", input=36, cached=10,
                                                   output=16, records=4, cost=0.5)]))

    def test_runs_have_an_independent_cache_and_reject_unexpected_fields(self):
        costs = usage.read("a")
        row = dict(provider="codex", model="gpt-6", runs=1, seconds=23, tools=4, subagents=1)
        for sample in ([dict(row, title="private")], [dict(row, tools=True)], [dict(row, runs=0)],
                       [dict(row, seconds=-1)], [dict(row, model="<script>")], [row] * 129, {}):
            self.command.return_value = json.dumps(sample)
            with self.assertRaises(stack.OperationError):
                usage.read("a", runs=True)
        self.command.return_value = json.dumps([row])
        runs = usage.read("a", runs=True)
        self.assertEqual(runs, dict(since="2026-12-27", until="2027-01-02", models=[row]))
        self.command.assert_called_with("docker", "exec", "agents-a", "/usr/local/bin/python3", "-I", "-c",
                                        usage.RUN_USAGE, "2026-12-27", "2027-01-02", timeout=15, limit=65536)
        self.command.reset_mock()
        self.assertEqual(usage.read("a"), costs)
        self.assertEqual(usage.read("a", runs=True), runs)
        self.command.assert_not_called()

    def test_run_metadata_uses_completion_day_and_counts_steps_once(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "statev2.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                # Deliberately omit titles, messages and tool payloads from this projection.
                db.executescript("""
                    CREATE TABLE orchestration_v2_projection_threads (thread_id, deleted_at);
                    CREATE TABLE orchestration_v2_projection_runs
                        (run_id, thread_id, provider, status, completed_at, payload_json);
                    CREATE TABLE orchestration_v2_projection_turn_items
                        (thread_id, run_id, type, inline_work_output);
                    CREATE TABLE orchestration_v2_projection_subagents (thread_id, run_id);
                    INSERT INTO orchestration_v2_projection_threads VALUES (1, NULL), (2, 'deleted');
                    INSERT INTO orchestration_v2_projection_subagents VALUES (1,1),(1,1),(2,5);
                    INSERT INTO orchestration_v2_projection_turn_items VALUES
                        (1,1,'file_search',0), (1,1,'web_search',0), (1,1,'dynamic_tool',1),
                        (1,1,'command_execution',0), (1,1,'file_change',0), (1,1,'subagent',0),
                        (1,1,'assistant_message',0), (1,2,'dynamic_tool',0), (2,5,'dynamic_tool',0);
                """)

                def add(rid, status, start, end, model="one", thread=1):
                    meta = dict(startedAt=start, modelSelection={"model": model}, extra="private")
                    db.execute("INSERT INTO orchestration_v2_projection_runs VALUES (?,?,?,?,?,?)",
                               (rid, thread, "codex", status, end, json.dumps(meta)))

                start = "2027-01-02T23:59:40.000Z"
                end = "2027-01-02T23:59:59.000Z"
                add(1, "completed", "2026-12-26T23:59:58Z", "2026-12-27T00:00:00Z")
                add(2, "failed", start, end)
                add(3, "interrupted", start, end, model="two")
                add(4, "running", start, None)
                add(5, "completed", start, end, thread=2)
                add(6, "cancelled", None, end)
                add(7, "completed", start, "2027-01-03T00:00:00Z")
                add(8, "rolled_back", start, end)
                add(9, "completed", None, end, model=None)
                add(10, "completed", "2026-12-26T23:58:00Z", "2026-12-26T23:59:59Z")
            rows = run_usage.run_usage(path, "2026-12-27", "2027-01-02")
            self.assertEqual(rows, [
                dict(provider="codex", model="one", runs=2, seconds=21, tools=6, subagents=2),
                dict(provider="codex", model="two", runs=1, seconds=19, tools=0, subagents=0),
                dict(provider="codex", model=None, runs=1, seconds=None, tools=0, subagents=0)])
            self.assertEqual(run_usage.run_usage(path, "2027-01-04", "2027-01-10"), [])
            with self.assertRaises(sqlite3.OperationalError):
                run_usage.run_usage(path.parent / "absent", "2027-01-04", "2027-01-10")
            self.assertFalse((path.parent / "absent").exists())

    def test_unpriced_is_unknown_even_with_other_priced_rows(self):
        self.command.return_value = report(bucket(unpricedRecords=1), bucket(), unpricedRecords=1)
        result = usage.read("a")
        self.assertTrue(result["partial"])
        self.assertEqual(result["unpriced"], 1)
        self.assertIsNone(result["models"][0]["cost"])
        self.command.return_value = report(bucket(), bucket(provider="claude", costSource="providerReported"),
                                           pricing={"status": "unavailable"})
        result = usage.read("b")
        self.assertTrue(result["partial"])
        self.assertEqual([r["cost"] for r in result["models"]], [0.25, None])
        self.command.return_value = report(sources=[])
        self.assertEqual(usage.read("c"), dict(since="2026-12-27", until="2027-01-02", partial=True,
                                               unpriced=0, models=[]))

    def test_malformed_data_never_populates_cache(self):
        for raw in ("oops", "null", report(contractVersion=5), report(timeZone="local"),
                    report(untilDay="2027-01-01"), report(bucket(day="2026-12-32")),
                    report(bucket(day="2026-12-26")), report(bucket(model="x" * 121)),
                    report(bucket(provider="<script>")), report(bucket(records=True)),
                    report(bucket(costUsd=float("inf"))), report(bucket(costUsd=float("nan"))),
                    report(bucket(unpricedRecords=3), unpricedRecords=3), report(unpricedRecords=1),
                    report(*([bucket()] * 2049)), report(bucket(totals={})),
                    report(*(bucket(model=str(i)) for i in range(129)))):
            with self.subTest(sample=raw[:90]), self.assertRaises(stack.OperationError):
                self.command.return_value = raw
                usage.read("a")
        self.command.side_effect = [stack.OperationError("offline"), report(bucket(), sources=[{"status": "partial"}])]
        with self.assertRaises(stack.OperationError):
            usage.read("a")
        self.assertTrue(usage.read("a")["partial"])

    def test_cache_expires_on_time_date_or_target_removal(self):
        with patch.object(usage.time, "monotonic", return_value=100) as clock:
            usage.read("a")
            clock.return_value = 399
            usage.read("a")
            self.assertEqual(self.command.call_count, 1)
            clock.return_value = 401
            usage.read("a")
            self.assertEqual(self.command.call_count, 2)
            self.now.return_value = datetime(2027, 1, 3, tzinfo=timezone.utc)
            self.command.return_value = report(sinceDay="2026-12-28", untilDay="2027-01-03")
            self.assertEqual(usage.read("a")["until"], "2027-01-03")
            del self.targets["a"]
            with self.assertRaises(KeyError):
                usage.read("a")
            self.assertEqual(self.command.call_count, 3)

    def test_parallel_reads_are_shared_and_bounded(self):
        started = threading.Barrier(3)
        finish = threading.Event()

        def delayed(*args, **kwargs):
            started.wait(timeout=5)
            finish.wait(timeout=5)
            return report(bucket())

        self.command.side_effect = delayed
        with ThreadPoolExecutor(max_workers=3) as pool:
            first, second = [pool.submit(usage.read, target) for target in "ab"]
            started.wait(timeout=5)
            try:
                again = pool.submit(usage.read, "a")
                with self.assertRaises(stack.OperationError):
                    usage.read("c")
            finally:
                finish.set()
            self.assertEqual(first.result(), again.result())
            self.assertEqual(first.result(), second.result())
        self.assertEqual(self.command.call_count, 2)


if __name__ == "__main__":
    unittest.main()
