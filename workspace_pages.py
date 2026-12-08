"""Workspace-only report index and assistant presentation."""

import sqlite3

from flask import Blueprint, jsonify, render_template, request, session

from localization import current_language
from saved_reports import can_save, utc_now


def create_completion_blueprint(connect, login_required, provider_online):
    routes = Blueprint("workspace_pages", __name__)

    @routes.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @routes.get("/reports")
    @login_required
    def reports():
        language = request.args.get("lang")
        language = language if language in ("en", "ar") else current_language()
        available = can_save(connect)
        saved = []
        error = False
        if available:
            try:
                with connect() as db:
                    saved = db.execute(
                        """SELECT r.report_key, h.created_at, r.expires_at_utc
                           FROM saved_analysis_reports r
                           JOIN analysis_history h ON h.id = r.analysis_id
                           WHERE h.user_id = ? AND r.expires_at_utc > ?
                           ORDER BY r.saved_at_utc DESC, h.id DESC LIMIT 50""",
                        (session["user_id"], utc_now()),
                    ).fetchall()
            except sqlite3.Error:
                error = True
        return render_template("reports.html", report_lang=language, saved=saved, available=available, error=error)

    @routes.get("/assistant")
    @login_required
    def assistant():
        return render_template("assistant.html")

    @routes.get("/assistant/status")
    @login_required
    def assistant_status():
        return jsonify(ready=provider_online())

    return routes
