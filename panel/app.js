"use strict";
const byId = id => document.getElementById(id);
const clock = new Intl.DateTimeFormat("pl-PL", {hour: "2-digit", minute: "2-digit"}).format;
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
let period = "1h";
let taskData;
let taskTimes = [];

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
  byId("attention").hidden = !text && !byId("alerts").childElementCount;
}
function newRequest(target) {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return {target, id: Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("")};
}
function openUpdate(target) {
  request = newRequest(target);
  byId("dialog-title").textContent = "Aktualizacja · " + target;
  byId("detail").textContent = "Panel pobierze zatwierdzoną wersję z main, zbuduje obraz i odtworzy tę instancję. Jej aktywne sesje mogą zostać przerwane.";
  byId("idle-option").hidden = false;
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
  item.id = "instance-" + instance.target;
  const header = node("div", undefined, "card-head");
  header.append(node("h3", instance.target), badge(states[instance.state] || instance.state,
    instance.state === "running" ? "good" : "warn"));
  const readings = node("div", undefined, "readings");
  readings.append(reading("CPU", instance.stats?.cpu), reading("RAM", instance.stats?.memory),
    reading("Zadania", instance.activity?.total));
  const controls = node("div", undefined, "controls");
  controls.append(updateButton(instance, busy), rollbackButton(instance, busy));
  if (instance.state === "running") {
    const usage = node("button", "Użycie modeli");
    usage.addEventListener("click", () => openUsage(instance.target));
    controls.append(usage);
  }
  item.append(header, readings, versionInfo(instance.target, versions), controls);
  return item;
}

function attentionItems(data) {
  const items = [];
  if (!data.issue) {
    for (const i of data.instances) {
      const link = "instance-" + i.target;
      if (i.state !== "running") {
        items.push([link, i.target, states[i.state] || i.state]);
      } else {
        const missing = [];
        if (!i.stats) missing.push("CPU i RAM");
        if (!i.activity) missing.push("zadania");
        if (missing.length) items.push([link, i.target, "Brak danych · " + missing.join(", ")]);
      }
    }
  }
  if (data.diskSampled && !data.disk) items.push(["disk-title", "Dysk VPS", "Brak pomiaru"]);
  if (data.disk && data.diskAlert?.above) {
    items.push(["disk-title", "Dysk VPS", "Zajęte " + data.disk.percent.toLocaleString("pl-PL") +
      "% · próg " + data.diskAlert.threshold + "%"]);
  }
  // Jobs are newest first. A cancellation or a pending retry does not resolve a failure.
  const seen = new Set();
  for (const job of data.jobs) {
    if (seen.has(job.target) || !["failed", "interrupted", "success"].includes(job.state)) continue;
    seen.add(job.target);
    if (job.state === "success") continue;
    const action = job.mode === "rollback" ? "Przywracanie obrazu" : "Aktualizacja";
    items.push(["job-" + job.id, job.target, action + " · " + phases[job.state]]);
  }
  return items;
}

function renderAttention(data) {
  const items = attentionItems(data);
  byId("alerts").replaceChildren(...items.map(([id, title, detail]) => {
    const link = node("a");
    link.href = "#" + id;
    link.append(node("strong", title), node("span", detail));
    return link;
  }));
  issue(data.issue);
}

function taskTime(since, now) {
  const start = Date.parse(since);
  if (!Number.isFinite(start) || start > now) return "Czas niedostępny";
  const minutes = Math.floor((now - start) / 60000);
  const elapsed = minutes < 1 ? "< 1 min" : minutes < 60 ? minutes + " min"
    : Math.floor(minutes / 60) + " godz. " + minutes % 60 + " min";
  return "Zlecono o " + clock(start) + " · od zlecenia " + elapsed;
}

function matchesTask(task, query, state) {
  return (!state || task.status === state) &&
    [task.title || "Zadanie bez tytułu", task.provider || ""].some(value => value.toLocaleLowerCase("pl-PL").includes(query));
}

