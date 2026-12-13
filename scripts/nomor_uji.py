"""Daftarkan nomor HP tim sebagai pelanggan UJI, supaya SMS SIMULASI Pantau Perubahan sampai ke HP itu.

Pakai:  python scripts/nomor_uji.py 081234567890 [KODE_GUNUNG]      (bawaan gunung: SMR)
        python scripts/nomor_uji.py --hapus 081234567890

Nomor yang mendaftar sendiri lewat SMS DAFTAR adalah pelanggan biasa: ia menerima kabar resmi, tidak menerima
SIMULASI. Skrip ini menandai nomor sebagai uji (menerima keduanya). Dipakai untuk latihan dan video demo saja.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal, engine, siapkan_skema  # noqa: E402
from app.models import Pelanggan  # noqa: E402
from app.notifier import normalisasi_nomor  # noqa: E402


def main(argv: list[str]) -> int:
    hapus = "--hapus" in argv
    argv = [a for a in argv if a != "--hapus"]
    if not argv:
        print(__doc__)
        return 1
    nomor = normalisasi_nomor(argv[0])
    kode = (argv[1] if len(argv) > 1 else "SMR").upper()
    if not nomor.startswith("+") or len(nomor) < 10:
        print(f"Nomor tidak dikenali: {argv[0]}")
        return 1
    siapkan_skema(engine)
    with SessionLocal() as db:
        p = db.scalars(select(Pelanggan).where(Pelanggan.nomor == nomor, Pelanggan.kode_gunung == kode)).first()
        if hapus:
            if p is not None:
                db.delete(p)
            db.commit()
            print(f"{nomor} dihapus dari pelanggan {kode}.")
            return 0
        if p is None:
            p = Pelanggan(nomor=nomor, kode_gunung=kode, uji=True)
            db.add(p)
        p.uji = True
        db.commit()
    print(f"{nomor} sekarang pelanggan UJI untuk {kode}: menerima kabar resmi dan SMS SIMULASI.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
