"""Pantau Perubahan: riwayat versi status dan rekomendasi PVMBG, dan perbandingan per kata.

Garis merah (Ketentuan Teknis 8.3): teks tidak diringkas, ditafsirkan, atau diubah. Yang disorot hanya
bagian teks asli yang berbeda antara dua versi. Versi SIMULASI selalu berlabel dan bisa ditutup.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from datetime import datetime

from markupsafe import Markup, escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Perubahan, utcnow
from app.waktu import as_utc

_TOKEN = re.compile(r"\w+|[^\w\s]|\s+", re.UNICODE)


def _norm(teks: str) -> str:
    return re.sub(r"\s+", " ", (teks or "").strip())


def bandingkan(lama: str, baru: str) -> tuple[Markup, Markup, int]:
    """Kembalikan (lama_html, baru_html, jumlah_kata_berubah). Kata yang hilang dibungkus <del>, yang baru <ins>."""
    a, b = _TOKEN.findall(lama or ""), _TOKEN.findall(baru or "")
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    kiri, kanan, berubah = [], [], 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        ta, tb = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op == "equal":
            kiri.append(escape(ta))
            kanan.append(escape(tb))
            continue
        berubah += max(sum(1 for t in a[i1:i2] if t.strip()), sum(1 for t in b[j1:j2] if t.strip()))
        if ta.strip():
            kiri.append(Markup("<del>{}</del>").format(ta))
        else:
            kiri.append(escape(ta))
        if tb.strip():
            kanan.append(Markup("<ins>{}</ins>").format(tb))
        else:
            kanan.append(escape(tb))
    return Markup("").join(kiri), Markup("").join(kanan), berubah


_BATAS_KALIMAT = re.compile(r"(?<=[.!?])\s+|\s*\n+\s*")


def pecah_kalimat(teks: str) -> list[str]:
    """Potong teks per kalimat apa adanya. Penomoran ("1.") dan inisial ("G.") digabung dengan lanjutannya."""
    hasil: list[str] = []
    for bagian in _BATAS_KALIMAT.split((teks or "").strip()):
        bagian = bagian.strip()
        if not bagian:
            continue
        if hasil and (re.fullmatch(r"\w{1,3}\.", hasil[-1]) or re.search(r"\s[A-Z]\.$", hasil[-1])):
            hasil[-1] = f"{hasil[-1]} {bagian}"
        else:
            hasil.append(bagian)
    return hasil


@dataclass
class PasanganKalimat:
    """Satu kalimat yang berubah, dikutip utuh dari versi lama dan baru. None = kalimat itu tidak ada di versi tsb."""

    lama: str | None
    baru: str | None


def kalimat_berubah(lama: str, baru: str) -> list[PasanganKalimat]:
    """Pasangan kalimat yang berbeda antara dua versi, urut sesuai teks. Kalimat yang sama tidak ikut."""
    a, b = pecah_kalimat(lama), pecah_kalimat(baru)
    sm = difflib.SequenceMatcher(None, [_norm(x) for x in a], [_norm(x) for x in b], autojunk=False)
    hasil: list[PasanganKalimat] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        kiri, kanan = a[i1:i2], b[j1:j2]
        for k in range(max(len(kiri), len(kanan))):
            hasil.append(PasanganKalimat(kiri[k] if k < len(kiri) else None, kanan[k] if k < len(kanan) else None))
    return hasil


def kutipan(lama: str, baru: str, konteks: int = 4, maks_kata: int = 14) -> tuple[str, str]:
    """Potongan kata asli di sekitar bagian yang berbeda, untuk SMS. Kata yang dilewati ditandai "..."

    Tidak ada kata yang diganti atau ditambah. Kalau bagian yang berbeda terlalu panjang, kalimat dikutip utuh.
    """
    ka, kb = lama.split(), baru.split()
    awal = 0
    while awal < min(len(ka), len(kb)) and ka[awal] == kb[awal]:
        awal += 1
    akhir = 0
    while akhir < min(len(ka), len(kb)) - awal and ka[-1 - akhir] == kb[-1 - akhir]:
        akhir += 1

    def potong(kata: list[str]) -> str:
        dari, sampai = max(0, awal - konteks), min(len(kata), len(kata) - akhir + konteks)
        if sampai - dari > maks_kata:
            return " ".join(kata)
        return ("..." if dari > 0 else "") + " ".join(kata[dari:sampai]) + ("..." if sampai < len(kata) else "")

    return potong(ka), potong(kb)


def terakhir(db: Session, kode: str, jenis: str, termasuk_simulasi: bool = False) -> Perubahan | None:
    q = select(Perubahan).where(Perubahan.kode_gunung == kode, Perubahan.jenis == jenis, Perubahan.ditutup.is_(False))
    if not termasuk_simulasi:
        q = q.where(Perubahan.simulasi.is_(False))
    return db.scalars(q.order_by(Perubahan.id.desc()).limit(1)).first()


def catat_versi(
    db: Session,
    *,
    kode: str,
    nama: str,
    jenis: str,
    teks: str,
    sumber: str,
    level: int | None,
    terbit: datetime | None = None,
    url: str | None = None,
    now: datetime | None = None,
    simulasi: bool = False,
    oleh: str = "MAGMA",
) -> Perubahan | None:
    """Simpan versi baru kalau teksnya berbeda dari versi resmi terakhir. Kembalikan versi baru atau None."""
    if not _norm(teks):
        return None
    sebelum = terakhir(db, kode, jenis)
    if sebelum is not None and _norm(sebelum.teks) == _norm(teks) and not simulasi:
        return None
    p = Perubahan(
        kode_gunung=kode,
        nama_gunung=nama,
        jenis=jenis,
        teks=teks,
        sumber=sumber,
        level=level,
        terbit=terbit,
        url=url,
        awal=sebelum is None and not simulasi,
        simulasi=simulasi,
        dibuat_oleh=oleh,
        diambil_pada=now or utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def sebelumnya(db: Session, p: Perubahan) -> Perubahan | None:
    """Versi tampil sebelum p dengan jenis yang sama (versi simulasi dibandingkan dengan versi resmi)."""
    q = select(Perubahan).where(
        Perubahan.kode_gunung == p.kode_gunung,
        Perubahan.jenis == p.jenis,
        Perubahan.id < p.id,
        Perubahan.ditutup.is_(False),
    )
    if not p.simulasi:
        q = q.where(Perubahan.simulasi.is_(False))
    return db.scalars(q.order_by(Perubahan.id.desc()).limit(1)).first()


@dataclass
class Butir:
    p: Perubahan
    lama: Perubahan | None
    lama_html: Markup | None
    baru_html: Markup
    kata_berubah: int


def riwayat(db: Session, kode: str, batas: int = 20) -> list[Butir]:
    daftar = db.scalars(
        select(Perubahan)
        .where(Perubahan.kode_gunung == kode, Perubahan.ditutup.is_(False))
        .order_by(Perubahan.id.desc())
        .limit(batas)
    ).all()
    hasil = []
    for p in daftar:
        lama = None if p.awal else sebelumnya(db, p)
        if lama is None:
            hasil.append(Butir(p, None, None, escape(p.teks), 0))
        else:
            kiri, kanan, n = bandingkan(lama.teks, p.teks)
            hasil.append(Butir(p, lama, kiri, kanan, n))
    return hasil


def perubahan_terbaru(db: Session, kode: str) -> Perubahan | None:
    """Perubahan sungguhan (bukan versi awal) terbaru yang masih tampil, termasuk simulasi yang berjalan."""
    return db.scalars(
        select(Perubahan)
        .where(Perubahan.kode_gunung == kode, Perubahan.awal.is_(False), Perubahan.ditutup.is_(False))
        .order_by(Perubahan.id.desc())
        .limit(1)
    ).first()


def akhiri_simulasi(db: Session, kode: str) -> int:
    n = 0
    for p in db.scalars(
        select(Perubahan).where(
            Perubahan.kode_gunung == kode, Perubahan.simulasi.is_(True), Perubahan.ditutup.is_(False)
        )
    ):
        p.ditutup = True
        n += 1
    return n


@dataclass
class Jejak:
    """Waktu yang benar-benar tercatat untuk satu perubahan: terbit di MAGMA, tercatat PULIH, dan status SMS."""

    terbit: datetime | None
    tercatat: datetime
    nomor: int
    bagian: int
    per_status: dict[str, int]
    terkirim_terakhir: datetime | None

    @property
    def menit_tercatat(self) -> int | None:
        if self.terbit is None:
            return None
        return max(0, round((as_utc(self.tercatat) - as_utc(self.terbit)).total_seconds() / 60))

    @property
    def menit_terkirim(self) -> int | None:
        if self.terkirim_terakhir is None:
            return None
        return max(0, round((as_utc(self.terkirim_terakhir) - as_utc(self.tercatat)).total_seconds() / 60))


def jejak(db: Session, p: Perubahan) -> Jejak:
    from app.models import Pesan

    pesan = db.scalars(select(Pesan).where(Pesan.perubahan_id == p.id, Pesan.kanal == "sms")).all()
    per_status: dict[str, int] = {}
    for m in pesan:
        per_status[m.status] = per_status.get(m.status, 0) + 1
    waktu = [m.dikirim_pada for m in pesan if m.status == "terkirim" and m.dikirim_pada]
    return Jejak(
        terbit=p.terbit,
        tercatat=p.diambil_pada,
        nomor=len({m.tujuan for m in pesan}),
        bagian=len(pesan),
        per_status=per_status,
        terkirim_terakhir=max((as_utc(w) for w in waktu), default=None),
    )
