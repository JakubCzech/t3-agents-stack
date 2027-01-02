"""Keep a private per-instance history of Harmony reports, with a consistent comparison point."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import heapq
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys


ROOT = Path("/home/dev/projects/.harmony-reports")
REPORT = re.compile(r"[0-9]{8}T[0-9]{12}Z\.md")
LIMIT = 256 * 1024
ALERT = {"<!-- alert: tak -->": True, "<!-- alert: nie -->": False}


def parse(data):
    if len(data) > LIMIT:
        raise ValueError("report exceeds 256 KiB")
    text = data.decode("utf-8")
    marker, _, body = text.partition("\n")
    if marker not in ALERT or not body.strip() or "\0" in text:
        raise ValueError("expected an alert marker and a non-empty Markdown report")
    return {"alert": ALERT[marker], "report": text}


def read_report(directory, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError("unexpected report file")
        return parse(stream.read(LIMIT + 1))


def history_entry(directory, name):
    try:
        return {"id": name, "alert": read_report(directory, name)["alert"]}
    except (OSError, ValueError):
        return {"id": name, "alert": None, "error": "unreadable"}


def publish(directory, name, data):
    # Keep incomplete writes out of history and never replace an existing report.
    part = "." + secrets.token_hex(16)
    fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(part, name, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        os.unlink(part, dir_fd=directory)


def archive(root, kind, action, after=None, data=None):
    with ExitStack() as stack:
        directory = None
        for component in (root, kind, "reports"):
            if action == "save":
                try:
                    os.mkdir(component, 0o700, dir_fd=directory)
                except FileExistsError:
                    pass
            try:
                directory = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            except FileNotFoundError:
                if action == "save":
                    raise
                return [] if action == "history" else {"id": "none"}
            stack.callback(os.close, directory)
            info = os.fstat(directory)
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("report directories must be private and owned by this account")
        fcntl.flock(directory, fcntl.LOCK_EX)
        with os.scandir(directory) as entries:
            names = heapq.nlargest(30, (e.name for e in entries if REPORT.fullmatch(e.name)))
        previous = names[0] if names else "none"
        if action == "history":
            return [history_entry(directory, name) for name in names]
        if action == "save" and after != previous:
            raise ValueError("read the latest report and compare again before saving")
        # A broken baseline cannot establish which changes are new, even if its ID is known.
        baseline = read_report(directory, previous) if names else {}
        if action == "latest":
            return {"id": previous, **baseline}
        if action != "save":
            raise ValueError("unknown archive command")
        report = parse(data)
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ.md")
        if names and name <= previous:
            raise ValueError("report time must advance")
        publish(directory, name, data)
        return {"id": name, "alert": report["alert"], "path": str(root / kind / "reports" / name)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("fleet", "demo", "audit"))
    parser.add_argument("action", choices=("latest", "history", "save"))
    parser.add_argument("--after")
    args = parser.parse_args()
    if (args.action == "save") != (args.after is not None):
        parser.error("save requires --after ID, other commands take no ID")
    data = sys.stdin.buffer.read(LIMIT + 1) if args.action == "save" else None
    try:
        result = archive(ROOT, args.kind, args.action, args.after, data)
    except (OSError, UnicodeError):
        parser.exit(1, "Cannot access a private UTF-8 report. Check the archive and permissions.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
