"""Summarize finished runs inside a T3 0.1.18 container without reading message or tool bodies."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import time


def run_usage(database, since, until):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.row_factory = sqlite3.Row
        deadline = time.monotonic() + 10
        db.set_progress_handler(lambda: time.monotonic() >= deadline, 10000)
        # T3 stores ISO timestamps in UTC. Count each run in the period when it ended.
        # The non-negative inline_work_output flag lets SQLite use T3's covering index.
        rows = db.execute("""
            WITH runs AS (
                SELECT r.thread_id, r.run_id, r.provider, r.status, r.completed_at,
                       json_extract(r.payload_json, '$.modelSelection.model') AS model,
                       json_extract(r.payload_json, '$.startedAt') AS started
                FROM orchestration_v2_projection_runs AS r
                JOIN orchestration_v2_projection_threads AS t USING (thread_id)
                WHERE t.deleted_at IS NULL AND r.status IN ('completed','interrupted','failed','cancelled')
                  AND r.completed_at >= ? AND r.completed_at < date(?, '+1 day')
            ), durations AS (
                SELECT *, CASE WHEN started GLOB '????-??-??T*Z' AND julianday(started) <= julianday(completed_at)
                               THEN (julianday(completed_at) - julianday(started)) * 86400 END AS elapsed
                FROM runs WHERE status != 'cancelled' OR started IS NOT NULL
            )
            SELECT provider, model, COUNT(*) AS runs,
                   CASE WHEN COUNT(elapsed) = COUNT(*) THEN CAST(round(sum(elapsed)) AS INTEGER) END AS seconds,
                   SUM((SELECT COUNT(*) FROM orchestration_v2_projection_turn_items AS i
                        WHERE i.run_id = d.run_id AND i.thread_id = d.thread_id AND i.inline_work_output >= 0
                          AND i.type IN ('command_execution','file_change','file_search','web_search','dynamic_tool')
                   )) AS tools,
                   SUM((SELECT COUNT(*) FROM orchestration_v2_projection_subagents AS s
                        WHERE s.thread_id = d.thread_id AND s.run_id = d.run_id)) AS subagents
            FROM durations AS d
            GROUP BY provider, model ORDER BY seconds DESC, provider, model LIMIT 129
        """, (since, until))
        return [dict(row) for row in rows]


if __name__ == "__main__":
    root = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3")
    print(json.dumps(run_usage(root / "userdata" / "statev2.sqlite", sys.argv[1], sys.argv[2])))
