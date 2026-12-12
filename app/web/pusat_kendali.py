"""Pusat Kendali: halaman dashboard langsung, API JSON-nya, demo otomatis, dan proksi lapisan KRB."""

import re
from collections import OrderedDict

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.aktivasi import catat
from app.config import get_settings
from app.dasbor import data_dasbor, data_nasional
from app.db import get_db
from app.keamanan import admin_wajib, cek_csrf
from app.magma.client import MagmaClient, MagmaError
from app.models import Aktivasi
from app.web.common import ambil_desa, get_client

router = APIRouter()


@router.get("/admin/desa/{slug}/api/dasbor")
def api_dasbor(
    slug: str,
    setelah: int = 0,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    data = data_dasbor(db, client, ambil_desa(db, slug), kejadian_setelah=max(0, setelah))
    data["mode"] = get_settings().magma_mode
    data["krb_wms"] = bool(get_settings().krb_wms_layer) and get_settings().magma_mode == "live"
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/admin/desa/{slug}/api/nasional")
def api_nasional(
    slug: str,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    try:
        data = data_nasional(client, ambil_desa(db, slug))
    except MagmaError as e:
        return JSONResponse({"galat": str(e)}, status_code=503)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/admin/desa/{slug}/aktivasi/{akt_id}/autopilot")
def ubah_autopilot(
    slug: str,
    akt_id: int,
    request: Request,
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    akt = db.get(Aktivasi, akt_id)
    if akt is None or akt.desa_id != desa.id:
        raise HTTPException(404)
    if not akt.simulasi:
        raise HTTPException(400, "Demo otomatis hanya untuk SIMULASI")
    akt.autopilot = not akt.autopilot
    catat(
        db,
        desa.id,
        "demo",
        f"Demo otomatis {'dinyalakan' if akt.autopilot else 'dimatikan'} oleh {admin}"
        " (balasan warga dan petugas uji dibuat sistem)",
        "info",
        akt.id,
    )
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}/dashboard", status_code=303)


# ---------- Proksi lapisan peta KRB (aturan 2.6: permintaan ke MAGMA dari server) ----------
_cache_ubin: "OrderedDict[str, bytes]" = OrderedDict()
POLA_BBOX = re.compile(r"^-?\d+(\.\d+)?(,-?\d+(\.\d+)?){3}$")


@router.get("/peta/krb")
def ubin_krb(bbox: str):
    """Publik (dipakai Kartu Rumah Saya juga). Hanya meneruskan GetMap ke WMS publik MAGMA, dengan cache."""
    s = get_settings()
    if s.magma_mode != "live" or not s.krb_wms_layer:
        raise HTTPException(404, "Lapisan KRB belum diaktifkan")
    if not POLA_BBOX.match(bbox):
        raise HTTPException(400, "bbox tidak valid")
    if bbox in _cache_ubin:
        _cache_ubin.move_to_end(bbox)
        return Response(_cache_ubin[bbox], media_type="image/png", headers={"Cache-Control": "max-age=86400"})
    params = {
        "service": "WMS",
        "request": "GetMap",
        "layers": s.krb_wms_layer,
        "styles": "",
        "format": "image/png",
        "transparent": "true",
        "version": "1.1.1",
        "tiled": "true",
        "width": 256,
        "height": 256,
        "srs": "EPSG:3857",
        "bbox": bbox,
    }
    try:
        with httpx.Client(base_url=s.magma_base_url, timeout=15) as c:
            r = c.get("/api/public/geohazard/map-layer/wms", params=params)
    except httpx.HTTPError:
        raise HTTPException(502, "MAGMA tidak bisa dihubungi") from None
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        raise HTTPException(502, "Ubin KRB tidak tersedia")
    _cache_ubin[bbox] = r.content
    if len(_cache_ubin) > 800:
        _cache_ubin.popitem(last=False)
    return Response(r.content, media_type="image/png", headers={"Cache-Control": "max-age=86400"})
