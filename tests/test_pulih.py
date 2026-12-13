"""Fitur PULIH: Pantau Perubahan, pengumuman posko, Kartu Rumah, bot SMS, dan mode offline."""

import re
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.db import Base
from app.kabar import kabari_perubahan, pantau_gunung, pecah_sms
from app.magma.client import MagmaClient, jarak_km
from app.models import Pelanggan, Perubahan, Pesan
from app.pasca import DISCLAIMER, SUMBER_RESMI
from app.perubahan import bandingkan, catat_versi, jejak, kalimat_berubah, kutipan, pecah_kalimat
from app.seed import seed
from tests.test_web_dan_sms import _login

T0 = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
UJI = "+6200000009"  # awalan nomor pelanggan uji dari seed


@pytest.fixture
def s():
    return Settings(magma_mode="contoh", stale_seconds=10**9, lokasi_publik_live=False)


@pytest.fixture
def mem(s):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng, expire_on_commit=False)() as d:
        seed(d, s)
        yield d


# ---------- unit ----------
def test_bandingkan_hanya_menyorot_kata_yang_berubah():
    lama = "Tidak beraktivitas dalam radius 5 Km dari kawah."
    baru = "Tidak beraktivitas dalam radius 3 Km dari kawah."
    kiri, kanan, n = bandingkan(lama, baru)
    assert "<del>5</del>" in kiri and "<ins>3</ins>" in kanan and n == 1
    assert "radius" in kanan and "<ins>radius" not in kanan
    kiri, kanan, _ = bandingkan("a <b>", "a <i>")  # teks MAGMA selalu di-escape
    assert "<b>" not in kiri and "&lt;" in kiri


def test_pecah_sms_tidak_membuang_kata():
    teks = " ".join(f"kata{i}" for i in range(400))
    bagian = pecah_sms(teks)
    assert len(bagian) > 1 and all(len(b) <= 300 for b in bagian)
    assert bagian[0].startswith(f"(1/{len(bagian)}) ")
    gabung = " ".join(re.sub(r"^\(\d+/\d+\) ", "", b) for b in bagian)
    assert gabung.split() == teks.split()
    assert pecah_sms("pendek") == ["pendek"]


def test_jarak_km():
    assert 5.0 < jarak_km(-8.108, 112.92, -8.146, 112.958) < 6.5


def test_catat_versi_awal_lalu_perubahan(mem):
    p1 = catat_versi(mem, kode="SMR", nama="Semeru", jenis="rekomendasi", teks="radius 5 km", sumber="VAR", level=3)
    assert p1.awal
    assert (
        catat_versi(mem, kode="SMR", nama="Semeru", jenis="rekomendasi", teks="radius  5 km ", sumber="VAR", level=3)
        is None
    )  # spasi saja: bukan perubahan
    p2 = catat_versi(mem, kode="SMR", nama="Semeru", jenis="rekomendasi", teks="radius 3 km", sumber="VAR", level=3)
    assert p2 and not p2.awal


def test_perubahan_resmi_dikabarkan_ke_semua_pelanggan_simulasi_hanya_ke_uji(mem, s):
    client = MagmaClient(s, mem)
    mem.add(Pelanggan(nomor="+628111111111", kode_gunung="SMR"))
    pantau_gunung(mem, s, client, "SMR", T0)  # versi awal: tidak mengirim apa pun
    assert mem.scalar(select(Pesan).where(Pesan.kanal == "sms")) is None

    resmi = mem.scalars(select(Perubahan).where(Perubahan.jenis == "rekomendasi")).one()
    baru = catat_versi(
        mem,
        kode="SMR",
        nama="Semeru",
        jenis="rekomendasi",
        teks=resmi.teks.replace("5 Km", "3 Km"),
        sumber="VEN",
        level=3,
    )
    kabari_perubahan(mem, s, client, baru, T0)
    tujuan = {p.tujuan for p in mem.scalars(select(Pesan))}
    assert "+628111111111" in tujuan and any(t.startswith(UJI) for t in tujuan)
    teks = " ".join(p.isi for p in mem.scalars(select(Pesan).where(Pesan.tujuan == "+628111111111")))
    assert "Rekomendasi PVMBG untuk G.Semeru berubah" in teks and "3 Km" in teks
    assert SUMBER_RESMI in teks and DISCLAIMER in teks

    for p in mem.scalars(select(Pesan)):
        mem.delete(p)
    sim = catat_versi(
        mem,
        kode="SMR",
        nama="Semeru",
        jenis="rekomendasi",
        teks="teks latihan radius 1 Km",
        sumber="SIMULASI",
        level=3,
        simulasi=True,
        oleh="admin",
    )
    kabari_perubahan(mem, s, client, sim, T0)
    pesan = mem.scalars(select(Pesan)).all()
    assert pesan and all(p.tujuan.startswith(UJI) and p.simulasi for p in pesan)
    assert all("SIMULASI" in p.isi for p in pesan if p.isi.startswith(("(1/", "SIMULASI")))


