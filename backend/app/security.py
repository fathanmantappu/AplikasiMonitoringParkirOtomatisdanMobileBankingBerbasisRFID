"""Middleware keamanan: JWT authentication, role authorization, dan API key perangkat."""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Callable

import jwt
from flask import current_app, g, request

from app.config import Config
from app.responses import ErrorCode, forbidden, unauthorized
from app.services import log_service
from app.services.log_service import SecurityEvent

ALLOWED_ROLES = frozenset({"admin", "operator"})


def _get_jwt_secret() -> str:
    try:
        secret = current_app.config.get("JWT_SECRET", "")
    except RuntimeError:
        secret = Config.JWT_SECRET
    if not secret:
        raise RuntimeError("JWT_SECRET belum dikonfigurasi")
    return str(secret)


def _get_jwt_expire_minutes() -> int:
    try:
        minutes = int(current_app.config.get("JWT_EXPIRE_MINUTES", Config.JWT_EXPIRE_MINUTES))
    except RuntimeError:
        minutes = int(Config.JWT_EXPIRE_MINUTES)
    return max(minutes, 1)


def create_access_token(admin_id: int, username: str, role: str) -> tuple[str, int]:
    """Membuat token JWT HS256 dengan klaim sub (str), username, role, iat, exp."""
    expire_minutes = _get_jwt_expire_minutes()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expire_minutes)
    payload = {
        "sub": str(admin_id),
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, _get_jwt_secret(), algorithm="HS256")
    return token, expire_minutes * 60


def decode_access_token(token: str) -> dict[str, Any]:
    """Memverifikasi dan mengurai token JWT HS256."""
    payload = jwt.decode(
        token,
        _get_jwt_secret(),
        algorithms=["HS256"],
        options={"require": ["sub", "role", "exp"]},
    )
    role = payload.get("role")
    if role not in ALLOWED_ROLES:
        raise jwt.InvalidTokenError("Role tidak valid di dalam token")
    try:
        admin_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise jwt.InvalidTokenError("Subject token tidak valid") from exc

    return {
        "id": admin_id,
        "username": str(payload.get("username", "")),
        "role": role,
    }


def get_current_user() -> dict[str, Any] | None:
    """Mengembalikan identitas admin/operator yang sedang login pada request aktif."""
    return g.get("current_user")


def jwt_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Memverifikasi header Authorization: Bearer <token> pada endpoint admin."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        ip_addr = log_service.get_client_ip()
        auth_header = request.headers.get("Authorization", "")
        parts = auth_header.split(" ", 1)

        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            log_service.catat_log(
                SecurityEvent.INVALID_TOKEN,
                detail=f"Header Authorization tidak ada atau format salah pada {request.method} {request.path}",
                ip_address=ip_addr,
            )
            return unauthorized(
                message="Token autentikasi tidak ditemukan atau format tidak valid",
                code=ErrorCode.UNAUTHENTICATED,
            )

        token = parts[1].strip()
        try:
            user = decode_access_token(token)
        except jwt.ExpiredSignatureError:
            log_service.catat_log(
                SecurityEvent.INVALID_TOKEN,
                detail=f"Token JWT kedaluwarsa pada {request.method} {request.path}",
                ip_address=ip_addr,
            )
            return unauthorized(
                message="Token telah kedaluwarsa, silakan login ulang",
                code=ErrorCode.UNAUTHENTICATED,
            )
        except jwt.InvalidTokenError:
            log_service.catat_log(
                SecurityEvent.INVALID_TOKEN,
                detail=f"Token JWT tidak valid pada {request.method} {request.path}",
                ip_address=ip_addr,
            )
            return unauthorized(
                message="Token autentikasi tidak valid",
                code=ErrorCode.UNAUTHENTICATED,
            )

        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def role_required(*roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Membatasi akses endpoint hanya untuk role tertentu (mis. 'admin')."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any):
            user = get_current_user()
            ip_addr = log_service.get_client_ip()

            if user is None:
                log_service.catat_log(
                    SecurityEvent.INVALID_TOKEN,
                    detail=f"Akses tanpa konteks pengguna pada {request.method} {request.path}",
                    ip_address=ip_addr,
                )
                return unauthorized(
                    message="Autentikasi diperlukan",
                    code=ErrorCode.UNAUTHENTICATED,
                )

            if user.get("role") not in roles:
                event = (
                    SecurityEvent.UNAUTHORIZED_TOPUP
                    if request.path.startswith("/api/topup")
                    else SecurityEvent.UNAUTHORIZED_TOPUP
                )
                log_service.catat_log(
                    event,
                    detail=(
                        f"User '{user.get('username')}' (role '{user.get('role')}') "
                        f"mencoba mengakses {request.method} {request.path}"
                    ),
                    ip_address=ip_addr,
                )
                return forbidden(
                    message="Role Anda tidak memiliki izin untuk aksi ini",
                    code=ErrorCode.FORBIDDEN,
                )

            return fn(*args, **kwargs)

        return wrapper

    return decorator


def api_key_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Memverifikasi header X-API-Key milik perangkat ESP32 pada endpoint gerbang."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        ip_addr = log_service.get_client_ip()
        provided_key = request.headers.get("X-API-Key", "")
        expected_key = str(current_app.config.get("DEVICE_API_KEY", "") or "")

        if not expected_key or not provided_key or not hmac.compare_digest(provided_key, expected_key):
            log_service.catat_log(
                SecurityEvent.INVALID_API_KEY,
                detail=f"API key perangkat tidak valid atau kosong pada {request.method} {request.path}",
                ip_address=ip_addr,
            )
            return unauthorized(
                message="API key perangkat tidak valid",
                code=ErrorCode.INVALID_API_KEY,
            )

        return fn(*args, **kwargs)

    return wrapper
