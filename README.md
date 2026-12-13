# PULIH

Layanan informasi resmi untuk warga dan pengungsi erupsi gunung api, dibuat untuk MAGMA API Hackathon 2026.
Saat erupsi, informasi resminya sudah ada di MAGMA. PULIH memastikan informasi itu tetap sampai ke pengungsi,
sekalipun internet putus dan hoaks lebih cepat menyebar.

PULIH tidak membuat informasi baru. Data diambil apa adanya dari API MAGMA, ditambah pengumuman resmi posko,
lalu disebarkan lewat empat jalur:

1. **Halaman Posko** (dibuka dari QR di posko): status resmi, rekomendasi PVMBG apa adanya, letusan terakhir (VEN),
   Kabar Resmi (Laporan Khusus, termasuk klarifikasi hoaks), dan pengumuman posko. Tersimpan di HP (PWA), tetap
   terbaca saat sinyal hilang dengan label besar "data terakhir diterima".
2. **Lembar Posko**: satu lembar A4 untuk papan pengumuman, dengan QR ke Halaman Posko.
3. **Bot SMS** dari HP biasa, tanpa internet: `INFO SEMERU`, `POSKO`, `DAFTAR SEMERU`, `BERHENTI`.
4. **Kabar perubahan**: pelanggan SMS (dan ntfy, opsional) dikabari otomatis saat status atau rekomendasi berubah.

Fitur pendukung:

- **Pantau Perubahan**: setiap versi status dan rekomendasi disimpan. Versi lama dan baru tampil berdampingan,
  kata yang berubah disorot. Tanpa ringkasan atau tafsiran.
- **Kartu Rumah Saya**: pengungsi menaruh pin rumah (disimpan di HP sendiri, tidak di server). Kartu menampilkan
  zona KRB dari endpoint my-location MAGMA, jarak ke puncak, rekomendasi PVMBG, dan pengumuman kepulangan dari posko.
  Kartu tidak pernah menulis "aman" atau "boleh pulang".
- **Panel petugas**: tulis pengumuman (kepulangan per desa/dusun, logistik, kesehatan, umum) dengan sumber, nama
  petugas, dan masa berlaku; cetak Lembar Posko; simulasi perubahan rekomendasi untuk latihan.
- **Pusat Kendali** (tambahan dari rancangan SIGAP Desa): peta Indonesia dengan semua gunung api, aktivasi desa saat
  level berubah, absen warga lewat SMS (`1` sudah mengungsi, `2` perlu dijemput), tugas jemput untuk Ketua RT dan
  Kadus dengan pengingat dan pengalihan, Mode Toa jarak jauh, dan tautan pantau baca-saja untuk BPBD.

> PULIH bukan kanal peringatan resmi PVMBG. Sumber informasi gunung api: MAGMA Indonesia, PVMBG.

## Cara mencoba (paling cepat)

- **Windows:** klik dua kali `jalankan.bat`.
- **macOS / Linux:** jalankan `./jalankan.sh`.

