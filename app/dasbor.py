"""Data untuk Pusat Kendali (dashboard langsung). Satu fungsi murni-ish yang menyusun JSON dari database."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.aktivasi import aktivasi_terbuka, urut_urgensi
from app.aturan import LABEL_KRB, tindakan_resmi
from app.magma.client import MagmaClient, MagmaError
from app.models import Desa, Kejadian, Pesan, Warga, utcnow
from app.pasca import KONDISI
from app.waktu import as_utc, lokal, lokal_pendek


def _iso(dt: datetime | None) -> str | None:
    return as_utc(dt).isoformat() if dt else None


def data_dasbor(db: Session, client: MagmaClient, desa: Desa, kejadian_setelah: int = 0) -> dict:
    zona = desa.zona_waktu
    now = utcnow()

    gunung = rekom = None
    try:
        g = client.status_gunung(desa.kode_gunung)
        gunung = {
            "nama": g.nama,
            "kode": g.kode,
            "level": g.level,
            "label": g.label,
            "berlaku": g.berlaku_sejak.strftime("%d/%m/%Y") if g.berlaku_sejak else None,
            "diambil": _iso(g.fetched_at),
            "diambil_lokal": lokal(g.fetched_at, zona),
            "stale": g.stale,
            "lat": g.lat,
            "lon": g.lon,
        }
        r = client.rekomendasi_terbaru(desa.kode_gunung, g.zona_waktu)
        if r:
            rekom = {"teks": r.teks, "jenis": r.jenis, "terbit": lokal(r.terbit, zona), "url": r.url}
    except MagmaError as e:
        gunung = {"galat": str(e)}

    akt = aktivasi_terbuka(db, desa)
    absen_per_warga = {a.warga_id: a for a in akt.absen} if akt else {}

    dusun = []
    for d in desa.dusun:
        lap = d.laporan[0] if d.laporan else None
        level = akt.level if akt else (gunung or {}).get("level")
        t = tindakan_resmi(level, d.krb) if level else None
        rts, tot = [], {"total": 0, "aman": 0, "jemput": 0, "belum": 0}
        for rt in d.rt:
            h = {"total": 0, "aman": 0, "jemput": 0, "belum": 0}
            for w in rt.warga:
                a = absen_per_warga.get(w.id)
                if a:
                    h["total"] += 1
                    h[a.status] += 1
            for k in tot:
                tot[k] += h[k]
            rts.append({"kode": rt.kode, "rentan_kk": rt.rentan_kk, "warga": sum(1 for w in rt.warga if w.aktif), **h})
        dusun.append(
            {
                "id": d.id,
                "nama": d.nama,
                "kode": d.kode,
                "krb": d.krb,
                "krb_label": LABEL_KRB.get(d.krb),
                "lat": d.lat,
                "lon": d.lon,
                "titik_kumpul": d.titik_kumpul,
                "tindakan": t.teks if t else None,
                "dilarang": bool(t and t.dilarang_beraktivitas),
                "kondisi": lap.kondisi if lap else "belum_dicek",
                "kondisi_label": KONDISI[lap.kondisi] if lap else KONDISI["belum_dicek"],
                "laporan": (
                    {"sumber": lap.sumber_laporan, "waktu": lokal(lap.dilaporkan_pada, zona), "catatan": lap.catatan}
                    if lap
                    else None
                ),
                "warga": sum(r["warga"] for r in rts),
                "absen": tot,
                "rt": rts,
            }
        )

    kpi = {
        "warga": db.scalar(
            select(func.count()).select_from(Warga).where(Warga.desa_id == desa.id, Warga.aktif.is_(True))
        )
        or 0,
        "total": 0,
        "aman": 0,
        "jemput": 0,
        "belum": 0,
        "tugas": 0,
        "tugas_selesai": 0,
        "tugas_bantuan": 0,
        "tugas_terlambat": 0,
        "antre": db.scalar(select(func.count()).select_from(Pesan).where(Pesan.status == "antre")) or 0,
    }
    kurva, tugas, info_akt = [], [], None
    if akt:
        for d in dusun:
            for k in ("total", "aman", "jemput", "belum"):
                kpi[k] += d["absen"][k]
        # Kurva kumulatif balasan sejak aktivasi, per menit.
        mulai = as_utc(akt.dibuat_pada)
        balasan = sorted((as_utc(a.dibalas_pada), a.status) for a in akt.absen if a.dibalas_pada)
        aman = jemput = 0
        kurva.append({"t": _iso(mulai), "menit": 0, "aman": 0, "jemput": 0})
        for waktu, status in balasan:
            aman += status == "aman"
            jemput += status == "jemput"
            kurva.append(
                {
                    "t": _iso(waktu),
                    "menit": round((waktu - mulai).total_seconds() / 60, 2),
                    "aman": aman,
                    "jemput": jemput,
                }
            )
        for t in urut_urgensi(akt.tugas):
            kpi["tugas"] += 1
            kpi["tugas_selesai"] += t.status == "selesai"
            kpi["tugas_bantuan"] += t.status == "butuh_bantuan"
            kpi["tugas_terlambat"] += t.status in ("lewat_batas", "tidak_bisa")
            tugas.append(
                {
                    "id": t.id,
                    "jabatan": t.petugas.jabatan,
                    "jenis": t.jenis,
                    "prioritas": t.prioritas,
                    "status": t.status,
                    "rt": t.rt.kode if t.rt else None,
                    "isi": t.isi,
                    "catatan": t.catatan,
                    "batas": lokal_pendek(t.batas, zona),
                    "terlambat": now > as_utc(t.batas),
                    "ditandai_oleh": t.ditandai_oleh,
                    "dieskalasi": t.dieskalasi,
                }
            )
        info_akt = {
            "id": akt.id,
            "label": akt.label,
            "level": akt.level,
            "level_sebelum": akt.level_sebelum,
            "simulasi": akt.simulasi,
            "autopilot": akt.autopilot,
            "minta_absen": akt.minta_absen,
            "mulai": lokal(akt.dibuat_pada, zona),
            "mulai_iso": _iso(akt.dibuat_pada),
            "batas_absen": lokal_pendek(akt.batas_absen, zona) if akt.batas_absen else None,
            "oleh": akt.dibuat_oleh,
        }

    kejadian = db.scalars(
        select(Kejadian)
        .where(Kejadian.desa_id == desa.id, Kejadian.id > kejadian_setelah)
        .order_by(Kejadian.id.desc())
        .limit(40)
    ).all()
    return {
        "server": _iso(now),
        "mode": client.s.magma_mode,
        "desa": {"nama": desa.nama, "fiktif": desa.fiktif, "zona": zona},
        "gunung": gunung,
        "rekomendasi": rekom,
        "aktivasi": info_akt,
        "kpi": kpi,
        "dusun": dusun,
        "kurva": kurva,
        "tugas": tugas,
        "kejadian": [
            {
                "id": k.id,
                "jenis": k.jenis,
                "tingkat": k.tingkat,
                "teks": k.teks,
                "jam": as_utc(k.waktu).astimezone(ZoneInfo(zona)).strftime("%H.%M.%S"),
            }
            for k in kejadian
        ],
    }


def data_nasional(client: MagmaClient, desa: Desa) -> dict:
    """Semua gunung api Indonesia + letusan dan gempa terbaru, untuk peta nasional Pusat Kendali.
    Level dan label diteruskan apa adanya dari MAGMA; jumlah per level hanya dihitung dari daftar itu."""
    from app.magma.client import LABEL_LEVEL_DOKUMENTASI

    zona = desa.zona_waktu
    daftar, diambil = client.daftar_gunung()
    label_live = client.label_level()
    letusan: dict[str, dict] = {}
    for v in client.letusan_terkini():
        k = v.get("code_ga")
        if k and (k not in letusan or (v.get("iso_datetime") or "") > (letusan[k].get("iso_datetime") or "")):
            letusan[k] = v
    hitung = {1: 0, 2: 0, 3: 0, 4: 0}
    gunung = []
    for g in daftar:
        level = int(g["ga_status"])
        hitung[level] = hitung.get(level, 0) + 1
        ven = letusan.get(g["ga_code"])
        sejak = (g.get("since") or {}).get("date")
        gunung.append(
            {
                "kode": g["ga_code"],
                "nama": g["ga_nama_gapi"],
                "lat": g["ga_lat_gapi"],
                "lon": g["ga_lon_gapi"],
                "level": level,
                "label": label_live.get(g["ga_nama_gapi"]) or LABEL_LEVEL_DOKUMENTASI[level],
                "sejak": f"{sejak[8:10]}/{sejak[5:7]}/{sejak[:4]}" if sejak else None,
                "wilayah": ", ".join(x for x in (g.get("ga_kab_gapi"), g.get("ga_prov_gapi")) if x and x != "-"),
                "vona": bool(g.get("has_vona")),
                "desa_ini": g["ga_code"] == desa.kode_gunung,
                "letusan": (
                    {
                        "waktu": f"{ven.get('local_datetime', '')[:16]} {ven.get('time_zone', '')}".strip(),
                        "iso": ven.get("iso_datetime"),
                        "url": (ven.get("share") or {}).get("url"),
                    }
                    if ven
                    else None
                ),
            }
        )
    gempa = None
    try:
        e = client.gempa_terbaru()
        if e and e.get("latitude") is not None:
            gempa = {
                "judul": e.get("judul"),
                "lat": e["latitude"],
                "lon": e["longitude"],
                "magnitudo": e.get("magnitude"),
                "kedalaman": e.get("kedalaman"),
                "waktu": f"{(e.get('local_datetime') or '')[:16]} {e.get('time_zone') or ''}".strip(),
                "lokasi": e.get("kota_terdekat") or e.get("lokasi"),
                "tsunami": e.get("berpotensi_tsunami"),
                "url": (e.get("share") or {}).get("url"),
            }
    except MagmaError:
        pass
    titik = [(d.lat, d.lon) for d in desa.dusun if d.lat is not None and d.lon is not None]
    pusat_desa = [sum(p[0] for p in titik) / len(titik), sum(p[1] for p in titik) / len(titik)] if titik else None
    return {
        "diambil": _iso(diambil),
        "diambil_lokal": lokal(diambil, zona),
        "stale": client.is_stale(diambil),
        "hitung": hitung,
        "label": LABEL_LEVEL_DOKUMENTASI,
        "gunung": gunung,
        "gempa": gempa,
        "desa": {"nama": desa.nama, "pusat": pusat_desa, "kode_gunung": desa.kode_gunung},
    }
