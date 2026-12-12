/* PULIH · Pusat Kendali (peta sebagai halaman)
 * - /api/nasional tiap 60 dtk: semua gunung api Indonesia, letusan dan kajian gempa terbaru (MAGMA)
 * - /api/dasbor tiap 3 dtk: aktivasi, absen, tugas, linimasa desa
 * Semua teks dari server masuk lewat esc()/textContent. */
(() => {
  'use strict';
  const PK = window.PK;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const csrf = $('meta[name="csrf"]').content;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const W = {l: {1: css('--l1'), 2: css('--l2'), 3: css('--l3'), 4: css('--l4')}, air: css('--air'), abu: '#6f7b88'};
  W.kondisi = {aman: W.l[1], rusak_ringan: W.l[2], rusak_berat: W.l[4], tidak_bisa_diakses: '#a48bf5', belum_dicek: W.abu};
  W.krb = {3: W.l[4], 2: W.l[3], 1: W.l[2], 0: W.abu};
  const NAMA_LEVEL = {1: 'Normal', 2: 'Waspada', 3: 'Siaga', 4: 'Awas'};
  const INDONESIA = L.latLngBounds([-11.2, 94.5], [6.4, 141.5]);
  const REDUKSI = matchMedia('(prefers-reduced-motion: reduce)').matches;

  let data = null, nasional = null, pandang = null, modeDusun = 'absen', dusunTerpilih = null;
  let idKejadian = 0, pertama = true, idAktivasiTerakhir = null;
  const filterLevel = new Set([1, 2, 3, 4]);

  /* ===================== peta ===================== */
  const peta = L.map('peta', {zoomControl: false, minZoom: 3, maxZoom: 18, zoomSnap: .25, zoomDelta: .5, worldCopyJump: true});
  L.control.zoom({position: 'topright'}).addTo(peta);
  const dasar = {
    satelit: L.layerGroup([
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        {maxZoom: 18, attribution: 'Citra © Esri, Maxar, Earthstar Geographics'}),
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
        {maxZoom: 18, opacity: .85}),
    ]),
    jalan: L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      {maxZoom: 18, attribution: '© kontributor <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}),
  };
  let dasarAktif = 'satelit';
  dasar.satelit.addTo(peta);
  peta.fitBounds(INDONESIA, {paddingTopLeft: [360, 10], paddingBottomRight: [420, 10]});

  const g = {gunung: L.layerGroup().addTo(peta), gempa: L.layerGroup().addTo(peta), desa: L.layerGroup(), cincin: L.layerGroup(),
             pinDesa: L.layerGroup().addTo(peta), denyut: L.layerGroup()};
  const tampil = {gunung: true, letusan: true, gempa: true, desa: true, cincin: true, krb: true};
  // Lapisan KRB resmi lewat proksi server (aktif hanya di mode live dengan KRB_WMS_LAYER terisi).
  if (PK.krbWms) g.krb = L.tileLayer.wms('/peta/krb', {layers: 'krb', format: 'image/png', transparent: true, version: '1.1.1', opacity: .55,
    attribution: 'KRB: MAGMA Indonesia, PVMBG'});
  const padding = () => innerWidth > 1100 ? {paddingTopLeft: [370, 30], paddingBottomRight: [430, 30]} : {padding: [20, 20]};

  $$('[data-dasar]').forEach(b => b.addEventListener('click', () => {
    $$('[data-dasar]').forEach(x => x.classList.toggle('aktif', x === b));
    const pilih = b.dataset.dasar;
    peta.removeLayer(dasar.satelit); peta.removeLayer(dasar.jalan);
    (pilih === 'satelit' ? dasar.satelit : dasar.jalan).addTo(peta);
    $('#peta').classList.toggle('gelap', pilih === 'gelap');
    dasarAktif = pilih;
  }));
  $$('[data-lapis]').forEach(c => c.addEventListener('change', () => {
    tampil[c.dataset.lapis] = c.checked;
    $('#peta').classList.toggle('tanpa-letusan', !tampil.letusan);
    aturLapisan();
  }));

  function aturLapisan() {
    const dekat = peta.getZoom() >= 9;
    const set = (lapis, on) => on ? lapis.addTo(peta) : peta.removeLayer(lapis);
    set(g.gunung, tampil.gunung);
    set(g.gempa, tampil.gempa);
    set(g.desa, tampil.desa && dekat);
    set(g.denyut, tampil.desa && dekat);
    set(g.cincin, tampil.cincin && dekat);
    if (g.krb) set(g.krb, tampil.krb);
    set(g.pinDesa, tampil.desa && !dekat);
    $$('.pk-gunung .letus').forEach(e => e.hidden = !tampil.letusan);
  }
  peta.on('zoomend', () => { $('#peta').classList.toggle('jauh', peta.getZoom() < 6); aturLapisan(); });
  $('#peta').classList.toggle('jauh', peta.getZoom() < 6);

  /* ---------- ikon ---------- */
  function ikonGunung(gn, baruMeletus) {
    const s = {1: 16, 2: 20, 3: 26, 4: 30}[gn.level] || 16;
    const kelas = `pk-gunung lv${gn.level}${gn.desa_ini ? ' desa-ini' : ''}${filterLevel.has(gn.level) ? '' : ' redup'}`;
    const html = `<svg viewBox="0 0 30 26" width="${s}" height="${s * 26 / 30}">
        <path class="dasar" d="M1.5 24.5 L11 4 L19 4 L28.5 24.5 Z" fill="${W.l[gn.level]}" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/>
        <path d="M11 4 L13 8 L15 5.5 L17 8 L19 4" fill="none" stroke="rgba(0,0,0,.35)" stroke-width="1.2"/></svg>
      ${gn.level >= 3 && !REDUKSI ? '<span class="asap"></span><span class="asap b"></span>' : ''}
      ${baruMeletus ? `<span class="letus" ${tampil.letusan ? '' : 'hidden'} title="Letusan terbaru"></span>` : ''}`;
    return L.divIcon({className: kelas, html, iconSize: [s, s * 26 / 30], iconAnchor: [s / 2, s * 26 / 30]});
  }

  /* ===================== data nasional ===================== */
  async function muatNasional() {
    try {
      const r = await fetch(PK.apiNasional, {credentials: 'same-origin', cache: 'no-store'});
      if (!r.ok) throw new Error(r.status);
      nasional = await r.json();
      renderNasional();
    } catch (e) {
      $('#nasional-sumber').textContent = 'Daftar gunung api belum bisa diambil dari MAGMA. Mencoba lagi dalam 1 menit.';
    }
  }

  function renderNasional() {
    const n = nasional;
    if (!n || !n.gunung) return;
    g.gunung.clearLayers();
    const sekarang = Date.now();
    n.gunung.forEach(gn => {
      const baru = gn.letusan && gn.letusan.iso && (sekarang - Date.parse(gn.letusan.iso)) < 14 * 864e5;
      const m = L.marker([gn.lat, gn.lon], {icon: ikonGunung(gn, baru), zIndexOffset: gn.level * 100 + (gn.desa_ini ? 1000 : 0), riseOnHover: true});
      const pop = `<h4>Gunung ${esc(gn.nama)}</h4>
        <div class="lv-${gn.level}" style="font-weight:800;font-stretch:115%;font-size:1.1rem">${esc(gn.label)}</div>
        <div>Berlaku sejak ${esc(gn.sejak || '-')}</div>
        ${gn.wilayah ? `<div style="color:#98a3af">${esc(gn.wilayah)}</div>` : ''}
        ${gn.vona ? '<div style="color:#98a3af">Ada VONA untuk penerbangan</div>' : ''}
        ${gn.letusan ? `<div style="margin-top:8px">Letusan terbaru ${esc(gn.letusan.waktu)}${gn.letusan.url ? `<br><a href="${esc(gn.letusan.url)}" target="_blank" rel="noopener">Buka laporan letusan di MAGMA</a>` : ''}</div>` : ''}
        <div style="margin-top:8px;color:#6f7b88;font-size:.76rem">Sumber: MAGMA Indonesia, PVMBG</div>`;
      m.bindPopup(pop, {maxWidth: 280});
      const permanen = gn.desa_ini || gn.level >= 3;
      m.bindTooltip(esc(gn.nama), {permanent: permanen, direction: 'right', offset: [8, -6], className: permanen ? 'pk-label pk-label-gn' : 'pk-label'});
      m.addTo(g.gunung);
    });

    g.gempa.clearLayers();
    if (n.gempa) {
      const e = n.gempa;
      L.marker([e.lat, e.lon], {icon: L.divIcon({className: 'pk-gempa', iconSize: [30, 30], iconAnchor: [15, 15], html: '<i></i><i></i><i></i><b></b>'})})
        .bindTooltip(`M${esc(e.magnitudo)}`, {permanent: true, direction: 'right', offset: [12, 0], className: 'pk-label'})
        .bindPopup(`<h4>Kajian gempa bumi terbaru</h4><div style="font-weight:700">M${esc(e.magnitudo)}, kedalaman ${esc(e.kedalaman)} km</div>
          <div>${esc(e.lokasi)}</div><div>${esc(e.waktu)}</div>
          <div>${e.tsunami ? 'Dinyatakan berpotensi tsunami' : 'Tidak berpotensi tsunami'} menurut kajian PVMBG</div>
          ${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener">Buka kajian di MAGMA</a>` : ''}
          <div style="margin-top:8px;color:#6f7b88;font-size:.76rem">Kajian geologi setelah kejadian, bukan peringatan dini. Sumber: MAGMA Indonesia, PVMBG</div>`, {maxWidth: 280})
        .addTo(g.gempa);
    }

    g.pinDesa.clearLayers();
    if (n.desa.pusat) {
      L.marker(n.desa.pusat, {icon: L.divIcon({className: '', iconSize: [18, 18], iconAnchor: [9, 18], html: '<div class="pk-pin"></div>'}), zIndexOffset: 2000})
        .bindTooltip(esc(n.desa.nama), {permanent: true, direction: 'bottom', offset: [0, 2], className: 'pk-label'})
        .on('click', () => setPandang('desa')).addTo(g.pinDesa);
    }

    // batang level nasional
    const total = Object.values(n.hitung).reduce((a, b) => a + b, 0) || 1;
    $('#batang-level').innerHTML = [1, 2, 3, 4].map(l => {
      const jml = n.hitung[l] || 0;
      return `<button type="button" data-level="${l}" aria-pressed="${filterLevel.has(l)}" class="${jml ? '' : 'kosong'}"
        style="flex:${Math.max(jml / total, .07)};background:${W.l[l]}" title="${NAMA_LEVEL[l]}: ${jml} gunung. Klik untuk menyaring.">${jml}</button>`;
    }).join('');
    let leg = $('#legenda-level');
    if (!leg) { leg = document.createElement('div'); leg.id = 'legenda-level'; leg.className = 'pk-legenda-level'; $('#batang-level').after(leg); }
    leg.innerHTML = [1, 2, 3, 4].map(l => `<span style="--c:${W.l[l]}">${NAMA_LEVEL[l]} ${n.hitung[l] || 0}</span>`).join('');
    $('#nasional-sumber').textContent = `${total} gunung api dari MAGMA Indonesia, PVMBG, diambil ${n.diambil_lokal}${n.stale ? ' (data lama)' : ''}.`;
    aturLapisan();
  }

  $('#batang-level').addEventListener('click', e => {
    const b = e.target.closest('[data-level]');
    if (!b) return;
    const l = +b.dataset.level;
    if (filterLevel.size === 4) { filterLevel.clear(); filterLevel.add(l); }
    else if (filterLevel.has(l)) { filterLevel.delete(l); if (!filterLevel.size) [1, 2, 3, 4].forEach(x => filterLevel.add(x)); }
    else filterLevel.add(l);
    renderNasional();
  });

  /* ===================== pandangan kamera ===================== */
  function batasDesa() {
    const titik = (data ? data.dusun : []).filter(d => d.lat != null).map(d => [d.lat, d.lon]);
    if (data && data.gunung && data.gunung.lat != null) titik.push([data.gunung.lat, data.gunung.lon]);
    return titik.length ? L.latLngBounds(titik) : null;
  }
  function setPandang(p, langsung) {
    pandang = p;
    $$('[data-pandang]').forEach(b => b.classList.toggle('aktif', b.dataset.pandang === p));
    const opsi = {...padding(), duration: langsung || REDUKSI ? 0 : 2.2};
    if (p === 'desa') {
      const b = batasDesa();
      if (b) peta.flyToBounds(b.pad(.15), {...opsi, maxZoom: 13});
    } else { peta.flyToBounds(INDONESIA, opsi); dusunTerpilih = null; $('#detail').hidden = true; }
  }
  $$('[data-pandang]').forEach(b => b.addEventListener('click', () => setPandang(b.dataset.pandang)));

  /* ===================== dusun di peta ===================== */
  const penanda = {};
  let cincinDibuat = false;
  function warnaAbsen(a) {
    if (!a.total) return W.abu;
    if (a.jemput) return W.l[4];
    const r = a.aman / a.total;
    return r >= .85 ? W.l[1] : r >= .4 ? '#a3c94a' : r > 0 ? W.l[2] : W.l[3];
  }
  const warnaDusun = du => modeDusun === 'kondisi' ? (W.kondisi[du.kondisi] || W.abu) : modeDusun === 'zona' ? (W.krb[du.krb ?? 0] || W.abu) : warnaAbsen(du.absen);
  const labelDusun = du => modeDusun === 'kondisi' ? `${du.nama}: ${du.kondisi_label}` : modeDusun === 'zona' ? `${du.nama}: ${du.krb_label}`
    : du.absen.total ? `${du.nama}: ${du.absen.aman}/${du.absen.total} aman` : `${du.nama}: ${du.warga} warga`;

  function renderPetaDesa(d) {
    const gn = d.gunung || {};
    if (!cincinDibuat && gn.lat != null) {
      [5, 10, 15].forEach(km => {
        L.circle([gn.lat, gn.lon], {radius: km * 1000, color: '#e8ecef', weight: 1.2, opacity: .7, dashArray: '5 7', fill: false, interactive: false}).addTo(g.cincin);
        L.marker([gn.lat + km / 110.6, gn.lon], {interactive: false, icon: L.divIcon({className: 'pk-cincin-label', iconSize: [120, 16], iconAnchor: [60, 8], html: `${km} km dari kawah`})}).addTo(g.cincin);
      });
      cincinDibuat = true;
    }
    g.denyut.clearLayers();
    d.dusun.forEach(du => {
      if (du.lat == null) return;
      const r = 9 + Math.min(14, Math.sqrt(du.warga || 1) * 1.8);
      let m = penanda[du.id];
      if (!m) {
        m = L.circleMarker([du.lat, du.lon], {radius: r, weight: 2.5, color: '#fff', fillOpacity: .95})
          .bindTooltip('', {permanent: true, direction: 'right', offset: [r, 0], className: 'pk-label'})
          .on('click', () => pilihDusun(du.id)).addTo(g.desa);
        penanda[du.id] = m;
      }
      const pilih = dusunTerpilih === du.id;
      m.setStyle({fillColor: warnaDusun(du), radius: r, color: pilih ? W.air : '#fff', weight: pilih ? 4 : 2.5});
      m.setTooltipContent(esc(labelDusun(du)));
      if (modeDusun === 'absen' && du.absen.jemput && !REDUKSI)
        L.marker([du.lat, du.lon], {interactive: false, icon: L.divIcon({className: '', iconSize: [24, 24], iconAnchor: [12, 12], html: '<div class="pk-denyut"></div>'})}).addTo(g.denyut);
    });
    aturLapisan();
  }

  function pilihDusun(id) {
    dusunTerpilih = id;
    const du = data.dusun.find(x => x.id === id);
    if (du && du.lat != null && peta.getZoom() < 11) peta.flyTo([du.lat, du.lon], 12, {duration: REDUKSI ? 0 : 1.2});
    renderPetaDesa(data); renderDetail(); renderDaftarDusun(data);
  }

  function renderDetail() {
    const el = $('#detail');
    const du = data && data.dusun.find(x => x.id === dusunTerpilih);
    if (!du) { el.hidden = true; return; }
    const rt = du.rt.map(r => {
      const t = r.total || 1;
      return `<div class="pk-rt"><b>${esc(r.kode)}</b>
        <div class="pk-progres"><i style="width:${100 * r.aman / t}%;background:${W.l[1]}"></i><i style="width:${100 * r.jemput / t}%;background:${W.l[4]}"></i><i style="width:${100 * r.belum / t}%;background:${W.l[2]}"></i></div>
        <span>${r.total ? `${r.aman}/${r.total}` : `${r.warga} warga`}</span></div>${r.rentan_kk ? `<div class="pk-kecil" style="margin:-4px 0 4px 54px">${r.rentan_kk} KK perlu pendampingan</div>` : ''}`;
    }).join('');
    el.innerHTML = `<button class="tutup" aria-label="Tutup detail">×</button>
      <h4>${esc(du.nama)}</h4><p class="pk-kecil">${esc(du.krb_label)}, ${du.warga} warga terdaftar</p>
      ${du.tindakan ? `<div class="blok"><div class="judul">Tindakan resmi untuk zona ini</div><div class="${du.dilarang ? 'larangan' : ''}">${esc(du.tindakan)}</div><div class="pk-sumber">Lampiran I Permen ESDM 15/2011</div></div>` : ''}
      <div class="blok"><div class="judul">Kondisi lapangan</div><b style="color:${W.kondisi[du.kondisi]}">${esc(du.kondisi_label)}</b>
        <div class="pk-kecil">${du.laporan ? `${esc(du.laporan.sumber)}, ${esc(du.laporan.waktu)}${du.laporan.catatan ? `. ${esc(du.laporan.catatan)}` : ''}` : 'Belum ada laporan'}</div></div>
      <div class="blok"><div class="judul">Absen per RT</div>${rt || '<p class="pk-kecil">Belum ada RT.</p>'}</div>
      ${du.titik_kumpul ? `<div class="blok"><div class="judul">Titik kumpul</div>${esc(du.titik_kumpul)}</div>` : ''}`;
    el.hidden = false;
    $('.tutup', el).onclick = () => { dusunTerpilih = null; el.hidden = true; renderPetaDesa(data); renderDaftarDusun(data); };
  }

  /* ===================== panel kiri ===================== */
  function renderStatus(d) {
    const gn = d.gunung || {};
    const st = $('#status');
    if (gn.galat) {
      $('#status-nama').textContent = 'Status belum bisa diambil dari MAGMA';
      $('#status-level').textContent = '–';
      $('#status-sejak').textContent = gn.galat;
      return;
    }
    $('#status-nama').textContent = `Status resmi Gunung ${gn.nama}`;
    const lv = $('#status-level');
    lv.textContent = gn.label; lv.className = `pk-level lv-${gn.level}`;
    $('#status-sejak').innerHTML = `Berlaku sejak ${esc(gn.berlaku || '-')}. Diambil <span id="umur">${esc(gn.diambil_lokal)}</span>.`
      + (gn.stale ? '<br><span class="pk-lama">Data lama: belum diperbarui dari MAGMA</span>' : '');
    st.classList.toggle('lama', !!gn.stale);
    if (d.rekomendasi) {
      $('#rekom').hidden = false;
      $('#rekom summary').textContent = `Rekomendasi PVMBG terbaru (${d.rekomendasi.jenis}, ${d.rekomendasi.terbit})`;
      $('#rekom-teks').textContent = d.rekomendasi.teks;
    }
  }

  function renderSituasi(d) {
    const a = d.aktivasi, k = d.kpi, isi = $('#situasi-isi');
    if (!a) {
      $('#situasi-judul').textContent = 'Situasi desa';
      isi.innerHTML = `<p>Tidak ada aktivasi berjalan.</p>
        <p class="pk-kecil">${k.warga} warga terdaftar akan menerima SMS per zona saat level gunung berubah di MAGMA.</p>
        <div class="pk-baris"><button class="pk-tombol" data-ke-tab="aksi">Latihan dengan simulasi</button><button class="pk-tombol pk-tombol-hantu" data-pandang-ke="desa">Lihat desa</button></div>`;
      return;
    }
    const persen = k.total ? Math.round(100 * k.aman / k.total) : 0;
    $('#situasi-judul').textContent = a.simulasi ? 'Simulasi berjalan' : 'Aktivasi berjalan';
    const sebelum = parseInt(isi.dataset.jemput || '0', 10);
    isi.innerHTML = `<p class="pk-aktivasi lv-${a.level}">${esc(a.label)}</p>
      <p class="pk-kecil">Dimulai ${esc(a.mulai)} oleh ${esc(a.oleh)}${a.batas_absen ? `. Warga yang belum membalas didatangi petugas mulai ${esc(a.batas_absen)}.` : '.'}</p>
      ${a.minta_absen ? `<div class="pk-angka3">
        <div class="aman"><b>${k.aman}</b><span>sudah mengungsi</span></div>
        <div class="jemput${k.jemput > sebelum && !pertama ? ' menyala' : ''}"><b>${k.jemput}</b><span>minta jemput</span></div>
        <div class="belum"><b>${k.belum}</b><span>belum membalas</span></div></div>
      <div class="pk-progres" title="${persen}% aman"><i style="width:${100 * k.aman / (k.total || 1)}%;background:${W.l[1]}"></i><i style="width:${100 * k.jemput / (k.total || 1)}%;background:${W.l[4]}"></i><i style="width:${100 * k.belum / (k.total || 1)}%;background:${W.l[2]}"></i></div>
      <p class="pk-kecil">${persen}% dari ${k.total} warga sudah mengungsi. Tugas petugas selesai ${k.tugas_selesai} dari ${k.tugas}${k.tugas_bantuan ? `, <b style="color:#ffb0b2">${k.tugas_bantuan} butuh bantuan</b>` : ''}.</p>`
      : '<p class="pk-kecil">Level turun: warga menerima informasi tanpa diminta absen.</p>'}
      <div class="pk-baris"><button class="pk-tombol" data-pandang-ke="desa">Fokus ke desa</button><button class="pk-tombol pk-tombol-hantu" data-ke-tab="tugas">Lihat tugas</button></div>`;
    isi.dataset.jemput = k.jemput;
  }
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-ke-tab]'); if (t) bukaTab(t.dataset.keTab);
    const p = e.target.closest('[data-pandang-ke]'); if (p) setPandang(p.dataset.pandangKe);
  });

  function renderPita(d) {
    const p = [];
    if (d.mode === 'contoh') p.push('<span class="pk-lencana contoh" title="Data MAGMA dari contoh dokumentasi API, bukan kondisi terkini">Mode contoh</span>');
    if (d.desa.fiktif) p.push('<span class="pk-lencana fiktif">Desa fiktif</span>');
    if (d.aktivasi && d.aktivasi.simulasi) p.push('<span class="pk-lencana simulasi">Simulasi, bukan data resmi</span>');
    if (d.aktivasi && d.aktivasi.autopilot) p.push('<span class="pk-lencana demo">Demo otomatis</span>');
    $('#pita').innerHTML = p.join('');
  }

  /* ===================== laci ===================== */
  function bukaTab(nama) {
    $$('.pk-tab [data-tab]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === nama)));
    $$('[data-panel]').forEach(p => p.hidden = p.dataset.panel !== nama);
    if (nama === 'grafik') { siapkanGrafik(); renderGrafik(data); Object.values(grafik).forEach(c => c && c.resize()); }
  }
  $$('.pk-tab [data-tab]').forEach(b => b.addEventListener('click', () => bukaTab(b.dataset.tab)));

  function renderLinimasa(d) {
    const ol = $('#linimasa');
    const baru = (d.kejadian || []).filter(k => k.id > idKejadian);
    if (pertama) ol.innerHTML = '';
    if (!baru.length) {
      if (!ol.children.length) ol.innerHTML = '<li><time></time><span>Belum ada kejadian. Setiap SMS masuk, eskalasi, dan laporan akan muncul di sini.</span></li>';
      return;
    }
    if (ol.children.length === 1 && !ol.querySelector('time').textContent) ol.innerHTML = '';
    [...baru].reverse().forEach(k => {
      const li = document.createElement('li');
      li.className = k.tingkat + (pertama ? '' : ' baru');
      li.innerHTML = `<time>${esc(k.jam)}</time><span>${esc(k.teks)}</span>`;
      ol.prepend(li);
    });
    while (ol.children.length > 120) ol.lastElementChild.remove();
    if (!pertama && baru.some(k => k.tingkat === 'bahaya')) bunyi();
    idKejadian = Math.max(idKejadian, ...baru.map(k => k.id));
  }

  const KELOMPOK = [['bantuan', 'Butuh bantuan', ['butuh_bantuan']], ['perhatian', 'Dialihkan atau terlambat', ['lewat_batas', 'tidak_bisa']],
                    ['berjalan', 'Berjalan', ['terkirim']], ['selesai', 'Selesai', ['selesai']]];
  function renderTugas(d) {
    const t = d.tugas || [];
    $('#hitung-tugas').textContent = d.kpi.tugas_bantuan || '';
    if (!t.length) { $('#tugas').innerHTML = '<p class="pk-kecil">Belum ada tugas. Tugas dibuat otomatis untuk Kadus dan Ketua RT saat aktivasi Siaga atau Awas.</p>'; return; }
    $('#tugas').innerHTML = KELOMPOK.map(([kelas, judul, status]) => {
      const isi = t.filter(x => status.includes(x.status));
      if (!isi.length) return '';
      return `<div class="pk-kelompok ${kelas}"><p><span>${judul}</span><span>${isi.length}</span></p>${isi.map(x => `
        <article class="pk-kartu-tugas ${esc(x.status)}">
          <header><span>T${x.id}, ${esc(x.jabatan)}</span><small>${x.jenis === 'jemput' ? 'jemput warga' : 'siaga'}</small></header>
          ${x.catatan ? `<p class="kendala">Kendala: ${esc(x.catatan)}</p>` : ''}
          <p>${esc(x.isi)}</p>
          <footer><span class="${x.terlambat && x.status !== 'selesai' ? 'telat' : ''}">${x.status === 'selesai' ? esc(x.ditandai_oleh || 'Selesai') : `Batas ${esc(x.batas)}${x.dieskalasi ? ', sudah dialihkan' : ''}`}</span>
          ${x.status !== 'selesai' ? `<button class="pk-tombol pk-tombol-kecil" data-tandai="${x.id}" title="Untuk laporan lewat HT atau telepon">Tandai selesai</button>` : ''}</footer>
        </article>`).join('')}</div>`;
    }).join('');
  }
  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-tandai]');
    if (!b) return;
    b.disabled = true; b.textContent = 'Menyimpan…';
    await fetch(`/admin/desa/${PK.slug}/tugas/${b.dataset.tandai}/tandai`, {method: 'POST', body: new URLSearchParams({csrf}), credentials: 'same-origin'});
    muat();
  });

  function renderDaftarDusun(d) {
    $('#daftar-dusun').innerHTML = d.dusun.map(du => {
      const a = du.absen, t = a.total || 1;
      return `<button class="pk-dusun${dusunTerpilih === du.id ? ' pilih' : ''}" data-dusun="${du.id}">
        <b>${esc(du.nama)}</b><small style="color:${W.krb[du.krb ?? 0]}">${esc(du.krb_label)}</small>
        <small>${a.total ? `${a.aman}/${a.total} aman${a.jemput ? `, ${a.jemput} minta jemput` : ''}` : `${du.warga} warga terdaftar`}</small>
        <small style="color:${W.kondisi[du.kondisi]}">${esc(du.kondisi_label)}</small>
        <div class="pk-progres">${a.total ? `<i style="width:${100 * a.aman / t}%;background:${W.l[1]}"></i><i style="width:${100 * a.jemput / t}%;background:${W.l[4]}"></i><i style="width:${100 * a.belum / t}%;background:${W.l[2]}"></i>` : ''}</div>
      </button>`;
    }).join('');
  }
  $('#daftar-dusun').addEventListener('click', e => { const b = e.target.closest('[data-dusun]'); if (b) { if (pandang !== 'desa') setPandang('desa'); pilihDusun(+b.dataset.dusun); } });
  $$('[data-mode]').forEach(b => b.addEventListener('click', () => {
    $$('[data-mode]').forEach(x => x.classList.toggle('aktif', x === b));
    modeDusun = b.dataset.mode;
    if (data) renderPetaDesa(data);
  }));

  /* ---------- grafik (dibuat saat tab Grafik dibuka) ---------- */
  const grafik = {};
  function siapkanGrafik() {
    if (grafik.donat) return;
    Chart.defaults.color = '#98a3af';
    Chart.defaults.borderColor = 'rgba(255,255,255,.07)';
    Chart.defaults.font.family = 'Archivo, system-ui, sans-serif';
    const leg = {labels: {boxWidth: 10, usePointStyle: true}};
    grafik.donat = new Chart($('#grafik-donat'), {type: 'doughnut',
      data: {labels: ['Sudah mengungsi', 'Minta jemput', 'Belum membalas'], datasets: [{data: [0, 0, 1], backgroundColor: [W.l[1], W.l[4], '#34414f'], borderWidth: 0}]},
      options: {cutout: '74%', maintainAspectRatio: false, plugins: {legend: {position: 'bottom', ...leg}}}});
    grafik.kurva = new Chart($('#grafik-kurva'), {type: 'line',
      data: {datasets: [
        {label: 'Sudah mengungsi', data: [], borderColor: W.l[1], backgroundColor: 'rgba(63,185,80,.18)', fill: true, stepped: true, pointRadius: 0, borderWidth: 2},
        {label: 'Minta jemput', data: [], borderColor: W.l[4], backgroundColor: 'rgba(229,72,77,.12)', fill: true, stepped: true, pointRadius: 0, borderWidth: 2}]},
      options: {maintainAspectRatio: false, parsing: false, animation: {duration: 300},
        scales: {x: {type: 'linear', min: 0, title: {display: true, text: 'menit sejak aktivasi'}, ticks: {precision: 0}}, y: {beginAtZero: true, ticks: {precision: 0}}},
        plugins: {legend: leg}}});
    grafik.dusun = new Chart($('#grafik-dusun'), {type: 'bar',
      data: {labels: [], datasets: [{label: 'Sudah mengungsi', data: [], backgroundColor: W.l[1]}, {label: 'Minta jemput', data: [], backgroundColor: W.l[4]},
                                    {label: 'Belum membalas', data: [], backgroundColor: W.l[2]}]},
      options: {indexAxis: 'y', maintainAspectRatio: false, animation: {duration: 300},
        scales: {x: {stacked: true, beginAtZero: true, ticks: {precision: 0}}, y: {stacked: true}}, plugins: {legend: leg}}});
  }
  function renderGrafik(d) {
    if (!grafik.donat || !d || $('[data-panel="grafik"]').hidden) return;
    const k = d.kpi;
    grafik.donat.data.datasets[0].data = k.total ? [k.aman, k.jemput, k.belum] : [0, 0, 1];
    grafik.donat.update();
    $('#donat-persen').textContent = k.total ? Math.round(100 * k.aman / k.total) + '%' : '–';
    const kv = d.kurva || [], akhir = kv[kv.length - 1];
    const menit = d.aktivasi ? (Date.parse(d.server) - Date.parse(d.aktivasi.mulai_iso)) / 6e4 : 0;
    const a = kv.map(p => ({x: p.menit, y: p.aman})), j = kv.map(p => ({x: p.menit, y: p.jemput}));
    if (akhir) { a.push({x: Math.max(menit, akhir.menit), y: akhir.aman}); j.push({x: Math.max(menit, akhir.menit), y: akhir.jemput}); }
    grafik.kurva.data.datasets[0].data = a; grafik.kurva.data.datasets[1].data = j;
    grafik.kurva.options.scales.x.max = Math.max(5, Math.ceil(menit + .5));
    grafik.kurva.options.scales.y.suggestedMax = k.total || 10;
    grafik.kurva.update();
    $('#kurva-kosong').hidden = !!d.aktivasi;
    grafik.dusun.data.labels = d.dusun.map(x => x.nama);
    grafik.dusun.data.datasets[0].data = d.dusun.map(x => x.absen.aman);
    grafik.dusun.data.datasets[1].data = d.dusun.map(x => x.absen.jemput);
    grafik.dusun.data.datasets[2].data = d.dusun.map(x => x.absen.total ? x.absen.belum : x.warga);
    grafik.dusun.data.datasets[2].label = d.aktivasi && d.aktivasi.minta_absen ? 'Belum membalas' : 'Warga terdaftar';
    grafik.dusun.update();
  }

  /* ---------- aksi ---------- */
  ['#form-autopilot', '#form-tutup'].forEach(s => $(s).addEventListener('submit', e => { if (!e.currentTarget.getAttribute('action')) e.preventDefault(); }));
  function renderAksi(d) {
    const a = d.aktivasi, k = d.kpi;
    $('#aktivasi-aksi').hidden = !a;
    if (a) {
      $('#form-tutup').action = `/admin/desa/${PK.slug}/aktivasi/${a.id}/tutup`;
      const fa = $('#form-autopilot');
      fa.hidden = !a.simulasi; fa.action = `/admin/desa/${PK.slug}/aktivasi/${a.id}/autopilot`;
      $('#tombol-autopilot').textContent = a.autopilot ? 'Matikan demo otomatis' : 'Nyalakan demo otomatis';
      $('#tombol-autopilot').classList.toggle('nyala', a.autopilot);
    }
    const teks = a ? `${a.simulasi ? 'SIMULASI. ' : ''}${d.desa.nama}: ${a.label}. Absen warga ${k.aman}/${k.total} aman, ${k.jemput} minta jemput, ${k.belum} belum membalas. Tugas butuh bantuan: ${k.tugas_bantuan}. Pantau langsung: ${PK.urlPantau}`
      : `${d.desa.nama}: tidak ada aktivasi berjalan. Pantau: ${PK.urlPantau}`;
    $('#teks-bpbd').textContent = teks;
    if (PK.nomorBpbd) {
      $('#sms-bpbd').href = `sms:${PK.nomorBpbd}?body=${encodeURIComponent(teks)}`;
      $('#wa-bpbd').href = `https://wa.me/${PK.nomorBpbd.replace('+', '')}?text=${encodeURIComponent(teks)}`;
    }
  }

  /* ---------- bunyi ---------- */
  let audio = null;
  $('#bunyi').addEventListener('change', e => { if (e.target.checked) { audio = audio || new AudioContext(); audio.resume(); } });
  function bunyi() {
    if (!$('#bunyi').checked || !audio) return;
    const o = audio.createOscillator(), gn = audio.createGain(), t = audio.currentTime;
    o.frequency.setValueAtTime(880, t); o.frequency.setValueAtTime(660, t + .15);
    gn.gain.setValueAtTime(.0001, t); gn.gain.exponentialRampToValueAtTime(.25, t + .02); gn.gain.exponentialRampToValueAtTime(.0001, t + .35);
    o.connect(gn).connect(audio.destination); o.start(t); o.stop(t + .4);
  }

  /* ===================== siklus ===================== */
  setInterval(() => { $('#jam').textContent = new Date().toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'}); }, 1000);

  async function muat() {
    try {
      const r = await fetch(`${PK.api}?setelah=${pertama ? 0 : idKejadian}`, {credentials: 'same-origin', cache: 'no-store'});
      if (r.redirected) { location.href = '/admin/login'; return; }
      if (!r.ok) throw new Error(r.status);
      data = await r.json();
      renderPita(data); renderStatus(data); renderSituasi(data); renderPetaDesa(data);
      renderLinimasa(data); renderTugas(data); renderDaftarDusun(data); renderGrafik(data); renderAksi(data); renderDetail();
      const idAkt = data.aktivasi ? data.aktivasi.id : null;
      if (pertama) {
        setPandang(idAkt ? 'desa' : 'indonesia', true);
        if (idAkt) bukaTab('linimasa');
      } else if (idAkt && idAkt !== idAktivasiTerakhir) {
        setPandang('desa');  // aktivasi baru: kamera terbang ke desa
      }
      idAktivasiTerakhir = idAkt;
      pertama = false;
    } catch (e) {
      $('#status-sejak').textContent = 'Server tidak terhubung. Mencoba lagi…';
    }
  }
  muat(); muatNasional();
  setInterval(muat, 3000);
  setInterval(muatNasional, 60000);
})();
