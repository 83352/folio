"use strict";
const SHELL = "folio-shell-v5";
const DATA = "folio-data-v1";
const SHELL_FILES = [
  "/",
  "/static/style.css",
  "/static/app.js",
  "/static/theme.js",
  "/static/icon.svg",
  "/static/folio.webmanifest",
  "/static/fonts/source-serif-4-latin.woff2",
  "/static/fonts/public-sans-latin.woff2",
];
const SAVED = ["/api/today", "/api/items", "/api/digests"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("folio-shell") && k !== SHELL).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(req) {
  const cache = await caches.open(DATA);
  try {
    const res = await fetch(req);
    if (res.ok) {
      const body = await res.clone().arrayBuffer();
      const headers = new Headers(res.headers);
      headers.set("X-Folio-Saved", String(Date.now()));
      await cache.put(req, new Response(body, { status: 200, headers }));
    } else if (res.status === 401) {
      await caches.delete(DATA);
    }
    return res;
  } catch {
    const hit = await cache.match(req);
    if (!hit) return new Response("{}", { status: 503, headers: { "X-Folio-Offline": "1", "Content-Type": "application/json" } });
    const headers = new Headers(hit.headers);
    headers.set("X-Folio-Offline", "1");
    return new Response(await hit.arrayBuffer(), { status: 200, headers });
  }
}
async function shellFirst(req) {
  const cache = await caches.open(SHELL);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch {
    return (await cache.match(req, { ignoreSearch: true })) || (await cache.match("/")) || Response.error();
  }
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (SAVED.some((p) => url.pathname === p)) return e.respondWith(networkFirst(e.request));
  if (e.request.mode === "navigate" || url.pathname.startsWith("/static/")) return e.respondWith(shellFirst(e.request));
});

self.addEventListener("push", (e) => {
  let m = {};
  try {
    m = e.data ? e.data.json() : {};
  } catch {
    m = { body: e.data ? e.data.text() : "" };
  }
  e.waitUntil(
    self.registration.showNotification(m.title || "Folio", {
      body: m.body || "",
      tag: m.tag || "folio",
      icon: "/static/folio-192.png",
      data: { url: m.url || "/#today" },
    }),
  );
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const target = new URL(e.notification.data?.url || "/", location.origin).href;
  e.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const c of list) if (new URL(c.url).origin === location.origin) return c.navigate(target).then((w) => (w || c).focus());
      return clients.openWindow(target);
    }),
  );
});
