"""Membuat file .env untuk mencoba SIGAP Desa di komputer sendiri (sekali saja).

Kunci rahasia dibuat acak. Kata sandi admin ditampilkan di layar dan tersimpan di .env (jangan di-commit).
"""

import secrets
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
CONTOH = ROOT / ".env.example"


def baca_nilai(teks: str, kunci: str) -> str:
    for baris in teks.splitlines():
        if baris.startswith(kunci + "="):
            return baris.split("=", 1)[1].strip()
    return ""


def main() -> None:
    if ENV.exists():
        teks = ENV.read_text(encoding="utf-8")
        print("File .env sudah ada, dipakai apa adanya.")
        print(f"  Admin   : {baca_nilai(teks, 'ADMIN_EMAIL')}")
        print("  Sandi   : lihat ADMIN_PASSWORD di file .env")
        return
    from cryptography.fernet import Fernet

    sandi = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
    isi = {
        "SECRET_KEY": secrets.token_urlsafe(48),
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ADMIN_EMAIL": "admin@sigap.local",
        "ADMIN_PASSWORD": sandi,
        "SMS_WEBHOOK_TOKEN": secrets.token_urlsafe(24),
        "MAGMA_MODE": "contoh",
        "WORKER_EMBEDDED": "true",
    }
    baris = []
    for b in CONTOH.read_text(encoding="utf-8").splitlines():
        kunci = b.split("=", 1)[0] if "=" in b and not b.startswith("#") else None
        baris.append(f"{kunci}={isi[kunci]}" if kunci in isi else b)
    ENV.write_text("\n".join(baris) + "\n", encoding="utf-8")
    garis = "=" * 56
    print(garis)
    print(" File .env dibuat. Simpan data masuk admin berikut:")
    print(f"   Email : {isi['ADMIN_EMAIL']}")
    print(f"   Sandi : {sandi}")
    print(" (tersimpan juga di file .env, baris ADMIN_PASSWORD)")
    print(garis)


if __name__ == "__main__":
    sys.exit(main())
