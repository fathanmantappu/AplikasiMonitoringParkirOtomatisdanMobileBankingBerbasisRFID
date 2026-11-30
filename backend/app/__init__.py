"""Inisialisasi aplikasi Flask, CORS, blueprint routes, health check, dan error handler terpusat."""

from __future__ import annotations

import importlib
import logging
from typing import Type

from flask import Flask, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from app import db
from app.config import Config, now_wib
from app.responses import (
    AppError,
    ErrorCode,
    error_response,
    gate_response,
    internal_error,
    success_response,
)

BLUEPRINT_SPECS: tuple[tuple[str, str], ...] = (
    ("app.routes.auth_routes", "auth_bp"),
    ("app.routes.card_routes", "card_bp"),
    ("app.routes.topup_routes", "topup_bp"),
    ("app.routes.gate_routes", "gate_bp"),
    ("app.routes.report_routes", "report_bp"),
)

_HTTP_STATUS_CODE_MAP: dict[int, str] = {
    400: ErrorCode.VALIDATION_ERROR,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.TOO_MANY_ATTEMPTS,
}


def _configure_logging(app: Flask) -> None:
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "[%(asctime)s] %(levelname)s in %(module)s: %(message)s"
        )
        handler.setFormatter(formatter)
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.DEBUG if app.config.get("FLASK_DEBUG") else logging.INFO)


def _register_blueprints(app: Flask) -> None:
    """Mendaftarkan blueprint routes yang sudah tersedia secara modular."""
    for module_path, attr_name in BLUEPRINT_SPECS:
        try:
            module = importlib.import_module(module_path)
        except ModuleNotFoundError as exc:
            # Lewati hanya bila modul route tahap berikutnya belum dibuat.
            if exc.name in (module_path, "app.routes"):
                app.logger.debug("Blueprint module %s belum tersedia, dilewati.", module_path)
                continue
            raise
        blueprint = getattr(module, attr_name, None)
        if blueprint is not None:
            app.register_blueprint(blueprint)


def _register_error_handlers(app: Flask) -> None:
    """Menangani error secara terpusat agar stack trace tidak bocor ke klien."""

    @app.errorhandler(AppError)
    def handle_app_error(err: AppError):
        return error_response(code=err.code, message=err.message, status_code=err.status_code)

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        status_code = err.code or 500
        code = _HTTP_STATUS_CODE_MAP.get(status_code, ErrorCode.INTERNAL_ERROR)
        default_messages = {
            400: "Permintaan tidak valid",
            401: "Autentikasi diperlukan",
            403: "Akses ditolak",
            404: "Endpoint atau resource tidak ditemukan",
            405: "Metode HTTP tidak diizinkan",
            409: "Terjadi konflik data",
            429: "Terlalu banyak permintaan",
        }
        message = default_messages.get(status_code, "Permintaan tidak dapat diproses")
        return error_response(code=code, message=message, status_code=status_code)

    @app.errorhandler(Exception)
    def handle_unexpected_exception(err: Exception):
        app.logger.exception("Unhandled exception on %s %s", request.method, request.path)
        if request.path.startswith("/api/gate/"):
            return gate_response(
                status="deny",
                reason="ERROR_SISTEM",
                balance=None,
                fee=0,
                http_status=200,
            )
        return internal_error()


def create_app(config_class: Type[Config] = Config) -> Flask:
    """Application factory utama untuk backend e-Money gerbang parkir."""
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.json.sort_keys = False

    _configure_logging(app)

    CORS(
        app,
        resources={r"/api/*": {"origins": app.config.get("CORS_ORIGINS", "*")}},
        allow_headers=["Content-Type", "Authorization", "X-API-Key"],
        methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    )

    db.init_app(app)

    @app.get("/api/health")
    def health_check():
        db_connected = db.check_db_connection(app.config)
        return success_response(
            {
                "status": "ok",
                "database": "connected" if db_connected else "disconnected",
                "timezone": app.config.get("TZ", "Asia/Jakarta"),
                "timestamp": now_wib(app.config.get("TZ")).isoformat(),
            }
        )

    _register_blueprints(app)
    _register_error_handlers(app)

    return app
