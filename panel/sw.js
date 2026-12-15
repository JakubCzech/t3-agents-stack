"use strict";

const panelName = "{{PANEL_NAME}}";
const nameText = panelName.replaceAll("&", "&amp;").replaceAll("<", "&lt;");

self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname !== "/") return;
  const job = /^\?job=([a-f0-9]{32})$/.exec(url.search);
  if (url.search && !job) return;
  const retry = job ? "/?job=" + job[1] : "/";

  // Only a failed launch gets a fallback. Live data and update requests always use the network.
  event.respondWith(fetch(request, {signal: AbortSignal.timeout(8000)}).then(async response => {
    // Let the browser handle the Basic challenge as a top-level navigation, outside this worker route.
    if (response.status === 401) return Response.redirect(self.location.origin + "/?signin" + (job ? "&job=" + job[1] : ""));
    // Verify the panel HTML arrived before committing the navigation to a partial document.
    if (response.ok) await response.clone().arrayBuffer();
    return response;
  }).catch(() => new Response(`<!doctype html>
<html lang="pl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>${nameText} · Brak połączenia</title>
<style>html{background:#101715;color:#eff5ed;font:100%/1.5 system-ui}main{max-width:28rem;margin:14vh auto;padding:0 1rem}
h1{line-height:1.15}a{display:inline-block;padding:.75rem 1rem;background:#b6e89a;color:#192516;border-radius:.5rem}</style>
<main><h1>Brak połączenia z panelem</h1>
<p>Połącz się z VPN, aby zobaczyć zadania i stan instancji w środowisku ${nameText}.</p>
<p><a href="${retry}">Spróbuj ponownie</a></p></main></html>`, {
    status: 503,
    headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"}
  })));
});

self.addEventListener("push", event => {
  let payload = {};
  try { payload = event.data?.json() || {}; } catch { /* Show a generic notification. */ }
  const id = /^[a-f0-9]{32}$/.test(payload.id) ? payload.id : "";
  const result = {success: "Aktualizacja zakończona", failed: "Aktualizacja nie powiodła się",
    interrupted: "Aktualizacja przerwana", disk: "Dysk VPS przekroczył próg"};
  const disk = payload.state === "disk";
  const percent = Number(payload.percent);
  const shown = Number.isInteger(percent) ? String(percent) : String(percent).replace(".", ",");
  event.waitUntil(self.registration.showNotification(panelName, {
    body: disk && Number.isFinite(percent) ? "Zajęte " + shown + "% dysku VPS" : (result[payload.state] || "Nowy wynik aktualizacji"),
    icon: "/icon-192.png", tag: disk ? "disk-alert" : "update-" + id, data: disk ? {} : {id}
  }));
});

self.addEventListener("notificationclick", event => {
  event.notification.close();
  const id = event.notification.data?.id;
  const url = self.location.origin + "/" + (/^[a-f0-9]{32}$/.test(id) ? "?job=" + id : "");
  event.waitUntil((async () => {
    const clients = await self.clients.matchAll({type: "window"});
    const client = clients.find(c => new URL(c.url).origin === self.location.origin);
    if (client) {
      try {
        const opened = await client.navigate(url);
        if (opened) return await opened.focus();
      } catch { /* The window may have closed while the notification was opening. */ }
    }
    return self.clients.openWindow(url);
  })());
});
