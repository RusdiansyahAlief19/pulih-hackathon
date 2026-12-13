# Penggunaan AI

Aturan lomba mewajibkan peserta mencantumkan penggunaan AI (Ketentuan Teknis bagian 9). Tambahkan baris setiap kali AI dipakai. Tim tetap bertanggung jawab atas seluruh kode.

| Tanggal | Siapa | Alat | Untuk apa | Diperiksa oleh |
| --- | --- | --- | --- | --- |
| 10 Des 2026 | Zulfan | Claude | Rancangan produk, design.md, kerangka awal repo (baseline: klien MAGMA, worker, bot SMS, PWA, test, CI) | Tim |
| 10 Des 2026 | Anca | Claude | Meninjau rancangan, membaca dokumentasi API dan peraturan lomba, menyusun rancangan v2, membuat kerangka awal kode MVP pasca-bencana (klien MAGMA, mesin aturan, halaman warga, layar posko, lembar cetak, admin, webhook SMS) beserta tes | Anca |
| 10 Des 2026 | Anca | Claude | Membangun alur pra-bencana: model data RT/warga/petugas, worker pemantau MAGMA, antrean SMS berprioritas, absen warga, tugas jemput, pengingat dan eskalasi, mode simulasi, Mode Toa, tautan pantau BPBD, halaman data desa, beserta tes skenario | Anca |
| 10 Des 2026 | Anca | Claude | Membangun Pusat Kendali (peta Leaflet, grafik Chart.js, linimasa, papan tugas), API dasbor, log kejadian, demo otomatis simulasi, skrip jalankan.bat/jalankan.sh | Anca |
| 10 Des 2026 | Anca | Claude | Merombak Pusat Kendali menjadi berbasis peta Indonesia (semua gunung api, letusan, kajian gempa dari API MAGMA), API nasional, perbaikan jalankan.bat | Anca |
| 10 Des 2026 | Anca | Claude | Menerapkan rancangan PULIH di atas kode yang ada: Pantau Perubahan (riwayat versi + perbandingan per kata), pengumuman posko dan panel petugas, Kartu Rumah Saya, bot SMS INFO/POSKO/DAFTAR/BERHENTI dengan SMS berurutan, kabar perubahan ke pelanggan, mode offline (service worker), Lembar Posko dan Layar Posko baru, tes otomatis, README | Anca |
| 10 Des 2026 | Anca | Claude | Menyesuaikan versi paket agar bisa dipasang di Python 3.10, menguji ulang di Python 3.10 dan 3.13, pip-audit ulang | Anca |
| 11-12 Des 2026 | Anca | Claude | Uji dan perbaikan mode live: pengaman alamat API dan batas login 1x/jam, pesan galat server tersensor, skrip cek_magma, penggabungan VEN filter dan daftar VEN, rekomendasi tetap tampil bila satu sumber gagal | Anca |
| 12 Des 2026 | Anca | Claude | Menyatukan kode Anca ke repo tim: format dan lint ruff sesuai CI, konfigurasi pyproject, penggabungan catatan AI, PROGRES-ANCA.md | Anca |
| 12 Des 2026 | Codex (OpenAI) | Memindahkan dan merombak tampilan warga serta petugas; memperjelas microcopy tanpa mengubah isi resmi MAGMA atau fitur backend | Belum ditinjau |
| 13 Des 2026 | Anca | Claude | Pantau Perubahan di semua jalur: SMS memuat kalimat lama dan baru yang berubah, kotak "Yang berubah" di Lembar Posko, jejak kecepatan di panel petugas, migrasi kolom untuk database lama, verifikasi tanda tangan webhook SMSGate, CODEOWNERS, panduan uji lapangan, beserta tes | Anca |
| 13 Des 2026 | Anca | Claude | README: jalur informasi untuk pengungsi tanpa pulsa dan catatan bantuan operator | Anca |
| 13 Des 2026 | Anca | Claude | Konfigurasi deploy Render + Neon (render.yaml, penyesuaian alamat database dan alamat publik) beserta tes | Anca |
| 13 Des 2026 | Anca | Claude | Merapikan riwayat commit repo pribadi (commit besar dipecah per bagian, tanggal asli dipertahankan), security gate GitHub Actions, Dependabot, SECURITY.md | Anca |
| 13 Des 2026 | Anca | Claude | Penguatan keamanan: pesan galat publik, header keamanan, log audit login, tes keamanan, dokumen KEAMANAN.md, panduan dan konfigurasi server mini PC | Anca |
| 13 Des 2026 | Zulfan | Claude | Menyelaraskan panel petugas dengan desain warga Royan, mengembalikan disclaimer dan label mode contoh yang hilang, Bootstrap dan ikon disimpan di server sendiri (tanpa CDN), menggabungkan main terbaru | Tim |
| 13 Des 2026 | Zulfan | Claude | Memindahkan redesign (desain Royan dan penyelarasan panel petugas) ke repo baru, menyesuaikan dengan header keamanan, beserta tes | Zulfan |
