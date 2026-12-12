# Progres Anca: PULIH hampir selesai

Status per Sabtu, 12 Desember 2026. Atas kesepakatan tim, isi `main` diganti dengan kode ini: aplikasi PULIH
yang sudah berjalan dengan **data MAGMA asli**. Semua fitur P0 di PRD sudah ada, 67 tes otomatis lolos, dan pip-audit bersih. Yang tersisa:
keputusan tim, tiga penguatan kecil Pantau Perubahan, video demo, dan berkas pengumpulan.

Rencana lengkap sampai pengumpulan ada di dokumen "Rencana Implementasi PULIH" yang sudah dibagikan ke tim.

## Yang berubah di repo

- Kode baseline lama (commit `4eb6fae`, "Baseline PULIH") diganti kode ini. Isinya tetap bisa dilihat di riwayat git.
- `LICENSE` (MIT, Tim PULIH) dan `.github/` (CI, CODEOWNERS, template PR) dipertahankan. CODEOWNERS masih memakai
  path dan username contoh dari baseline; perlu disesuaikan dengan struktur baru.
- Catatan penggunaan AI digabung di `docs/AI_USAGE.md`: baris Zulfan dari baseline tetap ada.
- Kode sudah lolos CI tim secara lokal: `ruff check`, `ruff format --check`, `pytest` (67 tes), `pip-audit`.
- `pyproject.toml` memakai `requires-python >= 3.10`, karena laptop tim ada yang memakai Python 3.10.

## Yang sudah jalan

| Fitur (PRD) | Status | Alamat |
| --- | --- | --- |
| Klien MAGMA: login 1x/jam, token terenkripsi, cache, label data lama | Jalan, diuji ke server asli | `app/magma/client.py` |
| Halaman Posko: status, rekomendasi apa adanya, letusan terakhir (VEN), Kabar Resmi, pengumuman posko | Jalan | `/d/desa-contoh` |
| Pantau Perubahan: versi lama dan baru berdampingan, kata yang berubah disorot | Jalan di web | `/g/SMR/perubahan` |
| Simulasi perubahan berlabel SIMULASI (hanya terkirim ke nomor uji) | Jalan | panel petugas, menu Pantau Perubahan |
| Kartu Rumah Saya: pin di HP, zona KRB dari my-location, jarak ke puncak, pengumuman kepulangan | Jalan | `/d/desa-contoh/rumah` |
| Bot SMS: `INFO SEMERU`, `POSKO`, `DAFTAR SEMERU`, `BERHENTI`; pesan panjang dikirim (1/n) tanpa dipotong | Jalan, belum diuji di HP Android nyata | `app/sms.py`, `app/kabar.py` |
| Kabar otomatis ke pelanggan saat status atau rekomendasi berubah (+ ntfy opsional) | Jalan | `app/kabar.py` |
| Lembar Posko A4 dengan QR | Jalan | `/d/desa-contoh/cetak` |
| Mode offline (PWA) dengan banner "data terakhir diterima" | Jalan | `app/static/sw.js` |
| Panel petugas: tulis dan cabut pengumuman (kategori, sumber, petugas, masa berlaku) | Jalan | `/admin/desa/desa-contoh/pengumuman` |

Fitur tambahan dari rancangan lama SIGAP Desa masih ada di kode: Pusat Kendali (peta Indonesia), aktivasi desa,
absen warga dan tugas jemput, Mode Toa, tautan pantau BPBD. Usulanku: semuanya dikeluarkan dari narasi dan video,
lalu dipindah ke Rencana Pengembangan. Keputusannya ada di Zulfan.

## Uji mode live (12/12/2026, 03.10 WIB)

Hasil `cek_magma.bat` ke `https://vsi.esdm.go.id/data` dengan kredensial tim:

- Login berhasil, token tersimpan terenkripsi
- 69 gunung api; Semeru Level III (Siaga), berlaku sejak 11/12/2026
- Laporan VAR, rekomendasi terbaru (VEN, 804 karakter), letusan terakhir, 5 Laporan Khusus
- Zona KRB dari my-location: KRB 3 di titik kawah

Temuan dari API asli yang sudah ditangani di kode:

- `/api/v2/volcano/ven/filter` menolak `end_date` yang belum lewat menurut jam UTC server. Filter dipakai untuk
  riwayat sampai kemarin, dan `/api/v2/volcano/ven` untuk kejadian terbaru.
- Login dibatasi 1 permintaan per jam per kredensial, termasuk yang gagal (email panitia). Aplikasi menolak
  mencoba lagi sebelum 1 jam dan menyebut jam berapa boleh mencoba.
- Kunci tidak pernah dikirim ke alamat yang bukan server API, dan pesan galat server ditampilkan dengan kunci disensor.

Masa berlaku: token habis 13/12 pukul 00.00; Secret Key tercatat berlaku sampai 13/12 pukul 07.00 WIB, lebih awal
dari 14/12 di email. **Video dengan data asli harus direkam Sabtu malam.**

## Cara menjalankan

Windows: klik dua kali `jalankan.bat` (membuat `.venv`, memasang paket, membuat `.env`, membuka browser).
Linux/Mac: `./jalankan.sh`. Data contoh dipakai sampai `.env` diisi kredensial dan `MAGMA_MODE=live`;
cek koneksinya dengan `cek_magma.bat`. Rincian ada di README.

`.env` dan `*.db` tidak ikut di repo (`.gitignore`). Kredensial jangan pernah di-commit.

## Tes dan kepatuhan

- 67 tes lolos di Python 3.10 dan 3.13 (`pytest -q`); `ruff check` dan `ruff format --check` bersih
- `docs/pip-audit.txt`: tidak ada kerentanan yang diketahui
- Setiap tampilan memuat "MAGMA Indonesia, PVMBG", waktu, dan disclaimer; status dan rekomendasi tidak ditafsirkan
- Sistem tidak pernah menulis "aman" atau "boleh pulang"; kepulangan hanya dari pengumuman resmi posko
- Penggunaan AI dicatat di `docs/AI_USAGE.md` (kode ini dikerjakan dengan bantuan Claude)

## Yang belum

1. Keputusan tim: repo mana yang dikumpulkan, nasib Pusat Kendali dan jemput, tabel tindakan Permen ESDM 15/2011,
   Mode Layar Posko.
2. Penguatan Pantau Perubahan: kalimat yang berubah ikut di SMS, tercetak di Lembar Posko, dan jejak kecepatan
   di panel petugas (sekitar 3 jam).
3. Uji SMSGate di HP Android, slide perbandingan, video demo, gitleaks (berjalan otomatis di CI), push final.
