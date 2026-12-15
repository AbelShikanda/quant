/* Quantment local PWA service worker.
 *
 * Security rules:
 *  - never cache /api/*, /health, /feedback or the dashboard HTML, because those
 *    responses contain live account/position state;
 *  - navigation requests are network-first and fall back to the static offline
 *    page, never to a cached snapshot of the dashboard;
 *  - only static shell assets are precached.
 */

'use strict';

const SHELL_CACHE = 'quantment-shell-v1';
const SHELL_ASSETS = [
  '/offline.html',
  '/manifest.webmanifest',
  '/assets/icon-192.png',
  '/assets/icon-512.png',
  '/assets/icon-512-maskable.png',
  '/assets/apple-touch-icon.png'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then(function (cache) { return cache.addAll(SHELL_ASSETS); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('message', function (event) {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (key) {
        if (key !== SHELL_CACHE) { return caches.delete(key); }
        return Promise.resolve(false);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

function isSensitivePath(url) {
  return url.pathname === '/'
    || url.pathname === '/index.html'
    || url.pathname === '/feedback'
    || url.pathname === '/health'
    || url.pathname.indexOf('/api/') === 0;
}

self.addEventListener('fetch', function (event) {
  const request = event.request;
  if (request.method !== 'GET') { return; }
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) { return; }

  // Sensitive/live responses are always network-only. No cache read or write.
  if (isSensitivePath(url)) {
    event.respondWith(fetch(request));
    return;
  }

  // Navigation (deep links) is network-first with a static offline fallback.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(function () {
        return caches.match('/offline.html');
      })
    );
    return;
  }

  // Static shell assets: cache-first, refresh in the background.
  if (SHELL_ASSETS.indexOf(url.pathname) !== -1
      || url.pathname.indexOf('/assets/') === 0
      || url.pathname === '/manifest.webmanifest') {
    event.respondWith(
      caches.match(request).then(function (cached) {
        const network = fetch(request).then(function (response) {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then(function (cache) { cache.put(request, copy); });
          }
          return response;
        }).catch(function () { return cached; });
        return cached || network;
      })
    );
    return;
  }

  event.respondWith(fetch(request));
});
