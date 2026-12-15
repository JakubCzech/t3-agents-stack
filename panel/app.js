"use strict";
const byId = id => document.getElementById(id);
const clock = value => new Date(value).toLocaleTimeString("pl-PL", {hour: "2-digit", minute: "2-digit"});
const states = {
  running: "Działa", restarting: "Restart", exited: "Zatrzymana", paused: "Wstrzymana",
  created: "Utworzona", dead: "Awaria", absent: "Nieutworzona", removing: "Usuwana",
};
const phases = {queued: "W kolejce", running: "W toku", success: "Gotowe", failed: "Błąd", interrupted: "Przerwano", cancelled: "Anulowano"};
const taskStates = {queued: "W kolejce", preparing: "Przygotowanie", starting: "Uruchamianie", running: "W toku", waiting: "Oczekuje"};
let request = null;
let sending = false;
let pending = false;
let signature = "";

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

function badge(text, kind) { return node("span", text, "badge " + kind); }
function empty(text) { return node("p", text, "empty"); }
function issue(text) {
  byId("issue").textContent = text || "";
  byId("issue").hidden = !text;
}
function newRequest(target) {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return {target, id: Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("")};
}
function openUpdate(target) {
  request = newRequest(target);
  byId("dialog-title").textContent = "Aktualizacja · " + target;
  byId("detail").textContent = target === "reviewer"
    ? "Przywrócenie kontenera z konfiguracji hosta i instalacja najnowszego pr-review mogą przerwać trwające recenzje."
    : "Panel pobierze zatwierdzoną wersję z main, zbuduje obraz i odtworzy tę instancję. Jej aktywne sesje mogą zostać przerwane.";
  byId("idle-option").hidden = target === "reviewer";
  byId("idle-mode").checked = byId("idle-mode").disabled = false;
  byId("submit").textContent = "Zleć aktualizację";
  byId("feedback").textContent = "";
  byId("confirm").showModal();
}
function openRollback(target) {
  request = {...newRequest(target), mode: "rollback"};
  byId("dialog-title").textContent = "Przywracanie obrazu · " + target;
  byId("detail").textContent = "Panel odtworzy tę instancję z zapisanego obrazu. Katalog wdrożenia i wspólny tag agents:latest zostają bez zmian. Aktywne sesje mogą zostać przerwane.";
  byId("idle-option").hidden = true;
  byId("submit").textContent = "Przywróć obraz";
  byId("feedback").textContent = "";
  byId("confirm").showModal();
}
function updateButton(instance, disabled) {
  const button = node("button", "Aktualizuj");
  button.type = "button";
  button.disabled = disabled || instance.state !== "running";
  button.setAttribute("aria-label", "Aktualizuj " + instance.target);
  button.addEventListener("click", () => openUpdate(instance.target));
  return button;
}
function rollbackButton(instance, disabled) {
  const button = node("button", "Przywróć obraz");
  button.type = "button";
  button.disabled = disabled || !instance.rollback;
  button.setAttribute("aria-label", "Przywróć obraz " + instance.target);
  button.addEventListener("click", () => openRollback(instance.target));
  return button;
}
function reading(label, value) {
  const el = node("span");
  el.append(node("small", label), document.createTextNode(value ?? "—"));
  return el;
}
function card(instance, busy, versions) {
  const item = node("article", undefined, "card");
  const header = node("div", undefined, "card-head");
  header.append(node("h3", instance.target), badge(states[instance.state] || instance.state,
    instance.state === "running" ? "good" : "warn"));
  const readings = node("div", undefined, "readings");
  readings.append(reading("CPU", instance.stats?.cpu), reading("RAM", instance.stats?.memory),
    reading("Zadania", instance.activity?.total));
  const controls = node("div", undefined, "controls");
  controls.append(updateButton(instance, busy), rollbackButton(instance, busy));
  item.append(header, readings, versionInfo(instance.target, versions), controls);
  return item;
}

