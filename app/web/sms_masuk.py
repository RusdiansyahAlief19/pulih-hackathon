"""Webhook SMS masuk dari gateway SMSGate."""

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.kabar import pecah_sms
from app.magma.client import MagmaClient
from app.models import SmsLog
from app.notifier import antre, normalisasi_nomor
from app.sms import tangani_sms
from app.web.common import get_client

router = APIRouter()


@router.post("/sms/masuk")
async def sms_masuk(
    request: Request,
    x_sigap_token: str = Header(""),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    s = get_settings()
    if not s.sms_webhook_token or not secrets.compare_digest(x_sigap_token, s.sms_webhook_token):
        raise HTTPException(401, "token webhook salah")
    body = await request.json()
    # Bentuk webhook SMSGate: {"event": "sms:received", "payload": {"message": ..., "phoneNumber": ...}}
    p = body.get("payload", body) if isinstance(body, dict) else {}
    teks = str(p.get("message", ""))[:320]
    nomor = normalisasi_nomor(str(p.get("phoneNumber", ""))[:30])
    if not nomor:
        raise HTTPException(400, "nomor pengirim kosong")
    db.add(SmsLog(arah="masuk", nomor=nomor, isi=teks))
    balasan = tangani_sms(db, s, client, nomor, teks)
    bagian = pecah_sms(balasan)  # rekomendasi panjang dikirim berurutan (1/3, 2/3, ...), tidak dipotong
    for b in bagian:
        antre(db, "sms", nomor, b, prioritas=3)
    db.commit()
    return {"balasan": balasan, "bagian": bagian}
