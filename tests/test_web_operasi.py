import re

from tests.test_web_dan_sms import _login


def _csrf(client, url):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


def test_simulasi_lewat_dashboard_lalu_pantau_tanpa_nomor_hp(client):
    _login(client)
    csrf = _csrf(client, "/admin/desa/desa-contoh/dashboard")
    r = client.post(
        "/admin/desa/desa-contoh/simulasi", data={"level": 3, "level_sebelum": 2, "csrf": csrf}, follow_redirects=True
    )
    assert r.status_code == 200 and "SIMULASI" in r.text and "Absen warga" in r.text
    api = client.get("/admin/desa/desa-contoh/api/dasbor").json()
    assert api["aktivasi"]["simulasi"] and api["aktivasi"]["label"] == "Level III (Siaga)"
    assert any(t["jabatan"] == "Ketua RT03" for t in api["tugas"])
    assert api["kpi"]["total"] == api["kpi"]["belum"] > 50
    assert api["gunung"]["label"] == "Level III (Siaga)" and api["gunung"]["lat"] == -8.108
    assert {d["kode"] for d in api["dusun"]} == {"DUSUN1", "DUSUN2", "DUSUN3", "DUSUN4"}
    assert any(k["jenis"] == "aktivasi" for k in api["kejadian"])

    html = client.get("/admin/desa/desa-contoh/dashboard").text
    url_pantau = re.search(r'href="(http[^"]+/pantau/[^"]+)"', html).group(1)
    pantau = client.get(url_pantau.split("8000")[1]).text
    assert "Ketua RT03" in pantau and "SIMULASI" in pantau
    assert "+6200000" not in pantau  # tidak ada nomor HP di tautan pantau
    assert "MAGMA Indonesia, PVMBG" in pantau


def test_tautan_halaman_warga_dan_pantau_membuka_tab_baru(client):
    _login(client)
    desa = client.get("/admin/desa/desa-contoh").text
    perubahan = client.get("/admin/desa/desa-contoh/perubahan").text
    assert 'href="/d/desa-contoh" target="_blank" rel="noopener"' in desa
    assert 'class="admin-public-link" href="/g/SMR/perubahan?d=desa-contoh" target="_blank" rel="noopener"' in perubahan


def test_navigasi_dashboard_hanya_di_sidebar_dan_kontrol_peta_tetap_terlihat(client):
    _login(client)
    html = client.get("/admin/desa/desa-contoh/dashboard").text
    assert '<details class="pk-menu">' not in html
    assert "Mode layar posko" in html and "Tautan pantau BPBD" in html
    assert 'id="bunyi"' in html
    assert re.search(r'<div class="pk-map-wrap">.*?<section class="pk-lapisan"', html, re.S)


def test_mode_toa_menerima_perintah_admin(client):
    _login(client)
    html = client.get("/admin/desa/desa-contoh/dashboard").text
    url_toa = re.search(r'href="(http[^"]+/toa/[^"]+)"', html).group(1).split("8000")[1]
    awal = client.get(url_toa + "/terbaru").json()["id"]
    csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    dusun_id = re.search(r'name="dusun" value="(\d+)"', html).group(1)
    # tanpa konfirmasi ditolak
    assert client.post("/admin/desa/desa-contoh/toa", data={"csrf": csrf, "dusun": dusun_id}).status_code == 400
    r = client.post(
        "/admin/desa/desa-contoh/toa",
        data={"csrf": csrf, "dusun": dusun_id, "yakin": "ya", "tambahan": "truk menunggu di balai desa"},
    )
    assert r.status_code == 200
    p = client.get(url_toa + "/terbaru").json()
    assert p["id"] > awal and "MAGMA Indonesia, PVMBG" in p["naskah"] and "truk menunggu" in p["naskah"]
    assert client.get("/toa/token-salah/terbaru").status_code == 404


def test_impor_warga_dan_validasi_nomor(client):
    _login(client)
    csrf = _csrf(client, "/admin/desa/desa-contoh/data")
    r = client.post(
        "/admin/desa/desa-contoh/data/warga/impor",
        data={
            "csrf": csrf,
            "uji": "ya",
            "baris": "0899-1111-2222, RT03, Bu Sri\nbukan-nomor, RT03\n0899 3333 4444, DUSUN2, RT04",
        },
    )
    assert "2 warga diimpor" in r.text and "baris gagal: 2" in r.text
    assert "+6289911112222" in r.text


def test_api_dasbor_wajib_login(client):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as tamu:
        r = tamu.get("/admin/desa/desa-contoh/api/dasbor", follow_redirects=False)
        assert r.status_code == 303


def test_demo_otomatis_hanya_untuk_simulasi_dan_bisa_dinyalakan(client):
    _login(client)
    csrf = _csrf(client, "/admin/desa/desa-contoh/dashboard")
    client.post("/admin/desa/desa-contoh/simulasi", data={"level": 4, "level_sebelum": 3, "csrf": csrf})
    akt = client.get("/admin/desa/desa-contoh/api/dasbor").json()["aktivasi"]
    r = client.post(
        f"/admin/desa/desa-contoh/aktivasi/{akt['id']}/autopilot", data={"csrf": csrf}, follow_redirects=False
    )
    assert r.status_code == 303
    assert client.get("/admin/desa/desa-contoh/api/dasbor").json()["aktivasi"]["autopilot"] is True


def test_ubin_krb_tertutup_di_mode_contoh(client):
    _login(client)
    assert client.get("/peta/krb?bbox=1,2,3,4").status_code == 404


def test_api_nasional_semua_gunung_dan_sumber(client):
    _login(client)
    n = client.get("/admin/desa/desa-contoh/api/nasional").json()
    assert len(n["gunung"]) == 69 and sum(n["hitung"].values()) == 69
    assert n["hitung"]["3"] == 4
    smr = next(g for g in n["gunung"] if g["kode"] == "SMR")
    assert smr["desa_ini"] and smr["level"] == 3 and smr["label"] == "Level III (Siaga)"
    assert all(-12 < g["lat"] < 7 and 94 < g["lon"] < 142 for g in n["gunung"])
    assert n["gempa"]["magnitudo"] and n["desa"]["pusat"]
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as tamu:
        assert tamu.get("/admin/desa/desa-contoh/api/nasional", follow_redirects=False).status_code == 303
