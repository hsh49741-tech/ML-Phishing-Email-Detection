"""Isolated regression tests for opt-in saved analysis findings."""

import copy
import json
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import test_auth
from access_control import revoke_sessions
from content_checker import analyze_content
from migrate_saved_reports import MIGRATION, migrate
from prune_saved_reports import prune
from saved_reports import ACTIVE_LIMIT, FLAG, RETENTION_SECONDS, save_snapshot, utc_now
from url_checker import analyze_all_urls


SOURCE = {
    "sender": "mailbox-secret@example.test",
    "subject": "subject-secret",
    "body": "urgent body-secret https://example.test/path-secret?reset=token-secret#fragment-secret",
}
REPORT_FIELDS = {"email_valid", "domain", "content", "urls", "ml_result", "trust_score"}
RISKS = [(8, "Potential Phishing"), (51, "Suspicious - Review Required"), (91, "Likely Legitimate")]


def report_fixture(risk=2):
    score, category = RISKS[risk]
    return {
        "email_valid": True,
        "domain": {
            "domain": "example.test", "domain_exists_format": True, "suspicious_domain": False,
            "dns_exists": True, "mx_exists": True, "mail_servers": ["mx.example.test"],
            "dns_status": "DNS lookup successful", "message": "No obvious suspicious domain keyword found.",
        },
        "content": analyze_content(SOURCE["subject"], SOURCE["body"]),
        "urls": analyze_all_urls(SOURCE["body"], "example.test"),
        "ml_result": {"prediction": "Legitimate", "phishing_probability": 0.472341, "model_used": "Random Forest"},
        "trust_score": {"trust_score": score, "classification": category,
                        "reasons": ["The email contains 1 potentially suspicious phrase(s)."]},
    }


