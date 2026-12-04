"""Pembungkus respons JSON seragam dan kelas error aplikasi."""

from __future__ import annotations

from typing import Any

from flask import Response, jsonify


class ErrorCode:
    """Konstanta kode error standar sesuai kontrak Protokol API."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_AMOUNT = "INVALID_AMOUNT"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    INVALID_API_KEY = "INVALID_API_KEY"
    FORBIDDEN = "FORBIDDEN"
    CARD_NOT_FOUND = "CARD_NOT_FOUND"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    UID_EXISTS = "UID_EXISTS"
    CARD_BLOCKED = "CARD_BLOCKED"
    CONFLICT = "CONFLICT"
    TOO_MANY_ATTEMPTS = "TOO_MANY_ATTEMPTS"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Exception terkontrol yang langsung dipetakan menjadi respons error JSON."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def success_response(data: Any = None, status_code: int = 200) -> tuple[Response, int]:
    """Mengembalikan respons sukses standar: {"ok": true, "data": ...}."""
    payload = {"ok": True, "data": data}
    return jsonify(payload), status_code


def created_response(data: Any = None) -> tuple[Response, int]:
    """Mengembalikan respons sukses pembuatan resource (HTTP 201)."""
    return success_response(data=data, status_code=201)


def error_response(code: str, message: str, status_code: int = 400) -> tuple[Response, int]:
    """Mengembalikan respons error standar: {"ok": false, "error": {"code": ..., "message": ...}}."""
    payload = {
        "ok": False,
        "error": {
            "code": code,
            "message": message,
        },
    }
    return jsonify(payload), status_code


def bad_request(
    message: str = "Permintaan tidak valid",
    code: str = ErrorCode.VALIDATION_ERROR,
) -> tuple[Response, int]:
    """HTTP 400 Bad Request."""
    return error_response(code=code, message=message, status_code=400)


def invalid_amount(
    message: str = "Nominal harus bilangan bulat lebih dari 0",
) -> tuple[Response, int]:
    """HTTP 400 Invalid Amount."""
    return error_response(code=ErrorCode.INVALID_AMOUNT, message=message, status_code=400)


def unauthorized(
    message: str = "Autentikasi diperlukan",
    code: str = ErrorCode.UNAUTHENTICATED,
) -> tuple[Response, int]:
    """HTTP 401 Unauthorized."""
    return error_response(code=code, message=message, status_code=401)


def forbidden(
    message: str = "Anda tidak memiliki hak akses untuk tindakan ini",
    code: str = ErrorCode.FORBIDDEN,
) -> tuple[Response, int]:
    """HTTP 403 Forbidden."""
    return error_response(code=code, message=message, status_code=403)


def not_found(
    message: str = "Data tidak ditemukan",
    code: str = ErrorCode.NOT_FOUND,
) -> tuple[Response, int]:
    """HTTP 404 Not Found."""
    return error_response(code=code, message=message, status_code=404)


def conflict(
    message: str = "Terjadi konflik status data",
    code: str = ErrorCode.CONFLICT,
) -> tuple[Response, int]:
    """HTTP 409 Conflict."""
    return error_response(code=code, message=message, status_code=409)


def too_many_requests(
    message: str = "Terlalu banyak percobaan, coba lagi nanti",
    code: str = ErrorCode.TOO_MANY_ATTEMPTS,
) -> tuple[Response, int]:
    """HTTP 429 Too Many Requests."""
    return error_response(code=code, message=message, status_code=429)


def internal_error(
    message: str = "Terjadi kesalahan pada server",
    code: str = ErrorCode.INTERNAL_ERROR,
) -> tuple[Response, int]:
    """HTTP 500 Internal Server Error tanpa membocorkan detail teknis."""
    return error_response(code=code, message=message, status_code=500)


def gate_response(
    status: str,
    reason: str,
    balance: int | None = None,
    fee: int = 0,
    http_status: int = 200,
) -> tuple[Response, int]:
    """Format respons ringkas khusus perangkat gerbang ESP32."""
    return (
        jsonify(
            {
                "status": status,
                "reason": reason,
                "balance": balance,
                "fee": fee,
            }
        ),
        http_status,
    )


# Alias ringkas untuk kenyamanan pemanggilan lintas route
ok = success_response
created = created_response
error = error_response