function drawTasks() {
  if (!taskData) return;
  const target = byId("task-target").value, state = byId("task-state").value;
  const query = byId("task-search").value.trim().toLocaleLowerCase("pl-PL");
  const filtered = Boolean(query || state || target);
  const rows = [], notices = [];
  let available = 0;
  taskTimes = [];
  for (const i of taskData.instances) {
    if (i.state !== "running" || (target && i.target !== target)) continue;
    if (!i.activity) {
      notices.push(empty(i.target + " · Dane o zadaniach są niedostępne."));
      continue;
    }
    available += i.activity.tasks.length;
    for (const t of i.activity.tasks) {
      if (!matchesTask(t, query, state)) continue;
      const el = node("div", undefined, "row");
      const time = node("p", undefined, "meta");
      taskTimes.push([time, t.since]);
      el.append(node("p", t.title || "Zadanie bez tytułu", "row-title"),
        node("p", [i.target, t.provider, taskStates[t.status] || t.status].filter(Boolean).join(" · "), "meta"), time);
      rows.push(el);
    }
    if (i.activity.total > i.activity.tasks.length) {
      notices.push(empty(i.target + " · Filtry obejmują 25 ostatnio zleconych zadań z " + i.activity.total + "."));
    }
  }
  if (taskData.issue) notices.push(empty("Brak świeżych danych o zadaniach."));
  byId("task-clear").disabled = !filtered;
  byId("task-count").textContent = "Wyniki: " + rows.length + " z " + available;
  if (!rows.length && (available || !notices.length)) {
    rows.push(empty(filtered ? "Brak zadań pasujących do filtrów." : "Brak trwających zadań."));
  }
  updateTaskTimes();
  byId("tasks").replaceChildren(...rows, ...notices);
}

function updateTaskTimes() {
  const now = Date.now();
  for (const [el, since] of taskTimes) {
    const text = taskTime(since, now);
    if (el.textContent !== text) el.textContent = text;
  }
}

function renderTasks(data) {
  if (!taskData) {
    for (const [value, label] of Object.entries(taskStates)) byId("task-state").append(new Option(label, value));
  }
  const select = byId("task-target");
  const targets = data.instances.map(i => i.target);
  if (select.length !== targets.length + 1 || targets.some((name, i) => select.options[i + 1].value !== name)) {
    const previous = select.value;
    select.replaceChildren(new Option("Wszystkie instancje", ""), ...targets.map(name => new Option(name, name)));
    if (targets.includes(previous)) select.value = previous;
  }
  taskData = data;
  drawTasks();
}

function render(data) {
  // A tab can outlive a rollback to a server that lists the legacy service or only supports hourly data.
  data.instances = data.instances.filter(i => i.target !== "reviewer");
  const hourlyOnly = !data.window;
  byId("range-24h").disabled = byId("range-7d").disabled = hourlyOnly;
  if (hourlyOnly) {
    const end = Math.floor((data.diskSampled || data.sampled || Date.now() / 1000) / 60) * 60;
    data.window = {start: end - 59 * 60, end, step: 60};
  }
  byId("timestamp").textContent = data.sampled ? "Pomiar Dockera o " + clock(data.sampled * 1000) : "Brak pomiaru Dockera";
  showPushOption(data.pushKey);
  const key = JSON.stringify([data.instances, data.jobs, data.issue, data.history, data.versions,
    data.disk, data.diskHistory, data.diskAlert, data.window, Boolean(data.diskSampled)]);
  if (key === signature) {
    issue(data.issue);
    updateTaskTimes();
    return;
  }
  renderAttention(data);
  renderTasks(data);
  signature = key;
  const agents = data.instances;
  const online = agents.filter(i => i.state === "running");
  const unknown = online.some(i => !i.activity);
  const busy = Boolean(data.issue) || data.jobs.some(j => ["queued", "running"].includes(j.state));
  const total = online.reduce((n, i) => n + (i.activity?.total || 0), 0);
  byId("online").textContent = data.sampled ? online.length + " / " + agents.length : "—";
  byId("active").textContent = !data.sampled || (unknown && !total) ? "—" : total + (unknown ? "+" : "");
  byId("instances").replaceChildren(...(agents.length ? agents.map(i => card(i, busy, data.versions))
    : [empty(data.sampled ? "Brak skonfigurowanych instancji T3." : "Oczekiwanie na dane z hosta.")]));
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
  const title = job.mode === "rollback" ? job.target + " · obraz" : job.target;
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
async function panelRequest(path, options, timeout = 12000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {...options, signal: controller.signal});
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw Object.assign(Error(detail?.error || "Serwer odrzucił zlecenie."), {status: response.status});
    }
    if (options.method !== "POST") return await response.json();
  } finally { clearTimeout(timer); }
}

