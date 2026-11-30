/* Artyflakes POS Service Worker — version {{ pwa_version }} */
const CACHE_VERSION = "{{ pwa_version|escapejs }}";
const STATIC_CACHE = "artyflakes-static-" + CACHE_VERSION;
const OFFLINE_URL = "{{ offline_url|escapejs }}";

const PRECACHE_URLS = [
  "{{ static_assets.icon_192|escapejs }}",
  "{{ static_assets.icon_512|escapejs }}",
  "{{ static_assets.apple_icon|escapejs }}",
  "{{ static_assets.app_css|escapejs }}",
  "{{ static_assets.pos_css|escapejs }}",
  "{{ static_assets.desktop_css|escapejs }}",
  "{{ static_assets.app_js|escapejs }}",
  "{{ static_assets.downloads_js|escapejs }}",
  "{{ static_assets.pwa_js|escapejs }}"
];

function shouldBypassNavigation(url) {
  const path = url.pathname;
  return (
    path.startsWith("/downloads/") ||
    path.startsWith("/woo/") ||
    path.startsWith("/admin/") ||
    path.startsWith("/media/") ||
    path.endsWith("/pdf/") ||
    path.includes("export") ||
    url.searchParams.has("format")
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then(async (cache) => {
      try {
        await cache.add(new Request(OFFLINE_URL, { credentials: "omit", cache: "reload" }));
      } catch (_) {}
      await Promise.all(
        PRECACHE_URLS.map((assetUrl) =>
          cache.add(new Request(assetUrl, { credentials: "same-origin" })).catch(() => null)
        )
      );
    })
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith("artyflakes-") && k !== STATIC_CACHE)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never cache HTML pages, authenticated POS APIs, reports, invoices, or WooCommerce webhooks.
  if (req.mode === "navigate") {
    if (shouldBypassNavigation(url)) return;
    event.respondWith(
      fetch(req).catch(async () => {
        const cache = await caches.open(STATIC_CACHE);
        return (await cache.match(OFFLINE_URL)) || Response.error();
      })
    );
    return;
  }

  // Safely handle static CSS/JS/images/icons only (never /media/ or API endpoints).
  if (!url.pathname.startsWith("/static/")) return;

  const isCodeAsset = url.pathname.endsWith(".js") || url.pathname.endsWith(".css");
  if (isCodeAsset) {
    // Network-first so deployed CSS/JS updates immediately without stale scripts.
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp && resp.ok && resp.type === "basic") {
            const clone = resp.clone();
            caches.open(STATIC_CACHE).then((c) => c.put(req, clone)).catch(() => null);
          }
          return resp;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // Stale-while-revalidate for static icons/images/fonts.
  event.respondWith(
    caches.match(req).then((cached) => {
      const fetchPromise = fetch(req)
        .then((resp) => {
          if (resp && resp.ok && resp.type === "basic") {
            const clone = resp.clone();
            caches.open(STATIC_CACHE).then((c) => c.put(req, clone)).catch(() => null);
          }
          return resp;
        })
        .catch(() => cached);
      return cached || fetchPromise;
    })
  );
});
