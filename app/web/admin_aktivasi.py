"""Dashboard operasi: aktivasi, absen warga, tugas petugas, simulasi, Mode Toa, kirim ke BPBD."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.aktivasi import aktivasi_terbuka, catat, jalankan_aktivasi, ringkasan_absen, tandai_posko, urut_urgensi
from app.aturan import tindakan_resmi
from app.config import get_settings
from app.db import get_db
from app.keamanan import admin_wajib, cek_csrf, csrf_token
from app.magma.client import LABEL_LEVEL_DOKUMENTASI, MagmaClient
from app.models import Aktivasi, Desa, PerintahToa, Pesan, Tugas, utcnow
from app.pasca import buat_ringkasan
from app.pesan import naskah_toa
from app.web.common import ambil_desa, get_client, templates

router = APIRouter(prefix="/admin/desa/{slug}")


def _ringkasan_bpbd(desa: Desa, akt: Aktivasi | None, url_pantau: str) -> str:
    if akt is None:
        return f"{desa.nama}: tidak ada aktivasi berjalan. Pantau: {url_pantau}"
    total = aman = jemput = belum = 0
    for h in ringkasan_absen(akt).values():
        total, aman, jemput, belum = total + h.total, aman + h.aman, jemput + h.jemput, belum + h.belum
    bantuan = sum(1 for t in akt.tugas if t.status == "butuh_bantuan")
    awal = "SIMULASI. " if akt.simulasi else ""
    return (
        f"{awal}{desa.nama}: {akt.label}. Absen warga: {aman}/{total} sudah mengungsi, {jemput} minta jemput, "
        f"{belum} belum membalas. Tugas butuh bantuan: {bantuan}. Pantau langsung: {url_pantau}"
    )


def _konteks(request: Request, db: Session, client: MagmaClient, desa: Desa, admin: str) -> dict:
    s = get_settings()
    akt = aktivasi_terbuka(db, desa)
    base = s.public_base_url.rstrip("/")
    url_pantau = f"{base}/pantau/{desa.token_pantau}"
    teks_bpbd = _ringkasan_bpbd(desa, akt, url_pantau)
    nomor_bpbd = "".join(ch for ch in (desa.nomor_bpbd or "") if ch.isdigit() or ch == "+")
    return {
        "request": request,
        "desa": desa,
        "admin": admin,
        "csrf": csrf_token(request),
        "mode": s.magma_mode,
        "r": buat_ringkasan(db, client, desa),
        "akt": akt,
        "absen": ringkasan_absen(akt) if akt else {},
        "tugas": urut_urgensi(akt.tugas) if akt else [],
        "antre": db.scalar(select(func.count()).select_from(Pesan).where(Pesan.status == "antre")),
        "url_pantau": url_pantau,
        "url_toa": f"{base}/toa/{desa.token_toa}",
        "link_sms_bpbd": f"sms:{nomor_bpbd}?body={quote(teks_bpbd)}" if nomor_bpbd else None,
        "link_wa_bpbd": f"https://wa.me/{nomor_bpbd.lstrip('+')}?text={quote(teks_bpbd)}" if nomor_bpbd else None,
        "teks_bpbd": teks_bpbd,
        "LEVEL": LABEL_LEVEL_DOKUMENTASI,
        "toa_terakhir": db.scalars(
            select(PerintahToa).where(PerintahToa.desa_id == desa.id).order_by(PerintahToa.id.desc())
        ).first(),
        "pesan": request.query_params.get("pesan"),
    }


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    ctx = _konteks(request, db, client, ambil_desa(db, slug), admin)
    ctx["nomor_bpbd"] = "".join(ch for ch in (ctx["desa"].nomor_bpbd or "") if ch.isdigit() or ch == "+")
    return templates.TemplateResponse(request, "admin/pusat_kendali.html", ctx)


@router.post("/simulasi")
def mulai_simulasi(
    slug: str,
    request: Request,
    level: int = Form(...),
    level_sebelum: int = Form(...),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    cek_csrf(request, csrf)
    if level not in LABEL_LEVEL_DOKUMENTASI or level_sebelum not in LABEL_LEVEL_DOKUMENTASI or level == level_sebelum:
        raise HTTPException(400, "Pilih level awal dan level tujuan yang berbeda")
    desa = ambil_desa(db, slug)
    try:
        nama = client.status_gunung(desa.kode_gunung).nama
    except Exception:
        nama = desa.kode_gunung
    jalankan_aktivasi(
        db,
        get_settings(),
        desa,
        level=level,
        label=LABEL_LEVEL_DOKUMENTASI[level],
        level_sebelum=level_sebelum,
        nama_gunung=nama,
        berlaku=None,
        simulasi=True,
        oleh=admin,
    )
    return RedirectResponse(
        f"/admin/desa/{slug}/dashboard?pesan=Simulasi dimulai. SMS hanya ke nomor uji.", status_code=303
    )


@router.post("/aktivasi/{akt_id}/tutup")
def tutup_aktivasi(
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
    akt.ditutup_pada = utcnow()
    db.commit()
    return RedirectResponse(f"/admin/desa/{slug}/dashboard?pesan=Aktivasi ditutup", status_code=303)


@router.post("/tugas/{tugas_id}/tandai")
def tandai(
    slug: str,
    tugas_id: int,
    request: Request,
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    t = db.get(Tugas, tugas_id)
    if t is None or t.aktivasi.desa_id != desa.id:
        raise HTTPException(404)
    tandai_posko(db, t, admin)
    return RedirectResponse(f"/admin/desa/{slug}/dashboard?pesan=T{t.id} ditandai selesai dari posko", status_code=303)


@router.post("/toa")
async def bunyikan_toa(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    form = await request.form()
    cek_csrf(request, str(form.get("csrf", "")))
    if form.get("yakin") != "ya":
        raise HTTPException(400, "Centang konfirmasi sebelum membunyikan toa")
    desa = ambil_desa(db, slug)
    ids = {int(x) for x in form.getlist("dusun") if str(x).isdigit()}
    dusun = [d for d in desa.dusun if d.id in ids]
    if not dusun:
        raise HTTPException(400, "Pilih minimal satu dusun")
    akt = aktivasi_terbuka(db, desa)
    simulasi = bool(akt and akt.simulasi)
    if akt:
        level, label = akt.level, akt.label
    else:
        g = client.status_gunung(desa.kode_gunung)
        level, label = g.level, g.label
    try:
        nama = client.status_gunung(desa.kode_gunung).nama
    except Exception:
        nama = desa.kode_gunung
    tambahan = str(form.get("tambahan", ""))[:200]
    naskah = naskah_toa(nama, label, [(d, tindakan_resmi(level, d.krb)) for d in dusun], tambahan, simulasi)
    db.add(PerintahToa(desa_id=desa.id, naskah=naskah, simulasi=simulasi, dibuat_oleh=admin))
    catat(
        db,
        desa.id,
        "toa",
        f"Toa dibunyikan untuk {', '.join(d.nama for d in dusun)} oleh {admin}",
        "peringatan",
        akt.id if akt else None,
    )
    db.commit()
    return RedirectResponse(
        f"/admin/desa/{slug}/dashboard?pesan=Perintah toa dikirim ke perangkat masjid", status_code=303
    )
