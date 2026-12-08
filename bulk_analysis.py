"""Bounded, transient email-file batches for signed-in users."""

import csv
import io
import zipfile
import zlib
from xml.etree.ElementTree import ParseError
from math import ceil
from pathlib import PureWindowsPath
from threading import BoundedSemaphore, Lock
from time import monotonic

from flask import Blueprint, current_app, jsonify, make_response, render_template, request, send_file, session
from itsdangerous import BadData
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from werkzeug.formparser import FormDataParser

from analysis_history import RISK_CATEGORIES
from analysis_upload import REVIEW_AGE, analysis_error, review_binding, review_serializer, valid_analysis_csrf
from bulk_workbook import MIME, ROW_LIMIT, SHEET_LIMIT, make_workbook, read_table
from email_checker import is_valid_email_format
from email_upload import EML_LIMIT, FIELD_LIMITS, IMAGE_LIMIT, MSG_LIMIT, UploadError, extract_upload
from localization import CATALOGUE, current_language

MAX_FILES = 3
FILE_LIMIT = max(EML_LIMIT, MSG_LIMIT)
REQUEST_LIMIT = MAX_FILES * FILE_LIMIT + 16 * 1024
RATE_WINDOW = 60
RATE_LIMIT = 2
RATE_ACCOUNTS = 512
BATCH_BUDGET = 45
RUN_ENDPOINT = "bulk_analysis.run"
BULK_API_ENDPOINTS = {RUN_ENDPOINT, "bulk_analysis.prepare", "bulk_analysis.process", "bulk_analysis.workbook"}
MIXED_LIMIT = MAX_FILES * max(FILE_LIMIT, IMAGE_LIMIT)
REVIEW_LIMIT = 2 * 1024 * 1024
METHODS = {".eml": "eml", ".msg": "msg", ".png": "screenshot", ".jpg": "screenshot", ".jpeg": "screenshot"}

CATEGORIES = {value: f"classification.{key}" for key, value in RISK_CATEGORIES.items()}


class BatchGate:
    """Keep a bounded, in-process rate window of account IDs and times."""

    def __init__(self):
        self.slot = BoundedSemaphore(1)
        self.lock = Lock()
        self.attempts = {}

    def wait_seconds(self, owner, now):
        with self.lock:
            cutoff = now - RATE_WINDOW
            self.attempts = {
                key: [stamp for stamp in stamps if stamp > cutoff]
                for key, stamps in self.attempts.items() if stamps[-1] > cutoff
            }
            stamps = self.attempts.get(owner)
            if stamps is None and len(self.attempts) >= RATE_ACCOUNTS:
                return RATE_WINDOW
            if stamps and len(stamps) >= RATE_LIMIT:
                return max(1, ceil(stamps[0] + RATE_WINDOW - now))
            self.attempts.setdefault(owner, []).append(now)
            return 0


def _summarize(upload, analyze_email):
    extension = PureWindowsPath(upload.filename or "").suffix.lower()
    method = {".eml": "eml", ".msg": "msg"}.get(extension)
    if method is None:
        return {"error_key": "upload.file_type"}
    try:
        raw = upload.stream
        raw.seek(0, io.SEEK_END)
        size = raw.tell()
        raw.seek(0)
        if size > FILE_LIMIT:
            return {"error_key": "upload.too_large"}
        extracted = extract_upload(upload, method, current_language())
        fields = extracted["fields"]
        if extracted["truncated"]:
            return {"error_key": "bulk.use_single_long"}
        if not fields["sender"].strip() or not fields["body"].strip():
            return {"error_key": "bulk.use_single_missing"}
        report = analyze_email(fields["sender"].strip(), fields["subject"], fields["body"])
        return {
            "classification_key": CATEGORIES.get(report["trust_score"]["classification"], "classification.unknown"),
            "sender_syntax_valid": report["email_valid"],
            "phrase_count": report["content"]["number_of_suspicious_phrases"],
            "url_count": len(report["urls"]),
        }
    except UploadError as error:
        return {"error_key": error.key}
    except Exception:
        # Continue the batch and avoid logging extracted text or filenames.
        current_app.logger.warning("An email file could not be analyzed in a bulk request.")
        return {"error_key": "bulk.file_failed"}


def ticket(kind, value=None):
    return review_serializer().dumps([review_binding(kind), value])


def check_ticket(kind, value):
    if not isinstance(value, str) or len(value) > 131072:
        raise ValueError("Invalid receipt")
    try:
        binding, content = review_serializer().loads(value, max_age=REVIEW_AGE)
    except (BadData, ValueError, TypeError) as error:
        raise ValueError("Invalid receipt") from error
    if binding != review_binding(kind):
        raise ValueError("Invalid receipt")
    return content


def local(key, lang):
    return CATALOGUE["messages"][key][lang]


