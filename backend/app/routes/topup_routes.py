"""Routes pengisian saldo (top-up) khusus administrator."""

from __future__ import annotations

from flask import Blueprint, request

from app.responses import AppError, success_response
from app.security import get_current_user, jwt_required, role_required
from app.services import log_service, topup_service
from app.services.log_service import SecurityEvent
from app.validators import require_json_object, validate_topup_amount, validate_uid

topup_bp = Blueprint("topup", __name__)


@topup_bp.post("/api/topup")
@jwt_required
@role_required("admin")
def topup_card():
    """Mengisi saldo kartu secara aman dan atomik (hanya role admin)."""
    try:
        data = require_json_object(request.get_json(silent=True))
        uid = validate_uid(data.get("uid"))
        amount = validate_topup_amount(data.get("amount"))
    except AppError as err:
        log_service.catat_log(
            SecurityEvent.INVALID_INPUT,
            detail=f"Input top-up tidak valid ({err.code}): {err.message}",
            ip_address=log_service.get_client_ip(),
        )
        raise

    current_user = get_current_user()
    assert current_user is not None
    result = topup_service.topup_balance(
        uid=uid,
        amount=amount,
        admin_id=int(current_user["id"]),
    )
    return success_response(result)
