from __future__ import annotations

import hmac
import secrets
from functools import wraps

from flask import abort, current_app, flash, jsonify, redirect, request, session, url_for

from database import get_connection


def generate_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_request() -> bool:
    expected = session.get("_csrf_token")
    if not expected:
        return False
    provided = (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or (request.get_json(silent=True) or {}).get("csrf_token")
        if isinstance(request.get_json(silent=True), dict)
        else (request.headers.get("X-CSRF-Token") or request.form.get("csrf_token"))
    )
    if not provided or not isinstance(provided, str):
        return False
    return hmac.compare_digest(expected, provided)


def init_security(app) -> None:
    app.jinja_env.globals["csrf_token"] = generate_csrf_token

    @app.before_request
    def _enforce_csrf_protection():
        if request.method in ("GET", "HEAD", "OPTIONS", "TRACE"):
            return None

        # Enable CSRF enforcement in production/dev and whenever explicitly enabled in tests
        if current_app.config.get("TESTING") and not current_app.config.get("CSRF_ENABLED", False):
            return None

        if not validate_csrf_request():
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Invalid or missing CSRF token."}), 403
            abort(403)
        return None


def resolve_current_user() -> dict | None:
    user_id = session.get("user_id")
    if user_id is None:
        return None

    in_testing = bool(current_app.config.get("TESTING")) and not bool(
        current_app.config.get("ENFORCE_DB_RBAC", False)
    )

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, role, student_id, office_id
                    FROM app_users
                    WHERE id = %s
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
    except Exception:
        row = None

    if row:
        if in_testing and session.get("role"):
            return {
                "id": row[0],
                "username": session.get("username", row[1]),
                "role": session.get("role"),
                "student_id": session.get("student_id", row[3]),
                "office_id": session.get("office_id", row[4]),
            }
        # Authoritative DB role sync prevents privilege escalation via stale/tampered sessions
        session["role"] = row[2]
        session["student_id"] = row[3]
        session["office_id"] = row[4]
        return {
            "id": row[0],
            "username": row[1],
            "role": row[2],
            "student_id": row[3],
            "office_id": row[4],
        }

    if in_testing and session.get("role"):
        return {
            "id": user_id,
            "username": session.get("username"),
            "role": session.get("role"),
            "student_id": session.get("student_id"),
            "office_id": session.get("office_id"),
        }

    session.clear()
    return None


def require_roles(*allowed_roles: str):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            is_api = request.path.startswith("/api/")
            user = resolve_current_user()
            if not user:
                if is_api:
                    return jsonify({"success": False, "error": "Authentication required."}), 401
                return redirect(url_for("login"))

            if allowed_roles and user.get("role") not in allowed_roles:
                if is_api:
                    return jsonify({"success": False, "error": "Access denied."}), 403
                flash("Access denied.", "error")
                return redirect(url_for("dashboard"))

            return view_func(*args, **kwargs)

        return wrapped

    return decorator
