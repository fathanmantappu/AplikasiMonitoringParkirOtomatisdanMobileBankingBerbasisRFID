"""Layanan pencatatan dan pembacaan audit kejadian keamanan (security_logs)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from flask import request
from pymysql.connections import Connection

from app import db
from app.config import get_timezone

logger = logging.getLogger(__name__)


class SecurityEvent:
    """Daftar nama event keamanan standar yang disepakati pada Protokol API."""

    UNKNOWN_CARD = "UNKNOWN_CARD"
    BLOCKED_CARD = "BLOCKED_CARD"
    INVALID_API_KEY = "INVALID_API_KEY"
    LOGIN_FAILED = "LOGIN_FAILED"
    UNAUTHORIZED_TOPUP = "UNAUTHORIZED_TOPUP"
    INVALID_TOKEN = "INVALID_TOKEN"
    EXIT_WITHOUT_ENTRY = "EXIT_WITHOUT_ENTRY"
    DUPLICATE_EXIT = "DUPLICATE_EXIT"
    INVALID_INPUT = "INVALID_INPUT"


VALID_EVENTS = frozenset(
    {
        SecurityEvent.UNKNOWN_CARD,
        SecurityEvent.BLOCKED_CARD,
        SecurityEvent.INVALID_API_KEY,
        SecurityEvent.LOGIN_FAILED,
        SecurityEvent.UNAUTHORIZED_TOPUP,
        SecurityEvent.INVALID_TOKEN,
        SecurityEvent.EXIT_WITHOUT_ENTRY,
        SecurityEvent.DUPLICATE_EXIT,
        SecurityEvent.INVALID_INPUT,
    }
)


def get_client_ip() -> str:
    """Mengambil IP klien secara aman (maksimal 45 karakter untuk IPv4/IPv6)."""
    try:
        ip = request.remote_addr or "unknown"
        return str(ip)[:45]
    except RuntimeError:
        return "unknown"


def _format_timestamp_wib(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        tz = get_timezone()
        dt = value.replace(tzinfo=tz) if value.tzinfo is None else value.astimezone(tz)
        return dt.isoformat()
    return str(value)


def catat_log(
    event: str,
    detail: str = "",
    ip_address: str | None = None,
    conn: Connection | None = None,
) -> bool:
    """Menyimpan kejadian keamanan ke tabel security_logs tanpa memuat rahasia."""
    resolved_ip = (ip_address if ip_address is not None else get_client_ip())[:45]
    clean_event = str(event)[:50]
    clean_detail = str(detail) if detail is not None else ""

    sql = """
        INSERT INTO security_logs (event, detail, ip_address)
        VALUES (%s, %s, %s)
    """

    if conn is not None:
        try:
            db.execute_query(sql, (clean_event, clean_detail, resolved_ip), conn=conn, commit_after=False)
            return True
        except Exception as exc:
            logger.warning("Gagal mencatat security_logs (%s): %s", clean_event, exc)
            return False

    # Gunakan koneksi terpisah dan commit langsung agar log tetap tersimpan
    # meskipun transaksi bisnis utama mengalami rollback.
    dedicated_conn: Connection | None = None
    try:
        dedicated_conn = db.create_connection()
        db.execute_query(
            sql,
            (clean_event, clean_detail, resolved_ip),
            conn=dedicated_conn,
            commit_after=True,
        )
        return True
    except Exception as exc:
        logger.warning("Gagal mencatat security_logs (%s): %s", clean_event, exc)
        return False
    finally:
        if dedicated_conn is not None and dedicated_conn.open:
            dedicated_conn.close()


def list_security_logs(
    event: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Mengambil daftar log keamanan dengan filter event opsional dan pagination."""
    where_clauses: list[str] = []
    params: list[Any] = []

    if event:
        where_clauses.append("event = %s")
        params.append(event)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    count_sql = f"SELECT COUNT(*) AS total FROM security_logs {where_sql}"
    count_row = db.fetch_one(count_sql, tuple(params))
    total = int(count_row["total"]) if count_row else 0

    data_sql = f"""
        SELECT id, event, detail, ip_address, created_at
        FROM security_logs
        {where_sql}
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
    """
    rows = db.fetch_all(data_sql, tuple(params + [limit, offset]))

    items = [
        {
            "id": row["id"],
            "event": row["event"],
            "detail": row["detail"],
            "ip_address": row["ip_address"],
            "created_at": _format_timestamp_wib(row.get("created_at")),
        }
        for row in rows
    ]
    return {"items": items, "total": total}
