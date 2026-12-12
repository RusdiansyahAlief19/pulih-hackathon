/* Kartu Rumah Saya. Titik rumah dan kartu terakhir disimpan di localStorage HP ini saja.
 * Garis merah: kartu tidak pernah menulis "aman" atau "boleh pulang". Kepulangan hanya dari pengumuman resmi. */
(() => {
  'use strict';
  const P = window.PULIH;
  const KUNCI = `pulih:rumah:${P.slug}`;
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const baca = () => { try { return JSON.parse(localStorage.getItem(KUNCI)) || {}; } catch (e) { return {}; } };
  const simpan = v => { try { localStorage.setItem(KUNCI, JSON.stringify(v)); } catch (e) { /* mode privat */ } };

  let simpanan = baca();
  const peta = L.map('peta-rumah', {zoomControl: true}).setView(simpanan.lat ? [simpanan.lat, simpanan.lon] : P.pusat, 13);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 18,
    attribution: '© kontributor <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(peta);
  if (P.krbWms) L.tileLayer.wms('/peta/krb', {layers: 'krb', format: 'image/png', transparent: true, version: '1.1.1',
    opacity: .5, attribution: 'KRB: MAGMA Indonesia, PVMBG'}).addTo(peta);
  if (P.gunung && P.gunung.lat != null) {
    L.marker([P.gunung.lat, P.gunung.lon], {interactive: false, icon: L.divIcon({className: 'ikon-puncak', iconSize: [22, 20], iconAnchor: [11, 18],
      html: '<svg viewBox="0 0 30 26"><path d="M1.5 24.5 L11 4 L19 4 L28.5 24.5 Z" fill="#c25a00" stroke="#fff" stroke-width="2"/></svg>'})})
      .bindTooltip(`Puncak G. ${esc(P.gunung.nama)}`, {permanent: true, direction: 'right', className: 'label-peta'}).addTo(peta);
  }
  let pin = null;
  function taruh(latlng) {
    if (pin) pin.setLatLng(latlng);
    else {
      pin = L.marker(latlng, {draggable: true, title: 'Rumah saya'}).addTo(peta);
      pin.on('dragend', () => siap());
    }
    siap();
  }
  function siap() {
    $('#tombol-kartu').disabled = !pin;
    $('#petunjuk-pin').textContent = pin ? 'Penanda rumah sudah dipasang. Tekan tombol di bawah.' : 'Ketuk peta di letak rumah Anda.';
  }
  peta.on('click', e => taruh(e.latlng));
  $('#dusun').addEventListener('change', e => {
    const o = e.target.selectedOptions[0];
    if (o && o.dataset.lat) { peta.setView([+o.dataset.lat, +o.dataset.lon], 15); if (!pin) taruh(L.latLng(+o.dataset.lat, +o.dataset.lon)); }
  });
  if (simpanan.dusun_id) $('#dusun').value = simpanan.dusun_id;
  if (simpanan.lat) taruh(L.latLng(simpanan.lat, simpanan.lon));

  function tampilkan(h, dariSimpanan) {
    const el = $('#kartu-rumah');
    const krb = h.asal === 'gagal'
      ? `<p class="besar-sedang">Zona belum bisa diambil</p><p class="kecil">Layanan peta MAGMA tidak terhubung. Coba lagi saat ada sinyal.</p>`
      : `<p class="besar krb-${h.krb}">${esc(h.krb_label)}</p>
         ${h.krb ? `<p>Kawasan Rawan Bencana gunung api${h.krb_gunung ? ' ' + esc(h.krb_gunung) : ''} menurut peta KRB PVMBG.</p>` :
           '<p>Titik ini tidak berada di Kawasan Rawan Bencana gunung api pada peta PVMBG.</p>'}
         ${h.krb_keterangan ? `<p class="kecil">Keterangan peta: ${esc(h.krb_keterangan)}</p>` : ''}
         ${h.asal === 'contoh' ? '<p class="peringatan">Mode contoh: ini contoh respons dokumentasi API, bukan zona titik rumah Anda.</p>' : ''}`;
    const g = h.gunung;
    const pulang = (h.kepulangan || []).length
      ? h.kepulangan.map(p => `<article class="pengumuman kategori-kepulangan">
          <p class="chip">${esc(p.label)}</p>${p.simulasi ? '<p class="lencana-simulasi">SIMULASI, bukan pengumuman sungguhan</p>' : ''}
          <p class="isi-pengumuman">${esc(p.isi)}</p>
          <p class="sumber">Sumber: ${esc(p.sumber)}. Ditulis ${esc(p.petugas)}, ${esc(p.waktu)}.${p.sampai ? ' Berlaku sampai ' + esc(p.sampai) + '.' : ''} ${esc(h.label_pengumuman)}.</p></article>`).join('')
      : `<p class="besar-sedang">${esc(h.belum_ada_kepulangan)}</p>`;
    el.innerHTML = `
      ${dariSimpanan ? `<p class="peringatan">Kartu tersimpan di HP ini, diterima ${esc(h.diterima)}. Bukan kondisi terkini.</p>` : ''}
      <section class="kartu"><h2>Zona rumah</h2>${krb}
        ${h.jarak_km != null && g ? `<p class="jarak"><b>${String(h.jarak_km).replace('.', ',')} km</b> dari puncak G. ${esc(g.nama)}</p>
          <p class="kecil">Jarak garis lurus, dihitung dari koordinat resmi gunung di MAGMA.</p>` : ''}
      </section>
      ${g ? `<section class="kartu pita-${g.level}"><h2>Status resmi G. ${esc(g.nama)}</h2>
        <p class="level level-${g.level}">${esc(g.label)}</p>
        <p class="kecil">Berlaku sejak ${esc(g.sejak || '-')}. Sinkron dari MAGMA ${esc(g.diambil)}.${g.data_lama ? ' <b class="peringatan-teks">Data lama.</b>' : ''}</p>
        ${h.rekomendasi ? `<details class="rekom" open><summary>Rekomendasi PVMBG (${esc(h.rekomendasi.jenis)}, terbit ${esc(h.rekomendasi.terbit)})</summary>
          <p class="teks-rekom">${esc(h.rekomendasi.teks)}</p></details>` : ''}
      </section>` : ''}
      <section class="kartu"><h2>Kepulangan${h.dusun ? ', ' + esc(h.dusun) : ''}</h2>${pulang}</section>
      <p class="sumber">Zona, status, dan rekomendasi: ${esc(h.sumber)}. Kartu diterima ${esc(h.diterima)}. ${esc(h.disclaimer)}
        Keputusan kembali ke rumah hanya dari pengumuman resmi posko atau pemerintah daerah.</p>`;
    el.hidden = false;
  }

  async function ambil() {
    if (!pin) return;
    const b = $('#tombol-kartu');
    b.disabled = true; b.textContent = 'Mengambil data…';
    const {lat, lng} = pin.getLatLng();
    const dusun_id = $('#dusun').value || null;
    try {
      const r = await fetch(`/d/${encodeURIComponent(P.slug)}/lokasi`, {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({lat, lon: lng, dusun_id})});
      if (!r.ok) throw new Error(r.status);
      const h = await r.json();
      simpanan = {lat, lon: lng, dusun_id, hasil: h};
      simpan(simpanan);
      tampilkan(h, false);
      $('#kartu-rumah').scrollIntoView({behavior: 'smooth', block: 'start'});
    } catch (e) {
      if (simpanan.hasil) tampilkan(simpanan.hasil, true);
      else { const el = $('#kartu-rumah'); el.hidden = false; el.innerHTML = '<p class="peringatan">Tidak ada koneksi. Kartu belum pernah dibuat di HP ini. Coba lagi saat ada sinyal, atau kirim SMS INFO ke nomor posko.</p>'; }
    } finally { b.disabled = false; b.textContent = 'Perbarui kartu rumah'; }
  }
  $('#tombol-kartu').addEventListener('click', ambil);
  if (simpanan.hasil) {
    tampilkan(simpanan.hasil, true);
    $('#tombol-kartu').textContent = 'Perbarui kartu rumah';
    if (navigator.onLine) ambil();
  }
})();
