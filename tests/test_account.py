import re
import unittest
from contextlib import closing
from unittest.mock import patch

import account
import test_guest_scan
from localization import CATALOGUE, PREFERENCE
from migrate_account_settings import migrate
from migrate_admin_roles import migrate as migrate_admin
from test_auth import request_reset, submit_reset
from werkzeug.security import check_password_hash


class AccountTests(unittest.TestCase):
    PASSWORD = "Account-passphrase-123"
    REPLACEMENT = "Updated-passphrase-456"
    ALICE = "alice@example.test"
    BOB = "bob@example.test"

    @classmethod
    def setUpClass(cls):
        cls.loader = test_guest_scan.GuestScanTests
        cls.loader.setUpClass()
        cls.addClassCleanup(cls.loader.doClassCleanups)

    def setUp(self):
        self.fixture = self.loader("test_entry_link_and_guest_cookie_contains_opaque_token")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        migrate(self.fixture.db_path)
        migrate_admin(self.fixture.db_path)
        self.app = self.fixture.app
        self.client = self.fixture.client

    def register(self, client, email):
        response = client.post("/register", data={
            "email": email, "username": email.split("@")[0],
            "password": self.PASSWORD, "confirm_password": self.PASSWORD,
        })
        self.assertEqual(response.location, "/login")
        with closing(self.fixture.connect()) as db:
            return db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]

    def sign_in(self, email=ALICE, client=None, password=PASSWORD):
        return (client or self.client).post("/login", data={"email": email, "password": password})

    def alice(self):
        owner = self.register(self.client, self.ALICE)
        self.assertEqual(self.sign_in().location, "/dashboard")
        return owner

    def token(self, client=None):
        page = (client or self.client).get("/settings")
        self.assertEqual(page.status_code, 200)
        return re.search(r'name="csrf_token" value="([A-Za-z0-9_-]+)"', page.text)[1]

    def post(self, token, action, **fields):
        return self.client.post("/settings", data={
            "csrf_token": token, "action": action, **fields,
        })

    def assert_message(self, response, key, lang="en"):
        self.assertIn(CATALOGUE["messages"][key][lang], response.text)

    def test_account_and_settings_require_current_authenticated_user(self):
        for method, route in (("GET", "/account"), ("GET", "/settings"), ("POST", "/settings")):
            response = self.client.open(route, method=method)
            self.assertEqual((response.status_code, response.location), (302, "/login"))
        with self.client.session_transaction() as session:
            session["user_id"] = 9999
        self.assertEqual(self.client.get("/account").location, "/login")
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_profile_uses_database_identity_and_only_owner_history(self):
        alice = self.alice()
        other_client = self.app.test_client()
        bob = self.register(other_client, self.BOB)
        self.assertEqual(self.sign_in(self.BOB, other_client).location, "/dashboard")
        with closing(self.fixture.connect()) as db, db:
            db.executemany("INSERT INTO analysis_history (user_id) VALUES (?)", [(alice,), (alice,), (bob,)])
            joined = db.execute("SELECT created_at FROM users WHERE id = ?", (alice,)).fetchone()[0]
        with self.client.session_transaction() as session:
            session["username"] = "ignore-this-cookie-name"
        profile = self.client.get(f"/account?user_id={bob}")
        self.assertEqual(profile.headers["Cache-Control"], "no-store")
        self.assertIn(self.ALICE, profile.text)
        self.assertIn(f'datetime="{joined[:10]}"', profile.text)
        self.assertIn("Total analyses: 2", profile.text)
        self.assertNotIn(self.BOB, profile.text)
        self.assertNotIn("ignore-this-cookie-name", profile.text)
        self.assertIn("Total analyses: 1", other_client.get("/account").text)

    def test_empty_profile_and_settings_without_migration(self):
        self.alice()
        with closing(self.fixture.connect()) as db, db:
            db.execute("DROP TABLE account_settings")
        self.assert_message(self.client.get("/account"), "account.empty")
        self.assert_message(self.client.get("/settings"), "settings.unavailable")
        self.assertEqual(self.client.get("/workspace/analyzer").status_code, 200)

    def test_language_persists_across_sessions_and_signout(self):
        self.alice()
        self.assertIn('lang="en" dir="ltr"', self.client.get("/account").text)
        response = self.post(self.token(), "language", language="ar")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.client.get_cookie(PREFERENCE).value, "ar")
        self.assert_message(self.client.get("/settings"), "settings.saved", "ar")

        new_browser = self.app.test_client()
        self.assertEqual(self.sign_in(client=new_browser).location, "/dashboard")
        self.assertIn('lang="ar" dir="rtl"', new_browser.get("/account").text)
        self.assertEqual(new_browser.get_cookie(PREFERENCE).value, "ar")
        new_browser.post("/logout")
        self.assert_message(new_browser.get("/login"), "auth.sign_in", "ar")

        token = self.token()
        response = self.client.post(
            "/settings", headers={"Accept": "application/json"},
            data={"csrf_token": token, "action": "language", "language": "en"},
        )
        self.assertEqual(response.json, {"saved": True})
        self.assertIn('lang="en" dir="ltr"', self.client.get("/account").text)

    def test_motion_defaults_persists_and_rejects_unknown_values(self):
        self.alice()
        self.assertIn('data-motion="system"', self.client.get("/workspace/analyzer").text)
        token = self.token()
        for motion in ("reduced", "full", "system"):
            self.assertEqual(self.post(token, "motion", motion=motion).status_code, 303)
            for route in ("/workspace/analyzer", "/history", "/account", "/settings"):
                self.assertIn(f'data-motion="{motion}"', self.client.get(route).text)
        self.assertEqual(self.post(token, "motion", motion="arbitrary").status_code, 400)
        self.assertIn('data-motion="system"', self.client.get("/workspace/analyzer").text)

    def test_settings_csrf_and_account_ownership(self):
        alice = self.alice()
        other = self.app.test_client()
        bob = self.register(other, self.BOB)
        self.sign_in(self.BOB, other)
        alice_csrf = self.token()
        foreign_token = self.token(other)
        for action in ("language", "motion", "password"):
            for invalid in ("", foreign_token, "غير صالح"):
                response = self.post(invalid, action, language="ar", motion="full")
                self.assertEqual(response.status_code, 403)
                self.assert_message(response, "settings.csrf")
        response = self.post(alice_csrf, "motion", motion="full", user_id=bob, is_admin="1")
        self.assertEqual(response.status_code, 303)
        with closing(self.fixture.connect()) as db:
            settings = db.execute("SELECT user_id, motion FROM account_settings").fetchall()
            self.assertEqual([tuple(row) for row in settings], [(alice, "full")])
        self.assertIn('data-motion="system"', other.get("/settings?user_id=" + str(alice)).text)

    def test_password_change_verifies_current_password_and_revokes_own_reset_link(self):
        owner = self.alice()
        prior = self.app.test_client()
        self.assertEqual(self.sign_in(client=prior).location, "/dashboard")
        other_account = self.app.test_client()
        self.register(other_account, self.BOB)
        self.assertEqual(self.sign_in(email=self.BOB, client=other_account).location, "/dashboard")
        _, reset_token = request_reset(self.fixture.module, self.app.test_client(), self.ALICE)
        token = self.token()
        response = self.post(token, "password", current_password=self.PASSWORD,
                             new_password=self.REPLACEMENT, confirm_password=self.REPLACEMENT)
        self.assertEqual((response.status_code, response.location), (303, "/login"))
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)
            self.assertNotIn("settings_csrf", session)
        self.assert_message(self.client.get("/login"), "settings.password_saved")
        self.assertEqual(prior.get("/history").location, "/login")
        self.assertEqual(other_account.get("/history").status_code, 200)
        self.assert_message(self.sign_in(), "auth.invalid_login")
        self.assertEqual(self.sign_in(password=self.REPLACEMENT).location, "/dashboard")
        with closing(self.fixture.connect()) as db:
            hashed = db.execute("SELECT password_hash FROM users WHERE id = ?", (owner,)).fetchone()[0]
            self.assertTrue(check_password_hash(hashed, self.REPLACEMENT))
        revoked = submit_reset(self.app.test_client(), reset_token)
        self.assert_message(revoked, "auth.reset_used")

    def test_bad_password_fields_are_localized_and_do_not_leak_values(self):
        self.alice()
        token = self.token()
        self.assertEqual(self.post(token, "language", language="ar").status_code, 303)
        values = {
            "current_password": self.PASSWORD, "new_password": self.REPLACEMENT,
            "confirm_password": self.REPLACEMENT,
        }
        for change, status, key in (
            ({"current_password": "invalid-private-password"}, 403, "settings.wrong_password"),
            ({"confirm_password": "different-private-password"}, 400, "auth.mismatched_password"),
            ({"new_password": "short"}, 400, "settings.password_length"),
            ({"new_password": self.PASSWORD, "confirm_password": self.PASSWORD}, 400, "settings.reused_password"),
        ):
            with self.subTest(key=key):
                response = self.post(token, "password", **(values | change))
                self.assertEqual(response.status_code, status)
                self.assert_message(response, key, "ar")
                for value in (values | change).values():
                    self.assertNotIn(value, response.text)

    def test_password_attempt_limit_is_shared_between_sessions_and_resets(self):
        self.alice()
        other = self.app.test_client()
        self.sign_in(client=other)
        token = self.token()
        fields = {"action": "password", "current_password": "wrong",
                  "new_password": self.REPLACEMENT, "confirm_password": self.REPLACEMENT}
        self.client.post("/settings", data=fields | {"csrf_token": token})
        other_token = self.token(other)
        for _ in range(account.PASSWORD_ATTEMPTS - 1):
            self.assertEqual(other.post("/settings", data=fields | {"csrf_token": other_token}).status_code, 403)
        limited = self.client.post("/settings", data=fields | {"csrf_token": token})
        self.assertEqual(limited.status_code, 429)
        self.assertGreater(int(limited.headers["Retry-After"]), 0)
        future = int(account.time.time()) + account.PASSWORD_WINDOW
        with patch.object(account.time, "time", return_value=future):
            self.assertEqual(other.post("/settings", data=fields | {"csrf_token": other_token}).status_code, 403)

    def test_display_name_can_only_be_updated_by_owner_with_csrf(self):
        alice = self.alice()
        bob = self.register(self.app.test_client(), self.BOB)
        self.assertEqual(self.client.post("/account", data={"display_name": "Safa"}).status_code, 403)
        page = self.client.get("/account")
        csrf = re.search(r'name="csrf_token" value="([A-Za-z0-9_-]+)"', page.text)[1]
        self.assertEqual(self.client.post("/account", data={"display_name": "Safa", "csrf_token": csrf,
                                                           "user_id": bob, "email": self.BOB, "role": "admin"}).status_code, 303)
        with closing(self.fixture.connect()) as db:
            self.assertEqual(db.execute("SELECT username,email FROM users WHERE id=?", (alice,)).fetchone()[:],
                             ("Safa", self.ALICE))
            self.assertEqual(db.execute("SELECT username,email FROM users WHERE id=?", (bob,)).fetchone()[:],
                             ("bob", self.BOB))
        self.assertEqual(self.sign_in().location, "/dashboard")

    def test_delete_disabled_and_protected_then_confirmed_only_for_owner(self):
        alice = self.alice()
        bob = self.register(self.app.test_client(), self.BOB)
        with closing(self.fixture.connect()) as db, db:
            db.executemany("INSERT INTO analysis_history (user_id) VALUES (?)", [(alice,), (bob,)])
        path = "/settings/delete-account"
        data = {"csrf_token": self.token(), "delete_password": self.PASSWORD, "confirm_delete": "DELETE", "user_id": bob}
        self.assertEqual(self.client.post(path, data=data).status_code, 403)
        with patch.dict(self.app.config, {account.DELETION_FLAG: True}):
            self.assertEqual(self.app.test_client().post(path, data=data).location, "/login")
            self.assertEqual(self.client.post(path, data=data | {"csrf_token": ""}).status_code, 403)
            self.assertEqual(self.client.post(path, data=data | {"confirm_delete": "delete"}).status_code, 400)
            self.assertEqual(self.client.post(path, data=data | {"delete_password": "incorrect-synthetic-password"}).status_code, 403)
            with closing(self.fixture.connect()) as db, db:
                db.execute("INSERT INTO admin_audit (actor_id,target_id,action) VALUES (?,?,?)", (bob, alice, "disable"))
            self.assertEqual(self.client.post(path, data=data).status_code, 409)
            with closing(self.fixture.connect()) as db, db:
                db.execute("DELETE FROM admin_audit")
            self.assertEqual(self.client.post(path, data=data).status_code, 303)
        with closing(self.fixture.connect()) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT id FROM users").fetchone()[0], bob)
            self.assertEqual(db.execute("SELECT user_id FROM analysis_history").fetchone()[0], bob)
            self.assertEqual(db.execute("SELECT user_id FROM login_logs WHERE status = 'Success'").fetchone()[0], None)

    def test_assistant_requires_login_and_context_is_bounded(self):
        anon = self.app.test_client()
        self.assertEqual(anon.get("/assistant").location, "/login")
        self.assertEqual(anon.get("/assistant/status").location, "/login")
        self.alice()
        self.assertIn('id="assistant-composer"', self.client.get("/assistant").text)
        with patch.object(self.fixture.module, "ask_ai", return_value="Synthetic reply") as infer:
            question = {"message": "What is a warning sign?"}
            prompt = {"role": "assistant", "text": "Review domains carefully."}
            self.assertEqual(self.client.post("/chat", json=question | {"thread": [prompt]}).json,
                             {"reply": "Synthetic reply"})
            self.assertIn("Review domains carefully.", infer.call_args.args[0])
            self.client.post("/chat", json=question | {"thread": [prompt] * 9})
            self.assertEqual(infer.call_args.args[0], question["message"])
