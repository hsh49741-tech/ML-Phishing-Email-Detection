import unittest
from contextlib import closing
from html import unescape
from string import Formatter
from unittest.mock import patch

import test_guest_scan
from test_auth import analysis_headers, request_reset, submit_reset
from localization import CATALOGUE, PREFERENCE
from migrate_account_settings import migrate
from migrate_admin_roles import migrate as migrate_admin


class LocalizationTests(unittest.TestCase):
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
        self.client = self.fixture.client

    def choose(self, language, client=None):
        (client or self.client).set_cookie(PREFERENCE, language)

    def assert_message(self, response, key, language):
        text = CATALOGUE["messages"][key][language]
        self.assertIn(text, unescape(response.text))

    def test_catalogue_has_both_translations_and_matching_placeholders(self):
        formatter = Formatter()
        for key, pair in CATALOGUE["messages"].items():
            with self.subTest(key=key):
                self.assertEqual(set(pair), {"en", "ar"})
                self.assertTrue(all(pair.values()))
                fields = lambda text: {name for _, name, _, _ in formatter.parse(text) if name}
                self.assertEqual(fields(pair["en"]), fields(pair["ar"]))
        for aliases in CATALOGUE["terms"].values():
            self.assertTrue(set(aliases.values()) <= CATALOGUE["messages"].keys())

    def test_english_default_arabic_preference_and_invalid_cookie(self):
        for cookie, lang, direction in (
            (None, "en", "ltr"), ("ar", "ar", "rtl"),
            ("fr", "en", "ltr"), ("en", "en", "ltr"),
        ):
            if cookie:
                self.choose(cookie)
            for path, key in (
                ("/login", "auth.sign_in"),
                ("/register", "auth.create"),
                ("/forgot-password", "auth.forgot"),
            ):
                with self.subTest(cookie=cookie, path=path):
                    page = self.client.get(path, headers={"Accept-Language": "ar"})
                    self.assertIn(f'<html lang="{lang}" dir="{direction}">', page.text)
                    self.assert_message(page, key, lang)

    def test_guest_language_changes_neither_token_nor_quota(self):
        for language in ("en", "ar"):
            with self.subTest(language=language):
                client = self.app.test_client()
                self.choose(language, client)
                page, csrf = self.fixture.open_scan(client)
                self.assert_message(page, "guest.help", language)
                token = client.get_cookie("phishguard_guest", path="/quick-scan").value

                result = self.fixture.submit(csrf, client, body="   ")
                self.assertEqual(result.status_code, 400)
                self.assert_message(result, "guest.body_required", language)
                result = self.fixture.submit(csrf, client)
                self.assertEqual(result.status_code, 200)
                self.assert_message(result, "guest.results", language)

                other = "ar" if language == "en" else "en"
                self.choose(other, client)
                for remaining in (1, 0):
                    ready, next_csrf = self.fixture.open_scan(client)
                    self.assertEqual(ready.status_code, 200)
                    next_result = self.fixture.submit(next_csrf, client)
                    self.assertEqual(next_result.status_code, 200)
                    expected_count = CATALOGUE["messages"]["guest.remaining"][other].format(
                        remaining=remaining, total=3,
                    )
                    self.assertIn(expected_count, next_result.text)
                spent, _ = self.fixture.open_scan(client)
                self.assertEqual(spent.status_code, 409)
                self.assert_message(spent, "guest.spent_short", other)
                self.assert_message(spent, "guest.intro_spent", other)
                self.assertEqual(client.get_cookie("phishguard_guest", path="/quick-scan").value, token)
                self.assertEqual(self.fixture.submit(csrf, client).status_code, 409)
                self.assertEqual(self.fixture.history_count(), 0)

    def test_localized_authentication_and_password_reset(self):
        migrate(self.fixture.db_path)
        migrate_admin(self.fixture.db_path)
        for language in ("en", "ar"):
            with self.subTest(language=language):
                client = self.app.test_client()
                self.choose(language, client)
                email = f"student-{language}@example.test"
                password = "Test-passphrase-123"
                new_password = "New-test-passphrase-456"
                created = client.post("/register", data={
                    "username": f"student-{language}", "email": email,
                    "password": password, "confirm_password": password,
                }, follow_redirects=True)
                self.assert_message(created, "auth.created", language)
                sent, reset_token = request_reset(self.fixture.module, client, email)
                self.assert_message(sent, "auth.reset_instructions", language)
                reset = client.get("/reset-password")
                self.assert_message(reset, "auth.reset_heading", language)
                changed = submit_reset(client, reset_token, password=new_password,
                                       confirm_password=new_password)
                self.assert_message(changed, "auth.reset_updated", language)
                logged_in = client.post("/login", data={"email": email, "password": new_password})
                self.assertEqual(logged_in.location, "/dashboard")
                self.assert_message(client.get("/workspace/analyzer"), "workspace.analyzer", language)
                self.assert_message(
                    client.post("/logout", follow_redirects=True), "public.headline", language
                )

    def test_model_results_are_language_independent_and_history_is_owner_scoped(self):
        data = self.fixture.FORM | {
            "subject": "Analysis sample: اختبار",
            "body": self.fixture.FORM["body"] + " النص الأصلي",
        }
        reports = {}
        for language, count in [("en", 2), ("ar", 1)]:
            client = self.app.test_client()
            self.choose(language, client)
            email = f"account-{language}@example.test"
            password = "Test-account-456"
            client.post("/register", data={
                "username": f"account-{language}", "email": email,
                "password": password, "confirm_password": password,
            })
            client.post("/login", data={"email": email, "password": password})
            detector = self.fixture.module.predict_email
            headers = analysis_headers(client)
            with patch.object(self.fixture.module, "predict_email", wraps=detector) as predict:
                for _ in range(count):
                    response = client.post("/analyze", headers=headers, json=data)
                    self.assertEqual(response.status_code, 200)
                predict.assert_called_with(data["subject"], data["body"])
            reports[language] = response.json
            page = client.get("/history")
            expected = CATALOGUE["messages"]["history.total"][language].format(count=count)
            self.assertIn(expected, page.text)
            classification = reports[language]["trust_score"]["classification"]
            key = CATALOGUE["terms"]["classification"][classification]
            self.assert_message(page, key, language)

        self.assertAlmostEqual(
            reports["en"]["ml_result"].pop("phishing_probability"),
            reports["ar"]["ml_result"].pop("phishing_probability"),
        )
        self.assertEqual(reports["en"], reports["ar"])
        with closing(self.fixture.connect()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM analysis_history").fetchone()[0], 3)
            self.assertEqual(
                {row[0] for row in connection.execute("SELECT risk_level FROM analysis_history")},
                {reports["en"]["trust_score"]["classification"]},
            )

    def test_localized_assistant_failure_keeps_actual_reply_unchanged(self):
        self.choose("ar")
        credentials = {"email": "chat-student@example.test", "password": "Test-passphrase-123"}
        self.client.post("/register", data={
            **credentials, "username": "chat-student", "confirm_password": credentials["password"],
        })
        self.assertEqual(self.client.post("/login", data=credentials).location, "/dashboard")
        unavailable = self.fixture.module.AI_UNAVAILABLE_REPLY
        with patch.object(self.fixture.module, "ask_ai", return_value=unavailable):
            response = self.client.post("/chat", json={"message": "هل الرسالة آمنة؟"})
        self.assertEqual(response.json["reply"], CATALOGUE["messages"]["chat.unavailable"]["ar"])
        reply = "Please verify the sender. تحقّق من المرسل."
        with patch.object(self.fixture.module, "ask_ai", return_value=reply):
            response = self.client.post("/chat", json={"message": "هل الرسالة آمنة؟"})
        self.assertEqual(response.json, {"reply": reply})
