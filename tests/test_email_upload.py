import io
import os
import subprocess
import unittest
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, __version__ as pillow_version
from packaging.version import Version

import email_upload
import test_guest_scan
from test_auth import analysis_headers


class OcrConfigurationTests(unittest.TestCase):
    def test_supported_pillow_normalizes_real_png_with_standard_exif(self):
        self.assertGreaterEqual(Version(pillow_version), Version("13.0.0"))
        image = Image.new("RGB", (16, 8), "white")
        exif = Image.Exif()
        exif[274] = 6
        source = io.BytesIO()
        image.save(source, format="PNG", exif=exif)
        with Image.open(io.BytesIO(email_upload.normalized_image(source.getvalue(), "PNG"))) as result:
            self.assertEqual((result.format, result.size, result.mode), ("PNG", (8, 16), "L"))
            self.assertFalse(result.getexif())

    @unittest.skipUnless(os.name == "nt", "Windows OCR discovery")
    def test_user_local_engine_and_tessdata_work_without_overrides(self):
        with TemporaryDirectory() as scratch, patch.dict(os.environ, {
            "LOCALAPPDATA": scratch, "PHISHGUARD_TESSERACT": "",
            "PHISHGUARD_TESSDATA": "", "TESSDATA_PREFIX": "",
        }):
            app_ocr = Path(scratch) / "PhishGuard" / "OCR"
            executable = app_ocr / "bin" / "tesseract.exe"
            executable.parent.mkdir(parents=True)
            executable.touch()
            tessdata = app_ocr / "tessdata"
            tessdata.mkdir()
            (tessdata / "eng.traineddata").touch()
            (tessdata / "ara.traineddata").touch()

            with patch.object(email_upload.shutil, "which", return_value=None):
                self.assertEqual(email_upload.ocr_executable(), str(executable))
                self.assertEqual(email_upload.ocr_tessdata_directory(str(executable)), str(tessdata))

    def test_explicit_paths_take_precedence_over_auto_discovery(self):
        with TemporaryDirectory() as scratch:
            executable = Path(scratch) / "custom location" / "tesseract.exe"
            tessdata = Path(scratch) / "language data"
            with patch.dict(os.environ, {
                "PHISHGUARD_TESSERACT": f'"{executable}"', "PHISHGUARD_TESSDATA": str(tessdata),
                "TESSDATA_PREFIX": str(Path(scratch) / "other tessdata"),
            }):
                self.assertEqual(email_upload.ocr_executable(), str(executable))
                self.assertEqual(email_upload.ocr_tessdata_directory(str(executable)), str(tessdata))

    def test_detects_conda_layout_and_tessdata_prefix_parent(self):
        with TemporaryDirectory() as scratch, patch.dict(os.environ, {
            "PHISHGUARD_TESSDATA": "", "TESSDATA_PREFIX": str(Path(scratch) / "missing"),
        }), patch.object(email_upload.shutil, "which", return_value=None):
            root = Path(scratch)
            executable = root / "Library" / "bin" / "tesseract.exe"
            data = root / "share" / "tessdata"
            data.mkdir(parents=True)
            (data / "eng.traineddata").touch()
            self.assertEqual(email_upload.ocr_tessdata_directory(str(executable)), str(data))
            with patch.dict(os.environ, {"TESSDATA_PREFIX": str(data.parent)}):
                self.assertEqual(email_upload.ocr_tessdata_directory(str(executable)), str(data))


