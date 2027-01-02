#!/usr/bin/env python3
"""Exercise the on-demand usage reader with synthetic T3 output only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "panel"))
import stack
import usage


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