def mixed_item(upload, now):
    if monotonic() >= now + BATCH_BUDGET:
        return {"error_key": "bulk.budget"}
    method = METHODS.get(PureWindowsPath(upload.filename or "").suffix.lower())
    if method is None:
        return {"error_key": "upload.file_type"}
    try:
        extraction = extract_upload(upload, method, current_language())
    except UploadError as error:
        return {"error_key": error.key}
    except Exception:
        current_app.logger.warning("A batch upload could not be prepared.")
        return {"error_key": "bulk.file_failed"}
    return {"fields": extraction["fields"], "method": method, "truncated": extraction["truncated"],
            "uncertain": extraction.get("uncertain", []), "receipt": ticket("bulk-" + method)}


def reviewed_item(item, mode, analyze_email):
    if not isinstance(item, dict):
        return {"error_key": "bulk.row_invalid"}
    if item.get("skip") is True:
        return {"error_key": "bulk.row_invalid"}
    method = item.get("method")
    if mode == "files":
        if method not in ("eml", "msg", "screenshot"):
            return {"error_key": "bulk.row_invalid"}
        try:
            check_ticket("bulk-" + method, item.get("receipt"))
        except ValueError:
            return {"error_key": "bulk.receipt_invalid"}
    elif method != "sheet":
        return {"error_key": "bulk.row_invalid"}
    fields = item.get("fields")
    if not isinstance(fields, dict) or any(
        not isinstance(fields.get(key), str) or len(fields[key]) > cap
        for key, cap in FIELD_LIMITS.items()
    ):
        return {"error_key": "bulk.row_invalid"}
    sender, subject, body = fields["sender"].strip(), fields["subject"], fields["body"]
    if not is_valid_email_format(sender) or not body.strip():
        return {"error_key": "bulk.row_invalid"}
    try:
        report = analyze_email(sender, subject, body)
        score = report["trust_score"]
        return {"classification_key": CATEGORIES.get(score["classification"], "classification.unknown"),
                "score": score["trust_score"], "sender_syntax_valid": report["email_valid"],
                "phrase_count": report["content"]["number_of_suspicious_phrases"],
                "url_count": len(report["urls"])}
    except Exception:
        current_app.logger.warning("Email analysis failed for a reviewed batch item.")
        return {"error_key": "bulk.file_failed"}


def export_table(results, lang):
    headings = ["bulk.row_number", "bulk.result_status", "result.classification", "score.title",
                "result.sender", "result.phrases", "result.url_count", "bulk.row_error"]
    rows = [[local(key, lang) for key in headings]]
    for index, item in enumerate(results, 1):
        error = item.get("error_key")
        if error:
            rows.append([index, local("bulk.failed", lang), "", "", "", "", "", local(error, lang)])
        else:
            rows.append([index, local("bulk.succeeded", lang), local(item["classification_key"], lang),
                         item["score"], local("report.syntax_pass" if item["sender_syntax_valid"] else "report.syntax_failed", lang),
                         item["phrase_count"], item["url_count"], ""])
    return rows


