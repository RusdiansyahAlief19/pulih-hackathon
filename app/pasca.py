"""Ringkasan untuk pengungsi: satu sumber data untuk empat tampilan
(Halaman Posko, Mode Layar Posko, Lembar Posko, balasan SMS)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.aturan import LABEL_KRB, Tindakan, tindakan_resmi
from app.magma.client import MagmaClient, MagmaError, Rekomendasi, StatusGunung
from app.models import Desa, Dusun, LaporanKondisi, Pengumuman, Perubahan, utcnow
from app.waktu import as_utc

SUMBER_RESMI = "MAGMA Indonesia, PVMBG"
DISCLAIMER = "PULIH bukan kanal peringatan resmi PVMBG."
HARI_PERUBAHAN = 7  # kotak "Yang berubah" di Lembar Posko tampil untuk perubahan 7 hari terakhir
SUMBER_LAPANGAN = "Laporan lapangan posko/desa"

KONDISI = {
    "belum_dicek": "Belum dicek",
    "tidak_bisa_diakses": "Tidak bisa diakses",
    "aman": "Tidak ada kerusakan terlihat",
    "rusak_ringan": "Rusak ringan",
    "rusak_berat": "Rusak berat",
}
SUMBER_LAPORAN = ["BPBD", "TNI/Polri", "Relawan", "Perangkat desa"]


@dataclass
class RingkasanDusun:
    dusun: Dusun
    label_krb: str
    tindakan: Tindakan | None
    kondisi: str
    kondisi_label: str
    laporan: LaporanKondisi | None


@dataclass
class Ringkasan:
    desa: Desa
    gunung: StatusGunung | None
    rekomendasi: Rekomendasi | None
    laporan_khusus: list[dict]
    dusun: list[RingkasanDusun] = field(default_factory=list)
    letusan: dict | None = None
    pengumuman: list[Pengumuman] = field(default_factory=list)
    perubahan: Perubahan | None = None
    kalimat_berubah: list = field(default_factory=list)  # PasanganKalimat dari perubahan 7 hari terakhir
    galat: str | None = None
    dibuat_pada: datetime = field(default_factory=utcnow)

    @property
    def data_lama(self) -> bool:
        return self.gunung is None or self.gunung.stale

    @property
    def laporan_terakhir(self) -> datetime | None:
        waktu = [as_utc(d.laporan.dilaporkan_pada) for d in self.dusun if d.laporan]
        return max(waktu, default=None)


def kondisi_terbaru(dusun: Dusun) -> LaporanKondisi | None:
    return dusun.laporan[0] if dusun.laporan else None


def buat_ringkasan(db: Session, client: MagmaClient, desa: Desa) -> Ringkasan:
    from app.pengumuman import aktif
    from app.perubahan import PasanganKalimat, kalimat_berubah, perubahan_terbaru, sebelumnya

    gunung = rekom = letusan = None
    khusus: list[dict] = []
    galat = None
    try:
        gunung = client.status_gunung(desa.kode_gunung)
    except MagmaError as e:  # tampilkan apa adanya; jangan mengarang status
        galat = str(e)
    if gunung is not None:  # bagian lain diambil terpisah: satu gagal tidak menghapus yang lain
        try:
            rekom = client.rekomendasi_terbaru(desa.kode_gunung, gunung.zona_waktu)
        except MagmaError:
            rekom = None
        try:
            letusan = client.ven_terbaru(desa.kode_gunung)
        except MagmaError:
            letusan = None
        try:
            khusus = client.laporan_khusus(desa.kode_gunung)[:3]
        except MagmaError:
            khusus = []
    r = Ringkasan(
        desa=desa,
        gunung=gunung,
        rekomendasi=rekom,
        laporan_khusus=khusus,
        galat=galat,
        letusan=letusan,
        pengumuman=aktif(db, desa),
        perubahan=perubahan_terbaru(db, desa.kode_gunung),
    )
    p = r.perubahan
    if p is not None and as_utc(p.diambil_pada) >= r.dibuat_pada - timedelta(days=HARI_PERUBAHAN):
        lama = sebelumnya(db, p)
        if lama is not None:
            r.kalimat_berubah = (
                kalimat_berubah(lama.teks, p.teks) if p.jenis == "rekomendasi" else [PasanganKalimat(lama.teks, p.teks)]
            )
    for d in desa.dusun:
        lap = kondisi_terbaru(d)
        kondisi = lap.kondisi if lap else "belum_dicek"
        r.dusun.append(
            RingkasanDusun(
                dusun=d,
                label_krb=LABEL_KRB.get(d.krb, "KRB belum diketahui"),
                tindakan=tindakan_resmi(gunung.level, d.krb) if gunung else None,
                kondisi=kondisi,
                kondisi_label=KONDISI[kondisi],
                laporan=lap,
            )
        )
    return r
