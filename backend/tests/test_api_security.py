"""Pengujian keamanan API Backend A (401, 403, 400, rate limit 429, SQL injection)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import bcrypt
import jwt
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.responses import ErrorCode, success_response  # noqa: E402
from app.security import api_key_required, create_access_token  # noqa: E402
from app.services import auth_service, log_service, topup_service  # noqa: E402
from app.services.log_service import SecurityEvent  # noqa: E402


class TestConfig(Config):
    TESTING = True
    JWT_SECRET = "unit-test-secret-key-minimum-32-chars-2026"
    JWT_EXPIRE_MINUTES = 60
    DEVICE_API_KEY = "unit-test-device-api-key"
    MAX_TOPUP = 500000


@pytest.fixture()
def app(monkeypatch):
    recorded_logs: list[dict[str, Any]] = []

    def fake_catat_log(event: str, detail: str = "", ip_address: str | None = None, conn=None) -> bool:
        recorded_logs.append(
            {
                "event": event,
                "detail": detail,
                "ip_address": ip_address,
            }
        )
        return True

    monkeypatch.setattr(log_service, "catat_log", fake_catat_log)
    auth_service.reset_rate_limiter()

    flask_app = create_app(TestConfig)

    @flask_app.get("/api/test-device-guard")
    @api_key_required
    def _test_device_guard():
        return success_response({"guard": "ok"})

    flask_app.extensions["recorded_logs"] = recorded_logs
    return flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def _make_token(app, admin_id: int, username: str, role: str) -> str:
    with app.app_context():
        token, _ = create_access_token(admin_id=admin_id, username=username, role=role)
        return token


def test_topup_without_token_returns_401_and_logs(app, client) -> None:
    resp = client.post("/api/topup", json={"uid": "A1B2C3D4", "amount": 20000})
    body = resp.get_json()

    assert resp.status_code == 401
    assert body["ok"] is False
    assert body["error"]["code"] == ErrorCode.UNAUTHENTICATED
    logs = app.extensions["recorded_logs"]
    assert any(entry["event"] == SecurityEvent.INVALID_TOKEN for entry in logs)


def test_topup_with_expired_or_malformed_token_returns_401(app, client) -> None:
    expired_payload = {
        "sub": "1",
        "username": "admin",
        "role": "admin",
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(expired_payload, TestConfig.JWT_SECRET, algorithm="HS256")

    for bad_token in (expired_token, "bukan.token.jwt"):
        resp = client.post(
            "/api/topup",
            headers={"Authorization": f"Bearer {bad_token}"},
            json={"uid": "A1B2C3D4", "amount": 20000},
        )
        assert resp.status_code == 401
        assert resp.get_json()["error"]["code"] == ErrorCode.UNAUTHENTICATED


def test_topup_by_operator_returns_403_and_logs(app, client) -> None:
    operator_token = _make_token(app, admin_id=2, username="operator", role="operator")
    resp = client.post(
        "/api/topup",
        headers={"Authorization": f"Bearer {operator_token}"},
        json={"uid": "A1B2C3D4", "amount": 20000},
    )
    body = resp.get_json()

    assert resp.status_code == 403
    assert body["ok"] is False
    assert body["error"]["code"] == ErrorCode.FORBIDDEN
    logs = app.extensions["recorded_logs"]
    assert any(entry["event"] == SecurityEvent.UNAUTHORIZED_TOPUP for entry in logs)


def test_security_logs_by_operator_returns_403(app, client) -> None:
    operator_token = _make_token(app, admin_id=2, username="operator", role="operator")
    resp = client.get(
        "/api/security-logs",
        headers={"Authorization": f"Bearer {operator_token}"},
    )
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == ErrorCode.FORBIDDEN


@pytest.mark.parametrize(
    "bad_amount",
    [-5000, 0, 1000.5, "20000", True, 500001],
)
def test_topup_invalid_amount_returns_400(app, client, bad_amount) -> None:
    admin_token = _make_token(app, admin_id=1, username="admin", role="admin")
    resp = client.post(
        "/api/topup",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"uid": "A1B2C3D4", "amount": bad_amount},
    )
    body = resp.get_json()

    assert resp.status_code == 400
    assert body["ok"] is False
    assert body["error"]["code"] == ErrorCode.INVALID_AMOUNT


def test_topup_valid_admin_succeeds(app, client, monkeypatch) -> None:
    monkeypatch.setattr(
        topup_service,
        "topup_balance",
        lambda uid, amount, admin_id: {
            "transaction_id": 10,
            "uid": uid,
            "amount": amount,
            "balance_before": 5000,
            "balance_after": 5000 + amount,
        },
    )
    admin_token = _make_token(app, admin_id=1, username="admin", role="admin")
    resp = client.post(
        "/api/topup",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"uid": "A1B2C3D4", "amount": 20000},
    )
    body = resp.get_json()

    assert resp.status_code == 200
    assert body["ok"] is True
    assert body["data"]["balance_after"] == 25000


def test_login_sql_injection_is_rejected_with_parameterized_query(app, client, monkeypatch) -> None:
    captured_queries: list[tuple[str, Any]] = []
    real_hash = bcrypt.hashpw(b"AdminParkir#2026", bcrypt.gensalt(rounds=4)).decode("utf-8")

    def fake_fetch_one(sql: str, params=None, conn=None):
        captured_queries.append((sql, params))
        # Simulasikan database nyata dengan parameterized query: hanya cocok jika username == "admin"
        if params and params[0] == "admin":
            return {"id": 1, "username": "admin", "password_hash": real_hash, "role": "admin"}
        return None

    monkeypatch.setattr("app.db.fetch_one", fake_fetch_one)

    sqli_payload = "' OR 1=1 --"
    resp = client.post(
        "/api/admin/login",
        json={"username": sqli_payload, "password": "apa_saja_password_rahasia"},
    )
    body = resp.get_json()

    assert resp.status_code == 401
    assert body["ok"] is False
    assert body["error"]["code"] == ErrorCode.INVALID_CREDENTIALS
    assert body["error"]["message"] == "Username atau password salah"

    # Pastikan query menggunakan placeholder %s dan payload dikirim sebagai parameter terpisah
    assert len(captured_queries) == 1
    sql, params = captured_queries[0]
    assert "%s" in sql
    assert sqli_payload not in sql
    assert params == (sqli_payload,)

    # Pastikan password tidak pernah masuk ke security_logs
    logs = app.extensions["recorded_logs"]
    assert any(entry["event"] == SecurityEvent.LOGIN_FAILED for entry in logs)
    assert all("apa_saja_password_rahasia" not in entry["detail"] for entry in logs)


def test_login_rate_limit_blocks_after_5_failures(app, client, monkeypatch) -> None:
    monkeypatch.setattr("app.db.fetch_one", lambda sql, params=None, conn=None: None)

    for _ in range(5):
        resp = client.post(
            "/api/admin/login",
            json={"username": "admin", "password": "salah"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/admin/login",
        json={"username": "admin", "password": "salah"},
    )
    body = blocked.get_json()
    assert blocked.status_code == 429
    assert body["error"]["code"] == ErrorCode.TOO_MANY_ATTEMPTS


def test_api_key_required_rejects_missing_or_invalid_key(app, client) -> None:
    resp_missing = client.get("/api/test-device-guard")
    assert resp_missing.status_code == 401
    assert resp_missing.get_json()["error"]["code"] == ErrorCode.INVALID_API_KEY

    resp_wrong = client.get(
        "/api/test-device-guard",
        headers={"X-API-Key": "kunci-palsu"},
    )
    assert resp_wrong.status_code == 401
    assert resp_wrong.get_json()["error"]["code"] == ErrorCode.INVALID_API_KEY

    resp_ok = client.get(
        "/api/test-device-guard",
        headers={"X-API-Key": TestConfig.DEVICE_API_KEY},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.get_json()["data"]["guard"] == "ok"
