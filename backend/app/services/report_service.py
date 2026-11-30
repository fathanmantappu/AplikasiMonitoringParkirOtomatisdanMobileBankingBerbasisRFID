"""Layanan pelaporan riwayat transaksi dan sesi parkir untuk dashboard admin/operator."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app import db
from app.config import get_timezone


def _format_dt_wib(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        tz = get_timezone()
        dt = value.replace(tzinfo=tz) if value.tzinfo is None else value.astimezone(tz)
        return dt.isoformat()
    return str(value)


def list_transactions(
    uid: str | None = None,
    tx_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Mengambil riwayat mutasi saldo dengan filter opsional uid/type dan pagination."""
    where_clauses: list[str] = []
    params: list[Any] = []

    if uid:
        where_clauses.append("c.uid = %s")
        params.append(uid)
    if tx_type:
        where_clauses.append("t.type = %s")
        params.append(tx_type)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    count_sql = f"""
        SELECT COUNT(*) AS total
        FROM transactions t
        INNER JOIN cards c ON c.id = t.card_id
        {where_sql}
    """
    count_row = db.fetch_one(count_sql, tuple(params))
    total = int(count_row["total"]) if count_row else 0

    data_sql = f"""
        SELECT
            t.id,
            c.uid,
            t.type,
            t.amount,
            t.balance_before,
            t.balance_after,
            t.status,
            a.username AS performed_by,
            t.created_at
        FROM transactions t
        INNER JOIN cards c ON c.id = t.card_id
        LEFT JOIN admins a ON a.id = t.performed_by
        {where_sql}
        ORDER BY t.created_at DESC, t.id DESC
        LIMIT %s OFFSET %s
    """
    rows = db.fetch_all(data_sql, tuple(params + [limit, offset]))

    items = [
        {
            "id": int(row["id"]),
            "uid": row["uid"],
            "type": row["type"],
            "amount": int(row["amount"]),
            "balance_before": int(row["balance_before"]),
            "balance_after": int(row["balance_after"]),
            "status": row["status"],
            "performed_by": row["performed_by"],
            "created_at": _format_dt_wib(row.get("created_at")),
        }
        for row in rows
    ]
    return {"items": items, "total": total}


def list_sessions(
    status: str | None = None,
    uid: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Mengambil daftar sesi parkir dengan filter opsional status/uid dan pagination."""
    where_clauses: list[str] = []
    params: list[Any] = []

    if status:
        where_clauses.append("ps.status = %s")
        params.append(status)
    if uid:
        where_clauses.append("c.uid = %s")
        params.append(uid)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    count_sql = f"""
        SELECT COUNT(*) AS total
        FROM parking_sessions ps
        INNER JOIN cards c ON c.id = ps.card_id
        {where_sql}
    """
    count_row = db.fetch_one(count_sql, tuple(params))
    total = int(count_row["total"]) if count_row else 0

    data_sql = f"""
        SELECT
            ps.id,
            c.uid,
            ps.entry_time,
            ps.exit_time,
            ps.fee,
            ps.status
        FROM parking_sessions ps
        INNER JOIN cards c ON c.id = ps.card_id
        {where_sql}
        ORDER BY ps.entry_time DESC, ps.id DESC
        LIMIT %s OFFSET %s
    """
    rows = db.fetch_all(data_sql, tuple(params + [limit, offset]))

    items = [
        {
            "id": int(row["id"]),
            "uid": row["uid"],
            "entry_time": _format_dt_wib(row.get("entry_time")),
            "exit_time": _format_dt_wib(row.get("exit_time")),
            "fee": int(row["fee"]),
            "status": row["status"],
        }
        for row in rows
    ]
    return {"items": items, "total": total}