const count = new Intl.NumberFormat("pl-PL").format;
const dollars = new Intl.NumberFormat("pl-PL", {style: "currency", currency: "USD", maximumFractionDigits: 4}).format;
const modelCost = cost => cost === null ? "Brak wyceny" : dollars(cost);

function usageTotals(models) {
  const tokens = models.reduce((sum, m) => sum + m.input + m.output, 0);
  const cost = models.length && models.every(m => m.cost !== null)
    ? models.reduce((sum, m) => sum + m.cost, 0) : null;
  return {tokens, cost};
}

function usageMetrics(pairs) {
  const metrics = node("div", undefined, "metrics");
  for (const [label, value] of pairs) {
    const cell = node("div");
    cell.append(node("span", label), node("strong", value));
    metrics.append(cell);
  }
  return metrics;
}

function runDuration(seconds) {
  if (seconds === null) return "Brak danych";
  if (seconds < 60) return seconds + " s";
  const minutes = Math.floor(seconds / 60);
  return minutes < 60 ? minutes + " min " + seconds % 60 + " s"
    : count(Math.floor(minutes / 60)) + " godz. " + minutes % 60 + " min";
}

function drawRuns(models, results) {
  const total = models.reduce((sum, m) => sum + m.runs, 0);
  const seconds = models.some(m => m.seconds === null) ? null : models.reduce((sum, m) => sum + m.seconds, 0);
  const rows = node("div", undefined, "rows");
  for (const m of models) {
    const row = node("div", undefined, "row");
    const header = node("div", undefined, "row-head");
    header.append(node("strong", m.model ?? "Nieznany model"), node("span", runDuration(m.seconds), "badge"));
    const numbers = node("div", undefined, "readings");
    numbers.append(reading("Przebiegi", count(m.runs)), reading("Kroki narzędzi", count(m.tools)),
      reading("Subagenci", count(m.subagents)));
    row.append(header, node("p", m.provider, "meta"), numbers);
    rows.append(row);
  }
  results.append(usageMetrics([["Zakończone przebiegi", count(total)], ["Łączny czas", runDuration(seconds)]]), rows);
}

function drawUsage(data, runs) {
  const results = byId("usage-results");
  byId("usage-status").textContent = data.since + " – " + data.until + " UTC";
  if (data.partial) {
    const missing = data.unpriced ? " Wpisy bez wyceny: " + count(data.unpriced) + "." : "";
    results.append(node("p", "Dane częściowe. Niektóre źródła lub ceny są niedostępne." + missing, "notice"));
  }
  if (!data.models.length) {
    results.append(empty(runs ? "Brak zakończonych przebiegów w tym okresie." : "Brak danych o modelach z tego okresu."));
    return;
  }
  if (runs) return drawRuns(data.models, results);
  const {tokens, cost} = usageTotals(data.models);
  const metrics = usageMetrics([["Tokeny", count(tokens)], ["Wycena API", modelCost(cost)]]);
  const rows = node("div", undefined, "rows");
  for (const m of data.models.slice().sort((a, b) => (b.input + b.output) - (a.input + a.output))) {
    const row = node("div", undefined, "row");
    const header = node("div", undefined, "row-head");
    header.append(node("strong", m.model), node("span", modelCost(m.cost), "badge"));
    const share = node("meter");
    share.max = tokens || 1;
    share.value = m.input + m.output;
    share.setAttribute("aria-label", "Udział w zużyciu tokenów modelu " + m.model);
    const numbers = node("div", undefined, "readings");
    numbers.append(reading("Wejście", count(m.input)), reading("w tym z pamięci", count(m.cached)),
      reading("Wyjście", count(m.output)));
    row.append(header, node("p", m.provider + " · " + count(m.input + m.output) + " tokenów", "meta"), share, numbers);
    rows.append(row);
  }
  results.append(metrics, rows);
}

