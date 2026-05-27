/**
 * Service Worker — cache offline-first pour ProjetEduc (Sprint 6 v0.7.10).
 * Stratégie : network-first pour /api/* (toujours frais), cache-first pour le reste.
 */
const CACHE_VERSION = 'projeteduc-v0.8.27';

// v0.8.10 — Écoute SKIP_WAITING depuis le client (self-heal version change)
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});
const STATIC_ASSETS = [
  '/src/index.html',
  '/src/manifest.json',
  '/src/favicon.ico',
  '/src/assets/icon-192.png',
  '/src/assets/icon-512.png',
  '/src/lib/status_bus.js',
  '/src/lib/anim_layer.js',
  '/src/lib/avatar_container.js',
  '/src/lib/scene_manager.js',
  '/src/lib/chalkboard.js',
  '/src/lib/profile_manager.js',
  '/src/lib/settings_drawer.js',
  '/src/lib/transcript_caption.js',
  '/src/lib/i18n.js',
  '/src/lib/permissions.js',
  '/src/lib/parent_lock.js',
  '/src/lib/cloud_keys.js',
  '/src/lib/cloud_pastille.js',
  '/src/lib/screen_time.js',
  '/src/lib/diagnostic.js',
  '/src/lib/avatar_carousel.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then((cache) => {
      // Best-effort : ignore les 404 lors du pré-cache
      return Promise.all(
        STATIC_ASSETS.map((url) =>
          cache.add(url).catch(() => console.warn('[sw] skip cache:', url))
        )
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter(k => k !== CACHE_VERSION).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  // v0.8.27 — BUG FIX critique : POST /api/chat passait par le SW → si fetch()
  // échouait, le catch retournait caches.match() qui vaut UNDEFINED pour POST
  // (non-cacheable). respondWith(undefined) = "Failed to fetch" côté client →
  // bascule cloud → local SYSTÉMATIQUE même avec une clé Anthropic valide.
  // Diagnostic logs author 20/05 17:10-17:19 (cloud crash à chaque tour).
  // Fix : laisser passer les non-GET (POST, PUT, DELETE) directement au browser.
  if (event.request.method !== 'GET') {
    return; // ne pas intercepter, browser gère normalement
  }
  // API GET : network-first, fallback cache si offline
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() => caches.match(event.request))
    );
    return;
  }
  // Static : cache-first
  event.respondWith(
    caches.match(event.request).then((cached) => {
      if (cached) return cached;
      return fetch(event.request).then((resp) => {
        // Cache opportuniste si même origine et 200
        if (resp.ok && url.origin === self.location.origin) {
          const respClone = resp.clone();
          caches.open(CACHE_VERSION).then((cache) => cache.put(event.request, respClone));
        }
        return resp;
      });
    })
  );
});
