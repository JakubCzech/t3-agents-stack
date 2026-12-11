#!/usr/bin/env python3
"""Writes seccomp/agents.json: Docker's default seccomp profile, plus user namespaces for unprivileged processes.

T3's browser (Chrome) sandboxes its renderers in user namespaces. Docker's default profile allows clone, clone3,
unshare and setns with namespace flags only to a container with CAP_SYS_ADMIN, and the agents have no
capabilities at all, so Chrome stopped with "No usable sandbox". This profile allows clone, clone3 and unshare
whatever their flags; setns (joining another process's namespaces) stays as in the default.

    curl -fsSL -o /tmp/default.json https://raw.githubusercontent.com/moby/profiles/<commit>/seccomp/default.json
    python3 seccomp/make-agents-profile.py /tmp/default.json <commit> > seccomp/agents.json
"""
import json
import sys

NAMESPACES = ("clone", "clone3", "unshare")


def main(path, source):
    profile = json.load(open(path))
    kept = []
    for rule in profile["syscalls"]:
        names = rule["names"]
        conditional = rule.get("includes", {}).get("caps") == ["CAP_SYS_ADMIN"] or "CAP_SYS_ADMIN" in rule.get("excludes", {}).get("caps", [])
        if conditional and any(n in NAMESPACES for n in names):
            rest = [n for n in names if n not in NAMESPACES]
            if rest:  # the CAP_SYS_ADMIN rule that also holds setns, mount and the like keeps them
                kept.append({**rule, "names": rest})
            continue  # the masked clone rules and clone3's ENOSYS give way to the rule below
        kept.append(rule)
    kept.append({"names": list(NAMESPACES), "action": "SCMP_ACT_ALLOW",
                 "comment": "t3-agents-stack: user namespaces for Chrome's sandbox (seccomp/make-agents-profile.py)"})
    profile["syscalls"] = kept
    profile["comment"] = f"Docker's default seccomp profile (moby/profiles {source}) with clone, clone3 and unshare allowed"
    json.dump(profile, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
