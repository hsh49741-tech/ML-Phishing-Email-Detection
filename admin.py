"""Private aggregate dashboard and account-status administration."""

import secrets
import sqlite3

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from access_control import AccessUnavailable, read_access
from account_lifecycle import (
    EVENT_TYPES, ActivityFilters, page_number, recent_events, registered_users, tracking_totals, utc_minute,
)

PAGE_SIZE = 15
FILTERS = ("all", "active", "disabled", "admins")
KNOWN_RISKS = {
    "Potential Phishing": "phishing",
    "Suspicious - Review Required": "suspicious",
    "Likely Legitimate": "legitimate",
}
USER_FILTER = """
    (? = 'all' OR (? = 'active' AND COALESCE(a.disabled, 0) = 0)
     OR (? = 'disabled' AND a.disabled = 1) OR (? = 'admins' AND a.role = 'admin'))
"""


def notice(key, status):
    return render_template("admin_notice.html", title_key=key), status


def csrf_token():
    if "admin_csrf" not in session:
        session["admin_csrf"] = secrets.token_urlsafe(32)
    return session["admin_csrf"]


def valid_csrf():
    expected = session.get("admin_csrf", "")
    supplied = request.form.get("csrf_token", "")
    return bool(expected) and secrets.compare_digest(expected.encode("ascii"), supplied.encode("utf-8"))


def selected_page():
    page = page_number(request.args.get("page", "1"))
    filter_name = request.args.get("status", "all")
    return page, filter_name if filter_name in FILTERS else "all"


