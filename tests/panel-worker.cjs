"use strict";

const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const origin = "https://10.8.0.1:8780";
const panelName = 'Łódź & "QA" <test>';
const script = readFileSync(path.join(__dirname, "../panel/sw.js"), "utf8")
  .replace('"{{PANEL_NAME}}"', () => JSON.stringify(panelName));

function worker(fetch, abortSignal = AbortSignal) {
  const handlers = {};
  const self = {location: {origin}, addEventListener(name, fn) { handlers[name] = fn; }};
  vm.runInNewContext(script, {self, fetch, URL, Response, AbortSignal: abortSignal});
  return (url = "/", method = "GET", mode = "navigate") => {
    let response;
    handlers.fetch({request: {url: new URL(url, origin).href, method, mode},
      respondWith(result) { response = result; }});
    return response;
  };
}

test("online launch preserves the response and sends sign-in to a browser navigation", async () => {
  const online = new Response("panel");
  assert.equal(await worker(async () => online)(), online);
  const challenge = await worker(async () => new Response(null, {status: 401}))();
  assert.equal(challenge.status, 302);
  assert.equal(challenge.headers.get("location"), origin + "/?signin");
});

test("a stalled or disconnected launch shows the retry page", async () => {
  const controller = new AbortController();
  const clock = {timeout(ms) { assert.equal(ms, 8000); return controller.signal; }};
  const stalled = worker((request, {signal}) => new Promise((resolve, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), {once: true});
  }), clock)();
  controller.abort();
  const disconnected = worker(async () => { throw new TypeError("Network unavailable"); })();
  for (const response of await Promise.all([stalled, disconnected])) {
    assert.equal(response.status, 503);
    assert.equal(response.headers.get("cache-control"), "no-store");
    const body = await response.text();
    assert.match(body, /href="\/"/);
    assert.ok(body.includes('Łódź &amp; "QA" &lt;test> · Brak połączenia'));
  }
});

test("sign-in, the API, review links and non-navigation requests bypass the worker", () => {
  const dispatch = worker(() => assert.fail("unexpected fetch"));
  for (const url of ["/?signin", "/?signin&job=" + "a".repeat(32), "/?job=invalid",
    "/api/status", "/pr-review", "https://example.test/"]) {
    assert.equal(dispatch(url), undefined);
  }
  assert.equal(dispatch("/api/updates", "POST"), undefined);
  assert.equal(dispatch("/", "GET", "same-origin"), undefined);
});

test("notification launches preserve the job through login and offline retries", async () => {
  const id = "3".repeat(32), path = "/?job=" + id;
  const challenge = await worker(async () => new Response(null, {status: 401}))(path);
  assert.equal(challenge.headers.get("location"), origin + "/?signin&job=" + id);
  const offline = await worker(async () => { throw Error("offline"); })(path);
  assert.equal(offline.status, 503);
  assert.ok((await offline.text()).includes('href="' + path + '"'));
});

test("reloading a previously displayed job preserves it through offline and sign-in retries", async () => {
  const id = "3".repeat(32), canonical = "/?job=" + id;
  for (const entry of [canonical, "/?signin&job=" + id, "/#job-" + id, "/?job=" + "a".repeat(32) + "#job-" + id]) {
    const location = new URL(entry, origin), requests = [];
    const element = {addEventListener() {}, replaceChildren() {}, append() {}, scrollIntoView() {}};
    const page = vm.createContext({
      location, history: {replaceState(_state, _title, url) { location.href = new URL(url, location).href; }},
      document: {getElementById: () => element, createElement: () => ({...element}), addEventListener() {}},
      window: {addEventListener() {}}, navigator: {userAgent: "test"}, setInterval() {},
      fetch: async path => {
        if (path === "/api/status") return new Response(null, {status: 503});
        requests.push(path);
        return Response.json({id, target: "work", state: "success", created: 1});
      }
    });
    page.document.querySelectorAll = () => [];
    for (const file of ["operations.js", "app.js"]) {
      vm.runInContext(readFileSync(path.join(__dirname, "../panel", file), "utf8"), page);
    }
    await vm.runInContext("showLinkedJob([])", page);
    assert.deepEqual(requests, ["/api/jobs/" + id]);
    assert.equal(location.href, origin + canonical);

    location.hash = "activity";
    assert.equal(page.readJobLink(), id);
    assert.equal(location.hash, "#activity");
    location.hash = "";
    const offline = await worker(async () => { throw Error("offline"); })(location.href);
    assert.ok((await offline.text()).includes('href="' + canonical + '"'));
    const challenge = await worker(async () => new Response(null, {status: 401}))(location.href);
    assert.equal(challenge.headers.get("location"), origin + "/?signin&job=" + id);
  }
});

test("a disconnect after the HTML headers still gives the user a retry link", async () => {
  let stream;
  const body = new ReadableStream({start(controller) { stream = controller; }});
  const opening = worker(async () => new Response(body))();
  stream.enqueue(new TextEncoder().encode("<html>"));
  stream.error(new TypeError("Connection lost"));
  const response = await opening;
  assert.equal(response.status, 503);
  assert.match(await response.text(), /href="\/"/);
});

test("push reports the result and opens only the matching local job", async () => {
  const handlers = {}, id = "a".repeat(32);
  let title, notification, opened, pending;
  const self = {location: {origin}, addEventListener(name, fn) { handlers[name] = fn; },
    registration: {async showNotification(name, options) { title = name; notification = options; }},
    clients: {async matchAll() { return []; }, async openWindow(url) { opened = url; }}};
  vm.runInNewContext(script, {self, URL});
  handlers.push({data: {json: () => ({id, state: "failed"})}, waitUntil(p) { pending = p; }});
  await pending;
  assert.equal(title, panelName);
  assert.equal(notification.body, "Aktualizacja nie powiodła się");
  handlers.push({data: {json: () => ({id: "b".repeat(32), state: "disk", percent: 91.5})}, waitUntil(p) { pending = p; }});
  await pending;
  assert.equal(notification.body, "Zajęte 91,5% dysku VPS");
  assert.equal(notification.tag, "disk-alert");
  assert.equal(JSON.stringify(notification.data), "{}");
  handlers.notificationclick({notification: {close() {}, data: notification.data}, waitUntil(p) { pending = p; }});
  await pending;
  assert.equal(opened, origin + "/");
  for (const [value, expected] of [[id, origin + "/?job=" + id], ["https://example.test", origin + "/"]]) {
    handlers.notificationclick({notification: {close() {}, data: {id: value}}, waitUntil(p) { pending = p; }});
    await pending;
    assert.equal(opened, expected);
  }
  self.clients.matchAll = async () => [{url: origin + "/", navigate() { throw Error("window closed"); }}];
  opened = undefined;
  handlers.notificationclick({notification: {close() {}, data: {id}}, waitUntil(p) { pending = p; }});
  await pending;
  assert.equal(opened, origin + "/?job=" + id);
});
