"""Cek koneksi ke API MAGMA memakai kunci di .env. Tidak pernah menampilkan kunci atau token.

Pakai:  python scripts/cek_magma.py [KODE_GUNUNG]      (bawaan: gunung desa pertama, atau SMR)
Windows: klik dua kali cek_magma.bat

Login memakai token yang sama dengan aplikasi (disimpan terenkripsi di database), jadi menjalankan skrip ini
tidak menambah jumlah login selama token masih berlaku.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.magma.client import MagmaClient  # noqa: E402
from app.models import Desa, Perubahan, Snapshot  # noqa: E402

OK, GAGAL = "[OK]   ", "[GAGAL]"


def langkah(judul: str, fungsi):
    try:
        hasil = fungsi()
        print(f"{OK} {judul}: {hasil}")
        return True
    except Exception as e:  # noqa: BLE001 - tampilkan apa pun penyebabnya, apa adanya
        print(f"{GAGAL} {judul}: {type(e).__name__}: {e}")
        return False


def main() -> int:
    s = get_settings()
    print("Cek koneksi API MAGMA")
    print(f"  MAGMA_MODE       = {s.magma_mode}")
    print(f"  MAGMA_BASE_URL   = {s.magma_base_url}")
    for nama, nilai in (
        ("MAGMA_APP_ID", s.magma_app_id),
        ("MAGMA_SECRET_KEY", s.magma_secret_key),
        ("FERNET_KEY", s.fernet_key),
    ):
        print(f"  {nama:<16} = {'terisi' if nilai else 'KOSONG'}")
    if s.magma_mode != "live":
        print("\nMAGMA_MODE masih 'contoh'. Ubah menjadi MAGMA_MODE=live di .env, lalu jalankan lagi.")
        return 1
    if not (s.magma_app_id and s.magma_secret_key and s.fernet_key):
        print("\nIsi MAGMA_APP_ID, MAGMA_SECRET_KEY (dan FERNET_KEY) di .env dulu.")
        return 1

    # Pengaman 1: alamat harus server API, bukan halaman dokumentasi.
    u = urlparse(s.magma_base_url)
    if u.scheme != "https" or not u.netloc or "postman" in u.netloc or "documenter" in u.netloc:
        print("\nMAGMA_BASE_URL harus alamat server API (https://...), bukan halaman dokumentasi Postman.")
        print("Buka dokumentasi Postman lomba, klik endpoint 'Login Stakeholder', lalu salin bagian URL")
        print("SEBELUM '/api/login/stakeholder'. Contoh bentuknya: https://nama-server.go.id")
        return 1
    if s.magma_base_url.rstrip("/").endswith("/api"):
        print("\nMAGMA_BASE_URL jangan diakhiri '/api' (aplikasi menambahkan '/api/...' sendiri).")
        return 1

    # Pengaman 2: uji alamat lewat endpoint publik (tanpa kunci) sebelum mengirim app_id/secret_key.
    try:
        r = httpx.get(
            s.magma_base_url.rstrip("/") + "/api/public/geohazard/my-location",
            params={"lat": -8.108, "lng": 112.92},
            timeout=15,
        )
        cocok = r.status_code == 200 and isinstance(r.json(), dict) and "success" in r.json()
    except (httpx.HTTPError, ValueError) as e:
        print(f"\n{GAGAL} Server {s.magma_base_url} tidak bisa dihubungi: {type(e).__name__}: {e}")
        print("Cek koneksi internet dan MAGMA_BASE_URL. Kunci belum dikirim ke mana pun.")
        return 2
    if not cocok:
        print(f"\n{GAGAL} {s.magma_base_url} bukan server API MAGMA (endpoint publik menjawab {r.status_code}).")
        print("Kunci TIDAK dikirim. Periksa lagi MAGMA_BASE_URL di dokumentasi Postman.")
        return 2
    print(f"\n{OK} Server API ditemukan di {s.magma_base_url}")

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        contoh = db.scalar(select(func.count()).select_from(Snapshot).where(Snapshot.mode == "contoh")) or 0
        riwayat = db.scalar(select(func.count()).select_from(Perubahan)) or 0
        if contoh and riwayat:
            print(
                "\nPERINGATAN: database ini pernah dipakai di mode contoh. Riwayat Pantau Perubahan berisi teks contoh,"
            )
            print("sehingga versi asli pertama akan terlihat seperti 'perubahan'. Tutup aplikasi, hapus sigap.db,")
            print("lalu jalankan jalankan.bat sekali (bukan berkali-kali: setiap database baru berarti login baru).\n")

        desa = db.scalar(select(Desa).limit(1))
        kode = (sys.argv[1] if len(sys.argv) > 1 else (desa.kode_gunung if desa else "SMR")).upper()
        c = MagmaClient(s, db)
        print()
        if not langkah("Login + daftar gunung", lambda: f"{len(c.daftar_gunung()[0])} gunung api"):
            print(
                "\nPeriksa kunci di .env. Login (berhasil maupun gagal) dibatasi 1 permintaan per jam per kredensial,"
            )
            print("jadi jalankan lagi paling cepat 1 jam setelah percobaan ini.")
            return 2
        try:
            g = c.status_gunung(kode)
        except Exception as e:  # noqa: BLE001
            print(f"{GAGAL} Status {kode}: {e}")
            return 2
        langkah(
            f"Status {kode}",
            lambda: f"{g.label}, berlaku sejak {g.berlaku_sejak:%d/%m/%Y}" if g.berlaku_sejak else g.label,
        )

        def cek_var():
            v = c.var_terbaru(kode)
            if not v:
                return "kosong"
            lap = v.get("laporan_terakhir") or {}
            return (
                f"noticenumber {lap.get('noticenumber')}, rekomendasi {'ada' if lap.get('rekomendasi') else 'kosong'}"
            )

        def cek_filter():
            from datetime import datetime, timedelta, timezone

            kemarin = datetime.now(timezone.utc).date() - timedelta(days=1)  # server: end_date sebelum hari ini (UTC)
            params = {"code": kode, "start_date": str(kemarin - timedelta(days=29)), "end_date": str(kemarin)}
            return f"{len(c._get('/api/v2/volcano/ven/filter', params).get('data', []))} data"

        langkah("Laporan VAR", cek_var)
        langkah("VEN filter (riwayat 30 hari sampai kemarin)", cek_filter)
        langkah("Daftar VEN umum", lambda: f"{len(c.letusan_terkini())} letusan terbaru se-Indonesia")
        langkah(
            "Rekomendasi terbaru",
            lambda: (lambda r: f"{r.jenis}, terbit {r.terbit}, {len(r.teks)} karakter" if r else "belum ada")(
                c.rekomendasi_terbaru(kode, g.zona_waktu)
            ),
        )
        langkah(
            "Letusan terakhir (VEN)",
            lambda: (lambda v: v.get("local_datetime") if v else "tidak ada 30 hari terakhir")(c.ven_terbaru(kode)),
        )
        langkah("Kabar resmi (Laporan Khusus)", lambda: f"{len(c.laporan_khusus(kode))} laporan")
        if g.lat is not None:
            langkah(
                "Zona KRB titik kawah (my-location)",
                lambda: (lambda z: f"{z[1]}, KRB {(z[0] or {}).get('volcano', {}).get('indga', '-')}")(
                    c.zona_titik(float(g.lat), float(g.lon))
                ),
            )
        print(f"\nCocokkan status di atas dengan https://magma.esdm.go.id (Gunung {g.nama}).")
        print("Kalau berbeda, jangan dipakai untuk penjurian; laporkan isi layar ini ke tim.")
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
