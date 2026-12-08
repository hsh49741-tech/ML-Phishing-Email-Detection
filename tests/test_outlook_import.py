"""Regression tests for MSG import and opt-in, unverified metadata."""

from email.message import EmailMessage
import subprocess
import unittest
from unittest.mock import patch

import olefile

import email_upload
from msg_fixture import message
import outlook_msg
import test_email_upload


class OutlookImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flow_type = test_email_upload.EmailUploadTests
        cls.flow_type.setUpClass()
        cls.addClassCleanup(cls.flow_type.doClassCleanups)

    def setUp(self):
        self.flow = self.flow_type()
        self.flow.setUp()
        self.addCleanup(self.flow.doCleanups)

    def upload(self, data, *, metadata=False, filename="test.msg", mime="application/vnd.ms-outlook", **kwargs):
        method = "msg?metadata=1" if metadata else "msg"
        return self.flow.upload(data, filename, mime, method, **kwargs)

    def test_real_msg_fields_and_metadata_are_separate_and_unchanged_by_opt_in(self):
        plain = self.upload(message())
        enhanced = self.upload(message(), metadata=True)
        for result in (plain, enhanced):
            self.assertEqual(result.status_code, 200, result.json)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(set(plain.json), {"fields", "truncated", "ocr_languages", "review_ticket"})
        self.assertEqual(set(enhanced.json) - set(plain.json), {"metadata"})
        self.assertEqual(plain.json["fields"], enhanced.json["fields"])
        self.assertEqual(enhanced.json["fields"]["sender"], "support@cloud-storage.example")
        self.assertIn("https://cloud-storage.example/settings", enhanced.json["fields"]["body"])
        info = enhanced.json["metadata"]
        self.assertEqual(info["headers"]["reply_to"], "help@example.test")
        self.assertIn("student@example.test", info["headers"]["to"])
        self.assertIn("archive@example.test", info["headers"]["cc"])
        self.assertTrue(info["headers"]["date"])
        self.assertEqual(info["headers"]["message_id"], "<synthetic-outlook@example.test>")
        self.assertEqual(info["attachments"], [{"filename": "storage-guide.pdf", "content_type": "application/pdf"}])
        self.assertNotIn("synthetic attachment content", enhanced.text)
        self.assertEqual(self.flow.fixture.history_count(), 0)

    def test_attachment_data_stream_is_never_opened(self):
        opened = []
        read_stream = outlook_msg._read_stream

        def track(ole, path, maximum):
            opened.append(path[-1])
            return read_stream(ole, path, maximum)

        with patch.object(outlook_msg, "_read_stream", side_effect=track):
            result = outlook_msg._parse(message(), True, olefile)
        self.assertTrue(result["metadata"]["attachments"])
        self.assertNotIn("__substg1.0_37010102", opened)
        self.assertNotIn("__substg1.0_10090102", opened)

    def test_plain_is_preferred_and_html_only_remains_passive(self):
        html = ('<p>Hello Student</p><script>hidden placeholder</script>'
                '<img src="https://tracking.example/pixel.png">'
                '<a href="https://training.example/workshop">Workshop details</a>')
        result = self.upload(message(plain="Preferred plain body.", html=html))
        self.assertEqual(result.json["fields"]["body"], "Preferred plain body.")
        result = self.upload(message(plain="", html=html, subject="دعوة إلى ورشة"))
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["fields"]["subject"], "دعوة إلى ورشة")
        body = result.json["fields"]["body"]
        self.assertEqual(body, "Hello Student\nWorkshop details\n\nhttps://training.example/workshop")
        self.assertNotIn("tracking.example", body)
        self.assertNotIn("hidden placeholder", body)

    def test_missing_fields_stay_empty_and_recipient_fallback_is_labeled(self):
        result = self.upload(message(sender="", subject="", recipient_only=True), metadata=True)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["fields"]["sender"], "")
        self.assertEqual(result.json["fields"]["subject"], "")
        self.assertEqual(result.json["metadata"]["headers"]["recipients"], "student@example.test")
        self.assertNotIn("to", result.json["metadata"]["headers"])
        missing_body = self.upload(message(plain="", html=""))
        self.assertEqual(missing_body.status_code, 422)
        self.assertEqual(missing_body.json["error_key"], "upload.msg_no_body")
        self.assertNotIn("review_ticket", missing_body.json)

    def test_wrong_types_corrupt_files_nonmail_and_size_limit_are_rejected(self):
        invalid_cases = [
            (self.flow.eml(), "message.msg", "application/octet-stream", 422),
            (message()[:-5], "message.msg", "application/octet-stream", 422),
            (message(message_class="IPM.Appointment"), "event.msg", "application/octet-stream", 422),
            (message(), "message.eml", "application/octet-stream", 415),
            (message(), "message.msg", "image/png", 415),
            (b"x" * (outlook_msg.MSG_LIMIT + 1), "big.msg", "application/octet-stream", 413),
        ]
        for data, filename, mime, expected in invalid_cases:
            with self.subTest(filename=filename, expected=expected):
                result = self.upload(data, filename=filename, mime=mime)
                self.assertEqual(result.status_code, expected)
                self.assertNotIn("review_ticket", result.json)
        self.assertEqual(self.flow.fixture.history_count(), 0)

    def test_worker_timeout_returns_a_recoverable_error(self):
        exception = subprocess.TimeoutExpired(["fixture-worker"], outlook_msg.PARSE_TIMEOUT)
        with patch.object(outlook_msg.subprocess, "run", side_effect=exception):
            result = self.upload(message())
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json["error_key"], "upload.msg_timeout")
        self.assertEqual(self.upload(message()).status_code, 200)

    def test_guest_or_missing_csrf_cannot_extract_metadata(self):
        self.assertEqual(self.upload(message(), metadata=True, client=self.flow.app.test_client()).status_code, 401)
        self.assertEqual(self.upload(message(), metadata=True, headers={}).status_code, 403)

    def test_msg_receipt_cannot_cross_methods_users_sessions_or_expiry(self):
        receipt = self.upload(message(), metadata=True).json["review_ticket"]
        fields = self.flow.PLAIN | {"review_ticket": receipt, "reviewed": True, "method": "msg"}
        other = self.flow.sign_in("other-msg-user")
        other_headers = test_email_upload.analysis_headers(other)
        e_receipt = self.flow.upload(self.flow.eml()).json["review_ticket"]
        for method in ("eml", "screenshot", [], None):
            self.assertEqual(self.flow.analyze(fields | {"method": method}).status_code, 400)
        self.assertEqual(self.flow.analyze(fields | {"review_ticket": e_receipt}).status_code, 400)
        self.assertEqual(self.flow.analyze(fields, client=other, headers=other_headers).status_code, 400)
        with patch("time.time", return_value=1_800_003_000):
            self.assertEqual(self.flow.analyze(fields).status_code, 400)
        self.flow.client.post("/logout")
        self.flow.client.post("/login", data={"email": "upload-user@example.test", "password": self.flow.PASSWORD})
        headers = test_email_upload.analysis_headers(self.flow.client)
        self.assertEqual(self.flow.analyze(fields, headers=headers).status_code, 400)
        self.assertEqual(self.flow.fixture.history_count(), 0)

    def test_review_is_explicit_and_metadata_does_not_change_analysis_or_history(self):
        extracted = self.upload(message(), metadata=True).json
        edited = extracted["fields"] | {"subject": "Corrected by reviewer"}
        reviewed = edited | {"method": "msg", "review_ticket": extracted["review_ticket"]}
        self.assertEqual(self.flow.analyze(reviewed).status_code, 400)
        self.assertEqual(self.flow.fixture.history_count(), 0)
        actual = self.flow.analyze(reviewed | {"reviewed": True}).json
        reference = self.flow.analyze(edited).json
        self.assertAlmostEqual(actual["ml_result"].pop("phishing_probability"),
                               reference["ml_result"].pop("phishing_probability"), places=14)
        self.assertEqual(actual, reference)
        self.assertEqual(self.flow.fixture.history_count(), 2)
        page = self.flow.client.get("/history")
        self.assertNotIn("storage-guide.pdf", page.text)
        self.assertNotIn("synthetic-outlook", page.text)
        self.assertNotIn("Corrected by reviewer", page.text)

    def test_eml_and_screenshot_default_api_shapes_are_preserved(self):
        eml = EmailMessage()
        eml["From"] = "Teacher <teacher@example.test>"
        eml["To"] = "student@example.test"
        eml["Reply-To"] = "office@example.test"
        eml["Message-ID"] = "<fixture@example.test>"
        eml.set_content("Please check the schedule.")
        eml.add_attachment(b"unread attachment", maintype="application", subtype="pdf", filename="schedule.pdf")
        raw = eml.as_bytes()
        basic = self.flow.upload(raw).json
        enhanced = self.flow.upload(raw, method="eml?metadata=1").json
        self.assertEqual(set(basic), {"fields", "truncated", "ocr_languages", "review_ticket"})
        self.assertEqual(set(enhanced) - set(basic), {"metadata"})
        self.assertEqual(enhanced["fields"], basic["fields"])
        self.assertEqual(enhanced["metadata"]["headers"]["reply_to"], "office@example.test")
        self.assertEqual(enhanced["metadata"]["attachments"][0]["filename"], "schedule.pdf")
        with patch.object(email_upload, "run_ocr", return_value=(
            "From: teacher@example.test\nSubject: Schedule\n\nMeeting at 10.", ["eng"],
        )):
            screenshot = self.flow.upload(self.flow.image(), "capture.png", "image/png", "screenshot?metadata=1")
        self.assertEqual(screenshot.status_code, 200)
        self.assertEqual(set(screenshot.json), {
            "fields", "truncated", "ocr_languages", "uncertain", "ocr_focused",
            "ocr_transcript", "ocr_transcript_truncated", "review_ticket",
        })
