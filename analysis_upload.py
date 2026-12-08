"""Authenticated extraction, CSRF and review receipts for the shared analyzer."""

import hashlib
import io
import secrets

from flask import Blueprint, current_app, jsonify, request, session
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from werkzeug.formparser import FormDataParser

from email_upload import EML_LIMIT, IMAGE_LIMIT, MSG_LIMIT, UploadError, extract_upload
from localization import current_language, translate

UPLOAD_LIMITS = {"screenshot": IMAGE_LIMIT, "eml": EML_LIMIT, "msg": MSG_LIMIT}
REVIEW_AGE = 30 * 60
ANALYSIS_REQUEST_LIMIT = 640 * 1024


def analysis_csrf_token():
    if "analysis_csrf" not in session:
        session["analysis_csrf"] = secrets.token_urlsafe(32)
    return session["analysis_csrf"]


def valid_analysis_csrf():
    expected = session.get("analysis_csrf")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(expected) and secrets.compare_digest(expected.encode("ascii"), supplied.encode("utf-8"))


def analysis_error(key, status):
    response = jsonify({"error": translate(key), "error_key": key})
    response.headers["Cache-Control"] = "no-store"
    return response, status


def review_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="phishguard.analysis-upload.review")


def review_binding(method):
    return [session["user_id"], hashlib.sha256(session["analysis_csrf"].encode("ascii")).hexdigest(), method]


def review_accepted(data):
    method = data.get("method", "manual")
    if method == "manual":
        return True
    if not isinstance(method, str) or method not in UPLOAD_LIMITS or data.get("reviewed") is not True:
        return False
    receipt = data.get("review_ticket")
    if not isinstance(receipt, str) or len(receipt) > 512:
        return False
    try:
        return review_serializer().loads(receipt, max_age=REVIEW_AGE) == review_binding(method)
    except BadData:
        return False


def create_analysis_upload_blueprint(login_required):
    uploads = Blueprint("analysis_upload", __name__)
    uploads.add_app_template_global(analysis_csrf_token)

    @uploads.after_request
    def protect_private_response(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @uploads.post("/analyze/extract/<method>")
    @login_required
    def extract(method):
        if not valid_analysis_csrf():
            return analysis_error("upload.csrf", 403)
        if method not in UPLOAD_LIMITS:
            return analysis_error("upload.file_type", 415)
        if request.mimetype != "multipart/form-data":
            return analysis_error("upload.file_type", 415)
        file_limit = UPLOAD_LIMITS[method]
        parser = FormDataParser(
            stream_factory=lambda **_metadata: io.BytesIO(),
            max_content_length=file_limit + 16384,
            max_form_memory_size=128 * 1024,
            max_form_parts=2,
            silent=False,
        )
        try:
            _, _, files = parser.parse_from_environ(request.environ)
        except RequestEntityTooLarge:
            return analysis_error("upload.too_large", 413)
        except (BadRequest, ValueError):
            return analysis_error("upload.file_type", 400)
        items = files.getlist("email_file")
        if len(items) != 1 or len(files) != 1 or not items[0].filename:
            return analysis_error("upload.choose", 400)
        try:
            include_metadata = method != "screenshot" and request.args.get("metadata") == "1"
            result = extract_upload(items[0], method, current_language(), include_metadata=include_metadata)
        except UploadError as error:
            return analysis_error(error.key, error.status)
        finally:
            items[0].close()
        result["review_ticket"] = review_serializer().dumps(review_binding(method))
        return jsonify(result)

    return uploads
