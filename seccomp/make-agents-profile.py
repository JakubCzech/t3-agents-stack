#!/usr/bin/env python3
"""Write seccomp/agents.json from Docker's default profile for Chrome's sandbox.

T3's browser sandboxes its renderers in a user namespace, then chroots. Docker's default profile allows
clone, clone3, unshare and setns with namespace flags only to a container with CAP_SYS_ADMIN, and chroot
only with CAP_SYS_CHROOT. Those gates are applied when the filter is built, not when the call happens, and
the agents drop every capability, so none of those rules enter the filter. Chrome stopped with "No usable
sandbox", and after user namespaces were allowed it still died in DropFileSystemAccess: chroot returned
EPERM. This profile allows clone, clone3, unshare and chroot outright. The kernel still checks the
capability at the call, so chroot works only inside the user namespace Chrome creates. setns (joining
another process's namespaces) stays as in the default.

    curl -fsSL -o /tmp/default.json https://raw.githubusercontent.com/moby/profiles/<commit>/seccomp/default.json
    python3 seccomp/make-agents-profile.py /tmp/default.json <commit> > seccomp/agents.json
"""
import json
import sys

# Only replace rules gated on the expected capability in Docker's default profile.
LIFTED = {
    "clone": "CAP_SYS_ADMIN",
    "clone3": "CAP_SYS_ADMIN",
    "unshare": "CAP_SYS_ADMIN",
    "chroot": "CAP_SYS_CHROOT",
}


def gated(rule, cap):
    return rule.get("includes", {}).get("caps") == [cap] or cap in rule.get("excludes", {}).get("caps", [])


def main(path, source):
    with open(path) as stream:
        profile = json.load(stream)
    kept = []
    for rule in profile["syscalls"]:
        lift = [call for call in rule["names"] if call in LIFTED and gated(rule, LIFTED[call])]
        if not lift:
            kept.append(rule)
            continue
        rest = [call for call in rule["names"] if call not in lift]
        if rest:  # the CAP_SYS_ADMIN rule that also holds setns, mount and the like keeps them
            kept.append({**rule, "names": rest})
        # the masked clone rules and clone3's ENOSYS give way to the rule below
    names = list(LIFTED)
    kept.append({"names": names, "action": "SCMP_ACT_ALLOW",
                 "comment": "t3-agents-stack: user namespaces and chroot for Chrome's sandbox "
                            "(seccomp/make-agents-profile.py)"})
    profile["syscalls"] = kept
    profile["comment"] = (f"Docker's default seccomp profile (moby/profiles {source}) "
                          f"with {', '.join(names[:-1])} and {names[-1]} allowed")
    json.dump(profile, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: make-agents-profile.py <default.json> <commit>")
    main(*sys.argv[1:])
