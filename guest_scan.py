"""Guest Quick Scan access and quotas. Guest reports are never persisted."""

import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from hashlib import sha256

from flask import Blueprint, current_app, make_response, redirect, render_template, request, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge

import database
from email_checker import is_valid_email_format

COOKIE_NAME = "phishguard_guest"
TOKEN_TTL = 30 * 24 * 60 * 60
FREE_ANALYSES = 3
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")
FORM_BYTE_LIMIT = 640 * 1024
ISSUE_LIMIT = ("GUEST_ISSUE_LIMIT", 3, 3600)
ATTEMPT_LIMIT = ("GUEST_ATTEMPT_LIMIT", 10, 60)
WORK_LIMIT = ("GUEST_WORK_LIMIT", 12, 60)
RESERVATION_TTL = 5 * 60


def keyed_digest(purpose, text):
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode("utf-8")
    return hmac.digest(key, f"{purpose}:{text}".encode("utf-8"), "sha256").hex()


def token_hash(token):
    return sha256(token.encode("ascii")).hexdigest()


def form_csrf(token, used):
    # Keep previously opened, unused forms valid and bind later forms to their count.
    value = f"{token}:{used}" if used else token
    return keyed_digest("guest-csrf", value)


def form_version(token, supplied):
    if re.fullmatch(r"[a-f0-9]{64}", supplied):
        for used in range(FREE_ANALYSES):
            if secrets.compare_digest(form_csrf(token, used), supplied):
                return used
    return None


