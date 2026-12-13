"use strict";

self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate" ||
      request.url !== self.location.origin + "/") return;

  // Only a failed launch gets a fallback. Live data and update requests always use the network.
  event.respondWith(fetch(request, {signal: AbortSignal.timeout(8000)}).then(async response => {
    // Let the browser handle the Basic challenge as a top-level navigation, outside this worker route.
    if (response.status === 401) return Response.redirect(self.location.origin + "/?signin");
    // Verify the panel HTML arrived before committing the navigation to a partial document.
    if (response.ok) await response.clone().arrayBuffer();
    return response;
  }).catch(() => new Response(`<!doctype html>
<html lang="pl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>Arendai · Brak połączenia</title>
<style>html{background:#101715;color:#eff5ed;font:100%/1.5 system-ui}main{max-width:28rem;margin:14vh auto;padding:0 1rem}
h1{line-height:1.15}a{display:inline-block;padding:.75rem 1rem;background:#b6e89a;color:#192516;border-radius:.5rem}</style>
<main><h1>Brak połączenia z panelem</h1>
<p>Sprawdź połączenie z VPN Arendai, aby zobaczyć zadania i stan instancji.</p>
<p><a href="/">Spróbuj ponownie</a></p></main></html>`, {
    status: 503,
    headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"}
  })));
});
