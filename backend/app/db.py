"""Helper koneksi PyMySQL, query terparameter, dan manajemen transaksi eksplisit."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Sequence

import pymysql
from flask import Flask, current_app, g
from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from app.config import Config

QueryParams = Sequence[Any] | Mapping[str, Any] | None


def _resolve_db_settings(config: Any = None) -> dict[str, Any]:
    if config is not None:
        getter = config.get if isinstance(config, Mapping) else lambda k, d=None: getattr(config, k, d)
        return {
            "host": getter("DB_HOST", "localhost"),
            "port": int(getter("DB_PORT", 3306)),
            "user": getter("DB_USER", "app_user"),
            "password": getter("DB_PASS", ""),
            "database": getter("DB_NAME", "emoney"),
        }

    try:
        cfg = current_app.config
        return {
            "host": cfg.get("DB_HOST", "localhost"),
            "port": int(cfg.get("DB_PORT", 3306)),
            "user": cfg.get("DB_USER", "app_user"),
            "password": cfg.get("DB_PASS", ""),
            "database": cfg.get("DB_NAME", "emoney"),
        }
    except RuntimeError:
        return {
            "host": Config.DB_HOST,
            "port": int(Config.DB_PORT),
            "user": Config.DB_USER,
            "password": Config.DB_PASS,
            "database": Config.DB_NAME,
        }


def create_connection(config: Any = None, connect_timeout: int = 5) -> Connection:
    """Membuka koneksi PyMySQL baru dengan DictCursor, autocommit=False, dan WIB."""
    settings = _resolve_db_settings(config)
    return pymysql.connect(
        host=settings["host"],
        port=settings["port"],
        user=settings["user"],
        password=settings["password"],
        database=settings["database"],
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=connect_timeout,
        init_command="SET time_zone = '+07:00'",
    )


def get_db() -> Connection:
    """Mengambil atau membuat koneksi database per-request pada Flask g."""
    conn = g.get("db_conn")
    if conn is None or not conn.open:
        conn = create_connection()
        g.db_conn = conn
    return conn


def close_db(exception: BaseException | None = None) -> None:
    """Menutup koneksi database per-request dan rollback jika terjadi exception."""
    conn = g.pop("db_conn", None)
    if conn is not None and conn.open:
        try:
            if exception is not None:
                conn.rollback()
        finally:
            conn.close()


def init_app(app: Flask) -> None:
    """Mendaftarkan teardown handler koneksi database pada aplikasi Flask."""
    app.teardown_appcontext(close_db)


def begin_transaction(conn: Connection) -> None:
    """Memulai transaksi database eksplisit."""
    conn.begin()


def commit_transaction(conn: Connection) -> None:
    """Menyimpan perubahan transaksi database secara permanen."""
    conn.commit()


def rollback_transaction(conn: Connection) -> None:
    """Membatalkan seluruh perubahan dalam transaksi aktif."""
    if conn.open:
        conn.rollback()


# Alias ringkas agar mudah dipanggil lintas modul
begin = begin_transaction
commit = commit_transaction
rollback = rollback_transaction


@contextmanager
def transaction(conn: Connection | None = None) -> Iterator[tuple[Connection, DictCursor]]:
    """Context manager transaksi eksplisit: BEGIN -> COMMIT, atau ROLLBACK saat error."""
    active_conn = conn if conn is not None else get_db()
    begin_transaction(active_conn)
    cursor = active_conn.cursor()
    try:
        yield active_conn, cursor
        commit_transaction(active_conn)
    except Exception:
        rollback_transaction(active_conn)
        raise
    finally:
        cursor.close()


def fetch_one(
    sql: str,
    params: QueryParams = None,
    conn: Connection | None = None,
) -> dict[str, Any] | None:
    """Menjalankan SELECT terparameter dan mengembalikan satu baris (atau None)."""
    active_conn = conn if conn is not None else get_db()
    with active_conn.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone()


def fetch_all(
    sql: str,
    params: QueryParams = None,
    conn: Connection | None = None,
) -> list[dict[str, Any]]:
    """Menjalankan SELECT terparameter dan mengembalikan seluruh baris hasil."""
    active_conn = conn if conn is not None else get_db()
    with active_conn.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def execute_query(
    sql: str,
    params: QueryParams = None,
    conn: Connection | None = None,
    commit_after: bool = False,
) -> dict[str, int]:
    """Menjalankan INSERT/UPDATE terparameter dan mengembalikan rowcount & lastrowid."""
    active_conn = conn if conn is not None else get_db()
    with active_conn.cursor() as cursor:
        rowcount = cursor.execute(sql, params)
        lastrowid = cursor.lastrowid
    if commit_after:
        commit_transaction(active_conn)
    return {"rowcount": rowcount, "lastrowid": lastrowid}


def check_db_connection(config: Any = None) -> bool:
    """Memeriksa konektivitas database menggunakan SELECT 1."""
    conn: Connection | None = None
    try:
        conn = create_connection(config=config, connect_timeout=2)
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 AS ok")
            row = cursor.fetchone()
            return bool(row and row.get("ok") == 1)
    except Exception:
        return False
    finally:
        if conn is not None and conn.open:
            conn.close()
