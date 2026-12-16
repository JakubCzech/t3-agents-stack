"use strict";

async function post(path, body) {
  const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)});
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw Error(result.error || "Serwer odrzucił żądanie.");
  }
}

function versionInfo(target, versions) {
  const info = node("div", undefined, "versions");
  const deployed = versions?.instances?.[target], main = versions?.main;
  const label = version => version ? version.slice(0, 8) : "nieznany";
  info.append(node("p", "Wdrożono: T3 " + (deployed?.version || "—") + " · commit " + label(deployed?.revision)));
  info.append(node("p", main ? "main: T3 " + (main.version || "—") + " · " + label(main.revision)
    : "Wersja z main jest chwilowo niedostępna."));
  if (deployed?.changes?.length) {
    const list = node("ul");
    for (const change of deployed.changes) list.append(node("li", change));
    info.append(list);
  }
  return info;
}

let metricsData;
function renderMetrics(data) {
  metricsData = data;
  const select = byId("metric-target"), targets = data.instances.map(i => i.target);
  if (select.length !== targets.length || targets.some((name, i) => select.options[i].value !== name)) {
    const previous = select.value;
    select.replaceChildren(...targets.map(name => new Option(name, name)));
    if (targets.includes(previous)) select.value = previous;
  }
  select.disabled = !targets.length;
  const step = data.window.step;
  byId("resolution").textContent = step === 60 ? "Ostatni pomiar w każdej minucie."
    : "Maksima w przedziałach po " + step / 60 + " min.";
  drawMetrics();
}
function drawMetrics() {
  const rows = metricsData?.history?.[byId("metric-target").value];
  const charts = byId("charts");
  charts.replaceChildren();
  if (!Array.isArray(rows) || !rows.length) { charts.append(empty("Brak pomiarów w tym okresie.")); return; }
  for (const [index, title, unit, color] of [[1, "CPU", "%", "#b6e89a"], [2, "RAM", " MiB", "#8bcfe0"]]) {
    charts.append(metricChart(rows.map(row => [row[0], row[index]]), metricsData.window, title, unit, color));
  }
}

