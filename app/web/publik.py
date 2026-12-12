"""Halaman publik PULIH. Tanpa login, ringan, dan tidak menyimpan lokasi rumah pengungsi."""

import re
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aktivasi import aktivasi_terbuka, ringkasan_absen, urut_urgensi
from app.aturan import LABEL_KRB
from app.config import get_settings
from app.db import get_db
from app.kabar import topik_ntfy
from app.magma.client import MagmaClient, MagmaError, jarak_km
from app.models import Desa, Dusun, PerintahToa, utcnow
from app.pasca import DISCLAIMER, SUMBER_RESMI, buat_ringkasan
from app.pengumuman import BELUM_ADA_KEPULANGAN, LABEL_SUMBER, kepulangan_untuk, label
from app.perubahan import riwayat
from app.waktu import lokal
from app.web.common import ambil_desa, get_client, qr_svg, templates

router = APIRouter()


def _konteks(request: Request, db: Session, client: MagmaClient, slug: str, **extra) -> dict:
    desa = ambil_desa(db, slug)
    r = buat_ringkasan(db, client, desa)
    s = get_settings()
    return {
        "request": request,
        "r": r,
        "desa": desa,
        "mode": s.magma_mode,
        "ntfy_topik": topik_ntfy(desa.kode_gunung) if s.ntfy_url else None,
        "ntfy_url": s.ntfy_url,
        "label_pengumuman": label,
        **extra,
    }


@router.get("/", include_in_schema=False)
def beranda():
    return RedirectResponse("/d/desa-contoh")


@router.get("/d/{slug}", response_class=HTMLResponse)
def halaman_warga(
    slug: str, request: Request, db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)
):
    return templates.TemplateResponse(request, "warga.html", _konteks(request, db, client, slug))


@router.get("/d/{slug}/dusun/{kode}", response_class=HTMLResponse)
def halaman_dusun(
    slug: str, kode: str, request: Request, db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)
):
    ctx = _konteks(request, db, client, slug)
    rd = next((d for d in ctx["r"].dusun if d.dusun.kode.upper() == kode.upper()), None)
    if rd is None:
        raise HTTPException(404, "Dusun tidak ditemukan")
    return templates.TemplateResponse(request, "dusun.html", {**ctx, "rd": rd})


@router.get("/d/{slug}/layar", response_class=HTMLResponse)
def mode_layar(slug: str, request: Request, db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)):
    return templates.TemplateResponse(request, "layar.html", _konteks(request, db, client, slug))


@router.get("/d/{slug}/cetak", response_class=HTMLResponse)
def lembar_cetak(
    slug: str,
    request: Request,
    berikutnya: str = "",
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    url = f"{get_settings().public_base_url.rstrip('/')}/d/{slug}"
    berikutnya = berikutnya[:20]  # mis. "17.00"; ditampilkan apa adanya (di-escape Jinja2)
    return templates.TemplateResponse(
        request,
        "cetak.html",
        _konteks(request, db, client, slug, qr=qr_svg(url), url_publik=url, berikutnya=berikutnya),
    )


# ---------- Kartu Rumah Saya: pin rumah disimpan di HP pengungsi, tidak di database ----------
@router.get("/d/{slug}/rumah", response_class=HTMLResponse)
def kartu_rumah(slug: str, request: Request, db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)):
    return templates.TemplateResponse(request, "rumah.html", _konteks(request, db, client, slug))


