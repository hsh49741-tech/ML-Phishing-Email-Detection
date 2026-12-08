"""Personal dashboard read isolation and presentation."""

import unittest

import test_analysis_history


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_type = test_analysis_history.AnalysisHistoryTests
        cls.fixture_type.setUpClass()
        cls.addClassCleanup(cls.fixture_type.doClassCleanups)
        cls.app = cls.fixture_type.app

    def setUp(self):
        self.fixture = self.fixture_type()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_private_empty_dashboard(self):
        fixture = self.fixture
        fixture.save(fixture.other_id, 1, "2005-01-01", "Other", "Potential Phishing")
        guest = self.app.test_client().get("/dashboard")
        self.assertEqual((guest.status_code, guest.location), (302, "/login"))
        page = fixture.owner.get("/dashboard")
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertIn('id="dashboard-total">0', page.text)
        self.assertIn("No analysis history yet.", page.text)
        self.assertNotIn("2005-01-01", page.text)

    def test_consistent_totals_and_recent_activity(self):
        fixture = self.fixture
        for day in range(1, 8):
            fixture.save(fixture.owner_id, 52, f"2025-01-{day:02}")
        fixture.save(fixture.owner_id, 18, "2025-02-01", "Potential Phishing", "Potential Phishing")
        fixture.save(fixture.owner_id, None, "2025-02-02", None, "Unmapped label")
        fixture.save(fixture.other_id, 40, "2005-01-01", "Other", "Potential Phishing")
        page = fixture.owner.get("/dashboard")
        self.assertIn('id="dashboard-total">9', page.text)
        self.assertIn('max="9" value="7" aria-labelledby="dashboard-risk-legitimate"', page.text)
        self.assertIn('max="9" value="1" aria-labelledby="dashboard-risk-phishing"', page.text)
        self.assertIn('max="9" value="1" aria-labelledby="dashboard-risk-unknown"', page.text)
        self.assertEqual(page.text.count("<time"), 6)
        self.assertLess(page.text.index("2025-02-02"), page.text.index("2025-02-01"))
        for secret in ("2005-01-01", "2025-01-01", "Unmapped label", "52 / 100"):
            self.assertNotIn(secret, page.text)

    def test_arabic_and_navigation(self):
        client = self.fixture.owner
        client.set_cookie("phishguard_language", "ar")
        page = client.get("/dashboard")
        self.assertIn('lang="ar" dir="rtl"', page.text)
        self.assertIn('href="/dashboard" aria-current="page"', page.text)
        self.assertIn('href="/history"', page.text)
        self.assertIn('href="/workspace/analyzer#pgAnalyzer"', page.text)
