// Service Worker — caches app shell for offline loading

const CACHE_NAME = 'gist-v1';
const SHELL_FILES = [
    '/',
    '/index.html',
    '/app.js',
    '/style.css',
    '/manifest.json',
];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES))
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
    const url = new URL(event.request.url);

    if (url.pathname.startsWith('/api/') || url.pathname === '/health') {
        return;
    }

    event.respondWith(
        caches.match(event.request).then((cached) => {
            if (event.request.mode === 'navigate') {
                return fetch(event.request).catch(() => cached);
            }
            return cached || fetch(event.request);
        })
    );
});
