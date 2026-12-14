"""One hour of instance and host filesystem measurements in minute buckets."""
import math
import re
import shutil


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
        db.execute("DELETE FROM metrics WHERE minute <= ?", (disk_minute - 3600,))
        db.executemany("INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)", rows)
        db.execute("DELETE FROM disk_metrics WHERE minute <= ?", (disk_minute - 3600,))
        if snapshot.get("disk") is not None:
            db.execute("INSERT OR REPLACE INTO disk_metrics VALUES (?,?)", (disk_minute, snapshot["disk"]["percent"]))


def history(jobs, now):
    result = {}
    with jobs.db() as db:
        for target, minute, cpu, memory in db.execute(
                "SELECT target,minute,cpu,memory FROM metrics WHERE minute>? AND minute<=? ORDER BY minute",
                (now - 3600, now)):
            result.setdefault(target, []).append([minute, round(cpu, 2), round(memory, 2)])
    return result


def disk_history(jobs, now):
    with jobs.db() as db:
        return [list(row) for row in db.execute(
            "SELECT minute,percent FROM disk_metrics WHERE minute>? AND minute<=? ORDER BY minute", (now - 3600, now))]
