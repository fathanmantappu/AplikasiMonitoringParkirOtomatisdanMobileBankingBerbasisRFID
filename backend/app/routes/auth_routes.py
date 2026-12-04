"""Routes autentikasi admin dan operator."""

from __future__ import annotations

from flask import Blueprint, request

from app.responses import success_response
from app.services import auth_service, log_service
from app.validators import validate_login_payload

auth_bp = Blueprint("auth", __name__)


@auth_bp.post("/api/admin/login")
def admin_login():
    """Endpoint login admin/operator untuk memperoleh JWT."""
    payload = request.get_json(silent=True)
    username, password = validate_login_payload(payload)
    result = auth_service.login(
        username=username,
        password=password,
        ip_address=log_service.get_client_ip(),
    )
    return success_response(result)