# ---------- web dan SMS ----------
def _sms(client, teks, nomor="+6281300000001"):
    r = client.post(
        "/sms/masuk",
        headers={"X-Sigap-Token": "token-tes"},
        json={"event": "sms:received", "payload": {"message": teks, "phoneNumber": nomor}},
    )
    assert r.status_code == 200
    return r.json()


def test_sms_info_tidak_memotong_rekomendasi(client):
    j = _sms(client, "info semeru")
    assert "Level III (Siaga)" in j["balasan"]
    assert "anak sungai dari Besuk Kobokan" in j["balasan"]  # kalimat terakhir rekomendasi VEN tetap utuh
    assert len(j["bagian"]) > 1 and all(len(b) <= 300 for b in j["bagian"])
    assert SUMBER_RESMI in j["bagian"][0] and DISCLAIMER in j["bagian"][-1]
    assert "tidak dikenal" in _sms(client, "INFO GUNUNGXYZ")["balasan"]
    assert "INFO SEMERU" in _sms(client, "halo")["balasan"]


def test_sms_daftar_lalu_berhenti_menghapus_nomor(client, db):
    nomor = "+6281300000077"
    j = _sms(client, "DAFTAR SEMERU", nomor)
    assert "berlangganan kabar G.Semeru" in j["balasan"] and "Level III (Siaga)" in j["balasan"]
    db.expire_all()
    assert db.scalar(select(Pelanggan).where(Pelanggan.nomor == nomor, Pelanggan.kode_gunung == "SMR"))
    _sms(client, "berhenti", nomor)
    db.expire_all()
    assert db.scalar(select(Pelanggan).where(Pelanggan.nomor == nomor)) is None


