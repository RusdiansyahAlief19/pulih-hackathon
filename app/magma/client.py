"""Klien MAGMA Open API v2.

Aturan yang dijaga di sini (Ketentuan Teknis):
- 2.3 / 3.2: login sekali, token disimpan terenkripsi lalu dipakai ulang; login ulang hanya saat 401
  dan tidak pernah lebih dari 1x per jam.
- 3.4: setiap respons disimpan sebagai snapshot bertanda waktu (cache); permintaan ulang hanya kalau
  cache sudah lewat TTL.
- 5.1: hanya endpoint yang tercantum di dokumentasi resmi.
- 8.2 / 8.3: data status diteruskan apa adanya, tidak diubah atau ditafsirkan.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Snapshot, TokenMagma, utcnow
from app.waktu import as_utc

FIXTURES = Path(__file__).parent / "fixtures"

# Label level persis seperti contoh di dokumentasi endpoint status-date ("Level I (Normal)", dst).
# Di mode live label diambil langsung dari endpoint /api/v2/volcano/list/status-date.
LABEL_LEVEL_DOKUMENTASI = {
    1: "Level I (Normal)",
    2: "Level II (Waspada)",
    3: "Level III (Siaga)",
    4: "Level IV (Awas)",
}

TTL = {
    "gempa": 300,
    "volcano_list": 60,
    "status_date": 300,
    "ven": 300,  # VEN tiap 5 menit (rancangan PULIH)
    "var": 900,
    "press": 1800,
}


class MagmaError(RuntimeError):
    pass


class MagmaHTTPError(MagmaError):
    def __init__(self, pesan: str, status: int):
        super().__init__(pesan)
        self.status = status


log = logging.getLogger("sigap.magma")
_FILTER_VEN_GAGAL: dict[str, datetime] = {}  # kode -> jangan coba /ven/filter lagi sebelum waktu ini


@dataclass
class StatusGunung:
    kode: str
    nama: str
    level: int
    label: str
    berlaku_sejak: date | None
    zona_waktu: str
    fetched_at: datetime
    stale: bool
    mode: str
    lat: float | None = None
    lon: float | None = None


@dataclass
class Rekomendasi:
    teks: str
    jenis: str  # "VEN" atau "VAR"
    terbit: datetime | None  # UTC
    url: str | None


class MagmaClient:
    def __init__(self, settings: Settings, db: Session, transport: httpx.BaseTransport | None = None):
        self.s = settings
        self.db = db
        self._transport = transport

    # ---------- cache ----------
    def _snapshot_terbaru(self, jenis: str) -> Snapshot | None:
        return self.db.scalars(
            # Data contoh dan data asli tidak pernah tercampur walau database yang sama dipakai di kedua mode.
            select(Snapshot)
            .where(Snapshot.jenis == jenis, Snapshot.mode == self.s.magma_mode)
            .order_by(Snapshot.fetched_at.desc())
            .limit(1)
        ).first()

    def _simpan(self, jenis: str, payload) -> Snapshot:
        snap = Snapshot(jenis=jenis, payload=json.dumps(payload, ensure_ascii=False), mode=self.s.magma_mode)
        self.db.add(snap)
        self.db.commit()
        return snap

    def _ambil(self, jenis: str, ttl_key: str, loader) -> tuple[object, datetime]:
        """Kembalikan (payload, fetched_at). Pakai cache kalau masih segar; kalau gagal ambil, pakai cache lama."""
        snap = self._snapshot_terbaru(jenis)
        now = utcnow()
        if snap and (now - as_utc(snap.fetched_at)).total_seconds() < TTL[ttl_key]:
            return json.loads(snap.payload), as_utc(snap.fetched_at)
        try:
            payload = loader()
        except (httpx.HTTPError, MagmaError):
            if snap:  # tetap jalan dengan data terakhir; tampilan akan memberi label DATA LAMA
                return json.loads(snap.payload), as_utc(snap.fetched_at)
            raise
        snap = self._simpan(jenis, payload)
        return payload, as_utc(snap.fetched_at)

    def is_stale(self, fetched_at: datetime) -> bool:
        return (utcnow() - as_utc(fetched_at)).total_seconds() > self.s.stale_seconds

    # ---------- HTTP ----------
    def _http(self) -> httpx.Client:
        return httpx.Client(base_url=self.s.magma_base_url, timeout=15, transport=self._transport)

    def _fernet(self) -> Fernet:
        if not self.s.fernet_key:
            raise MagmaError("FERNET_KEY belum diisi di .env")
        return Fernet(self.s.fernet_key.encode())

    def _token(self, paksa_login: bool = False) -> str:
        row = self.db.get(TokenMagma, 1)
        if row and row.token_enc and not paksa_login:
            return self._fernet().decrypt(row.token_enc.encode()).decode()
        # Email kredensial panitia: "Login dibatasi 1 permintaan per jam per kredensial", termasuk yang gagal.
        if row and row.last_login_attempt and utcnow() - as_utc(row.last_login_attempt) < timedelta(hours=1):
            boleh = as_utc(row.last_login_attempt) + timedelta(hours=1, minutes=1)
            raise MagmaError(
                "Login MAGMA dibatasi 1 permintaan per jam per kredensial; coba lagi setelah "
                f"{boleh.astimezone(ZoneInfo('Asia/Jakarta')):%H.%M} WIB"
            )
        if not (self.s.magma_app_id and self.s.magma_secret_key):
            raise MagmaError("MAGMA_APP_ID / MAGMA_SECRET_KEY belum diisi di .env")
        host = (urlparse(self.s.magma_base_url).netloc or "").lower()
        if not self.s.magma_base_url.startswith("https://") or not host or "postman" in host:
            # Jangan pernah mengirim kunci ke alamat yang bukan server API (mis. halaman dokumentasi).
            raise MagmaError("MAGMA_BASE_URL harus alamat server API MAGMA (https://...), bukan halaman dokumentasi")
        row = row or TokenMagma(id=1)
        row.last_login_attempt = utcnow()
        self.db.add(row)
        self.db.commit()
        with self._http() as c:
            r = c.post(
                "/api/login/stakeholder",
                params={"app_id": self.s.magma_app_id, "secret_key": self.s.magma_secret_key},
            )
        if r.status_code != 200:
            petunjuk = {
                401: "ditolak server",
                403: "app_id belum diizinkan",
                422: "app_id atau secret_key kosong/salah format",
                429: "terlalu sering login, tunggu sesuai Retry-After",
            }.get(r.status_code, "cek MAGMA_BASE_URL")
            raise MagmaError(f"Login MAGMA gagal ({r.status_code}: {petunjuk}). Pesan server: {self._pesan_server(r)}")
        data = r.json()
        row.token_enc = self._fernet().encrypt(data["token"].encode()).decode()
        row.expired_at = data.get("expired_at")
        self.db.commit()
        return data["token"]

    def _pesan_server(self, r: httpx.Response) -> str:
        """Pesan galat dari server untuk diagnosis, tanpa kunci: app_id/secret_key disensor, dipotong 300 karakter."""
        teks = " ".join((r.text or "").split())
        for rahasia in (self.s.magma_secret_key, self.s.magma_app_id):
            if rahasia and len(rahasia) >= 8:  # kunci asli panjang; nilai pendek bukan kunci
                teks = teks.replace(rahasia, "[disensor]")
        info = f"{r.request.method} {r.request.url.copy_with(query=None)}"
        return f"{teks[:300] or '(kosong)'} [{info}]"

    def _get(self, path: str, params: dict | None = None, auth: bool = True):
        headers = {"Authorization": f"Bearer {self._token()}"} if auth else {}
        with self._http() as c:
            r = c.get(path, params=params, headers=headers)
            if r.status_code == 401 and auth:
                headers = {"Authorization": f"Bearer {self._token(paksa_login=True)}"}
                r = c.get(path, params=params, headers=headers)
        if r.status_code != 200:
            raise MagmaHTTPError(
                f"MAGMA {path} -> {r.status_code}. Pesan server: {self._pesan_server(r)}", r.status_code
            )
        return r.json()

    @staticmethod
    def _fixture(nama: str):
        return json.loads((FIXTURES / nama).read_text(encoding="utf-8"))

    # ---------- endpoint ----------
    def daftar_gunung(self) -> tuple[list[dict], datetime]:
        if self.s.magma_mode == "contoh":
            loader = lambda: self._fixture("volcano_list.json")  # noqa: E731
        else:
            loader = lambda: self._get("/api/v2/volcano/list")  # noqa: E731
        return self._ambil("volcano_list", "volcano_list", loader)

    def _label_level(self) -> dict[str, str]:
        """Peta nama gunung -> label level, langsung dari endpoint status-date (mode live)."""
        if self.s.magma_mode == "contoh":
            return {}
        payload, _ = self._ambil("status_date", "status_date", lambda: self._get("/api/v2/volcano/list/status-date"))
        hasil = {}
        for grup in payload.get("latest", []):
            for g in grup.get("daftar_gunungapi", []):
                hasil[g["name"]] = grup["status"]
        return hasil

    def status_gunung(self, kode: str) -> StatusGunung:
        daftar, fetched_at = self.daftar_gunung()
        g = next((v for v in daftar if v.get("ga_code") == kode), None)
        if g is None:
            raise MagmaError(f"Gunung {kode} tidak ada di daftar MAGMA")
        level = int(g["ga_status"])
        label = self._label_level().get(g["ga_nama_gapi"]) or LABEL_LEVEL_DOKUMENTASI[level]
        since = g.get("since") or {}
        berlaku = date.fromisoformat(since["date"]) if since.get("date") else None
        return StatusGunung(
            kode=kode,
            nama=g["ga_nama_gapi"],
            level=level,
            label=label,
            berlaku_sejak=berlaku,
            zona_waktu=since.get("timezone") or "Asia/Jakarta",
            fetched_at=fetched_at,
            stale=self.is_stale(fetched_at),
            mode=self.s.magma_mode,
            lat=g.get("ga_lat_gapi"),
            lon=g.get("ga_lon_gapi"),
        )

    def ven_terbaru(self, kode: str) -> dict | None:
        """VEN terbaru satu gunung: riwayat 30 hari dari /ven/filter (server menuntut end_date sebelum hari ini)
        digabung dengan daftar VEN umum terbaru (memuat kejadian hari ini). Diambil yang paling baru."""
        if self.s.magma_mode == "contoh":
            payload, _ = self._ambil(f"ven:{kode}", "ven", lambda: self._fixture("ven_list.json"))
            items = [v for v in payload.get("data", []) if v.get("code_ga") == kode]
            return max(items, key=lambda v: v.get("iso_datetime") or "", default=None)
        items = [v for v in self.letusan_terkini() if v.get("code_ga") == kode]
        # Server menolak end_date yang tidak "sebelum hari ini" menurut jam server (UTC).
        # Kemarin menurut UTC selalu sah, juga kalau server memakai WIB.
        # Kejadian sejak itu tetap terbaca dari daftar VEN umum di atas.
        kemarin = datetime.now(timezone.utc).date() - timedelta(days=1)
        params = {"code": kode, "start_date": str(kemarin - timedelta(days=29)), "end_date": str(kemarin)}
        if utcnow() >= _FILTER_VEN_GAGAL.get(kode, datetime.min.replace(tzinfo=timezone.utc)):
            try:
                payload, _ = self._ambil(
                    f"ven:{kode}:{params['end_date']}", "ven", lambda: self._get("/api/v2/volcano/ven/filter", params)
                )
                items += [v for v in payload.get("data", []) if v.get("code_ga") == kode]
            except MagmaHTTPError as e:
                if not 400 <= e.status < 500:
                    raise
                # Ditolak: jangan ulangi tiap permintaan; daftar VEN umum tetap dipakai.
                log.warning("VEN filter %s ditolak, pakai daftar VEN umum saja selama 1 jam: %s", kode, e)
                _FILTER_VEN_GAGAL[kode] = utcnow() + timedelta(hours=1)
        return max(items, key=lambda v: v.get("iso_datetime") or "", default=None)

    def var_terbaru(self, kode: str) -> dict | None:
        if self.s.magma_mode == "contoh":
            nama = f"var_{kode}.json"
            if not (FIXTURES / nama).exists():
                return None
            loader = lambda: self._fixture(nama)  # noqa: E731
        else:
            loader = lambda: self._get(f"/api/v2/volcano/var/{kode}")  # noqa: E731
        payload, _ = self._ambil(f"var:{kode}", "var", loader)
        data = payload.get("data") or []
        return data[0] if data else None

    def rekomendasi_terbaru(self, kode: str, zona_waktu: str) -> Rekomendasi | None:
        """Teks rekomendasi PVMBG terbaru dari VEN atau VAR, dipilih yang paling baru. Teks tidak diubah."""
        kandidat: list[Rekomendasi] = []
        galat: list[MagmaError] = []
        try:  # satu sumber gagal tidak boleh menjatuhkan sumber lain
            ven = self.ven_terbaru(kode)
        except MagmaError as e:
            ven = None
            galat.append(e)
        if ven and ven.get("rekomendasi"):
            terbit = (
                datetime.fromisoformat(ven["iso_datetime"].replace("Z", "+00:00")) if ven.get("iso_datetime") else None
            )
            kandidat.append(Rekomendasi(ven["rekomendasi"], "VEN", terbit, (ven.get("share") or {}).get("url")))
        try:
            var = self.var_terbaru(kode)
        except MagmaError as e:
            var = None
            galat.append(e)
        if var and (var.get("laporan_terakhir") or {}).get("rekomendasi"):
            lap = var["laporan_terakhir"]
            kandidat.append(
                Rekomendasi(
                    lap["rekomendasi"],
                    "VAR",
                    _waktu_noticenumber(lap.get("noticenumber"), zona_waktu),
                    (var.get("share") or {}).get("url"),
                )
            )
        if not kandidat:
            if len(galat) == 2:  # kedua sumber gagal: katakan tidak tersedia, jangan "belum ada"
                raise galat[-1]
            return None
        return max(kandidat, key=lambda r: r.terbit or datetime.min.replace(tzinfo=timezone.utc))

    def letusan_terkini(self) -> list[dict]:
        """Daftar VEN terbaru di seluruh Indonesia (halaman pertama), untuk peta nasional."""
        if self.s.magma_mode == "contoh":
            loader = lambda: self._fixture("ven_list.json")  # noqa: E731
        else:
            loader = lambda: self._get("/api/v2/volcano/ven", {"page": 1})  # noqa: E731
        payload, _ = self._ambil("ven:semua", "ven", loader)
        return payload.get("data", [])

    def gempa_terbaru(self) -> dict | None:
        """Kajian geologi gempa bumi terbaru dari PVMBG (bukan peringatan dini)."""
        if self.s.magma_mode == "contoh":
            loader = lambda: self._fixture("earthquake_latest.json")  # noqa: E731
        else:
            loader = lambda: self._get("/api/v2/earthquake-tsunami/latest")  # noqa: E731
        payload, _ = self._ambil("gempa:terbaru", "gempa", loader)
        return payload.get("data")

    def label_level(self) -> dict[str, str]:
        return self._label_level()

    def laporan_khusus(self, kode: str) -> list[dict]:
        if self.s.magma_mode == "contoh":
            loader = lambda: self._fixture("press_release.json")  # noqa: E731
        else:
            loader = lambda: self._get("/api/v2/press-release", {"volcode": kode, "limit": 5})  # noqa: E731
        payload, _ = self._ambil(f"press:{kode}", "press", loader)
        return [p for p in payload.get("data", []) if (p.get("volcano") or {}).get("code") == kode]

    def zona_lokasi(self, lat: float, lon: float) -> dict:
        """Endpoint publik my-location (tanpa token). Dipanggil saat setup dusun, hasilnya disimpan di Dusun."""
        if self.s.magma_mode == "contoh":
            return self._fixture("my_location.json")["data"]
        payload = self._get("/api/public/geohazard/my-location", {"lat": lat, "lng": lon}, auth=False)
        if not payload.get("success"):
            raise MagmaError("my-location tidak berhasil")
        return payload["data"]

    def zona_titik(self, lat: float, lon: float) -> tuple[dict | None, str]:
        """Zona untuk Kartu Rumah Saya. Kembalikan (data, asal): asal "magma", "contoh", atau "gagal".

        Endpoint my-location publik (tanpa token), jadi di mode contoh pun dicoba langsung kalau
        LOKASI_PUBLIK_LIVE=true. Koordinat tidak disimpan ke database (hanya cache memori, dibulatkan ~100 m).
        """
        kunci = (round(lat, 3), round(lon, 3))
        if kunci in _CACHE_TITIK:
            return _CACHE_TITIK[kunci]
        if self.s.magma_mode == "contoh" and not self.s.lokasi_publik_live:
            return self._fixture("my_location.json")["data"], "contoh"
        try:
            with httpx.Client(base_url=self.s.magma_base_url, timeout=6, transport=self._transport) as c:
                r = c.get("/api/public/geohazard/my-location", params={"lat": kunci[0], "lng": kunci[1]})
            payload = r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            payload = {}
        if not payload.get("success"):
            return None, "gagal"  # jangan di-cache: coba lagi lain kali
        hasil = (payload["data"], "magma")
        if len(_CACHE_TITIK) > 2000:
            _CACHE_TITIK.clear()
        _CACHE_TITIK[kunci] = hasil
        return hasil


_CACHE_TITIK: dict[tuple[float, float], tuple[dict | None, str]] = {}


def jarak_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Jarak garis lurus (haversine) dalam km."""
    from math import asin, cos, radians, sin, sqrt

    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


def _waktu_noticenumber(nomor: str | None, zona_waktu: str) -> datetime | None:
    """noticenumber VAR berbentuk YYYYMMDDHHMM waktu lokal gunung; '2400' = akhir hari."""
    if not nomor or len(nomor) != 12 or not nomor.isdigit():
        return None
    d = date(int(nomor[:4]), int(nomor[4:6]), int(nomor[6:8]))
    jam, menit = int(nomor[8:10]), int(nomor[10:12])
    tambah = timedelta(days=1) if jam == 24 else timedelta(0)
    jam = 0 if jam == 24 else jam
    lokal = datetime(d.year, d.month, d.day, jam, menit, tzinfo=ZoneInfo(zona_waktu)) + tambah
    return lokal.astimezone(timezone.utc)


def krb_dari_zona(zona: dict) -> int:
    """Ambil level KRB dari hasil my-location. volcano_advisory (pemodelan) sengaja diabaikan."""
    v = zona.get("volcano")
    return int(v["indga"]) if v and v.get("indga") else 0