let usageRequest = 0;
let usageTarget;
function openUsage(target) {
  usageTarget = target;
  byId("usage-instance").textContent = target + " · 7 dni";
  byId("usage").showModal();
  return loadUsage(false);
}

async function loadUsage(runs) {
  const requestId = ++usageRequest;
  const dialog = byId("usage");
  byId("usage-cost").setAttribute("aria-pressed", String(!runs));
  byId("usage-runs").setAttribute("aria-pressed", String(runs));
  byId("usage-cost-note").hidden = runs;
  byId("usage-runs-note").hidden = !runs;
  byId("usage-status").textContent = "Pobieranie danych z ostatnich 7 dni…";
  byId("usage-results").replaceChildren();
  try {
    const path = "/api/usage/" + encodeURIComponent(usageTarget) + (runs ? "/runs" : "");
    const data = await panelRequest(path, {cache: "no-store"}, 40000);
    if (dialog.open && requestId === usageRequest) drawUsage(data, runs);
  } catch {
    if (dialog.open && requestId === usageRequest) {
      byId("usage-status").textContent = "Nie udało się odczytać danych z T3. Spróbuj ponownie za chwilę.";
    }
  }
}
byId("usage-cost").addEventListener("click", () => loadUsage(false));
byId("usage-runs").addEventListener("click", () => loadUsage(true));
byId("usage-close").addEventListener("click", () => byId("usage").close());

async function refresh() {
  if (pending) return;
  pending = true;
  const selected = period;
  try {
    const path = selected === "1h" ? "/api/status" : "/api/status?range=" + selected;
    const data = await panelRequest(path, {cache: "no-store"});
    if (selected === period) render(data);
  } catch (error) {
    if (selected !== period) return;
    if (selected !== "1h" && error.status === 404) {
      byId("range-1h").click();
      return;
    }
    updateTaskTimes();
    issue("Nie można odświeżyć danych. Sprawdź połączenie z VPN.");
    if (byId("metric-target").disabled && !signature) {
      byId("resolution").textContent = "Nie udało się pobrać pomiarów. Ponawiam próbę…";
    }
    signature = "";
    document.querySelectorAll(".controls button").forEach(button => { button.disabled = true; });
  } finally {
    pending = false;
    if (selected !== period) refresh();
  }
}

for (const range of ["1h", "24h", "7d"]) {
  byId("range-" + range).addEventListener("click", () => {
    if (period === range) return;
    byId("range-" + period).setAttribute("aria-pressed", "false");
    period = range;
    byId("range-" + period).setAttribute("aria-pressed", "true");
    signature = "";
    byId("resolution").textContent = "Pobieranie pomiarów…";
    byId("charts").replaceChildren();
    byId("disk-chart").replaceChildren();
    byId("metric-target").disabled = true;
    refresh();
  });
}
byId("task-search").addEventListener("input", drawTasks);
byId("task-target").addEventListener("change", drawTasks);
byId("task-state").addEventListener("change", drawTasks);
byId("task-clear").addEventListener("click", () => {
  byId("task-search").value = byId("task-target").value = byId("task-state").value = "";
  drawTasks();
  byId("task-search").focus();
});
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
