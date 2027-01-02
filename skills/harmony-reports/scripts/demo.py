"""Summarize exported Control Tower demo results without forwarding report text."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import sys


LIMIT = 2_000_000
SCENARIOS = {name: tuple(map(str, range(1, count + 1)))
             for name, count in (("demo01", 11), ("demo02", 7), ("demo03", 7), ("gt", 7))}
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def reject_constant(_):
    raise ValueError


def read_results(directory):
    fd = os.open("results.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            raise ValueError
        raw = stream.read(LIMIT + 1)
    if len(raw) != info.st_size:
        raise ValueError
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=reject_constant)
    if not isinstance(data, dict):
        raise ValueError
    return data


def load_run(path):
    # Open each component relative to its parent, including the user-supplied run directory.
    directory = os.open(".", DIRECTORY)
    try:
        for part in Path(path).parts:
            child = os.open(part, DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        first = read_results(directory)
        try:
            child = os.open("rerun", DIRECTORY, dir_fd=directory)
        except FileNotFoundError:
            return first, None
        try:
            return first, read_results(child)
        except FileNotFoundError:
            # The runner creates rerun/ before pytest writes its first results file.
            return first, None
        finally:
            os.close(child)
    finally:
        os.close(directory)


def parse(data, *, targeted=False):
    instances = data["instances"]
    failures = data["failures"]
    if not isinstance(instances, dict) or instances.keys() - SCENARIOS.keys() or not isinstance(failures, list):
        raise ValueError
    cases, timings = {}, {}
    for iid, instance in instances.items():
        records = instance["scenarios"]
        if not isinstance(records, dict) or records.keys() - set(SCENARIOS[iid]) - {"info"}:
            raise ValueError
        for number, record in records.items():
            if number == "info":
                continue
            if type(record["ok"]) is not bool:
                raise ValueError
            cases[iid, number] = record["ok"]
        times = instance.get("timings", {})
        if not isinstance(times, dict):
            raise ValueError
        timings[iid] = {}
        for name in ("document", "status", "dashboard"):
            if name in times:
                seconds = times[name]
                if type(seconds) not in (int, float) or not 0 <= seconds <= 86400:
                    raise ValueError
                timings[iid][name] = round(seconds, 3)

    # Never label a retry as flaky when its failure list contradicts the matrix.
    for failure in failures:
        if cases.get((failure["instance"], failure["scenario"])) is not False:
            raise ValueError
    code = data.get("exitstatus")
    if "exitstatus" not in data:
        status = "incomplete"
    elif type(code) is not int:
        raise ValueError
    elif code not in (0, 1) or (code == 1 and False not in cases.values()):
        status = "runner_failed"
    elif False in cases.values():
        status = "fail"
    elif not cases or (not targeted and len(cases) != sum(map(len, SCENARIOS.values()))):
        status = "incomplete"
    else:
        status = "pass"
    return status, cases, timings


def outcome(first, second):
    if first is False:
        if second is None:
            return "unconfirmed"
        return "flaky" if second else "persistent"
    if second is False:
        return "rerun_failed"
    return "passed" if first else "unknown"


def started(data):
    if data is None or data.get("started_at") is None:
        return None
    stamp = datetime.fromisoformat(data["started_at"])
    if stamp.tzinfo is None:
        raise ValueError
    return stamp.astimezone(timezone.utc).isoformat(timespec="seconds")


def summarize(first, second):
    initial, cases, times = parse(first)
    rerun, retry, retry_times = (None, {}, {}) if second is None else parse(second, targeted=True)
    start, retry_start = started(first), started(second)
    if start and retry_start and retry_start < start:
        raise ValueError
    if rerun not in ("pass", "fail"):
        retry = {}
    status = next(s for s in ("runner_failed", "fail", "incomplete", "pass") if s in (initial, rerun))
    instances = {}
    for iid, numbers in SCENARIOS.items():
        scenarios = {n: outcome(cases.get((iid, n)), retry.get((iid, n))) for n in numbers}
        instances[iid] = dict(scenarios=scenarios, timings=times.get(iid, {}), rerun_timings=retry_times.get(iid, {}))
    return dict(status=status, initial=initial, rerun=rerun, started_at=start,
                rerun_started_at=retry_start, instances=instances)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1]:
        sys.exit("Usage: python3 demo.py RUN_DIRECTORY")
    try:
        print(json.dumps(summarize(*load_run(sys.argv[1])), separators=(",", ":"), allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        print("Cannot read valid Control Tower demo results.", file=sys.stderr)
        sys.exit(2)