def create_bulk_blueprint(analyze_email, login_required):
    bulk = Blueprint("bulk_analysis", __name__)
    bulk.add_app_template_global(lambda: True, "bulk_ready")
    gate = BatchGate()
    prepare_gate = BatchGate()

    @bulk.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Language"] = current_language()
        return response

    @bulk.get("/bulk-analysis")
    @login_required
    def page():
        return render_template("bulk_analysis.html", max_files=MAX_FILES, file_limit=FILE_LIMIT // (1024 * 1024),
                               mixed_limit=MIXED_LIMIT, image_limit=IMAGE_LIMIT, row_limit=ROW_LIMIT,
                               sheet_limit=SHEET_LIMIT, report_lang=workbook_language())

    @bulk.post("/bulk-analysis/run")
    @login_required
    def run():
        if not valid_analysis_csrf():
            return analysis_error("upload.csrf", 403)
        if request.mimetype != "multipart/form-data":
            return analysis_error("upload.file_type", 415)
        if request.content_length is not None and request.content_length > REQUEST_LIMIT:
            return analysis_error("upload.too_large", 413)
        if not gate.slot.acquire(blocking=False):
            return analysis_error("bulk.busy", 503)
        try:
            now = monotonic()
            retry = gate.wait_seconds(session["user_id"], now)
            if retry:
                response = make_response(analysis_error("bulk.rate", 429))
                response.headers["Retry-After"] = str(retry)
                return response
            parser = FormDataParser(
                stream_factory=lambda **_metadata: io.BytesIO(),
                max_content_length=REQUEST_LIMIT,
                max_form_memory_size=128 * 1024,
                max_form_parts=MAX_FILES + 2,
                silent=False,
            )
            try:
                _, confirmation, files = parser.parse_from_environ(request.environ)
            except RequestEntityTooLarge:
                return analysis_error("upload.too_large", 413)
            except (BadRequest, ValueError):
                return analysis_error("upload.file_type", 400)

            try:
                items = files.getlist("email_file")
                if set(confirmation) != {"confirmed"} or confirmation.getlist("confirmed") != ["yes"]:
                    return analysis_error("bulk.confirm_required", 400)
                if not 1 <= len(items) <= MAX_FILES or set(files) != {"email_file"}:
                    return analysis_error("bulk.file_count", 400)
                results = []
                for upload in items:
                    result = (_summarize(upload, analyze_email) if monotonic() < now + BATCH_BUDGET
                              else {"error_key": "bulk.budget"})
                    results.append(result)
                return jsonify({"results": results})
            finally:
                for _, file in files.items(multi=True):
                    file.close()
        finally:
            gate.slot.release()

    def workbook_language():
        chosen = request.args.get("lang")
        return chosen if chosen in ("en", "ar") else current_language()

    @bulk.get("/bulk-analysis/template.xlsx")
    @login_required
    def template():
        return send_file(make_workbook([["SenderEmail", "EmailContent", "Subject"]], workbook_language()),
                         mimetype=MIME, as_attachment=True, download_name="phishguard-template.xlsx")

    def gated(gate_instance, handler):
        if not gate_instance.slot.acquire(blocking=False):
            return analysis_error("bulk.busy", 503)
        try:
            now = monotonic()
            retry = gate_instance.wait_seconds(session["user_id"], now)
            if retry:
                response = make_response(analysis_error("bulk.rate", 429))
                response.headers["Retry-After"] = str(retry)
                return response
            return handler(now)
        finally:
            gate_instance.slot.release()

    @bulk.post("/bulk-analysis/prepare")
    @login_required
    def prepare():
        if not valid_analysis_csrf():
            return analysis_error("upload.csrf", 403)
        mode = request.args.get("mode")
        if mode not in ("files", "sheet") or request.mimetype != "multipart/form-data":
            return analysis_error("upload.file_type", 415)
        max_bytes = MIXED_LIMIT if mode == "files" else SHEET_LIMIT
        max_items = MAX_FILES if mode == "files" else 1

        def read(now):
            parser = FormDataParser(
                stream_factory=lambda **_metadata: io.BytesIO(), max_content_length=max_bytes + 16384,
                max_form_memory_size=128 * 1024, max_form_parts=max_items, silent=False,
            )
            try:
                _, fields, files = parser.parse_from_environ(request.environ)
            except RequestEntityTooLarge:
                return analysis_error("upload.too_large", 413)
            except (BadRequest, ValueError):
                return analysis_error("upload.file_type", 400)
            try:
                items = files.getlist("email_file")
                if fields or set(files) != {"email_file"} or not 1 <= len(items) <= max_items:
                    return analysis_error("bulk.file_count", 400)
                if mode == "files":
                    return jsonify(results=[mixed_item(upload, now) for upload in items])
                try:
                    columns, records = read_table(items[0].filename or "", items[0].stream.read(SHEET_LIMIT + 1))
                except (ValueError, csv.Error, zipfile.BadZipFile, ParseError, KeyError, RuntimeError, NotImplementedError, EOFError, zlib.error):
                    return analysis_error("bulk.sheet_invalid", 422)
                count = len(records)
                return jsonify(columns=columns, records=records,
                               receipt=ticket("bulk-sheet", [row["blocked"] for row in records]), count=count)
            finally:
                for _, upload in files.items(multi=True):
                    upload.close()

        return gated(prepare_gate, read)

    @bulk.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return analysis_error("upload.too_large", 413)

    @bulk.post("/bulk-analysis/process")
    @login_required
    def process():
        if not valid_analysis_csrf():
            return analysis_error("upload.csrf", 403)
        request.max_content_length = REVIEW_LIMIT
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirmed") is not True:
            return analysis_error("bulk.confirm_required", 400)
        items, mode = data.get("items"), data.get("mode")
        if mode not in ("files", "sheet") or not isinstance(items, list) or not 1 <= len(items) <= (
            MAX_FILES if mode == "files" else ROW_LIMIT
        ):
            return analysis_error("bulk.row_invalid", 400)
        blocked = [False] * len(items)
        if mode == "sheet":
            try:
                blocked = check_ticket("bulk-sheet", data.get("receipt"))
            except ValueError:
                return analysis_error("bulk.receipt_invalid", 403)
            if len(blocked) != len(items):
                return analysis_error("bulk.row_invalid", 400)

        def run_rows(now):
            results = []
            for item, invalid in zip(items, blocked):
                if invalid:
                    result = {"error_key": "bulk.row_invalid"}
                elif monotonic() >= now + BATCH_BUDGET:
                    result = {"error_key": "bulk.budget"}
                else:
                    result = reviewed_item(item, mode, analyze_email)
                results.append(result)
            return jsonify(results=results, receipt=ticket("bulk-workbook", results))

        return gated(gate, run_rows)

    @bulk.post("/bulk-analysis/results.xlsx")
    @login_required
    def workbook():
        if not valid_analysis_csrf():
            return analysis_error("upload.csrf", 403)
        request.max_content_length = 144 * 1024
        data = request.get_json(silent=True)
        try:
            results = check_ticket("bulk-workbook", data.get("receipt") if isinstance(data, dict) else None)
        except ValueError:
            return analysis_error("bulk.receipt_invalid", 403)
        lang = workbook_language()
        return send_file(make_workbook(export_table(results, lang), lang),
                         mimetype=MIME, as_attachment=True, download_name="phishguard-batch.xlsx")

    return bulk
