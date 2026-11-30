"""Skrip inisialisasi akun awal admin dan operator menggunakan hash bcrypt."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import bcrypt
import pymysql

# Pastikan folder backend/ berada di sys.path saat dijalankan dari direktori mana pun.
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Config  # noqa: E402
from app.db import create_connection, fetch_one, transaction  # noqa: E402


def hash_password(plain_password: str) -> str:
    """Menghasilkan hash bcrypt aman (12 rounds) dalam bentuk string UTF-8."""
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(rounds=12))
    return hashed.decode("utf-8")


def seed_initial_accounts() -> None:
    """Membuat akun default admin dan operator secara idempoten."""
    accounts = [
        {
            "username": os.getenv("SEED_ADMIN_USERNAME", "admin"),
            "password": os.getenv("SEED_ADMIN_PASSWORD", "AdminParkir#2026"),
            "role": "admin",
        },
        {
            "username": os.getenv("SEED_OPERATOR_USERNAME", "operator"),
            "password": os.getenv("SEED_OPERATOR_PASSWORD", "OperatorParkir#2026"),
            "role": "operator",
        },
    ]

    conn = create_connection(Config)
    try:
        with transaction(conn) as (_, cursor):
            for acc in accounts:
                existing = fetch_one(
                    "SELECT id, username, role FROM admins WHERE username = %s",
                    (acc["username"],),
                    conn=conn,
                )
                if existing is not None:
                    print(
                        f"[SKIP] Akun '{acc['username']}' "
                        f"(role: {existing['role']}) sudah ada."
                    )
                    continue

                password_hash = hash_password(acc["password"])
                cursor.execute(
                    """
                    INSERT INTO admins (username, password_hash, role)
                    VALUES (%s, %s, %s)
                    """,
                    (acc["username"], password_hash, acc["role"]),
                )
                print(
                    f"[OK]   Akun '{acc['username']}' "
                    f"(role: {acc['role']}) berhasil dibuat."
                )
    except pymysql.MySQLError as exc:
        print(f"[ERROR] Gagal membuat akun awal di database: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if conn.open:
            conn.close()


if __name__ == "__main__":
    seed_initial_accounts()
