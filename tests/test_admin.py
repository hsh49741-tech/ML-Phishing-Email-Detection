import re
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import test_account
from admin import PAGE_SIZE
from manage_admin import change_role
from migrate_admin_roles import migrate


class AdminTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.loader = test_account.AccountTests
        cls.loader.setUpClass()
        cls.addClassCleanup(cls.loader.doClassCleanups)

    def setUp(self):
        self.accounts = self.loader("test_profile_uses_database_identity_and_only_owner_history")
        self.addCleanup(self.accounts.doCleanups)
        self.accounts.setUp()
        self.fixture = self.accounts.fixture
        self.app = self.accounts.app
        self.client = self.accounts.client
        migrate(self.fixture.db_path)

    def role_change(self, username, action="promote", confirm=None):
        return change_role(
            self.fixture.db_path, username, action,
            confirm=confirm or (lambda _: action + " " + username), output=lambda _: None,
        )

    def setup_users(self):
        self.alice = self.accounts.register(self.client, self.accounts.ALICE)
        self.other = self.app.test_client()
        self.bob = self.accounts.register(self.other, self.accounts.BOB)
        self.assertTrue(self.role_change("alice"))
        self.assertEqual(self.accounts.sign_in().location, "/dashboard")
        self.assertEqual(self.accounts.sign_in(self.accounts.BOB, self.other).location, "/dashboard")

    def token(self):
        return re.search(
            r'name="csrf_token" value="([A-Za-z0-9_-]+)"', self.client.get("/admin/users").text
        )[1]

    def change_status(self, user_id, action, **overrides):
        fields = {"action": action, "csrf_token": self.token(), "confirm": "yes"}
        return self.client.post(f"/admin/users/{user_id}/status", data=fields | overrides)

    def test_anonymous_admin_routes_redirect_to_login(self):
        for method, path in (
            ("GET", "/admin"), ("GET", "/admin/users"), ("POST", "/admin/users/1/status"),
            ("GET", "/admin/users/1/status"),
        ):
            response = self.client.open(path, method=method)
            self.assertEqual((response.status_code, response.location), (302, "/login"))

    def test_ordinary_user_is_forbidden_even_with_fake_session_role(self):
        self.accounts.alice()
        with self.client.session_transaction() as session:
            session["role"] = "admin"
        for method, path in (
            ("GET", "/admin"), ("GET", "/admin/users"), ("POST", "/admin/users/1/status"),
            ("GET", "/admin/users/1/status"),
        ):
            response = self.client.open(path, method=method)
            self.assertEqual(response.status_code, 403)
            self.assertIn("Administrator access is required.", response.text)
        for path in ("/workspace/analyzer", "/history", "/account", "/settings"):
            self.assertNotIn('href="/admin"', self.client.get(path).text)

    def test_registration_and_settings_cannot_assign_roles(self):
        password = self.accounts.PASSWORD
        response = self.client.post("/register", data={
            "username": "first", "email": self.accounts.ALICE, "password": password,
            "confirm_password": password, "role": "admin", "is_admin": "1",
        })
        self.assertEqual(response.location, "/login")
        self.assertEqual(self.accounts.sign_in().location, "/dashboard")
        token = self.accounts.token()
        self.assertEqual(
            self.accounts.post(token, "language", language="ar", role="admin", is_admin="1").status_code,
            303,
        )
        self.assertEqual(self.client.get("/admin").status_code, 403)
        with closing(self.fixture.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account_access").fetchone()[0], 0)

    def test_cli_requires_confirmation_and_rechecks_session_role(self):
        self.accounts.alice()
        prompts = []
        output = []
        self.assertFalse(change_role(
            self.fixture.db_path, "alice", "promote",
            confirm=lambda prompt: prompts.append(prompt) or "yes", output=output.append,
        ))
        self.assertIn("alice", prompts[0])
        self.assertTrue(any("alice" in line for line in output))
        self.assertEqual(self.client.get("/admin").status_code, 403)

        self.assertTrue(self.role_change("alice"))
        self.assertEqual(self.client.get("/admin").location, "/login")
        self.assertEqual(self.accounts.sign_in().location, "/dashboard")
        self.assertEqual(self.client.get("/admin").status_code, 200)
        self.assertIn('href="/admin"', self.client.get("/workspace/analyzer").text)
        self.assertFalse(self.role_change("alice"))
        with closing(self.fixture.connect()) as db:
            events = db.execute("SELECT actor_id, action FROM admin_audit").fetchall()
        self.assertEqual([tuple(row) for row in events], [(None, "promote")])

    def test_dashboard_uses_only_supported_aggregate_data(self):
        self.setup_users()
        with closing(self.fixture.connect()) as db, db:
            db.executemany(
                "INSERT INTO analysis_history (user_id, ml_prediction, trust_score, risk_level) VALUES (?, ?, ?, ?)",
                [(self.bob, "PRIVATE_SCAN_SENTINEL", 1, risk) for risk in (
                    "Potential Phishing", "Potential Phishing", "Likely Legitimate",
                    "Suspicious - Review Required", "unverified-old-label",
                )],
            )
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertRegex(response.text, r'data-metric="accounts">[\s\S]*?class="admin-value">2</dd>')
        self.assertRegex(response.text, r'data-metric="analyses">[\s\S]*?class="admin-value">5</dd>')
        self.assertRegex(response.text, r'data-risk="phishing">[\s\S]*?<dd>2</dd>')
        self.assertIn("Unclassified or unknown", response.text)
        self.assertIn("Loaded in this server", response.text)
        for private in (self.accounts.BOB, "PRIVATE_SCAN_SENTINEL", "unverified-old-label"):
            self.assertNotIn(private, response.text)

    def test_user_list_is_paginated_filters_safely_and_exposes_no_private_report(self):
        self.setup_users()
        with closing(self.fixture.connect()) as db, db:
            db.executemany("INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)", [
                (f"bulk-{n:03}", f"bulk-{n:03}@example.test", "PRIVATE_HASH") for n in range(PAGE_SIZE)
            ])
            db.execute(
                "INSERT INTO analysis_history (user_id, ml_prediction) VALUES (?, 'PRIVATE_REPORT')", (self.bob,)
            )
        page = self.client.get("/admin/users")
        self.assertIn(self.accounts.BOB, page.text)
        self.assertIn('rel="next"', page.text)
        self.assertEqual(page.text.count('<tr role="row">'), PAGE_SIZE + 1)
        self.assertNotIn("PRIVATE_HASH", page.text)
        self.assertNotIn("PRIVATE_REPORT", page.text)
        self.assertNotIn("PRIVATE_REPORT", self.client.get(f"/history?user_id={self.bob}").text)
        second = self.client.get("/admin/users?page=2")
        self.assertIn("Page 2 of 2", second.text)
        self.assertNotIn(self.accounts.BOB, second.text)
        self.assertIn(self.accounts.ALICE, self.client.get("/admin/users?status=admins").text)
        self.assertNotIn(self.accounts.BOB, self.client.get("/admin/users?status=admins").text)
        self.assertIn("No accounts match", self.client.get("/admin/users?status=disabled").text)
        response = self.client.get("/admin/users?status='OR+1=1--&page=999999999999999999")
        self.assertEqual(response.status_code, 200)

    def test_disable_and_enable_enforce_generation_and_preserve_history(self):
        self.setup_users()
        untouched_session = self.app.test_client()
        self.accounts.sign_in(self.accounts.BOB, untouched_session)
        with closing(self.fixture.connect()) as db, db:
            db.execute("INSERT INTO analysis_history (user_id, trust_score) VALUES (?, 45)", (self.bob,))
        self.assertEqual(self.change_status(self.bob, "disable").status_code, 303)
        self.assertEqual(self.change_status(self.bob, "disable").status_code, 303)
        self.assertEqual(self.other.post("/analyze", json={}).status_code, 401)
        self.assertIn("Invalid email or password.", self.accounts.sign_in(self.accounts.BOB, self.other).text)
        self.assertIn(self.accounts.BOB, self.client.get("/admin/users?status=disabled").text)
        self.assertEqual(self.change_status(self.bob, "enable").status_code, 303)
        self.assertEqual(self.change_status(self.bob, "enable").status_code, 303)
        self.assertEqual(untouched_session.get("/history").location, "/login")
        self.assertEqual(self.accounts.sign_in(self.accounts.BOB, self.other).location, "/dashboard")
        self.assertIn("Total analyses: 1", self.other.get("/history").text)
        self.assertIn("Total analyses: 0", self.client.get("/history").text)
        with closing(self.fixture.connect()) as db:
            events = db.execute(
                "SELECT actor_id, target_id, action, created_at FROM admin_audit WHERE actor_id IS NOT NULL ORDER BY id"
            ).fetchall()
        self.assertEqual([tuple(row)[:3] for row in events], [
            (self.alice, self.bob, "disable"), (self.alice, self.bob, "enable"),
        ])
        self.assertTrue(all(row["created_at"] for row in events))

    def test_post_requires_csrf_confirmation_and_valid_target(self):
        self.setup_users()
        path = f"/admin/users/{self.bob}/status"
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual(self.other.post(path, data={"csrf_token": self.token()}).status_code, 403)
        self.assertEqual(self.change_status(self.bob, "disable", csrf_token="").status_code, 403)
        self.assertEqual(self.change_status(self.bob, "disable", csrf_token="خطأ").status_code, 403)
        self.assertEqual(self.change_status(self.bob, "disable", confirm="").status_code, 400)
        self.assertEqual(self.change_status(self.bob, "promote").status_code, 400)
        self.assertEqual(self.change_status(2**65, "disable").status_code, 404)
        self.assertEqual(self.change_status(999, "disable").status_code, 404)
        self.assertEqual(self.other.get("/account").status_code, 200)

    def test_admins_are_protected_and_last_admin_cannot_be_demoted(self):
        self.setup_users()
        self.assertEqual(self.change_status(self.alice, "disable").status_code, 409)
        token = self.token()
        with self.assertRaisesRegex(ValueError, "last active"):
            self.role_change("alice", "demote")
        self.assertTrue(self.role_change("bob"))
        response = self.client.post(f"/admin/users/{self.bob}/status", data={
            "action": "disable", "confirm": "yes", "csrf_token": token,
        })
        self.assertEqual(response.status_code, 409)
        self.assertTrue(self.role_change("alice", "demote"))
        self.assertEqual(self.client.get("/admin").location, "/login")
        self.assertEqual(self.accounts.sign_in().location, "/dashboard")
        self.assertEqual(self.client.get("/admin").status_code, 403)
        self.assertEqual(self.accounts.sign_in(self.accounts.BOB, self.other).location, "/dashboard")

    def test_arabic_admin_uses_saved_language_and_motion(self):
        self.setup_users()
        token = self.accounts.token()
        self.accounts.post(token, "language", language="ar")
        self.accounts.post(token, "motion", motion="reduced")
        dashboard = self.client.get("/admin")
        self.assertIn('lang="ar" dir="rtl" data-motion="reduced"', dashboard.text)
        self.assertIn("لوحة الإدارة", dashboard.text)
        users = self.client.get("/admin/users")
        self.assertIn("إدارة المستخدمين", users.text)
        self.assertIn("إيقاف الحساب", users.text)

    def test_missing_tables_fail_closed_and_failed_audit_rolls_back(self):
        self.setup_users()
        token = self.token()
        with closing(self.fixture.connect()) as db, db:
            db.execute("DROP TABLE admin_audit")
        self.assertEqual(self.client.get("/admin").status_code, 503)
        denied = self.client.post(f"/admin/users/{self.bob}/status", data={
            "action": "disable", "confirm": "yes", "csrf_token": token,
        })
        self.assertEqual(denied.status_code, 503)
        self.assertEqual(self.other.get("/account").status_code, 200)
        with closing(self.fixture.connect()) as db, db:
            db.execute("DROP TABLE account_access")
        self.assertEqual(self.other.get("/account").status_code, 503)
        self.assertEqual(self.client.get("/admin").status_code, 503)

    def test_migration_preserves_rows_and_reruns_on_a_copy(self):
        self.setup_users()
        with TemporaryDirectory() as directory:
            target = Path(directory) / "copy.db"
            with closing(self.fixture.connect()) as source, closing(sqlite3.connect(target)) as copy:
                source.backup(copy)
                copy.executescript("""
                    DROP TABLE admin_audit;
                    DROP TABLE account_access;
                    DELETE FROM phishguard_schema_migrations WHERE version = '003_admin_roles';
                """)
                before = set(copy.iterdump())
            migrate(target)
            with closing(sqlite3.connect(target)) as copy:
                once = set(copy.iterdump())
                self.assertTrue(before <= once)
            migrate(target)
            with closing(sqlite3.connect(target)) as copy:
                self.assertEqual(set(copy.iterdump()), once)
                self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(copy.execute("PRAGMA foreign_key_check").fetchall(), [])
