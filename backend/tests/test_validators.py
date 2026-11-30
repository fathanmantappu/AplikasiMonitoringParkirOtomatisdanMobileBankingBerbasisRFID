"""Unit test validator input Backend A."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.responses import AppError, ErrorCode  # noqa: E402
from app.validators import (  # noqa: E402
    validate_card_status,
    validate_owner_name,
    validate_pagination,
    validate_topup_amount,
    validate_uid,
)


@pytest.mark.parametrize("uid", ["A1B2C3D4", "E5F60718", "0123456789ABCDEF0123"])
def test_validate_uid_valid(uid: str) -> None:
    assert validate_uid(uid) == uid


@pytest.mark.parametrize(
    "uid",
    [
        "",
        "a1b2c3d4",          # huruf kecil ditolak
        "A1B2C3D",           # kurang dari 8 karakter
        "A1B2C3D4" * 3,      # lebih dari 20 karakter
        "A1B2C3G4",          # bukan heksadesimal
        " A1B2C3D4",         # spasi di awal
        12345678,            # bukan string
        None,
    ],
)
def test_validate_uid_invalid(uid) -> None:
    with pytest.raises(AppError) as exc:
        validate_uid(uid)
    assert exc.value.status_code == 400
    assert exc.value.code == ErrorCode.VALIDATION_ERROR


def test_validate_owner_name() -> None:
    assert validate_owner_name("  Budi Santoso  ") == "Budi Santoso"

    with pytest.raises(AppError) as exc_empty:
        validate_owner_name("   ")
    assert exc_empty.value.status_code == 400

    with pytest.raises(AppError) as exc_long:
        validate_owner_name("A" * 101)
    assert exc_long.value.status_code == 400


@pytest.mark.parametrize("amount", [1, 2000, 20000, 500000])
def test_validate_topup_amount_valid(amount: int) -> None:
    assert validate_topup_amount(amount, max_topup=500000) == amount


@pytest.mark.parametrize(
    "amount",
    [
        0,
        -1,
        -50000,
        500001,
        10000.5,             # float ditolak
        "20000",             # string ditolak
        True,                # bool ditolak
        False,               # bool ditolak
        None,
    ],
)
def test_validate_topup_amount_invalid(amount) -> None:
    with pytest.raises(AppError) as exc:
        validate_topup_amount(amount, max_topup=500000)
    assert exc.value.status_code == 400
    assert exc.value.code == ErrorCode.INVALID_AMOUNT


def test_validate_card_status() -> None:
    assert validate_card_status("active") == "active"
    assert validate_card_status("blocked") == "blocked"
    with pytest.raises(AppError) as exc:
        validate_card_status("deleted")
    assert exc.value.status_code == 400


def test_validate_pagination() -> None:
    assert validate_pagination(None, None) == (50, 0)
    assert validate_pagination("25", "10") == (25, 10)
    with pytest.raises(AppError):
        validate_pagination("0", "0")
    with pytest.raises(AppError):
        validate_pagination("201", "0")
    with pytest.raises(AppError):
        validate_pagination("10", "-1")
