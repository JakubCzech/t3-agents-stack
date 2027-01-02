"""Seven days of instance and host filesystem measurements in minute buckets."""
import math
import re
import secrets
import shutil
import time

from jobs import Jobs


# Duration and bucket width in seconds. Keep the largest response at 168 points per series.
RANGES = {"1h": (3600, 60), "24h": (86400, 600), "7d": (604800, 3600)}
RETENTION = RANGES["7d"][0]


def host_disk(path):
    try:
        total, used, free = shutil.disk_usage(path)
    except OSError:
        return None
    if not total:
        return None
    return {"total": total, "used": used, "free": free, "percent": round(100 * used / total, 1)}


def memory_mib(text):
    match = re.fullmatch(r"([0-9.]+)\s*([KMGT]?i?B)", text.strip(), re.I)
    if not match:
        raise ValueError("invalid Docker memory reading")
    amount, unit = match.groups()
    unit = unit.upper()
    exponent = "BKMGT".index(unit[0])
    return float(amount) * (1024 if "I" in unit else 1000) ** exponent / 2**20


def record(jobs, snapshot):
    sampled = snapshot["sampled"]
    disk_minute = snapshot.get("diskSampled", sampled) // 60 * 60
    rows = []
    instances = () if snapshot.get("issue") else snapshot["instances"]
    for instance in instances:
        stats = instance["stats"]
        if not stats:
            continue
        try:
            cpu = float(stats["cpu"].removesuffix("%"))
            memory = memory_mib(stats["memory"].split("/")[0])
        except (ValueError, OverflowError):
            continue
        if all(math.isfinite(x) and x >= 0 for x in (cpu, memory)):
            rows.append((instance["target"], sampled // 60 * 60, cpu, memory))
    with jobs.db() as db:
        db.execute("DELETE FROM metrics WHERE minute <= ?", (disk_minute - RETENTION,))
        db.executemany("INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)", rows)
        db.execute("DELETE FROM disk_metrics WHERE minute <= ?", (disk_minute - RETENTION,))
        if snapshot.get("disk") is not None:
            db.execute("INSERT OR REPLACE INTO disk_metrics VALUES (?,?)", (disk_minute, snapshot["disk"]["percent"]))


def window(now, period):
    duration, step = RANGES[period]
    end = now // 60 * 60
    return {"start": end - duration + 60, "end": end, "step": step}


def history(jobs, now, period="1h"):
    result = {}
    # Use the same rolling interval boundaries for both series, even during Docker outages.
    with jobs.db() as db:
        for target, minute, cpu, memory in db.execute("""
                SELECT target, :start + (minute - :start) / :step * :step AS bucket, MAX(cpu), MAX(memory)
                FROM metrics WHERE minute BETWEEN :start AND :end AND target != 'reviewer'
                GROUP BY target, bucket ORDER BY bucket""", window(now, period)):
            result.setdefault(target, []).append([minute, round(cpu, 2), round(memory, 2)])
    return result


def disk_history(jobs, now, period="1h"):
    with jobs.db() as db:
        return [list(row) for row in db.execute("""
            SELECT :start + (minute - :start) / :step * :step AS bucket, MAX(percent)
            FROM disk_metrics WHERE minute BETWEEN :start AND :end
            GROUP BY bucket ORDER BY bucket""", window(now, period))]


def note_disk(jobs, disk, threshold):
    """Remember whether usage is at the threshold and notify once each time it crosses upward."""
    if threshold is None:
        with jobs.db() as db:
            db.execute("DELETE FROM deliveries WHERE job IN (SELECT id FROM notices WHERE state='disk')")
            db.execute("DELETE FROM notices WHERE state='disk'")
            if disk is not None:
                db.execute("""INSERT INTO disk_alert (id, above, percent) VALUES (1, 0, ?)
                              ON CONFLICT(id) DO UPDATE SET above=0, percent=excluded.percent""",
                           (disk["percent"],))
            else:
                db.execute("UPDATE disk_alert SET above=0 WHERE id=1")
        return False
    with jobs.db() as db:
        row = db.execute("SELECT above, percent FROM disk_alert WHERE id=1").fetchone()
        if disk is None:
            return bool(row["above"]) if row else False
        above = disk["percent"] >= threshold
        # A raised threshold alerts again. A lowered one alerts if the last reading was not already an alert.
        was = row is not None and bool(row["above"]) and row["percent"] >= threshold
        if above and not was:
            notice = secrets.token_hex(16)
            db.execute("INSERT INTO notices (id,state,percent,created) VALUES (?,?,?,?)",
                       (notice, "disk", disk["percent"], int(time.time())))
            db.execute("DELETE FROM notices WHERE state='disk' AND id!=?", (notice,))
            db.execute("""DELETE FROM deliveries WHERE job NOT IN
                          (SELECT id FROM jobs UNION SELECT id FROM notices)""")
            Jobs.schedule_deliveries(db, notice)
        db.execute("""INSERT INTO disk_alert (id, above, percent) VALUES (1, ?, ?)
                      ON CONFLICT(id) DO UPDATE SET above=excluded.above, percent=excluded.percent""",
                   (int(above), disk["percent"]))
        return above
