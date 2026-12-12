import re

from app.pasca import DISCLAIMER, SUMBER_RESMI
from app.sms import MAKS_KARAKTER, parse_perintah


def test_parse_perintah():
    assert parse_perintah("cek dusun2") == ("CEK", "DUSUN2")
    assert parse_perintah("CEK  2") == ("CEK", "DUSUN2")
    assert parse_perintah("Cek Dusun 3") == ("CEK", "DUSUN3")
    assert parse_perintah("cek") == ("CEK", None)
    assert parse_perintah("halo") is None


def _wajib_atribusi(html: str):
    assert SUMBER_RESMI in html
    assert DISCLAIMER in html


def test_semua_halaman_publik_memuat_sumber_dan_disclaimer(client):
    for url in ["/d/desa-contoh", "/d/desa-contoh/dusun/DUSUN2", "/d/desa-contoh/layar", "/d/desa-contoh/cetak"]:
        r = client.get(url)
        assert r.status_code == 200, url
        _wajib_atribusi(r.text)
        assert "Level III (Siaga)" in r.text  # label disalin persis dari MAGMA
        assert "mode contoh" in r.text.lower()


def _login(client):
    html = client.get("/admin/login").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    r = client.post(
        "/admin/login",
        data={"email": "admin@contoh.id", "password": "rahasia-tes-123", "csrf": csrf},
        follow_redirects=False,
    )
    assert r.status_code == 303
    # Sesi dibuat ulang saat login, jadi token CSRF baru diambil dari halaman admin.
    html = client.get("/admin/desa/desa-contoh").text
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def test_admin_wajib_login(client):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as tamu:  # klien baru tanpa sesi, apa pun urutan tesnya
        for url in [
            "/admin/desa/desa-contoh",
            "/admin/desa/desa-contoh/pengumuman",
            "/admin/desa/desa-contoh/perubahan",
        ]:
            r = tamu.get(url, follow_redirects=False)
            assert r.status_code == 303 and r.headers["location"] == "/admin/login"


def test_form_tanpa_csrf_ditolak(client):
    _login(client)
    r = client.post("/admin/desa/desa-contoh/dusun/2/kondisi", data={"kondisi": "aman", "sumber_laporan": "BPBD"})
    assert r.status_code == 400


def test_admin_perbarui_kondisi_lalu_tampil_di_empat_tampilan(client):
    csrf = _login(client)
    r = client.post(
        "/admin/desa/desa-contoh/dusun/2/kondisi",
        data={"kondisi": "rusak_ringan", "sumber_laporan": "BPBD", "catatan": "3 atap rusak", "csrf": csrf},
        follow_redirects=False,
    )
    assert r.status_code == 303
    for url in ["/d/desa-contoh", "/d/desa-contoh/layar", "/d/desa-contoh/cetak"]:
        assert "Rusak ringan" in client.get(url).text

    r = client.post(
        "/sms/masuk",
        headers={"X-Sigap-Token": "token-tes"},
        json={"event": "sms:received", "payload": {"message": "cek dusun2", "phoneNumber": "+6281200000000"}},
    )
    assert r.status_code == 200
    balasan = r.json()["balasan"]
    assert "Rusak ringan" in balasan and "Level III (Siaga)" in balasan
    assert SUMBER_RESMI in balasan and DISCLAIMER in balasan
    assert len(balasan) <= MAKS_KARAKTER


def test_webhook_sms_tanpa_token_ditolak(client):
    r = client.post("/sms/masuk", json={"payload": {"message": "cek", "phoneNumber": "+62812"}})
    assert r.status_code == 401
