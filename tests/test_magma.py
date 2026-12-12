from datetime import datetime, timezone

import httpx
import pytest

from app.config import Settings
from app.magma.client import LABEL_LEVEL_DOKUMENTASI, MagmaClient, MagmaError, _waktu_noticenumber, krb_dari_zona


def test_status_gunung_dari_contoh_sama_dengan_sumber(client, db):
    m = MagmaClient(Settings(magma_mode="contoh"), db)
    g = m.status_gunung("SMR")
    assert g.level == 3
    assert g.label == "Level III (Siaga)"
    assert str(g.berlaku_sejak) == "2026-07-15"


def test_rekomendasi_diteruskan_apa_adanya(client, db):
    m = MagmaClient(Settings(magma_mode="contoh"), db)
    r = m.rekomendasi_terbaru("SMR", "Asia/Jakarta")
    assert r.jenis == "VEN"
    assert r.teks.startswith("Rekomendasi\n1. Tidak melakukan aktivitas apapun di sektor tenggara")
    assert r.terbit == datetime(2026, 12, 5, 5, 39, tzinfo=timezone.utc)


def test_noticenumber_2400_adalah_akhir_hari():
    t = _waktu_noticenumber("202612042400", "Asia/Jakarta")
    assert t == datetime(2026, 12, 4, 17, 0, tzinfo=timezone.utc)  # 5 Des 00.00 WIB


def test_volcano_advisory_tidak_dianggap_krb():
    assert krb_dari_zona({"volcano": None, "volcano_advisory": {"indga": 0, "remark": "Pemodelan Lahar"}}) == 0
    assert krb_dari_zona({"volcano": {"indga": 2}}) == 2


def test_label_level_sesuai_dokumentasi():
    assert LABEL_LEVEL_DOKUMENTASI[4] == "Level IV (Awas)"


def test_login_tidak_diulang_dalam_satu_jam(client, db):
    from cryptography.fernet import Fernet

    from app.models import TokenMagma

    db.query(TokenMagma).delete()
    db.commit()
    panggilan = []

    def handler(req: httpx.Request):
        panggilan.append(req.url.path)
        return httpx.Response(401)

    s = Settings(magma_mode="live", magma_app_id="a", magma_secret_key="b", fernet_key=Fernet.generate_key().decode())
    m = MagmaClient(s, db, transport=httpx.MockTransport(handler))
    with pytest.raises(MagmaError, match="401: ditolak server"):
        m._token()
    with pytest.raises(MagmaError, match="1 permintaan per jam"):  # yang gagal pun dihitung
        m._token()
    assert len([p for p in panggilan if p.endswith("/api/login/stakeholder")]) == 1

    # Setelah login berhasil, token dipakai ulang; login ulang (mis. token kedaluwarsa) paling cepat 1 jam.
    from datetime import timedelta

    from app.models import utcnow

    row = db.get(TokenMagma, 1)
    row.last_login_attempt = utcnow() - timedelta(minutes=61)
    db.commit()
    s2 = Settings(magma_mode="live", magma_app_id="a", magma_secret_key="b", fernet_key=s.fernet_key)
    ok = MagmaClient(
        s2,
        db,
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"token": "tkn", "expired_at": "2026-12-31 00:00:00"})
        ),
    )
    assert ok._token() == "tkn" and ok._token() == "tkn"
    with pytest.raises(MagmaError, match="coba lagi setelah"):
        ok._token(paksa_login=True)

    # Cache mode contoh tidak pernah dipakai di mode live.
    from app.models import Snapshot

    snap = Snapshot(jenis="uji_mode", payload="[]", mode="contoh")
    db.add(snap)
    db.commit()
    assert ok._snapshot_terbaru("uji_mode") is None
    assert MagmaClient(Settings(magma_mode="contoh"), db)._snapshot_terbaru("uji_mode") is not None
    db.delete(snap)
    db.query(TokenMagma).delete()
    db.commit()


def test_kunci_tidak_dikirim_ke_alamat_dokumentasi(db):
    from cryptography.fernet import Fernet

    from app.models import TokenMagma

    db.query(TokenMagma).delete()
    db.commit()
    terkirim = []
    s = Settings(
        magma_mode="live",
        magma_app_id="a",
        magma_secret_key="b",
        fernet_key=Fernet.generate_key().decode(),
        magma_base_url="https://documenter.getpostman.com/view/8106830/2sBY4Mu1rW",
    )
    m = MagmaClient(s, db, transport=httpx.MockTransport(lambda req: terkirim.append(req) or httpx.Response(200)))
    with pytest.raises(MagmaError, match="bukan halaman dokumentasi"):
        m._token()
    assert terkirim == []
    db.query(TokenMagma).delete()
    db.commit()


