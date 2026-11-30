"""Layanan top-up saldo kartu secara atomik khusus administrator."""

from __future__ import annotations

import uuid
from typing import Any

from flask import current_app

from app import db
from app.config import Config, now_wib
from app.responses import AppError, ErrorCode
from app.validators import validate_topup_amount, validate_uid


def _generate_topup_ref_id() -> str:
    timestamp = now_wib().strftime("%Y%m%d%H%M%S")
    suffix = uuid.uuid4().hex[:12].upper()
    return f"TOPUP-{timestamp}-{suffix}"


def _is_simulate_fail_enabled() -> bool:
    try:
        return bool(current_app.config.get("SIMULATE_FAIL", False))
    except RuntimeError:
        return bool(Config.SIMULATE_FAIL)


def topup_balance(uid: str, amount: int, admin_id: int) -> dict[str, Any]:
    """Menambah saldo kartu dalam satu transaksi atomik dan mencatat ledger transactions."""
    valid_uid = validate_uid(uid)
    valid_amount = validate_topup_amount(amount)
    ref_id = _generate_topup_ref_id()

    with db.transaction() as (_, cursor):
        cursor.execute(
            """
            SELECT id, uid, owner_name, balance, status
            FROM cards
            WHERE uid = %s
            FOR UPDATE
            """,
            (valid_uid,),
        )
        card = cursor.fetchone()

        if card is None:
            raise AppError(
                code=ErrorCode.CARD_NOT_FOUND,
                message="Kartu tidak ditemukan",
                status_code=404,
            )

        if card["status"] != "active":
            raise AppError(
                code=ErrorCode.CARD_BLOCKED,
                message="Kartu sedang diblokir dan tidak dapat diisi saldo",
                status_code=409,
            )

        balance_before = int(card["balance"])
        balance_after = balance_before + valid_amount

        cursor.execute(
            "UPDATE cards SET balance = %s WHERE id = %s",
            (balance_after, int(card["id"])),
        )

        if _is_simulate_fail_enabled():
            raise RuntimeError("SIMULATE_FAIL aktif: membatalkan transaksi top-up untuk uji rollback")

        cursor.execute(
            """
            INSERT INTO transactions (
                card_id, type, amount, balance_before, balance_after, ref_id, performed_by, status
            )
            VALUES (%s, 'topup', %s, %s, %s, %s, %s, 'success')
            """,
            (
                int(card["id"]),
                valid_amount,
                balance_before,
                balance_after,
                ref_id,
                int(admin_id),
            ),
        )
        transaction_id = int(cursor.lastrowid)

    return {
        "transaction_id": transaction_id,
        "uid": card["uid"],
        "amount": valid_amount,
        "balance_before": balance_before,
        "balance_after": balance_after,
    }
