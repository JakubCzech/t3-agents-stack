#!/usr/bin/env python3
"""The committed seccomp profiles open exactly the calls their sandboxes need, and the containers use them."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def opened(name):
    """calls allowed whatever the capabilities, architecture and arguments"""
    rules = json.loads((ROOT / "seccomp" / f"{name}.json").read_text())["syscalls"]
    return {call for rule in rules for call in rule["names"]
            if rule["action"] == "SCMP_ACT_ALLOW" and not {"includes", "excludes", "args"} & rule.keys()}


agents, reviewer = opened("agents"), opened("reviewer")
assert agents - reviewer == {"clone3", "chroot"}, agents - reviewer
assert reviewer - agents == {"mount", "umount2", "pivot_root"}, reviewer - agents
assert {"clone", "unshare"} <= agents & reviewer
assert "setns" not in agents | reviewer
assert "seccomp=./seccomp/agents.json" in (ROOT / "compose.yml").read_text()
assert "seccomp=../seccomp/reviewer.json" in (ROOT / "reviewer/compose.yml").read_text()
print("seccomp: ok")