def test_ven_filter_ditolak_pakai_daftar_ven_dan_var_gagal_tidak_menjatuhkan(db):
    from cryptography.fernet import Fernet

    from app.magma import client as modul
    from app.models import Snapshot, TokenMagma

    db.query(TokenMagma).delete()
    db.query(Snapshot).filter(Snapshot.mode == "live").delete()
    db.commit()
    modul._FILTER_VEN_GAGAL.clear()
    jalur = []

    def jawab(req):
        jalur.append(req.url.path)
        p = req.url.path
        if p.endswith("/api/login/stakeholder"):
            return httpx.Response(200, json={"token": "tkn", "expired_at": "2026-12-14 07:00:00"})
        if p.endswith("/ven/filter"):
            return httpx.Response(422, json={"message": "The volcano code field is required."})
        if p.endswith("/api/v2/volcano/ven"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "code_ga": "SMR",
                            "iso_datetime": "2026-12-11T05:00:00Z",
                            "rekomendasi": "Tidak beraktivitas dalam radius 5 km.",
                        }
                    ]
                },
            )
        return httpx.Response(500, json={"message": "galat"})

    s = Settings(
        magma_mode="live",
        magma_app_id="app-id-uji-123",
        magma_secret_key="eyJ.kunci-uji.panjang",
        fernet_key=Fernet.generate_key().decode(),
    )
    m = MagmaClient(s, db, transport=httpx.MockTransport(jawab))
    v = m.ven_terbaru("SMR")
    assert v["iso_datetime"] == "2026-12-11T05:00:00Z"
    r = m.rekomendasi_terbaru("SMR", "Asia/Jakarta")  # VAR 500, VEN dari daftar umum
    assert r.jenis == "VEN" and "radius 5 km" in r.teks
    assert sum(1 for x in jalur if x.endswith("/ven/filter")) == 1  # filter yang ditolak tidak diulang
    try:
        m.var_terbaru("SMR")
    except MagmaError as e:
        assert "Pesan server" in str(e) and "galat" in str(e)
    modul._FILTER_VEN_GAGAL.clear()
    db.query(TokenMagma).delete()
    db.query(Snapshot).filter(Snapshot.mode == "live").delete()
    db.commit()


def test_ven_gabungan_filter_sampai_kemarin_dan_daftar_terbaru(db):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cryptography.fernet import Fernet

    from app.magma import client as modul
    from app.models import Snapshot, TokenMagma

    db.query(TokenMagma).delete()
    db.query(Snapshot).filter(Snapshot.mode == "live").delete()
    db.commit()
    modul._FILTER_VEN_GAGAL.clear()
    hari = min(
        datetime.now(ZoneInfo("Asia/Jakarta")).date(), datetime.now(ZoneInfo("UTC")).date()
    )  # server UTC atau WIB

    def jawab(req):
        p = req.url.path
        if p.endswith("/api/login/stakeholder"):
            return httpx.Response(200, json={"token": "tkn", "expired_at": "2026-12-14 07:00:00"})
        if p.endswith("/ven/filter"):
            if req.url.params["end_date"] >= str(hari):
                return httpx.Response(422, json={"errors": {"end_date": ["Date must be before today"]}})
            return httpx.Response(200, json={"data": [{"code_ga": "SMR", "iso_datetime": "2026-12-01T00:00:00Z"}]})
        if p.endswith("/api/v2/volcano/ven"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"code_ga": "SMR", "iso_datetime": "2026-12-11T16:51:00Z"},
                        {"code_ga": "LWK", "iso_datetime": "2026-12-11T20:00:00Z"},
                    ]
                },
            )
        return httpx.Response(404)

    s = Settings(
        magma_mode="live",
        magma_app_id="app-id-uji-123",
        magma_secret_key="eyJ.kunci-uji.panjang",
        fernet_key=Fernet.generate_key().decode(),
    )
    m = MagmaClient(s, db, transport=httpx.MockTransport(jawab))
    assert m.ven_terbaru("SMR")["iso_datetime"] == "2026-12-11T16:51:00Z"  # terbaru dari daftar umum
    assert not modul._FILTER_VEN_GAGAL  # filter dengan end_date kemarin diterima
    db.query(TokenMagma).delete()
    db.query(Snapshot).filter(Snapshot.mode == "live").delete()
    db.commit()
