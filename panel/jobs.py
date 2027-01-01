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
            if "mode" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN mode TEXT NOT NULL DEFAULT 'now'")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS metrics (
                    target TEXT, minute INTEGER, cpu REAL, memory REAL, PRIMARY KEY(target, minute)
                );
                CREATE INDEX IF NOT EXISTS metrics_minute ON metrics (minute);
                CREATE TABLE IF NOT EXISTS disk_metrics (minute INTEGER PRIMARY KEY, percent REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS subscriptions (endpoint TEXT PRIMARY KEY, subscription TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS deliveries (
                    job TEXT, endpoint TEXT REFERENCES subscriptions(endpoint) ON DELETE CASCADE,
                    attempts INTEGER DEFAULT 0, due INTEGER NOT NULL, PRIMARY KEY(job, endpoint)
                );
                CREATE TABLE IF NOT EXISTS notices (
                    id TEXT PRIMARY KEY, state TEXT NOT NULL, percent REAL, created INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS disk_alert (
                    id INTEGER PRIMARY KEY CHECK (id = 1), above INTEGER NOT NULL, percent REAL NOT NULL
                );
            """)
            # Release the single update slot on upgrade. Old notification links still resolve by job ID.
            db.execute("""UPDATE jobs SET state='cancelled', stage=?, finished=?
                          WHERE target='reviewer' AND state='queued'""",
                       ("Panel nie obsługuje już tej usługi.", int(time.time())))
            for row in db.execute("SELECT id FROM jobs WHERE state='running'").fetchall():
                self.schedule_deliveries(db, row["id"])
            db.execute("UPDATE jobs SET state='interrupted', stage=?, finished=? WHERE state='running'",
                       ("Panel został uruchomiony ponownie. Sprawdź stan instancji.", int(time.time())))

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def enqueue(self, job_id, target, mode="now"):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT target, mode FROM jobs WHERE id=?", (job_id,)).fetchone()
            if previous:
                if previous["target"] != target or previous["mode"] != mode:
                    raise Busy("Identyfikator zlecenia został już użyty.")
                return
            try:
                db.execute("INSERT INTO jobs (id,target,state,stage,created,mode) VALUES (?,?,'queued','',?,?)",
                           (job_id, target, int(time.time()), mode))
            except sqlite3.IntegrityError as exc:
                raise Busy("Trwa już aktualizacja lub inne zlecenie czeka w kolejce.") from exc

    def cancel(self, job_id):
        with self.db() as db:
            cursor = db.execute("""UPDATE jobs SET state='cancelled', finished=?, stage=''
                                   WHERE id=? AND mode='idle' AND state='queued'""", (int(time.time()), job_id))
            if not cursor.rowcount and not db.execute("SELECT 1 FROM jobs WHERE id=? AND state='cancelled'",
                                                       (job_id,)).fetchone():
                raise Busy("Zlecenie już się rozpoczęło lub nie czeka na bezczynność.")

    def waiting(self):
        with self.db() as db:
            return db.execute("SELECT id,target FROM jobs WHERE mode='idle' AND state='queued'").fetchone()

    def defer(self, job_id, reason):
        with self.db() as db:
            db.execute("""UPDATE jobs SET stage=?, state='queued' WHERE id=? AND mode='idle'
                          AND state IN ('queued','running')""", (reason, job_id))

    def take(self, idle_id=None):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT id,target,mode FROM jobs WHERE state='queued'
                                AND (mode IN ('now', 'rollback') OR id=?)""", (idle_id,)).fetchone()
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

            self.schedule_deliveries(db, job_id)

    @staticmethod
    def schedule_deliveries(db, job_id):
        db.execute("DELETE FROM deliveries WHERE job IN (SELECT id FROM jobs WHERE finished < ?)",
                   (int(time.time()) - 3600,))
        db.execute("""INSERT OR IGNORE INTO deliveries(job,endpoint,due)
                      SELECT ?,endpoint,? FROM subscriptions""", (job_id, int(time.time())))

    def get(self, job_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    def recent(self):
        with self.db() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM jobs WHERE target != 'reviewer' ORDER BY rowid DESC LIMIT 20")]
