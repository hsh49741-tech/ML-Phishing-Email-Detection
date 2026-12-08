"""Private, owner-scoped archives of analysis findings."""

import json
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone

from flask import (
    Blueprint, current_app, flash, g, jsonify, make_response, redirect, render_template,
    request, session, url_for,
)

from localization import current_language, translate
from saved_report_snapshot import VERSION, snapshot


RETENTION_SECONDS = 90 * 24 * 60 * 60
ACTIVE_LIMIT = 50
FLAG = "ENABLE_SAVED_ANALYSIS_REPORTS"
REVEAL_ENDPOINT = "saved_reports.reveal"
KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{22}")
OWNED = """
    FROM saved_analysis_reports AS s
    JOIN analysis_history AS h ON h.id = s.analysis_id
    WHERE s.report_key = ? AND h.user_id = ? AND s.expires_at_utc > ?
"""
DNS_LABELS = {
    "DNS lookup successful": "diagnostic.dns_success",
    "No MX records found": "report.no_mx_answer",
    "Domain does not exist": "report.nxdomain",
    "DNS lookup timed out": "diagnostic.dns_timeout",
    "DNS servers unavailable": "diagnostic.dns_unavailable",
    "DNS lookup failed": "diagnostic.dns_failed",
    "Not checked": "result.unchecked",
}


def utc_now():
    return int(time.time())


def storage_ready(db):
    return db.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'saved_analysis_reports'"
    ).fetchone() is not None


def can_save(connect):
    if not current_app.config[FLAG]:
        return False
    try:
        with connect() as db:
            return storage_ready(db)
    except sqlite3.Error:
        return False


def save_snapshot(db, analysis_id, owner_id, report):
    """Savepoint isolation preserves the existing history insert on archive failure."""
    now = utc_now()
    try:
        evidence, restricted = snapshot(report)
    except (KeyError, TypeError, ValueError):
        return {"status": "unavailable"}

    db.execute("SAVEPOINT save_analysis_snapshot")
    try:
        # The caller has already written the summary in this transaction, so
        # SQLite serializes the quota check and insert with other submissions.
        active = db.execute(
            """SELECT COUNT(*) FROM saved_analysis_reports AS s
               JOIN analysis_history AS h ON h.id = s.analysis_id
               WHERE h.user_id = ? AND s.expires_at_utc > ?""",
            (owner_id, now),
        ).fetchone()[0]
        if active >= ACTIVE_LIMIT:
            return {"status": "limit"}

        key = secrets.token_urlsafe(16)
        inserted = db.execute(
            """INSERT INTO saved_analysis_reports
               (analysis_id, report_key, schema_version, saved_at_utc,
                expires_at_utc, evidence_json, restricted_json)
               SELECT id, ?, ?, ?, ?, ?, ? FROM analysis_history
               WHERE id = ? AND user_id = ?""",
            (key, VERSION, now, now + RETENTION_SECONDS, evidence, restricted, analysis_id, owner_id),
        )
        if inserted.rowcount != 1:
            return {"status": "unavailable"}
        return {"status": "saved", "url": url_for("saved_reports.view", report_key=key)}
    except sqlite3.Error:
        db.execute("ROLLBACK TO save_analysis_snapshot")
        return {"status": "unavailable"}
    finally:
        db.execute("RELEASE save_analysis_snapshot")


def _csrf():
    if "saved_report_csrf" not in session:
        session["saved_report_csrf"] = secrets.token_urlsafe(32)
    return session["saved_report_csrf"]


def _valid_csrf(supplied):
    expected = session.get("saved_report_csrf")
    return bool(expected and secrets.compare_digest(expected.encode("ascii"), supplied.encode("utf-8")))


def _utc_date(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")


def create_saved_reports_blueprint(connect, login_required):
    routes = Blueprint("saved_reports", __name__, url_prefix="/history/reports")

    def error(key, status):
        if request.endpoint == REVEAL_ENDPOINT:
            return jsonify(error=translate(key)), status
        return render_template("saved_report_error.html", error_key=key), status

    @routes.before_request
    def enabled():
        if not current_app.config[FLAG]:
            return error("saved.unavailable", 404)

    @routes.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Language"] = current_language()
        return response

    def owned_report(report_key, columns):
        if not KEY_PATTERN.fullmatch(report_key):
            return None
        with connect() as db:
            return db.execute("SELECT " + columns + OWNED, (report_key, session["user_id"], utc_now())).fetchone()

    @routes.get("/<report_key>")
    @login_required
    def view(report_key):
        try:
            row = owned_report(report_key, "s.schema_version, s.evidence_json, s.expires_at_utc, h.created_at")
            if row is None:
                return error("saved.unavailable", 404)
            if row["schema_version"] != VERSION:
                return error("saved.version", 409)
            evidence = json.loads(row["evidence_json"])
            report_lang = request.args.get("lang")
            if report_lang in ("en", "ar"):
                g.language = report_lang
            return make_response(render_template(
                "saved_report.html", report_key=report_key, csrf_token=_csrf(), evidence=evidence,
                dns_label=DNS_LABELS[evidence["domain"]["status"]], analyzed_at=row["created_at"],
                expires_at=_utc_date(row["expires_at_utc"]), expires_epoch=row["expires_at_utc"],
            ))
        except sqlite3.Error:
            return error("saved.storage_unavailable", 503)
        except (KeyError, TypeError, ValueError):
            return error("saved.version", 409)

    @routes.post("/<report_key>/reveal")
    @login_required
    def reveal(report_key):
        if not _valid_csrf(request.headers.get("X-CSRF-Token", "")):
            return error("saved.csrf", 403)
        try:
            row = owned_report(report_key, "s.schema_version, s.restricted_json")
            if row is None:
                return error("saved.unavailable", 404)
            if row["schema_version"] != VERSION:
                return error("saved.version", 409)
            restricted = json.loads(row["restricted_json"])
            return jsonify({key: restricted[key] for key in (
                "score", "classification", "prediction", "probability", "findings", "recommendations",
            )})
        except sqlite3.Error:
            return error("saved.storage_unavailable", 503)
        except (KeyError, TypeError, ValueError):
            return error("saved.version", 409)

    @routes.post("/<report_key>/delete")
    @login_required
    def delete(report_key):
        request.max_content_length = 4096
        if not _valid_csrf(request.form.get("csrf_token", "")):
            return error("saved.csrf", 403)
        if not KEY_PATTERN.fullmatch(report_key):
            return error("saved.unavailable", 404)
        if request.form.get("confirm") != "yes":
            return error("saved.delete_required", 400)
        try:
            with connect() as db:
                count = db.execute(
                    "DELETE FROM saved_analysis_reports WHERE analysis_id IN (SELECT s.analysis_id" + OWNED + ")",
                    (report_key, session["user_id"], utc_now()),
                ).rowcount
                if not count:
                    return error("saved.unavailable", 404)
        except sqlite3.Error:
            return error("saved.storage_unavailable", 503)
        flash("saved.deleted")
        return redirect(url_for("history"), code=303)

    return routes
