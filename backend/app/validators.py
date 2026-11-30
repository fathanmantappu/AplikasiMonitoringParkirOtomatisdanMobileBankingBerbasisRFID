"""Validasi input ketat untuk API e-Money gerbang parkir."""

from __future__ import annotations

import re
from typing import Any

from flask import current_app

from app.config import Config
from app.responses import AppError, ErrorCode

UID_REGEX = re.compile(r"^[0-9A-F]{8,20}$")
ALLOWED_CARD_STATUSES = frozenset({"active", "blocked"})
ALLOWED_TRANSACTION_TYPES = frozenset({"topup", "parking_fee"})
ALLOWED_SESSION_STATUSES = frozenset({"open", "closed"})


def require_json_object(payload: Any) -> dict[str, Any]:
    """Memastikan body request berbentuk JSON object (dict)."""
    if not isinstance(payload, dict):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Body request harus berupa objek JSON",
            status_code=400,
        )
    return payload


def validate_uid(uid: Any) -> str:
    """Memvalidasi UID kartu harus string heksadesimal huruf besar (8-20 karakter)."""
    if not isinstance(uid, str) or not UID_REGEX.fullmatch(uid):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Format UID kartu tidak valid (wajib 8-20 karakter heksadesimal huruf besar)",
            status_code=400,
        )
    return uid


def validate_owner_name(owner_name: Any) -> str:
    """Memvalidasi nama pemilik kartu tidak kosong dan maksimal 100 karakter."""
    if not isinstance(owner_name, str):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Nama pemilik kartu wajib diisi",
            status_code=400,
        )
    cleaned = owner_name.strip()
    if not cleaned:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Nama pemilik kartu tidak boleh kosong",
            status_code=400,
        )
    if len(cleaned) > 100:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Nama pemilik kartu maksimal 100 karakter",
            status_code=400,
        )
    return cleaned


def _resolve_max_topup(max_topup: int | None) -> int:
    if max_topup is not None:
        return max_topup
    try:
        return int(current_app.config.get("MAX_TOPUP", Config.MAX_TOPUP))
    except RuntimeError:
        return int(Config.MAX_TOPUP)


def validate_topup_amount(amount: Any, max_topup: int | None = None) -> int:
    """Memvalidasi nominal top-up: wajib int murni (bukan bool/float/str), > 0, <= MAX_TOPUP."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise AppError(
            code=ErrorCode.INVALID_AMOUNT,
            message="Nominal top-up harus berupa bilangan bulat (integer)",
            status_code=400,
        )
    if amount <= 0:
        raise AppError(
            code=ErrorCode.INVALID_AMOUNT,
            message="Nominal top-up harus lebih dari 0",
            status_code=400,
        )
    limit = _resolve_max_topup(max_topup)
    if amount > limit:
        raise AppError(
            code=ErrorCode.INVALID_AMOUNT,
            message=f"Nominal top-up melebihi batas maksimum ({limit})",
            status_code=400,
        )
    return amount


def validate_card_status(status: Any) -> str:
    """Memvalidasi status kartu hanya boleh 'active' atau 'blocked'."""
    if not isinstance(status, str) or status not in ALLOWED_CARD_STATUSES:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Status kartu harus 'active' atau 'blocked'",
            status_code=400,
        )
    return status


def validate_login_payload(payload: Any) -> tuple[str, str]:
    """Memvalidasi bentuk payload login tanpa memfilter karakter SQL (uji prepared statement)."""
    data = require_json_object(payload)
    username = data.get("username")
    password = data.get("password")

    if not isinstance(username, str) or not username.strip() or len(username.strip()) > 50:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Username wajib diisi (maksimal 50 karakter)",
            status_code=400,
        )
    if not isinstance(password, str) or len(password) == 0 or len(password) > 255:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Password wajib diisi",
            status_code=400,
        )
    return username.strip(), password


def validate_pagination(limit_raw: Any, offset_raw: Any) -> tuple[int, int]:
    """Memvalidasi query parameter pagination limit (1..200) dan offset (>= 0)."""
    limit = 50
    offset = 0

    if limit_raw is not None and str(limit_raw).strip() != "":
        try:
            limit = int(str(limit_raw).strip())
        except ValueError as exc:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="Parameter limit harus berupa bilangan bulat",
                status_code=400,
            ) from exc
        if limit < 1 or limit > 200:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="Parameter limit harus bernilai antara 1 hingga 200",
                status_code=400,
            )

    if offset_raw is not None and str(offset_raw).strip() != "":
        try:
            offset = int(str(offset_raw).strip())
        except ValueError as exc:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="Parameter offset harus berupa bilangan bulat",
                status_code=400,
            ) from exc
        if offset < 0:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="Parameter offset tidak boleh bernilai negatif",
                status_code=400,
            )

    return limit, offset


def validate_transaction_type(tx_type: Any) -> str | None:
    """Memvalidasi filter opsional tipe transaksi ('topup' atau 'parking_fee')."""
    if tx_type is None or str(tx_type).strip() == "":
        return None
    cleaned = str(tx_type).strip()
    if cleaned not in ALLOWED_TRANSACTION_TYPES:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Filter type harus 'topup' atau 'parking_fee'",
            status_code=400,
        )
    return cleaned


def validate_session_status(status: Any) -> str | None:
    """Memvalidasi filter opsional status sesi parkir ('open' atau 'closed')."""
    if status is None or str(status).strip() == "":
        return None
    cleaned = str(status).strip()
    if cleaned not in ALLOWED_SESSION_STATUSES:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Filter status harus 'open' atau 'closed'",
            status_code=400,
        )
    return cleaned
