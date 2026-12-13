"""Read active runs from a T3 0.1.15 instance. Executed inside the agents container."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3


def activity(database):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        rows = db.execute("""
            SELECT substr(t.title, 1, 200), r.provider, r.status, r.requested_at, count(*) OVER ()
            FROM orchestration_v2_projection_runs AS r
            JOIN orchestration_v2_projection_threads AS t USING (thread_id)
            WHERE r.completed_at IS NULL AND t.deleted_at IS NULL
              AND r.status IN ('queued', 'preparing', 'starting', 'running', 'waiting')
            ORDER BY r.requested_at DESC LIMIT 25
        """).fetchall()
    return {
        "total": rows[0][4] if rows else 0,
        "tasks": [dict(title=title, provider=provider, status=status, since=since)
                  for title, provider, status, since, _ in rows],
    }


if __name__ == "__main__":
    root = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3")
    print(json.dumps(activity(root / "userdata" / "statev2.sqlite")))
