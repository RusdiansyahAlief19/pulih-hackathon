"""Data awal: satu desa demo berlabel FIKTIF dan akun admin dari .env.

Nomor HP demo sengaja TIDAK VALID (+6200000...), supaya tidak ada orang sungguhan yang menerima SMS
kalau gateway sudah tersambung. Ganti dengan nomor HP uji tim lewat halaman Data Desa.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.keamanan import hash_password
from app.models import RT, Admin, Desa, Dusun, Pelanggan, Petugas, Warga


def _nomor(n: int) -> str:
    return f"+6200000{n:05d}"


def seed(db: Session, s: Settings) -> None:
    email = s.admin_email.strip().lower()
    if email and s.admin_password and not db.scalar(select(Admin).where(Admin.email == email)):
        db.add(Admin(email=email, password_hash=hash_password(s.admin_password)))

    _pelanggan_uji(db)
    if db.scalar(select(Desa).where(Desa.slug == "desa-contoh")):
        db.commit()
        return

    desa = Desa(
        slug="desa-contoh",
        nama="Desa Contoh (fiktif)",
        kode_gunung="SMR",
        zona_waktu="Asia/Jakarta",
        nomor_sms="0812-0000-0000",
        fiktif=True,
    )
    db.add(desa)
    db.flush()

    posko = Petugas(desa_id=desa.id, jabatan="Posko Desa", nama="Sekdes", nomor=_nomor(100), uji=True)
    babinsa = Petugas(desa_id=desa.id, jabatan="Babinsa", nomor=_nomor(101), uji=True)
    db.add_all([posko, babinsa])

    # (krb, (lat, lon), [(kode RT, KK rentan, jumlah warga demo)]) per dusun.
    # Lokasi FIKTIF di lereng tenggara Semeru, sekitar 6-15 km dari kawah, hanya untuk peta demo.
    # Zona di desa fiktif diisi manual; di desa sungguhan, zona diisi dari endpoint my-location.
    rancangan = [
        (3, (-8.146, 112.958), [("RT01", 2, 18), ("RT02", 0, 12)]),
        (2, (-8.172, 112.983), [("RT03", 4, 20), ("RT04", 1, 15)]),
        (2, (-8.160, 113.005), [("RT05", 0, 14)]),
        (1, (-8.205, 113.012), [("RT06", 0, 10)]),
    ]
    nomor_warga = 1000
    for i, (krb, (lat, lon), daftar_rt) in enumerate(rancangan, start=1):
        dusun = Dusun(
            desa_id=desa.id,
            urutan=i,
            nama=f"Dusun {i}",
            kode=f"DUSUN{i}",
            krb=krb,
            lat=lat,
            lon=lon,
            krb_sumber="diisi manual (desa fiktif)",
            titik_kumpul=f"Balai Dusun {i}",
        )
        db.add(dusun)
        db.flush()
        kadus = Petugas(
            desa_id=desa.id, jabatan=f"Kadus {i}", nomor=_nomor(200 + i), dusun_id=dusun.id, cadangan=babinsa, uji=True
        )
        db.add(kadus)
        for kode, rentan, jumlah in daftar_rt:
            rt = RT(dusun_id=dusun.id, kode=kode, rentan_kk=rentan, titik_kumpul=f"Balai Dusun {i}")
            db.add(rt)
            db.flush()
            db.add(
                Petugas(
                    desa_id=desa.id,
                    jabatan=f"Ketua {kode}",
                    nomor=_nomor(300 + int(kode[2:])),
                    rt_id=rt.id,
                    cadangan=kadus,
                    uji=True,
                )
            )
            for j in range(1, jumlah + 1):
                nomor_warga += 1
                db.add(
                    Warga(
                        desa_id=desa.id,
                        rt_id=rt.id,
                        nomor=_nomor(nomor_warga),
                        nama=f"Warga {j:02d} {kode}",
                        uji=True,
                        sumber="impor",
                    )
                )
    db.commit()


def _pelanggan_uji(db: Session) -> None:
    """Tiga pelanggan SMS uji untuk G. Semeru (nomor demo tidak valid), supaya alur DAFTAR terlihat di demo."""
    if db.scalar(select(Pelanggan.id).limit(1)) is None:
        for n in (900, 901, 902):
            db.add(Pelanggan(nomor=_nomor(n), kode_gunung="SMR", uji=True))
