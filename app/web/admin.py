"""Admin desa: login dan input kondisi dusun dari laporan lapangan."""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aktivasi import catat
from app.config import get_settings
from app.db import get_db
from app.keamanan import admin_wajib, boleh_mencoba, catat_gagal, cek_csrf, cek_password, csrf_token
from app.magma.client import MagmaClient, MagmaError, krb_dari_zona
from app.models import Admin, Desa, Dusun, LaporanKondisi, utcnow
from app.pasca import KONDISI, SUMBER_LAPORAN, buat_ringkasan
from app.web.common import ambil_desa, get_client, templates

router = APIRouter(prefix="/admin")
# Log audit: siapa, dari mana, berhasil atau tidak. Kata sandi tidak pernah dicatat.
audit = logging.getLogger("sigap.audit")


@router.get("/login", response_class=HTMLResponse)
def form_login(request: Request):
    return templates.TemplateResponse(
        request, "admin/login.html", {"csrf": csrf_token(request), "galat": None, "mode": "login"}
    )


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    email: str = Form(..., max_length=200),
    password: str = Form(..., max_length=200),
    csrf: str = Form(""),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    ip = request.client.host if request.client else "-"
    kunci = f"{email.lower()}|{ip}"
    if not boleh_mencoba(kunci):
        audit.warning("login diblokir (terlalu banyak percobaan) email=%r ip=%s", email.lower()[:80], ip)
        galat = "Terlalu banyak percobaan. Coba lagi 15 menit lagi."
    else:
        admin = db.scalar(select(Admin).where(Admin.email == email.lower()))
        if admin and cek_password(admin.password_hash, password):
            request.session.clear()
            request.session["admin"] = admin.email
            audit.info("login berhasil email=%r ip=%s", admin.email, ip)
            return RedirectResponse("/admin", status_code=303)
        catat_gagal(kunci)
        audit.warning("login gagal email=%r ip=%s", email.lower()[:80], ip)
        galat = "Email atau kata sandi salah."
    return templates.TemplateResponse(
        request, "admin/login.html", {"csrf": csrf_token(request), "galat": galat}, status_code=400
    )


@router.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    cek_csrf(request, csrf)
    audit.info("logout email=%r", request.session.get("admin"))
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)


@router.get("", response_class=HTMLResponse)
def beranda(request: Request, admin: str = Depends(admin_wajib), db: Session = Depends(get_db)):
    desa = db.scalars(select(Desa)).all()
    if len(desa) == 1:
        return RedirectResponse(f"/admin/desa/{desa[0].slug}/dashboard", status_code=303)
    return templates.TemplateResponse(
        request, "admin/beranda.html", {"desa": desa, "admin": admin, "csrf": csrf_token(request)}
    )


@router.get("/desa/{slug}", response_class=HTMLResponse)
def kelola_desa(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    desa = ambil_desa(db, slug)
    return templates.TemplateResponse(
        request,
        "admin/desa.html",
        {
            "r": buat_ringkasan(db, client, desa),
            "desa": desa,
            "admin": admin,
            "csrf": csrf_token(request),
            "KONDISI": KONDISI,
            "SUMBER_LAPORAN": SUMBER_LAPORAN,
            "mode": get_settings().magma_mode,
            "pesan": request.query_params.get("pesan"),
        },
    )


@router.post("/desa/{slug}/dusun/{dusun_id}/kondisi")
def simpan_kondisi(
    slug: str,
    dusun_id: int,
    request: Request,
    kondisi: str = Form(...),
    sumber_laporan: str = Form(...),
    catatan: str = Form("", max_length=140),
    waktu_lapor: str = Form(""),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    dusun = db.get(Dusun, dusun_id)
    if dusun is None or dusun.desa_id != desa.id:
        raise HTTPException(404, "Dusun tidak ditemukan")
    if kondisi not in KONDISI or sumber_laporan not in SUMBER_LAPORAN:
        raise HTTPException(400, "Isian tidak valid")
    dilaporkan = utcnow()
    if waktu_lapor:
        try:
            dilaporkan = datetime.fromisoformat(waktu_lapor).replace(tzinfo=ZoneInfo(desa.zona_waktu))
        except ValueError:
            raise HTTPException(400, "Format waktu laporan tidak valid") from None
        if dilaporkan > utcnow():
            raise HTTPException(400, "Waktu laporan tidak boleh di masa depan")
    db.add(
        LaporanKondisi(
            dusun_id=dusun.id,
            kondisi=kondisi,
            sumber_laporan=sumber_laporan,
            catatan=catatan.strip() or None,
            dilaporkan_pada=dilaporkan,
            dicatat_oleh=admin,
        )
    )
    tingkat = {"aman": "baik", "rusak_berat": "bahaya", "tidak_bisa_diakses": "bahaya"}.get(kondisi, "peringatan")
    catat(db, desa.id, "kondisi", f"Kondisi {dusun.nama}: {KONDISI[kondisi]} (laporan {sumber_laporan})", tingkat)
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}?pesan=Kondisi {dusun.nama} disimpan", status_code=303)


@router.post("/desa/{slug}/dusun/{dusun_id}/zona")
def isi_zona_dari_magma(
    slug: str,
    dusun_id: int,
    request: Request,
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    """Isi zona KRB dusun dari endpoint publik my-location (butuh koordinat dusun)."""
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    dusun = db.get(Dusun, dusun_id)
    if dusun is None or dusun.desa_id != desa.id:
        raise HTTPException(404, "Dusun tidak ditemukan")
    if get_settings().magma_mode == "contoh" or dusun.lat is None or dusun.lon is None:
        return RedirectResponse(
            f"/admin/desa/{slug}/data?pesan=Isi koordinat dusun dan pakai mode live dulu", status_code=303
        )
    try:
        zona = client.zona_lokasi(dusun.lat, dusun.lon)
    except MagmaError as e:
        return RedirectResponse(f"/admin/desa/{slug}/data?pesan=Gagal mengambil zona: {e}", status_code=303)
    dusun.krb = krb_dari_zona(zona)
    dusun.krb_sumber = "MAGMA Indonesia, PVMBG (my-location)"
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}/data?pesan=Zona {dusun.nama} diperbarui", status_code=303)
