"""Teks pesan SMS dan naskah toa. Setiap pesan yang memuat info bencana menyertakan sumber,
waktu, dan disclaimer (Ketentuan Teknis 8.1). Satu SMS maksimal 2 segmen (306 karakter)."""

from __future__ import annotations

from datetime import date

from app.aturan import LABEL_KRB, Tindakan
from app.models import RT, Aktivasi, Dusun, Tugas
from app.waktu import lokal_pendek

MAKS = 306
PREFIX_SIMULASI = "SIMULASI-bukan data resmi. "


def _potong(teks: str, maks: int) -> str:
    return teks if len(teks) <= maks else teks[: maks - 1].rstrip() + "…"


def kaki(berlaku: date | None) -> str:
    waktu = f" {berlaku:%d/%m}" if berlaku else ""
    return f" Sumber: MAGMA Indonesia, PVMBG{waktu}. PULIH, bukan kanal resmi PVMBG"


def _gabung(kepala: str, badan: str, akhir: str) -> str:
    sisa = MAKS - len(kepala) - len(akhir)
    return kepala + _potong(badan, max(40, sisa)) + akhir


def sms_peringatan(
    akt: Aktivasi, nama_gunung: str, dusun: Dusun, rt: RT | None, tindakan: Tindakan, berlaku: date | None
) -> str:
    kepala = PREFIX_SIMULASI if akt.simulasi else ""
    naik = akt.level_sebelum is None or akt.level > akt.level_sebelum
    arah = "" if naik else "turun ke "
    titik = (rt.titik_kumpul if rt and rt.titik_kumpul else dusun.titik_kumpul) or ""
    badan = f"G.{nama_gunung} {arah}{akt.label}. {dusun.nama} ({LABEL_KRB.get(dusun.krb)}): {tindakan.teks}"
    if akt.minta_absen:
        if titik:
            badan += f" Titik kumpul: {titik}."
        akhir = " Balas 1=sudah mengungsi 2=perlu dijemput." + kaki(berlaku)
    else:
        if not naik:
            badan += " Kembali ke rumah ikuti arahan pemda/BPBD."
        akhir = kaki(berlaku)
    return _gabung(kepala, badan, akhir)


def sms_tugas(t: Tugas, zona: str, simulasi: bool) -> list[str]:
    """Pesan tugas; daftar jemput yang panjang dipecah menjadi beberapa SMS."""
    kepala = (PREFIX_SIMULASI if simulasi else "") + f"PULIH T{t.id} {t.petugas.jabatan}: "
    akhir = (
        f" Batas {lokal_pendek(t.batas, zona)}. "
        f"Balas 1 T{t.id}=selesai, 2 T{t.id} kendala=bantuan, 3 T{t.id}=tidak bisa"
    )
    ruang = MAKS - len(kepala) - len(akhir)
    if len(t.isi) <= ruang:
        return [kepala + t.isi + akhir]
    hasil = [kepala + t.isi[:ruang] + akhir]
    lanjut = f"T{t.id} lanjutan: "
    sisa = t.isi[ruang:]
    while sisa:
        hasil.append(lanjut + sisa[: MAKS - len(lanjut)])
        sisa = sisa[MAKS - len(lanjut) :]
    return hasil


def sms_pengingat(t: Tugas, zona: str) -> str:
    return _potong(
        f"PENGINGAT T{t.id} {t.petugas.jabatan}: tugas belum dijawab, batas {lokal_pendek(t.batas, zona)}. "
        f"Balas 1 T{t.id}=selesai, 2 T{t.id} kendala=bantuan, 3 T{t.id}=tidak bisa",
        MAKS,
    )


def isi_tugas_siaga(dusun: Dusun | None, rt: RT | None, tindakan: Tindakan | None, label: str) -> str:
    wilayah = rt.kode if rt else (dusun.nama if dusun else "desa")
    teks = f"{label}. Pastikan warga {wilayah} menerima SMS dan menuju titik kumpul."
    if rt and rt.rentan_kk:
        teks += f" Dampingi {rt.rentan_kk} KK rentan."
    if tindakan:
        teks += f" Tindakan resmi: {tindakan.teks}"
    return teks


def isi_tugas_jemput(rt: RT, daftar: list[tuple[str, str, str]]) -> str:
    """daftar: (nama, nomor, status) untuk warga belum membalas / minta jemput."""
    butuh = [f"{n or 'tanpa nama'} {no}" for n, no, st in daftar if st == "jemput"]
    belum = [f"{n or 'tanpa nama'} {no}" for n, no, st in daftar if st == "belum"]
    teks = f"Datangi warga {rt.kode} ({rt.dusun.nama})."
    if butuh:
        teks += " MINTA JEMPUT: " + "; ".join(butuh) + "."
    if belum:
        teks += " Belum membalas: " + "; ".join(belum) + "."
    return teks


def naskah_toa(
    nama_gunung: str, label: str, dusun_tindakan: list[tuple[Dusun, Tindakan]], tambahan: str, simulasi: bool
) -> str:
    bagian = ["Ini latihan. Ini hanya simulasi." if simulasi else "Perhatian, perhatian."]
    bagian.append(f"Status Gunung {nama_gunung} {label}, menurut MAGMA Indonesia, PVMBG.")
    for d, t in dusun_tindakan:
        teks = f"Warga {d.nama}: {t.teks}"
        if d.titik_kumpul:
            teks += f" Titik kumpul di {d.titik_kumpul}."
        bagian.append(teks)
    if tambahan.strip():
        tambahan = tambahan.strip()
        bagian.append(f"Pesan pemerintah desa: {tambahan}{'' if tambahan[-1] in '.!?' else '.'}")
    bagian.append("Ulangi." if not simulasi else "Sekali lagi, ini hanya latihan.")
    return " ".join(bagian)
