"""Panel petugas PULIH: pengumuman posko dan simulasi Pantau Perubahan."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aktivasi import catat
from app.config import get_settings
from app.db import get_db
from app.kabar import kabari_perubahan, pantau_gunung
from app.keamanan import admin_wajib, cek_csrf, csrf_token
from app.magma.client import MagmaClient, MagmaError
from app.models import Pengumuman
from app.pengumuman import KATEGORI, PengumumanTidakValid, aktif, buat, label
from app.perubahan import akhiri_simulasi, catat_versi, jejak, riwayat, terakhir
from app.web.common import ambil_desa, get_client, templates

router = APIRouter(prefix="/admin/desa/{slug}")


def _dasar(request: Request, desa, admin: str, **extra) -> dict:
    return {
        "request": request,
        "desa": desa,
        "admin": admin,
        "csrf": csrf_token(request),
        "mode": get_settings().magma_mode,
        "pesan": request.query_params.get("pesan"),
        **extra,
    }


# ---------- Pengumuman posko ----------
@router.get("/pengumuman", response_class=HTMLResponse)
def halaman_pengumuman(slug: str, request: Request, admin: str = Depends(admin_wajib), db: Session = Depends(get_db)):
    desa = ambil_desa(db, slug)
    semua = db.scalars(
        select(Pengumuman).where(Pengumuman.desa_id == desa.id).order_by(Pengumuman.id.desc()).limit(50)
    ).all()
    berlaku = {p.id for p in aktif(db, desa)}
    return templates.TemplateResponse(
        request,
        "admin/pengumuman.html",
        _dasar(
            request, desa, admin, semua=semua, berlaku=berlaku, KATEGORI=KATEGORI, label=label, galat=None, isian={}
        ),
    )


@router.post("/pengumuman", response_class=HTMLResponse)
def simpan_pengumuman(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    csrf: str = Form(""),
    kategori: str = Form("", max_length=20),
    isi: str = Form("", max_length=700),
    sumber: str = Form("", max_length=220),
    petugas: str = Form("", max_length=100),
    dusun_id: str = Form("", max_length=10),
    berlaku_sampai: str = Form("", max_length=30),
    simulasi: str = Form(""),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    try:
        p = buat(
            db,
            desa,
            kategori=kategori,
            isi=isi,
            sumber=sumber,
            petugas=petugas,
            dusun_id=dusun_id,
            berlaku_sampai=berlaku_sampai,
            simulasi=simulasi == "ya",
            oleh=admin,
        )
    except PengumumanTidakValid as e:
        db.rollback()
        semua = db.scalars(
            select(Pengumuman).where(Pengumuman.desa_id == desa.id).order_by(Pengumuman.id.desc()).limit(50)
        ).all()
        isian = {
            "kategori": kategori,
            "isi": isi,
            "sumber": sumber,
            "petugas": petugas,
            "dusun_id": dusun_id,
            "berlaku_sampai": berlaku_sampai,
        }
        return templates.TemplateResponse(
            request,
            "admin/pengumuman.html",
            _dasar(
                request,
                desa,
                admin,
                semua=semua,
                berlaku={x.id for x in aktif(db, desa)},
                KATEGORI=KATEGORI,
                label=label,
                galat=str(e),
                isian=isian,
            ),
            status_code=400,
        )
    catat(
        db,
        desa.id,
        "pengumuman",
        f"{'SIMULASI: ' if p.simulasi else ''}Pengumuman {label(p)} oleh {p.petugas} (sumber: {p.sumber[:60]})",
        "info",
    )
    db.commit()
    return RedirectResponse(
        f"/admin/desa/{slug}/pengumuman?pesan=Pengumuman+terbit+di+Halaman+Posko,+Lembar+Posko,+dan+balasan+SMS+POSKO.",
        303,
    )


@router.post("/pengumuman/{pid}/cabut")
def cabut_pengumuman(
    slug: str,
    pid: int,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    csrf: str = Form(""),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    p = db.get(Pengumuman, pid)
    if p is None or p.desa_id != desa.id:
        raise HTTPException(404)
    p.dicabut = True
    catat(db, desa.id, "pengumuman", f"Pengumuman {label(p)} dicabut oleh {admin}", "info")
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}/pengumuman?pesan=Pengumuman+dicabut.", 303)


# ---------- Pantau Perubahan: lihat riwayat dan latihan simulasi ----------
@router.get("/perubahan", response_class=HTMLResponse)
def halaman_perubahan(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    desa = ambil_desa(db, slug)
    galat = None
    try:  # pastikan versi resmi terbaru sudah tercatat sebelum disimulasikan
        pantau_gunung(db, get_settings(), client, desa.kode_gunung)
    except MagmaError as e:
        galat = str(e)
    resmi = terakhir(db, desa.kode_gunung, "rekomendasi")
    ada_simulasi = any(b.p.simulasi for b in riwayat(db, desa.kode_gunung, 50))
    butir = riwayat(db, desa.kode_gunung)
    return templates.TemplateResponse(
        request,
        "admin/perubahan.html",
        _dasar(
            request,
            desa,
            admin,
            resmi=resmi,
            butir=butir,
            jejak={b.p.id: jejak(db, b.p) for b in butir if not b.p.awal},
            ada_simulasi=ada_simulasi,
            galat=galat,
        ),
    )


@router.post("/perubahan/simulasi")
def simulasi_perubahan(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
    csrf: str = Form(""),
    teks: str = Form("", max_length=5000),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    resmi = terakhir(db, desa.kode_gunung, "rekomendasi")
    if resmi is None:
        raise HTTPException(400, "Belum ada rekomendasi resmi yang tercatat untuk disimulasikan.")
    teks = teks.strip()
    if len(teks) < 20 or " ".join(teks.split()) == " ".join(resmi.teks.split()):
        return RedirectResponse(f"/admin/desa/{slug}/perubahan?pesan=Ubah+dulu+teksnya,+misalnya+angka+radius.", 303)
    p = catat_versi(
        db,
        kode=desa.kode_gunung,
        nama=resmi.nama_gunung,
        jenis="rekomendasi",
        teks=teks,
        sumber="SIMULASI",
        level=resmi.level,
        simulasi=True,
        oleh=admin,
    )
    n = kabari_perubahan(db, get_settings(), client, p)
    db.commit()
    return RedirectResponse(
        f"/admin/desa/{slug}/perubahan?pesan=Simulasi+dicatat.+SMS+SIMULASI+diantrekan+ke+{n}+pelanggan+uji.", 303
    )


@router.post("/perubahan/akhiri")
def akhiri(
    slug: str, request: Request, admin: str = Depends(admin_wajib), db: Session = Depends(get_db), csrf: str = Form("")
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    n = akhiri_simulasi(db, desa.kode_gunung)
    catat(
        db, desa.id, "perubahan", f"Simulasi Pantau Perubahan diakhiri oleh {admin} ({n} versi disembunyikan)", "info"
    )
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}/perubahan?pesan=Simulasi+diakhiri.", 303)
