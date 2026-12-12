"""Data desa: profil, dusun (zona KRB dari MAGMA), RT, petugas + cadangan, dan warga terdaftar."""

import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.keamanan import admin_wajib, cek_csrf, csrf_token
from app.magma.client import MagmaClient, MagmaError
from app.models import RT, Desa, Dusun, Petugas, Warga
from app.notifier import normalisasi_nomor
from app.waktu import SINGKATAN
from app.web.common import ambil_desa, get_client, templates

router = APIRouter(prefix="/admin/desa/{slug}/data")
POLA_NOMOR = re.compile(r"^\+\d{9,15}$")


def _nomor_valid(nomor: str) -> str:
    n = normalisasi_nomor(nomor)
    if not POLA_NOMOR.match(n):
        raise HTTPException(400, f"Nomor HP tidak valid: {nomor}")
    return n


def _kembali(slug: str, pesan: str, bagian: str = "") -> RedirectResponse:
    return RedirectResponse(f"/admin/desa/{slug}/data?pesan={pesan}{bagian}", status_code=303)


def _milik(desa: Desa, dusun_id: int | None = None, rt_id: int | None = None):
    if dusun_id is not None:
        d = next((x for x in desa.dusun if x.id == dusun_id), None)
        if d is None:
            raise HTTPException(404, "Dusun tidak ditemukan")
        return d
    rt = next((r for d in desa.dusun for r in d.rt if r.id == rt_id), None)
    if rt is None:
        raise HTTPException(404, "RT tidak ditemukan")
    return rt


