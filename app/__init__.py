"""ODYSSEY – App-Factory und Grundverkabelung.

Zuständig für: Konfiguration, Datenbankinitialisierung (Schema + Seed),
Blueprint-Registrierung, CSRF, Fehlerbehandlung und CLI.
"""
from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

from . import csvio, db
from .config import Config, load_config

__version__ = "0.2.0"

BASE_DIR = Path(__file__).resolve().parent.parent
SEED_PATH = BASE_DIR / "quests.csv"

_HTTP_MESSAGES = {
    400: "Ungültige Anfrage.",
    403: "Aktion nicht erlaubt – Sicherheitsprüfung fehlgeschlagen.",
    404: "Seite nicht gefunden.",
    405: "Methode nicht erlaubt.",
    409: "Konflikt – der Zustandswechsel ist gerade nicht möglich.",
    413: "Anfrage zu groß.",
    500: "Interner Fehler – bitte erneut versuchen.",
}


def _wants_json() -> bool:
    """Fehlerseiten als JSON oder HTML rendern – siehe views._wants_json
    (Wildcard-Accept browserüblicher Formulare zählt nicht als JSON)."""
    try:
        if request.headers.get("X-Requested-With") == "fetch":
            return True
        if request.is_json:
            return True
        accept = request.accept_mimetypes
        return (
            accept["application/json"] > accept["text/html"]
            and accept["application/json"] > 0
        )
    except Exception:
        return False


def _init_storage(cfg: Config) -> None:
    """Schema idempotent anlegen; Seed nur bei Erstinitialisierung.

    Einmalige Filter-Migration (V0.1 -> V0.1.1) läuft hier außerhalb
    laufender Request-Transaktionen (der lazy Fallback in store.get_settings
    bleibt als Sicherheitsnetz für CLI-Pfade).
    """
    from . import store
    from .timeutil import utc_now

    conn = db.connect(cfg.db_path)
    try:
        db.init_schema(conn)
        try:
            csvio.seed_if_needed(conn, SEED_PATH, utc_now())
        except csvio.ImportError_ as exc:
            # Ohne gültigen Seed ist die App nicht nutzbar – laut abbrechen.
            raise RuntimeError(f"Initialisierung fehlgeschlagen: {exc}") from exc
        store.migrate_settings(conn)
        db.last_init_marker(conn)
    finally:
        conn.close()


def create_app(config: Config | None = None) -> Flask:
    cfg = config or load_config()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = cfg.secret_key
    app.config["ODYSSEY_CONFIG"] = cfg
    app.config["PORT"] = cfg.port
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = csvio.MAX_FILE_BYTES + 64 * 1024
    app.json.sort_keys = False

    @app.before_request
    def _validate_host() -> object | None:
        host = request.host.lower().strip()
        if host.startswith("["):
            host = host[1:host.find("]")]
        else:
            host = host.split(":", 1)[0].rstrip(".")
        if host not in cfg.allowed_hosts:
            return jsonify({
                "error": {
                    "code": 403,
                    "message": "Host nicht erlaubt.",
                }
            }), 403
        return None

    @app.after_request
    def _set_security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    if cfg.secret_key_generated:
        app.logger.warning(
            "SECRET_KEY nicht gesetzt – es wurde ein neuer Schlüssel erzeugt und "
            "im Datenverzeichnis persistiert (%s).",
            cfg.db_path.parent / ".secret_key",
        )

    _init_storage(cfg)

    from .views import bp as views_bp, csrf_token, filters_label

    app.register_blueprint(views_bp)
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["filters_label"] = filters_label

    import uuid as _uuid

    from .weather import LICENSE_LABEL

    app.jinja_env.globals["uuid_hex"] = lambda: _uuid.uuid4().hex
    app.jinja_env.globals["license_label"] = LICENSE_LABEL
    app.jinja_env.globals["app_version"] = __version__

    from .cli import register_cli

    register_cli(app)

    @app.teardown_appcontext
    def _close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    _register_error_handlers(app)
    return app


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        code = exc.code or 500
        message = _HTTP_MESSAGES.get(code) or (exc.description or "Unbekannter Fehler.")
        if _wants_json():
            return jsonify({"error": {"code": code, "message": message}}), code
        from flask import render_template

        return render_template("error.html", code=code, message=message), code

    @app.errorhandler(Exception)
    def handle_unexpected_exception(exc: Exception):
        app.logger.exception("Unbehandelter Fehler: %s", exc)
        message = _HTTP_MESSAGES[500]
        if _wants_json():
            return jsonify({"error": {"code": 500, "message": message}}), 500
        from flask import render_template

        return render_template("error.html", code=500, message=message), 500
