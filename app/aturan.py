"""Mesin aturan: level resmi x zona KRB dusun -> tindakan resmi.

Sumber: Lampiran I Permen ESDM No. 15 Tahun 2011.
PENTING: teks di bawah adalah ringkasan tim dari Lampiran I (lihat PRD bagian 6).
Sebelum dikumpulkan, cocokkan kata per kata dengan teks asli Permen di JDIH ESDM.

Fungsi ini murni (tanpa database) dan hanya MEMBACA level; tidak pernah membuat atau mengubah status (aturan 8.3).
"""

from dataclasses import dataclass

SUMBER_PERMEN = "Lampiran I Permen ESDM 15/2011"

# (level, krb) -> (teks tindakan, dilarang_beraktivitas)
_TABEL: dict[tuple[int, int], tuple[str, bool]] = {
    (1, 1): ("Beraktivitas seperti biasa.", False),
    (1, 2): ("Beraktivitas seperti biasa, mengikuti aturan daerah.", False),
    (2, 1): ("Beraktivitas dengan kewaspadaan lebih.", False),
    (2, 2): ("Hindari aktivitas di sekitar kawah.", False),
    (3, 1): ("Hindari lembah sungai yang berhulu dekat puncak.", False),
    (3, 2): ("Tidak boleh beraktivitas, siapkan evakuasi.", True),
    (4, 1): ("Evakuasi atas perintah pemerintah daerah.", False),
    (4, 2): ("Tidak boleh beraktivitas, segera evakuasi.", True),
}


@dataclass(frozen=True)
class Tindakan:
    teks: str
    sumber: str
    dilarang_beraktivitas: bool | None  # None = tergantung rekomendasi PVMBG
    ikuti_rekomendasi_pvmbg: bool


def tindakan_resmi(level: int, krb: int | None) -> Tindakan:
    if level not in (1, 2, 3, 4):
        raise ValueError(f"level tidak dikenal: {level}")
    if krb is None:
        return Tindakan(
            "Zona KRB dusun ini belum diketahui. Ikuti rekomendasi PVMBG terbaru dan arahan BPBD.",
            "PULIH",
            None,
            True,
        )
    if krb == 0:
        return Tindakan(
            "Di luar Kawasan Rawan Bencana gunung api menurut peta MAGMA. Tetap ikuti rekomendasi PVMBG terbaru.",
            "Peta KRB MAGMA Indonesia, PVMBG",
            None,
            True,
        )
    if krb == 3:
        return Tindakan("Ikuti rekomendasi PVMBG untuk kawasan ini.", SUMBER_PERMEN, None, True)
    if krb in (1, 2):
        teks, dilarang = _TABEL[(level, krb)]
        return Tindakan(teks, SUMBER_PERMEN, dilarang, False)
    raise ValueError(f"krb tidak dikenal: {krb}")


LABEL_KRB = {None: "KRB belum diketahui", 0: "Di luar KRB", 1: "KRB I", 2: "KRB II", 3: "KRB III"}