class EmailUploadTests(unittest.TestCase):
    PASSWORD = "Upload-fixture-passphrase"
    PLAIN = {
        "sender": "office@example.test",
        "subject": "Wednesday schedule",
        "body": "Review the calendar at https://example.test/schedule.",
    }

    @classmethod
    def setUpClass(cls):
        cls.loader = test_guest_scan.GuestScanTests
        cls.loader.setUpClass()
        cls.addClassCleanup(cls.loader.doClassCleanups)

    def setUp(self):
        self.fixture = self.loader("test_first_valid_scan_uses_real_pipeline_and_renders_actual_score")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.app = self.fixture.app
        self.client = self.sign_in("upload-user")
        self.headers = analysis_headers(self.client)

    def sign_in(self, username):
        client = self.app.test_client()
        email = username + "@example.test"
        client.post("/register", data={
            "username": username, "email": email,
            "password": self.PASSWORD, "confirm_password": self.PASSWORD,
        })
        self.assertEqual(
            client.post("/login", data={"email": email, "password": self.PASSWORD}).location, "/dashboard",
        )
        return client

    def eml(self):
        message = EmailMessage()
        message["From"] = f'Office <{self.PLAIN["sender"]}>'
        message["Subject"] = self.PLAIN["subject"]
        message.set_content(self.PLAIN["body"])
        return message.as_bytes()

    def image(self, image_format="PNG"):
        stream = io.BytesIO()
        Image.new("RGB", (110, 90), "white").save(stream, format=image_format)
        return stream.getvalue()

    def upload(self, raw, filename="message.eml", mime="message/rfc822", method="eml", client=None, headers=None):
        boundary = "phishguard-upload-fixture"
        start = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="email_file"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode()
        return (client or self.client).post(
            f"/analyze/extract/{method}",
            data=start + raw + f"\r\n--{boundary}--\r\n".encode(),
            content_type=f"multipart/form-data; boundary={boundary}",
            headers=self.headers if headers is None else headers,
        )

    def analyze(self, data, headers=None, client=None):
        return (client or self.client).post(
            "/analyze", json=data, headers=self.headers if headers is None else headers,
        )

    def test_manual_and_uploaded_text_reach_the_same_real_pipeline_after_review(self):
        with patch.object(self.fixture.module, "predict_email", wraps=self.fixture.module.predict_email) as predict:
            extracted = self.upload(self.eml())
            self.assertEqual(extracted.status_code, 200)
            self.assertEqual(extracted.headers["Cache-Control"], "no-store")
            self.assertEqual(extracted.json["fields"], self.PLAIN)
            self.assertEqual(self.fixture.history_count(), 0)
            predict.assert_not_called()

            unreviewed = self.PLAIN | {"method": "eml", "review_ticket": extracted.json["review_ticket"]}
            self.assertEqual(self.analyze(unreviewed).status_code, 400)
            self.assertEqual(self.analyze(unreviewed | {"reviewed": True, "review_ticket": "fake"}).status_code, 400)
            manual = self.analyze(self.PLAIN)
            confirmed = self.analyze(unreviewed | {"reviewed": True})
            self.assertEqual((manual.status_code, confirmed.status_code), (200, 200))
            manual_report, upload_report = manual.json, confirmed.json
            self.assertAlmostEqual(
                manual_report["ml_result"].pop("phishing_probability"),
                upload_report["ml_result"].pop("phishing_probability"),
                places=14,
            )
            self.assertEqual(manual_report, upload_report)
            self.assertEqual(predict.call_count, 2)
            self.assertEqual(self.fixture.history_count(), 2)

    def test_authentication_and_csrf_are_required_for_analysis_and_upload(self):
        guest = self.app.test_client()
        for response, status in (
            (self.upload(self.eml(), client=guest), 401),
            (self.analyze(self.PLAIN, client=guest), 401),
            (self.upload(self.eml(), headers={}), 403),
            (self.analyze(self.PLAIN, headers={"X-CSRF-Token": "wrong"}), 403),
        ):
            self.assertEqual(response.status_code, status)
        self.assertEqual(self.fixture.history_count(), 0)

    def test_review_ticket_is_bound_to_account_session_and_method(self):
        receipt = self.upload(self.eml()).json["review_ticket"]
        reviewed = self.PLAIN | {"method": "eml", "reviewed": True, "review_ticket": receipt}
        other = self.sign_in("second-upload-user")
        with patch.object(self.fixture.module, "predict_email") as predict:
            self.assertEqual(self.analyze(reviewed, client=other).status_code, 403)
            self.assertEqual(self.analyze(reviewed, headers=analysis_headers(other), client=other).status_code, 400)
            self.assertEqual(self.analyze(reviewed | {"method": "screenshot"}).status_code, 400)
            self.client.post("/logout")
            self.client.post("/login", data={"email": "upload-user@example.test", "password": self.PASSWORD})
            self.assertEqual(self.analyze(reviewed, headers=analysis_headers(self.client)).status_code, 400)
            predict.assert_not_called()

    def test_review_receipt_expires(self):
        extracted = self.upload(self.eml())
        reviewed = self.PLAIN | {"method": "eml", "reviewed": True, "review_ticket": extracted.json["review_ticket"]}
        with patch("time.time", return_value=1_800_003_000):
            self.assertEqual(self.analyze(reviewed).status_code, 400)

    def test_image_is_decoded_and_normalized_before_ocr_in_both_formats(self):
        for filename, mime, image_format in (
            ("capture.PNG", "image/png", "PNG"),
            ("capture.jpg", "image/jpeg", "JPEG"),
            ("capture.jpeg", "application/octet-stream", "JPEG"),
        ):
            with self.subTest(filename=filename), patch.object(email_upload, "ocr_executable", return_value="tesseract"), patch.object(
                email_upload, "ocr_tessdata_directory", return_value="custom data",
            ), patch.object(
                email_upload.subprocess, "run", side_effect=[
                    subprocess.CompletedProcess([], 0, b"List of languages:\neng\nara\n"),
                    subprocess.CompletedProcess([], 0, b"From: source@example.test\nSubject: Meeting\nPlease review the calendar.\n"),
                ],
            ) as run:
                response = self.upload(self.image(image_format), filename, mime, "screenshot")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["fields"], {
                    "sender": "source@example.test", "subject": "Meeting", "body": "Please review the calendar.",
                })
                self.assertEqual(response.json["ocr_languages"], ["eng", "ara"])
                self.assertTrue(run.call_args.kwargs["input"].startswith(b"\x89PNG"))
                self.assertEqual(run.call_args.kwargs["timeout"], 15)
                for invocation in run.call_args_list:
                    argv = invocation.args[0]
                    self.assertEqual(argv[argv.index("--tessdata-dir") + 1], "custom data")
        self.assertEqual(self.fixture.history_count(), 0)

    def test_ocr_missing_fields_and_arabic_labels_do_not_guess(self):
        self.client.set_cookie("phishguard_language", "ar")
        with patch.object(email_upload, "run_ocr", return_value=(
            "\u200fالمرسل: الاسم فقط\n\u200fالموضوع: موعد الاجتماع\nالرجاء التحقّق من التقويم والمراسلة إلى other@example.test", ["ara", "eng"],
        )):
            response = self.upload(self.image(), "photo.png", "image/png", "screenshot")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["fields"]["sender"], "")
        self.assertEqual(response.json["fields"]["subject"], "موعد الاجتماع")
        self.assertIn("other@example.test", response.json["fields"]["body"])
        self.assertIn('lang="ar" dir="rtl"', self.client.get("/workspace/analyzer").text)
        self.assertIn("طريقة إدخال البريد الإلكتروني", self.client.get("/workspace/analyzer").text)
        self.assertEqual(
            email_upload.extract_ocr_fields("المرسل: \u200eoffice@example.test\u200f\n\u200fالموضوع: اجتماع المشروع")["sender"],
            "office@example.test",
        )

    def test_ocr_failures_are_localized_and_leave_history_untouched(self):
        self.client.set_cookie("phishguard_language", "ar")
        with patch.object(email_upload, "ocr_executable", return_value=None):
            response = self.upload(self.image(), "photo.png", "image/png", "screenshot")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json["error_key"], "upload.ocr_unavailable")
            self.assertIn("غير متاح", response.json["error"])
        with patch.object(email_upload, "run_ocr", return_value=("", ["eng"])):
            self.assertEqual(
                self.upload(self.image(), "photo.png", "image/png", "screenshot").json["error_key"],
                "upload.ocr_empty",
            )
        with patch.object(email_upload, "ocr_executable", return_value="tesseract"), patch.object(
            email_upload.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, b"eng\n"), subprocess.TimeoutExpired([], 15),
            ],
        ):
            self.assertEqual(
                self.upload(self.image(), "photo.png", "image/png", "screenshot").json["error_key"],
                "upload.ocr_timeout",
            )
        self.assertEqual(self.fixture.history_count(), 0)

    def test_html_is_text_only_and_collects_only_email_anchor_destinations(self):
        message = EmailMessage()
        message["From"] = "sender@example.test"
        message.set_content(
            '<head><title>ignore-title</title></head><p>Hello &amp; welcome.</p>'
            '<script>ignore-script</script><style>ignore-style</style><template>ignore-template</template>'
            '<img src="https://images.example.test/remote"><a href="javascript:ignore-uri">Read</a>'
            '<a href="https://example.test/path?a=1&amp;b=2">Open calendar</a><iframe>ignore-frame</iframe>',
            subtype="html",
        )
        response = self.upload(message.as_bytes(), "../../not-written.eml", "application/octet-stream")
        self.assertEqual(response.status_code, 200)
        body = response.json["fields"]["body"]
        self.assertEqual(response.json["fields"]["subject"], "")
        self.assertIn("Hello & welcome.", body)
        self.assertIn("https://example.test/path?a=1&b=2", body)
        for marker in ("ignore-", "images.example.test", "<a ", "javascript:"):
            self.assertNotIn(marker, body)

    def test_multipart_encoded_message_prefers_plain_text_and_ignores_attachments(self):
        message = EmailMessage()
        message["From"] = "مكتب الجامعة <campus@example.test>"
        message["Subject"] = "مراجعة الجدول"
        message.set_content("يرجى مراجعة الجدول.", cte="quoted-printable")
        message.add_alternative(
            '<p>HTML alternate only</p><a href="https://example.test/calendar">Open</a>',
            subtype="html", cte="base64",
        )
        message.add_attachment("ignored-attachment https://example.test/hidden", filename="attachment.txt")
        result = self.upload(message.as_bytes()).json
        self.assertEqual(result["fields"], {
            "sender": "campus@example.test", "subject": "مراجعة الجدول",
            "body": "يرجى مراجعة الجدول.\n\nhttps://example.test/calendar",
        })

    def test_mixed_message_preserves_independent_html_and_only_one_alternative(self):
        message = EmailMessage()
        message["From"] = "sender@example.test"
        message["Subject"] = "Separate body components"
        message.set_content("Body in plain text")
        message.add_alternative('<p>Duplicate presentation</p><a href="https://calendar.example/event">Open</a>',
                                subtype="html")
        sidebar = EmailMessage()
        sidebar.set_content('<p>Independent HTML detail</p><a href="https://info.example/details">Read</a>',
                            subtype="html")
        message.make_mixed()
        message.attach(sidebar)
        result = self.upload(message.as_bytes())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["fields"]["body"],
                         "Body in plain text\n\nIndependent HTML detail\nRead"
                         "\n\nhttps://calendar.example/event\nhttps://info.example/details")

    def test_related_parts_use_declared_root_and_ignore_inline_resources(self):
        message = EmailMessage()
        message["From"] = "sender@example.test"
        message.make_related()
        message.set_param("start", "<body@example.test>")
        resource = EmailMessage()
        resource.set_content("Resource https://resource.example/not-a-message")
        message.attach(resource)
        root = EmailMessage()
        root.set_content("<p>Selected root</p>", subtype="html")
        root["Content-ID"] = "<body@example.test>"
        message.attach(root)
        result = self.upload(message.as_bytes())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["fields"]["body"], "Selected root")
        message.set_param("start", "<missing@example.test>")
        self.assertEqual(self.upload(message.as_bytes()).json["error_key"], "upload.invalid_eml")

    def test_empty_and_attachment_only_eml_cannot_produce_a_review_receipt(self):
        message = EmailMessage()
        message["From"] = "sender@example.test"
        message["Subject"] = "No readable email"
        message.set_content("\n")
        for add_attachment in (False, True):
            if add_attachment:
                attached = EmailMessage()
                attached["From"] = "attached@example.test"
                attached.set_content("Attached email with https://attachment.example/path")
                message.add_attachment(attached, filename="forwarded.eml")
            with self.subTest(attachment=add_attachment):
                result = self.upload(message.as_bytes())
                self.assertEqual(result.status_code, 422)
                self.assertEqual(result.json["error_key"], "upload.eml_no_body")
                self.assertNotIn("review_ticket", result.json)
        self.assertEqual(self.fixture.history_count(), 0)

    def test_unsupported_misleading_and_malformed_uploads_are_rejected(self):
        cases = (
            (self.eml(), "message.pdf", "application/pdf", "eml", 415),
            (self.eml(), "message.eml", "image/png", "eml", 415),
            (b"%PDF-1.4\n", "message.eml", "message/rfc822", "eml", 422),
            (b"Subject: test\nmalformed", "message.eml", "message/rfc822", "eml", 422),
            (b"From: sender@example.test\nContent-Type: multipart/mixed; boundary=bad\n\ninvalid part", "message.eml", "message/rfc822", "eml", 422),
            (b"binary", "capture.png", "image/png", "screenshot", 422),
            (self.image("JPEG"), "capture.png", "image/png", "screenshot", 422),
            (self.image(), "capture.png", "image/jpeg", "screenshot", 415),
        )
        for raw, filename, mime, method, status in cases:
            with self.subTest(filename=filename, mime=mime):
                self.assertEqual(self.upload(raw, filename, mime, method).status_code, status)
        self.assertEqual(self.fixture.history_count(), 0)

    def test_byte_limits_dimensions_and_truncation(self):
        for method, size, filename, mime in (
            ("eml", email_upload.EML_LIMIT, "big.eml", "message/rfc822"),
            ("screenshot", email_upload.IMAGE_LIMIT, "big.png", "image/png"),
        ):
            self.assertEqual(self.upload(b"x" * (size + 1), filename, mime, method).status_code, 413)
            self.assertEqual(self.upload(b"x" * (size + 32768), filename, mime, method).status_code, 413)
        with patch.object(email_upload, "ocr_executable", return_value="tesseract"), patch.object(email_upload, "IMAGE_PIXELS", 100):
            response = self.upload(self.image(), "capture.png", "image/png", "screenshot")
            self.assertEqual(response.json["error_key"], "upload.image_dimensions")
        raw = b"From: sender@example.test\r\nSubject: " + b"a" * 501 + b"\r\n\r\n" + b"b" * 50001
        result = self.upload(raw).json
        self.assertEqual(result["truncated"], ["subject", "body"])
        self.assertEqual(len(result["fields"]["body"]), 50000)
