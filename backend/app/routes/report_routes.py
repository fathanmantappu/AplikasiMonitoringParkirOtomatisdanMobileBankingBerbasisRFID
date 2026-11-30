"""Routes laporan transaksi, sesi parkir, dan security logs."""

from __future__ import annotations

from flask import Blueprint, request

from app.responses import AppError, ErrorCode, success_response
from app.security import jwt_required, role_required
from app.services import log_service, report_service
from app.services.log_service import VALID_EVENTS
from app.validators import (
    validate_pagination,
    validate_session_status,
    validate_transaction_type,
    validate_uid,
)

report_bp = Blueprint("reports", __name__)


@report_bp.get("/api/transactions")
@jwt_required
@role_required("admin", "operator")
def get_transactions():
    """Mengambil riwayat mutasi saldo (admin & operator)."""
    uid_raw = request.args.get("uid")
    uid = validate_uid(uid_raw) if uid_raw else None
    tx_type = validate_transaction_type(request.args.get("type"))
    limit, offset = validate_pagination(
        request.args.get("limit"),
        request.args.get("offset"),
    )
    result = report_service.list_transactions(
        uid=uid,
        tx_type=tx_type,
        limit=limit,
        offset=offset,
    )
    return success_response(result)


@report_bp.get("/api/sessions")
@jwt_required
@role_required("admin", "operator")
def get_sessions():
    """Mengambil daftar sesi parkir masuk/keluar (admin & operator)."""
    uid_raw = request.args.get("uid")
    uid = validate_uid(uid_raw) if uid_raw else None
    status = validate_session_status(request.args.get("status"))
    limit, offset = validate_pagination(
        request.args.get("limit"),
        request.args.get("offset"),
    )
    result = report_service.list_sessions(
        status=status,
        uid=uid,
        limit=limit,
        offset=offset,
    )
    return success_response(result)


@report_bp.get("/api/security-logs")
@jwt_required
@role_required("admin")
def get_security_logs():
    """Mengambil catatan kejadian keamanan (khusus admin)."""
    event_raw = request.args.get("event")
    event = event_raw.strip() if event_raw and event_raw.strip() else None
    if event is not None and event not in VALID_EVENTS:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="Filter event security log tidak dikenali",
            status_code=400,
        )
    limit, offset = validate_pagination(
        request.args.get("limit"),
        request.args.get("offset"),
    )
    result = log_service.list_security_logs(
        event=event,
        limit=limit,
        offset=offset,
    )
    return success_response(result)
