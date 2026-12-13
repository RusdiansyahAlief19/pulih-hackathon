# Kebijakan keamanan

## Melaporkan kerentanan

Jangan buat issue publik. Gunakan **Security → Report a vulnerability** di halaman repo ini.
Sertakan langkah mengulang dan dampaknya. Kami membalas paling lambat 3 hari kerja.

## Gerbang keamanan

Setiap push ke `main` dan setiap pull request menjalankan workflow `Security gate`:

| Pemeriksaan | Alat | Menggagalkan bila |
| --- | --- | --- |
| Rahasia di seluruh riwayat git | gitleaks | ada kunci atau token |
| Kerentanan dependensi | pip-audit | paket punya kerentanan yang diketahui |
| Analisis kode Python | bandit | temuan tingkat sedang ke atas |
| Analisis alur data | CodeQL (Python, JavaScript) | analisis gagal dijalankan; temuan tampil di tab Security |
| Dependensi baru di PR | dependency-review | kerentanan tingkat sedang ke atas |

Job `Gerbang keamanan` merangkum semuanya dan dipakai sebagai syarat di aturan cabang `main`.

## Penanganan rahasia

- Kredensial MAGMA, kunci Fernet, dan kata sandi admin hanya berada di variabel lingkungan server (`.env` tidak ikut git).
- Token MAGMA disimpan terenkripsi (Fernet).
- Login admin memakai hash Argon2, token CSRF, dan pembatas percobaan.
- Webhook SMS menolak kiriman tanpa token atau tanda tangan HMAC yang sah.
