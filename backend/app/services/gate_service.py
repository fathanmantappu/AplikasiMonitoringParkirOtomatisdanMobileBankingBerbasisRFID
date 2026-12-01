"""Logika transaksi gerbang (Backend B): masuk dan keluar.

Prinsip keamanan dan konsistensi:
  1. Semua perubahan data dalam SATU database transaction (atomik).
     Gagal di tengah -> ROLLBACK -> saldo dan riwayat tetap seperti semula.
  2. Baris kartu dikunci (SELECT ... FOR UPDATE) -> dua request bersamaan
     untuk kartu yang sama diproses bergantian, bukan berbarengan.
  3. ref_id "EXIT-<id sesi>" bersifat UNIQUE + sesi yang sudah 'closed'
     tidak bisa ditutup lagi -> tidak mungkin potong saldo dua kali.
  4. Penulisan security_logs memakai koneksi terpisah (log_service.catat_log)
     dan dilakukan SETELAH transaksi selesai, jadi log tetap ada walau
     transaksi di-rollback.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pymysql
from flask import current_app

from app import db
from app.config import Config, now_wib
from app.services import card_service, log_service
from app.services.log_service import SecurityEvent
from app.services.tarif import hitung_tarif


# ---------- pembantu ----------
def _sekarang() -> datetime:
    """Waktu WIB tanpa info zona, sama dengan bentuk DATETIME dari database."""
    return now_wib().replace(tzinfo=None)


def _cfg(name: str, default: Any) -> Any:
    """Baca konfigurasi dari app.config (bisa diubah saat tes), cadangan: kelas Config."""
    try:
        return current_app.config.get(name, getattr(Config, name, default))
    except RuntimeError:  # di luar konteks aplikasi Flask
        return getattr(Config, name, default)


def _hasil(status: str, reason: str, balance: int | None = None, fee: int = 0) -> dict[str, Any]:
    return {"status": status, "reason": reason, "balance": balance, "fee": fee}


def _allow(balance: int, fee: int = 0) -> dict[str, Any]:
    return _hasil("allow", "OK", balance, fee)


def _deny(reason: str, balance: int | None = None, fee: int = 0) -> dict[str, Any]:
    return _hasil("deny", reason, balance, fee)


def _tulis_log(log: tuple[str, str] | None, ip: str | None) -> None:
    if log:
        log_service.catat_log(log[0], detail=log[1], ip_address=ip)


# ---------- pemeriksaan awal kartu (di luar transaksi) ----------
def _validasi_kartu(uid: str, ip: str | None):
    """Kembalikan (card, penolakan). penolakan = None jika kartu sah dan aktif."""
    cek = card_service.cek_kartu(uid)  # milik Backend A: {found, active, reason, card}
    if not cek["found"]:
        card_service.set_last_scan(uid, registered=False)  # agar admin bisa mendaftarkannya
        log_service.catat_log(SecurityEvent.UNKNOWN_CARD, detail=f"UID {uid}", ip_address=ip)
        return None, _deny("KARTU_TIDAK_DIKENAL")

    card = cek["card"]
    if not cek["active"]:
        log_service.catat_log(SecurityEvent.BLOCKED_CARD, detail=f"UID {uid}", ip_address=ip)
        return None, _deny("KARTU_DIBLOKIR", card["balance"])
    return card, None


# =====================================================================
#  MASUK
# =====================================================================
def proses_masuk(uid: str, ip: str | None = None) -> dict[str, Any]:
    card, tolak = _validasi_kartu(uid, ip)
    if tolak:
        return tolak

    with db.transaction() as (_, cursor):
        hasil, log = _masuk_tx(cursor, card)
    _tulis_log(log, ip)
    return hasil


def _masuk_tx(cursor, card: dict[str, Any]):
    # Kunci baris kartu, ambil data terbaru
    cursor.execute("SELECT balance, status FROM cards WHERE id = %s FOR UPDATE", (card["id"],))
    fresh = cursor.fetchone()
    if fresh["status"] != "active":
        return _deny("KARTU_DIBLOKIR", fresh["balance"]), (
            SecurityEvent.BLOCKED_CARD, f"UID {card['uid']}")

    # Masuk dua kali tanpa keluar -> tolak
    cursor.execute(
        "SELECT id FROM parking_sessions WHERE card_id = %s AND status = 'open' FOR UPDATE",
        (card["id"],),
    )
    if cursor.fetchone():
        return _deny("SUDAH_MASUK", fresh["balance"]), None

    # (Opsional) saldo minimal untuk boleh masuk. 0 = tidak dicek.
    minimal = int(_cfg("ENTRY_MIN_BALANCE", 0))
    if minimal > 0 and fresh["balance"] < minimal:
        return _deny("SALDO_KURANG", fresh["balance"], minimal), None

    cursor.execute(
        "INSERT INTO parking_sessions (card_id, entry_time, status) VALUES (%s, %s, 'open')",
        (card["id"], _sekarang()),
    )
    return _allow(fresh["balance"], 0), None


# =====================================================================
#  KELUAR
# =====================================================================
def proses_keluar(uid: str, ip: str | None = None) -> dict[str, Any]:
    card, tolak = _validasi_kartu(uid, ip)
    if tolak:
        return tolak

    try:
        with db.transaction() as (_, cursor):
            hasil, log = _keluar_tx(cursor, card)
    except pymysql.err.IntegrityError:
        # Sabuk pengaman: ref_id UNIQUE menolak potongan kedua
        hasil = _deny("DUPLIKAT")
        log = (SecurityEvent.DUPLICATE_EXIT, f"UID {uid}: ref_id bentrok")

    _tulis_log(log, ip)
    return hasil


def _keluar_tx(cursor, card: dict[str, Any]):
    # 1. Kunci baris kartu
    cursor.execute("SELECT balance, status FROM cards WHERE id = %s FOR UPDATE", (card["id"],))
    fresh = cursor.fetchone()
    if fresh["status"] != "active":
        return _deny("KARTU_DIBLOKIR", fresh["balance"]), (
            SecurityEvent.BLOCKED_CARD, f"UID {card['uid']}")

    sekarang = _sekarang()

    # 2. Cari sesi yang masih terbuka
    cursor.execute(
        "SELECT id, entry_time FROM parking_sessions "
        "WHERE card_id = %s AND status = 'open' "
        "ORDER BY entry_time DESC LIMIT 1 FOR UPDATE",
        (card["id"],),
    )
    sesi = cursor.fetchone()

    if sesi is None:
        # Apakah ini request ulang sesaat setelah keluar sukses?
        cursor.execute(
            "SELECT exit_time FROM parking_sessions "
            "WHERE card_id = %s AND status = 'closed' "
            "ORDER BY exit_time DESC LIMIT 1",
            (card["id"],),
        )
        terakhir = cursor.fetchone()
        jendela = int(_cfg("DUPLICATE_WINDOW_SEC", 10))
        if terakhir and terakhir["exit_time"] and \
                (sekarang - terakhir["exit_time"]).total_seconds() <= jendela:
            return _deny("DUPLIKAT", fresh["balance"]), (
                SecurityEvent.DUPLICATE_EXIT, f"UID {card['uid']}: keluar diulang")
        return _deny("TIDAK_ADA_SESI", fresh["balance"]), (
            SecurityEvent.EXIT_WITHOUT_ENTRY, f"UID {card['uid']}: keluar tanpa catatan masuk")

    # 3. Hitung tarif dan cek saldo
    tarif = hitung_tarif(sesi["entry_time"], sekarang)
    saldo_lama = int(fresh["balance"])
    if saldo_lama < tarif:
        # Tidak ada yang diubah: saldo tetap, sesi tetap open
        return _deny("SALDO_KURANG", saldo_lama, tarif), None

    saldo_baru = saldo_lama - tarif

    # 4. Potong saldo
    cursor.execute("UPDATE cards SET balance = %s WHERE id = %s", (saldo_baru, card["id"]))

    # Titik uji T10: gagal SENGAJA setelah saldo diubah, sebelum ledger ditulis.
    # Hasil yang benar: ROLLBACK, saldo kembali ke saldo_lama.
    if _cfg("SIMULATE_FAIL", False):
        raise RuntimeError("SIMULATE_FAIL aktif: gagal sengaja di tengah transaksi keluar")

    # 5. Tulis ledger (ref_id UNIQUE = anti potong ganda)
    cursor.execute(
        "INSERT INTO transactions "
        "(card_id, type, amount, balance_before, balance_after, ref_id, performed_by, status, created_at) "
        "VALUES (%s, 'parking_fee', %s, %s, %s, %s, NULL, 'success', %s)",
        (card["id"], tarif, saldo_lama, saldo_baru, f"EXIT-{sesi['id']}", sekarang),
    )

    # 6. Tutup sesi (hanya jika masih open)
    cursor.execute(
        "UPDATE parking_sessions SET exit_time = %s, fee = %s, status = 'closed' "
        "WHERE id = %s AND status = 'open'",
        (sekarang, tarif, sesi["id"]),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("Sesi sudah tidak berstatus open")  # -> ROLLBACK

    return _allow(saldo_baru, tarif), None