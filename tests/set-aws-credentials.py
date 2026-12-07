#!/usr/bin/env python3
"""Tests for reviewer/bin/set-aws-credentials at a pseudo-terminal and from a pipe, with a temporary HOME:
the secret is stored with mode 0600 and never appears in what the terminal shows."""
import os
import pathlib
import pty
import select
import stat
import subprocess
import sys
import tempfile
import time

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "reviewer" / "bin" / "set-aws-credentials"
KEY, SECRET = "ATESTKEYIDNOTREAL000", "not-a-real-secret-only-for-tests"   # shaped to pass the script, not real-key patterns
fails = 0


def at_terminal(home, lines):
    """runs the script at a pseudo-terminal and types each of `lines` once a prompt ending in "): " has
    appeared (waiting at most 10 s for each); returns everything the terminal showed"""
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.environ["HOME"] = home
            os.execv("/bin/bash", ["bash", str(SCRIPT)])
        finally:
            os._exit(127)
    shown = b""

    def read_until(done, timeout=10):
        nonlocal shown
        deadline = time.time() + timeout
        while not done() and time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.time()))
            if not ready:
                break
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                return
            if not chunk:
                return
            shown += chunk

    for line in lines:
        prompts = shown.count(b"): ")
        read_until(lambda: shown.count(b"): ") > prompts)
        os.write(fd, line.encode() + b"\n")
    read_until(lambda: False)  # the rest, until the script ends (EOF) or 10 s pass
    try:
        os.kill(pid, 9)
    except ProcessLookupError:
        pass
    os.waitpid(pid, 0)
    return shown.decode(errors="replace")


def stored(home):
    path = pathlib.Path(home, ".aws", "credentials")
    return path.read_text(), stat.S_IMODE(path.stat().st_mode)


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


for name, lines in (("key id and secret typed separately", [KEY, SECRET]),
                    ("pair pasted with a tab", [f"{KEY}\t{SECRET}"]),
                    ("pair pasted with a space", [f"{KEY} {SECRET}"])):
    with tempfile.TemporaryDirectory() as home:
        shown = at_terminal(home, lines)
        text, mode = stored(home)
        check(f"terminal, {name}: stored with mode 0600, secret never shown",
              SECRET in text and KEY in text and mode == 0o600 and SECRET not in shown and KEY not in shown)

with tempfile.TemporaryDirectory() as home:
    p = subprocess.run(["bash", str(SCRIPT)], input=f"{KEY} {SECRET}\n", env={**os.environ, "HOME": home},
                       capture_output=True, text=True, timeout=30)
    text, mode = stored(home)
    check("pipe: stored with mode 0600, secret not printed",
          p.returncode == 0 and SECRET in text and mode == 0o600 and SECRET not in p.stdout + p.stderr)

with tempfile.TemporaryDirectory() as home:
    p = subprocess.run(["bash", str(SCRIPT)], input="not-a-key\n", env={**os.environ, "HOME": home},
                       capture_output=True, text=True, timeout=30)
    check("pipe: malformed input is refused and nothing is written",
          p.returncode != 0 and not pathlib.Path(home, ".aws", "credentials").exists())

sys.exit(1 if fails else 0)
