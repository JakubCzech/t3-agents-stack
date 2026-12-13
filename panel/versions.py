"""Compare the running image with a separately fetched, read-only view of main."""
import re
import time
import stack


def versions():
    instances = {}
    for target, container in stack.inventory().items():
        if target == "reviewer":
            continue
        try:
            labels = stack.command("docker", "inspect", "--format",
                                   '{{index .Config.Labels "org.opencontainers.image.revision"}}|'
                                   '{{index .Config.Labels "io.arendai.t3.version"}}', container)
            revision, _, version = labels.partition("|")
            if not re.fullmatch(r"[a-f0-9]{40}", revision):
                revision = None
            if not re.fullmatch(r"[0-9][0-9a-zA-Z.+-]{0,63}", version):
                # Older images already have the pinned npm package, but no revision label.
                version = stack.command("docker", "exec", container, "/usr/bin/python3", "-I", "-c",
                                        'import json; print(json.load(open("/usr/local/lib/node_modules/t3/package.json"))["version"])',
                                        limit=128)
            instances[target] = {"revision": revision, "version": version if re.fullmatch(
                r"[0-9][0-9a-zA-Z.+-]{0,63}", version) else None}
        except stack.OperationError:
            continue
    result = {"instances": instances, "main": None, "checked": int(time.time())}
    try:
        # Keep the observer independent of the ref used for a deployment.
        ref = "refs/agents-panel/available"
        stack.command("git", "fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin",
                      "+refs/heads/main:" + ref, timeout=30)
        current = stack.command("git", "rev-parse", "--verify", ref + "^{commit}")
        compose = stack.command("git", "show", current + ":compose.yml")
        pin = re.search(r"T3_VERSION:\s*\$\{T3_VERSION:-([\w.+-]+)\}", compose)
        result["main"] = {"revision": current, "version": pin[1] if pin else None}
    except stack.OperationError:
        return result
    for instance in instances.values():
        revision = instance["revision"]
        if revision and revision != current:
            try:
                stack.command("git", "merge-base", "--is-ancestor", revision, current)
                instance["changes"] = stack.command("git", "log", "-5", "--format=%h %s",
                                                    revision + ".." + current).splitlines()
            except stack.OperationError:
                pass
    return result