function metricChart(points, {start, end, step}, title, unit, color, scale) {
  const tick = time => step === 60 ? clock(time * 1000) : new Date(time * 1000).toLocaleString("pl-PL",
    {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
  const max = Math.max(...points.map(point => point[1])), last = points[points.length - 1][1];
  const label = title + (step === 60 ? " · ostatnio " + last + unit : "") + " · maks. " + max + unit;
  const figure = node("figure"), canvas = node("canvas");
  canvas.width = 600; canvas.height = 100;
  canvas.setAttribute("role", "img"); canvas.setAttribute("aria-label", label);
  figure.append(node("figcaption", label), canvas, node("small", tick(start) + " – " + tick(end)));
  const ctx = canvas.getContext("2d");
  ctx.strokeStyle = ctx.fillStyle = color;
  ctx.lineWidth = 3;
  let previous;
  for (const [minute, value] of points) {
    const x = 3 + (minute - start) / (end - start + 60 - step) * 594;
    const y = 95 - value / (scale || max || 1) * 88;
    if (previous && minute - previous.minute <= step) {
      ctx.beginPath(); ctx.moveTo(previous.x, previous.y); ctx.lineTo(x, y); ctx.stroke();
    }
    ctx.fillRect(x - 2, y - 2, 4, 4);
    previous = {minute, x, y};
  }
  return figure;
}

function renderDisk(data) {
  const usage = byId("disk-usage"), disk = data.disk;
  if (disk) {
    const size = bytes => (bytes / 2 ** 30).toLocaleString("pl-PL", {maximumFractionDigits: 2}) + " GiB";
    usage.textContent = "Zajęte: " + size(disk.used) + " z " + size(disk.total) +
      " (" + disk.percent.toLocaleString("pl-PL") + "%) · Wolne: " + size(disk.free);
  } else {
    usage.textContent = "Bieżący pomiar dysku jest niedostępny.";
  }
  if (data.diskAlert?.threshold) {
    usage.textContent += " · Próg: " + data.diskAlert.threshold + "%";
    if (disk && data.diskAlert.above) usage.textContent += " · próg przekroczony";
  }
  const chart = byId("disk-chart");
  chart.replaceChildren(data.diskHistory?.length
    ? metricChart(data.diskHistory, data.window, "Zajętość dysku", "%", "#e7b778", 100)
    : empty("Brak pomiarów w tym okresie."));
}

function readJobLink() {
  const query = /^\?(?:signin&)?job=([a-f0-9]{32})$/.exec(location.search);
  const legacy = /^#job-([a-f0-9]{32})$/.exec(location.hash);
  if (location.hash && !legacy) return null;
  const id = legacy?.[1] || query?.[1];
  // Keep the ID in the request URL so a later reload can recover it offline or after login.
  if (id && (location.search !== "?job=" + id || legacy)) {
    history.replaceState(null, "", "/?job=" + id);
  } else if (location.search === "?signin") {
    history.replaceState(null, "", "/" + location.hash);
  }
  return id;
}

let selectedJobs = [], linkedRequest = 0, lastScrolled = "";
let linkedJob = readJobLink();
async function showLinkedJob(jobs = selectedJobs) {
  selectedJobs = jobs;
  const id = linkedJob;
  const ticket = ++linkedRequest;
  const detail = byId("linked-job");
  detail.replaceChildren();
  if (!id) { lastScrolled = ""; return; }
  if (!jobs.some(job => job.id === id)) {
    try {
      const response = await fetch("/api/jobs/" + id, {cache: "no-store"});
      if (!response.ok) throw Error();
      const job = await response.json();
      if (ticket !== linkedRequest) return;
      detail.append(jobRow(job));
    } catch {
      if (ticket === linkedRequest) detail.append(empty("Nie można pobrać szczegółów aktualizacji."));
      return;
    }
  }
  if (lastScrolled !== id) {
    byId("job-" + id)?.scrollIntoView({block: "center"});
    lastScrolled = id;
  }
}
function followJobLink() {
  const id = readJobLink();
  if (id === linkedJob) return;
  linkedJob = id;
  showLinkedJob();
}
window.addEventListener("popstate", followJobLink);
window.addEventListener("hashchange", followJobLink);
document.getElementById("metric-target").addEventListener("change", drawMetrics);

let publicKey, deviceSubscription, working = false, registration;
function pushControls(message) {
  const button = byId("push-toggle");
  const available = !!(publicKey && registration && "PushManager" in window && "Notification" in window);
  button.disabled = working || !available;
  button.textContent = deviceSubscription ? "Wyłącz powiadomienia" : "Włącz powiadomienia";
  byId("push-info").textContent = message || (!publicKey ? "Powiadomienia nie są skonfigurowane na hoście."
    : !available ? "Na iPhonie otwórz zainstalowaną aplikację przez HTTPS." : "Wynik aktualizacji na tym urządzeniu.");
}
function showPushOption(key) {
  if (publicKey === key) return;
  publicKey = key;
  pushControls();
  if (key && navigator.serviceWorker && "PushManager" in window) {
    navigator.serviceWorker.ready.then(async reg => {
      registration = reg;
      deviceSubscription = await reg.pushManager.getSubscription();
      const savedKey = deviceSubscription?.options?.applicationServerKey;
      if (savedKey) {
        const encoded = btoa(String.fromCharCode(...new Uint8Array(savedKey)))
          .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
        if (encoded !== key) {
          pushControls("Host zmienił klucz. Wyłącz powiadomienia, a potem włącz je ponownie.");
          return;
        }
      }
      // Restore an existing device opt-in if the host recovered an older state backup.
      if (deviceSubscription) await post("/api/subscribe", deviceSubscription.toJSON());
      pushControls();
    }).catch(() => pushControls("Nie udało się potwierdzić ustawień powiadomień. Otwórz panel ponownie."));
  }
}
document.getElementById("push-toggle").onclick = async () => {
  if (working || !registration) return;
  working = true; pushControls();
  let message;
  try {
    if (deviceSubscription) {
      await post("/api/unsubscribe", {endpoint: deviceSubscription.endpoint});
      await deviceSubscription.unsubscribe();
      deviceSubscription = null;
    } else {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") throw Error("Aby otrzymywać powiadomienia, zezwól na nie w ustawieniach telefonu.");
      const bytes = Uint8Array.from(atob(publicKey.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
      const sub = await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytes});
      try { await post("/api/subscribe", sub.toJSON()); }
      catch (error) { await sub.unsubscribe(); throw error; }
      deviceSubscription = sub;
    }
  } catch (error) { message = error.message || "Nie udało się zmienić ustawień."; }
  finally { working = false; pushControls(message); }
};
