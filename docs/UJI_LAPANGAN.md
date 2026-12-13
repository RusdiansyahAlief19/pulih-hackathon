# Uji lapangan PULIH: SMS di HP Android dan data asli

Dua uji ini tidak bisa diwakili tes otomatis. Kerjakan sebelum merekam video. Semua perintah ditulis untuk
PowerShell di laptop Windows, dijalankan dari folder `pulih-hackathon`.

## 1. Uji SMS dengan SMSGate

Yang dibutuhkan: satu HP Android dengan kartu SIM aktif dan pulsa (HP gateway), satu HP lain untuk mengirim SMS
seperti pengungsi (HP penguji), kabel USB, dan laptop yang menjalankan PULIH.

### Pasang dan sambungkan

1. Di HP gateway, pasang SMSGate dari [rilis GitHub android-sms-gateway](https://github.com/capcom6/android-sms-gateway/releases)
   (Apache-2.0). Beri izin SMS.
2. Di tab **Home**, nyalakan **Local Server**. Catat alamat IP HP, port (bawaan 8080), username, dan password yang
   tampil di sana. Laptop dan HP gateway harus di Wi-Fi yang sama.
3. Isi `.env` di laptop (jangan pernah di-commit):

   ```
   SMSGATE_URL=http://<ip-hp-gateway>:8080
   SMSGATE_USER=<username dari SMSGate>
   SMSGATE_PASSWORD=<password dari SMSGate>
   SMS_WEBHOOK_TOKEN=<teks acak panjang, buat sendiri>
   ```

4. Di SMSGate, buka **Settings > Webhooks > Signing Key** dan isi dengan teks yang **sama persis** dengan
   `SMS_WEBHOOK_TOKEN`. PULIH memeriksa tanda tangan `X-Signature` dari SMSGate memakai kunci ini.
5. SMSGate hanya mau mengirim webhook lewat HTTPS, kecuali ke `127.0.0.1`. Cara paling mudah untuk demo: sambungkan
   HP gateway ke laptop dengan kabel USB (USB debugging aktif), lalu teruskan port laptop ke HP:

   ```powershell
   adb reverse tcp:8000 tcp:8000
   ```

   Sekarang alamat `http://127.0.0.1:8000` di HP gateway menuju PULIH di laptop.
6. Daftarkan webhook `sms:received` ke `http://127.0.0.1:8000/sms/masuk`. Alamat pendaftarannya untuk mode Local
   tertera di halaman Swagger SMSGate, `http://<ip-hp-gateway>:8080/docs` (login dengan username dan password
   yang sama). Isi JSON-nya: `{"url": "http://127.0.0.1:8000/sms/masuk", "event": "sms:received"}`.
7. Android membatasi 30 SMS per 30 menit per aplikasi. Untuk demo, naikkan batasnya:

   ```powershell
   adb shell settings put global sms_outgoing_check_max_count 1000
   ```

8. Jalankan PULIH (`jalankan.bat`). Agar SMS SIMULASI sampai ke HP penguji, daftarkan nomornya sebagai nomor uji:

   ```powershell
   .\.venv\Scripts\python.exe scripts\nomor_uji.py 0812xxxxxxxx
   ```

### Yang diuji

Kirim dari HP penguji ke nomor HP gateway. Centang kalau hasilnya sesuai.

- [ ] `INFO SEMERU`: balasan datang berurutan (1/n), (2/n), dan seterusnya. Gabungan semua bagian memuat
      rekomendasi PVMBG utuh sampai kalimat terakhir. Bagian pertama menyebut "MAGMA Indonesia, PVMBG"; bagian
      terakhir memuat waktu sinkron dan "PULIH bukan kanal peringatan resmi PVMBG."
- [ ] `POSKO`: balasan memuat pengumuman posko yang aktif, lengkap dengan sumber dan nama petugas. Kalau belum ada
      pengumuman, balasannya "belum ada pengumuman posko".
- [ ] `DAFTAR SEMERU`: balasan konfirmasi berlangganan.
- [ ] Simulasi perubahan: di panel petugas, **Pantau Perubahan**, ubah "radius 5 Km" menjadi "radius 3 Km", lalu
      simpan sebagai simulasi. HP penguji menerima SMS berawalan "SIMULASI-bukan data resmi" yang bagian pertamanya
      memuat `Sebelumnya: "...radius 5 Km..." Sekarang: "...radius 3 Km..."`. Baris jejak kecepatan di panel
      menunjukkan jumlah bagian "terkirim" dan jamnya. Tekan **Akhiri simulasi** sesudahnya.
- [ ] `BERHENTI`: balasan konfirmasi, dan nomor hilang dari daftar pelanggan.
- [ ] Huruf aneh atau terpotong: tidak ada. Catat merek HP dan operator untuk laporan.

Kalau balasan tidak datang: lihat jendela server. `401 token webhook salah` berarti Signing Key tidak sama dengan
`SMS_WEBHOOK_TOKEN`, atau jam HP dan laptop selisih lebih dari 5 menit. Tidak ada baris `POST /sms/masuk` sama
sekali berarti webhook belum terdaftar atau `adb reverse` belum jalan.

Cadangan kalau SMSGate gagal saat merekam: tunjukkan balasan bot lewat webhook di layar (perintah `curl` di
README), dan sebutkan terus terang bahwa itu cadangan.

## 2. Uji ujung ke ujung dengan data asli

Pakai `.env` dengan `MAGMA_MODE=live` dan `sigap.db` yang berisi token tersimpan. Sebelum mulai, buka
[magma.esdm.go.id](https://magma.esdm.go.id) di tab lain untuk mencocokkan status (Ketentuan 8.6).

| Tampilan | Alamat | Yang dicek | Hasil |
| --- | --- | --- | --- |
| Halaman Posko | `/d/desa-contoh` | Status sama dengan MAGMA, rekomendasi utuh, letusan terakhir, Kabar Resmi, sumber, waktu sinkron, disclaimer | Lolos 13/12/2026 10.02 WIB: Level III (Siaga), VEN 13/12 07.56 WIB, 3 Laporan Khusus |
| Lembar Posko | `/d/desa-contoh/cetak` | Rekomendasi 804 karakter tidak terpotong; kotak "Yang berubah" saat simulasi; jumlah halaman di pratinjau cetak | Lolos di layar 13/12 10.03 WIB (dengan simulasi). Jumlah halaman cetak belum dicek |
| Kartu Rumah Saya | `/d/desa-contoh/rumah` di HP | Pin lokasi, zona KRB dari my-location, jarak ke puncak, tidak ada kata "aman" | Belum |
| Mode offline | `/d/desa-contoh` di HP | Buka sekali saat online, matikan data, muat ulang: halaman tetap terbuka dengan banner merah "data terakhir diterima" | Belum |
| Pantau Perubahan | `/g/SMR/perubahan` | Simulasi menyorot hanya angka yang berubah, berlabel SIMULASI | Lolos di tes otomatis |
| Panel petugas | `/admin/desa/desa-contoh/perubahan` | Baris jejak kecepatan cocok dengan jumlah SMS | Lolos di tes otomatis |

Untuk membuka laptop dari HP di Wi-Fi yang sama, jalankan server dengan `--host 0.0.0.0` dan buka
`http://<ip-laptop>:8000`. Service worker (mode offline) hanya aktif di `localhost` atau HTTPS, jadi uji offline di
HP butuh HTTPS (misalnya Caddy di repo, atau tunnel) atau `adb reverse tcp:8000 tcp:8000` lalu buka
`http://localhost:8000` di HP.
