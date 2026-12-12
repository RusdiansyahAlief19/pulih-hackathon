"""Inti alur peringatan: aktivasi -> SMS per zona -> absen warga -> tugas jemput -> pengingat -> eskalasi.

Aturan yang dijaga:
- Level dan label hanya dibaca dari MAGMA (atau dipilih admin di mode SIMULASI yang berlabel jelas).
- SIMULASI tidak pernah mengirim ke warga atau petugas sungguhan: hanya ke nomor bertanda uji.
- Tidak ada tugas yang menyuruh orang masuk dusun yang dilaporkan tidak bisa diakses: tugas itu dialihkan ke posko.
- Petugas selalu bisa membalas "tidak bisa", dan tugas langsung pindah ke cadangan.
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aturan import tindakan_resmi
from app.config import Settings
from app.models import RT, Absen, Aktivasi, Desa, Dusun, Kejadian, Petugas, Tugas, Warga, utcnow
from app.notifier import antre
from app.pesan import isi_tugas_jemput, isi_tugas_siaga, sms_pengingat, sms_peringatan, sms_tugas
from app.waktu import as_utc

PRIORITAS_KRB = {3: 1, 2: 2, 1: 3}


def catat(
    db: Session,
    desa_id: int,
    jenis: str,
    teks: str,
    tingkat: str = "info",
    aktivasi_id: int | None = None,
    now: datetime | None = None,
) -> None:
    db.add(
        Kejadian(
            desa_id=desa_id,
            aktivasi_id=aktivasi_id,
            jenis=jenis,
            tingkat=tingkat,
            teks=teks[:300],
            waktu=now or utcnow(),
        )
    )


def _prioritas_warga(dusun: Dusun, rt: RT) -> int:
    dasar = PRIORITAS_KRB.get(dusun.krb or 0, 4)
    return dasar * 10 + (0 if rt.rentan_kk else 1)


def aktivasi_terbuka(db: Session, desa: Desa) -> Aktivasi | None:
    return db.scalars(
        select(Aktivasi)
        .where(Aktivasi.desa_id == desa.id, Aktivasi.ditutup_pada.is_(None))
        .order_by(Aktivasi.id.desc())
    ).first()


def _kirim_tugas(db: Session, t: Tugas, desa: Desa, simulasi: bool) -> None:
    prio = 1 if t.prioritas == "segera" else 3
    for teks in sms_tugas(t, desa.zona_waktu, simulasi):
        antre(db, "sms", t.petugas.nomor, teks, prio, simulasi, t.aktivasi_id)
    if t.petugas.ntfy_topik:
        antre(
            db, "ntfy", t.petugas.ntfy_topik, sms_tugas(t, desa.zona_waktu, simulasi)[0], prio, simulasi, t.aktivasi_id
        )


def _buat_tugas(
    db: Session,
    s: Settings,
    akt: Aktivasi,
    p: Petugas,
    jenis: str,
    isi: str,
    prioritas: str,
    now: datetime,
    rt: RT | None = None,
    induk: Tugas | None = None,
) -> Tugas:
    t = Tugas(
        aktivasi_id=akt.id,
        petugas_id=p.id,
        petugas=p,
        jenis=jenis,
        rt_id=rt.id if rt else None,
        isi=isi,
        prioritas=prioritas,
        batas=now + timedelta(minutes=s.tugas_menit),
        induk_id=induk.id if induk else None,
        dibuat_pada=now,
    )
    db.add(t)
    db.flush()
    _kirim_tugas(db, t, akt.desa, akt.simulasi)
    return t


def _boleh_dihubungi(obj, simulasi: bool) -> bool:
    return obj.aktif and (obj.uji or not simulasi)


def jalankan_aktivasi(
    db: Session,
    s: Settings,
    desa: Desa,
    *,
    level: int,
    label: str,
    level_sebelum: int | None,
    nama_gunung: str,
    berlaku: date | None,
    simulasi: bool,
    oleh: str,
    now: datetime | None = None,
) -> Aktivasi:
    now = now or utcnow()
    for lama in db.scalars(select(Aktivasi).where(Aktivasi.desa_id == desa.id, Aktivasi.ditutup_pada.is_(None))):
        lama.ditutup_pada = now
    naik = level_sebelum is None or level > level_sebelum
    akt = Aktivasi(
        desa_id=desa.id,
        desa=desa,
        level=level,
        level_sebelum=level_sebelum,
        label=label,
        simulasi=simulasi,
        minta_absen=naik and level >= 3,
        dibuat_oleh=oleh,
        dibuat_pada=now,
    )
    if akt.minta_absen:
        akt.batas_absen = now + timedelta(minutes=s.absen_menit)
    db.add(akt)
    db.flush()

    # 1) SMS ke warga, KRB tertinggi dan RT dengan kelompok rentan lebih dulu.
    n_warga = 0
    for dusun in desa.dusun:
        tindakan = tindakan_resmi(level, dusun.krb)
        for rt in dusun.rt:
            prio = _prioritas_warga(dusun, rt)
            teks = sms_peringatan(akt, nama_gunung, dusun, rt, tindakan, berlaku)
            for w in rt.warga:
                if not _boleh_dihubungi(w, simulasi):
                    continue
                antre(db, "sms", w.nomor, teks, prio, simulasi, akt.id)
                n_warga += 1
                if akt.minta_absen:
                    db.add(Absen(aktivasi_id=akt.id, warga_id=w.id))

    awal = "SIMULASI: " if simulasi else ""
    arah = "naik ke" if naik else "turun ke"
    catat(
        db,
        desa.id,
        "aktivasi",
        f"{awal}Status {arah} {label}. SMS per zona diantrekan ke {n_warga} warga.",
        "bahaya" if naik and level >= 3 else "peringatan",
        akt.id,
        now,
    )

    # 2) Tugas siaga ke petugas berwilayah (Kadus, Ketua RT).
    if akt.minta_absen:
        for p in db.scalars(select(Petugas).where(Petugas.desa_id == desa.id)):
            if not _boleh_dihubungi(p, simulasi) or (p.rt_id is None and p.dusun_id is None):
                continue
            dusun = p.rt.dusun if p.rt else p.dusun
            tindakan = tindakan_resmi(level, dusun.krb) if dusun else None
            prioritas = "segera" if dusun and (dusun.krb or 0) >= 2 else "penting"
            _buat_tugas(db, s, akt, p, "siaga", isi_tugas_siaga(dusun, p.rt, tindakan, label), prioritas, now, p.rt)
    db.commit()
    return akt


# ---------- absen warga ----------
def _petugas_untuk(db: Session, desa: Desa, rt: RT, simulasi: bool) -> Petugas | None:
    """Ketua RT -> Kadus -> Posko. Dusun yang dilaporkan tidak bisa diakses langsung ke Posko."""
    tidak_bisa = rt.dusun.laporan and rt.dusun.laporan[0].kondisi == "tidak_bisa_diakses"
    calon = (
        []
        if tidak_bisa
        else [
            select(Petugas).where(Petugas.desa_id == desa.id, Petugas.rt_id == rt.id),
            select(Petugas).where(Petugas.desa_id == desa.id, Petugas.dusun_id == rt.dusun_id, Petugas.rt_id.is_(None)),
        ]
    )
    calon.append(select(Petugas).where(Petugas.desa_id == desa.id, Petugas.jabatan.ilike("posko%")))
    for q in calon:
        for p in db.scalars(q):
            if _boleh_dihubungi(p, simulasi):
                return p
    return None


def balas_absen(db: Session, s: Settings, warga: Warga, status: str, now: datetime | None = None) -> str:
    now = now or utcnow()
    absen = db.scalars(
        select(Absen)
        .join(Aktivasi)
        .where(Absen.warga_id == warga.id, Aktivasi.ditutup_pada.is_(None))
        .order_by(Absen.id.desc())
    ).first()
    if absen is None:
        return "PULIH: tidak ada peringatan aktif yang perlu dijawab. Ketik CEK untuk info terbaru."
    absen.status = status
    absen.dibalas_pada = now
    akt = absen.aktivasi
    siapa = f"{warga.nama or warga.nomor[-4:]} ({warga.rt.kode} {warga.rt.dusun.nama})"
    if status == "aman":
        catat(db, akt.desa_id, "aman", f"{siapa} tercatat aman", "baik", akt.id, now)
        db.commit()
        return "PULIH: terima kasih, Anda tercatat SUDAH MENGUNGSI. Tetap ikuti arahan petugas."
    p = _petugas_untuk(db, akt.desa, warga.rt, akt.simulasi)
    if p:
        isi = isi_tugas_jemput(warga.rt, [(warga.nama, warga.nomor, "jemput")])
        if p.rt_id != warga.rt_id:
            isi += " Bila dusun tidak bisa diakses, koordinasikan dengan BPBD/SAR, jangan masuk sendiri."
        _buat_tugas(db, s, akt, p, "jemput", isi, "segera", now, warga.rt)
    tujuan = p.jabatan if p else "posko desa"
    catat(db, akt.desa_id, "jemput", f"{siapa} MINTA JEMPUT, diteruskan ke {tujuan}", "bahaya", akt.id, now)
    db.commit()
    return f"PULIH: permintaan jemput diteruskan ke {tujuan}. Tetap di tempat Anda sekarang dan siapkan HP."


def buat_tugas_jemput(db: Session, s: Settings, akt: Aktivasi, now: datetime | None = None) -> int:
    """Setelah batas absen lewat: daftar warga yang belum membalas dikirim ke petugas per RT."""
    now = now or utcnow()
    if not akt.minta_absen or akt.jemput_dibuat or akt.batas_absen is None or now < as_utc(akt.batas_absen):
        return 0
    per_rt: dict[int, list[Absen]] = defaultdict(list)
    for a in akt.absen:
        if a.status == "belum":
            per_rt[a.warga.rt_id].append(a)
    n = 0
    for daftar in per_rt.values():
        rt = daftar[0].warga.rt
        p = _petugas_untuk(db, akt.desa, rt, akt.simulasi)
        if p is None:
            continue
        isi = isi_tugas_jemput(rt, [(a.warga.nama, a.warga.nomor, "belum") for a in daftar])
        if p.rt_id != rt.id:
            isi += " Bila dusun tidak bisa diakses, koordinasikan dengan BPBD/SAR, jangan masuk sendiri."
        _buat_tugas(db, s, akt, p, "jemput", isi, "segera", now, rt)
        catat(
            db,
            akt.desa_id,
            "jemput_dibuat",
            f"{len(daftar)} warga {rt.kode} belum membalas, daftar dikirim ke {p.jabatan}",
            "peringatan",
            akt.id,
            now,
        )
        n += 1
    akt.jemput_dibuat = True
    db.commit()
    return n


# ---------- tugas petugas ----------
def eskalasi(db: Session, s: Settings, t: Tugas, now: datetime, alasan: str) -> Tugas | None:
    t.dieskalasi = True
    c = t.petugas.cadangan
    if c is None or not _boleh_dihubungi(c, t.aktivasi.simulasi):
        return None
    isi = f"Pengganti {t.petugas.jabatan} ({alasan}). {t.isi}"
    baru = _buat_tugas(db, s, t.aktivasi, c, t.jenis, isi, t.prioritas, now, t.rt, induk=t)
    catat(
        db,
        t.aktivasi.desa_id,
        "eskalasi",
        f"T{t.id} {t.petugas.jabatan} {alasan}, dialihkan ke {c.jabatan} (T{baru.id})",
        "peringatan",
        t.aktivasi_id,
        now,
    )
    return baru


def proses_tugas(db: Session, s: Settings, now: datetime | None = None) -> None:
    now = now or utcnow()
    terbuka = db.scalars(
        select(Tugas).join(Aktivasi).where(Tugas.status == "terkirim", Aktivasi.ditutup_pada.is_(None))
    ).all()
    for t in terbuka:
        mulai, batas = as_utc(t.dibuat_pada), as_utc(t.batas)
        if now >= batas:
            t.status = "lewat_batas"
            eskalasi(db, s, t, now, "lewat batas waktu")
        elif not t.diingatkan and now >= mulai + (batas - mulai) / 2:
            t.diingatkan = True
            antre(
                db,
                "sms",
                t.petugas.nomor,
                sms_pengingat(t, t.aktivasi.desa.zona_waktu),
                2,
                t.aktivasi.simulasi,
                t.aktivasi_id,
            )
            catat(
                db,
                t.aktivasi.desa_id,
                "pengingat",
                f"Pengingat dikirim ke {t.petugas.jabatan} (T{t.id})",
                "info",
                t.aktivasi_id,
                now,
            )
    for akt in db.scalars(select(Aktivasi).where(Aktivasi.ditutup_pada.is_(None))):
        buat_tugas_jemput(db, s, akt, now)
    db.commit()


def balas_tugas(
    db: Session, s: Settings, p: Petugas, tugas_id: int, kode: str, catatan: str, now: datetime | None = None
) -> str:
    now = now or utcnow()
    t = db.get(Tugas, tugas_id)
    if t is None or t.petugas_id != p.id:
        return f"PULIH: tugas T{tugas_id} tidak ditemukan untuk nomor ini."
    if t.status in ("selesai", "tidak_bisa"):
        return f"PULIH: T{tugas_id} sudah tercatat {t.status.replace('_', ' ')}."
    t.catatan = (catatan.strip() or None) and catatan.strip()[:200]
    if kode == "1":
        t.status, t.selesai_pada, t.ditandai_oleh = "selesai", now, f"{p.jabatan} (SMS)"
        balasan = f"PULIH: T{tugas_id} tercatat SELESAI. Terima kasih."
        catat(
            db,
            t.aktivasi.desa_id,
            "tugas_selesai",
            f"{p.jabatan} menyelesaikan T{tugas_id} ({t.jenis})",
            "baik",
            t.aktivasi_id,
            now,
        )
    elif kode == "2":
        t.status = "butuh_bantuan"
        balasan = f"PULIH: permintaan bantuan T{tugas_id} diteruskan ke posko."
        catat(
            db,
            t.aktivasi.desa_id,
            "tugas_bantuan",
            f"{p.jabatan} BUTUH BANTUAN (T{tugas_id}): {t.catatan or '-'}",
            "bahaya",
            t.aktivasi_id,
            now,
        )
    else:
        t.status = "tidak_bisa"
        baru = eskalasi(db, s, t, now, "tidak bisa")
        balasan = (
            f"PULIH: T{tugas_id} dialihkan ke {baru.petugas.jabatan}. Utamakan keselamatan Anda."
            if baru
            else f"PULIH: T{tugas_id} dicatat tidak bisa. Posko akan mengatur pengganti."
        )
    db.commit()
    return balasan


def tandai_posko(db: Session, t: Tugas, admin: str, now: datetime | None = None) -> None:
    t.status = "selesai"
    t.selesai_pada = now or utcnow()
    t.ditandai_oleh = f"Posko: {admin} (dilaporkan via HT/telepon)"
    catat(
        db,
        t.aktivasi.desa_id,
        "tugas_selesai",
        f"T{t.id} {t.petugas.jabatan} ditandai selesai dari posko oleh {admin}",
        "baik",
        t.aktivasi_id,
        t.selesai_pada,
    )
    db.commit()


# ---------- ringkasan untuk dashboard ----------
URUTAN_STATUS = {"butuh_bantuan": 0, "lewat_batas": 1, "tidak_bisa": 2, "terkirim": 3, "selesai": 9}
URUTAN_PRIORITAS = {"segera": 0, "penting": 1, "biasa": 2}


def urut_urgensi(tugas: list[Tugas]) -> list[Tugas]:
    return sorted(
        tugas,
        key=lambda t: (
            URUTAN_STATUS.get(t.status, 5),
            URUTAN_PRIORITAS.get(t.prioritas, 3),
            0 if t.jenis == "jemput" else 1,
            as_utc(t.batas),
        ),
    )


@dataclass
class HitungAbsen:
    total: int = 0
    aman: int = 0
    jemput: int = 0
    belum: int = 0


def ringkasan_absen(akt: Aktivasi) -> dict[tuple[str, str], HitungAbsen]:
    hasil: dict[tuple[str, str], HitungAbsen] = {}
    for d in akt.desa.dusun:
        for rt in d.rt:
            hasil[(d.nama, rt.kode)] = HitungAbsen()
    for a in akt.absen:
        h = hasil.setdefault((a.warga.rt.dusun.nama, a.warga.rt.kode), HitungAbsen())
        h.total += 1
        setattr(h, a.status, getattr(h, a.status) + 1)
    return hasil


# ---------- demo otomatis (hanya SIMULASI) ----------
BANTUAN_DEMO = [
    "motor pick-up untuk lansia tidak ada",
    "jalan ke titik kumpul tertutup pohon tumbang",
    "2 warga lansia perlu tandu",
]


def jalankan_autopilot(db: Session, s: Settings, now: datetime | None = None, rng: random.Random | None = None) -> int:
    """Membuat balasan warga dan petugas UJI secara bertahap, supaya latihan terlihat berjalan.
    Tidak pernah dipakai untuk aktivasi sungguhan (dari MAGMA)."""
    now = now or utcnow()
    rng = rng or random.Random()  # noqa: S311 - hanya untuk demo simulasi, bukan keamanan
    n = 0
    for akt in db.scalars(
        select(Aktivasi).where(
            Aktivasi.ditutup_pada.is_(None), Aktivasi.simulasi.is_(True), Aktivasi.autopilot.is_(True)
        )
    ):
        belum = [a for a in akt.absen if a.status == "belum" and a.warga.uji]
        if belum:
            k = max(1, round(len(belum) * 0.12))
            for a in rng.sample(belum, min(k, len(belum))):
                balas_absen(db, s, a.warga, "jemput" if rng.random() < 0.1 else "aman", now)
                n += 1
        ada_bantuan = any(t.status == "butuh_bantuan" for t in akt.tugas)
        for t in [t for t in akt.tugas if t.status == "terkirim" and t.petugas.uji]:
            r = rng.random()
            if not ada_bantuan and t.jenis == "siaga" and r < 0.08:
                balas_tugas(db, s, t.petugas, t.id, "2", rng.choice(BANTUAN_DEMO), now)
                ada_bantuan = True
                n += 1
            elif r < (0.25 if t.jenis == "jemput" else 0.12):
                balas_tugas(db, s, t.petugas, t.id, "1", "", now)
                n += 1
    db.commit()
    return n
