"""Model data. Semua waktu disimpan dalam UTC.

Data pribadi minimal (UU 27/2022): warga hanya nomor HP, RT, dan nama panggilan opsional yang
didaftarkan sendiri (SMS DAFTAR) atau diimpor desa. Tidak ada NIK, alamat, atau data kesehatan.
"""

import secrets
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def token_acak() -> str:
    return secrets.token_urlsafe(16)  # 128 bit


class Admin(Base):
    __tablename__ = "admin"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Desa(Base):
    __tablename__ = "desa"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    nama: Mapped[str] = mapped_column(String(200))
    kode_wilayah: Mapped[str | None] = mapped_column(String(20))
    kode_gunung: Mapped[str] = mapped_column(String(10))  # ga_code MAGMA, mis. SMR
    zona_waktu: Mapped[str] = mapped_column(String(40), default="Asia/Jakarta")
    nomor_sms: Mapped[str | None] = mapped_column(String(30))  # nomor HP gateway
    nomor_bpbd: Mapped[str | None] = mapped_column(String(30))
    fiktif: Mapped[bool] = mapped_column(Boolean, default=False)
    token_toa: Mapped[str] = mapped_column(String(40), default=token_acak)
    token_pantau: Mapped[str] = mapped_column(String(40), default=token_acak)
    dusun: Mapped[list["Dusun"]] = relationship(back_populates="desa", order_by="Dusun.urutan")


class Dusun(Base):
    __tablename__ = "dusun"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"))
    urutan: Mapped[int] = mapped_column(Integer, default=0)
    nama: Mapped[str] = mapped_column(String(120))
    kode: Mapped[str] = mapped_column(String(20))  # dipakai di SMS, mis. DUSUN2
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    krb: Mapped[int | None] = mapped_column(Integer)  # 0 = di luar KRB, 1..3, None = belum diketahui
    krb_sumber: Mapped[str | None] = mapped_column(String(120))
    titik_kumpul: Mapped[str | None] = mapped_column(String(200))
    desa: Mapped[Desa] = relationship(back_populates="dusun")
    rt: Mapped[list["RT"]] = relationship(back_populates="dusun", order_by="RT.kode")
    laporan: Mapped[list["LaporanKondisi"]] = relationship(
        back_populates="dusun", order_by="LaporanKondisi.dilaporkan_pada.desc()"
    )


