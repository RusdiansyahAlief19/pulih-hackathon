"""Skenario hari H: simulasi Siaga -> SMS per zona -> absen -> jemput -> pengingat -> eskalasi."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.aktivasi import jalankan_aktivasi, proses_tugas, tandai_posko, urut_urgensi
from app.config import Settings
from app.db import Base
from app.magma.client import MagmaClient
from app.models import Absen, Desa, Pesan, Petugas, StatusTerakhir, Tugas, Warga
from app.notifier import kirim_antrean, normalisasi_nomor
from app.seed import seed
from app.sms import tangani_sms
from app.worker import cek_magma

T0 = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def s():
    return Settings(magma_mode="contoh", absen_menit=15, tugas_menit=30, sms_per_menit=30, stale_seconds=10**9)


@pytest.fixture
def db(s):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng, expire_on_commit=False)() as d:
        seed(d, s)
        yield d


def _desa(db):
    return db.scalar(select(Desa))


def _simulasi_siaga(db, s, now=T0):
    return jalankan_aktivasi(
        db,
        s,
        _desa(db),
        level=3,
        label="Level III (Siaga)",
        level_sebelum=2,
        nama_gunung="Semeru",
        berlaku=None,
        simulasi=True,
        oleh="admin@contoh.id",
        now=now,
    )


def _sms_ke(db, nomor):
    return db.scalars(select(Pesan).where(Pesan.tujuan == nomor).order_by(Pesan.id)).all()


def test_simulasi_mengirim_sms_per_zona_dengan_label_simulasi(db, s):
    akt = _simulasi_siaga(db, s)
    assert akt.minta_absen
    warga = db.scalars(select(Warga)).all()
    assert db.scalar(select(func.count()).select_from(Absen)) == len(warga)
    # Dusun 2 (KRB II) dan Dusun 4 (KRB I) mendapat tindakan berbeda
    w2 = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT03"))
    w4 = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT06"))
    t2, t4 = _sms_ke(db, w2.nomor)[0].isi, _sms_ke(db, w4.nomor)[0].isi
    assert t2.startswith("SIMULASI-bukan data resmi.")
    assert "Tidak boleh beraktivitas, siapkan evakuasi." in t2
    assert "Hindari lembah sungai" in t4
    for t in (t2, t4):
        assert "MAGMA Indonesia, PVMBG" in t and "bukan kanal resmi PVMBG" in t and len(t) <= 306


def test_simulasi_tidak_pernah_ke_nomor_sungguhan(db, s):
    w = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT03"))
    w.uji = False
    db.commit()
    _simulasi_siaga(db, s)
    assert _sms_ke(db, w.nomor) == []


def test_antrean_urut_krb_tertinggi_dulu(db, s):
    _simulasi_siaga(db, s)
    warga_sms = db.scalars(
        select(Pesan).where(Pesan.tujuan.like("+6200000010%")).order_by(Pesan.prioritas, Pesan.id)
    ).all()
    pertama = db.scalar(select(Warga).where(Warga.nomor == warga_sms[0].tujuan))
    assert pertama.rt.dusun.krb == 3


def test_tugas_siaga_untuk_kadus_dan_ketua_rt(db, s):
    akt = _simulasi_siaga(db, s)
    jabatan = {t.petugas.jabatan for t in akt.tugas}
    assert {"Kadus 2", "Ketua RT03"} <= jabatan
    assert "Posko Desa" not in jabatan and "Babinsa" not in jabatan
    rt03 = next(t for t in akt.tugas if t.petugas.jabatan == "Ketua RT03")
    assert rt03.prioritas == "segera" and "Dampingi 4 KK rentan" in rt03.isi


def test_absen_warga_dan_permintaan_jemput(db, s):
    _simulasi_siaga(db, s)
    a = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT03"))
    b = db.scalar(select(Warga).where(Warga.nama == "Warga 02 RT03"))
    assert "SUDAH MENGUNGSI" in tangani_sms(db, s, None, a.nomor, "1", T0)
    balasan = tangani_sms(db, s, None, b.nomor, "2", T0)
    assert "Ketua RT03" in balasan
    jemput = db.scalar(select(Tugas).where(Tugas.jenis == "jemput"))
    assert jemput.petugas.jabatan == "Ketua RT03" and "MINTA JEMPUT" in jemput.isi and b.nomor in jemput.isi


def test_daftar_belum_membalas_dikirim_setelah_batas_absen(db, s):
    akt = _simulasi_siaga(db, s)
    a = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT05"))
    tangani_sms(db, s, None, a.nomor, "1", T0)
    proses_tugas(db, s, T0 + timedelta(minutes=10))
    assert not akt.jemput_dibuat
    proses_tugas(db, s, T0 + timedelta(minutes=16))
    rt05 = db.scalar(select(Tugas).where(Tugas.jenis == "jemput", Tugas.isi.like("%RT05%")))
    assert "Warga 02 RT05" in rt05.isi and "Warga 01 RT05" not in rt05.isi


def test_dusun_tidak_bisa_diakses_dialihkan_ke_posko(db, s):
    from app.models import Dusun, LaporanKondisi

    d1 = db.scalar(select(Dusun).where(Dusun.kode == "DUSUN1"))
    db.add(
        LaporanKondisi(
            dusun_id=d1.id, kondisi="tidak_bisa_diakses", sumber_laporan="BPBD", dicatat_oleh="x", dilaporkan_pada=T0
        )
    )
    db.commit()
    _simulasi_siaga(db, s)
    w = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT01"))
    tangani_sms(db, s, None, w.nomor, "2", T0)
    t = db.scalar(select(Tugas).where(Tugas.jenis == "jemput"))
    assert t.petugas.jabatan == "Posko Desa" and "jangan masuk sendiri" in t.isi


def test_pengingat_lalu_eskalasi_ke_cadangan(db, s):
    _simulasi_siaga(db, s)
    t = db.scalar(select(Tugas).join(Petugas).where(Petugas.jabatan == "Ketua RT03"))
    proses_tugas(db, s, T0 + timedelta(minutes=16))
    assert t.diingatkan and any(p.isi.startswith("PENGINGAT") for p in _sms_ke(db, t.petugas.nomor))
    proses_tugas(db, s, T0 + timedelta(minutes=31))
    assert t.status == "lewat_batas" and t.dieskalasi
    pengganti = db.scalar(select(Tugas).where(Tugas.induk_id == t.id))
    assert pengganti.petugas.jabatan == "Kadus 2"


def test_petugas_tidak_bisa_langsung_dialihkan(db, s):
    _simulasi_siaga(db, s)
    t = db.scalar(select(Tugas).join(Petugas).where(Petugas.jabatan == "Ketua RT03"))
    balasan = tangani_sms(db, s, None, t.petugas.nomor, f"3 T{t.id}", T0)
    assert "Kadus 2" in balasan and t.status == "tidak_bisa"


def test_petugas_selesai_dan_butuh_bantuan_lalu_urutan_urgensi(db, s):
    akt = _simulasi_siaga(db, s)
    t1 = db.scalar(select(Tugas).join(Petugas).where(Petugas.jabatan == "Ketua RT01"))
    t2 = db.scalar(select(Tugas).join(Petugas).where(Petugas.jabatan == "Ketua RT04"))
    tangani_sms(db, s, None, t1.petugas.nomor, f"1 T{t1.id}", T0)
    tangani_sms(db, s, None, t2.petugas.nomor, f"2 T{t2.id} motor pick-up untuk lansia tidak ada", T0)
    assert t1.status == "selesai" and t2.status == "butuh_bantuan"
    assert t2.catatan == "motor pick-up untuk lansia tidak ada"
    urut = urut_urgensi(akt.tugas)
    assert urut[0] is t2 and urut[-1] is t1


def test_tandai_dari_posko_mencatat_penanda(db, s):
    _simulasi_siaga(db, s)
    t = db.scalar(select(Tugas))
    tandai_posko(db, t, "sekdes@contoh.id", T0)
    assert t.status == "selesai" and "sekdes@contoh.id" in t.ditandai_oleh


def test_daftar_dan_berhenti_lewat_sms(db, s):
    nomor = "0899-0000-1234"
    balasan = tangani_sms(db, s, None, nomor, "daftar rt05 Pak Darto", T0)
    assert "RT05" in balasan
    w = db.scalar(select(Warga).where(Warga.nomor == normalisasi_nomor(nomor)))
    assert w.nama == "Pak Darto" and w.aktif and not w.uji
    tangani_sms(db, s, None, nomor, "BERHENTI", T0)
    assert not w.aktif


def test_level_turun_tidak_minta_absen(db, s):
    akt = jalankan_aktivasi(
        db,
        s,
        _desa(db),
        level=2,
        label="Level II (Waspada)",
        level_sebelum=3,
        nama_gunung="Semeru",
        berlaku=None,
        simulasi=True,
        oleh="x",
        now=T0,
    )
    assert not akt.minta_absen and akt.tugas == []
    w = db.scalar(select(Warga).where(Warga.nama == "Warga 01 RT03"))
    assert "turun ke Level II (Waspada)" in _sms_ke(db, w.nomor)[0].isi


def test_nomor_demo_tidak_pernah_dikirim_ke_gateway(db, s):
    _simulasi_siaga(db, s)
    dipanggil = []

    class GatewayPalsu:
        kering = False

        def kirim(self, nomor, teks):
            dipanggil.append(nomor)
            return "terkirim"

    kirim_antrean(db, s, T0, sms=GatewayPalsu())
    assert dipanggil == []
    assert db.scalar(select(func.count()).select_from(Pesan).where(Pesan.status == "demo")) > 0


def test_batas_kecepatan_sms(db, s):
    for o in list(db.scalars(select(Warga))) + list(db.scalars(select(Petugas))):
        o.nomor = o.nomor.replace("+62000", "+62812")
    db.commit()
    _simulasi_siaga(db, s)

    class GatewayPalsu:
        kering = False

        def kirim(self, nomor, teks):
            return "terkirim"

    lambat = s.model_copy(update={"sms_per_menit": 5})
    assert kirim_antrean(db, lambat, T0, sms=GatewayPalsu()) == 5
    assert kirim_antrean(db, lambat, T0 + timedelta(seconds=30), sms=GatewayPalsu()) == 0
    assert kirim_antrean(db, lambat, T0 + timedelta(seconds=61), sms=GatewayPalsu()) == 5
    # yang terkirim pertama adalah tugas "segera" dan warga KRB III
    pertama = db.scalars(select(Pesan).where(Pesan.status == "terkirim").order_by(Pesan.dikirim_pada, Pesan.id)).first()
    assert pertama.prioritas == 1


def test_worker_mencatat_lalu_memicu_saat_level_berubah(db, s):
    client = MagmaClient(s, db)
    assert cek_magma(db, s, client, T0) == []  # pertama kali: hanya dicatat
    st = db.get(StatusTerakhir, "SMR")
    assert st.level == 3
    st.level = 2  # seolah-olah sebelumnya Waspada
    db.commit()
    akt_id = cek_magma(db, s, client, T0)
    assert len(akt_id) == 1
    from app.models import Aktivasi

    akt = db.get(Aktivasi, akt_id[0])
    assert akt.dibuat_oleh == "MAGMA" and akt.label == "Level III (Siaga)" and not akt.simulasi


def test_demo_otomatis_menggerakkan_absen_dan_tugas(db, s):
    import random

    from app.aktivasi import jalankan_autopilot
    from app.models import Kejadian

    akt = _simulasi_siaga(db, s)
    akt.autopilot = True
    db.commit()
    rng = random.Random(7)  # noqa: S311 - tes deterministik
    for i in range(12):
        jalankan_autopilot(db, s, T0 + timedelta(seconds=5 * i), rng)
    sudah = [a for a in akt.absen if a.status != "belum"]
    assert len(sudah) > len(akt.absen) * 0.5
    assert any(t.status == "selesai" for t in akt.tugas)
    jenis = {k.jenis for k in db.scalars(select(Kejadian))}
    assert {"aktivasi", "aman"} <= jenis


def test_demo_otomatis_tidak_menyentuh_aktivasi_sungguhan(db, s):
    from app.aktivasi import jalankan_autopilot

    akt = jalankan_aktivasi(
        db,
        s,
        _desa(db),
        level=3,
        label="Level III (Siaga)",
        level_sebelum=2,
        nama_gunung="Semeru",
        berlaku=None,
        simulasi=False,
        oleh="MAGMA",
        now=T0,
    )
    akt.autopilot = True
    db.commit()
    assert jalankan_autopilot(db, s, T0) == 0
