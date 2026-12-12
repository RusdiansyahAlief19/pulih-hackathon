/* PULIH service worker. Halaman publik: jaringan dulu, cadangan dari simpanan (offline).
 * Berkas statis: simpanan dulu. Halaman admin dan API tidak pernah disimpan. */
const VERSI = 'pulih-v1';
const STATIS = ['/static/sigap.css', '/static/pulih.js', '/static/ikon.svg', '/static/kartu-rumah.js',
  '/static/vendor/leaflet/leaflet.js', '/static/vendor/leaflet/leaflet.css',
  '/static/vendor/archivo/archivo-latin-wdth-normal.woff2'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSI).then(c => c.addAll(STATIS).catch(() => {})).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSI).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/admin') || url.pathname === '/sehat' || url.pathname.startsWith('/sms')) return;
  if (url.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(r => r || fetch(e.request).then(res => {
      const salin = res.clone();
      caches.open(VERSI).then(c => c.put(e.request, salin));
      return res;
    })));
    return;
  }
  if (url.pathname.startsWith('/d/') || url.pathname.startsWith('/g/')) {
    e.respondWith(fetch(e.request).then(res => {
      if (res.ok) { const salin = res.clone(); caches.open(VERSI).then(c => c.put(e.request, salin)); }
      return res;
    }).catch(() => caches.match(e.request).then(r => r || new Response(
      '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">' +
      '<p style="font:17px system-ui;padding:16px">Halaman ini belum pernah dibuka di HP ini, jadi belum tersimpan. ' +
      'Coba lagi saat ada sinyal, atau kirim SMS <b>INFO</b> ke nomor posko.</p>',
      {headers: {'Content-Type': 'text/html; charset=utf-8'}}))));
  }
});
