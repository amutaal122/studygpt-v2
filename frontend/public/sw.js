// StudyGPT service worker.
// - Offline: a page load that cannot reach the server shows /offline.html.
// - Speed: Next's hashed static files (/_next/static) are cached; their names change when their content does.
//   The cache is capped, so files from old builds are dropped instead of piling up.
// - Privacy: only same-origin GET requests are handled. API calls (another origin) and pages are never cached,
//   so no student data is stored here.
// - Notifications: tapping a "ready" notification opens that result in the app without reloading it,
//   so jobs still running in the tray keep going.
const VERSION = "v2"; // bump when this file's caching rules change
const STATIC_CACHE = `studygpt-static-${VERSION}`;
const SHELL_CACHE = `studygpt-shell-${VERSION}`;
const SHELL = ["/offline.html", "/icons/icon-192.png", "/icons/icon-512.png"];
const MAX_STATIC = 300;

self.addEventListener("install", (event) => {
  // cache: "reload" skips the browser's HTTP cache, so an updated worker always stores fresh copies.
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "reload" }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keep = [STATIC_CACHE, SHELL_CACHE];
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k.startsWith("studygpt-") && !keep.includes(k)).map((k) => caches.delete(k)));
    if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    await self.clients.claim();
  })());
});

/** Keeps the newest MAX_STATIC files. Cache keys come back oldest first. */
async function trim(cache) {
  const keys = await cache.keys();
  await Promise.all(keys.slice(0, Math.max(0, keys.length - MAX_STATIC)).map((k) => cache.delete(k)));
}

async function cacheFirst(event) {
  const cache = await caches.open(STATIC_CACHE);
  const hit = await cache.match(event.request);
  if (hit) return hit;
  const res = await fetch(event.request);
  if (res.ok && res.type === "basic") {
    event.waitUntil(cache.put(event.request, res.clone()).then(() => trim(cache)));
  }
  return res;
}

/** Icons: answer from the cache at once, refresh it in the background. */
async function staleWhileRevalidate(event) {
  const cache = await caches.open(SHELL_CACHE);
  const hit = await cache.match(event.request);
  const fresh = fetch(event.request).then((res) => {
    if (res.ok && res.type === "basic") return cache.put(event.request, res.clone()).then(() => res);
    return res;
  });
  if (hit) {
    event.waitUntil(fresh.catch(() => {}));
    return hit;
  }
  return fresh;
}

async function navigate(event) {
  try {
    const preloaded = await event.preloadResponse; // started by the browser in parallel with the worker waking up
    return preloaded || (await fetch(event.request));
  } catch {
    const page = await caches.match("/offline.html");
    return page || new Response("You are offline. Check your connection, then try again.", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return; // API, auth: straight to the network, never cached

  if (request.mode === "navigate") {
    event.respondWith(navigate(event));
  } else if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(event));
  } else if (url.pathname.startsWith("/icons/")) {
    event.respondWith(staleWhileRevalidate(event));
  }
});

/** Only a path inside this app; anything else (other sites, tricks with tabs or backslashes) opens the home page. */
function appPath(raw) {
  if (typeof raw !== "string" || !raw.startsWith("/") || /[\u0000-\u001f\u007f\\]/.test(raw)) return "/";
  try {
    const u = new URL(raw, self.location.origin);
    return u.origin === self.location.origin ? u.pathname + u.search + u.hash : "/";
  } catch {
    return "/";
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const path = appPath(event.notification.data && event.notification.data.url);
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const open = all.find((c) => new URL(c.url).origin === self.location.origin);
    if (!open) return self.clients.openWindow(path);
    // The page moves itself with the app's router (no reload), so running jobs survive.
    open.postMessage({ type: "studygpt:open", url: path });
    return open.focus();
  })());
});
