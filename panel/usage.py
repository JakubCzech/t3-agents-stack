"""On-demand totals from the T3 0.1.18 usage CLI and run metadata. Publish only aggregates."""
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import threading
import time

import stack


RUN_USAGE = Path(__file__).with_name("run_usage.py").read_text()
_cache = {}
_pending = set()
_condition = threading.Condition()
_unavailable = "Nie udało się odczytać statystyk użycia modeli."


def _count(value):
    if type(value) is not int or not 0 <= value < 2**53:
        raise ValueError
    return value


def _cost(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value < 2**53:
        raise ValueError
    return value


def _validate_labels(provider, model):
    if (not re.fullmatch(r"[a-zA-Z0-9._-]{1,48}", provider)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:+/() \[\]-]{0,119}", model)):
        raise ValueError


def _run_summary(rows, since, until):
    if not isinstance(rows, list) or len(rows) > 128:
        raise ValueError
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"provider", "model", "runs", "seconds", "tools", "subagents"}:
            raise ValueError
        _validate_labels(row["provider"], "unknown" if row["model"] is None else row["model"])
        if not _count(row["runs"]):
            raise ValueError
        _count(row["tools"])
        _count(row["subagents"])
        if row["seconds"] is not None:
            _count(row["seconds"])
    return dict(since=since, until=until, models=rows)


def _summary(data, since, until):
    buckets = data["buckets"]
    if (data["contractVersion"] != 6 or data["costKind"] != "api-equivalent"
            or data["timeZone"] != "UTC" or data["sinceDay"] != since or data["untilDay"] != until
            or not isinstance(buckets, list) or len(buckets) > 2048):
        raise ValueError
    sources = data.get("sources", [])
    pricing = data["pricing"]["status"]
    if not isinstance(sources, list) or pricing not in ("fresh", "cached", "unavailable"):
        raise ValueError
    partial = (not sources or pricing == "unavailable" or bool(data.get("accessRequests"))
               or any(s["status"] != "ok" or s.get("refreshing") for s in sources))
    models = {}
    unpriced = 0
    for bucket in buckets:
        day = bucket["day"]
        provider, model = bucket["provider"], bucket["model"]
        _validate_labels(provider, model)
        if not since <= day <= until or datetime.fromisoformat(day).date().isoformat() != day:
            raise ValueError
        row = models.setdefault((provider, model), dict(provider=provider, model=model, input=0,
                                                       output=0, cached=0, records=0, cost=0))
        records, missing = _count(bucket["records"]), _count(bucket["unpricedRecords"])
        if missing > records or len(models) > 128:
            raise ValueError
        unpriced = _count(unpriced + missing)
        totals = bucket["totals"]
        cached = _count(totals["cachedInputTokens"])
        _count(totals["reasoningTokens"])  # Already included in output.
        row["input"] = _count(row["input"] + cached + _count(totals["uncachedInputTokens"])
                              + _count(totals["cacheCreationTokens"]))
        row["cached"] = _count(row["cached"] + cached)
        row["output"] = _count(row["output"] + _count(totals["outputTokens"]))
        row["records"] = _count(row["records"] + records)
        cost = _cost(bucket["costUsd"])
        # A partial sum would look like a price for all of this model's records.
        if missing or (pricing == "unavailable" and bucket.get("costSource") != "providerReported"):
            row["cost"] = None
        elif row["cost"] is not None:
            row["cost"] = _cost(row["cost"] + cost)
    if unpriced != _count(data["unpricedRecords"]):
        raise ValueError
    _cost(data["costUsd"])
    return dict(since=since, until=until, partial=partial or unpriced > 0, unpriced=unpriced,
                models=[models[key] for key in sorted(models)])


def read(target, *, runs=False):
    """Read seven UTC days, sharing one lookup per instance and limiting concurrent scans."""
    try:
        container = stack.inventory()[target]
    except OSError as exc:
        raise stack.OperationError(_unavailable) from exc
    today = datetime.now(timezone.utc).date()
    since, until = (today - timedelta(days=6)).isoformat(), today.isoformat()
    key = (container, until, runs)
    with _condition:
        now = time.monotonic()
        for old, (expires, _) in list(_cache.items()):
            if expires <= now or old[1] != until:
                del _cache[old]
        if key in _pending:
            _condition.wait_for(lambda: key not in _pending, timeout=37)
            if key not in _cache:
                raise stack.OperationError(_unavailable)
        if key in _cache:
            return _cache[key][1]
        if len(_pending) >= 2:
            raise stack.OperationError("Trwa odczyt statystyk innych instancji. Spróbuj ponownie.")
        _pending.add(key)
    try:
        if runs:
            # Use the image's pinned Python. Debian's SQLite cannot open the JSON indexes
            # in the T3 database with trusted_schema disabled.
            raw = stack.command("docker", "exec", container, "/usr/local/bin/python3", "-I", "-c",
                                RUN_USAGE, since, until, timeout=15, limit=64 * 1024)
        else:
            raw = stack.command("docker", "exec", container, "t3", "usage", "cost", "--since", since,
                                "--until", until, timeout=35, limit=2 * 1024 * 1024)
        try:
            summarize = _run_summary if runs else _summary
            result = summarize(json.loads(raw), since, until)
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as exc:
            raise stack.OperationError(_unavailable) from exc
        with _condition:
            _cache[key] = (time.monotonic() + 300, result)
        return result
    finally:
        with _condition:
            _pending.remove(key)
            _condition.notify_all()
