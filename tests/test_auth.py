import importlib.util
import re
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import database
from localization import CATALOGUE
from password_recovery import reset_token_digest
from werkzeug.security import check_password_hash


def analysis_headers(client):
    page = client.get("/workspace/analyzer")
    token = re.search(r'<meta name="pg-analysis-csrf" content="([^"]+)">', page.text)[1]
    return {"X-CSRF-Token": token}


def request_reset(module, client, email):
    delivered = []

    def send(_recipient, _path, token, _subject, _instructions):
        delivered.append(token)
        return True

    with patch.object(module, "reset_mail", SimpleNamespace(send=send)):
        response = client.post("/forgot-password", data={"email": email}, follow_redirects=True)
    return response, delivered[0] if delivered else None


def submit_reset(client, token, **fields):
    return client.post("/reset-password", data=fields | {"reset_token": token}, follow_redirects=True)


class AuthRegressionTests(unittest.TestCase):
    EMAIL = "student@example.test"
    PASSWORD = "Example-passphrase-123"
    NEW_PASSWORD = "Replacement-passphrase-456"

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "phishguard_auth_test_app", Path(__file__).resolve().parents[1] / "app.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        with (
            closing(cls.new_database()) as connection,
            patch.dict("os.environ", {"PHISHGUARD_SECRET_KEY": "auth-regression-only"}),
            patch.object(database, "get_db_connection", cls.get_test_database),
        ):
            cls.connection = connection
            spec.loader.exec_module(module)
        cls.module = module
        cls.app = module.app
        cls.app.config.update(TESTING=True)

    @staticmethod
    def new_database():
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @classmethod
    def get_test_database(cls):
        return cls.connection

    def setUp(self):
        type(self).connection = self.new_database()
        self.addCleanup(self.connection.close)
        with patch.object(database, "get_db_connection", self.get_test_database):
            database.init_db()
        migrations = Path(__file__).resolve().parents[1] / "migrations"
        for migration in sorted(migrations.glob("00[1-3]_*.sql")):
            self.connection.executescript(migration.read_text(encoding="utf-8"))
        self.client = self.app.test_client()

    def register(self, client=None, **overrides):
        fields = {
            "username": "student",
            "email": self.EMAIL,
            "password": self.PASSWORD,
            "confirm_password": self.PASSWORD,
        }
        fields.update(overrides)
        return (client or self.client).post("/register", data=fields)

    def login(self, client=None, email=None, password=None):
        return (client or self.client).post("/login", data={
            "email": self.EMAIL if email is None else email,
            "password": self.PASSWORD if password is None else password,
        })

    def create_account(self, client=None):
        response = self.register(client)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        return response

    def request_reset(self, email=None, client=None):
        return request_reset(self.module, client or self.client, self.EMAIL if email is None else email)

    def test_public_pages_render_and_link_to_existing_routes(self):
        for path, form_action in (
            ("/login", "/login"),
            ("/register", "/register"),
            ("/forgot-password", "/forgot-password"),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(f'action="{form_action}"', response.text)
        login_page = self.client.get("/login").text
        self.assertIn('href="/forgot-password"', login_page)
        self.assertIn('href="/register"', login_page)
        self.assertIn('href="/login"', self.client.get("/register").text)

    def test_registration_preserves_redirect_message_and_password_hash(self):
        response = self.create_account()
        self.assertIn("Account created! Please log in.", self.client.get(response.location).text)
        row = self.connection.execute(
            "SELECT username, email, password_hash FROM users WHERE email = ?", (self.EMAIL,)
        ).fetchone()
        self.assertEqual(row["username"], "student")
        self.assertNotEqual(row["password_hash"], self.PASSWORD)
        self.assertTrue(check_password_hash(row["password_hash"], self.PASSWORD))

    def test_registration_validation_messages_are_unchanged(self):
        invalid_cases = (
            ({"username": "ab"}, "Username must be 3–40 characters."),
            ({"email": "invalid"}, "Enter a valid email address."),
            ({"password": "short", "confirm_password": "short"},
             "Password must contain at least 12 characters."),
            ({"confirm_password": "different"}, "Passwords do not match."),
        )
        for fields, message in invalid_cases:
            with self.subTest(fields=tuple(fields)):
                response = self.register(**fields)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.text)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

    def test_duplicate_registration_still_returns_the_original_message(self):
        self.create_account()
        for fields in ({"email": "other@example.test"}, {"username": "other"}):
            with self.subTest(fields=tuple(fields)):
                response = self.register(**fields)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Username or email already exists.", response.text)

    def test_login_normalizes_email_and_replaces_previous_session(self):
        self.create_account()
        with self.client.session_transaction() as session:
            session["old_marker"] = True
        response = self.login(email=" STUDENT@EXAMPLE.TEST ")
        self.assertEqual((response.status_code, response.location), (302, "/dashboard"))
        with self.client.session_transaction() as session:
            self.assertEqual(session["username"], "student")
            self.assertIn("user_id", session)
            self.assertNotIn("old_marker", session)
        for path in ("/login", "/register"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).location, "/dashboard")
        workspace = self.client.get("/workspace/analyzer")
        self.assertEqual(workspace.status_code, 200)
        self.assertIn('id="pgAnalyzer"', workspace.text)
        self.assertIn('id="results"', workspace.text)
        self.assertIn('id="pgSolarAssessment"', workspace.text)

    def test_chat_keeps_context_guidance_separate_from_the_natural_question(self):
        self.create_account()
        self.login()
        for language in ("en", "ar"):
            self.client.set_cookie("phishguard_language", language)
            question = CATALOGUE["messages"]["chat.quick"][language]
            for assessment, guide in (({}, "chat.locked_prompt"), ({"trust_score": 89}, "chat.full_prompt")):
                with self.subTest(language=language, guide=guide), patch.object(self.module, "ask_ai", return_value="Fixture reply") as ask:
                    response = self.client.post("/chat", json={
                        "message": question, "analysis": {"suspicious_phrases": [], **assessment},
                        "explain_report": True,
                    })
                self.assertEqual(response.json, {"reply": "Fixture reply"})
                self.assertIn("User question: " + question, ask.call_args.args[0])
                self.assertIn(CATALOGUE["messages"][guide][language], ask.call_args.args[0])
                self.assertIn("Do not invent missing evidence.", ask.call_args.args[0])

    def test_invalid_credentials_do_not_create_a_session(self):
        self.create_account()
        for email, password in (
            (self.EMAIL, "incorrect"),
            ("unknown@example.test", self.PASSWORD),
            ("", ""),
        ):
            with self.subTest(email=email):
                response = self.login(email=email, password=password)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Invalid email or password.", response.text)
                with self.client.session_transaction() as session:
                    self.assertNotIn("user_id", session)

    def test_protected_routes_reject_anonymous_requests(self):
        for path in ("/workspace/analyzer", "/history"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual((response.status_code, response.location), (302, "/login"))
        for path in ("/analyze", "/chat"):
            with self.subTest(path=path):
                response = self.client.post(path, json={})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json, {"error": "Please log in first."})

    def test_logout_clears_authentication_and_allows_login_again(self):
        self.create_account()
        self.login()
        response = self.client.post("/logout")
        self.assertEqual((response.status_code, response.location), (302, "/home"))
        self.assertIn('data-pg-home', self.client.get(response.location).text)
        self.assertEqual(self.client.get("/history").location, "/login")
        self.assertEqual(self.client.post("/analyze", json={}).status_code, 401)
        self.assertEqual(self.login().location, "/dashboard")

    def test_reset_request_keeps_the_same_message_for_unknown_email(self):
        self.create_account()
        known, token = self.request_reset()
        unknown, unknown_token = self.request_reset("unknown@example.test")
        message = "If this email is registered and delivery is available, you’ll receive a password reset email."
        self.assertIn(message, known.text)
        self.assertIn(message, unknown.text)
        self.assertTrue(token is not None and unknown_token is None)
        row = self.connection.execute("SELECT token_hash FROM password_reset_tokens").fetchone()
        self.assertTrue(row["token_hash"] == reset_token_digest(token))

    def test_invalid_or_expired_reset_links_are_rejected(self):
        self.create_account()
        invalid = submit_reset(self.client, "invalid")
        self.assertIn("This password reset link is invalid or expired.", invalid.text)
        _, token = self.request_reset()
        with self.connection:
            self.connection.execute(
                "UPDATE password_reset_tokens SET expires_at = '2000-01-01T00:00:00+00:00'"
            )
        expired = submit_reset(self.client, token)
        self.assertIn("This password reset link has expired.", expired.text)

    def test_reset_validates_updates_password_and_rejects_reuse(self):
        self.create_account()
        _, token = self.request_reset()
        form = self.client.get("/reset-password")
        self.assertEqual(form.status_code, 200)
        self.assertIn('name="confirm_password"', form.text)
        for password, confirmation, message in (
            ("short", "short", "Password must be at least 12 characters."),
            (self.NEW_PASSWORD, "different", "Passwords do not match."),
        ):
            with self.subTest(message=message):
                response = submit_reset(self.client, token, password=password, confirm_password=confirmation)
                self.assertTrue(message in response.text)
        response = submit_reset(self.client, token, password=self.NEW_PASSWORD,
                                confirm_password=self.NEW_PASSWORD)
        self.assertEqual(response.request.path, "/login")
        self.assertIn("Password updated successfully! Please log in.", response.text)
        reused = submit_reset(self.client, token)
        self.assertIn("This password reset link has already been used.", reused.text)
        self.assertIn("Invalid email or password.", self.login().text)
        self.assertEqual(self.login(password=self.NEW_PASSWORD).location, "/dashboard")

    def test_authenticated_analysis_keeps_model_and_history_owner_contract(self):
        self.create_account()
        self.login()
        other = self.app.test_client()
        self.assertEqual(
            self.register(other, username="other", email="other@example.test").status_code,
            302,
        )
        self.login(other, email="other@example.test")
        # Keep the model, scoring and persistence real; make external DNS deterministic.
        domain = {
            "domain": "example.test", "domain_exists_format": True,
            "suspicious_domain": False, "dns_exists": False, "mx_exists": False,
            "mail_servers": [], "dns_status": "Fixture", "message": "Fixture",
        }
        with patch.object(self.module, "check_domain_basic", return_value=domain):
            response = self.client.post("/analyze", headers=analysis_headers(self.client), json={
                "sender": "library@example.test",
                "subject": "Library hours",
                "body": "The study room closes at 5 PM.",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json), {
            "email_valid", "domain", "content", "urls", "ml_result", "trust_score",
        })
        self.assertEqual(response.json["ml_result"]["model_used"], "Random Forest")
        self.assertGreaterEqual(response.json["trust_score"]["trust_score"], 0)
        self.assertLessEqual(response.json["trust_score"]["trust_score"], 100)
        self.assertIn("Total analyses: 1", self.client.get("/history").text)
        self.assertIn("No analysis history yet.", other.get("/history").text)