def test_pengumuman_kepulangan_tersebar_ke_semua_jalur(client):
    csrf = _login(client)
    url = "/admin/desa/desa-contoh/pengumuman"
    r = client.post(
        url,
        data={
            "csrf": csrf,
            "kategori": "kepulangan",
            "isi": "Warga Dusun 1 belum diizinkan kembali.",
            "sumber": "",
            "petugas": "Dimas",
            "dusun_id": "1",
        },
    )
    assert r.status_code == 400 and "sumber" in r.text.lower()
    isi = "Warga Dusun 1 belum diizinkan kembali sampai ada keputusan Pemkab."
    r = client.post(
        url,
        data={
            "csrf": csrf,
            "kategori": "kepulangan",
            "isi": isi,
            "sumber": "Surat BPBD No. 360/1/2026",
            "petugas": "Dimas",
            "dusun_id": "1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    for u in ["/d/desa-contoh", "/d/desa-contoh/cetak"]:
        html = client.get(u).text
        assert isi in html and "Surat BPBD No. 360/1/2026" in html
    assert isi in _sms(client, "POSKO")["balasan"]

    kartu = client.post("/d/desa-contoh/lokasi", json={"lat": -8.146, "lon": 112.958, "dusun_id": 1}).json()
    assert kartu["kepulangan"][0]["isi"] == isi and kartu["dusun"] == "Dusun 1"
    kartu2 = client.post("/d/desa-contoh/lokasi", json={"lat": -8.205, "lon": 113.012, "dusun_id": 4}).json()
    assert kartu2["kepulangan"] == [] and "Belum ada pengumuman kepulangan" in kartu2["belum_ada_kepulangan"]

    pid = re.search(r"/pengumuman/(\d+)/cabut", client.get(url).text).group(1)
    client.post(f"{url}/{pid}/cabut", data={"csrf": csrf})
    assert isi not in client.get("/d/desa-contoh").text


def test_kartu_rumah_zona_jarak_tanpa_kata_aman(client):
    assert client.get("/d/desa-contoh/rumah").status_code == 200
    j = client.post("/d/desa-contoh/lokasi", json={"lat": -8.146, "lon": 112.958}).json()
    assert j["asal"] == "contoh" and j["krb"] == 3 and j["krb_label"] == "KRB III"
    assert 5.0 < j["jarak_km"] < 6.5
    assert j["gunung"]["label"] == "Level III (Siaga)" and j["rekomendasi"]["teks"]
    assert j["sumber"] == SUMBER_RESMI and j["disclaimer"] == DISCLAIMER
    teks_sistem = " ".join(str(v) for k, v in j.items() if k not in ("rekomendasi", "krb_keterangan"))
    assert "boleh pulang" not in teks_sistem.lower()
    assert client.post("/d/desa-contoh/lokasi", json={"lat": 40.0, "lon": 10.0}).status_code == 422
    assert client.post("/d/desa-contoh/lokasi", json={"lat": "x"}).status_code == 422


def test_simulasi_pantau_perubahan_menyorot_dan_bisa_diakhiri(client):
    csrf = _login(client)
    html = client.get("/admin/desa/desa-contoh/perubahan").text
    teks = re.search(r'<textarea name="teks"[^>]*>(.*?)</textarea>', html, re.S).group(1)
    import html as h

    teks = h.unescape(teks)
    assert "radius 5 Km" in teks
    r = client.post(
        "/admin/desa/desa-contoh/perubahan/simulasi",
        data={"csrf": csrf, "teks": teks.replace("radius 5 Km", "radius 3 Km")},
        follow_redirects=False,
    )
    assert r.status_code == 303
    publik = client.get("/g/SMR/perubahan?d=desa-contoh").text
    assert "<del>5</del>" in publik and "<ins>3</ins>" in publik and "SIMULASI" in publik
    _wajib = (SUMBER_RESMI in publik) and (DISCLAIMER in publik)
    assert _wajib
    assert "SIMULASI" in client.get("/d/desa-contoh").text  # sorotan perubahan di Halaman Posko berlabel
    assert "Level III (Siaga)" in client.get("/d/desa-contoh").text  # status resmi tidak berubah
    client.post("/admin/desa/desa-contoh/perubahan/akhiri", data={"csrf": csrf})
    assert "<ins>3</ins>" not in client.get("/g/SMR/perubahan").text
    assert client.get("/g/ZZZ/perubahan").status_code == 404


def test_berkas_offline_tersedia(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert client.get("/manifest.webmanifest").json()["short_name"] == "PULIH"
    assert client.get("/sehat").json() == {"ok": True}
    assert 'id="banner-offline"' in client.get("/d/desa-contoh").text


# ---------- Pantau Perubahan di semua jalur (penguatan A, B, C) ----------
REKOM_LAMA = (
    "Masyarakat tidak melakukan aktivitas di sektor tenggara sejauh 13 km dari puncak. "
    "Tidak beraktivitas dalam radius 5 Km dari kawah/puncak Gunung Api Semeru karena rawan lontaran batu (pijar). "
    "Mewaspadai potensi lahar di sepanjang aliran sungai yang berhulu di puncak G. Semeru."
)


def test_pecah_kalimat_menjaga_penomoran_dan_singkatan():
    k = pecah_kalimat("Rekomendasi:\n1. Tidak beraktivitas di G. Semeru. 2. Waspada lahar.")
    assert k == ["Rekomendasi:", "1. Tidak beraktivitas di G. Semeru.", "2. Waspada lahar."]


def test_kalimat_berubah_hanya_kalimat_yang_berbeda_dan_kutipan_apa_adanya():
    baru = REKOM_LAMA.replace("radius 5 Km", "radius 3 Km")
    pasangan = kalimat_berubah(REKOM_LAMA, baru)
    assert len(pasangan) == 1
    assert "radius 5 Km" in pasangan[0].lama and "radius 3 Km" in pasangan[0].baru
    a, b = kutipan(pasangan[0].lama, pasangan[0].baru)
    assert "radius 5 Km" in a and "radius 3 Km" in b and a.endswith("...") and len(a) < len(pasangan[0].lama)
    for potongan, asli in ((a, pasangan[0].lama), (b, pasangan[0].baru)):  # setiap kata ada di teks asli
        assert potongan.strip(".") in asli
    tambah = kalimat_berubah(REKOM_LAMA, REKOM_LAMA + " Kalimat baru dari PVMBG.")
    assert tambah[0].lama is None and tambah[0].baru == "Kalimat baru dari PVMBG."


def _simulasi(mem, s, teks_baru, teks_lama=REKOM_LAMA):
    client = MagmaClient(s, mem)
    catat_versi(mem, kode="SMR", nama="Semeru", jenis="rekomendasi", teks=teks_lama, sumber="VEN", level=3, now=T0)
    p = catat_versi(
        mem,
        kode="SMR",
        nama="Semeru",
        jenis="rekomendasi",
        teks=teks_baru,
        sumber="SIMULASI",
        level=3,
        simulasi=True,
        oleh="admin",
        now=T0,
    )
    kabari_perubahan(mem, s, client, p, T0)
    return p


def test_sms_perubahan_memuat_kalimat_lama_dan_baru_di_bagian_pertama(mem, s):
    baru = REKOM_LAMA.replace("radius 5 Km", "radius 3 Km")
    p = _simulasi(mem, s, baru)
    pesan = mem.scalars(select(Pesan).where(Pesan.perubahan_id == p.id).order_by(Pesan.id)).all()
    assert pesan and all(m.simulasi and m.tujuan.startswith(UJI) for m in pesan)  # simulasi hanya ke nomor uji
    nomor = pesan[0].tujuan
    bagian = [m.isi for m in pesan if m.tujuan == nomor]
    assert "Sebelumnya:" in bagian[0] and "radius 5 Km" in bagian[0] and "radius 3 Km" in bagian[0]
    assert "SIMULASI" in bagian[0] and SUMBER_RESMI in bagian[0]
    gabung = " ".join(re.sub(r"^\(\d+/\d+\) ", "", b) for b in bagian)
    assert " ".join(baru.split()) in " ".join(gabung.split())  # teks lengkap tetap utuh
    assert DISCLAIMER in bagian[-1]


def test_sms_perubahan_paling_banyak_tiga_pasang(mem, s):
    lama = " ".join(f"Kalimat nomor {i} berisi radius {i} km." for i in range(1, 6))
    baru = " ".join(f"Kalimat nomor {i} berisi radius {i + 1} km." for i in range(1, 6))
    p = _simulasi(mem, s, baru, teks_lama=lama)
    nomor = mem.scalars(select(Pesan.tujuan).where(Pesan.perubahan_id == p.id)).first()
    isi = " ".join(m.isi for m in mem.scalars(select(Pesan).where(Pesan.perubahan_id == p.id, Pesan.tujuan == nomor)))
    assert isi.count("Sebelumnya:") == 3 and "Dan 2 kalimat lain berubah" in isi


def test_jejak_kecepatan_sesuai_database(mem, s):
    p = _simulasi(mem, s, REKOM_LAMA.replace("radius 5 Km", "radius 3 Km"))
    p.terbit = datetime(2026, 12, 11, 11, 58, tzinfo=timezone.utc)
    pesan = mem.scalars(select(Pesan).where(Pesan.perubahan_id == p.id)).all()
    pesan[0].status, pesan[0].dikirim_pada = "terkirim", datetime(2026, 12, 11, 12, 3, tzinfo=timezone.utc)
    j = jejak(mem, p)
    assert j.menit_tercatat == 2 and j.menit_terkirim == 3
    assert j.bagian == len(pesan) and j.nomor == len({m.tujuan for m in pesan})
    assert j.per_status == {"terkirim": 1, "antre": len(pesan) - 1}


def test_lembar_posko_dan_panel_menampilkan_perubahan(client):
    import html as h

    csrf = _login(client)
    teks = h.unescape(
        re.search(
            r'<textarea name="teks"[^>]*>(.*?)</textarea>', client.get("/admin/desa/desa-contoh/perubahan").text, re.S
        ).group(1)
    )
    client.post(
        "/admin/desa/desa-contoh/perubahan/simulasi",
        data={"csrf": csrf, "teks": teks.replace("radius 5 Km", "radius 3 Km")},
    )
    lembar = client.get("/d/desa-contoh/cetak").text
    lama = re.search(r'<s class="kalimat-lama">(.*?)</s>', lembar, re.S).group(1)
    baru = re.search(r'<u class="kalimat-baru">(.*?)</u>', lembar, re.S).group(1)
    assert "radius 5 Km" in lama and "radius 3 Km" in baru
    assert "SIMULASI, BUKAN DATA RESMI" in lembar and SUMBER_RESMI in lembar and DISCLAIMER in lembar
    assert "anak sungai dari Besuk Kobokan" in lembar  # rekomendasi lengkap tidak dipotong
    panel = client.get("/admin/desa/desa-contoh/perubahan").text
    assert 'class="jejak"' in panel and "Simulasi dibuat" in panel and "SMS ke" in panel
    client.post("/admin/desa/desa-contoh/perubahan/akhiri", data={"csrf": csrf})
    assert "kalimat-lama" not in client.get("/d/desa-contoh/cetak").text


def test_siapkan_skema_menambah_kolom_ke_database_lama(tmp_path):
    from sqlalchemy import inspect, text

    from app.db import siapkan_skema

    eng = create_engine(f"sqlite:///{tmp_path / 'lama.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE pesan (id INTEGER PRIMARY KEY, kanal VARCHAR(10), tujuan VARCHAR(120))"))
    siapkan_skema(eng)
    assert "perubahan_id" in {k["name"] for k in inspect(eng).get_columns("pesan")}
    siapkan_skema(eng)  # aman dijalankan berulang


def test_webhook_smsgate_dengan_tanda_tangan_hmac(client):
    import hashlib
    import hmac
    import json
    import time

    mentah = json.dumps({"event": "sms:received", "payload": {"message": "POSKO", "phoneNumber": "+6281300000055"}})
    ts = str(int(time.time()))
    sig = hmac.new(b"token-tes", mentah.encode() + ts.encode(), hashlib.sha256).hexdigest()
    kepala = {"Content-Type": "application/json", "X-Timestamp": ts}
    r = client.post("/sms/masuk", content=mentah, headers={**kepala, "X-Signature": sig})
    assert r.status_code == 200 and "PULIH POSKO" in r.json()["balasan"]
    assert client.post("/sms/masuk", content=mentah, headers={**kepala, "X-Signature": "0" * 64}).status_code == 401
    lama = str(int(time.time()) - 3600)
    sig_lama = hmac.new(b"token-tes", mentah.encode() + lama.encode(), hashlib.sha256).hexdigest()
    r = client.post("/sms/masuk", content=mentah, headers={**kepala, "X-Timestamp": lama, "X-Signature": sig_lama})
    assert r.status_code == 401  # tanda tangan lama ditolak (cegah kiriman ulang)


def test_alamat_database_dan_publik_untuk_hosting():
    s = Settings(
        database_url="postgresql://u:p@host/db?sslmode=require", render_external_url="https://pulih.onrender.com"
    )
    assert s.database_url == "postgresql+psycopg://u:p@host/db?sslmode=require"
    assert s.public_base_url == "https://pulih.onrender.com"