function render(data) {
  byId("timestamp").textContent = data.sampled ? "Pomiar Dockera o " + clock(data.sampled * 1000) : "Brak pomiaru Dockera";
  issue(data.issue);
  showPushOption(data.pushKey);
  const key = JSON.stringify([data.instances, data.jobs, data.issue, data.history, data.versions,
    data.disk, data.diskHistory, data.diskAlert, Math.floor((data.diskSampled || 0) / 60)]);
  if (key === signature) return;
  signature = key;
  const agents = data.instances.filter(i => i.target !== "reviewer");
  const online = agents.filter(i => i.state === "running");
  const unknown = online.some(i => !i.activity);
  const busy = Boolean(data.issue) || data.jobs.some(j => ["queued", "running"].includes(j.state));
  const review = data.instances.find(i => i.target === "reviewer");
  const total = online.reduce((n, i) => n + (i.activity?.total || 0), 0);
  byId("online").textContent = data.sampled ? online.length + " / " + agents.length : "—";
  byId("active").textContent = !data.sampled || (unknown && !total) ? "—" : total + (unknown ? "+" : "");
  byId("review-state").textContent = review ? (states[review.state] || review.state) : "—";
  byId("instances").replaceChildren(...(agents.length ? agents.map(i => card(i, busy, data.versions))
    : [empty(data.sampled ? "Brak skonfigurowanych instancji T3." : "Oczekiwanie na dane z hosta.")]));
  const tasks = [];
  for (const i of online) {
    for (const t of i.activity?.tasks || []) {
      const el = node("div", undefined, "row");
      el.append(node("p", t.title || "Zadanie bez tytułu", "row-title"),
        node("p", [i.target, t.provider, taskStates[t.status] || t.status, "zlecono " + clock(t.since)].filter(Boolean).join(" · "), "meta"));
      tasks.push(el);
    }
    if (i.activity && i.activity.total > i.activity.tasks.length) {
      tasks.push(empty(i.target + " · Pokazano 25 ostatnio zleconych zadań."));
    }
  }
  if (unknown || !data.sampled) tasks.push(empty("Dane o zadaniach są częściowo lub chwilowo niedostępne."));
  byId("tasks").replaceChildren(...(tasks.length ? tasks : [empty("Brak trwających zadań.")]));
  const controls = node("div", undefined, "controls");
  if (review?.state === "running") {
    const link = node("a", "Otwórz pr-review ↗", "action primary");
    link.href = "/pr-review"; link.target = "_blank"; link.rel = "noopener noreferrer";
    controls.append(link);
  }
  if (review) controls.append(updateButton(review, busy));
  else controls.append(node("span", data.sampled ? "Usługa nie jest skonfigurowana." : "Oczekiwanie na dane.", "meta"));
  byId("review-tools").replaceChildren(controls);
  renderMetrics(data);
  renderDisk(data);
  byId("jobs").replaceChildren(...(data.jobs.length ? data.jobs.map(jobRow) : [empty("Brak zleconych aktualizacji.")]));
  showLinkedJob(data.jobs);
}

function jobRow(job) {
  const row = node("div", undefined, "row");
  row.id = "job-" + job.id;
  const head = node("div", undefined, "row-head");
  const kind = {success: "good", failed: "bad", interrupted: "bad"}[job.state] || "warn";
  const title = job.mode === "rollback" ? job.target + " · obraz" : (job.target === "reviewer" ? "pr-review" : job.target);
  head.append(node("strong", title), badge(job.mode === "idle" && job.state === "queued" ? "Czeka na bezczynność" : phases[job.state], kind));
  row.append(head, node("p", new Date(job.created * 1000).toLocaleString("pl-PL") +
    (job.stage ? " · " + job.stage : ""), "meta"));
  if (job.mode === "idle" && job.state === "queued") {
    const cancel = node("button", "Anuluj oczekiwanie");
    cancel.onclick = async () => {
      cancel.disabled = true;
      try { await post("/api/cancel", {id: job.id}); await refresh(); }
      catch (error) { issue(error.message); cancel.disabled = false; }
    };
    row.append(cancel);
  }
  return row;
}

// Include the response body in the deadline. A lost VPN connection can leave its headers readable.
async function panelRequest(path, options) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(path, {...options, signal: controller.signal});
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw Error(detail?.error || "Serwer odrzucił zlecenie.");
    }
    if (options.method !== "POST") return await response.json();
  } finally { clearTimeout(timer); }
}

async function refresh() {
  if (pending) return;
  pending = true;
  try {
    render(await panelRequest("/api/status", {cache: "no-store"}));
  } catch {
    issue("Nie można odświeżyć danych. Sprawdź połączenie z VPN.");
    signature = "";
    document.querySelectorAll(".controls button").forEach(button => { button.disabled = true; });
  } finally { pending = false; }
}

byId("cancel").addEventListener("click", () => byId("confirm").close());
byId("confirm").addEventListener("cancel", e => { if (sending) e.preventDefault(); });
byId("submit").addEventListener("click", async () => {
  if (sending || !request) return;
  if (!("mode" in request)) request.mode = byId("idle-mode").checked ? "idle" : "now";
  byId("idle-mode").disabled = true;
  sending = true;
  byId("submit").disabled = byId("cancel").disabled = true;
  try {
    await panelRequest("/api/updates", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(request)});
    byId("confirm").close();
    await refresh();
  } catch (error) {
    byId("feedback").textContent = error instanceof TypeError || error.name === "AbortError"
      ? "Brak odpowiedzi. Możesz ponowić to samo zlecenie." : error.message;
  } finally { sending = false; byId("submit").disabled = byId("cancel").disabled = false; }
});
if (/iPhone/.test(navigator.userAgent) && !navigator.standalone &&
    !window.matchMedia("(display-mode: standalone)").matches) {
  byId("install-help").hidden = false;
}
if (window.isSecureContext && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => { /* Online use is still available. */ });
}
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
