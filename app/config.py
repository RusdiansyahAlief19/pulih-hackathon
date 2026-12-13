"""Konfigurasi aplikasi. Semua nilai rahasia dibaca dari environment / .env (aturan 2.5)."""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # "contoh" = pakai contoh respons dari dokumentasi Postman (untuk pengembangan, diberi banner).
    # "live"   = panggil API MAGMA sungguhan dari server.
    magma_mode: Literal["contoh", "live"] = "contoh"
    magma_base_url: str = "https://vsi.esdm.go.id/data"
    magma_app_id: str = ""
    magma_secret_key: str = ""

    # Kunci Fernet untuk mengenkripsi token MAGMA di database.
    fernet_key: str = ""

    # Aturan 3.4: polling minimal 3 detik. Kita pakai 60 detik.
    poll_seconds: int = 60
    # Lewat batas ini, data diberi label "DATA LAMA" (aturan 8.4).
    stale_seconds: int = 600

    secret_key: str = "ganti-di-env"  # noqa: S105 - placeholder; nilai asli dari .env
    session_https_only: bool = False
    database_url: str = "sqlite:///./sigap.db"

    admin_email: str = ""
    admin_password: str = ""

    # Webhook SMS masuk dari gateway SMSGate harus membawa header X-Sigap-Token ini.
    sms_webhook_token: str = ""
    # Gateway SMSGate (mode lokal/privat). Kosong = mode kering: SMS hanya dicatat, tidak dikirim.
    smsgate_url: str = ""
    smsgate_user: str = ""
    smsgate_password: str = ""

    # Batas kecepatan SMS keluar. Bawaan Android 30 SMS / 30 menit per aplikasi; naikkan lewat adb lalu atur di sini.
    sms_per_menit: int = 30
    # ntfy (alternatif open source untuk notifikasi petugas). Kosong = tidak dipakai.
    ntfy_url: str = ""

    # Menit tunggu balasan warga sebelum daftar "belum membalas" dikirim ke ketua RT sebagai tugas jemput.
    absen_menit: int = 15
    # Batas waktu bawaan tugas petugas (menit). Pengingat di separuh waktu, eskalasi saat habis.
    tugas_menit: int = 30

    # true = worker berjalan di dalam proses web (praktis untuk lokal). Produksi: kontainer worker terpisah.
    worker_embedded: bool = False

    # Nama layer KRB di GeoServer MAGMA (diberikan PVMBG lewat kanal resmi). Kosong = lapisan KRB tidak ditampilkan.
    krb_wms_layer: str = ""

    public_base_url: str = "http://localhost:8000"

    # Kartu Rumah Saya: endpoint my-location MAGMA publik (tanpa token). true = tetap dicoba langsung
    # walaupun MAGMA_MODE=contoh. false = pakai contoh respons dokumentasi (untuk tes tanpa internet).
    lokasi_publik_live: bool = True

    # Diisi otomatis oleh Render: dipakai sebagai alamat publik kalau PUBLIC_BASE_URL tidak diatur.
    render_external_url: str = ""

    @field_validator("database_url")
    @classmethod
    def _driver_postgres(cls, v: str) -> str:
        """Alamat dari Neon dan sejenisnya berawalan postgresql://. Pakai driver psycopg 3 yang terpasang."""
        for awalan in ("postgres://", "postgresql://"):
            if v.startswith(awalan):
                return "postgresql+psycopg://" + v[len(awalan) :]
        return v

    @model_validator(mode="after")
    def _alamat_render(self):
        if self.render_external_url and self.public_base_url == "http://localhost:8000":
            self.public_base_url = self.render_external_url
        return self

    @field_validator("poll_seconds")
    @classmethod
    def _poll_min_3(cls, v: int) -> int:
        if v < 3:
            raise ValueError("poll_seconds minimal 3 detik (Ketentuan Teknis 3.4)")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
