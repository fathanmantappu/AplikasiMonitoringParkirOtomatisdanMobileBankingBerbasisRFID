"""Layanan autentikasi admin/operator dan rate limiting percobaan login."""

from __future__ import annotations

import threading
import time
from typing import Any

import bcrypt

from app import db
from app.responses import AppError, ErrorCode
from app.security import create_access_token
from app.services import log_service
from app.services.log_service import SecurityEvent

MAX_FAILED_ATTEMPTS = 5
WINDOW_SECONDS = 300  # 5 menit

_rate_lock = threading.Lock()
_failed_attempts: dict[str, list[float]] = {}


def _prune_attempts(ip_address: str, now: float) -> list[float]:
    cutoff = now - WINDOW_SECONDS
    recent = [ts for ts in _failed_attempts.get(ip_address, []) if ts > cutoff]
    if recent:
        _failed_attempts[ip_address] = recent
    else:
        _failed_attempts.pop(ip_address, None)
    return recent


def is_rate_limited(ip_address: str) -> bool:
    """Memeriksa apakah IP telah mencapai batas gagal login (5 kali dalam 5 menit)."""
    now = time.monotonic()
    with _rate_lock:
        recent = _prune_attempts(ip_address, now)
        return len(recent) >= MAX_FAILED_ATTEMPTS


def record_failed_attempt(ip_address: str) -> int:
    """Mencatat kegagalan login untuk IP tertentu dan mengembalikan total dalam window."""
    now = time.monotonic()
    with _rate_lock:
        recent = _prune_attempts(ip_address, now)
        recent.append(now)
        _failed_attempts[ip_address] = recent
        return len(recent)


def clear_failed_attempts(ip_address: str) -> None:
    """Menghapus catatan kegagalan login setelah IP berhasil login."""
    with _rate_lock:
        _failed_attempts.pop(ip_address, None)


def reset_rate_limiter() -> None:
    """Mengosongkan state rate limiter (berguna saat unit testing)."""
    with _rate_lock:
        _failed_attempts.clear()


def _verify_password(plain_password: str, stored_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            stored_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def login(username: str, password: str, ip_address: str | None = None) -> dict[str, Any]:
    """Memverifikasi kredensial admin/operator dan menerbitkan token JWT."""
    client_ip = (ip_address if ip_address is not None else log_service.get_client_ip())[:45]

    if is_rate_limited(client_ip):
        log_service.catat_log(
            SecurityEvent.LOGIN_FAILED,
            detail=f"Rate limit login tercapai untuk username '{username[:50]}'",
            ip_address=client_ip,
        )
        raise AppError(
            code=ErrorCode.TOO_MANY_ATTEMPTS,
            message="Terlalu banyak percobaan login gagal. Silakan coba lagi dalam 5 menit.",
            status_code=429,
        )

    admin = db.fetch_one(
        """
        SELECT id, username, password_hash, role
        FROM admins
        WHERE username = %s
        LIMIT 1
        """,
        (username,),
    )

    password_valid = admin is not None and _verify_password(password, str(admin["password_hash"]))
    if not password_valid:
        attempt_count = record_failed_attempt(client_ip)
        log_service.catat_log(
            SecurityEvent.LOGIN_FAILED,
            detail=f"Login gagal untuk username '{username[:50]}' (percobaan ke-{attempt_count})",
            ip_address=client_ip,
        )
        # Pesan seragam: tidak membedakan username salah vs password salah.
        raise AppError(
            code=ErrorCode.INVALID_CREDENTIALS,
            message="Username atau password salah",
            status_code=401,
        )

    clear_failed_attempts(client_ip)
    token, expires_in = create_access_token(
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        role=str(admin["role"]),
    )
    return {
        "token": token,
        "expires_in": expires_in,
        "username": admin["username"],
        "role": admin["role"],
    }
