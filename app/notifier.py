"""Antrean pesan keluar dan adapter kanal (SMS lewat SMSGate, ntfy).

Semua pesan masuk antrean dulu (tabel `pesan`), lalu worker mengirimnya berurutan menurut prioritas
dengan batas kecepatan, supaya HP gateway tidak tertahan batas 30 SMS / 30 menit bawaan Android.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Pesan, utcnow

log = logging.getLogger("sigap.notifier")
NOMOR_DEMO = "+62000"  # awalan nomor data demo; tidak ada nomor Indonesia sungguhan yang berawalan ini


def normalisasi_nomor(nomor: str) -> str:
    """'0812-3456 7890' / '62812...' / '+62812...' -> '+62812...'"""
    n = re.sub(r"[^\d+]", "", nomor or "")
    if n.startswith("+"):
        return n
    if n.startswith("0"):
        return "+62" + n[1:]
    if n.startswith("62"):
        return "+" + n
    return n


class SmsGateway:
    """Adapter SMSGate (github.com/capcom6/android-sms-gateway, Apache-2.0).

    Tanpa SMSGATE_URL, adapter berjalan dalam mode kering: pesan hanya dicatat.
    CATATAN: cocokkan bentuk body dengan versi SMSGate yang dipasang (docs.sms-gate.app) sebelum demo.
    """

    def __init__(self, s: Settings, transport: httpx.BaseTransport | None = None):
        self.s = s
        self._transport = transport

    @property
    def kering(self) -> bool:
        return not self.s.smsgate_url

    def kirim(self, nomor: str, teks: str) -> str:
        if self.kering:
            log.info("SMS (mode kering) ke %s: %s", nomor, teks)
            return "kering"
        try:
            with httpx.Client(timeout=15, transport=self._transport) as c:
                r = c.post(
                    f"{self.s.smsgate_url.rstrip('/')}/message",
                    auth=(self.s.smsgate_user, self.s.smsgate_password),
                    json={"textMessage": {"text": teks}, "phoneNumbers": [nomor]},
                )
        except httpx.HTTPError as e:
            log.warning("SMSGate gagal: %s", e)
            return "gagal"
        return "terkirim" if r.status_code in (200, 201, 202) else "gagal"


class Ntfy:
    """Adapter ntfy (Apache-2.0 / GPLv2): alternatif open source untuk notifikasi petugas."""

    def __init__(self, s: Settings, transport: httpx.BaseTransport | None = None):
        self.s = s
        self._transport = transport

    def kirim(self, topik: str, teks: str, prioritas: int) -> str:
        if not self.s.ntfy_url:
            return "kering"
        try:
            with httpx.Client(timeout=15, transport=self._transport) as c:
                r = c.post(
                    f"{self.s.ntfy_url.rstrip('/')}/{topik}",
                    content=teks.encode(),
                    headers={"Title": "PULIH", "Priority": "5" if prioritas <= 2 else "3"},
                )
        except httpx.HTTPError:
            return "gagal"
        return "terkirim" if r.status_code == 200 else "gagal"


def antre(
    db: Session,
    kanal: str,
    tujuan: str,
    isi: str,
    prioritas: int = 5,
    simulasi: bool = False,
    aktivasi_id: int | None = None,
    perubahan_id: int | None = None,
) -> Pesan:
    p = Pesan(
        kanal=kanal,
        tujuan=tujuan,
        isi=isi,
        prioritas=prioritas,
        simulasi=simulasi,
        aktivasi_id=aktivasi_id,
        perubahan_id=perubahan_id,
    )
    db.add(p)
    return p


def kirim_antrean(
    db: Session, s: Settings, now: datetime | None = None, sms: SmsGateway | None = None, ntfy: Ntfy | None = None
) -> int:
    """Kirim pesan antre. SMS dibatasi `sms_per_menit`; ntfy tanpa batas. Mengembalikan jumlah yang diproses."""
    now = now or utcnow()
    sms = sms or SmsGateway(s)
    ntfy = ntfy or Ntfy(s)
    terkirim_semenit = (
        db.scalar(
            select(func.count())
            .select_from(Pesan)
            .where(Pesan.kanal == "sms", Pesan.status == "terkirim", Pesan.dikirim_pada > now - timedelta(minutes=1))
        )
        or 0
    )
    jatah_sms = max(0, s.sms_per_menit - terkirim_semenit) if not sms.kering else 10_000
    antrean = db.scalars(select(Pesan).where(Pesan.status == "antre").order_by(Pesan.prioritas, Pesan.id)).all()
    n = 0
    for p in antrean:
        if p.tujuan.startswith(NOMOR_DEMO):  # nomor demo tidak valid: jangan pernah dikirim ke gateway
            p.status, p.dikirim_pada = "demo", now
            n += 1
            continue
        if p.kanal == "sms":
            if jatah_sms <= 0:
                continue
            p.status = sms.kirim(p.tujuan, p.isi)
            jatah_sms -= 1
        elif p.kanal == "ntfy":
            p.status = ntfy.kirim(p.tujuan, p.isi, p.prioritas)
        else:
            p.status = "gagal"
        p.dikirim_pada = now
        n += 1
    db.commit()
    return n
