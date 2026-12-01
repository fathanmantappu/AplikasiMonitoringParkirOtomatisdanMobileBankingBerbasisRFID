"""Endpoint gerbang untuk ESP32: POST /api/gate/scan (Backend B)."""

from __future__ import annotations

from flask import Blueprint, current_app, request

from app.responses import AppError, ErrorCode, gate_response
from app.security import api_key_required
from app.services import gate_service, log_service
from app.services.log_service import SecurityEvent
from app.validators import require_json_object, validate_uid

# Nama harus gate_bp: dicari oleh BLUEPRINT_SPECS di app/__init__.py
gate_bp = Blueprint("gate", __name__)


@gate_bp.post("/api/gate/scan")
@api_key_required
def scan_gate():
    """Kartu ditap di gerbang. Keputusan allow/deny selalu dibalas HTTP 200."""
    ip = log_service.get_client_ip()

    try:
        data = require_json_object(request.get_json(silent=True))
        uid_raw = data.get("uid")
        uid = validate_uid(uid_raw.strip().upper() if isinstance(uid_raw, str) else uid_raw)
        gate = data.get("gate")
        if gate not in ("entry", "exit"):
            raise AppError(ErrorCode.VALIDATION_ERROR, 'gate harus "entry" atau "exit"', 400)
    except AppError as err:
        log_service.catat_log(
            SecurityEvent.INVALID_INPUT,
            detail=f"Input gate/scan tidak valid ({err.code}): {err.message}",
            ip_address=ip,
        )
        raise

    try:
        if gate == "entry":
            hasil = gate_service.proses_masuk(uid, ip)
        else:
            hasil = gate_service.proses_keluar(uid, ip)
    except Exception:
        # Detail hanya di log server. Ke perangkat: deny, palang TIDAK dibuka.
        current_app.logger.exception("Gagal memproses gate/scan uid=%s gate=%s", uid, gate)
        return gate_response(status="deny", reason="ERROR_SISTEM", balance=None, fee=0)

    return gate_response(
        status=hasil["status"],
        reason=hasil["reason"],
        balance=hasil["balance"],
        fee=hasil["fee"],
    )