def create_admin_blueprint(connect, login_required, model_is_loaded):
    admin = Blueprint("admin", __name__, url_prefix="/admin")

    @login_required
    def require_admin():
        if g.current_access.role != "admin":
            return notice("admin.forbidden", 403)

    def admin_request():
        return request.blueprint == "admin" or request.path == "/admin" or request.path.startswith("/admin/")

    @admin.before_app_request
    def protect_admin_namespace():
        if admin_request():
            return require_admin()

    @admin.after_app_request
    def protect_private_pages(response):
        if admin_request():
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @admin.errorhandler(sqlite3.Error)
    @admin.errorhandler(AccessUnavailable)
    def unavailable(_error):
        return notice("admin.unavailable", 503)

    @admin.errorhandler(RequestEntityTooLarge)
    def oversized(_error):
        return notice("settings.request_too_large", 413)

    @admin.get("")
    def dashboard():
        with connect() as db:
            db.execute("BEGIN")
            user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            rows = db.execute("SELECT risk_level, COUNT(*) FROM analysis_history GROUP BY risk_level")
            risks = dict.fromkeys((*KNOWN_RISKS.values(), "unknown"), 0)
            for risk, total in rows:
                risks[KNOWN_RISKS.get(risk, "unknown")] += total

            activity = db.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM analysis_history
                     WHERE datetime(created_at) >= datetime('now', '-24 hours')) AS analyses,
                    (SELECT COUNT(*) FROM login_logs
                     WHERE datetime(created_at) >= datetime('now', '-24 hours') AND status = 'Success') AS signed_in,
                    (SELECT COUNT(*) FROM login_logs
                     WHERE datetime(created_at) >= datetime('now', '-24 hours') AND status = 'Failed') AS failed
                """
            ).fetchone()
            events = db.execute(
                "SELECT action, created_at FROM admin_audit ORDER BY id DESC LIMIT 5"
            ).fetchall()
        return render_template(
            "admin_dashboard.html", user_count=user_count, history_count=sum(risks.values()),
            risks=risks, activity=activity, events=events, model_loaded=model_is_loaded(),
        )

    @admin.get("/users")
    def users():
        page, filter_name = selected_page()
        filter_params = (filter_name,) * 4
        with connect() as db:
            db.execute("BEGIN")
            total = db.execute(
                "SELECT COUNT(*) FROM users AS u LEFT JOIN account_access AS a ON a.user_id = u.id WHERE "
                + USER_FILTER, filter_params,
            ).fetchone()[0]
            pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            page = min(page, pages)
            users = db.execute(
                """
                SELECT u.id, u.username, u.email, date(u.created_at) AS joined,
                       COALESCE(a.role, 'user') AS role, COALESCE(a.disabled, 0) AS disabled,
                       (SELECT COUNT(*) FROM analysis_history AS h WHERE h.user_id = u.id) AS history_count
                FROM users AS u LEFT JOIN account_access AS a ON a.user_id = u.id
                WHERE """ + USER_FILTER + """
                ORDER BY u.username COLLATE NOCASE, u.id LIMIT ? OFFSET ?
                """, (*filter_params, PAGE_SIZE, (page - 1) * PAGE_SIZE),
            ).fetchall()
        return render_template(
            "admin_users.html", users=users, page=page, pages=pages, total=total,
            filter_name=filter_name, filters=FILTERS, csrf=csrf_token(),
        )

    @admin.route("/account-activity", methods=["GET", "POST"])
    def account_activity():
        form = {}
        if request.method == "POST":
            request.max_content_length = 16 * 1024
            if not valid_csrf():
                return notice("settings.csrf", 403)
            form = request.form
        invalid_filters = False
        try:
            filters = ActivityFilters.from_form(form, FILTERS)
        except ValueError:
            filters = ActivityFilters.from_form({}, FILTERS)
            invalid_filters = True
        with connect() as db:
            db.execute("BEGIN")
            existing = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            administrators = db.execute("SELECT COUNT(*) FROM account_access WHERE role = 'admin'").fetchone()[0]
            totals = tracking_totals(db)
            directory = registered_users(db, filters, USER_FILTER, PAGE_SIZE)
            events = recent_events(db, filters, PAGE_SIZE) if totals is not None else None
        return render_template(
            "admin_account_activity.html", existing=existing, administrators=administrators, totals=totals,
            directory=directory, events=events, filters=filters, statuses=FILTERS, event_types=EVENT_TYPES,
            csrf=csrf_token(), utc_minute=utc_minute, invalid_filters=invalid_filters,
        ), 400 if invalid_filters else 200

    @admin.post("/users/<int:user_id>/status")
    def set_user_status(user_id):
        request.max_content_length = 16 * 1024
        if not valid_csrf():
            return notice("settings.csrf", 403)
        action = request.form.get("action")
        if action not in ("disable", "enable") or request.form.get("confirm") != "yes":
            return notice("admin.confirm_required", 400)
        if not 1 <= user_id < 2**63:
            return notice("admin.user_missing", 404)
        page, filter_name = selected_page()
        return_url = url_for("admin.users", page=page, status=filter_name)

        actor_id = session["user_id"]
        disabled = int(action == "disable")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            actor = read_access(db, actor_id)
            if (actor is None or actor.role != "admin" or actor.disabled or
                    actor.generation != session.get("access_generation", 0)):
                return notice("admin.forbidden", 403)
            target = read_access(db, user_id)
            if target is None:
                return notice("admin.user_missing", 404)
            if user_id == actor_id or target.role != "user":
                return notice("admin.user_protected", 409)
            if target.disabled == bool(disabled):
                flash("admin.no_change")
                return redirect(return_url, code=303)

            db.execute(
                """
                INSERT INTO account_access (user_id, disabled, session_generation) VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET disabled = excluded.disabled,
                    session_generation = account_access.session_generation + excluded.disabled
                """, (user_id, disabled, disabled),
            )
            db.execute(
                "INSERT INTO admin_audit (actor_id, target_id, action) VALUES (?, ?, ?)",
                (actor_id, user_id, action),
            )
        flash("admin.user_disabled" if disabled else "admin.user_enabled")
        return redirect(return_url, code=303)

    return admin
