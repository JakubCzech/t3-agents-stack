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
