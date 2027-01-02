#!/usr/bin/env python3
"""The agents container uses only the extra seccomp permissions needed for Chrome."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

rules = json.loads((ROOT / "seccomp/agents.json").read_text())["syscalls"]
opened = {call for rule in rules for call in rule["names"]
          if rule["action"] == "SCMP_ACT_ALLOW" and not {"includes", "excludes", "args"} & rule.keys()}
chrome = {"clone", "clone3", "unshare", "chroot"}
assert chrome <= opened, chrome - opened
assert not opened & {"mount", "umount2", "pivot_root", "setns"}
assert [set(rule["names"]) for rule in rules if rule.get("comment", "").startswith("t3-agents-stack:")] == [chrome]
assert "seccomp=./seccomp/agents.json" in (ROOT / "compose.yml").read_text()
print("seccomp: ok")
