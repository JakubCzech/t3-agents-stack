"""One hour of per-instance Docker measurements in minute buckets, on the host."""
import math
import re


def memory_mib(text):
    match = re.fullmatch(r"([0-9.]+)\s*([KMGT]?i?B)", text.strip(), re.I)
    if not match:
        raise ValueError("invalid Docker memory reading")
    amount, unit = match.groups()
    unit = unit.upper()
    exponent = "BKMGT".index(unit[0])
    return float(amount) * (1024 if "I" in unit else 1000) ** exponent / 2**20


def record(jobs, snapshot):
    minute = snapshot["sampled"] // 60 * 60
    rows = []
    for instance in snapshot["instances"]:
        stats = instance["stats"]
        if not stats:
            continue
        try:
            cpu = float(stats["cpu"].removesuffix("%"))
            memory = memory_mib(stats["memory"].split("/")[0])
        except (ValueError, OverflowError):
            continue
        if all(math.isfinite(x) and x >= 0 for x in (cpu, memory)):
            rows.append((instance["target"], minute, cpu, memory))
    with jobs.db() as db:
        db.execute("DELETE FROM metrics WHERE minute <= ?", (minute - 3600,))
        db.executemany("INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)", rows)


def history(jobs, now):
    result = {}
    with jobs.db() as db:
        for target, minute, cpu, memory in db.execute(
                "SELECT target,minute,cpu,memory FROM metrics WHERE minute>? ORDER BY minute", (now - 3600,)):
            result.setdefault(target, []).append([minute, round(cpu, 2), round(memory, 2)])
    return result
