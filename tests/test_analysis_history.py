"""Regression coverage for the private saved-summary History page."""

import re
import unittest

import test_auth


class AnalysisHistoryTests(unittest.TestCase):
    OTHER_EMAIL = "other-history@example.test"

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
        self.owner = self.fixture.client
        self.other = self.app.test_client()
        self.assertEqual(self.fixture.register(self.owner).status_code, 302)
        self.assertEqual(self.fixture.register(
            self.other, username="other-history", email=self.OTHER_EMAIL,
        ).status_code, 302)
        self.assertEqual(self.fixture.login(self.owner).status_code, 302)
        self.assertEqual(self.fixture.login(self.other, self.OTHER_EMAIL).status_code, 302)
        self.owner_id = self.user_id(self.fixture.EMAIL)
        self.other_id = self.user_id(self.OTHER_EMAIL)

    def user_id(self, email):
        return self.db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]

    def save(self, owner, score, day, prediction="Legitimate", risk="Likely Legitimate"):
        with self.db:
            self.db.execute(
                """INSERT INTO analysis_history
                   (user_id, ml_prediction, trust_score, risk_level, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (owner, prediction, score, risk, day),
            )

    def search(self, client=None, **filters):
        client = self.owner if client is None else client
        response = client.get("/history")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="csrf_token" value="([a-f0-9]+)"', response.text)[1]
        response = client.post("/history", data={"csrf_token": token, **filters})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.full_path, "/history?")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.text

    def scores(self, page):
        return [float(value) for value in re.findall(r'<bdi dir="ltr">([0-9.]+) / 100</bdi>', page)]

    def test_get_and_post_require_authentication(self):
        guest = self.app.test_client()
        for response in (guest.get("/history"), guest.post("/history", data={"q": "85"})):
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.location, "/login")

    def test_default_order_remains_reverse_insertion_order(self):
        self.save(self.owner_id, 80, "2026-11-12 09:00:00")
        self.save(self.owner_id, 81, "2026-11-01 13:00:00")
        self.save(self.other_id, 99, "2026-11-26 13:00:00")
        page = self.owner.get("/history")
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(self.scores(page.text), [81, 80])
        self.assertIn("Total analyses: 2", page.text)

    def test_risk_and_inclusive_date_range_filter_only_owned_records(self):
        risk = "Potential Phishing"
        self.save(self.owner_id, 14, "2026-11-12 23:59:59", risk, risk)
        self.save(self.owner_id, 18, "2026-11-11 23:59:59", risk, risk)
        self.save(self.owner_id, 21, "2026-11-13 00:00:00", risk, risk)
        self.save(self.owner_id, 85, "2026-11-12 00:00:00")
        self.save(self.other_id, 11, "2026-11-12 10:00:00", risk, risk)
        page = self.search(risk="phishing", **{"from": "2026-11-12", "to": "2026-11-12"})
        self.assertEqual(self.scores(page), [14])
        self.assertIn("Total analyses: 4", page)
        self.assertIn("Showing 1–1 of 1 matching analyses", page)
        self.assertEqual(self.scores(self.search(self.other, risk="phishing")), [11])

    def test_search_matches_stored_and_translated_labels_and_exact_score(self):
        review = "Suspicious - Review Required"
        self.save(self.owner_id, 71, "2026-11-12", risk=review)
        self.save(self.owner_id, 46, "2026-11-12", "Potential Phishing", review)
        self.save(self.owner_id, 79, "2026-11-12", "Archived 100% literal")
        self.assertEqual(self.scores(self.search(q="  PHISH  ")), [46])
        self.assertEqual(self.scores(self.search(q="تصيد")), [46])
        self.assertEqual(self.scores(self.search(q="٧١")), [71])
        self.assertEqual(self.scores(self.search(q="%")), [79])
        self.assertEqual(self.scores(self.search(q="review", risk="review")), [46, 71])

    def test_date_and_score_sorts_are_deterministic_with_missing_scores_last(self):
        self.save(self.owner_id, 90, "2026-11-09")
        self.save(self.owner_id, None, "2026-11-11")
        self.save(self.owner_id, 65, "2026-11-10")
        self.save(self.owner_id, 55, "2026-11-10")
        expected = {
            "date_desc": [55, 65, 90],
            "date_asc": [90, 55, 65],
            "score_desc": [90, 65, 55],
            "score_asc": [55, 65, 90],
        }
        for sort, scores in expected.items():
            with self.subTest(sort=sort):
                page = self.search(sort=sort)
                self.assertEqual(self.scores(page), scores)
                self.assertIn("Not recorded", page)
                if sort.startswith("score"):
                    self.assertGreater(page.index("Not recorded"), page.index(f"{scores[-1]:.1f} / 100"))

    def test_pagination_caps_page_size_and_preserves_filters_and_counts(self):
        for score in range(1, 44):
            self.save(self.owner_id, score, "2026-11-12", "Potential Phishing", "Potential Phishing")
        self.save(self.owner_id, 89, "2026-11-12")
        self.save(self.other_id, 92, "2026-11-12", "Potential Phishing", "Potential Phishing")
        filters = dict(q="phish", risk="phishing", sort="score_asc", page_size="5000")
        for page, scores in (("1", range(1, 21)), ("2", range(21, 41)), ("999999999", range(41, 44))):
            with self.subTest(page=page):
                html = self.search(page=page, **filters)
                self.assertEqual(self.scores(html), list(scores))
                self.assertIn("Total analyses: 44", html)
                self.assertIn(f"Showing {scores.start}–{scores.stop - 1} of 43 matching analyses", html)
                self.assertIn('value="phish"', html)
        last = self.search(page="3", **filters)
        self.assertIn("Page 3 of 3", last)
        self.assertIn('name="page" value="4" disabled', last)

    def test_invalid_inputs_reset_safely_and_unknown_parameters_do_not_change_owner(self):
        self.save(self.owner_id, 80, "2026-11-04")
        self.save(self.owner_id, 81, "2026-11-01")
        self.save(self.other_id, 95, "2026-11-12", "Other account only")
        invalid = {"from": "2026-02-29", "to": "2026-11-30", "sort": "unsupported",
                   "risk": "unknown", "page": "-1", "user_id": self.other_id,
                   "q": "private probe that should stay out of direct URLs"}
        page = self.owner.get("/history", query_string=invalid).text
        self.assertIn("Some filters were invalid and were reset.", page)
        self.assertEqual(self.scores(page), [81, 80])
        self.assertNotIn("Other account only", page)
        self.assertNotIn(invalid["q"], page)
        reversed_range = self.search(**{"from": "2026-12-31", "to": "2026-11-01", "q": "a" * 65})
        self.assertIn("Some filters were invalid and were reset.", reversed_range)
        self.assertEqual(self.scores(reversed_range), [81, 80])
        self.assertEqual(self.scores(self.search(self.other, user_id=self.owner_id)), [95])

    def test_post_rejects_missing_and_cross_session_csrf(self):
        owner_page = self.owner.get("/history").text
        token = re.search(r'name="csrf_token" value="([a-f0-9]+)"', owner_page)[1]
        self.assertEqual(self.owner.post("/history", data={"q": "80"}).status_code, 403)
        self.other.get("/history")
        rejected = self.other.post("/history", data={"q": "80", "csrf_token": token})
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.headers["Cache-Control"], "no-store")
        self.assertNotIn("Total analyses", rejected.text)

    def test_empty_and_no_match_states_and_reset_leave_records_intact(self):
        self.save(self.other_id, 11, "2026-11-12")
        empty = self.owner.get("/history").text
        self.assertIn("No analysis history yet.", empty)
        self.assertIn("Total analyses: 0", empty)
        self.save(self.owner_id, 84, "2026-11-12")
        before = [tuple(row) for row in self.db.execute("SELECT * FROM analysis_history")]
        no_match = self.search(q="11")
        self.assertIn("No matching analyses", no_match)
        self.assertIn("Total analyses: 1", no_match)
        self.assertIn('href="/history"', no_match)
        reset = self.owner.get("/history")
        self.assertEqual(self.scores(reset.text), [84])
        self.assertEqual(before, [tuple(row) for row in self.db.execute("SELECT * FROM analysis_history")])
