"""Layanan manajemen kartu RFID/NFC dan cache UID scan terakhir."""

from __future__ import annotations

import threading
from typing import Any

import pymysql
from pymysql.connections import Connection

from app import db
from app.config import now_wib
from app.responses import AppError, ErrorCode

_last_scan_lock = threading.Lock()
_last_scan: dict[str, Any] | None = None


def set_last_scan(uid: str, registered: bool = False) -> dict[str, Any]:
    """Menyimpan UID kartu terakhir (khususnya tak dikenal) di memori server."""
    global _last_scan
    entry = {
        "uid": uid,
        "scanned_at": now_wib().isoformat(),
        "registered": bool(registered),
    }
    with _last_scan_lock:
        _last_scan = entry
        return dict(entry)


def get_last_scan() -> dict[str, Any] | None:
    """Mengambil UID kartu terakhir yang tersimpan di memori server."""
    with _last_scan_lock:
        return dict(_last_scan) if _last_scan is not None else None


def clear_last_scan() -> None:
    """Mengosongkan cache last scan (berguna saat pengujian)."""
    global _last_scan
    with _last_scan_lock:
        _last_scan = None


def _serialize_card(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "uid": row["uid"],
        "owner_name": row["owner_name"],
        "balance": int(row["balance"]),
        "status": row["status"],
    }


def cek_kartu(uid: str, conn: Connection | None = None) -> dict[str, Any]:
    """Memeriksa keberadaan dan status kartu; dipakai bersama Backend A & Backend B."""
    card = db.fetch_one(
        """
        SELECT id, uid, owner_name, balance, status, created_at
        FROM cards
        WHERE uid = %s
        LIMIT 1
        """,
        (uid,),
        conn=conn,
    )
    if card is None:
        return {
            "found": False,
            "active": False,
            "reason": "KARTU_TIDAK_DIKENAL",
            "card": None,
        }

    serialized = _serialize_card(card)
    if card["status"] != "active":
        return {
            "found": True,
            "active": False,
            "reason": "KARTU_DIBLOKIR",
            "card": serialized,
        }

    return {
        "found": True,
        "active": True,
        "reason": "OK",
        "card": serialized,
    }


def register_card(uid: str, owner_name: str) -> dict[str, Any]:
    """Mendaftarkan kartu RFID baru dengan saldo awal Rp0 dan status active."""
    global _last_scan
    try:
        with db.transaction() as (conn, cursor):
            existing = db.fetch_one(
                "SELECT id FROM cards WHERE uid = %s LIMIT 1",
                (uid,),
                conn=conn,
            )
            if existing is not None:
                raise AppError(
                    code=ErrorCode.UID_EXISTS,
                    message="Kartu dengan UID ini sudah terdaftar",
                    status_code=409,
                )

            cursor.execute(
                """
                INSERT INTO cards (uid, owner_name, balance, status)
                VALUES (%s, %s, 0, 'active')
                """,
                (uid, owner_name),
            )
            card_id = int(cursor.lastrowid)
    except pymysql.IntegrityError as exc:
        raise AppError(
            code=ErrorCode.UID_EXISTS,
            message="Kartu dengan UID ini sudah terdaftar",
            status_code=409,
        ) from exc

    with _last_scan_lock:
        if _last_scan is not None and _last_scan.get("uid") == uid:
            _last_scan["registered"] = True

    return {
        "id": card_id,
        "uid": uid,
        "owner_name": owner_name,
        "balance": 0,
        "status": "active",
    }


def update_card_status(uid: str, status: str) -> dict[str, Any]:
    """Mengubah status kartu ('active' atau 'blocked') secara atomik."""
    with db.transaction() as (conn, cursor):
        card = db.fetch_one(
            """
            SELECT id, uid, owner_name, balance, status
            FROM cards
            WHERE uid = %s
            FOR UPDATE
            """,
            (uid,),
            conn=conn,
        )
        if card is None:
            raise AppError(
                code=ErrorCode.CARD_NOT_FOUND,
                message="Kartu tidak ditemukan",
                status_code=404,
            )

        cursor.execute(
            "UPDATE cards SET status = %s WHERE id = %s",
            (status, int(card["id"])),
        )
        updated = dict(card)
        updated["status"] = status
        return _serialize_card(updated)


def list_cards(limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """Mengambil daftar kartu terdaftar dengan pagination limit dan offset."""
    count_row = db.fetch_one("SELECT COUNT(*) AS total FROM cards")
    total = int(count_row["total"]) if count_row else 0

    rows = db.fetch_all(
        """
        SELECT id, uid, owner_name, balance, status
        FROM cards
        ORDER BY id DESC
        LIMIT %s OFFSET %s
        """,
        (limit, offset),
    )
    return {
        "items": [_serialize_card(row) for row in rows],
        "total": total,
    }
