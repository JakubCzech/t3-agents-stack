const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function load(fetch) {
  const elements = new Map(), timers = new Map();
  function element(id) {
    if (!elements.has(id)) elements.set(id, {
      addEventListener(event, callback) { this[event] = callback; },
      setAttribute(key, value) { this[key] = value; },
      showModal() { this.open = true; }, close() { this.open = false; },
    });
    return elements.get(id);
  }
  const context = vm.createContext({fetch, AbortController, crypto: require("node:crypto").webcrypto,
    document: {getElementById: element, querySelectorAll: () => [], addEventListener() {}},
    location: {search: ""}, navigator: {userAgent: ""}, window: {}, setInterval() {},
    setTimeout(fn, delay) { timers.set(fn, delay); return fn; }, clearTimeout(fn) { timers.delete(fn); }
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../panel/app.js"), "utf8"), context);
  return {context, element, expire() {
    assert.ok(timers.size);
    for (const [fn, delay] of timers) { assert.equal(delay, 12000); fn(); }
  }};
}

function stalled(signal) {
  return new Promise((resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
}

test("a stalled status body releases the polling slot", async () => {
  let reads = 0;
  const app = load(async (url, {signal}) => {
    assert.equal(url, "/api/status");
    reads++;
    return {ok: true, status: 200, json: () => stalled(signal)};
  });
  await new Promise(resolve => setImmediate(resolve));
  app.expire();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(app.element("issue").textContent, /VPN/);
  const retry = vm.runInContext("refresh()", app.context);
  await new Promise(resolve => setImmediate(resolve));
  app.expire();
  await retry;
  assert.equal(reads, 2);
});

test("after a lost update response retry sends the same job id", async () => {
  const submissions = [];
  const app = load(async (url, options) => {
    if (url === "/api/status") return {ok: false, json: async () => ({})};
    submissions.push(JSON.parse(options.body));
    return submissions.length === 1 ? stalled(options.signal) : {ok: true, status: 202};
  });
  await new Promise(resolve => setImmediate(resolve));
  vm.runInContext('openUpdate("demo")', app.context);
  const send = app.element("submit").click();
  app.expire();
  await send;
  assert.equal(app.element("submit").disabled, false);
  assert.match(app.element("feedback").textContent, /ponowić/);
  await app.element("submit").click();
  assert.equal(app.element("confirm").open, false);
  assert.equal(submissions.length, 2);
  assert.deepEqual(submissions[0], submissions[1]);
});

test("usage totals count the cache once and never price an unknown model at zero", () => {
  const {context} = load(async () => ({ok: false, json: async () => ({})}));
  const rows = [{input: 10, cached: 4, output: 5, cost: 0.25}, {input: 20, cached: 10, output: 5, cost: 0}];
  assert.equal(context.usageTotals(rows).tokens, 40);
  assert.equal(context.usageTotals(rows).cost, 0.25);
  rows[1].cost = null;
  assert.equal(context.usageTotals(rows).cost, null);
});

test("a late usage response cannot replace another instance's results", async () => {
  let release;
  const {context, element} = load(async path => {
    if (path === "/api/status") return {ok: false, json: async () => ({})};
    if (path === "/api/usage/first") await new Promise(resolve => { release = resolve; });
    return {ok: true, json: async () => path};
  });
  const drawn = [];
  context.drawUsage = data => drawn.push(data);
  element("usage-results").replaceChildren = () => {};
  const first = context.openUsage("first");
  element("usage-close").click();
  await context.openUsage("second");
  release();
  await first;
  assert.deepEqual(drawn, ["/api/usage/second"]);
});

test("the T3 run view ignores a late cost response and keeps its own scope note", async () => {
  let release;
  const {context, element} = load(async path => {
    if (path === "/api/status") return {ok: false, json: async () => ({})};
    if (path === "/api/usage/work") await new Promise(resolve => { release = resolve; });
    return {ok: true, json: async () => path};
  });
  const drawn = [];
  context.drawUsage = (path, runs) => drawn.push([path, runs]);
  element("usage-results").replaceChildren = () => {};
  const first = context.openUsage("work");
  await element("usage-runs").click();
  release();
  await first;
  assert.deepEqual(drawn, [["/api/usage/work/runs", true]]);
  assert.equal(element("usage-runs")["aria-pressed"], "true");
  assert.equal(element("usage-cost-note").hidden, true);
  assert.equal(element("usage-runs-note").hidden, false);
});

test("run duration distinguishes unknown, zero and long overlapping workloads", () => {
  const {context} = load(async () => ({ok: false, json: async () => ({})}));
  assert.equal(context.runDuration(null), "Brak danych");
  assert.equal(context.runDuration(0), "0 s");
  assert.equal(context.runDuration(79), "1 min 19 s");
  assert.equal(context.runDuration(90060), "25 godz. 1 min");
});

test("rollback submits the saved-image mode", async () => {
  const submissions = [];
  const app = load(async (url, options) => {
    if (url === "/api/status") return {ok: false, json: async () => ({})};
    submissions.push(JSON.parse(options.body));
    return {ok: true, status: 202};
  });
  await new Promise(resolve => setImmediate(resolve));
  vm.runInContext('openRollback("demo")', app.context);
  assert.equal(app.element("idle-option").hidden, true);
  assert.equal(app.element("submit").textContent, "Przywróć obraz");
  await app.element("submit").click();
  assert.equal(submissions[0].mode, "rollback");
  assert.equal(submissions[0].target, "demo");
});

test("attention links distinguish missing readings from stopped instances and resolved jobs", () => {
  const {context} = load(async () => ({ok: false, json: async () => ({})}));
  const running = {state: "running", stats: {}, activity: {total: 0, tasks: []}};
  const data = {
    instances: [{...running, target: "ok"},
      {state: "dead", target: "down"}, {state: "running", target: "partial"}],
    diskSampled: 100, disk: null, diskAlert: {above: true, threshold: 90},
    jobs: [{target: "ok", state: "success"}, {target: "ok", state: "failed"},
      {target: "down", state: "cancelled"}, {target: "down", state: "interrupted", id: "latest"},
      {target: "down", state: "failed", id: "older"}],
  };
  const alerts = () => Array.from(context.attentionItems(data), item => Array.from(item));
  assert.deepEqual(alerts(), [["instance-down", "down", "Awaria"],
    ["instance-partial", "partial", "Brak danych · CPU i RAM, zadania"],
    ["disk-title", "Dysk VPS", "Brak pomiaru"], ["job-latest", "down", "Aktualizacja · Przerwano"]]);
  data.issue = "Docker unavailable";
  data.disk = {percent: 91};
  assert.deepEqual(alerts().map(item => item[0]), ["disk-title", "job-latest"]);
  assert.match(alerts()[0][2], /91%/);
  data.diskAlert.above = false;
  data.jobs.unshift({target: "down", state: "success"});
  assert.deepEqual(alerts(), []);
});

test("task filters combine instance, state and case-insensitive title or provider", () => {
  const {context, element} = load(async () => ({ok: false, json: async () => ({})}));
  context.document.createElement = () => ({append(...children) { this.children = children; }});
  const tasks = element("tasks");
  tasks.replaceChildren = (...rows) => { tasks.rows = rows; };
  element("task-target").value = "dev";
  element("task-search").value = "  PRZEGLĄD  ";
  element("task-state").value = "running";
  const activity = {total: 2, tasks: [
    {title: "Przegląd", status: "running", provider: "Claude"},
    {title: "Przegląd API", status: "waiting", provider: "Codex"},
  ]};
  context.data = {instances: ["dev", "qa"].map(target => ({target, state: "running", activity}))};
  vm.runInContext("taskData = data; drawTasks()", context);
  assert.equal(tasks.rows.length, 1);
  assert.equal(tasks.rows[0].children[0].textContent, "Przegląd");
  element("task-search").value = "codex";
  element("task-search").input();
  assert.match(tasks.rows[0].textContent, /Brak zadań/);
  element("task-state").value = "";
  element("task-state").change();
  assert.equal(tasks.rows[0].children[0].textContent, "Przegląd API");
  element("task-target").value = "";
  element("task-target").change();
  assert.equal(tasks.rows.length, 2);
});

test("task duration uses request time and handles invalid or future timestamps", () => {
  const {context} = load(async () => ({ok: false, json: async () => ({})}));
  const since = "2026-12-16T08:30:00Z", start = Date.parse(since);
  assert.match(context.taskTime(since, start + 59999), /< 1 min/);
  assert.match(context.taskTime(since, start + 65 * 60000), /1 godz. 5 min/);
  assert.equal(context.taskTime(since, start - 1), "Czas niedostępny");
  assert.equal(context.taskTime(null, start), "Czas niedostępny");
});

test("a range change during a status request discards the old chart response", async () => {
  const paths = [], rendered = [];
  let release;
  const app = load(async path => {
    paths.push(path);
    if (paths.length === 1) await new Promise(resolve => { release = resolve; });
    return {ok: true, json: async () => path};
  });
  app.context.render = data => rendered.push(data);
  for (const id of ["range-1h", "range-24h", "range-7d"]) app.element(id).setAttribute = () => {};
  for (const id of ["charts", "disk-chart"]) app.element(id).replaceChildren = () => {};
  app.element("range-24h").click();
  app.element("range-7d").click();
  release();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(paths, ["/api/status", "/api/status?range=7d"]);
  assert.deepEqual(rendered, ["/api/status?range=7d"]);
});

function stubSections(context) {
  context.showPushOption = () => {};
  vm.runInContext(`
    renderAttention = renderTasks = renderMetrics = renderDisk = showLinkedJob = () => {};
    node = () => ({append() {}});
    for (const id of ["instances", "jobs"]) byId(id).replaceChildren = () => {};
  `, context);
}

test("a server rollback never offers instance actions or charts for the legacy service", () => {
  const {context, element} = load(async () => ({ok: false, json: async () => ({})}));
  stubSections(context);
  const seen = [];
  context.card = instance => instance.target;
  element("instances").replaceChildren = (...targets) => seen.push(targets);
  for (const section of ["renderAttention", "renderTasks", "renderMetrics"]) {
    context[section] = data => seen.push(Array.from(data.instances, i => i.target));
  }
  context.render({sampled: 100, jobs: [], instances: [
    {target: "work", state: "running", activity: {total: 1}},
    {target: "reviewer", state: "running", activity: null},
  ]});
  assert.equal(element("online").textContent, "1 / 1");
  assert.equal(element("active").textContent, "1");
  assert.deepEqual(seen, [["work"], ["work"], ["work"], ["work"]]);
});

test("an hourly server rollback falls back to the server clock and disables longer ranges", async () => {
  const paths = [], data = {diskSampled: 6012, instances: [], jobs: []};
  const {context, element} = load(async path => {
    paths.push(path);
    if (path.includes("?")) return {ok: false, status: 404, json: async () => ({})};
    return {ok: true, json: async () => data};
  });
  stubSections(context);
  for (const id of ["range-1h", "range-24h"]) element(id).setAttribute = () => {};
  for (const id of ["charts", "disk-chart"]) element(id).replaceChildren = () => {};
  element("range-24h").click();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(paths, ["/api/status", "/api/status?range=24h", "/api/status"]);
  assert.deepEqual({...data.window}, {start: 2460, end: 6000, step: 60});
  assert.equal(element("range-24h").disabled, true);
  assert.equal(element("range-7d").disabled, true);
});

test("unchanged status updates elapsed time and clears transient issues", () => {
  const {context, element} = load(async () => ({ok: false, json: async () => ({})}));
  stubSections(context);
  context.data = {window: {step: 60}, instances: [], jobs: []};
  context.time = {};
  vm.runInContext(`
    render(data);
    issue("Temporary failure");
    taskTimes = [[time, new Date(Date.now() - 70_000).toISOString()]];
    render(data);
  `, context);
  assert.match(context.time.textContent, /1 min/);
  assert.equal(element("issue").hidden, true);
});

test("long charts place the last bucket at the right edge without bridging gaps", () => {
  const {context} = load(async () => ({ok: false, json: async () => ({})}));
  context.window.addEventListener = () => {};
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../panel/operations.js"), "utf8"), context);
  for (const [step, end] of [[600, 86400], [3600, 604800]]) {
    const dots = [], lines = [];
    const ctx = {beginPath() {}, moveTo() {}, stroke() {}, lineTo(x) { lines.push(x); },
      fillRect(x) { dots.push(x + 2); }};
    context.document.createElement = () => ({append() {}, setAttribute() {}, getContext: () => ctx});
    context.metricChart([[60, 1], [60 + step, 2], [end - step + 60, 3]],
      {start: 60, end, step}, "CPU", "%", "green");
    assert.equal(dots[0], 3);
    assert.equal(dots[2], 597);
    assert.deepEqual(lines, [dots[1]]);
  }
});
