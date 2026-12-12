"""Worker: memantau MAGMA, memproses tugas (pengingat, eskalasi, jemput), dan mengirim antrean pesan.

Jalankan terpisah: `python -m app.worker` (hanya SATU salinan, supaya jadwal tidak dobel).
Untuk pengembangan lokal bisa di dalam proses web dengan WORKER_EMBEDDED=true.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aktivasi import catat, jalankan_aktivasi, jalankan_autopilot, proses_tugas
from app.config import Settings, get_settings
from app.db import Base, SessionLocal, engine
from app.kabar import gunung_diikuti, pantau_gunung
from app.magma.client import MagmaClient, MagmaError
from app.models import Desa, Petugas, StatusTerakhir, utcnow
from app.notifier import antre, kirim_antrean
from app.pesan import kaki
from app.waktu import as_utc, lokal_pendek

log = logging.getLogger("sigap.worker")


def cek_magma(db: Session, s: Settings, client: MagmaClient, now: datetime | None = None) -> list[int]:
    """Bandingkan level tiap gunung dengan yang terakhir diproses. Kembalikan id aktivasi baru."""
    now = now or utcnow()
    hasil = []
    semua_desa = db.scalars(select(Desa)).all()
    for kode in sorted({d.kode_gunung for d in semua_desa}):
        try:
            g = client.status_gunung(kode)
            ven = client.ven_terbaru(kode)
        except MagmaError as e:
            log.warning("MAGMA %s: %s", kode, e)
            continue
        if g.stale:  # data cache lama tidak boleh memicu aktivasi
            continue
        st = db.get(StatusTerakhir, kode)
        if st is None:  # pertama kali melihat gunung ini: catat saja, jangan memicu peringatan
            db.add(StatusTerakhir(kode_gunung=kode, level=g.level, ven_id=ven["id"] if ven else None, diperbarui=now))
            db.commit()
            continue
        if g.level != st.level:
            for desa in [d for d in semua_desa if d.kode_gunung == kode]:
                akt = jalankan_aktivasi(
                    db,
                    s,
                    desa,
                    level=g.level,
                    label=g.label,
                    level_sebelum=st.level,
                    nama_gunung=g.nama,
                    berlaku=g.berlaku_sejak,
                    simulasi=False,
                    oleh="MAGMA",
                    now=now,
                )
                hasil.append(akt.id)
            st.level = g.level
        if ven and ven["id"] != st.ven_id:
            st.ven_id = ven["id"]
            waktu = datetime.fromisoformat(ven["iso_datetime"].replace("Z", "+00:00"))
            for desa in [d for d in semua_desa if d.kode_gunung == kode]:
                catat(
                    db,
                    desa.id,
                    "letusan",
                    f"Info letusan G.{g.nama} {lokal_pendek(waktu, desa.zona_waktu)} "
                    f"({ven.get('tingkat_aktivitas', g.label)}), sumber MAGMA Indonesia, PVMBG",
                    "bahaya",
                    now=now,
                )
                teks = (
                    f"PULIH: info letusan G.{g.nama} {lokal_pendek(waktu, desa.zona_waktu)}, "
                    f"{ven.get('tingkat_aktivitas', g.label)}. Rekomendasi terbaru ada di Halaman Posko."
                    + kaki(waktu.date())
                )
                for p in db.scalars(
                    select(Petugas).where(
                        Petugas.desa_id == desa.id, Petugas.aktif.is_(True), Petugas.jabatan.ilike("posko%")
                    )
                ):
                    antre(db, "sms", p.nomor, teks, 2)
        st.diperbarui = now
        db.commit()
    # PULIH: riwayat versi status dan rekomendasi untuk Pantau Perubahan, lalu kabari pelanggan SMS.
    for kode in gunung_diikuti(db):
        try:
            pantau_gunung(db, s, client, kode, now)
        except MagmaError as e:
            log.warning("Pantau perubahan %s: %s", kode, e)
            db.rollback()
    return hasil


_terakhir_cek: datetime | None = None


def tick(db: Session, s: Settings, now: datetime | None = None) -> None:
    global _terakhir_cek
    now = now or utcnow()
    if _terakhir_cek is None or (now - as_utc(_terakhir_cek)).total_seconds() >= s.poll_seconds:
        cek_magma(db, s, MagmaClient(s, db), now)
        _terakhir_cek = now
    jalankan_autopilot(db, s, now)
    proses_tugas(db, s, now)
    kirim_antrean(db, s, now)


def jalan_terus(berhenti: threading.Event | None = None, jeda: float = 5.0) -> None:
    s = get_settings()
    log.info("Worker PULIH mulai (mode MAGMA: %s, polling %ss)", s.magma_mode, s.poll_seconds)
    while not (berhenti and berhenti.is_set()):
        try:
            with SessionLocal() as db:
                tick(db, s)
        except Exception:  # worker tidak boleh mati karena satu kesalahan
            log.exception("tick gagal")
        time.sleep(jeda)


if __name__ == "__main__":
    from app.seed import seed

    logging.basicConfig(level=logging.INFO)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db, get_settings())
    jalan_terus()