Skrip ini membuat lingkungan Python, memasang dependensi (pertama kali butuh internet), membuat `.env` dengan
kunci acak, menampilkan **email dan kata sandi admin** di layar, lalu membuka `http://localhost:8000/admin/login`.
Butuh Python 3.10 atau lebih baru ([python.org](https://www.python.org/downloads/), centang *Add python.exe to PATH*).

Setelah masuk: buka **Pengumuman** untuk menulis pengumuman posko, **Pantau Perubahan** untuk simulasi perubahan
rekomendasi, lalu lihat hasilnya di Halaman Posko `http://localhost:8000/d/desa-contoh`. Di **Pusat Kendali**,
tekan **Mulai simulasi** lalu **Nyalakan demo otomatis** untuk melihat aktivasi desa bergerak sendiri.

Pembaruan ini hanya menambah tabel baru, jadi `sigap.db` lama tetap bisa dipakai. Kalau suatu saat ada kolom
baru di tabel lama, hapus `sigap.db` lalu jalankan lagi.

## Menjalankan secara manual

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python scripts/siapkan_env.py                        # membuat .env + akun admin
uvicorn app.main:app --reload
```

Dengan `WORKER_EMBEDDED=true` (bawaan `.env.example`), worker ikut berjalan di proses web. Di Docker Compose
worker berjalan di kontainer sendiri: `docker compose up -d`.

| Halaman | Alamat | Untuk |
| --- | --- | --- |
| Halaman Posko | `/d/desa-contoh` | Pengungsi, lewat HP (pindai QR); tersimpan untuk offline |
| Kartu Rumah Saya | `/d/desa-contoh/rumah` | Pengungsi: zona rumah, jarak ke puncak, kabar kepulangan |
| Pantau Perubahan | `/g/SMR/perubahan` | Siapa saja: teks lama vs baru, bagian yang berubah disorot |
| Lembar Posko | `/d/desa-contoh/cetak` | Dicetak dan ditempel di papan pengumuman |
| Mode Layar Posko | `/d/desa-contoh/layar` | TV atau proyektor di posko |
| Panel petugas | `/admin/login` | Petugas posko / relawan informasi, perangkat desa |
| Pengumuman | `/admin/desa/desa-contoh/pengumuman` | Tulis dan cabut pengumuman posko |
| Pantau Perubahan (admin) | `/admin/desa/desa-contoh/perubahan` | Riwayat dan simulasi perubahan rekomendasi |
| Pusat Kendali | `/admin/desa/desa-contoh/dashboard` | Peta Indonesia, aktivasi desa, absen, tugas, toa, kirim ke BPBD |
| Kondisi dusun | `/admin/desa/desa-contoh` | Input laporan lapangan per dusun |
| Data desa | `/admin/desa/desa-contoh/data` | Dusun, zona KRB, RT, petugas, warga |
| Mode Toa | `/toa/<token>` (tautan di dashboard) | HP/laptop yang tersambung ke pengeras suara masjid |
| Pantau BPBD | `/pantau/<token>` (tautan di dashboard) | BPBD, baca-saja, tanpa nomor HP |

## Pusat Kendali

Satu layar penuh berupa peta, dengan panel mengambang di atasnya. Data desa diambil dari
`/admin/desa/<slug>/api/dasbor` tiap 3 detik, data nasional dari `/admin/desa/<slug>/api/nasional` tiap 1 menit
(keduanya di-cache di server, browser tidak pernah memanggil MAGMA langsung).

- **Pandangan Indonesia:** semua gunung api dari `GET /api/v2/volcano/list` sebagai segitiga berwarna menurut level
  (makin tinggi level makin besar, Siaga/Awas mengepulkan asap). Titik merah untuk letusan 14 hari terakhir
  (`/api/v2/volcano/ven`), riak ungu untuk kajian gempa terbaru (`/api/v2/earthquake-tsunami/latest`, kajian
  setelah kejadian, bukan peringatan). Klik gunung untuk label status, tanggal berlaku, dan tautan laporan di MAGMA.
  Batang level di panel kiri sekaligus penyaring.
- **Pandangan Desa:** kamera terbang ke desa. Cincin jarak 5/10/15 km dari kawah (bukan zona resmi), dusun yang bisa
  diwarnai menurut absen, kondisi lapangan, atau zona KRB. Dusun dengan warga minta jemput berdenyut merah.
  Klik dusun untuk detail per RT dan tindakan resmi zonanya. Saat aktivasi baru muncul, kamera otomatis ke desa.
- **Peta dasar:** Satelit (Esri World Imagery), Jalan (OpenStreetMap), Gelap (OpenStreetMap yang digelapkan).
  Lapisan zona KRB dari GeoServer MAGMA tampil kalau `KRB_WMS_LAYER` diisi (nama layer diberikan PVMBG).
- **Panel kiri:** status resmi gunung desa dan rekomendasi PVMBG apa adanya, jumlah gunung per level se-Indonesia,
  situasi aktivasi (sudah aman, minta jemput, belum membalas).
- **Laci kanan:** Linimasa kejadian (jejak audit), Tugas (butuh bantuan, dialihkan/terlambat, berjalan, selesai,
  dengan tombol tandai selesai dari posko), Dusun, Grafik (donat absen, kurva warga aman, batang per dusun),
  dan Aksi (simulasi, demo otomatis, Mode Toa, kirim ringkasan ke BPBD).
- **Demo otomatis:** khusus SIMULASI, balasan warga dan petugas uji dibuat sistem bertahap untuk latihan dan presentasi.

## Skenario demo (naskah video 3 menit)

1. **Halaman Posko dari QR**: buka `/d/desa-contoh` di HP. Tunjukkan status Semeru, rekomendasi apa adanya,
   letusan terakhir, Kabar Resmi, dan pengumuman posko.
2. **Rekomendasi berubah**: di panel petugas buka **Pantau Perubahan**, ubah "radius 5 Km" menjadi "radius 3 Km",
   simpan sebagai simulasi. Halaman Posko menampilkan sorotan "Rekomendasi berubah (SIMULASI)", dan Pantau Perubahan
   menyorot hanya angka yang berubah. Pelanggan uji menerima SMS berlabel SIMULASI.
3. **Kartu Rumah**: pilih Dusun 1, tekan **Tampilkan kartu rumah**: zona KRB, jarak ke puncak, dan "Belum ada
   pengumuman kepulangan untuk desa Anda". Lalu tulis pengumuman kepulangan di panel petugas, perbarui kartu.
4. **Internet putus**: matikan Wi-Fi/data, muat ulang Halaman Posko: tetap terbuka dengan banner merah
   "data terakhir diterima". Dari HP biasa kirim `INFO SEMERU`: balasan berurutan (1/3), (2/3), (3/3).
5. **Lembar Posko**: buka **Cetak Lembar Posko**, cetak atau simpan PDF.
6. (Tambahan) **Pusat Kendali**: Mulai simulasi Siaga, nyalakan demo otomatis, tunjukkan absen warga dan tugas jemput.

Tanpa HP, SMS bisa disimulasikan dengan curl:

```bash
curl -X POST localhost:8000/sms/masuk -H "X-Sigap-Token: <SMS_WEBHOOK_TOKEN>" -H "Content-Type: application/json" \
  -d '{"event":"sms:received","payload":{"message":"info semeru","phoneNumber":"+6281200000000"}}'
```

Nomor HP di data demo sengaja tidak valid (`+6200000…`) supaya tidak ada orang sungguhan yang menerima SMS.

## Perintah SMS

Balasan panjang dikirim berurutan `(1/3)`, `(2/3)`, `(3/3)`. Rekomendasi PVMBG tidak pernah dipotong atau diringkas.

| Dari | Pesan | Arti |
| --- | --- | --- |
| Siapa saja | `INFO SEMERU` (atau `INFO` saja) | Status, rekomendasi PVMBG apa adanya, jam terbit, sumber, disclaimer |
| Siapa saja | `POSKO` | Pengumuman posko terbaru, dengan sumber dan nama petugas |
| Siapa saja | `DAFTAR SEMERU` | Berlangganan: SMS otomatis saat status atau rekomendasi berubah |
| Siapa saja | `BERHENTI` | Berhenti; nomor dihapus dari daftar pelanggan |
| Siapa saja | teks lain | Daftar perintah |
| Warga desa | `CEK DUSUN2` | Status gunung, tindakan resmi, dan kondisi lapangan dusun |
| Warga desa | `DAFTAR RT03 nama` | Terdaftar di RT untuk absen saat aktivasi |
| Warga desa | `1` / `2` | Absen: sudah mengungsi / perlu dijemput |
| Petugas | `1 T12` / `2 T12 kendala` / `3 T12` | Tugas selesai / butuh bantuan / tidak bisa (langsung dialihkan ke cadangan) |

## Gateway SMS

SMS dikirim lewat [SMSGate](https://github.com/capcom6/android-sms-gateway) (Apache-2.0) di HP Android.
Tanpa `SMSGATE_URL`, aplikasi berjalan dalam **mode kering**: SMS dicatat di tabel `pesan`, tidak dikirim.

1. Pasang SMSGate di HP Android, aktifkan *Local server*, catat alamat, username, dan password.
2. Isi `SMSGATE_URL`, `SMSGATE_USER`, `SMSGATE_PASSWORD` di `.env`.
3. Daftarkan webhook `sms:received` di SMSGate ke `https://<domain>/sms/masuk`. Webhook diterima kalau membawa
   header `X-Sigap-Token`, atau tanda tangan bawaan SMSGate (`X-Signature` dan `X-Timestamp`, HMAC-SHA256). Untuk
   cara kedua, isi **Settings > Webhooks > Signing Key** di SMSGate sama dengan `SMS_WEBHOOK_TOKEN`.
   Langkah lengkap uji di HP: [docs/UJI_LAPANGAN.md](docs/UJI_LAPANGAN.md).
4. Naikkan batas SMS Android: `adb shell settings put global sms_outgoing_check_max_count 1000`, lalu atur `SMS_PER_MENIT`.

## Kalau pengungsi tidak punya pulsa

SMS hanya salah satu jalur. Pulsa dibutuhkan pengungsi hanya saat **mengirim** SMS (`INFO`, `POSKO`, `DAFTAR`).

| Jalur | Butuh pulsa | Butuh internet | Butuh HP |
| --- | --- | --- | --- |
| Lembar Posko A4 ditempel di posko | Tidak | Tidak | Tidak |
| Layar Posko (TV) | Tidak | Di server posko | Tidak |
| Halaman Posko lewat QR | Tidak | Sekali saat pertama dibuka (perlu HTTPS) | Ya |
| Kabar SMS setelah pernah `DAFTAR` | Tidak, menerima SMS umumnya gratis selama kartu aktif | Tidak | Ya |
| Balasan `INFO` / `POSKO` | Ya, atau pinjam HP petugas | Tidak | Ya |

Biaya SMS terbesar ada di HP gateway posko: satu balasan `INFO` bisa 5 SMS atau lebih, jadi posko perlu paket SMS.

**Bantuan operator dan pemerintah (bukan bagian dari PULIH):** pada banjir Sumatra akhir 2025,
[Komdigi dan operator menyediakan bantuan telekomunikasi gratis](https://inet.detik.com/telecommunication/d-8271853/komdigi-bantuan-telekomunikasi-korban-banjir-sumatera-gratis),
antara lain [paket gratis Telkomsel untuk korban](https://www.cnnindonesia.com/teknologi/20251203150455-213-1302374/cara-dapat-internet-gratis-dari-telkomsel-buat-korban-banjir-sumatra).
Program seperti ini bersifat sementara dan tergantung operator, jadi PULIH tidak mengandalkannya.

**Rencana pengembangan (belum ada):** nomor SMS bebas biaya bagi pengirim (perlu kerja sama operator), dan
penitipan pendaftaran nomor lewat petugas posko supaya warga tanpa pulsa bisa berlangganan.

## Mode data MAGMA

- `MAGMA_MODE=contoh`: memakai contoh respons dari dokumentasi Postman resmi (`app/magma/fixtures/`).
  Semua halaman menampilkan banner **MODE CONTOH**. Level tidak pernah berubah, jadi pakai tombol simulasi.
- `MAGMA_MODE=live`: memanggil API MAGMA dari server. Isi `MAGMA_APP_ID`, `MAGMA_SECRET_KEY`, dan `FERNET_KEY`.
  Saat pertama melihat sebuah gunung, worker hanya mencatat levelnya. Aktivasi baru terjadi saat level berubah.

Pindah ke mode live (sekali saja):

1. Tutup aplikasi. Buka `.env` dengan Notepad, isi `MAGMA_APP_ID` dan `MAGMA_SECRET_KEY` dari panitia,
   ubah `MAGMA_MODE=live`. Pastikan `MAGMA_BASE_URL` sama dengan alamat di dokumentasi panitia. Jangan tempel kunci
   di chat, dokumen, atau repo.
2. Hapus `sigap.db` (riwayat Pantau Perubahan dari mode contoh tidak boleh tercampur dengan data asli).
3. Jalankan `cek_magma.bat` (atau `python scripts/cek_magma.py`): login sekali, lalu cocokkan status yang tampil
   dengan magma.esdm.go.id.
4. Jalankan `jalankan.bat`. Token dipakai ulang dari database, jadi tidak login lagi. Jangan menghapus `sigap.db`
   berulang kali: setiap database baru berarti login baru, padahal login dibatasi 1x per jam.

Login dibatasi 1 permintaan per jam per kredensial, termasuk yang gagal (email kredensial panitia). Aplikasi
menolak mencoba lagi sebelum 1 jam dan menyebut jam berapa boleh mencoba. Kredensial lomba berlaku sampai
14 Desember 2026 pukul 07.00 WIB; setelah itu tampilan memakai data terakhir dengan label data lama.

| Endpoint MAGMA | Untuk |
| --- | --- |
| `POST /api/login/stakeholder` | Token. Login sekali, token disimpan terenkripsi, tidak pernah login lebih dari 1x per jam |
| `GET /api/v2/volcano/list` | Status + koordinat kawah semua gunung, tiap 60 detik (cache) |
| `GET /api/v2/volcano/list/status-date` | Label level persis dari sumber |
| `GET /api/v2/volcano/ven/filter` | Letusan terakhir dan rekomendasi (cache 5 menit) |
| `GET /api/v2/volcano/ven` | Letusan terkini se-Indonesia untuk peta Pusat Kendali |
| `GET /api/v2/volcano/var/:code` | Laporan aktivitas, rekomendasi, jam terbit (cache 15 menit) |
| `GET /api/v2/press-release` | Kabar Resmi: Laporan Khusus PVMBG (cache 30 menit) |
| `GET /api/v2/earthquake-tsunami/latest` | Kajian gempa terbaru di peta Pusat Kendali |
| `GET /api/public/geohazard/my-location` | Zona KRB untuk Kartu Rumah dan dusun (tanpa token, koordinat tidak disimpan) |
| `GET /api/public/geohazard/map-layer/wms` | Lapisan KRB resmi di peta (kalau `KRB_WMS_LAYER` diisi) |

## Struktur kode

| Berkas | Isi |
| --- | --- |
| `app/magma/client.py` | Klien MAGMA: token, cache bertanda waktu, mode contoh/live |
| `app/aturan.py` | Tabel tindakan resmi Permen ESDM 15/2011 (fungsi murni) |
| `app/aktivasi.py` | Aktivasi, absen, tugas jemput, pengingat, eskalasi, tandai dari posko |
| `app/worker.py` | Polling MAGMA, proses tugas, kirim antrean (`python -m app.worker`) |
| `app/notifier.py` | Antrean pesan, adapter SMSGate dan ntfy, batas kecepatan |
| `app/pesan.py` | Teks SMS dan naskah toa |
| `app/dasbor.py` | Data JSON Pusat Kendali |
| `app/static/pusat-kendali.js` | Peta, grafik, linimasa, papan tugas (tanpa build step) |
| `app/sms.py` | Bot SMS: INFO, POSKO, DAFTAR, BERHENTI, CEK, absen, tugas |
| `app/kabar.py` | Teks SMS PULIH, pemecahan SMS berurutan, penyebaran perubahan ke pelanggan |
| `app/perubahan.py` | Pantau Perubahan: riwayat versi dan perbandingan per kata |
| `app/pengumuman.py` | Pengumuman posko dan validasinya |
| `app/pasca.py` | Satu ringkasan untuk Halaman Posko, Layar, Lembar, dan SMS |
| `app/static/sw.js`, `pulih.js` | Mode offline (service worker) dan banner "data terakhir diterima" |
| `app/static/kartu-rumah.js` | Kartu Rumah Saya (pin disimpan di localStorage HP) |
| `app/web/` | Rute halaman publik, admin, dan webhook |

## Kepatuhan Ketentuan Teknis

- Kredensial hanya di `.env` (tidak di-commit). Ada `.env.example`.
- Semua panggilan MAGMA dari server. Browser tidak pernah memegang token.
- Cache: setiap respons disimpan di tabel `snapshot` bertanda waktu. Data lewat `STALE_SECONDS` diberi label
  **DATA LAMA** dan tidak memicu aktivasi.
- Setiap tampilan, SMS, dan naskah toa memuat "MAGMA Indonesia, PVMBG", waktu, dan disclaimer.
- Status dan rekomendasi ditampilkan apa adanya. Pantau Perubahan hanya menyorot teks asli. Tidak ada kata "aman"
  atau "boleh pulang" dari sistem; keputusan kepulangan hanya dari pengumuman resmi posko/pemda.
- Mode offline selalu menampilkan "data terakhir diterima …" dengan warna peringatan.
- Pin rumah pengungsi disimpan di HP mereka sendiri. Nomor pelanggan SMS disimpan hanya atas permintaan
  pemiliknya (`DAFTAR`) dan dihapus saat `BERHENTI`.
- Simulasi berlabel jelas dan hanya dikirim ke nomor bertanda uji.
- Admin: kata sandi Argon2, sesi cookie, token CSRF di setiap formulir, batas 5 percobaan login per 15 menit.
- Webhook SMS wajib membawa header `X-Sigap-Token`. Tautan toa dan pantau memakai token acak 128 bit.
- Data pribadi minimal: warga hanya nomor, RT, dan nama panggilan opsional. Tautan pantau tidak memuat nomor HP.
- Tidak ada fitur unggah berkas.

Tes: `pytest -q`

## Keamanan

Push dan pull request diperiksa oleh workflow `Security gate` (gitleaks, pip-audit, bandit, CodeQL). Rincian dan cara melapor ada di [SECURITY.md](SECURITY.md).

## Belum dikerjakan

- [x] Uji mode live (12/12/2026): login, daftar 69 gunung, status, VAR, VEN, Laporan Khusus, dan my-location
  berhasil dari server asli `https://vsi.esdm.go.id/data`. Catatan: `/api/v2/volcano/ven/filter` menolak `end_date`
  yang tidak sebelum hari ini menurut jam server (UTC), jadi filter dipakai untuk riwayat sampai kemarin dan
  daftar `/api/v2/volcano/ven` untuk kejadian terbaru.
- [ ] Cocokkan status dan teks rekomendasi di Halaman Posko dengan magma.esdm.go.id sebelum merekam video.
- [ ] Minta nama layer WMS KRB ke PVMBG, isi `KRB_WMS_LAYER` supaya peta KRB tampil di Kartu Rumah dan Pusat Kendali.
- [ ] Uji SMS dari HP biasa lewat SMSGate (balasan `INFO SEMERU` < 1 menit); cocokkan bentuk webhook SMSGate.
- [ ] Cocokkan teks tabel tindakan di `app/aturan.py` kata per kata dengan Lampiran I Permen ESDM 15/2011
  (dipakai Pusat Kendali dan CEK DUSUN; tim perlu memutuskan tetap dipakai atau tidak).
- [ ] Konfirmasi ke panitia: batas permintaan per menit/hari untuk token, dan izin gateway SMS HP Android.
- [ ] gitleaks sebelum repo dikumpulkan, video demo, wawancara relawan/BPBD.
- [ ] Ganti `Base.metadata.create_all` dengan migrasi Alembic sebelum dipakai jangka panjang.
- Rencana pengembangan: server lokal di posko (Wi-Fi tanpa internet), jaringan antarposko, gempa dan gerakan tanah,
  bahasa daerah, versi audio untuk tunanetra, notifikasi web push.

## Komponen dan lisensi

| Komponen | Versi | Lisensi |
| --- | --- | --- |
| FastAPI | 0.162.5 | MIT |
| Uvicorn | 0.54.0 | BSD-3-Clause |
| Starlette | 1.7.0 | BSD-3-Clause |
| Pydantic / pydantic-settings | 2.14.4 / 2.15.0 | MIT |
| SQLAlchemy | 2.0.59 | MIT |
| psycopg (hanya Docker/PostgreSQL) | 3.3.10 | LGPL-3.0 |
| Jinja2 | 3.1.6 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| itsdangerous | 2.2.0 | BSD-3-Clause |
| python-multipart | 0.0.32 | Apache-2.0 |
| argon2-cffi | 25.1.0 | MIT |
| cryptography | 51.0.1 | Apache-2.0 / BSD |
| qrcode | 8.2 | BSD |
| tzdata | 2026.6 | Apache-2.0 |
| Leaflet (disimpan di `app/static/vendor`) | 1.9.4 | BSD-2-Clause |
| Chart.js (disimpan di `app/static/vendor`) | 4.6.3 | MIT |
| Ubin peta OpenStreetMap | - | ODbL, atribusi "© kontributor OpenStreetMap" |
| Citra satelit Esri World Imagery (layanan, opsional) | - | Proprietary, syarat Esri; alternatif terbuka: pilihan Jalan/Gelap (OSM) sesuai Ketentuan 10.5 |
| Huruf Archivo (disimpan di `app/static/vendor`) | 5.3.1 | SIL Open Font License 1.1 |
| PostgreSQL | 16 | PostgreSQL License |
| Caddy | 2 | Apache-2.0 |
| SMSGate untuk Android | sesuai yang dipasang | Apache-2.0 |
| ntfy (opsional) | sesuai yang dipakai | Apache-2.0 / GPLv2 |

Fitur browser yang dipakai (standar web, tanpa pustaka): Web Audio API (sirene), Web Speech API (pembacaan naskah),
Screen Wake Lock API, CSS `@media print`. Cek ulang lisensi setiap komponen dari repositori resminya sebelum dikumpulkan.

Penggunaan AI: lihat `docs/AI_USAGE.md`.
