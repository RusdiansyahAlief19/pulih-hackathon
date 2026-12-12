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
