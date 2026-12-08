import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database
import guest_scan
import test_auth
from migrate_guest_scan import migrate
from migrate_guest_scan_allowance import VERSION, migrate as migrate_allowance


class GuestScanTests(unittest.TestCase):
    ADDRESS = "192.0.2.10"
    FORM = {
        "sender": "billing@example.test",
        "subject": "Urgent payment notice",
        "body": "Verify your account immediately using http://192.0.2.20/verify.",
    }
    DOMAIN = {
        "domain": "example.test", "domain_exists_format": True, "suspicious_domain": False,
        "dns_exists": False, "mx_exists": False, "mail_servers": [],
        "dns_status": "Fixture", "message": "Fixture",
    }

    @classmethod
    def setUpClass(cls):
        # Reuse the Phase 1 app loader, which replaces the SQLite connection before
        # app.py is imported. Guest requests open separate connections to the test file.
        loader = test_auth.AuthRegressionTests
        loader.setUpClass()
        cls.addClassCleanup(loader.doClassCleanups)
        cls.module, cls.app = loader.module, loader.app

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.db_path = Path(scratch.name) / "test.db"
        self.connections = []
        self.addCleanup(self.close_connections)
        self.enterContext(patch.object(database, "get_db_connection", self.connect))
        self.enterContext(patch.object(self.module, "get_db_connection", self.connect))
        self.enterContext(patch.object(self.module, "check_domain_basic", return_value=self.DOMAIN))
        self.enterContext(patch.object(guest_scan.time, "time", return_value=1_800_000_000))
        database.init_db()
        migrate(self.db_path)
        migrate_allowance(self.db_path)
        self.client = self.app.test_client()

    def connect(self):
        connection = sqlite3.connect(self.db_path, check_same_thread=False)
        self.connections.append(connection)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def close_connections(self):
        for connection in self.connections:
            connection.close()

    def open_scan(self, client=None, **options):
        client = client or self.client
        response = client.get(
            "/quick-scan", environ_overrides={"REMOTE_ADDR": self.ADDRESS}, **options,
        )
        match = re.search(r'name="csrf_token" value="([0-9a-f]+)"', response.text)
        return response, match.group(1) if match else None

    def submit(self, csrf, client=None, headers=None, **fields):
        data = self.FORM | fields
        if csrf is not None:
            data["csrf_token"] = csrf
        return (client or self.client).post(
            "/quick-scan", data=data, headers=headers,
            environ_overrides={"REMOTE_ADDR": self.ADDRESS},
        )

    def history_count(self):
        with closing(self.connect()) as connection:
            return connection.execute("SELECT COUNT(*) FROM analysis_history").fetchone()[0]

    def test_entry_link_and_guest_cookie_contains_opaque_token(self):
        self.assertIn('href="/quick-scan">Try 3 Free Analyses', self.client.get("/login").text)
        response, csrf = self.open_scan()
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(csrf)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        cookie = response.headers["Set-Cookie"]
        for attribute in ("HttpOnly", "SameSite=Lax", "Path=/quick-scan"):
            self.assertIn(attribute, cookie)
        token = self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan").value
        self.assertRegex(token, r"^[A-Za-z0-9_-]{43}$")
        with closing(self.connect()) as connection:
            row = connection.execute("SELECT * FROM guest_scan_claims").fetchone()
        self.assertEqual(row["token_hash"], guest_scan.token_hash(token))
        self.assertNotEqual(row["token_hash"], token)
        self.assertIsNone(row["claimed_at"])
        self.assertEqual(row["successful_scans"], 0)
        self.assert_remaining(response, 3)

    def test_https_and_deployment_secure_cookie_setting(self):
        browser = self.app.test_client()
        https, _ = self.open_scan(browser, base_url="https://localhost")
        self.assertIn("; Secure", https.headers["Set-Cookie"])
        with patch.dict(self.app.config, SESSION_COOKIE_SECURE=True):
            response, _ = self.open_scan(self.app.test_client())
            self.assertIn("; Secure", response.headers["Set-Cookie"])

    def assert_remaining(self, page, count):
        self.assertIn(f'data-guest-remaining="{count}"', page.text)
        self.assertEqual(page.text.count("data-available"), count)

    def test_first_valid_scan_uses_real_pipeline_and_renders_actual_score(self):
        _, csrf = self.open_scan()
        detector = self.module.predict_email
        with patch.object(self.module, "predict_email", wraps=detector) as predict:
            response = self.submit(csrf)
            predict.assert_called_once_with(self.FORM["subject"], self.FORM["body"])
        report = self.module.analyze_email_input(**{
            "sender_email": self.FORM["sender"], "subject": self.FORM["subject"], "body": self.FORM["body"],
        })
        result = report["trust_score"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(report["ml_result"]["model_used"], "Random Forest")
        self.assertIn('data-guest-state="result"', response.text)
        self.assert_remaining(response, 2)
        self.assertIn(f'{result["trust_score"]} / 100', response.text)
        self.assertIn(result["classification"], response.text)
        for reason in result["reasons"][:3]:
            self.assertIn(reason, response.text)
        for identifier in ("pgLiveScan", "pgSolarAssessment", "pgDownloadPDF", "aiChatInput"):
            self.assertNotIn(identifier, response.text)
        self.assertIn('data-buddy-topic="links"', response.text)
        for submitted in self.FORM.values():
            self.assertNotIn(submitted, response.text)
        self.assertEqual(self.history_count(), 0)

    def test_invalid_fields_leave_allowance_available(self):
        _, csrf = self.open_scan()
        for fields in (
            {"sender": "not-an-email"},
            {"body": "   "},
            {"subject": "x" * 501},
            {"body": "x" * 50001},
        ):
            with self.subTest(fields=tuple(fields)):
                rejected = self.submit(csrf, **fields)
                self.assertEqual(rejected.status_code, 400)
                self.assert_remaining(rejected, 3)
        self.assertEqual(self.submit(csrf).status_code, 200)

    def test_refresh_and_leaving_preserve_the_same_ready_pass(self):
        _, initial_csrf = self.open_scan()
        initial_cookie = self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan").value
        for _ in range(2):
            self.assertEqual(self.client.get("/").status_code, 200)
            response, csrf = self.open_scan()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(csrf, initial_csrf)
            self.assertEqual(self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan").value, initial_cookie)
        self.assertEqual(self.submit(initial_csrf).status_code, 200)

    def test_oversized_request_is_rejected_without_spending_pass(self):
        _, csrf = self.open_scan()
        response = self.submit(csrf, body="x" * guest_scan.FORM_BYTE_LIMIT)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.submit(csrf).status_code, 200)

    def test_three_results_are_visible_and_fourth_attempt_is_blocked(self):
        for left in (2, 1, 0):
            form, csrf = self.open_scan()
            self.assert_remaining(form, left + 1)
            result = self.submit(csrf)
            self.assertEqual(result.status_code, 200)
            self.assertIn('data-guest-state="result"', result.text)
            self.assertIn('id="guest-result-title"', result.text)
            self.assert_remaining(result, left)
            self.assertEqual("Analyze another email" in result.text, bool(left))
        for response in (self.submit(csrf), self.open_scan()[0]):
            self.assertEqual(response.status_code, 409)
            self.assertIn('data-guest-state="spent"', response.text)
            self.assert_remaining(response, 0)
            self.assertIn('used all 3 free analyses.', response.text)
            self.assertIn('href="/login"', response.text)
            self.assertIn('href="/register"', response.text)
            self.assertNotIn('name="csrf_token"', response.text)

    def test_home_entry_distinguishes_spent_pass_and_new_browser_from_rate_limit(self):
        self.assertIn('href="/analyzer"', self.client.get("/").text)
        ready, csrf = self.open_scan()
        self.assertEqual(ready.status_code, 200)
        self.assertIn('data-guest-state="ready"', ready.text)
        self.assertIn('No account is needed for these 3 free text-based analyses.', ready.text)
        self.assertIn('does not save the submitted email', ready.text)
        dns_details = re.search(r'<details class="guest-help">(.*?)</details>', ready.text, re.S)
        self.assertIsNotNone(dns_details)
        self.assertIn("Domain Name System", dns_details[1])
        self.assertNotIn("Domain Name System", ready.text[:dns_details.start()])
        for _ in range(3):
            self.assertEqual(self.submit(csrf).status_code, 200)
            self.client.get("/")
            spent, csrf = self.open_scan()
        self.assertEqual(spent.status_code, 409)
        self.assertIn("used all 3 free analyses.", spent.text)
        self.assertNotIn('class="auth-form guest-form"', spent.text)

        fresh, _ = self.open_scan(self.app.test_client())
        self.assertEqual(fresh.status_code, 200)
        self.assertIn('data-guest-state="ready"', fresh.text)
        with patch.dict(self.app.config, GUEST_ISSUE_LIMIT=2):
            limited, _ = self.open_scan(self.app.test_client())
        self.assertEqual(limited.status_code, 429)
        self.assertIn('data-guest-state="issue_limit"', limited.text)
        self.assertNotIn('data-guest-state="spent"', limited.text)

    def test_parallel_requests_cannot_both_take_the_last_scan(self):
        for _ in range(2):
            _, csrf = self.open_scan()
            self.assertEqual(self.submit(csrf).status_code, 200)
        _, csrf = self.open_scan()
        original = self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan").value
        other = self.app.test_client()
        other.set_cookie(guest_scan.COOKIE_NAME, original, path="/quick-scan")
        entered = threading.Event()
        resume = threading.Event()

        def pause_prediction(subject, body):
            entered.set()
            if not resume.wait(timeout=10):
                raise RuntimeError("Test did not release the detector.")
            return real_prediction(subject, body)

        real_prediction = self.module.predict_email
        with patch.object(self.module, "predict_email", side_effect=pause_prediction) as predict:
            with ThreadPoolExecutor(max_workers=1) as pool:
                first = pool.submit(self.submit, csrf)
                try:
                    self.assertTrue(entered.wait(timeout=10))
                    blocked = self.submit(csrf, client=other)
                    self.assertEqual(blocked.status_code, 409)
                    self.assertIn('data-guest-state="in_progress"', blocked.text)
                    self.assertIn('data-guest-state="in_progress"', self.open_scan(other)[0].text)
                    with closing(self.connect()) as connection:
                        self.assertEqual(connection.execute("SELECT successful_scans FROM guest_scan_claims").fetchone()[0], 2)
                finally:
                    resume.set()
                final_result = first.result(timeout=10)
                self.assertEqual(final_result.status_code, 200)
                self.assert_remaining(final_result, 0)
            self.assertEqual(predict.call_count, 1)
        self.assertEqual(self.submit(csrf, client=other).status_code, 409)
        self.assert_remaining(self.open_scan()[0], 0)

    def test_missing_malformed_unknown_and_expired_passes_are_denied(self):
        self.assertEqual(self.submit("0" * 64).status_code, 403)
        for raw in ("bad:<token>", "A" * 43):
            with self.subTest(raw=raw):
                self.client.set_cookie(guest_scan.COOKIE_NAME, raw, path="/quick-scan")
                response, csrf = self.open_scan()
                self.assertEqual(response.status_code, 403)
                self.assertIsNone(csrf)
                self.assertNotIn("Set-Cookie", response.headers)
                self.assertEqual(self.submit("0" * 64).status_code, 403)
        self.client.delete_cookie(guest_scan.COOKIE_NAME, path="/quick-scan")
        _, csrf = self.open_scan()
        with patch.object(guest_scan.time, "time", return_value=time.time() + guest_scan.TOKEN_TTL):
            self.assertEqual(self.open_scan()[0].status_code, 403)
            self.assertEqual(self.submit(csrf).status_code, 403)

    def test_csrf_rejects_missing_wrong_cross_origin_and_other_pass(self):
        _, csrf = self.open_scan()
        _, other_csrf = self.open_scan(self.app.test_client())
        for candidate, headers in (
            (None, None), ("0" * 64, None), (other_csrf, None),
            (csrf, {"Origin": "https://unrelated.example"}),
            (csrf, {"Origin": "null"}),
            (csrf, {"Sec-Fetch-Site": "cross-site"}),
        ):
            with self.subTest(headers=headers):
                response = self.submit(candidate, headers=headers)
                self.assertEqual(response.status_code, 403)
                self.assertIn('data-guest-state="csrf"', response.text)
        self.assertEqual(self.submit(csrf, headers={"Origin": "http://localhost"}).status_code, 200)

    def test_issuance_and_attempt_limits_send_retry_after(self):
        with patch.dict(self.app.config, GUEST_ISSUE_LIMIT=1, GUEST_ATTEMPT_LIMIT=1):
            _, csrf = self.open_scan()
            self.assertEqual(self.open_scan()[0].status_code, 200)
            limit, _ = self.open_scan(self.app.test_client())
            self.assertEqual(limit.status_code, 429)
            self.assertGreater(int(limit.headers["Retry-After"]), 0)
            self.assertNotIn("Set-Cookie", limit.headers)
            self.assertEqual(self.submit(csrf, body="").status_code, 400)
            blocked = self.submit(csrf)
            self.assertEqual(blocked.status_code, 429)
            self.assertIn('data-guest-state="attempt_limit"', blocked.text)
            self.assertGreater(int(blocked.headers["Retry-After"]), 0)
            with patch.object(guest_scan.time, "time", return_value=time.time() + 60):
                self.assertEqual(self.submit(csrf).status_code, 200)

    def test_global_work_limit_does_not_spend_denied_pass(self):
        other = self.app.test_client()
        _, first_csrf = self.open_scan()
        _, second_csrf = self.open_scan(other)
        with patch.dict(self.app.config, GUEST_WORK_LIMIT=1):
            self.assertEqual(self.submit(first_csrf).status_code, 200)
            deny = self.submit(second_csrf, client=other)
            self.assertEqual(deny.status_code, 429)
            self.assertIn('data-guest-state="work_limit"', deny.text)
            with patch.object(guest_scan.time, "time", return_value=time.time() + 60):
                self.assertEqual(self.submit(second_csrf, client=other).status_code, 200)

    def test_failed_scan_keeps_pass_ready_and_does_not_log_email(self):
        _, csrf = self.open_scan()
        private = "private synthetic email contents"
        with patch.object(self.module, "predict_email", side_effect=RuntimeError(private)):
            with self.assertLogs(self.app.logger, level="WARNING") as logs:
                response = self.submit(csrf, body=private)
        self.assertEqual(response.status_code, 503)
        self.assertIn('data-guest-state="failed"', response.text)
        self.assertNotIn(private, response.text + "\n".join(logs.output))
        self.assertIn('class="auth-form guest-form"', response.text)
        self.assertEqual(self.open_scan()[1], csrf)
        self.assert_remaining(response, 3)
        self.assertEqual(self.submit(csrf).status_code, 200)
        with patch.object(self.module, "predict_email") as model:
            replay = self.submit(csrf)
            self.assertEqual(replay.status_code, 409)
            self.assertIn('data-guest-state="stale"', replay.text)
            self.assert_remaining(replay, 2)
            model.assert_not_called()
        self.assertEqual(self.history_count(), 0)

    def test_result_render_failure_leaves_pass_ready(self):
        _, csrf = self.open_scan()
        original_render = guest_scan.render_template

        def render_without_result(template, **values):
            if values.get("state") == "result":
                raise RuntimeError("Synthetic render error")
            return original_render(template, **values)

        with patch.object(guest_scan, "render_template", side_effect=render_without_result):
            with self.assertLogs(self.app.logger, level="WARNING"):
                response = self.submit(csrf)
        self.assertEqual(response.status_code, 503)
        self.assertIn('data-guest-state="failed"', response.text)
        self.assertEqual(self.open_scan()[1], csrf)
        self.assertEqual(self.submit(csrf).status_code, 200)

    def test_failed_scan_still_counts_toward_the_work_limit(self):
        _, csrf = self.open_scan()
        with patch.dict(self.app.config, GUEST_WORK_LIMIT=1):
            with patch.object(self.module, "predict_email", side_effect=RuntimeError):
                with self.assertLogs(self.app.logger, level="WARNING"):
                    self.assertEqual(self.submit(csrf).status_code, 503)
            self.assertEqual(self.open_scan()[1], csrf)
            self.assertIn('data-guest-state="work_limit"', self.submit(csrf).text)
            with patch.object(guest_scan.time, "time", return_value=time.time() + 60):
                self.assertEqual(self.submit(csrf).status_code, 200)

    def test_expired_reservation_cannot_consume_a_new_attempt(self):
        self.open_scan()
        token = self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan").value
        digest = guest_scan.token_hash(token)
        now = int(time.time())
        with self.app.app_context():
            status, used, _, older = guest_scan.reserve_pass(digest, "synthetic-peer", True, now, 0)
            self.assertEqual(status, "reserved")
            with patch.object(guest_scan.time, "time", return_value=now + guest_scan.RESERVATION_TTL):
                self.assertEqual(self.open_scan()[0].status_code, 200)
                status, current_used, _, current = guest_scan.reserve_pass(
                    digest, "synthetic-peer", True, int(time.time()), 0,
                )
                self.assertEqual(status, "reserved")
                self.assertNotEqual(older, current)
                self.assertFalse(guest_scan.finish_pass(digest, older, used, success=True))
                self.assertEqual(self.open_scan()[0].status_code, 409)
                self.assertTrue(guest_scan.finish_pass(digest, current, current_used, success=True))
        ready, _ = self.open_scan()
        self.assertEqual(ready.status_code, 200)
        self.assert_remaining(ready, 2)

    def test_help_is_static_and_does_not_trigger_ollama(self):
        with patch.object(self.module, "ask_ai") as chat, patch.object(self.module, "predict_email") as model:
            page, _ = self.open_scan()
            self.assertRegex(page.text, r"<summary>.*Quick Scan help.*</summary>")
            self.assertIn("What should I paste?", page.text)
            self.assertIn("What do the results mean?", page.text)
            self.assertIn("Why check senders and links?", page.text)
            self.assertIn("How do I use the full workspace?", page.text)
            chat.assert_not_called()
            model.assert_not_called()
        with closing(self.connect()) as connection:
            self.assertIsNone(connection.execute("SELECT claimed_at FROM guest_scan_claims").fetchone()[0])

    def test_authenticated_user_redirects_and_retains_original_analysis(self):
        password = "Test-passphrase-123"
        self.client.post("/register", data={
            "username": "student", "email": "student@example.test",
            "password": password, "confirm_password": password,
        })
        self.assertEqual(self.client.post("/login", data={
            "email": "student@example.test", "password": password,
        }).status_code, 302)
        for response in (self.client.get("/quick-scan"), self.client.post("/quick-scan")):
            self.assertEqual((response.status_code, response.location), (303, "/workspace/analyzer"))
        response = self.client.post("/analyze", headers=test_auth.analysis_headers(self.client), json=self.FORM)
        self.assertEqual(response.status_code, 200)
        expected = self.module.analyze_email_input(
            self.FORM["sender"], self.FORM["subject"], self.FORM["body"],
        )
        self.assertEqual(response.json, expected)
        self.assertEqual(self.history_count(), 1)

    def test_login_and_logout_keep_the_same_partly_used_pass(self):
        _, csrf = self.open_scan()
        self.assert_remaining(self.submit(csrf), 2)
        cookie = self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan")
        password = "Test-passphrase-123"
        identity = {"email": "student@example.test", "password": password}
        self.client.post("/register", data=identity | {
            "username": "student", "confirm_password": password,
        })
        for _ in range(2):
            self.assertEqual(self.client.post("/login", data=identity).status_code, 302)
            self.assertEqual(self.open_scan()[0].location, "/workspace/analyzer")
            self.assertEqual(self.client.post("/logout").status_code, 302)
            self.assertEqual(self.client.get("/analyzer").location, "/quick-scan")
            ready, _ = self.open_scan()
            self.assert_remaining(ready, 2)
            self.assertEqual(self.client.get_cookie(guest_scan.COOKIE_NAME, path="/quick-scan"), cookie)
        self.assertEqual(self.history_count(), 0)

    def test_allowance_migration_preserves_legacy_passes_and_is_safe_to_rerun(self):
        self.db_path = self.db_path.with_name("legacy.db")
        database.init_db()
        migrate(self.db_path)
        now = int(time.time())
        spent_token, unused_token = "A" * 43, "B" * 43
        records = [
            (guest_scan.token_hash(spent_token), now + 600, now - 60),
            (guest_scan.token_hash(unused_token), now + 1200, None),
        ]
        with closing(self.connect()) as connection, connection:
            connection.executemany("INSERT INTO guest_scan_claims VALUES (?, ?, ?)", records)
        migrate_allowance(self.db_path)
        self.client.set_cookie(guest_scan.COOKIE_NAME, spent_token, path="/quick-scan")
        ready, csrf = self.open_scan()
        self.assert_remaining(ready, 2)
        self.assert_remaining(self.submit(csrf), 1)
        migrate_allowance(self.db_path)
        self.assert_remaining(self.open_scan()[0], 1)
        self.client.set_cookie(guest_scan.COOKIE_NAME, unused_token, path="/quick-scan")
        self.assert_remaining(self.open_scan()[0], 3)
        with closing(self.connect()) as connection:
            for record, expected in zip(records, (2, 0)):
                row = connection.execute("SELECT * FROM guest_scan_claims WHERE token_hash = ?", (record[0],)).fetchone()
                self.assertEqual(tuple(row), record + (expected,))
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM phishguard_schema_migrations WHERE version = ?", (VERSION,)
            ).fetchone()[0], 1)

    def test_missing_migration_does_not_create_guest_tables_or_break_login(self):
        with closing(self.connect()) as connection, connection:
            connection.execute("DROP TABLE guest_scan_claims")
        with self.assertLogs(self.app.logger, level="WARNING"):
            self.assertEqual(self.open_scan()[0].status_code, 503)
        self.assertEqual(self.client.get("/login").status_code, 200)
        with closing(self.connect()) as connection:
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_schema WHERE name = 'guest_scan_claims'"
            ).fetchone())

    def test_migration_reapplies_on_copy_without_rewriting_existing_rows(self):
        self.client.post("/register", data={
            "username": "student", "email": "student@example.test",
            "password": "Test-passphrase-123", "confirm_password": "Test-passphrase-123",
        })
        with closing(self.connect()) as connection:
            before = [tuple(row) for row in connection.execute("SELECT * FROM users")]
        copy = self.db_path.with_name("test-copy.db")
        shutil.copyfile(self.db_path, copy)
        migrate(copy)
        with closing(sqlite3.connect(copy)) as connection:
            self.assertEqual(connection.execute("SELECT * FROM users").fetchall(), before)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM phishguard_schema_migrations WHERE version = '001_guest_scan'"
            ).fetchone()[0], 1)
