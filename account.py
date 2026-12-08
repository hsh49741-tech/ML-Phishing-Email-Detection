"""Account-owned profile and settings views."""

import hmac
import secrets
import sqlite3
import time
from datetime import datetime, timezone

from flask import (
    Blueprint, current_app, flash, g, jsonify, make_response, redirect, render_template,
    request, session, url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash
from access_control import AccessUnavailable, read_access, revoke_sessions
from saved_reports import FLAG as SAVED_REPORTS_FLAG, utc_now

from localization import language_cookie

LANGUAGES = ("en", "ar")
MOTIONS = ("system", "reduced", "full")
PASSWORD_WINDOW = 15 * 60
PASSWORD_ATTEMPTS = 5
SETTINGS_FORM_LIMIT = 64 * 1024
DELETION_FLAG = "ENABLE_ACCOUNT_DELETION"


def read_preferences(connect, user_id):
    """An unavailable optional schema must not block the existing workspace."""
    try:
        with connect() as db:
            row = db.execute(
                """
                SELECT s.language, COALESCE(s.motion, 'system') AS motion
                FROM users AS u LEFT JOIN account_settings AS s ON s.user_id = u.id
                WHERE u.id = ?
                """,
                (user_id,),
            ).fetchone()
    except sqlite3.Error:
        return None
    return dict(row) if row is not None else None


def csrf_token():
    if "settings_csrf" not in session:
        session["settings_csrf"] = secrets.token_urlsafe(32)
    return session["settings_csrf"]


def csrf_valid():
    expected = session.get("settings_csrf", "")
    supplied = request.form.get("csrf_token", "")
    return bool(expected) and hmac.compare_digest(
        expected.encode("ascii"), supplied.encode("utf-8")
    )


def charge_password_attempt(db, user_id, now):
    """Reserve an attempt before running any expensive password hash checks."""
    window = now // PASSWORD_WINDOW
    result = db.execute(
        """
        INSERT INTO account_settings (user_id, password_window, password_attempts)
        VALUES (?, ?, 1)
        ON CONFLICT(user_id) DO UPDATE SET password_window = excluded.password_window,
            password_attempts = CASE WHEN password_window = excluded.password_window
                THEN password_attempts + 1 ELSE 1 END
        WHERE password_window <> excluded.password_window OR password_attempts < ?
        """,
        (user_id, window, PASSWORD_ATTEMPTS),
    )
    return result.rowcount == 1


def create_account_blueprint(connect, login_required):
    account = Blueprint("account", __name__)
    account.add_app_template_global(csrf_token, "settings_csrf_token")

    @account.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @account.route("/account", methods=["GET", "POST"])
    @login_required
    def profile():
        user_id = session["user_id"]
        error = None
        status = 200
        if request.method == "POST":
            request.max_content_length = SETTINGS_FORM_LIMIT
            name = request.form.get("display_name", "").strip()
            if not csrf_valid():
                error, status = "settings.csrf", 403
            elif not 3 <= len(name) <= 40 or any(not char.isprintable() for char in name):
                error, status = "auth.invalid_username", 400
            else:
                try:
                    with connect() as db:
                        db.execute("UPDATE users SET username = ? WHERE id = ?", (name, user_id))
                except sqlite3.IntegrityError:
                    error, status = "completion.name_taken", 409
                else:
                    session["username"] = name
                    flash("completion.profile_saved")
                    return redirect(url_for("account.profile"), code=303)
        with connect() as db:
            user = db.execute(
                "SELECT username, email, created_at FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            history_count = db.execute(
                "SELECT COUNT(*) FROM analysis_history WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            last_login = db.execute(
                "SELECT created_at FROM login_logs WHERE user_id = ? AND status = 'Success' ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            saved_count = None
            if current_app.config[SAVED_REPORTS_FLAG] and db.execute(
                "SELECT 1 FROM sqlite_schema WHERE name = 'saved_analysis_reports' AND type = 'table'"
            ).fetchone():
                saved_count = db.execute(
                    """SELECT count(*) FROM saved_analysis_reports AS r
                       JOIN analysis_history AS h ON h.id = r.analysis_id
                       WHERE h.user_id = ? AND r.expires_at_utc > ?""",
                    (user_id, utc_now()),
                ).fetchone()[0]
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        try:
            joined = datetime.fromisoformat(user["created_at"]).date()
        except (TypeError, ValueError):
            joined = None
        return render_template(
            "account.html", user=user, joined=joined, history_count=history_count,
            last_login=last_login[0] if last_login else None, saved_count=saved_count, error=error,
        ), status

    def settings_response(status=200, message=None, retry=None):
        live_switch = request.accept_mimetypes.best == "application/json"
        if live_switch:
            response = jsonify({"saved": status < 400})
        else:
            response = make_response(render_template("settings.html", message=message))
        if retry is not None:
            response.headers["Retry-After"] = str(retry)
        response.status_code = status
        return response

    @account.errorhandler(RequestEntityTooLarge)
    def oversized(_error):
        return settings_response(413, "settings.request_too_large")

    @account.route("/settings", methods=["GET", "POST"])
    @login_required
    def settings():
        user_id = session["user_id"]
        with connect() as db:
            user = db.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        if request.method != "POST":
            return settings_response()

        request.max_content_length = SETTINGS_FORM_LIMIT
        if not csrf_valid():
            return settings_response(403, "settings.csrf")
        if g.account_preferences is None:
            return settings_response(503, "settings.unavailable")

        action = request.form.get("action")
        if action == "language":
            value = request.form.get("language")
            if value not in LANGUAGES:
                return settings_response(400, "settings.invalid")
            with connect() as db:
                db.execute(
                    """
                    INSERT INTO account_settings (user_id, language) VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET language = excluded.language
                    """,
                    (user_id, value),
                )
            if request.accept_mimetypes.best == "application/json":
                return settings_response()
            flash("settings.saved")
            return language_cookie(redirect(url_for("account.settings"), code=303), value)

        if action == "motion":
            value = request.form.get("motion")
            if value not in MOTIONS:
                return settings_response(400, "settings.invalid")
            with connect() as db:
                db.execute(
                    """
                    INSERT INTO account_settings (user_id, motion) VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET motion = excluded.motion
                    """,
                    (user_id, value),
                )
            flash("settings.saved")
            return redirect(url_for("account.settings"), code=303)

        if action != "password":
            return settings_response(400, "settings.invalid")

        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        if not current:
            return settings_response(400, "settings.current_required")
        if not 12 <= len(new) <= 1024:
            return settings_response(400, "settings.password_length")
        if new != request.form.get("confirm_password"):
            return settings_response(400, "auth.mismatched_password")

        now = int(time.time())
        with connect() as db:
            admitted = charge_password_attempt(db, user_id, now)
            old_hash = db.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if not admitted:
            return settings_response(429, "settings.password_limited", PASSWORD_WINDOW - now % PASSWORD_WINDOW)
        if old_hash is None or not check_password_hash(old_hash["password_hash"], current):
            return settings_response(403, "settings.wrong_password")
        if current == new:
            return settings_response(400, "settings.reused_password")

        new_hash = generate_password_hash(new)
        used_at = datetime.now(timezone.utc).isoformat()
        try:
            with connect() as db:
                changed = db.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                    (new_hash, user_id, old_hash["password_hash"]),
                )
                if changed.rowcount != 1:
                    return settings_response(409, "settings.password_changed_elsewhere")
                revoke_sessions(db, user_id)
                db.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL",
                    (used_at, user_id),
                )
                db.execute(
                    "UPDATE account_settings SET password_attempts = 0 WHERE user_id = ?",
                    (user_id,),
                )
        except sqlite3.Error:
            return settings_response(503, "auth.access_unavailable")
        session.clear()
        flash("settings.password_saved")
        return redirect(url_for("login"), code=303)

    @account.post("/settings/delete-account")
    @login_required
    def delete_account():
        if not current_app.config[DELETION_FLAG]:
            return settings_response(403, "completion.deletion_disabled")
        if g.current_access.role != "user":
            return settings_response(403, "completion.deletion_protected")
        request.max_content_length = SETTINGS_FORM_LIMIT
        if not csrf_valid():
            return settings_response(403, "settings.csrf")
        password = request.form.get("delete_password", "")
        if request.form.get("confirm_delete") != "DELETE" or not 1 <= len(password) <= 1024:
            return settings_response(400, "completion.deletion_confirmation")
        user_id = session["user_id"]
        try:
            with connect() as db:
                now = int(time.time())
                admitted = charge_password_attempt(db, user_id, now)
                old = db.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
            if not admitted:
                return settings_response(429, "settings.password_limited", PASSWORD_WINDOW - now % PASSWORD_WINDOW)
            if old is None or not check_password_hash(old[0], password):
                return settings_response(403, "settings.wrong_password")
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                access = read_access(db, user_id)
                if (access is None or access.role != "user" or access.disabled or
                        access.generation != session.get("access_generation", 0) or db.execute(
                            "SELECT 1 FROM admin_audit WHERE actor_id = ? OR target_id = ? LIMIT 1",
                            (user_id, user_id),
                        ).fetchone()):
                    return settings_response(409, "completion.deletion_protected")
                if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                    return settings_response(503, "auth.access_unavailable")
                changed = db.execute("DELETE FROM users WHERE id = ? AND password_hash = ?", (user_id, old[0]))
                if changed.rowcount != 1:
                    return settings_response(409, "settings.password_changed_elsewhere")
        except (sqlite3.Error, AccessUnavailable):
            return settings_response(503, "auth.access_unavailable")
        session.clear()
        return redirect(url_for("public_site.landing"), code=303)

    return account
