// Network first, so data is fresh; the last copy is used offline
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || !e.request.url.startsWith(self.location.origin)) return;
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const c = r.clone(); e.waitUntil(caches.open("saltvagt").then(k => k.put(e.request, c))); }
    return r;
  }).catch(() => caches.match(e.request).then(r => r || Response.error())));
});
