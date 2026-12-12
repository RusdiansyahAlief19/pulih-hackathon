/* PULIH: mode offline. Halaman yang pernah dibuka disimpan service worker; saat koneksi putus,
 * halaman tetap tampil dengan banner "data terakhir diterima" berwarna peringatan (aturan 8.4). */
(() => {
  'use strict';
  if ('serviceWorker' in navigator && !location.pathname.startsWith('/admin')) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
  const banner = document.getElementById('banner-offline');
  if (!banner) return;
  async function cek() {
    let daring = navigator.onLine;
    if (daring) {
      try {
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 4000);
        const r = await fetch('/sehat', {cache: 'no-store', signal: ctrl.signal});
        clearTimeout(t);
        daring = r.ok;
      } catch (e) { daring = false; }
    }
    banner.hidden = daring;
    document.body.classList.toggle('luring', !daring);
  }
  addEventListener('online', cek);
  addEventListener('offline', cek);
  cek();
})();
