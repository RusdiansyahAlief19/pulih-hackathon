"""Bot SMS PULIH: perintah pengungsi, warga, dan petugas.

Perintah yang dikenali:
  INFO [SEMERU]         status gunung + rekomendasi PVMBG apa adanya (bisa beberapa SMS), jam terbit, sumber
  POSKO                 pengumuman posko terbaru (dengan sumber dan nama petugas)
  DAFTAR SEMERU         berlangganan: SMS otomatis saat status atau rekomendasi gunung berubah
  BERHENTI              berhenti berlangganan; nomor dihapus dari daftar pelanggan
  CEK [DUSUN2]          status gunung + tindakan resmi zona + kondisi dusun (warga desa)
  DAFTAR RT03 [nama]    warga desa mendaftar ke RT-nya untuk absen saat peringatan
  1 / 2                 jawaban absen warga: 1 = sudah mengungsi, 2 = perlu dijemput
  1 T12 / 2 T12 kendala / 3 T12    jawaban tugas petugas: selesai / butuh bantuan / tidak bisa

tangani_sms mengembalikan satu teks utuh; webhook memecahnya menjadi beberapa SMS berurutan (kabar.pecah_sms)
sehingga rekomendasi PVMBG tidak pernah dipotong. Setiap balasan info memuat sumber, waktu, dan disclaimer (8.1).
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aktivasi import balas_absen, balas_tugas, catat
from app.config import Settings
from app.kabar import cari_gunung, teks_info, teks_posko
from app.magma.client import MagmaClient, MagmaError
from app.models import RT, Desa, Dusun, Pelanggan, Petugas, Warga
from app.notifier import normalisasi_nomor
from app.pasca import DISCLAIMER, SUMBER_RESMI, Ringkasan, buat_ringkasan
from app.waktu import SINGKATAN, lokal_pendek

MAKS_KARAKTER = 306  # 2 segmen x 153 karakter (SMS bersambung)
BANTUAN = (
    "PULIH: ketik INFO SEMERU untuk status dan rekomendasi PVMBG, POSKO untuk pengumuman posko, "
    "DAFTAR SEMERU untuk kabar otomatis saat ada perubahan, BERHENTI untuk berhenti. "
    "Warga desa: CEK DUSUN2."
)


def parse_perintah(teks: str) -> tuple[str, str | None] | None:
    """'cek dusun2' -> ('CEK', 'DUSUN2'); 'CEK 2' -> ('CEK', 'DUSUN2'); 'cek' -> ('CEK', None)."""
    t = re.sub(r"\s+", " ", (teks or "").strip().upper())
    m = re.fullmatch(r"CEK(?: (?:DUSUN ?)?(\w+))?", t)
    if not m:
        return None
    kode = m.group(1)
    if kode and kode.isdigit():
        kode = f"DUSUN{kode}"
    return ("CEK", kode)


def _potong(teks: str, maks: int) -> str:
    return teks if len(teks) <= maks else teks[: maks - 1].rstrip() + "…"


def balasan_cek(r: Ringkasan, kode: str | None) -> str:
    zona = r.desa.zona_waktu
    tz = SINGKATAN.get(zona, "")
    kaki = f" Sumber: {SUMBER_RESMI}. {DISCLAIMER}"
    if r.gunung is None:
        kepala = "PULIH: status gunung belum bisa diambil dari MAGMA. Cek magma.esdm.go.id."
        return _potong(kepala, MAKS_KARAKTER - len(kaki)) + kaki

    lama = " (DATA LAMA)" if r.data_lama else ""
    gunung = (
        f"G.{r.gunung.nama} {r.gunung.label} sejak {r.gunung.berlaku_sejak:%d/%m}"
        f", dicek {lokal_pendek(r.gunung.fetched_at, zona)} {tz}{lama}."
    )
    target = next((d for d in r.dusun if d.dusun.kode.upper() == (kode or "")), None)
    if target is None:
        kode_list = " ".join(d.dusun.kode for d in r.dusun)
        badan = f"Ketik CEK diikuti kode dusun: {kode_list}."
    else:
        lap = target.laporan
        sumber_lap = f" ({lap.sumber_laporan} {lokal_pendek(lap.dilaporkan_pada, zona)})" if lap else ""
        badan = (
            f"{target.dusun.nama} ({target.label_krb}): {target.tindakan.teks if target.tindakan else '-'} "
            f"Kondisi lapangan: {target.kondisi_label}{sumber_lap}."
        )
    return f"{gunung} {badan}{kaki}"


def _cari_rt(db: Session, desa: Desa, kode_rt: str, kode_dusun: str | None) -> RT | str:
    q = select(RT).join(Dusun).where(Dusun.desa_id == desa.id, RT.kode == kode_rt)
    if kode_dusun:
        q = q.where(Dusun.kode == kode_dusun)
    cocok = db.scalars(q).all()
    if not cocok:
        return f"PULIH: {kode_rt} tidak ditemukan. Contoh: DAFTAR RT03 atau DAFTAR DUSUN2 RT03."
    if len(cocok) > 1:
        return f"PULIH: {kode_rt} ada di beberapa dusun. Ketik misalnya DAFTAR {cocok[0].dusun.kode} {kode_rt}."
    return cocok[0]


def tangani_sms(
    db: Session, s: Settings, client: MagmaClient, nomor: str, teks: str, now: datetime | None = None
) -> str:
    nomor = normalisasi_nomor(nomor)
    t = re.sub(r"\s+", " ", (teks or "").strip())
    besar = t.upper()
    warga = db.scalar(select(Warga).where(Warga.nomor == nomor))
    petugas = db.scalars(select(Petugas).where(Petugas.nomor == nomor, Petugas.aktif.is_(True))).all()
    desa = (
        (db.get(Desa, warga.desa_id) if warga else None)
        or (db.get(Desa, petugas[0].desa_id) if petugas else None)
        or db.scalars(select(Desa).order_by(Desa.id)).first()
    )
    if desa is None:
        return BANTUAN

    # Jawaban tugas petugas: "1 T12", "2 T12 motor tidak ada", "3 T12"
    m = re.fullmatch(r"([123])\s*T\s*(\d+)\s*(.*)", besar)
    if m and petugas:
        catatan = t[m.start(3) :] if m.group(3) else ""
        for p in petugas:
            balasan = balas_tugas(db, s, p, int(m.group(2)), m.group(1), catatan, now)
            if "tidak ditemukan" not in balasan:
                return balasan
        return balasan

    # Jawaban absen warga
    if besar in ("1", "2") and warga and warga.aktif:
        return balas_absen(db, s, warga, "aman" if besar == "1" else "jemput", now)

    perintah = parse_perintah(besar)
    if perintah:
        return balasan_cek(buat_ringkasan(db, client, desa), perintah[1])

    m = re.fullmatch(r"DAFTAR(?: (DUSUN ?\d+|DUSUN\w+))? (RT ?\d+)(?: (.+))?", besar)
    if m:
        kode_dusun = m.group(1).replace(" ", "") if m.group(1) else None
        kode_rt = "RT" + re.sub(r"\D", "", m.group(2)).zfill(2)
        rt = _cari_rt(db, desa, kode_rt, kode_dusun)
        if isinstance(rt, str):
            return rt
        nama = t[m.start(3) :][:60] if m.group(3) else None
        if warga is None:
            warga = Warga(desa_id=desa.id, rt_id=rt.id, nomor=nomor, nama=nama, sumber="sms")
            db.add(warga)
            catat(
                db, desa.id, "daftar", f"Warga baru mendaftar lewat SMS di {rt.kode} {rt.dusun.nama}", "info", now=now
            )
        else:
            warga.rt_id, warga.aktif = rt.id, True
            warga.nama = nama or warga.nama
        db.commit()
        return (
            f"PULIH: nomor Anda terdaftar di {rt.kode} {rt.dusun.nama}, {desa.nama}. "
            "Anda akan menerima SMS saat status gunung berubah. Ketik BERHENTI untuk berhenti."
        )

    m = re.fullmatch(r"INFO(?: (.+))?", besar)
    if m:
        kode = desa.kode_gunung
        if m.group(1):
            try:
                cocok = cari_gunung(client, m.group(1))
            except MagmaError:
                cocok = None
            if cocok is None:
                return f"PULIH: gunung {m.group(1)[:30]} tidak dikenal. Contoh: INFO SEMERU."
            kode = cocok[0]
        return teks_info(client, kode)

    if besar == "POSKO":
        return teks_posko(db, desa, now)

    m = re.fullmatch(r"DAFTAR (.+)", besar)
    if m:
        try:
            cocok = cari_gunung(client, m.group(1))
        except MagmaError:
            cocok = None
        if cocok is None:
            return (
                f"PULIH: gunung {m.group(1)[:30]} tidak dikenal. Contoh: DAFTAR SEMERU. "
                "Warga desa yang ingin terdaftar di RT: DAFTAR RT03."
            )
        kode, nama = cocok
        if db.scalar(select(Pelanggan).where(Pelanggan.nomor == nomor, Pelanggan.kode_gunung == kode)) is None:
            db.add(Pelanggan(nomor=nomor, kode_gunung=kode))
            catat(db, desa.id, "daftar", f"Pelanggan baru kabar G.{nama} lewat SMS", "info", now=now)
            db.commit()
        return (
            f"PULIH: Anda berlangganan kabar G.{nama}. SMS dikirim otomatis saat status atau rekomendasi "
            "PVMBG berubah. Ketik BERHENTI untuk berhenti; nomor Anda akan dihapus. Kondisi saat ini: "
            + teks_info(client, kode, judul=f"G.{nama} ({SUMBER_RESMI}):")
        )

    if besar == "BERHENTI":
        for p in db.scalars(select(Pelanggan).where(Pelanggan.nomor == nomor)):
            db.delete(p)
        if warga:
            warga.aktif = False
        db.commit()
        return "PULIH: Anda tidak akan menerima SMS lagi dan nomor Anda dihapus dari daftar pelanggan."

    return BANTUAN
