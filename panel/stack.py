"""Host-side observations and fixed update operations. All commands take argv lists."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
ACTIVITY = Path(__file__).with_name("activity.py").read_text()
PROBE = Path(__file__).with_name("probe.py").read_text()
ACTIVITY_LIMIT = 64 * 1024


class OperationError(Exception):
    pass


def limited_output(args, timeout, limit, env=None):
    """Read container output within both a byte budget and a wall-clock deadline."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          stdout=subprocess.PIPE) as process:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(args, timeout)
                    chunk = os.read(process.stdout.fileno(), min(8192, limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise OperationError("Odpowiedź kontenera przekroczyła limit rozmiaru.")
            if process.wait(timeout=max(0, deadline - time.monotonic())):
                raise subprocess.CalledProcessError(process.returncode, args)
            return data.decode("utf-8").strip()
        finally:
            if process.poll() is None:
                process.kill()


def command(*args, timeout=15, discard=False, limit=None, env=None):
    """Keep engine/build output off the dashboard. It may contain private configuration."""
    try:
        if limit is not None:
            return limited_output(args, timeout, limit, env)
        result = subprocess.run(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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


def container_activity(container):
    raw = command("docker", "exec", container, "/usr/bin/python3", "-I", "-c", ACTIVITY,
                  limit=ACTIVITY_LIMIT)
    sample = json.loads(raw)
    if not isinstance(sample, dict) or set(sample) != {"total", "tasks"}:
        return None
    total, tasks = sample["total"], sample["tasks"]
    if (type(total) is not int or not 0 <= total < 2**53 or not isinstance(tasks, list)
            or len(tasks) != min(total, 25)):
        return None
    lengths = {"title": 200, "provider": 100, "status": 32, "since": 64}
    for task in tasks:
        if not isinstance(task, dict) or task.keys() != lengths.keys():
            return None
        for field, max_length in lengths.items():
            value = task[field]
            if value is not None:
                if not isinstance(value, str) or len(value) > max_length:
                    return None
                value.encode("utf-8")  # Reject unpaired surrogates before publishing to the phone.
    return sample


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
                activity = container_activity(container)
            except (OperationError, ValueError, RecursionError):
                pass  # A starting T3 or a changed DB schema means unknown, not zero tasks.
        saved = target != "reviewer" and image_exists(f"arendai-rollback/{container}:previous")
        return dict(target=target, state=state, stats=stats.get(container), activity=activity, rollback=saved)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return {"instances": list(pool.map(observe, targets.items())), "sampled": int(time.time())}


def image_exists(name):
    try:
        command("docker", "image", "inspect", "--format", "{{.Id}}", name, timeout=8)
        return True
    except OperationError:
        return False


def review_url(bind):
    if "reviewer" not in inventory():
        raise OperationError("Brak konfiguracji pr-review.")
    ports = command("docker", "port", "reviewer", "8765/tcp").splitlines()
    for addr in ports:
        host, _, port = addr.rpartition(":")
        if host == bind and port.isdecimal() and 0 < int(port) <= 65535:
            url = command("docker", "exec", "reviewer", "/home/dev/.local/bin/pr-review", "ui",
                          "--print-url", "--public", addr, limit=2048)
            if re.fullmatch(re.escape(f"http://{addr}/?key=") + r"[A-Za-z0-9_-]+", url):
                return url
    raise OperationError("Ustaw DASHBOARD_BIND na adres VPN panelu i odtwórz kontener pr-review.")


def fast_forward():
    if (command("git", "branch", "--show-current") != "main"
            or command("git", "status", "--porcelain", "--untracked-files=normal")):
        raise OperationError("Wdrożenie wymaga czystego katalogu roboczego na gałęzi main.")
    command("git", "fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin",
            "+refs/heads/main:refs/agents-panel/main", timeout=90)
    revision = command("git", "rev-parse", "--verify", "refs/agents-panel/main^{commit}")
    try:
        command("git", "merge-base", "--is-ancestor", "HEAD", revision)
    except OperationError as exc:
        raise OperationError("Lokalny main zawiera commity spoza origin/main.") from exc
    command("git", "merge", "--ff-only", revision, timeout=60, discard=True)
    return revision


class NotIdle(OperationError):
    pass


def configured_container(target, *, idle):
    try:
        return inventory().get(target)
    except OSError as exc:
        if idle:
            raise NotIdle("Oczekiwanie na dostęp do konfiguracji instancji.") from exc
        raise OperationError("Nie udało się odczytać konfiguracji instancji.") from exc


def require_idle(container):
    try:
        sample = container_activity(container)
    except (OperationError, ValueError, RecursionError):
        sample = None
    if sample is None:
        raise NotIdle("Oczekiwanie na wiarygodny odczyt aktywności.")
    if sample["total"]:
        raise NotIdle(f"Oczekiwanie na zakończenie zadań: {sample['total']}.")


def diagnosis(container, original_id, target):
    try:
        current = command("docker", "inspect", "--format", "{{.Id}} {{.State.Status}}", container).split()
        if len(current) != 2:
            raise OperationError()
    except OperationError:
        return "Nie udało się potwierdzić stanu kontenera."
    identity = "Poprzedni kontener" if current[0] == original_id else "Nowy kontener"
    if current[1] != "running":
        return f"{identity}: {current[1]}."
    try:
        command("docker", "exec", current[0], "/usr/bin/python3", "-I", "-c", PROBE, target, timeout=6, discard=True)
        return f"{identity} działa i odpowiada na HTTP."
    except OperationError:
        return f"{identity} działa, ale test HTTP się nie powiódł."


def update(target, stage, *, idle=False):
    stage("Sprawdzanie stanu kontenera")
    container = configured_container(target, idle=idle)
    if not container:
        if idle:
            raise NotIdle("Instancja jest niedostępna.")
        raise OperationError("Instancja nie jest już skonfigurowana.")
    try:
        previous = command("docker", "inspect", "--format", "{{.Id}} {{.State.Status}} {{.Image}}", container).split()
    except OperationError as exc:
        if idle:
            raise NotIdle("Oczekiwanie na dostępność instancji.") from exc
        raise OperationError("Nie udało się potwierdzić stanu kontenera.") from exc
    if len(previous) != 3 or previous[1] != "running":
        if idle:
            raise NotIdle("Oczekiwanie na uruchomienie instancji.")
        raise OperationError("Można aktualizować tylko uruchomioną instancję.")
    try:
        apply_update(target, container, previous, stage, idle)
    except NotIdle:
        raise
    except OperationError as exc:
        raise OperationError(f"{exc} {diagnosis(container, previous[0], target)}") from exc


def apply_update(target, container, previous, stage, idle):
    if target != "reviewer":
        stage("Pobieranie zatwierdzonego main")
        revision = fast_forward()
    # Compose derives its project from the env file, which can disagree with its filename.
    service = "reviewer" if target == "reviewer" else "agents"
    selected = command("./agentctl", target, "ps", "--quiet", "--no-trunc", service)
    if configured_container(target, idle=idle) != container or previous[0] not in selected.splitlines():
        note = " Katalog wdrożeniowy jest już zsynchronizowany z main." if target != "reviewer" else ""
        raise OperationError("Konfiguracja Compose nie wskazuje wybranego kontenera." + note)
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
        command("./agentctl", target, "build", "--pull", "--build-arg", "STACK_REVISION=" + revision, timeout=3600, discard=True)
        if idle:
            # Use the originally selected container ID for a fresh read at the restart boundary.
            require_idle(previous[0])
        stage("Odtwarzanie instancji T3")
        command("./agentctl", target, "up", "-d", "--force-recreate", "--no-deps", "--no-build",
                "--pull", "never", "--wait", "--wait-timeout", "90", service, timeout=180, discard=True)
    stage("Sprawdzanie odpowiedzi HTTP")
    wait_until_ready(container, target)


def wait_until_ready(container, target):
    deadline = time.monotonic() + 90
    while True:
        try:
            command("docker", "exec", container, "/usr/bin/python3", "-I", "-c", PROBE, target,
                    timeout=6, discard=True)
            return
        except OperationError:
            if time.monotonic() >= deadline:
                raise OperationError("Kontener został odtworzony, ale usługa nie potwierdziła gotowości.")
            time.sleep(2)


def rollback(target, stage):
    """Recreate one instance from its saved image. The checkout and shared tag stay put."""
    if target == "reviewer":
        raise OperationError("Usługa pr-review nie ma zapisanego obrazu instancji.")
    stage("Sprawdzanie poprzedniego obrazu")
    container = configured_container(target, idle=False)
    if not container:
        raise OperationError("Instancja nie jest już skonfigurowana.")
    image = f"arendai-rollback/{container}:previous"
    if not image_exists(image):
        raise OperationError("Brak zapisanego poprzedniego obrazu.")
    try:
        previous = command("docker", "inspect", "--format", "{{.Id}}", container).split()
        previous_id = previous[0] if previous else ""
    except OperationError:
        previous_id = ""
    selected = [line for line in command(
        "./agentctl", target, "ps", "--all", "--quiet", "--no-trunc", "agents").splitlines() if line]
    # An empty inspect means this container is gone. A non-empty Compose list is then some other
    # container, and recreating it would apply this instance's saved image to that service.
    if (previous_id and previous_id not in selected) or (not previous_id and selected):
        raise OperationError("Konfiguracja Compose nie wskazuje wybranego kontenera.")
    stage("Odtwarzanie poprzedniego obrazu")
    env = os.environ.copy()
    env["IMAGE"] = image
    try:
        command("./agentctl", target, "up", "-d", "--force-recreate", "--no-deps", "--no-build",
                "--pull", "never", "--wait", "--wait-timeout", "90", "agents",
                timeout=180, discard=True, env=env)
        stage("Sprawdzanie odpowiedzi HTTP")
        wait_until_ready(container, target)
    except OperationError as exc:
        raise OperationError(f"{exc} {diagnosis(container, previous_id, target)}") from exc
