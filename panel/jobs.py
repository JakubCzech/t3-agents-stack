"""A durable, single-file update queue. Only one host update may be outstanding."""

from contextlib import closing, contextmanager
import sqlite3
import time


class Busy(Exception):
    pass


class Jobs:
    def __init__(self, path):
        self.path = path
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, target TEXT NOT NULL, state TEXT NOT NULL,
                    stage TEXT NOT NULL, created INTEGER NOT NULL, finished INTEGER
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_update ON jobs ((1))
                    WHERE state IN ('queued', 'running');
            """)
            db.execute("UPDATE jobs SET state='interrupted', stage=?, finished=? WHERE state='running'",
                       ("Panel został uruchomiony ponownie. Sprawdź stan instancji.", int(time.time())))

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def enqueue(self, job_id, target):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT target FROM jobs WHERE id=?", (job_id,)).fetchone()
            if previous:
                if previous["target"] != target:
                    raise Busy("Identyfikator zlecenia został już użyty.")
                return
            try:
                db.execute("INSERT INTO jobs VALUES (?, ?, 'queued', '', ?, NULL)",
                           (job_id, target, int(time.time())))
            except sqlite3.IntegrityError as exc:
                raise Busy("Trwa już aktualizacja lub inne zlecenie czeka w kolejce.") from exc

    def take(self):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id, target FROM jobs WHERE state='queued'").fetchone()
            if row:
                db.execute("UPDATE jobs SET state='running' WHERE id=?", (row["id"],))
            return row

    def stage(self, job_id, stage):
        with self.db() as db:
            db.execute("UPDATE jobs SET stage=? WHERE id=?", (stage, job_id))

    def finish(self, job_id, state, message):
        with self.db() as db:
            db.execute("""UPDATE jobs SET state=?, stage=CASE WHEN ?='failed' AND stage<>''
                          THEN stage || ' — ' || ? ELSE ? END, finished=? WHERE id=?""",
                       (state, state, message, message, int(time.time()), job_id))

    def recent(self):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 20")]
