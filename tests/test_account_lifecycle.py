import re
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash

import account_lifecycle
import database
import test_auth
from admin import PAGE_SIZE
from migrate_account_lifecycle import migrate
from migrate_guest_scan_allowance import migrate as migrate_allowance
from migrate_saved_reports import migrate as migrate_reports
from prune_account_lifecycle import prune


class AccountLifecycleTests(unittest.TestCase):
    PATH = "/admin/account-activity"
    PASSWORD = "Lifecycle-fixture-password-123"
    REGISTRATION = dict(
        username="Disposable account", email="disposable@example.test",
        password=PASSWORD, confirm_password=PASSWORD,
    )
    MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"

    @classmethod
    def setUpClass(cls):
        loader = test_auth.AuthRegressionTests
        loader.setUpClass()
        cls.addClassCleanup(loader.doClassCleanups)
        cls.module, cls.app = loader.module, loader.app
        cls.digest = generate_password_hash(cls.PASSWORD)

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "disposable.db"
        self.enterContext(patch.object(database, "get_db_connection", self.connect))
        self.enterContext(patch.object(self.module, "get_db_connection", self.connect))
        self.enterContext(patch.dict(self.app.config, ENABLE_ACCOUNT_DELETION=True, ENABLE_SAVED_ANALYSIS_REPORTS=True))
        database.init_db()
        with self.connect() as db:
            for migration in sorted(self.MIGRATIONS.glob("00[1-3]_*.sql")):
                db.executescript(migration.read_text(encoding="utf-8"))
        migrate_reports(self.path)
        migrate_allowance(self.path)
        with self.connect() as db:
            self.admin = self.seed_user(db, "Admin fixture", "admin@example.test", "2020-01-01")
            self.member = self.seed_user(db, "Member fixture", "member@example.test", "2020-02-01")
            db.execute("INSERT INTO account_access (user_id, role) VALUES (?, 'admin')", (self.admin,))
        self.admin_client = self.client_for(self.admin)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def seed_user(self, db, name, email, joined="2020-03-01"):
        return db.execute(
            "INSERT INTO users (username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (name, email, self.digest, joined),
        ).lastrowid

    def client_for(self, user_id=None, generation=0, **extras):
        client = self.app.test_client()
        if user_id is not None:
            with client.session_transaction() as state:
                state.update(user_id=user_id, access_generation=generation, **extras)
        return client

    def token(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        return re.search(r'name="csrf_token" value="([A-Za-z0-9_-]+)"', page.text)[1]

    def registration(self, **overrides):
        return self.client_for().post("/register", data=self.REGISTRATION | overrides)

    def delete(self, client, token, **overrides):
        return client.post("/settings/delete-account", data={
            "delete_password": self.PASSWORD, "confirm_delete": "DELETE", "csrf_token": token,
        } | overrides)

    def totals(self):
        with self.connect() as db:
            return tuple(db.execute(
                "SELECT baseline_accounts, registrations, deletions FROM account_lifecycle_totals WHERE id=1"
            ).fetchone())

    def snapshot(self):
        with self.connect() as db:
            return set(db.iterdump())

    def test_migration_is_additive_and_idempotent_with_real_baseline(self):
        before = self.snapshot()
        migrate(self.path)
        migrated = self.snapshot()
        self.assertLess(before, migrated)
        self.assertEqual(self.totals(), (2, 0, 0))
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account_lifecycle_events").fetchone()[0], 0)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        migrate(self.path)
        self.assertEqual(self.snapshot(), migrated)
        self.assertIn("Accounts at the start of tracking: 2.", self.admin_client.get(self.PATH).text)

    def test_missing_migration_page_and_existing_features_remain_usable(self):
        self.assertIn("Tracking has not started", self.admin_client.get(self.PATH).text)
        self.assertEqual(self.admin_client.get("/admin").status_code, 200)
        self.assertEqual(self.admin_client.get("/admin/users").status_code, 200)
        self.assertEqual(self.registration().location, "/login")
        with self.assertRaisesRegex(ValueError, "Apply migration 006"):
            prune(self.path)
        with self.connect() as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_schema WHERE name='account_lifecycle_events'").fetchone())

    def test_registration_counts_commits_only_and_ignores_role_fields(self):
        migrate(self.path)
        self.assertEqual(self.registration(email="invalid").status_code, 200)
        self.assertEqual(self.totals(), (2, 0, 0))
        self.assertEqual(self.registration(role="admin", is_admin="1").location, "/login")
        self.assertEqual(self.registration().status_code, 200)
        self.assertEqual(self.totals(), (2, 1, 0))
        with self.connect() as db:
            events = db.execute("SELECT event_type, occurred_at_utc FROM account_lifecycle_events").fetchall()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event_type"], "created")
            self.assertEqual(events[0]["occurred_at_utc"] % 60, 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account_access WHERE role='admin'").fetchone()[0], 1)
        migrate(self.path)
        self.assertEqual(self.totals(), (2, 1, 0))

    def test_deletion_records_only_successful_removal_and_cascades_private_data(self):
        migrate(self.path)
        client = self.client_for(self.member)
        token = self.token(client, "/settings")
        with self.connect() as db:
            history = db.execute("INSERT INTO analysis_history(user_id) VALUES (?)", (self.member,)).lastrowid
            db.execute(
                """INSERT INTO saved_analysis_reports
                   (analysis_id, report_key, schema_version, saved_at_utc, expires_at_utc, evidence_json, restricted_json)
                   VALUES (?, ?, 1, 100, 200, '{}', '{}')""",
                (history, "A" * 22),
            )
            db.execute("INSERT INTO password_reset_tokens(user_id, token_hash, expires_at) VALUES (?, 'hash-state', '2030')", (self.member,))
            db.execute("INSERT INTO login_logs(user_id, email, status) VALUES (?, 'member@example.test', 'Success')", (self.member,))
        self.assertEqual(self.delete(client, "", confirm_delete="DELETE").status_code, 403)
        self.assertEqual(self.delete(client, token, confirm_delete="no").status_code, 400)
        self.assertEqual(self.delete(client, token, delete_password="incorrect").status_code, 403)
        self.assertEqual(self.totals(), (2, 0, 0))
        self.assertIn(self.delete(client, token).status_code, (302, 303))
        self.assertEqual(self.totals(), (2, 0, 1))
        self.assertEqual(self.delete(client, token).location, "/login")
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            for table in ("analysis_history", "saved_analysis_reports", "password_reset_tokens", "account_settings"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)
            self.assertEqual(tuple(db.execute("SELECT user_id, email FROM login_logs").fetchone()), (None, "member@example.test"))
            self.assertEqual(db.execute("SELECT event_type FROM account_lifecycle_events").fetchone()[0], "deleted")
        html = self.admin_client.get(self.PATH).text
        self.assertIn("Account Deleted", html)
        for value in ("Member fixture", "member@example.test", "hash-state", "AAAAAAAAA"):
            self.assertNotIn(value, html)

    def test_disabled_feature_admin_and_audit_linked_accounts_create_no_events(self):
        migrate(self.path)
        client = self.client_for(self.member)
        token = self.token(client, "/settings")
        with patch.dict(self.app.config, ENABLE_ACCOUNT_DELETION=False):
            self.assertEqual(self.delete(client, token).status_code, 403)
        self.assertEqual(self.delete(self.admin_client, "").status_code, 403)
        with self.connect() as db:
            db.execute("INSERT INTO admin_audit (actor_id, target_id, action) VALUES (?, ?, 'disable')", (self.admin, self.member))
        self.assertEqual(self.delete(client, token).status_code, 409)
        self.assertEqual(self.totals(), (2, 0, 0))

    def test_forced_rollback_drops_user_event_and_counter_changes_together(self):
        migrate(self.path)
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "test rollback"), self.connect() as db:
            self.seed_user(db, "Rolled back", "rollback@example.test")
            db.execute("DELETE FROM users WHERE id=?", (self.member,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account_lifecycle_events").fetchone()[0], 2)
            raise RuntimeError("test rollback")
        self.assertEqual(self.snapshot(), before)

    def test_competing_registrations_and_deletions_count_once(self):
        migrate(self.path)
        with ThreadPoolExecutor(max_workers=2) as executor:
            gate = threading.Barrier(2)

            def register():
                gate.wait(timeout=5)
                return self.registration().status_code

            pending = [executor.submit(register) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=15) for f in pending), [200, 302])
        self.assertEqual(self.totals(), (2, 1, 0))
        clients = [self.client_for(self.member) for _ in range(2)]
        tokens = [self.token(client, "/settings") for client in clients]
        with ThreadPoolExecutor(max_workers=2) as executor:
            gate = threading.Barrier(2)

            def delete(index):
                gate.wait(timeout=5)
                return self.delete(clients[index], tokens[index]).status_code

            results = list(executor.map(delete, range(2)))
        self.assertEqual(results.count(303), 1, results)
        self.assertEqual(self.totals(), (2, 1, 1))

    def test_direct_access_require_current_admin_and_csrf_with_no_store(self):
        migrate(self.path)
        for client, expected in (
            (self.client_for(), 302),
            (self.client_for(self.member, role="admin"), 403),
            (self.client_for(self.admin, generation=42), 302),
        ):
            for method in ("GET", "POST"):
                response = client.open(self.PATH, method=method)
                self.assertEqual(response.status_code, expected)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.admin_client.post(self.PATH).status_code, 403)
        token = self.token(self.admin_client, self.PATH)
        other = self.client_for(self.admin)
        self.assertEqual(other.post(self.PATH, data={"csrf_token": token}).status_code, 403)
        page = self.admin_client.post(self.PATH, data={"csrf_token": token})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(self.admin_client.get("/admin/missing").headers["Cache-Control"], "no-store")
        self.assertEqual(self.admin_client.get("/admin/users/1/status").headers["Cache-Control"], "no-store")

    def test_dates_search_and_independent_pages_are_bounded_and_parameterized(self):
        migrate(self.path)
        with self.connect() as db:
            for n in range(PAGE_SIZE + 2):
                self.seed_user(db, f"Training user {n:02}", f"safe{n}@example.test", "2020-04-01")
        token = self.token(self.admin_client, self.PATH)

        def filter_page(**filters):
            return self.admin_client.post(self.PATH, data={"csrf_token": token, **filters})

        page = filter_page(search="TRAINING USER", paginate="users:999", event_page="2")
        self.assertIn("Page 2 of 2 · 17 accounts", page.text)
        self.assertIn("Page 2 of 2 · 17 events", page.text)
        self.assertNotIn("Training user 16", page.text)
        self.assertNotIn("Training user 16", filter_page(search="' OR 1=1 --").text)
        self.assertIn("No accounts match", filter_page(search="%").text)
        page = filter_page(start="2020-04-01", end="2020-04-01")
        self.assertIn("Training user 16", page.text)
        self.assertIn("No account activity matches these filters.", page.text)
        today = date.today().isoformat()
        self.assertEqual(filter_page(start=today, end=today).status_code, 200)
        self.assertEqual(filter_page(start="2022-01-01", end="2020-01-01").status_code, 400)
        self.assertEqual(filter_page(start="20200101").status_code, 400)
        self.assertEqual(filter_page(search="x" * 255).status_code, 400)
        self.assertIn("Admin fixture", filter_page(status="admins").text)
        self.assertIn("No account activity matches", filter_page(event_type="deleted").text)

    def test_retention_hides_and_prunes_details_without_changing_aggregates(self):
        migrate(self.path)
        self.assertEqual(self.registration().location, "/login")
        self.assertEqual(self.registration(username="Second fixture", email="second@example.test").location, "/login")
        with self.connect() as db:
            minute = db.execute("SELECT unixepoch() / 60 * 60").fetchone()[0]
            cutoff = minute - 120
            db.execute("UPDATE account_lifecycle_events SET occurred_at_utc=? WHERE id = 1", (cutoff,))
            columns = db.execute("PRAGMA table_info(account_lifecycle_events)").fetchall()
            self.assertEqual([row["name"] for row in columns], ["id", "event_type", "occurred_at_utc"])
            self.assertEqual(db.execute("PRAGMA foreign_key_list(account_lifecycle_events)").fetchall(), [])
        with patch.object(account_lifecycle, "time", return_value=cutoff + account_lifecycle.RETENTION_SECONDS):
            self.assertEqual(self.admin_client.get(self.PATH).text.count('data-i18n="admin.lifecycle_event_created"'), 2)
            self.assertEqual(prune(self.path), 1)
            self.assertEqual(prune(self.path), 0)
        self.assertEqual(self.totals(), (2, 2, 0))
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account_lifecycle_events").fetchone()[0], 1)

    def test_arabic_and_corrupt_tracking_fail_safely(self):
        migrate(self.path)
        self.admin_client.set_cookie("phishguard_language", "ar")
        page = self.admin_client.get(self.PATH)
        self.assertIn('lang="ar" dir="rtl"', page.text)
        self.assertIn("نشاط الحسابات", page.text)
        with self.connect() as db:
            db.execute("DROP TABLE account_lifecycle_events")
        self.assertEqual(self.admin_client.get(self.PATH).status_code, 503)
        self.assertEqual(self.admin_client.get("/admin/users").status_code, 200)
        with self.assertRaises(sqlite3.Error):
            migrate(self.path)
