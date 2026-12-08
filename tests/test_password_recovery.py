import hashlib
import io
import os
import sqlite3
import unittest
from contextlib import closing, redirect_stdout
from urllib.parse import urlsplit
from unittest.mock import patch

import password_recovery
import test_guest_scan
from localization import CATALOGUE, PREFERENCE
from migrate_account_settings import migrate as migrate_settings
from migrate_admin_roles import migrate as migrate_admin
from test_auth import request_reset, submit_reset


class PasswordRecoveryTests(unittest.TestCase):
    alice = "alice@recovery.example.test"
    bob = "bob@recovery.example.test"
    old_password = "Recovery fixture passphrase 1"
    new_password = "Recovery fixture passphrase 2"

    @classmethod
    def setUpClass(cls):
        cls.loader = test_guest_scan.GuestScanTests
        cls.loader.setUpClass()
        cls.addClassCleanup(cls.loader.doClassCleanups)

    def setUp(self):
        self.fixture = self.loader("test_entry_link_and_guest_cookie_contains_opaque_token")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        migrate_settings(self.fixture.db_path)
        migrate_admin(self.fixture.db_path)
        self.app = self.fixture.app
        self.module = self.fixture.module
        self.alice_client = self.app.test_client()
        self.bob_client = self.app.test_client()
        for client, email in ((self.alice_client, self.alice), (self.bob_client, self.bob)):
            registered = client.post("/register", data={
                "username": email.split("@")[0], "email": email,
                "password": self.old_password, "confirm_password": self.old_password,
            })
            self.assertEqual(registered.location, "/login")
            self.sign_in(client, email, self.old_password)

    def sign_in(self, client, email, password):
        self.assertEqual(client.post("/login", data={"email": email, "password": password}).location, "/dashboard")

    def assert_revoked(self, client):
        self.assertEqual(client.get("/history").location, "/login")
        self.assertEqual(client.post("/analyze", json={}).status_code, 401)

    def test_mail_uses_configured_origin_and_tls_without_console_output(self):
        configuration = {
            "PHISHGUARD_RESET_ORIGIN": "https://recovery.example.test/",
            "PHISHGUARD_SMTP_HOST": "mail.example.test",
            "PHISHGUARD_SMTP_FROM": "recovery@example.test",
            "PHISHGUARD_SMTP_PORT": "465",
            "PHISHGUARD_SMTP_USERNAME": "",
            "PHISHGUARD_SMTP_PASSWORD": "",
        }
        with patch.dict(os.environ, configuration):
            delivery = password_recovery.RecoveryMail.from_environment()
        self.assertTrue(delivery is not None)
        received = []

        def send(message):
            received.append(message)
            return {}

        client = self.app.test_client()
        with patch.object(self.module, "reset_mail", delivery), patch.object(
            password_recovery.smtplib, "SMTP_SSL"
        ) as transport, redirect_stdout(io.StringIO()) as output:
            transport.return_value.__enter__.return_value.send_message.side_effect = send
            response = client.post("/forgot-password", data={"email": self.alice},
                                   base_url="https://workspace.example.test")
            self.assertTrue(response.location == "/forgot-password")
            self.assertEqual(len(received), 1)
            tls = transport.call_args.kwargs["context"]
            self.assertTrue(tls.check_hostname and tls.verify_mode == password_recovery.ssl.CERT_REQUIRED)
            self.assertTrue(not output.getvalue())
        url = urlsplit(received[0].get_content().strip().splitlines()[-1])
        self.assertTrue(url.hostname == "recovery.example.test" and
                        url.path == "/reset-password" and not url.query and len(url.fragment) == 43)
        page = client.get(url.path)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")
        self.assertTrue(url.fragment not in page.text and url.fragment not in response.text)
        completed = submit_reset(client, url.fragment,
                                 password=self.new_password, confirm_password=self.new_password)
        self.assertEqual(completed.request.path, "/login")
        self.assert_revoked(self.alice_client)
        self.assertEqual(self.bob_client.get("/history").status_code, 200)
        self.sign_in(client, self.alice, self.new_password)
        self.assertEqual(client.post("/logout").location, "/home")
        self.assert_revoked(client)

    def test_no_mail_configuration_reports_same_localized_error_without_issuing_token(self):
        with patch.object(self.module, "reset_mail", None):
            for language in ("en", "ar"):
                client = self.app.test_client()
                client.set_cookie(PREFERENCE, language)
                for email in (self.alice, "unknown@example.test"):
                    page = client.post("/forgot-password", data={"email": email}, follow_redirects=True)
                    self.assertIn(CATALOGUE["messages"]["auth.reset_unavailable"][language], page.text)
        with closing(self.fixture.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_reset_tokens").fetchone()[0], 0)

    def test_tls_failure_logs_only_a_fixed_message_and_discards_undelivered_token(self):
        configuration = {
            "PHISHGUARD_RESET_ORIGIN": "https://recovery.example.test",
            "PHISHGUARD_SMTP_HOST": "mail.example.test",
            "PHISHGUARD_SMTP_FROM": "recovery@example.test",
            "PHISHGUARD_SMTP_PORT": "465",
            "PHISHGUARD_SMTP_USERNAME": "",
            "PHISHGUARD_SMTP_PASSWORD": "",
        }
        with patch.dict(os.environ, configuration):
            delivery = password_recovery.RecoveryMail.from_environment()
        private_text = "sensitive test transport diagnostic"
        with patch.object(self.module, "reset_mail", delivery), patch.object(
            password_recovery.smtplib, "SMTP_SSL", side_effect=OSError(private_text)
        ), self.assertLogs(self.app.logger, "WARNING") as log:
            page = self.app.test_client().post("/forgot-password", data={"email": self.alice},
                                               follow_redirects=True)
        self.assertTrue(all(private_text not in item and self.alice not in item for item in log.output))
        self.assertIn("Password recovery email could not be delivered.", log.output[0])
        self.assertIn(CATALOGUE["messages"]["auth.reset_instructions"]["en"], page.text)
        with closing(self.fixture.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_reset_tokens").fetchone()[0], 0)

    def test_revocation_failure_rolls_back_recovery_and_keeps_token_usable(self):
        client = self.app.test_client()
        _, token = request_reset(self.module, client, self.alice)
        fields = {"password": self.new_password, "confirm_password": self.new_password}
        with patch.object(self.module, "revoke_sessions", side_effect=sqlite3.OperationalError):
            page = submit_reset(client, token, **fields)
        self.assertIn(CATALOGUE["messages"]["auth.access_unavailable"]["en"], page.text)
        self.assertEqual(self.alice_client.get("/history").status_code, 200)
        self.sign_in(self.app.test_client(), self.alice, self.old_password)
        with closing(self.fixture.connect()) as db:
            self.assertIsNone(db.execute("SELECT used_at FROM password_reset_tokens").fetchone()[0])
        success = submit_reset(client, token, **fields)
        self.assertEqual(success.request.path, "/login")
        self.assert_revoked(self.alice_client)

    def test_old_logged_token_no_longer_validates_on_new_recovery_endpoint(self):
        client = self.app.test_client()
        _, token = request_reset(self.module, client, self.alice)
        with closing(self.fixture.connect()) as db, db:
            db.execute("UPDATE password_reset_tokens SET token_hash = ?",
                       (hashlib.sha256(token.encode()).hexdigest(),))
        page = submit_reset(client, token, password=self.new_password, confirm_password=self.new_password)
        self.assertIn(CATALOGUE["messages"]["auth.reset_invalid"]["en"], page.text)
        self.assertEqual(self.alice_client.get("/history").status_code, 200)

    def test_operator_reset_prompts_privately_and_only_revokes_target(self):
        cli = self.app.cli.commands["reset-local-password"]
        with self.app.app_context(), patch.object(password_recovery.sys.stdin, "isatty", return_value=True), patch.object(
            password_recovery.click, "prompt", return_value=self.new_password
        ) as prompt, redirect_stdout(io.StringIO()) as output:
            cli.main(["--email", self.alice], standalone_mode=False)
        prompt.assert_called_once_with("New password", hide_input=True, confirmation_prompt=True)
        self.assertTrue(self.new_password not in output.getvalue())
        self.assert_revoked(self.alice_client)
        self.assertEqual(self.bob_client.get("/history").status_code, 200)
        self.sign_in(self.app.test_client(), self.alice, self.new_password)
