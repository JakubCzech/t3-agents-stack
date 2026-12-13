"""Host-side observations and fixed update operations. All commands take argv lists."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
ACTIVITY = Path(__file__).with_name("activity.py").read_text()
PROBE = Path(__file__).with_name("probe.py").read_text()


class OperationError(Exception):
    pass


def command(*args, timeout=15, discard=False):
    """Keep engine/build output off the dashboard. It may contain private configuration."""
    try:
        result = subprocess.run(args, cwd=ROOT, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
                                check=True, timeout=timeout, text=True)
        return (result.stdout or "").strip()
    except subprocess.TimeoutExpired as exc:
        raise OperationError(f"Przekroczono limit czasu dla {Path(args[0]).name} {args[1]}.") from exc
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise OperationError(f"Nie powiodło się polecenie {Path(args[0]).name} {args[1]}.") from exc


def inventory():
    targets = {}
    for path in sorted((ROOT / "instances").glob("*.env")):
        name = path.stem
        if (path.is_file() and re.fullmatch(r"[a-z0-9][a-z0-9-]*", name)
                and name not in {"reviewer", "list", "new"}):
            targets[name] = "agents-" + name
    if (ROOT / "reviewer/reviewer.env").is_file() and not (ROOT / "instances/reviewer.env").exists():
        targets["reviewer"] = "reviewer"
    return targets


def snapshot():
    targets = inventory()
    live = {}
    for line in command("docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}").splitlines():
        name, state = line.split("\t", 1)
        live[name] = state
    running = [name for name in targets.values() if live.get(name) == "running"]
    stats = {}
    if running:
        try:
            output = command("docker", "stats", "--no-stream", "--format",
                             "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}", *running)
            for line in output.splitlines():
                name, cpu, memory = line.split("\t", 2)
                stats[name] = {"cpu": cpu, "memory": memory}
        except (OperationError, ValueError):
            pass  # The container states and T3 tasks are still useful.

    def observe(item):
        target, container = item
        state = live.get(container, "absent")
        activity = None
        if target != "reviewer" and state == "running":
            try:
                activity = json.loads(command("docker", "exec", container, "python3", "-c", ACTIVITY))
            except (OperationError, ValueError):
                pass  # A starting T3 or a changed DB schema means unknown, not zero tasks.
        return dict(target=target, state=state, stats=stats.get(container), activity=activity)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return {"instances": list(pool.map(observe, targets.items())), "sampled": int(time.time())}


def review_url(bind):
    if "reviewer" not in inventory():
        raise OperationError("Brak konfiguracji pr-review.")
    ports = command("docker", "port", "reviewer", "8765/tcp").splitlines()
    for addr in ports:
        host, _, port = addr.rpartition(":")
        if host == bind and port.isdecimal() and 0 < int(port) <= 65535:
            url = command("docker", "exec", "reviewer", "/home/dev/.local/bin/pr-review", "ui",
                          "--print-url", "--public", addr)
            if re.fullmatch(re.escape(f"http://{addr}/?key=") + r"[A-Za-z0-9_-]+", url):
                return url
    raise OperationError("Ustaw DASHBOARD_BIND na adres VPN panelu i odtwórz kontener pr-review.")


def fast_forward():
    if (command("git", "branch", "--show-current") != "main"
            or command("git", "status", "--porcelain", "--untracked-files=normal")):
        raise OperationError("Wdrożenie wymaga czystego katalogu roboczego na gałęzi main.")
    command("git", "fetch", "--no-tags", "--no-write-fetch-head", "origin",
            "+refs/heads/main:refs/agents-panel/main", timeout=90)
    revision = command("git", "rev-parse", "--verify", "refs/agents-panel/main^{commit}")
    try:
        command("git", "merge-base", "--is-ancestor", "HEAD", revision)
    except OperationError as exc:
        raise OperationError("Lokalny main zawiera commity spoza origin/main.") from exc
    command("git", "merge", "--ff-only", revision, timeout=60, discard=True)


def update(target, stage):
    container = inventory().get(target)
    if not container:
        raise OperationError("Instancja nie jest już skonfigurowana.")
    previous = command("docker", "inspect", "--format", "{{.Id}} {{.State.Status}} {{.Image}}", container).split()
    if len(previous) != 3 or previous[1] != "running":
        raise OperationError("Można aktualizować tylko uruchomioną instancję.")
    if target != "reviewer":
        stage("Pobieranie zatwierdzonego main")
        fast_forward()
    # Compose derives its project from the env file, which can disagree with its filename.
    service = "reviewer" if target == "reviewer" else "agents"
    selected = command("./agentctl", target, "ps", "--quiet", "--no-trunc", service)
    if inventory().get(target) != container or previous[0] not in selected.splitlines():
        raise OperationError("Konfiguracja Compose nie wskazuje wybranego kontenera.")
    if target == "reviewer":
        stage("Odtwarzanie usługi pr-review z lokalnego obrazu")
        command("./agentctl", "reviewer", "up", "-d", "--wait", "--wait-timeout", "90", timeout=150, discard=True)
        stage("Instalacja pr-review z domyślnej gałęzi")
        command("docker", "exec", "reviewer", "/usr/local/lib/reviewer/install-pr-review",
                timeout=1200, discard=True)
        stage("Ponowne uruchamianie pr-review")
        command("./agentctl", "reviewer", "restart", timeout=90, discard=True)
    else:
        stage("Zachowywanie poprzedniego obrazu")
        command("docker", "image", "tag", previous[2], f"arendai-rollback/{container}:previous")
        stage("Budowanie obrazu T3")
        command("./agentctl", target, "build", "--pull", timeout=3600, discard=True)
        stage("Odtwarzanie instancji T3")
        command("./agentctl", target, "up", "-d", "--force-recreate", "--no-deps", "--no-build",
                "--pull", "never", "--wait", "--wait-timeout", "90", service, timeout=180, discard=True)
    stage("Sprawdzanie odpowiedzi HTTP")
    deadline = time.monotonic() + 90
    while True:
        try:
            command("docker", "exec", container, "python3", "-c", PROBE, target, timeout=6)
            return
        except OperationError:
            if time.monotonic() >= deadline:
                raise OperationError("Kontener został odtworzony, ale usługa nie potwierdziła gotowości.")
            time.sleep(2)