@router.post("/d/{slug}/lokasi")
def zona_rumah(
    slug: str, data: dict = Body(...), db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)
):
    """Zona KRB, jarak ke puncak, rekomendasi, dan pengumuman kepulangan untuk satu titik.

    Lewat POST supaya koordinat tidak tercatat di log akses. Koordinat tidak disimpan.
    """
    desa = ambil_desa(db, slug)
    try:
        lat, lon = float(data.get("lat")), float(data.get("lon"))
    except (TypeError, ValueError):
        raise HTTPException(422, "lat/lon tidak valid") from None
    if not (-11.5 <= lat <= 6.5 and 94.0 <= lon <= 142.0):
        raise HTTPException(422, "Titik di luar wilayah Indonesia")
    dusun_id = data.get("dusun_id")
    dusun = db.get(Dusun, int(dusun_id)) if str(dusun_id or "").isdigit() else None
    if dusun is not None and dusun.desa_id != desa.id:
        dusun = None
    zona = desa.zona_waktu
    hasil = {
        "sumber": SUMBER_RESMI,
        "disclaimer": DISCLAIMER,
        "diterima": lokal(utcnow(), zona),
        "dusun": dusun.nama if dusun else None,
    }
    data_zona, asal = client.zona_titik(lat, lon)
    hasil["asal"] = asal
    if data_zona is not None:
        v = data_zona.get("volcano") or {}  # volcano_advisory (pemodelan) sengaja tidak dipakai
        krb = int(v["indga"]) if v.get("indga") else 0
        hasil.update(
            krb=krb,
            krb_label=LABEL_KRB.get(krb),
            krb_gunung=v.get("namobj"),
            krb_keterangan=v.get("remark"),
            wilayah=", ".join(x for x in (data_zona.get("kab_kota"), data_zona.get("provinsi")) if x),
        )
    try:
        g = client.status_gunung(desa.kode_gunung)
        hasil["gunung"] = {
            "nama": g.nama,
            "label": g.label,
            "level": g.level,
            "data_lama": g.stale,
            "diambil": lokal(g.fetched_at, zona),
            "sejak": g.berlaku_sejak.strftime("%d/%m/%Y") if g.berlaku_sejak else None,
        }
        if g.lat is not None and g.lon is not None:
            hasil["jarak_km"] = round(jarak_km(lat, lon, float(g.lat), float(g.lon)), 1)
        rk = client.rekomendasi_terbaru(desa.kode_gunung, g.zona_waktu)
        if rk:
            hasil["rekomendasi"] = {"teks": rk.teks, "jenis": rk.jenis, "terbit": lokal(rk.terbit, zona)}
    except MagmaError as e:
        hasil["galat_gunung"] = str(e)
    pulang = kepulangan_untuk(db, desa, dusun.id if dusun else None)
    hasil["kepulangan"] = [
        {
            "label": label(p),
            "isi": p.isi,
            "sumber": p.sumber,
            "petugas": p.petugas,
            "waktu": lokal(p.dibuat_pada, zona),
            "simulasi": p.simulasi,
            "sampai": lokal(p.berlaku_sampai, zona) if p.berlaku_sampai else None,
        }
        for p in pulang
    ]
    hasil["belum_ada_kepulangan"] = BELUM_ADA_KEPULANGAN
    hasil["label_pengumuman"] = LABEL_SUMBER
    return JSONResponse(hasil, headers={"Cache-Control": "no-store"})


# ---------- Pantau Perubahan per gunung ----------
@router.get("/g/{kode}/perubahan", response_class=HTMLResponse)
def pantau_perubahan(
    kode: str, request: Request, d: str = "", db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)
):
    kode = kode.upper()
    if not re.fullmatch(r"[A-Z]{2,5}", kode):
        raise HTTPException(404)
    try:
        g = client.status_gunung(kode)
    except MagmaError:
        raise HTTPException(404, "Gunung tidak ditemukan di data MAGMA") from None
    desa = db.scalar(select(Desa).where(Desa.slug == d[:80])) if d else None
    return templates.TemplateResponse(
        request,
        "perubahan.html",
        {
            "request": request,
            "g": g,
            "butir": riwayat(db, kode, 30),
            "desa": desa,
            "mode": get_settings().magma_mode,
        },
    )


# ---------- Offline (PWA) ----------
STATIK = Path(__file__).parent.parent / "static"


@router.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(
        STATIK / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIK / "manifest.webmanifest", media_type="application/manifest+json")


@router.get("/sehat", include_in_schema=False)
def sehat():
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


# ---------- Mode Toa: perangkat di masjid, dipicu admin dari jauh ----------
def _desa_dari_token(db: Session, kolom, token: str) -> Desa:
    desa = db.scalar(select(Desa).where(kolom == token)) if token else None
    if desa is None:
        raise HTTPException(404, "Tautan tidak valid")
    return desa


@router.get("/toa/{token}", response_class=HTMLResponse)
def mode_toa(token: str, request: Request, db: Session = Depends(get_db)):
    desa = _desa_dari_token(db, Desa.token_toa, token)
    terakhir = db.scalars(
        select(PerintahToa).where(PerintahToa.desa_id == desa.id).order_by(PerintahToa.id.desc())
    ).first()
    return templates.TemplateResponse(
        request, "toa.html", {"desa": desa, "token": token, "id_awal": terakhir.id if terakhir else 0}
    )


@router.get("/toa/{token}/terbaru")
def toa_terbaru(token: str, db: Session = Depends(get_db)):
    desa = _desa_dari_token(db, Desa.token_toa, token)
    p = db.scalars(select(PerintahToa).where(PerintahToa.desa_id == desa.id).order_by(PerintahToa.id.desc())).first()
    if p is None:
        return {"id": 0}
    return {"id": p.id, "naskah": p.naskah, "simulasi": p.simulasi, "waktu": lokal(p.dibuat_pada, desa.zona_waktu)}


# ---------- Tautan pantau BPBD: baca-saja, tanpa nomor HP ----------
@router.get("/pantau/{token}", response_class=HTMLResponse)
def pantau(token: str, request: Request, db: Session = Depends(get_db), client: MagmaClient = Depends(get_client)):
    desa = _desa_dari_token(db, Desa.token_pantau, token)
    akt = aktivasi_terbuka(db, desa)
    return templates.TemplateResponse(
        request,
        "pantau.html",
        {
            "desa": desa,
            "r": buat_ringkasan(db, client, desa),
            "akt": akt,
            "mode": get_settings().magma_mode,
            "absen": ringkasan_absen(akt) if akt else {},
            "tugas": urut_urgensi(akt.tugas) if akt else [],
        },
    )