class SavedReportsTests(unittest.TestCase):
    OTHER = "other@saved.example"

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
        self.db.executescript(MIGRATION.read_text(encoding="utf-8"))
        flags = patch.dict(self.app.config, {FLAG: True})
        flags.start()
        self.addCleanup(flags.stop)
        self.owner = self.fixture.client
        self.other = self.app.test_client()
        for client, name, email in ((self.owner, "student", self.fixture.EMAIL), (self.other, "other", self.OTHER)):
            self.assertEqual(self.fixture.register(client, username=name, email=email).status_code, 302)
            self.assertEqual(self.fixture.login(client, email=email).status_code, 302)
        self.owner_id = self.user_id(self.fixture.EMAIL)
        self.other_id = self.user_id(self.OTHER)

    def user_id(self, email):
        return self.db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]

    def analyze(self, client=None, save=True, *, result=None, **additional):
        client = self.owner if client is None else client
        data = SOURCE | additional
        if save is not None:
            data["save_report"] = save
        with patch.object(self.auth.module, "analyze_email_input", return_value=result or report_fixture()):
            response = client.post("/analyze", headers=test_auth.analysis_headers(client), json=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.get_json()

    def token(self, uri, client=None):
        page = (client or self.owner).get(uri)
        self.assertEqual(page.status_code, 200, page.text)
        return re.search(r'data-csrf="([A-Za-z0-9_-]+)"', page.text)[1]

    def reveal(self, uri):
        return self.owner.post(uri + "/reveal", headers={"X-CSRF-Token": self.token(uri)})

    def assert_private(self, response):
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

    def test_default_shape_strict_consent_and_feature_disabled(self):
        with patch.dict(self.app.config, {FLAG: False}):
            self.assertNotIn('id="pgSaveReport"', self.owner.get("/workspace/analyzer").text)
            self.assertEqual(set(self.analyze()), REPORT_FIELDS)
            self.assertEqual(self.owner.get("/history/reports/" + "g" * 22).status_code, 404)
        page = self.owner.get("/workspace/analyzer")
        self.assertRegex(page.text, r'<input type="checkbox" id="pgSaveReport" [^>]+>')
        self.assertNotRegex(page.text, r'id="pgSaveReport"[^>]*\bchecked\b')
        for value in (None, False, "true", 1):
            self.assertEqual(set(self.analyze(save=value)), REPORT_FIELDS)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM saved_analysis_reports").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM analysis_history").fetchone()[0], 5)

    def test_snapshot_uses_recorded_results_and_excludes_private_input(self):
        payload = self.analyze(
            **{"metadata": {"private": "metadata-secret"}, "transcript": "ocr-secret",
               "attachments": ["attachment-secret"], "chat": "chat-secret",
               "analysis_id": 987, "user_id": self.other_id, "score": 0},
        )
        uri = payload["saved_report"]["url"]
        self.assertEqual(payload["saved_report"]["status"], "saved")
        row = self.db.execute(
            """SELECT h.user_id, h.trust_score, s.* FROM saved_analysis_reports AS s
               JOIN analysis_history AS h ON h.id = s.analysis_id"""
        ).fetchone()
        self.assertEqual(row["user_id"], self.owner_id)
        self.assertEqual(row["trust_score"], 91)
        self.assertEqual(row["schema_version"], 1)
        self.assertEqual(row["expires_at_utc"] - row["saved_at_utc"], RETENTION_SECONDS)
        serialized = row["evidence_json"] + row["restricted_json"]
        for secret in ("mailbox-secret", "subject-secret", "body-secret", "path-secret", "token-secret",
                       "fragment-secret", "metadata-secret", "ocr-secret", "attachment-secret", "chat-secret", "https://"):
            self.assertNotIn(secret, serialized)
        evidence = json.loads(row["evidence_json"])
        self.assertEqual(evidence["domain"]["mail_hosts"], ["mx.example.test"])
        self.assertEqual(evidence["urls"][0]["host"], "example.test")
        self.assertEqual(evidence["urls"][0]["special_characters"], 2)
        self.assertEqual(evidence["phrases"], ["urgent"])
        locked = self.owner.get(uri)
        self.assert_private(locked)
        for forbidden in ('"prediction"', '"probability"', "0.472341", "91/100", "Likely Legitimate",
                          "🔗 Check link destinations", '"classification"'):
            self.assertNotIn(forbidden, locked.text)
        with patch.object(self.auth.module, "analyze_email_input", side_effect=AssertionError("Do not recalculate")):
            protected = self.reveal(uri)
        self.assert_private(protected)
        assessment = protected.get_json()
        self.assertEqual(assessment["score"], 91)
        self.assertEqual(assessment["prediction"], "Legitimate")
        self.assertEqual(assessment["probability"], 0.472341)
        self.assertEqual(assessment["classification"], RISKS[2][1])
        self.assertEqual(assessment["findings"], [{"key": "finding.phrase_count", "count": 1}])
        self.assertEqual([item["id"] for item in assessment["recommendations"]],
                         ["alert", "attachments", "independent"])

    def test_ownership_admin_guest_csrf_and_revocation(self):
        uri = self.analyze()["saved_report"]["url"]
        other_uri = self.analyze(client=self.other)["saved_report"]["url"]
        owner_token = self.token(uri)
        other_token = self.token(other_uri, self.other)
        guest = self.app.test_client()
        self.assertEqual(guest.get(uri).status_code, 302)
        self.assertEqual(guest.post(uri + "/reveal").status_code, 401)
        self.assertEqual(guest.post(uri + "/delete").status_code, 302)
        for response in (
            self.owner.post(uri + "/reveal"),
            self.other.post(uri + "/reveal", headers={"X-CSRF-Token": owner_token}),
            self.owner.post(uri + "/delete", data={"csrf_token": other_token, "confirm": "yes"}),
        ):
            self.assertEqual(response.status_code, 403)
            self.assert_private(response)
        with self.db:
            self.db.execute("UPDATE account_access SET role = 'admin' WHERE user_id = ?", (self.other_id,))
        for response in (
            self.other.get(uri),
            self.other.post(uri + "/reveal", headers={"X-CSRF-Token": other_token}),
            self.other.post(uri + "/delete", data={"csrf_token": other_token, "confirm": "yes"}),
        ):
            self.assertEqual(response.status_code, 404)
            self.assert_private(response)
        self.assertNotIn(uri, self.other.get("/history").text)
        self.assertIn(other_uri, self.other.get("/history").text)
        with self.db:
            revoke_sessions(self.db, self.owner_id)
        self.assertEqual(self.owner.post(uri + "/reveal", headers={"X-CSRF-Token": owner_token}).status_code, 401)
        self.assertEqual(self.owner.get(uri).status_code, 302)

    def test_saved_links_follow_existing_history_filters_and_page_scope(self):
        own_uri = self.analyze()["saved_report"]["url"]
        other_uri = self.analyze(client=self.other)["saved_report"]["url"]
        with self.db:
            self.db.executemany(
                """INSERT INTO analysis_history (user_id, ml_prediction, trust_score, risk_level)
                   VALUES (?, 'Potential Phishing', 12, 'Potential Phishing')""",
                [(self.owner_id,)] * 20,
            )
        first = self.owner.get("/history").text
        second = self.owner.get("/history?page=2").text
        filtered = self.owner.get("/history?risk=legitimate&sort=score_desc").text
        for page in (first, second, filtered):
            self.assertIn("Total analyses: 21", page)
            self.assertNotIn(other_uri, page)
        self.assertNotIn(own_uri, first)
        self.assertIn(own_uri, second)
        self.assertIn(own_uri, filtered)
        self.assertIn("Showing 1\u20131 of 1 matching analyses", filtered)

    def test_expiration_and_deletion_keep_history_summaries(self):
        uri = self.analyze()["saved_report"]["url"]
        token = self.token(uri)
        self.assertEqual(self.owner.get(uri + "/delete").status_code, 405)
        self.assertEqual(self.owner.post(uri + "/delete", data={"csrf_token": token}).status_code, 400)
        with patch("saved_reports.utc_now", return_value=utc_now() + RETENTION_SECONDS + 1):
            self.assertEqual(self.owner.get(uri).status_code, 404)
            self.assertEqual(self.owner.post(uri + "/reveal", headers={"X-CSRF-Token": token}).status_code, 404)
            self.assertEqual(self.owner.post(uri + "/delete", data={
                "csrf_token": token, "confirm": "yes",
            }).status_code, 404)
            self.assertNotIn(uri, self.owner.get("/history").text)
        response = self.owner.post(uri + "/delete", data={"csrf_token": token, "confirm": "yes"})
        self.assert_private(response)
        self.assertEqual((response.status_code, response.location), (303, "/history"))
        self.assertEqual(self.owner.get(uri).status_code, 404)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM analysis_history").fetchone()[0], 1)
        self.assertIn("Total analyses: 1", self.owner.get("/history").text)

    def test_failed_snapshot_and_storage_missing_preserve_analysis(self):
        bad = copy.deepcopy(report_fixture())
        bad["content"]["suspicious_phrases_found"] = [SOURCE["body"]]
        self.assertEqual(self.analyze(result=bad)["saved_report"], {"status": "unavailable"})
        large = copy.deepcopy(report_fixture())
        large["urls"] *= 1000
        self.assertEqual(self.analyze(result=large)["saved_report"], {"status": "unavailable"})
        with self.db:
            self.db.execute("DROP TABLE saved_analysis_reports")
        self.assertNotIn('id="pgSaveReport"', self.owner.get("/workspace/analyzer").text)
        self.assertEqual(self.analyze()["saved_report"], {"status": "unavailable"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM analysis_history").fetchone()[0], 3)
        self.assertIn("Total analyses: 3", self.owner.get("/history").text)

    def test_invalid_host_is_omitted_and_future_version_fails_closed(self):
        result = report_fixture()
        result["urls"][0]["domain"] = "<script>alert(1)</script>"
        uri = self.analyze(result=result)["saved_report"]["url"]
        response = self.owner.get(uri)
        self.assertIn("Hostname unavailable", response.text)
        self.assertNotIn("alert(1)", response.text)
        token = self.token(uri)
        with self.db:
            self.db.execute("UPDATE saved_analysis_reports SET schema_version = 2")
        self.assertEqual(self.owner.get(uri).status_code, 409)
        self.assertEqual(self.owner.post(uri + "/reveal", headers={"X-CSRF-Token": token}).status_code, 409)

    def test_recommendation_tiers_and_context(self):
        groups = [["pause", "secrets", "official", "report"], ["review", "request", "links"],
                  ["alert", "attachments", "independent"]]
        for risk, ids in enumerate(groups):
            result = report_fixture(risk)
            result["email_valid"] = False
            result["urls"] = analyze_all_urls("https://192.0.2.1/verify", "example.test")
            uri = self.analyze(result=result)["saved_report"]["url"]
            items = self.reveal(uri).get_json()["recommendations"]
            self.assertEqual([item["id"] for item in items], ids + ["address", "suspicious_links"])
            self.assertEqual(len(items[-1]["context"]), 3)
            self.assertTrue(all(item["guidance"]["en"] and item["advice"]["ar"] for item in items))

    def test_arabic_page_and_cascade(self):
        uri = self.analyze()["saved_report"]["url"]
        self.owner.set_cookie("phishguard_language", "ar")
        page = self.owner.get(uri)
        self.assertEqual(page.headers["Content-Language"], "ar")
        self.assertIn('<html lang="ar" dir="rtl"', page.text)
        self.assertIn("تقرير التحليل المحفوظ", page.text)
        with self.db:
            self.db.execute("DELETE FROM analysis_history WHERE user_id = ?", (self.owner_id,))
        self.assertEqual(self.owner.get(uri).status_code, 404)
        self.assertEqual(self.db.execute("SELECT count(*) FROM saved_analysis_reports").fetchone()[0], 0)

    def test_active_quota_without_silent_eviction(self):
        with patch("saved_reports.ACTIVE_LIMIT", 2):
            previous = [self.analyze()["saved_report"]["url"] for _ in range(2)]
            self.assertEqual(self.analyze()["saved_report"], {"status": "limit"})
            for report in previous:
                self.assertEqual(self.owner.get(report).status_code, 200)
            with self.db:
                self.db.execute("UPDATE saved_analysis_reports SET saved_at_utc = 0, expires_at_utc = 1 WHERE report_key = ?",
                                (previous[0].split("/")[-1],))
            self.assertEqual(self.analyze()["saved_report"]["status"], "saved")
            self.assertEqual(self.owner.get(previous[0]).status_code, 404)
        self.assertEqual(self.db.execute("SELECT count(*) FROM analysis_history").fetchone()[0], 4)
        self.assertEqual(ACTIVE_LIMIT, 50)

    def test_migration_and_cleanup_preserve_existing_rows_with_concurrent_quota(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "isolated.sqlite"
            with closing(sqlite3.connect(path)) as copied:
                self.db.backup(copied)
                copied.executescript(
                    "DROP TABLE saved_analysis_reports;"
                    "DELETE FROM phishguard_schema_migrations WHERE version='004_saved_analysis_reports';"
                )
            migrate(path)
            migrate(path)
            barrier = Barrier(2)

            def submit():
                with self.app.test_request_context(), closing(sqlite3.connect(path)) as db, db:
                    db.execute("PRAGMA foreign_keys = ON")
                    barrier.wait(timeout=5)
                    history = db.execute("INSERT INTO analysis_history (user_id) VALUES (?)", (self.owner_id,))
                    return save_snapshot(db, history.lastrowid, self.owner_id, report_fixture())["status"]

            with patch("saved_reports.ACTIVE_LIMIT", 1), ThreadPoolExecutor(max_workers=2) as threads:
                jobs = [threads.submit(submit) for _ in range(2)]
                self.assertEqual(sorted(task.result(timeout=10) for task in jobs), ["limit", "saved"])
            with closing(sqlite3.connect(path)) as copied, copied:
                copied.execute("UPDATE saved_analysis_reports SET saved_at_utc=0, expires_at_utc=1")
            self.assertEqual(prune(path), 1)
            self.assertEqual(prune(path), 0)
            with closing(sqlite3.connect(path)) as copied:
                self.assertEqual(copied.execute("SELECT count(*) FROM analysis_history").fetchone()[0], 2)
                self.assertEqual(copied.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(copied.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_report_hub_is_private_localized_and_owner_scoped(self):
        own = self.analyze()["saved_report"]["url"]
        not_owned = self.analyze(client=self.other)["saved_report"]["url"]
        self.assertEqual(self.app.test_client().get("/reports").location, "/login")
        hub = self.owner.get("/reports?lang=ar")
        self.assert_private(hub)
        self.assertIn(own + "?lang=ar", hub.text)
        self.assertNotIn(not_owned, hub.text)
        self.assertIn('lang="ar" dir="rtl"', self.owner.get(own + "?lang=ar").text)


if __name__ == "__main__":
    unittest.main()
