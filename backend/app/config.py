"""Konfigurasi aplikasi Flask yang dimuat dari file .env."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Muat .env tanpa menimpa environment variable yang sudah disetel sistem.
load_dotenv(dotenv_path=ENV_PATH, override=False)


def _get_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _get_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(raw: str | None) -> str | list[str]:
    if not raw or raw.strip() == "" or raw.strip() == "*":
        return "*"
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or "*"


def get_timezone(tz_name: str | None = None) -> tzinfo:
    """Mengembalikan objek tzinfo untuk zona waktu aplikasi (default Asia/Jakarta)."""
    name = tz_name or os.getenv("TZ", "Asia/Jakarta")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        # Fallback aman bila database tzdata tidak tersedia di Windows.
        return timezone(timedelta(hours=7), name="WIB")


def now_wib(tz_name: str | None = None) -> datetime:
    """Mengembalikan waktu saat ini dalam zona waktu Asia/Jakarta (+07:00)."""
    return datetime.now(get_timezone(tz_name))


class Config:
    """Konfigurasi terpusat aplikasi e-Money gerbang parkir."""

    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = _get_int("DB_PORT", 3306)
    DB_USER: str = os.getenv("DB_USER", "app_user")
    DB_PASS: str = os.getenv("DB_PASS", "")
    DB_NAME: str = os.getenv("DB_NAME", "emoney")

    JWT_SECRET: str = os.getenv("JWT_SECRET", "")
    JWT_EXPIRE_MINUTES: int = _get_int("JWT_EXPIRE_MINUTES", 60)
    DEVICE_API_KEY: str = os.getenv("DEVICE_API_KEY", "")

    MAX_TOPUP: int = _get_int("MAX_TOPUP", 500000)
    TARIF_JAM_PERTAMA: int = _get_int("TARIF_JAM_PERTAMA", 2000)
    TARIF_JAM_BERIKUTNYA: int = _get_int("TARIF_JAM_BERIKUTNYA", 1000)
    TARIF_MAKS_HARIAN: int = _get_int("TARIF_MAKS_HARIAN", 5000)

    TZ: str = os.getenv("TZ", "Asia/Jakarta")
    CORS_ORIGINS: str | list[str] = _parse_cors_origins(os.getenv("CORS_ORIGINS", "*"))
    FLASK_DEBUG: bool = _get_bool("FLASK_DEBUG", False)
    SIMULATE_FAIL: bool = _get_bool("SIMULATE_FAIL", False)

    JSON_SORT_KEYS: bool = False
