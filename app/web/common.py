from io import BytesIO
from pathlib import Path

import qrcode
import qrcode.image.svg
from fastapi import Depends, HTTPException
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aturan import LABEL_KRB
from app.config import get_settings
from app.db import get_db
from app.magma.client import MagmaClient
from app.models import Desa, utcnow
from app.pasca import DISCLAIMER, KONDISI, SUMBER_LAPANGAN, SUMBER_RESMI
from app.waktu import SINGKATAN, lokal, lokal_pendek

templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
templates.env.filters["lokal"] = lokal
templates.env.filters["lokal_pendek"] = lokal_pendek


def krb_wms_aktif() -> bool:
    s = get_settings()
    return s.magma_mode == "live" and bool(s.krb_wms_layer)


templates.env.globals.update(
    krb_wms_aktif=krb_wms_aktif,
    SUMBER_RESMI=SUMBER_RESMI,
    DISCLAIMER=DISCLAIMER,
    SUMBER_LAPANGAN=SUMBER_LAPANGAN,
    KONDISI=KONDISI,
    SINGKATAN=SINGKATAN,
    LABEL_KRB=LABEL_KRB,
    sekarang=utcnow,
)


def get_client(db: Session = Depends(get_db)) -> MagmaClient:
    return MagmaClient(get_settings(), db)


def ambil_desa(db: Session, slug: str) -> Desa:
    desa = db.scalar(select(Desa).where(Desa.slug == slug))
    if desa is None:
        raise HTTPException(404, "Desa tidak ditemukan")
    return desa


def qr_svg(url: str) -> Markup:
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=1)
    buf = BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    svg = svg[svg.find("<svg") :]  # buang deklarasi XML
    return Markup(svg)  # nosec B704  # noqa: S704 - SVG dibuat pustaka qrcode dari URL milik server, bukan masukan pengguna
