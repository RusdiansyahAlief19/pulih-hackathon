"""Teks kabar PULIH (SMS INFO / POSKO, notifikasi) dan penyebaran perubahan ke pelanggan.

- Rekomendasi PVMBG tidak pernah dipotong atau diringkas: pesan panjang dipecah menjadi beberapa SMS
  berurutan bertanda (1/3), (2/3), (3/3).
- SMS pertama menyebut sumber; SMS terakhir memuat sumber, waktu sinkron, dan disclaimer (Ketentuan 8.1).
- Perubahan SIMULASI hanya dikirim ke nomor uji, diawali "SIMULASI-bukan data resmi".
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.magma.client import MagmaClient, MagmaError
from app.models import Desa, Pelanggan, Perubahan, Warga, utcnow
from app.notifier import antre
from app.pasca import DISCLAIMER, SUMBER_RESMI
from app.pengumuman import LABEL_SUMBER, aktif, label
from app.perubahan import bandingkan, catat_versi, kalimat_berubah, kutipan, sebelumnya
from app.waktu import SINGKATAN, lokal_pendek

log = logging.getLogger("sigap.kabar")

MAKS_BAGIAN = 300  # per SMS (2 segmen GSM, sisakan ruang untuk penanda (1/3))
PREFIX_SIMULASI = "SIMULASI-bukan data resmi. "


def pecah_sms(teks: str, maks: int = MAKS_BAGIAN) -> list[str]:
    """Pecah teks menjadi beberapa SMS tanpa membuang satu kata pun. Penanda (i/n) di depan tiap bagian."""
    teks = teks.strip()
    if len(teks) <= maks:
        return [teks]
    kata = re.findall(r"\S+\s*", teks)
    for lebar_penanda in (7, 9):  # "(1/9) " atau "(10/12) "
        ruang = maks - lebar_penanda
        bagian, cur = [], ""
        for k in kata:
            while len(k) > ruang:  # kata sangat panjang (mis. URL): pecah paksa
                if cur:
                    bagian.append(cur)
                    cur = ""
                bagian.append(k[:ruang])
                k = k[ruang:]
            if len(cur) + len(k.rstrip()) > ruang:
                bagian.append(cur)
                cur = ""
            cur += k
        if cur.strip():
            bagian.append(cur)
        if len(bagian) < 10 or lebar_penanda == 9:
            n = len(bagian)
            return [f"({i}/{n}) {b.strip()}" for i, b in enumerate(bagian, 1)]
    return [teks]


def _kunci(nama: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", nama.upper().replace("GUNUNG", "").replace("G.", ""))


def cari_gunung(client: MagmaClient, teks: str) -> tuple[str, str] | None:
    """'SEMERU' / 'smr' / 'anak krakatau' -> ('SMR', 'Semeru'). None kalau tidak dikenal."""
    k = _kunci(teks)
    if not k:
        return None
    daftar, _ = client.daftar_gunung()
    for g in daftar:
        if k == str(g.get("ga_code", "")).upper() or k == _kunci(g.get("ga_nama_gapi", "")):
            return g["ga_code"], g["ga_nama_gapi"]
    return None


def kaki(fetched_at: datetime | None, zona: str) -> str:
    sinkron = f", disinkron {lokal_pendek(fetched_at, zona)} {SINGKATAN.get(zona, '')}" if fetched_at else ""
    return f" Sumber: {SUMBER_RESMI}{sinkron}. {DISCLAIMER}"


def teks_info(client: MagmaClient, kode: str, judul: str | None = None) -> str:
    """Satu teks INFO lengkap (belum dipecah): status, rekomendasi apa adanya, jam terbit, sumber, disclaimer."""
    try:
        g = client.status_gunung(kode)
    except MagmaError:
        return f"PULIH: status gunung belum bisa diambil dari MAGMA. Cek magma.esdm.go.id. {DISCLAIMER}"
    tz = SINGKATAN.get(g.zona_waktu, "")
    kepala = judul or f"PULIH INFO G.{g.nama} ({SUMBER_RESMI}):"
    sejak = f" sejak {g.berlaku_sejak:%d/%m/%Y}" if g.berlaku_sejak else ""
    lama = f" DATA LAMA, terakhir diperbarui {lokal_pendek(g.fetched_at, g.zona_waktu)} {tz}." if g.stale else ""
    try:
        r = client.rekomendasi_terbaru(kode, g.zona_waktu)
    except MagmaError:
        r = None
    if r:
        terbit = f", terbit {lokal_pendek(r.terbit, g.zona_waktu)} {tz}" if r.terbit else ""
        rekom = f" Rekomendasi PVMBG ({r.jenis}{terbit}): {r.teks.strip()}"
    else:
        rekom = " Rekomendasi PVMBG belum tersedia di MAGMA."
    return f"{kepala} {g.label}{sejak}.{lama}{rekom}{kaki(g.fetched_at, g.zona_waktu)}"


def teks_posko(db: Session, desa: Desa, now: datetime | None = None) -> str:
    daftar = aktif(db, desa, now)[:3]
    if not daftar:
        return (
            f"PULIH POSKO {desa.nama}: belum ada pengumuman posko. Ikuti arahan petugas. "
            f"Ketik INFO untuk status gunung dari {SUMBER_RESMI}."
        )
    isi = []
    for p in daftar:
        sim = "SIMULASI. " if p.simulasi else ""
        isi.append(
            f"[{label(p)}] {sim}{p.isi.strip()} (Sumber: {p.sumber}; petugas {p.petugas}, "
            f"{lokal_pendek(p.dibuat_pada, desa.zona_waktu)} {SINGKATAN.get(desa.zona_waktu, '')})"
        )
    return f"PULIH POSKO {desa.nama}: " + " ".join(isi) + f" {LABEL_SUMBER}."


MAKS_PASANGAN = 3


def teks_kalimat_berubah(lama: str, baru: str, maks: int = MAKS_PASANGAN) -> str:
    """Kalimat yang berubah, dikutip dari teks asli kedua versi. Tanpa tafsiran: hanya kata PVMBG sendiri."""
    pasangan = kalimat_berubah(lama, baru)
    if not pasangan:
        return ""
    isi = []
    for k in pasangan[:maks]:
        if k.lama and k.baru:
            a, b = kutipan(k.lama, k.baru)
            isi.append(f'Sebelumnya: "{a}" Sekarang: "{b}"')
        elif k.lama:
            isi.append(f'Kalimat yang tidak ada lagi: "{k.lama}"')
        else:
            isi.append(f'Kalimat baru: "{k.baru}"')
    sisa = len(pasangan) - maks
    lagi = f" Dan {sisa} kalimat lain berubah, lihat teks lengkap." if sisa > 0 else ""
    return " ".join(isi) + lagi + " "


def topik_ntfy(kode: str) -> str:
    return f"pulih-{kode.lower()}"


def gunung_diikuti(db: Session) -> list[str]:
    kode = {d.kode_gunung for d in db.scalars(select(Desa))}
    kode |= set(db.scalars(select(Pelanggan.kode_gunung)).all())
    return sorted(kode)


def kabari_perubahan(db: Session, s: Settings, client: MagmaClient, p: Perubahan, now: datetime | None = None) -> int:
    """Antrekan SMS ke pelanggan gunung ini (+ ntfy dan log kejadian). Kembalikan jumlah nomor yang dikabari."""
    now = now or utcnow()
    lama = sebelumnya(db, p)
    url = f"{s.public_base_url.rstrip('/')}/g/{p.kode_gunung}/perubahan"
    awal = PREFIX_SIMULASI if p.simulasi else ""
    if p.jenis == "status":
        judul = (
            f"{awal}PULIH: Status G.{p.nama_gunung} berubah"
            f"{' dari ' + lama.teks if lama else ''} menjadi ({SUMBER_RESMI}):"
        )
        teks = teks_info(client, p.kode_gunung, judul=judul)
    else:
        zona = "Asia/Jakarta"
        try:
            zona = client.status_gunung(p.kode_gunung).zona_waktu
        except MagmaError:
            pass
        terbit = f", terbit {lokal_pendek(p.terbit, zona)} {SINGKATAN.get(zona, '')}" if p.terbit else ""
        teks = (
            f"{awal}PULIH: Rekomendasi PVMBG untuk G.{p.nama_gunung} berubah ({SUMBER_RESMI}). "
            f"{teks_kalimat_berubah(lama.teks, p.teks) if lama else ''}"
            f"Teks lengkap terbaru ({p.sumber}{terbit}): {p.teks.strip()} Bandingkan dengan versi sebelumnya: {url}"
            f"{kaki(p.diambil_pada, zona)}"
        )

    q = select(Pelanggan).where(Pelanggan.kode_gunung == p.kode_gunung)
    if p.simulasi:
        q = q.where(Pelanggan.uji.is_(True))
    nomor = {x.nomor for x in db.scalars(q)}
    if p.jenis == "status" and not p.simulasi:
        # Warga desa di gunung ini sudah menerima SMS peringatan per zona dari aktivasi; jangan dobel.
        desa_ids = [d.id for d in db.scalars(select(Desa).where(Desa.kode_gunung == p.kode_gunung))]
        if desa_ids:
            nomor -= set(db.scalars(select(Warga.nomor).where(Warga.desa_id.in_(desa_ids), Warga.aktif.is_(True))))
    bagian = pecah_sms(teks)
    for n in sorted(nomor):
        for b in bagian:
            antre(db, "sms", n, b, prioritas=2, simulasi=p.simulasi, perubahan_id=p.id)
    if s.ntfy_url and not p.simulasi:
        apa = "Status" if p.jenis == "status" else "Rekomendasi PVMBG"
        antre(
            db,
            "ntfy",
            topik_ntfy(p.kode_gunung),
            f"{apa} G.{p.nama_gunung} berubah. Lihat perubahannya: {url}. Sumber: {SUMBER_RESMI}. {DISCLAIMER}",
            2,
        )

    from app.aktivasi import catat  # hindari impor melingkar

    rincian = ""
    if p.jenis == "rekomendasi" and lama:
        rincian = f", {bandingkan(lama.teks, p.teks)[2]} kata berbeda"
    apa = f"Status menjadi {p.teks}" if p.jenis == "status" else f"Rekomendasi PVMBG berubah{rincian}"
    for desa in db.scalars(select(Desa).where(Desa.kode_gunung == p.kode_gunung)):
        catat(
            db,
            desa.id,
            "perubahan",
            f"{'SIMULASI: ' if p.simulasi else ''}G.{p.nama_gunung}: {apa}. Dikabarkan ke {len(nomor)} pelanggan SMS.",
            "peringatan",
            now=now,
        )
    return len(nomor)


def pantau_gunung(
    db: Session, s: Settings, client: MagmaClient, kode: str, now: datetime | None = None
) -> list[Perubahan]:
    """Simpan versi status/rekomendasi yang berubah, lalu kabari pelanggan. Data lama tidak dicatat (aturan 8.4)."""
    now = now or utcnow()
    g = client.status_gunung(kode)
    if g.stale:
        return []
    baru = []
    p = catat_versi(
        db, kode=kode, nama=g.nama, jenis="status", teks=g.label, sumber="volcano-list", level=g.level, now=now
    )
    if p:
        baru.append(p)
    r = client.rekomendasi_terbaru(kode, g.zona_waktu)
    if r:
        p = catat_versi(
            db,
            kode=kode,
            nama=g.nama,
            jenis="rekomendasi",
            teks=r.teks,
            sumber=r.jenis,
            level=g.level,
            terbit=r.terbit,
            url=r.url,
            now=now,
        )
        if p:
            baru.append(p)
    for p in baru:
        if not p.awal:
            kabari_perubahan(db, s, client, p, now)
    db.commit()
    return baru