class RT(Base):
    __tablename__ = "rt"
    __table_args__ = (UniqueConstraint("dusun_id", "kode"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dusun_id: Mapped[int] = mapped_column(ForeignKey("dusun.id"))
    kode: Mapped[str] = mapped_column(String(20))  # mis. RT03, dipakai di SMS DAFTAR RT03
    titik_kumpul: Mapped[str | None] = mapped_column(String(200))
    rentan_kk: Mapped[int] = mapped_column(Integer, default=0)  # jumlah KK butuh pendampingan, tanpa nama
    dusun: Mapped[Dusun] = relationship(back_populates="rt")
    warga: Mapped[list["Warga"]] = relationship(back_populates="rt")


class Warga(Base):
    __tablename__ = "warga"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"))
    rt_id: Mapped[int] = mapped_column(ForeignKey("rt.id"))
    nomor: Mapped[str] = mapped_column(String(20), unique=True)
    nama: Mapped[str | None] = mapped_column(String(60))
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    uji: Mapped[bool] = mapped_column(Boolean, default=False)  # hanya nomor uji yang menerima SIMULASI
    sumber: Mapped[str] = mapped_column(String(20), default="sms")  # sms / impor
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    rt: Mapped[RT] = relationship(back_populates="warga")


class Petugas(Base):
    __tablename__ = "petugas"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"))
    jabatan: Mapped[str] = mapped_column(String(80))  # mis. Kadus 1, Ketua RT03, Babinsa, Posko
    nama: Mapped[str | None] = mapped_column(String(80))
    nomor: Mapped[str] = mapped_column(String(20))
    ntfy_topik: Mapped[str | None] = mapped_column(String(80))
    dusun_id: Mapped[int | None] = mapped_column(ForeignKey("dusun.id"))
    rt_id: Mapped[int | None] = mapped_column(ForeignKey("rt.id"))
    cadangan_id: Mapped[int | None] = mapped_column(ForeignKey("petugas.id"))
    uji: Mapped[bool] = mapped_column(Boolean, default=False)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    cadangan: Mapped["Petugas | None"] = relationship(remote_side="Petugas.id")
    rt: Mapped[RT | None] = relationship()
    dusun: Mapped[Dusun | None] = relationship()


class Aktivasi(Base):
    """Satu kejadian: perubahan level dari MAGMA, atau latihan SIMULASI."""

    __tablename__ = "aktivasi"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"))
    level: Mapped[int] = mapped_column(Integer)
    level_sebelum: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(40))
    simulasi: Mapped[bool] = mapped_column(Boolean, default=False)
    minta_absen: Mapped[bool] = mapped_column(Boolean, default=False)
    batas_absen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    jemput_dibuat: Mapped[bool] = mapped_column(Boolean, default=False)
    # Demo otomatis (hanya untuk SIMULASI): balasan warga/petugas uji dibuat sistem agar latihan terlihat berjalan.
    autopilot: Mapped[bool] = mapped_column(Boolean, default=False)
    dibuat_oleh: Mapped[str] = mapped_column(String(200))  # "MAGMA" atau email admin
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ditutup_pada: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    desa: Mapped[Desa] = relationship()
    absen: Mapped[list["Absen"]] = relationship(back_populates="aktivasi")
    tugas: Mapped[list["Tugas"]] = relationship(back_populates="aktivasi")


class Absen(Base):
    __tablename__ = "absen"
    __table_args__ = (UniqueConstraint("aktivasi_id", "warga_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    aktivasi_id: Mapped[int] = mapped_column(ForeignKey("aktivasi.id"))
    warga_id: Mapped[int] = mapped_column(ForeignKey("warga.id"))
    status: Mapped[str] = mapped_column(String(20), default="belum")  # belum / aman / jemput
    dibalas_pada: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    aktivasi: Mapped[Aktivasi] = relationship(back_populates="absen")
    warga: Mapped[Warga] = relationship()


class Tugas(Base):
    __tablename__ = "tugas"
    id: Mapped[int] = mapped_column(primary_key=True)
    aktivasi_id: Mapped[int] = mapped_column(ForeignKey("aktivasi.id"))
    petugas_id: Mapped[int] = mapped_column(ForeignKey("petugas.id"))
    jenis: Mapped[str] = mapped_column(String(20))  # siaga / jemput
    rt_id: Mapped[int | None] = mapped_column(ForeignKey("rt.id"))
    isi: Mapped[str] = mapped_column(Text)
    prioritas: Mapped[str] = mapped_column(String(10), default="penting")  # segera / penting / biasa
    batas: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # terkirim / selesai / butuh_bantuan / tidak_bisa / lewat_batas
    status: Mapped[str] = mapped_column(String(20), default="terkirim")
    catatan: Mapped[str | None] = mapped_column(String(200))
    ditandai_oleh: Mapped[str | None] = mapped_column(String(200))
    selesai_pada: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    diingatkan: Mapped[bool] = mapped_column(Boolean, default=False)
    dieskalasi: Mapped[bool] = mapped_column(Boolean, default=False)
    induk_id: Mapped[int | None] = mapped_column(ForeignKey("tugas.id"))
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    aktivasi: Mapped[Aktivasi] = relationship(back_populates="tugas")
    petugas: Mapped[Petugas] = relationship()
    rt: Mapped[RT | None] = relationship()


class Pesan(Base):
    """Antrean pesan keluar. Worker mengirim berurutan menurut prioritas, dengan batas kecepatan."""

    __tablename__ = "pesan"
    id: Mapped[int] = mapped_column(primary_key=True)
    kanal: Mapped[str] = mapped_column(String(10))  # sms / ntfy
    tujuan: Mapped[str] = mapped_column(String(120))
    isi: Mapped[str] = mapped_column(Text)
    prioritas: Mapped[int] = mapped_column(Integer, default=5)  # 1 = paling dulu
    status: Mapped[str] = mapped_column(String(20), default="antre")  # antre / terkirim / kering / gagal
    simulasi: Mapped[bool] = mapped_column(Boolean, default=False)
    aktivasi_id: Mapped[int | None] = mapped_column(ForeignKey("aktivasi.id"))
    perubahan_id: Mapped[int | None] = mapped_column(Integer, index=True)  # kabar Pantau Perubahan (jejak kecepatan)
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    dikirim_pada: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PerintahToa(Base):
    __tablename__ = "perintah_toa"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"))
    naskah: Mapped[str] = mapped_column(Text)
    simulasi: Mapped[bool] = mapped_column(Boolean, default=False)
    dibuat_oleh: Mapped[str] = mapped_column(String(200))
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StatusTerakhir(Base):
    """Level terakhir yang sudah diproses per gunung, untuk mendeteksi perubahan."""

    __tablename__ = "status_terakhir"
    kode_gunung: Mapped[str] = mapped_column(String(10), primary_key=True)
    level: Mapped[int] = mapped_column(Integer)
    ven_id: Mapped[str | None] = mapped_column(String(60))
    diperbarui: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LaporanKondisi(Base):
    """Laporan lapangan kondisi dusun pasca-bencana. Bukan data PVMBG: selalu diberi label sumbernya."""

    __tablename__ = "laporan_kondisi"
    id: Mapped[int] = mapped_column(primary_key=True)
    dusun_id: Mapped[int] = mapped_column(ForeignKey("dusun.id"))
    kondisi: Mapped[str] = mapped_column(String(30))
    sumber_laporan: Mapped[str] = mapped_column(String(60))
    catatan: Mapped[str | None] = mapped_column(String(200))
    dilaporkan_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    dicatat_oleh: Mapped[str] = mapped_column(String(200))
    dusun: Mapped[Dusun] = relationship(back_populates="laporan")


class Snapshot(Base):
    """Cache respons MAGMA bertanda waktu (aturan 3.4 dan 8.4). Sekaligus bukti data apa yang ditampilkan."""

    __tablename__ = "snapshot"
    id: Mapped[int] = mapped_column(primary_key=True)
    jenis: Mapped[str] = mapped_column(String(80), index=True)
    payload: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class TokenMagma(Base):
    __tablename__ = "token_magma"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_enc: Mapped[str | None] = mapped_column(Text)
    expired_at: Mapped[str | None] = mapped_column(String(40))
    last_login_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Kejadian(Base):
    """Log kejadian untuk linimasa dashboard dan jejak audit (siapa melakukan apa, kapan)."""

    __tablename__ = "kejadian"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"), index=True)
    aktivasi_id: Mapped[int | None] = mapped_column(ForeignKey("aktivasi.id"))
    jenis: Mapped[str] = mapped_column(String(30))
    tingkat: Mapped[str] = mapped_column(String(12), default="info")  # info / baik / peringatan / bahaya
    teks: Mapped[str] = mapped_column(String(300))
    waktu: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SmsLog(Base):
    __tablename__ = "sms_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    arah: Mapped[str] = mapped_column(String(10))  # masuk
    nomor: Mapped[str] = mapped_column(String(30))
    isi: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="dicatat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------- PULIH: Pantau Perubahan, pengumuman posko, pelanggan SMS ----------
class Perubahan(Base):
    """Riwayat versi status dan rekomendasi PVMBG per gunung, untuk Pantau Perubahan.

    Teks disimpan apa adanya dari MAGMA. Versi SIMULASI dibuat admin untuk latihan, selalu berlabel,
    dan disembunyikan lagi saat simulasi diakhiri (ditutup=True).
    """

    __tablename__ = "perubahan"
    id: Mapped[int] = mapped_column(primary_key=True)
    kode_gunung: Mapped[str] = mapped_column(String(10), index=True)
    nama_gunung: Mapped[str] = mapped_column(String(80))
    jenis: Mapped[str] = mapped_column(String(15))  # status / rekomendasi
    teks: Mapped[str] = mapped_column(Text)  # label status, atau teks rekomendasi apa adanya
    sumber: Mapped[str] = mapped_column(String(20))  # VEN / VAR / volcano-list / SIMULASI
    level: Mapped[int | None] = mapped_column(Integer)
    terbit: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    url: Mapped[str | None] = mapped_column(String(300))
    awal: Mapped[bool] = mapped_column(Boolean, default=False)  # versi pertama yang dilihat (bukan perubahan)
    simulasi: Mapped[bool] = mapped_column(Boolean, default=False)
    ditutup: Mapped[bool] = mapped_column(Boolean, default=False)
    dibuat_oleh: Mapped[str] = mapped_column(String(200), default="MAGMA")
    diambil_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Pengumuman(Base):
    """Pengumuman resmi posko (bukan data PVMBG): selalu berlabel sumber dan petugas."""

    __tablename__ = "pengumuman"
    id: Mapped[int] = mapped_column(primary_key=True)
    desa_id: Mapped[int] = mapped_column(ForeignKey("desa.id"), index=True)
    kategori: Mapped[str] = mapped_column(String(20))  # kepulangan / logistik / kesehatan / umum
    dusun_id: Mapped[int | None] = mapped_column(ForeignKey("dusun.id"))  # untuk kepulangan; kosong = seluruh desa
    isi: Mapped[str] = mapped_column(Text)
    sumber: Mapped[str] = mapped_column(String(200))  # mis. "Surat BPBD Kab. Lumajang No. ..."
    petugas: Mapped[str] = mapped_column(String(80))
    berlaku_sampai: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulasi: Mapped[bool] = mapped_column(Boolean, default=False)
    dicabut: Mapped[bool] = mapped_column(Boolean, default=False)
    dibuat_oleh: Mapped[str] = mapped_column(String(200))
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    dusun: Mapped[Dusun | None] = relationship()


class Pelanggan(Base):
    """Nomor yang berlangganan kabar satu gunung lewat SMS DAFTAR <GUNUNG>. Dihapus saat BERHENTI."""

    __tablename__ = "pelanggan"
    __table_args__ = (UniqueConstraint("nomor", "kode_gunung"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    nomor: Mapped[str] = mapped_column(String(20), index=True)
    kode_gunung: Mapped[str] = mapped_column(String(10), index=True)
    uji: Mapped[bool] = mapped_column(Boolean, default=False)  # hanya nomor uji yang menerima SIMULASI
    dibuat_pada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
