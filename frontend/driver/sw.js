/**
 * Driver PWA Service Worker — Static Asset Cache Only
 * Security & Data Honesty:
 * - Caches ONLY versioned static UI shell assets under /driver/ and /shared/.
 * - NEVER caches /api/*, /ws, auth responses, GPS telemetry, or mission data.
 */

const CACHE_NAME = 'gc-driver-static-v1';
const STATIC_SHELL_URLS = [
  '/driver',
  '/driver/',
  '/driver/index.html',
  '/driver/driver.css',
  '/driver/driver.js',
  '/shared/styles/tokens.css',
  '/shared/styles/common.css',
  '/shared/assets/green_corridor_logo.jpg'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_SHELL_URLS)).catch(() => undefined)
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never cache API calls, WebSocket upgrades, or private endpoints
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/ws')) {
    return;
  }

  // Only cache static /driver/ and /shared/ assets
  if (!url.pathname.startsWith('/driver') && !url.pathname.startsWith('/shared/')) {
    return;
  }

  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.status === 200 && resp.type === 'basic') {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, clone)).catch(() => undefined);
        }
        return resp;
      })
      .catch(() => caches.match(req))
  );
});
