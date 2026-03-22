// Self-destructing service worker — clears all caches and unregisters itself.
// This replaces the old caching SW. Assets are now versioned via query params.

self.addEventListener('install', () => {
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
            .then(() => self.registration.unregister())
            .then(() => self.clients.matchAll())
            .then((clients) => {
                clients.forEach((client) => client.navigate(client.url));
            })
    );
});