@router.get("", response_class=HTMLResponse)
def halaman_data(
    slug: str,
    request: Request,
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    desa = ambil_desa(db, slug)
    try:
        gunung, _ = client.daftar_gunung()
    except MagmaError:
        gunung = []
    petugas = db.scalars(select(Petugas).where(Petugas.desa_id == desa.id).order_by(Petugas.id)).all()
    jumlah_warga = dict(
        db.execute(
            select(Warga.rt_id, func.count())
            .where(Warga.desa_id == desa.id, Warga.aktif.is_(True))
            .group_by(Warga.rt_id)
        ).all()
    )
    warga = db.scalars(select(Warga).where(Warga.desa_id == desa.id).order_by(Warga.id.desc()).limit(60)).all()
    return templates.TemplateResponse(
        request,
        "admin/data.html",
        {
            "desa": desa,
            "admin": admin,
            "csrf": csrf_token(request),
            "mode": get_settings().magma_mode,
            "gunung": sorted(gunung, key=lambda g: g["ga_nama_gapi"]),
            "zona": SINGKATAN,
            "petugas": petugas,
            "jumlah_warga": jumlah_warga,
            "warga": warga,
            "pesan": request.query_params.get("pesan"),
        },
    )


@router.post("/desa")
def simpan_desa(
    slug: str,
    request: Request,
    nama: str = Form(..., max_length=200),
    kode_gunung: str = Form(..., max_length=10),
    zona_waktu: str = Form(...),
    nomor_sms: str = Form("", max_length=30),
    nomor_bpbd: str = Form("", max_length=30),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    if zona_waktu not in SINGKATAN or not re.fullmatch(r"[A-Z]{2,5}", kode_gunung):
        raise HTTPException(400, "Isian tidak valid")
    desa.nama, desa.kode_gunung, desa.zona_waktu = nama.strip(), kode_gunung, zona_waktu
    desa.nomor_sms = nomor_sms.strip() or None
    desa.nomor_bpbd = _nomor_valid(nomor_bpbd) if nomor_bpbd.strip() else None
    db.commit()
    return _kembali(slug, "Profil desa disimpan")


def _float_atau_none(v: str) -> float | None:
    v = v.strip().replace(",", ".")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        raise HTTPException(400, f"Koordinat tidak valid: {v}") from None


@router.post("/dusun")
def tambah_dusun(
    slug: str,
    request: Request,
    nama: str = Form(..., max_length=120),
    kode: str = Form(..., max_length=20),
    lat: str = Form(""),
    lon: str = Form(""),
    titik_kumpul: str = Form("", max_length=200),
    krb: str = Form(""),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    kode = re.sub(r"\W", "", kode.upper())
    if not kode or any(d.kode == kode for d in desa.dusun):
        raise HTTPException(400, "Kode dusun kosong atau sudah dipakai")
    db.add(
        Dusun(
            desa_id=desa.id,
            urutan=len(desa.dusun) + 1,
            nama=nama.strip(),
            kode=kode,
            lat=_float_atau_none(lat),
            lon=_float_atau_none(lon),
            titik_kumpul=titik_kumpul.strip() or None,
            krb=int(krb) if krb in ("0", "1", "2", "3") else None,
            krb_sumber="diisi manual oleh admin" if krb in ("0", "1", "2", "3") else None,
        )
    )
    db.commit()
    return _kembali(slug, f"Dusun {nama} ditambahkan")


@router.post("/dusun/{dusun_id}")
def ubah_dusun(
    slug: str,
    dusun_id: int,
    request: Request,
    lat: str = Form(""),
    lon: str = Form(""),
    titik_kumpul: str = Form("", max_length=200),
    krb: str = Form(""),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    d = _milik(ambil_desa(db, slug), dusun_id=dusun_id)
    d.lat, d.lon = _float_atau_none(lat), _float_atau_none(lon)
    d.titik_kumpul = titik_kumpul.strip() or None
    if krb in ("0", "1", "2", "3") and str(d.krb) != krb:
        d.krb, d.krb_sumber = int(krb), "diisi manual oleh admin"
    db.commit()
    return _kembali(slug, f"{d.nama} disimpan")


@router.post("/rt")
def tambah_rt(
    slug: str,
    request: Request,
    dusun_id: int = Form(...),
    kode: str = Form(..., max_length=10),
    rentan_kk: int = Form(0, ge=0, le=999),
    titik_kumpul: str = Form("", max_length=200),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    d = _milik(ambil_desa(db, slug), dusun_id=dusun_id)
    angka = re.sub(r"\D", "", kode)
    if not angka:
        raise HTTPException(400, "Kode RT harus berisi angka, mis. RT03")
    kode = "RT" + angka.zfill(2)
    if any(r.kode == kode for r in d.rt):
        raise HTTPException(400, f"{kode} sudah ada di {d.nama}")
    db.add(RT(dusun_id=d.id, kode=kode, rentan_kk=rentan_kk, titik_kumpul=titik_kumpul.strip() or None))
    db.commit()
    return _kembali(slug, f"{kode} ditambahkan ke {d.nama}")


@router.post("/petugas")
def tambah_petugas(
    slug: str,
    request: Request,
    jabatan: str = Form(..., max_length=80),
    nama: str = Form("", max_length=80),
    nomor: str = Form(..., max_length=30),
    wilayah: str = Form(""),
    cadangan_id: str = Form(""),
    ntfy_topik: str = Form("", max_length=80),
    uji: str = Form(""),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    p = Petugas(
        desa_id=desa.id,
        jabatan=jabatan.strip(),
        nama=nama.strip() or None,
        nomor=_nomor_valid(nomor),
        ntfy_topik=re.sub(r"[^\w-]", "", ntfy_topik) or None,
        uji=uji == "ya",
    )
    if wilayah.startswith("d:"):
        p.dusun_id = _milik(desa, dusun_id=int(wilayah[2:])).id
    elif wilayah.startswith("r:"):
        p.rt_id = _milik(desa, rt_id=int(wilayah[2:])).id
    if cadangan_id.isdigit():
        c = db.get(Petugas, int(cadangan_id))
        if c is None or c.desa_id != desa.id:
            raise HTTPException(400, "Cadangan tidak valid")
        p.cadangan_id = c.id
    db.add(p)
    db.commit()
    return _kembali(slug, f"{p.jabatan} ditambahkan")


@router.post("/petugas/{pid}/aktif")
def ubah_aktif_petugas(
    slug: str,
    pid: int,
    request: Request,
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    p = db.get(Petugas, pid)
    if p is None or p.desa_id != desa.id:
        raise HTTPException(404)
    p.aktif = not p.aktif
    db.commit()
    return _kembali(slug, f"{p.jabatan} {'diaktifkan' if p.aktif else 'dinonaktifkan'}")


@router.post("/warga/impor")
def impor_warga(
    slug: str,
    request: Request,
    baris: str = Form(..., max_length=50_000),
    uji: str = Form(""),
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    """Satu warga per baris: nomor, RT03[, nama]  atau  nomor, DUSUN2, RT03[, nama]."""
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    semua_rt = [r for d in desa.dusun for r in d.rt]
    masuk, gagal = 0, []
    for i, b in enumerate(baris.splitlines(), start=1):
        kolom = [k.strip() for k in re.split(r"[;,\t]", b) if k.strip()]
        if not kolom:
            continue
        try:
            nomor = _nomor_valid(kolom[0])
        except HTTPException:
            gagal.append(i)
            continue
        dusun_kode = (
            kolom[1].upper().replace(" ", "") if len(kolom) > 2 and kolom[1].upper().startswith("DUSUN") else None
        )
        idx_rt = 2 if dusun_kode else 1
        if len(kolom) <= idx_rt:
            gagal.append(i)
            continue
        kode_rt = "RT" + re.sub(r"\D", "", kolom[idx_rt]).zfill(2)
        cocok = [r for r in semua_rt if r.kode == kode_rt and (dusun_kode is None or r.dusun.kode == dusun_kode)]
        if len(cocok) != 1:
            gagal.append(i)
            continue
        nama = kolom[idx_rt + 1][:60] if len(kolom) > idx_rt + 1 else None
        w = db.scalar(select(Warga).where(Warga.nomor == nomor))
        if w is None:
            db.add(Warga(desa_id=desa.id, rt_id=cocok[0].id, nomor=nomor, nama=nama, uji=uji == "ya", sumber="impor"))
        else:
            w.rt_id, w.nama, w.aktif = cocok[0].id, nama or w.nama, True
        masuk += 1
    db.commit()
    info = f"{masuk} warga diimpor" + (f"; baris gagal: {', '.join(map(str, gagal[:20]))}" if gagal else "")
    return _kembali(slug, info)


@router.post("/warga/{wid}/{aksi}")
def ubah_warga(
    slug: str,
    wid: int,
    aksi: str,
    request: Request,
    csrf: str = Form(""),
    admin: str = Depends(admin_wajib),
    db: Session = Depends(get_db),
):
    cek_csrf(request, csrf)
    desa = ambil_desa(db, slug)
    w = db.get(Warga, wid)
    if w is None or w.desa_id != desa.id or aksi not in ("uji", "aktif"):
        raise HTTPException(404)
    setattr(w, aksi, not getattr(w, aksi))
    db.commit()
    return _kembali(slug, "Data warga diperbarui")
