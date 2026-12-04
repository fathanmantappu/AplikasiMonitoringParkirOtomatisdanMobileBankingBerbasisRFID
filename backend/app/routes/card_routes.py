"""Routes manajemen kartu RFID/NFC dan pemantauan scan terakhir."""

from __future__ import annotations

from flask import Blueprint, request

from app.responses import created_response, success_response
from app.security import jwt_required, role_required
from app.services import card_service
from app.validators import (
    require_json_object,
    validate_card_status,
    validate_owner_name,
    validate_pagination,
    validate_uid,
)

card_bp = Blueprint("cards", __name__)


@card_bp.post("/api/cards")
@jwt_required
@role_required("admin")
def create_card():
    """Mendaftarkan kartu RFID baru (khusus admin)."""
    data = require_json_object(request.get_json(silent=True))
    uid = validate_uid(data.get("uid"))
    owner_name = validate_owner_name(data.get("owner_name"))
    card = card_service.register_card(uid=uid, owner_name=owner_name)
    return created_response(card)


@card_bp.get("/api/cards")
@jwt_required
@role_required("admin", "operator")
def get_cards():
    """Menampilkan daftar kartu terdaftar beserta saldo (admin & operator)."""
    limit, offset = validate_pagination(
        request.args.get("limit"),
        request.args.get("offset"),
    )
    result = card_service.list_cards(limit=limit, offset=offset)
    return success_response(result)


@card_bp.patch("/api/cards/<uid>")
@jwt_required
@role_required("admin")
def patch_card_status(uid: str):
    """Mengubah status kartu menjadi active atau blocked (khusus admin)."""
    valid_uid = validate_uid(uid)
    data = require_json_object(request.get_json(silent=True))
    status = validate_card_status(data.get("status"))
    updated = card_service.update_card_status(uid=valid_uid, status=status)
    return success_response(updated)


@card_bp.get("/api/last-scan")
@jwt_required
@role_required("admin")
def get_last_scan():
    """Mengambil UID kartu tak dikenal terakhir yang ditap di gerbang (khusus admin)."""
    return success_response(card_service.get_last_scan())
