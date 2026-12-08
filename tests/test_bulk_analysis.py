"""Bulk file boundaries, original inference, privacy, and account isolation."""

import copy
import io
import time
import zipfile
from pathlib import Path
import unittest
from unittest.mock import patch

import test_auth
import test_saved_reports
from analysis_upload import REVIEW_AGE
from bulk_workbook import make_workbook, read_table
from bulk_analysis import BatchGate, FILE_LIMIT, RATE_WINDOW, REQUEST_LIMIT
from msg_fixture import message


ASSETS = Path(__file__).resolve().parents[1] / "testing_assets" / "email_upload"


class BulkAnalysisTests(unittest.TestCase):
    clock = 100

    @classmethod
    def setUpClass(cls):
        cls.auth = test_auth.AuthRegressionTests
        cls.auth.setUpClass()
        cls.addClassCleanup(cls.auth.doClassCleanups)
        cls.app = cls.auth.app

    def setUp(self):
        self.fixture = self.auth()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.db = self.fixture.connection
        self.db.executescript(
            (Path(__file__).resolve().parents[1] / "migrations" / "004_saved_analysis_reports.sql")
            .read_text(encoding="utf-8")
        )
        type(self).clock += RATE_WINDOW * 2
        clock = patch("bulk_analysis.monotonic", return_value=self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.owner = self.fixture.client
        self.fixture.create_account(self.owner)
        self.assertEqual(self.fixture.login(self.owner).status_code, 302)
        self.headers = test_auth.analysis_headers(self.owner)

    def post(self, items, *, client=None, headers=None, confirmed="yes"):
        client = self.owner if client is None else client
        headers = self.headers if headers is None else headers
        form = {"email_file": [(io.BytesIO(body), name, mime) for name, body, mime in items]}
        if confirmed is not None:
            form["confirmed"] = confirmed
        return client.post("/bulk-analysis/run", data=form, headers=headers, content_type="multipart/form-data")

    @staticmethod
    def eml(name="private-filename.eml"):
        return name, (ASSETS / "02_verification.eml").read_bytes(), "message/rfc822"

    def test_authentication_and_csrf_fail_closed(self):
        guest = self.app.test_client()
        self.assertEqual(guest.get("/bulk-analysis").location, "/login")
        self.assertEqual(self.post([self.eml()], client=guest, headers={}).status_code, 401)
        response = self.post([self.eml()], headers={})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

    def test_eml_msg_and_invalid_file_independent_with_no_storage(self):
        items = [
            self.eml(),
            ("private.msg", message(sender="notice@bulk.example"), "application/octet-stream"),
            ("private.pdf", b"A synthetic non-email file", "application/pdf"),
        ]
        report = test_saved_reports.report_fixture(1)
        before = list(self.db.iterdump())
        with patch.object(self.auth.module, "analyze_email_input", return_value=report) as analyze:
            response = self.post(items)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(analyze.call_count, 2)
        self.assertEqual(analyze.call_args_list[1].args[0], "notice@bulk.example")
        results = response.get_json()["results"]
        self.assertEqual(results[0], {
            "classification_key": "classification.review", "sender_syntax_valid": True,
            "phrase_count": 1, "url_count": 1,
        })
        self.assertEqual(results[1], results[0])
        self.assertEqual(results[2], {"error_key": "upload.file_type"})
        for private in ("notice@bulk.example", "private-filename", "private.msg",
                        "trust_score", "probability", "body", "https://"):
            self.assertNotIn(private, response.text)
        self.assertEqual(list(self.db.iterdump()), before)

    def test_confirmation_and_file_count(self):
        with patch.object(self.auth.module, "analyze_email_input") as analyze:
            self.assertEqual(self.post([self.eml()], confirmed=None).status_code, 400)
            response = self.post([self.eml() for _ in range(4)])
            self.assertEqual(response.get_json()["error_key"], "bulk.file_count")
            analyze.assert_not_called()

    def test_total_and_per_file_size(self):
        oversize = "oversize.eml", b"x" * (FILE_LIMIT + 1), "message/rfc822"
        result = self.post([oversize])
        self.assertEqual(result.get_json()["results"], [{"error_key": "upload.too_large"}])
        large = "oversize.eml", b"x" * (REQUEST_LIMIT + 1), "message/rfc822"
        self.assertEqual(self.post([large]).status_code, 413)

    def test_quota_is_per_account_and_expires(self):
        report = test_saved_reports.report_fixture()
        with patch.object(self.auth.module, "analyze_email_input", return_value=report):
            for _ in range(2):
                self.assertEqual(self.post([self.eml()]).status_code, 200)
            blocked = self.post([self.eml()])
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["Retry-After"], "60")
            other = self.app.test_client()
            self.assertEqual(self.fixture.register(other, username="other", email="other@example.test").status_code, 302)
            self.assertEqual(self.fixture.login(other, email="other@example.test").status_code, 302)
            other_headers = test_auth.analysis_headers(other)
            self.assertEqual(self.post([self.eml()], client=other).status_code, 403)
            self.assertEqual(self.post([self.eml()], client=other, headers=other_headers).status_code, 200)
            with patch("bulk_analysis.monotonic", return_value=self.clock + RATE_WINDOW):
                self.assertEqual(self.post([self.eml()]).status_code, 200)

    def test_per_file_errors_do_not_abort_and_payload_is_redacted(self):
        report = test_saved_reports.report_fixture()
        with patch.object(self.auth.module, "analyze_email_input",
                          side_effect=[ValueError("private message"), copy.deepcopy(report)]):
            with self.assertLogs(self.app.logger, level="WARNING") as logs:
                response = self.post([self.eml(), self.eml()])
        self.assertEqual(response.status_code, 200)
        items = response.get_json()["results"]
        self.assertEqual(items[0], {"error_key": "bulk.file_failed"})
        self.assertEqual(items[1]["classification_key"], "classification.legitimate")
        self.assertNotIn("private message", " ".join(logs.output) + response.text)

    def test_phase_4d_page_is_localized_and_links_to_single_analyzer(self):
        self.owner.set_cookie("phishguard_language", "ar")
        response = self.owner.get("/bulk-analysis")
        self.assertEqual(response.status_code, 200)
        self.assertIn('lang="ar" dir="rtl"', response.text)
        self.assertIn('href="/workspace/analyzer#pgAnalyzer"', response.text)
        self.assertIn('aria-current="page"', response.text)

    def test_concurrency_slot_allows_one_batch(self):
        slot = BatchGate().slot
        self.assertTrue(slot.acquire(blocking=False))
        self.assertFalse(slot.acquire(blocking=False))
        slot.release()
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()

    def prepare(self, filename, content, mode="sheet"):
        return self.owner.post(f"/bulk-analysis/prepare?mode={mode}",
                               data={"email_file": (io.BytesIO(content), filename)},
                               headers=self.headers)

    def test_csv_review_export_and_owner_binding(self):
        data = ("From,Message,Headline\nalerts@bulk.example,Review this example,Notice\n"
                "invalid,,No message\n").encode()
        other = self.app.test_client()
        self.assertEqual(self.fixture.register(other, username="other", email="other@example.test").status_code, 302)
        self.assertEqual(self.fixture.login(other, email="other@example.test").status_code, 302)
        other_headers = test_auth.analysis_headers(other)
        baseline = list(self.db.iterdump())
        response = self.prepare("sample.csv", data)
        self.assertEqual(response.status_code, 200)
        sheet = response.json
        self.assertEqual(sheet["columns"], ["From", "Message", "Headline"])
        items = [{"method": "sheet", "fields": dict(zip(("sender", "body", "subject"), row["cells"]))}
                 for row in sheet["records"]]
        process = "/bulk-analysis/process"
        payload = {"mode": "sheet", "receipt": sheet["receipt"], "items": items, "confirmed": True}
        with patch.object(self.auth.module, "analyze_email_input", return_value=test_saved_reports.report_fixture()) as analyze:
            self.assertEqual(self.owner.post(process, json=payload | {"confirmed": False}, headers=self.headers).status_code, 400)
            self.assertEqual(other.post(process, json=payload, headers=other_headers).status_code, 403)
            analyze.assert_not_called()
            response = self.owner.post(process, json=payload, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        analyze.assert_called_once_with("alerts@bulk.example", "Notice", "Review this example")
        result = response.json
        self.assertEqual(result["results"][0]["classification_key"], "classification.legitimate")
        self.assertEqual(result["results"][1], {"error_key": "bulk.row_invalid"})
        self.assertNotIn("alerts@bulk.example", response.text)
        export = "/bulk-analysis/results.xlsx?lang=ar"
        ticket = {"receipt": result["receipt"]}
        self.assertEqual(other.post(export, json=ticket, headers=other_headers).status_code, 403)
        self.assertEqual(self.owner.post(export, json=ticket).status_code, 403)
        workbook = self.owner.post(export, json=ticket, headers=self.headers)
        self.assertEqual(workbook.status_code, 200)
        self.assertEqual(workbook.headers["Cache-Control"], "no-store")
        archive = zipfile.ZipFile(io.BytesIO(workbook.data))
        self.assertIn(b'rightToLeft="1"', archive.read("xl/worksheets/sheet1.xml"))
        self.assertNotIn(b"alerts@bulk.example", workbook.data)
        self.assertEqual(list(self.db.iterdump()), baseline)

    def test_workbook_formula_and_package_limits(self):
        rows = [["SenderEmail", "EmailContent", "Subject"], ["sender@bulk.example", "Message", "=1+1"]]
        template = self.owner.get("/bulk-analysis/template.xlsx?lang=en")
        self.assertEqual(template.status_code, 200)
        self.assertIn(b"SenderEmail", zipfile.ZipFile(io.BytesIO(template.data)).read("xl/worksheets/sheet1.xml"))
        source = make_workbook(rows)
        _, records = read_table("sample.xlsx", source.getvalue())
        self.assertEqual(records[0], {"cells": rows[1], "blocked": False})
        rewritten = io.BytesIO()
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(rewritten, "w") as altered:
            for name in original.namelist():
                data = original.read(name)
                if name.endswith("/sheet1.xml"):
                    data = data.replace(b'<c r="C2" t="inlineStr"><is><t xml:space="preserve">=1+1</t></is></c>',
                                        b'<c r="C2"><f>1+1</f><v>2</v></c>')
                altered.writestr(name, data)
        result = self.prepare("with-formula.xlsx", rewritten.getvalue())
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json["records"][0]["blocked"])
        with patch.object(self.auth.module, "analyze_email_input") as analyze:
            response = self.owner.post("/bulk-analysis/process", headers=self.headers,
                json={"mode": "sheet", "receipt": result.json["receipt"], "confirmed": True,
                      "items": [{"method": "sheet", "fields": {"sender": "sender@bulk.example",
                                                               "subject": "", "body": "Message"}}]})
            self.assertEqual(response.json["results"], [{"error_key": "bulk.row_invalid"}])
            analyze.assert_not_called()
        self.assertEqual(self.prepare("corrupt.xlsx", b"invalid").status_code, 422)
        with self.assertRaises(ValueError):
            read_table("oversize.csv", b"Header\n" + b"Record\n" * 21)
        with self.assertRaisesRegex(ValueError, "text limit"):
            read_table("too-much-text.csv", b"Header\n" + (b"a" * 49000 + b"\n") * 11)

    def test_mixed_method_receipt_cannot_be_swapped_or_reused_after_expiry(self):
        _, body, _ = self.eml()
        prepared = self.prepare("review.eml", body, mode="files")
        self.assertEqual(prepared.status_code, 200)
        item = prepared.json["results"][0]
        process = "/bulk-analysis/process"
        with patch.object(self.auth.module, "analyze_email_input") as analyze:
            payload = {"mode": "files", "confirmed": True, "items": [item | {"method": "screenshot"}]}
            self.assertEqual(self.owner.post(process, json=payload, headers=self.headers).json["results"],
                             [{"error_key": "bulk.receipt_invalid"}])
            with patch("itsdangerous.timed.time.time", return_value=time.time() + REVIEW_AGE + 1):
                payload["items"] = [item]
                self.assertEqual(self.owner.post(process, json=payload, headers=self.headers).json["results"],
                                 [{"error_key": "bulk.receipt_invalid"}])
            analyze.assert_not_called()
