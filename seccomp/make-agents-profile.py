#!/usr/bin/env python3
"""Writes seccomp/agents.json and seccomp/reviewer.json: Docker's default seccomp profile, plus what one sandbox needs.

agents.json is for Chrome's sandbox.

T3's browser sandboxes its renderers in a user namespace, then chroots. Docker's default profile allows
clone, clone3, unshare and setns with namespace flags only to a container with CAP_SYS_ADMIN, and chroot
only with CAP_SYS_CHROOT. Those gates are applied when the filter is built, not when the call happens, and
the agents drop every capability, so none of those rules enter the filter. Chrome stopped with "No usable
sandbox", and after user namespaces were allowed it still died in DropFileSystemAccess: chroot returned
EPERM. This profile allows clone, clone3, unshare and chroot outright. The kernel still checks the
capability at the call, so chroot works only inside the user namespace Chrome creates. setns (joining
another process's namespaces) stays as in the default.

reviewer.json is for bubblewrap, which Grok's read-only sandbox starts itself through. It allows clone,
unshare, mount, umount2 and pivot_root, for the same reason: bubblewrap builds its own mount namespace inside
a user namespace, where the kernel grants it the capability. Docker's default profile has no rule for
pivot_root at all. clone3 keeps its ENOSYS, so callers fall back to clone.

    curl -fsSL -o /tmp/default.json https://raw.githubusercontent.com/moby/profiles/<commit>/seccomp/default.json
    python3 seccomp/make-agents-profile.py /tmp/default.json <commit> > seccomp/agents.json
    python3 seccomp/make-agents-profile.py /tmp/default.json <commit> reviewer > seccomp/reviewer.json
"""
import json
import sys

# profile -> (syscall -> the capability Docker's default profile gates it on, what the rule is for). A rule is
# lifted only when it is included or excluded solely by that capability, which is how the default profile
# writes these.
PROFILES = {
    "agents": ({
        "clone": "CAP_SYS_ADMIN",
        "clone3": "CAP_SYS_ADMIN",
        "unshare": "CAP_SYS_ADMIN",
        "chroot": "CAP_SYS_CHROOT",
    }, "user namespaces and chroot for Chrome's sandbox"),
    "reviewer": ({
        "clone": "CAP_SYS_ADMIN",
        "unshare": "CAP_SYS_ADMIN",
        "mount": "CAP_SYS_ADMIN",
        "umount2": "CAP_SYS_ADMIN",
        "pivot_root": "CAP_SYS_ADMIN",
    }, "user and mount namespaces for bubblewrap, Grok's sandbox"),
}


def gated(rule, cap):
    return rule.get("includes", {}).get("caps") == [cap] or cap in rule.get("excludes", {}).get("caps", [])


def main(path, source, name="agents"):
    lifted, purpose = PROFILES[name]
    profile = json.load(open(path))
    kept = []
    for rule in profile["syscalls"]:
        lift = [call for call in rule["names"] if call in lifted and gated(rule, lifted[call])]
        if not lift:
            kept.append(rule)
            continue
        rest = [call for call in rule["names"] if call not in lift]
        if rest:  # the CAP_SYS_ADMIN rule that also holds setns, mount and the like keeps them
            kept.append({**rule, "names": rest})
        # the masked clone rules and clone3's ENOSYS give way to the rule below
    kept.append({"names": list(lifted), "action": "SCMP_ACT_ALLOW",
                 "comment": f"t3-agents-stack: {purpose} (seccomp/make-agents-profile.py)"})
    profile["syscalls"] = kept
    profile["comment"] = (f"Docker's default seccomp profile (moby/profiles {source}) "
                          f"with {', '.join(list(lifted)[:-1])} and {list(lifted)[-1]} allowed")
    json.dump(profile, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