def charge_rate_limit(connection, key, policy, now):
    """Charge one fixed-window request inside the caller's write transaction."""
    setting, limit, window = policy
    deadline = (now // window + 1) * window
    bucket = f"{setting}:{key}:{deadline}"
    current = connection.execute(
        "SELECT hits FROM guest_scan_rate_limits WHERE bucket = ?", (bucket,)
    ).fetchone()
    if (current["hits"] if current else 0) >= current_app.config.get(setting, limit):
        return deadline - now

    connection.execute(
        """
        INSERT INTO guest_scan_rate_limits (bucket, expires_at, hits)
        VALUES (?, ?, 1)
        ON CONFLICT (bucket) DO UPDATE SET hits = hits + 1
        """,
        (bucket, deadline),
    )
    return None


def issue_pass(client_key, now):
    with closing(database.get_db_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        retry = charge_rate_limit(connection, client_key, ISSUE_LIMIT, now)
        if retry is not None:
            return None, retry

        connection.execute("DELETE FROM guest_scan_claims WHERE expires_at <= ?", (now,))
        connection.execute("DELETE FROM guest_scan_rate_limits WHERE expires_at <= ?", (now,))
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO guest_scan_claims (token_hash, expires_at) VALUES (?, ?)",
            (token_hash(token), now + TOKEN_TTL),
        )
        return token, None


def pass_state(connection, digest, now):
    row = connection.execute(
        "SELECT successful_scans FROM guest_scan_claims WHERE token_hash = ? AND expires_at > ?",
        (digest, now),
    ).fetchone()
    if row is None:
        return "invalid", None
    used = row["successful_scans"]
    if used >= FREE_ANALYSES:
        return "spent", used
    active = connection.execute(
        "SELECT 1 FROM guest_scan_rate_limits WHERE bucket GLOB ? AND expires_at > ? LIMIT 1",
        (reservation_prefix(digest) + "*", now),
    ).fetchone()
    return ("in_progress" if active is not None else "ready"), used


def reservation_prefix(digest):
    return f"guest-scan-in-progress:{digest}:"


def reserve_pass(digest, client_key, valid, now, version):
    with closing(database.get_db_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        state, used = pass_state(connection, digest, now)
        if state != "ready":
            return state, used, None, None
        if version != used:
            return "stale", used, None, None

        retry = charge_rate_limit(connection, client_key, ATTEMPT_LIMIT, now)
        if retry is not None:
            return "attempt_limit", used, retry, None
        if not valid:
            return "validation", used, None, None

        retry = charge_rate_limit(connection, "global", WORK_LIMIT, now)
        if retry is not None:
            return "work_limit", used, retry, None

        # Keep the claim available until the result is rendered. A separate, expiring
        # row serializes use of this pass without holding SQLite's write lock during analysis.
        prefix = reservation_prefix(digest)
        connection.execute(
            "DELETE FROM guest_scan_rate_limits WHERE bucket GLOB ? AND expires_at <= ?",
            (prefix + "*", now),
        )
        reservation = prefix + secrets.token_urlsafe(18)
        connection.execute(
            "INSERT INTO guest_scan_rate_limits (bucket, expires_at, hits) VALUES (?, ?, 1)",
            (reservation, now + RESERVATION_TTL),
        )
        return "reserved", used, None, reservation


def finish_pass(digest, reservation, used, *, success):
    with closing(database.get_db_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        consumed = False
        if success:
            now = int(time.time())
            update = connection.execute(
                """
                UPDATE guest_scan_claims
                SET successful_scans = successful_scans + 1, claimed_at = COALESCE(claimed_at, ?)
                WHERE token_hash = ? AND successful_scans = ? AND successful_scans < ? AND expires_at > ?
                    AND EXISTS (
                        SELECT 1 FROM guest_scan_rate_limits WHERE bucket = ? AND expires_at > ?
                    )
                """,
                (now, digest, used, FREE_ANALYSES, now, reservation, now),
            )
            consumed = update.rowcount == 1
        connection.execute("DELETE FROM guest_scan_rate_limits WHERE bucket = ?", (reservation,))
        return consumed


def compact_result(report):
    score = report["trust_score"]
    advice = ["guest.advice_contact"]
    if report["urls"]:
        advice.append("guest.advice_url")
    if report["content"]["has_suspicious_content"] or score["classification"] != "Likely Legitimate":
        advice.append("guest.advice_secrets")
    if len(advice) == 1:
        advice.append("guest.advice_attachment")
    return {
        "classification": score["classification"],
        "score": score["trust_score"],
        "reasons": score["reasons"][:3],
        "advice": advice,
    }


def create_guest_scan_blueprint(analyze_email):
    guest = Blueprint("guest_scan", __name__)

    @guest.after_request
    def protect_response(response):
        response.headers["Cache-Control"] = "no-store"
        # Retain the same-origin POST Origin header for the CSRF check.
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def page(state, status=200, *, csrf=None, message=None, result=None, retry=None, used=None):
        response = make_response(render_template(
            "quick_scan.html", state=state, csrf=csrf, message=message, result=result,
            total=FREE_ANALYSES, remaining=None if used is None else FREE_ANALYSES - used,
        ), status)
        if retry is not None:
            response.headers["Retry-After"] = str(retry)
        return response

    @guest.errorhandler(RequestEntityTooLarge)
    def oversized_form(_error):
        return page("oversized", 413, message="guest.oversized")

    @guest.route("/quick-scan", methods=["GET", "POST"])
    def quick_scan():
        if "user_id" in session:
            return redirect(url_for("home"), code=303)
        if request.method == "HEAD":
            return "", 200

        token = request.cookies.get(COOKIE_NAME)
        if token is not None and not TOKEN_FORMAT.fullmatch(token):
            return page("invalid", 403)
        now = int(time.time())
        # Use the direct peer. Forwarded IP headers are not trusted here.
        client_key = keyed_digest("guest-rate", request.remote_addr or "unknown")
        try:
            if request.method == "GET":
                if token is None:
                    token, retry = issue_pass(client_key, now)
                    if token is None:
                        return page("issue_limit", 429, retry=retry)
                    response = page("ready", csrf=form_csrf(token, 0), used=0)
                    response.set_cookie(
                        COOKIE_NAME, token, max_age=TOKEN_TTL, httponly=True,
                        samesite="Lax", secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"],
                        path=url_for("guest_scan.quick_scan"),
                    )
                    return response
                with closing(database.get_db_connection()) as connection:
                    state, used = pass_state(connection, token_hash(token), now)
                if state != "ready":
                    return page(state, 409 if state in ("spent", "in_progress") else 403, used=used)
                return page("ready", csrf=form_csrf(token, used), used=used)

            if token is None:
                return page("invalid", 403)
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return page("csrf", 403)
            origin = request.headers.get("Origin")
            if origin is not None and origin != request.host_url.rstrip("/"):
                return page("csrf", 403)
            if request.mimetype != "application/x-www-form-urlencoded":
                return page("invalid_form", 415)

            request.max_content_length = FORM_BYTE_LIMIT
            request.max_form_memory_size = FORM_BYTE_LIMIT
            version = form_version(token, request.form.get("csrf_token", ""))
            if version is None:
                return page("csrf", 403)

            sender = request.form.get("sender", "").strip()
            subject = request.form.get("subject", "")
            body = request.form.get("body", "")
            message = None
            if len(sender) > 254 or len(subject) > 500 or len(body) > 50000:
                message = "guest.length"
            elif not is_valid_email_format(sender):
                message = "guest.sender_invalid"
            elif not body.strip():
                message = "guest.body_required"

            digest = token_hash(token)
            state, used, retry, reservation = reserve_pass(
                digest, client_key, message is None, int(time.time()), version,
            )
        except sqlite3.Error:
            current_app.logger.warning("Guest Quick Scan quota storage is unavailable.")
            return page("unavailable", 503)

        if state == "validation":
            return page(state, 400, csrf=form_csrf(token, used), message=message, used=used)
        if state == "stale" or retry is not None:
            return page(state, 409 if state == "stale" else 429,
                        csrf=form_csrf(token, used), retry=retry, used=used)
        if state != "reserved":
            return page(state, 409 if state in ("spent", "in_progress") else 403, used=used)

        try:
            response = page(
                "result", result=compact_result(analyze_email(sender, subject, body)), used=used + 1,
            )
        except Exception:
            # Exception messages may contain submitted data.
            current_app.logger.warning("Guest Quick Scan could not prepare a result.")
            response = None

        try:
            consumed = finish_pass(digest, reservation, used, success=response is not None)
        except sqlite3.Error:
            current_app.logger.warning("Guest Quick Scan could not finalize its allowance.")
            return page("unavailable", 503)
        if response is None:
            return page("failed", 503, csrf=form_csrf(token, used), used=used)
        return response if consumed else page("unavailable", 503)

    return guest
