"""Pengumuman resmi posko: logistik, kesehatan, kepulangan per desa/dusun, dan umum.

Bukan data PVMBG. Setiap pengumuman wajib mencantumkan sumber (mis. surat BPBD/Pemkab) dan nama petugas.
Keputusan kepulangan hanya datang dari pengumuman ini; sistem tidak pernah menyimpulkannya sendiri.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Desa, Dusun, Pengumuman, utcnow
from app.waktu import as_utc

KATEGORI = {"kepulangan": "Kepulangan", "logistik": "Logistik", "kesehatan": "Kesehatan", "umum": "Umum"}
URUTAN = {"kepulangan": 0, "kesehatan": 1, "logistik": 2, "umum": 3}
LABEL_SUMBER = "Pengumuman posko, bukan dari PVMBG"
BELUM_ADA_KEPULANGAN = "Belum ada pengumuman kepulangan untuk desa Anda. Ikuti arahan petugas."


class PengumumanTidakValid(ValueError):
    pass


def aktif(db: Session, desa: Desa, now: datetime | None = None) -> list[Pengumuman]:
    now = now or utcnow()
    daftar = db.scalars(
        select(Pengumuman)
        .where(
            Pengumuman.desa_id == desa.id,
            Pengumuman.dicabut.is_(False),
            or_(Pengumuman.berlaku_sampai.is_(None), Pengumuman.berlaku_sampai > now),
        )
        .order_by(Pengumuman.id.desc())
    ).all()
    # SQLite tidak menyimpan zona: saring ulang dengan as_utc supaya perbandingan benar.
    daftar = [p for p in daftar if p.berlaku_sampai is None or as_utc(p.berlaku_sampai) > as_utc(now)]
    return sorted(daftar, key=lambda p: (URUTAN.get(p.kategori, 9), -p.id))


def kepulangan_untuk(db: Session, desa: Desa, dusun_id: int | None, now: datetime | None = None) -> list[Pengumuman]:
    """Pengumuman kepulangan yang berlaku untuk dusun ini (khusus dusun dulu, lalu seluruh desa)."""
    semua = [p for p in aktif(db, desa, now) if p.kategori == "kepulangan"]
    khusus = [p for p in semua if dusun_id is not None and p.dusun_id == dusun_id]
    umum = [p for p in semua if p.dusun_id is None]
    return khusus + umum


def buat(
    db: Session,
    desa: Desa,
    *,
    kategori: str,
    isi: str,
    sumber: str,
    petugas: str,
    dusun_id: str | int | None,
    berlaku_sampai: str,
    simulasi: bool,
    oleh: str,
    now: datetime | None = None,
) -> Pengumuman:
    now = now or utcnow()
    isi, sumber, petugas = (isi or "").strip(), (sumber or "").strip(), (petugas or "").strip()
    if kategori not in KATEGORI:
        raise PengumumanTidakValid("Pilih kategori pengumuman.")
    if not 10 <= len(isi) <= 600:
        raise PengumumanTidakValid("Isi pengumuman 10 sampai 600 karakter.")
    if not 3 <= len(sumber) <= 200:
        raise PengumumanTidakValid("Tulis sumber pengumuman, misalnya nomor surat BPBD atau Pemkab.")
    if not 2 <= len(petugas) <= 80:
        raise PengumumanTidakValid("Tulis nama petugas yang bertanggung jawab.")
    dusun = None
    if dusun_id not in (None, "", "0", 0):
        try:
            dusun = db.get(Dusun, int(dusun_id))
        except (TypeError, ValueError):
            dusun = None
        if dusun is None or dusun.desa_id != desa.id:
            raise PengumumanTidakValid("Dusun tidak ditemukan.")
    sampai = None
    if berlaku_sampai:
        try:
            sampai = datetime.fromisoformat(berlaku_sampai).replace(tzinfo=ZoneInfo(desa.zona_waktu))
        except ValueError as e:
            raise PengumumanTidakValid("Format masa berlaku tidak dikenali.") from e
        if as_utc(sampai) <= now or as_utc(sampai) > now + timedelta(days=90):
            raise PengumumanTidakValid("Masa berlaku harus di masa depan dan paling lama 90 hari.")
    p = Pengumuman(
        desa_id=desa.id,
        kategori=kategori,
        dusun_id=dusun.id if dusun else None,
        isi=isi,
        sumber=sumber,
        petugas=petugas,
        berlaku_sampai=sampai,
        simulasi=simulasi,
        dibuat_oleh=oleh,
        dibuat_pada=now,
    )
    db.add(p)
    db.flush()
    return p


def label(p: Pengumuman) -> str:
    teks = KATEGORI.get(p.kategori, p.kategori)
    if p.kategori == "kepulangan":
        teks += f", {p.dusun.nama}" if p.dusun else ", seluruh desa"
    return teks
