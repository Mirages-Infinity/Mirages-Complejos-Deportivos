// Service worker minimo: solo lo necesario para que el navegador ofrezca
// "Instalar app". No cachea paginas (son dinamicas / con sesion de usuario),
// solo el manifest y los iconos, que casi nunca cambian.
const CACHE_NAME = 'complejos-deportivos-v4'; // v4: nuevos iconos y nombre "Recintos Emp"; precache siempre desde la red
const PRECACHE_URLS = [
  '/static/manifest.json',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
];

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      // cache: 'reload' se salta la cache HTTP del navegador. Con cache.addAll()
      // se podian guardar copias viejas del manifest o de los iconos y quedaban
      // fijas hasta el siguiente cambio de version.
      Promise.all(PRECACHE_URLS.map((url) =>
        fetch(new Request(url, { cache: 'reload' })).then((res) => {
          if (!res.ok) throw new Error('No se pudo precargar ' + url + ' (' + res.status + ')');
          return cache.put(url, res);
        })
      ))
    )
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  // Paginas: siempre a la red (nunca servir una version vieja o de otra sesion).
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() => new Response(
        '<!doctype html><meta charset="utf-8"><body style="font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;color:#6b7280;text-align:center;padding:24px;">Sin conexion. Intenta de nuevo cuando vuelvas a tener internet.</body>',
        { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
      ))
    );
    return;
  }

  // Iconos/manifest: cache-first.
  if (PRECACHE_URLS.some((u) => request.url.endsWith(u))) {
    event.respondWith(
      caches.match(request).then((cached) => cached || fetch(request))
    );
  }
});
