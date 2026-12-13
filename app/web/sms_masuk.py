"""Webhook SMS masuk dari gateway SMSGate."""

import hashlib
import hmac
import json
import secrets
import time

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

JEDA_TANDA_TANGAN = 300  # detik; webhook dengan X-Timestamp lebih jauh dari ini ditolak


def tanda_tangan_sah(mentah: bytes, signature: str, timestamp: str, kunci: str, now: float | None = None) -> bool:
    """Tanda tangan webhook SMSGate: X-Signature = hex HMAC-SHA256(kunci, isi mentah + X-Timestamp).

    Kunci = Signing Key di aplikasi SMSGate (Settings > Webhooks), diisi sama dengan SMS_WEBHOOK_TOKEN.
    """
    if not signature or not timestamp.isdigit() or not kunci:
        return False
    if abs((now if now is not None else time.time()) - int(timestamp)) > JEDA_TANDA_TANGAN:
        return False
    hitung = hmac.new(kunci.encode(), mentah + timestamp.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(hitung, signature.strip().lower())


@router.post("/sms/masuk")
async def sms_masuk(
    request: Request,
    x_sigap_token: str = Header(""),
    x_signature: str = Header(""),
    x_timestamp: str = Header(""),
    db: Session = Depends(get_db),
    client: MagmaClient = Depends(get_client),
):
    s = get_settings()
    mentah = await request.body()
    if not s.sms_webhook_token or not (
        secrets.compare_digest(x_sigap_token, s.sms_webhook_token)
        or tanda_tangan_sah(mentah, x_signature, x_timestamp, s.sms_webhook_token)
    ):
        raise HTTPException(401, "token webhook salah")
    try:
        body = json.loads(mentah)
    except ValueError:
        raise HTTPException(400, "isi webhook bukan JSON") from None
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
