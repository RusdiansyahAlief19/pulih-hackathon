import pytest

from app.aturan import SUMBER_PERMEN, tindakan_resmi


@pytest.mark.parametrize("level", [1, 2, 3, 4])
@pytest.mark.parametrize("krb", [1, 2, 3])
def test_semua_kombinasi_level_dan_zona_punya_tindakan(level, krb):
    t = tindakan_resmi(level, krb)
    assert t.teks
    assert t.sumber == SUMBER_PERMEN


def test_krb_ii_siaga_dan_awas_dilarang_beraktivitas():
    assert tindakan_resmi(3, 2).dilarang_beraktivitas is True
    assert tindakan_resmi(4, 2).dilarang_beraktivitas is True
    assert tindakan_resmi(2, 2).dilarang_beraktivitas is False


def test_krb_iii_mengikuti_rekomendasi_pvmbg():
    t = tindakan_resmi(3, 3)
    assert t.ikuti_rekomendasi_pvmbg and t.dilarang_beraktivitas is None


def test_zona_belum_diketahui_tidak_mengarang():
    t = tindakan_resmi(3, None)
    assert t.dilarang_beraktivitas is None and "belum diketahui" in t.teks


def test_level_tidak_dikenal_ditolak():
    with pytest.raises(ValueError):
        tindakan_resmi(5, 1)
