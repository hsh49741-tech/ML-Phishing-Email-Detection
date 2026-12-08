import re
import unittest

import test_auth
from public_site import assessment_example


class PublicSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = test_auth.AuthRegressionTests
        cls.auth.setUpClass()
        cls.addClassCleanup(cls.auth.doClassCleanups)

    def setUp(self):
        self.fixture = self.auth()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.client = self.fixture.client

    def test_public_pages_localize_and_keep_auth_forms_separate(self):
        paths = ("/home", "/features", "/how-it-works", "/about", "/awareness",
                 "/privacy", "/terms", "/acceptable-use", "/security", "/support")
        for language, direction in (("en", "ltr"), ("ar", "rtl")):
            self.client.set_cookie("phishguard_language", language)
            for path in paths:
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200, path)
                self.assertIn(f'lang="{language}" dir="{direction}"', page.text)
                self.assertIn('data-theme-choice="system"', page.text)
                self.assertNotIn('id="pgAnalysisForm"', page.text)

    def test_rendered_sprite_links_resolve_to_bundled_symbols(self):
        sprite = self.client.get('/static/reference/icons/sprite.svg')
        self.assertEqual(sprite.status_code, 200)
        symbols = set(re.findall(r'<symbol id="([^"]+)"', sprite.text))
        self.fixture.create_account()
        self.fixture.login()
        for path in ("/home", "/features", "/how-it-works", "/awareness", "/about", "/login", "/dashboard", "/workspace/analyzer"):
            rendered = self.client.get(path, follow_redirects=True).text
            targets = set(re.findall(r'<use href="/static/reference/icons/sprite\.svg#([^"]+)"', rendered))
            self.assertTrue(targets, path)
            self.assertFalse(targets - symbols, (path, targets - symbols))

    def test_root_home_is_public_with_distinct_next_actions(self):
        guest = self.client.get("/")
        self.assertEqual(guest.status_code, 200)
        self.assertIn('href="/analyzer"', guest.text)
        self.assertIn('href="/upload-email"', guest.text)
        self.assertIn('href="/register"', guest.text)
        self.assertNotIn('id="pgAnalysisForm"', guest.text)
        self.assertEqual(self.client.get("/workspace/analyzer").location, "/login")

        self.fixture.create_account()
        self.fixture.login()
        member = self.client.get("/")
        self.assertEqual(member.status_code, 200)
        self.assertIn('href="/dashboard"', member.text)
        self.assertNotIn('href="/register"', member.text)
        self.assertNotIn('id="pgAnalysisForm"', member.text)

    def test_upload_action_requires_an_account_before_selecting_the_file_method(self):
        response = self.client.get("/upload-email")
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="/login"', response.text)
        self.assertIn('href="/register"', response.text)
        self.assertNotIn('id="pgAnalysisForm"', response.text)
        self.fixture.create_account()
        self.fixture.login()
        self.assertEqual(self.client.get("/upload-email").location,
                         "/workspace/analyzer?input=file")

    def test_fictional_assessment_uses_the_scoring_engine_and_reconciles(self):
        example = assessment_example()
        self.assertEqual([finding[-1] for finding in example["findings"]], [8, 5, 8])
        self.assertEqual(example["rules"], sum(finding[-1] for finding in example["findings"]))
        self.assertEqual(example["score"], 100 - example["rules"] - example["model"])
        self.assertEqual(example["score"], 39)
        homepage = self.client.get("/home").text
        self.assertIn('class="num">39</div>', homepage)
        self.assertNotIn('href="http://notice.example/notice"', homepage)

    def test_learning_activities_have_protected_dedicated_pages(self):
        activities = (("/learn/checklist", "pgChecklist"), ("/learn/spot-the-phish", "pgSpotGame"))
        for url, _ in activities:
            self.assertEqual(self.client.get(url).location, "/login")
        self.fixture.create_account()
        self.fixture.login()
        analyzer = self.client.get("/workspace/analyzer")
        for url, element in activities:
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers["Cache-Control"], "no-store")
            self.assertIn(f'id="{element}"', page.text)
            self.assertNotIn(f'id="{element}"', analyzer.text)
            self.assertNotIn('id="pgAnalysisForm"', page.text)

    def test_public_calls_to_action_adapt_to_account_access(self):
        destinations = re.compile(
            r'<a class="btn (btn-primary )?btn-lg" href="([^"]+)">'
        )
        for member in (False, True):
            for language, direction in (("en", "ltr"), ("ar", "rtl")):
                self.client.set_cookie("phishguard_language", language)
                with self.subTest(member=member, language=language):
                    page = self.client.get("/awareness")
                    self.assertEqual(page.status_code, 200)
                    self.assertIn(f'lang="{language}" dir="{direction}"', page.text)
                    card = re.search(r'<section class="cta">.*?</section>', page.text, re.S)[0]
                    if member:
                        self.assertEqual(destinations.findall(card),
                                         [("btn-primary ", "/workspace/analyzer"), ("", "/history")])
                        self.assertIn('data-i18n="reference.awareness_member_cta_copy"', card)
                    else:
                        self.assertEqual(destinations.findall(card),
                                         [("btn-primary ", "/register"), ("", "/login")])
                        self.assertIn('data-i18n="reference.awareness_guest_cta_copy"', card)
                        if language == "en":
                            self.assertIn("Learning progress stays in this browser tab.", card)
                    for path in ("/home", "/features", "/how-it-works", "/about"):
                        page = self.client.get(path)
                        self.assertEqual(page.status_code, 200, path)
                        card = re.search(r'<section class="cta">.*?</section>', page.text, re.S)[0]
                        self.assertEqual(destinations.findall(card), [
                            ("btn-primary ", "/analyzer"), ("", "/dashboard" if member else "/register")
                        ])
                        copy = "reference.member_next" if member else "public.next_copy"
                        self.assertIn(f'data-i18n="{copy}"', card)
            if not member:
                self.fixture.create_account()
                self.fixture.login()

    def test_public_analyzer_dispatches_to_existing_guest_and_workspace(self):
        self.assertEqual(self.client.get("/analyzer").location, "/quick-scan")
        self.fixture.create_account()
        self.fixture.login()
        result = self.client.get("/analyzer")
        self.assertEqual(result.location, "/workspace/analyzer")
        self.assertIn('id="pgAnalysisForm"', self.client.get(result.location).text)

    def test_authenticated_shell_and_public_header_have_distinct_navigation(self):
        self.assertEqual(self.client.get("/workspace/awareness").location, "/login")
        self.fixture.create_account()
        self.assertEqual(self.fixture.login().location, "/dashboard")
        workspace_paths = (
            "/dashboard", "/workspace/analyzer", "/history", "/bulk-analysis", "/reports", "/assistant", "/workspace/awareness",
            "/learn/checklist", "/learn/spot-the-phish", "/account", "/settings",
        )
        expected = [
            "/dashboard", "/workspace/analyzer", "/bulk-analysis", "/history", "/reports", "/assistant",
            "/workspace/awareness", "/learn/spot-the-phish", "/learn/checklist", "/account", "/settings",
        ]
        for path in workspace_paths:
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200)
                sidebar = re.search(r'<nav class="sidebar-scroll"[^>]*>(.*?)</nav>', page.text, re.S)
                self.assertIsNotNone(sidebar)
                links = re.findall(r'<a\b[^>]*\bhref="([^"]+)"', sidebar[1])
                self.assertEqual([link.removesuffix("#pgAnalyzer") for link in links], expected)
                self.assertEqual(sidebar[1].count('aria-current="page"'), 1)
                self.assertIn(path, [link.removesuffix("#pgAnalyzer") for link in links])
                self.assertIn('href="/assistant"', sidebar[1])
                self.assertIn('action="/logout"', sidebar[1])
                self.assertIn('id="pgWorkspaceSidebar"', page.text)
                self.assertIn('class="breadcrumbs"', page.text)
                self.assertIn('class="pg-header-account"', page.text)
                self.assertIn('href="/home"', page.text)
                self.assertEqual(page.text.count('id="aiChatBox"'), 0 if path == '/assistant' else 1)
                self.assertNotIn('class="pg-site-header"', page.text)
                self.assertNotIn('href="/admin"', page.text)

        for path in ("/", "/features", "/how-it-works", "/awareness", "/about", "/forgot-password", "/reset-password"):
            with self.subTest(public_path=path):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200)
                self.assertIn('class="site-nav pg-site-nav"', page.text)
                self.assertNotIn('id="pgWorkspaceSidebar"', page.text)
                self.assertIn('href="/dashboard"', page.text)
                self.assertEqual(page.text.count('id="aiChatBox"'), 1)
        self.assertEqual(self.client.post("/logout").location, "/home")
        self.assertIn('href="/register"', self.client.get("/home").text)

    def test_policy_links_and_bilingual_document_sections(self):
        for route, links in (
            ("/", ("privacy", "terms", "acceptable-use", "security", "support")),
            ("/register", ("privacy", "terms", "acceptable-use", "support")),
            ("/login", ("privacy", "terms", "support")),
        ):
            for link in links:
                self.assertIn(f'href="/{link}"', self.client.get(route).text)
        for lang in ("en", "ar"):
            self.client.set_cookie("phishguard_language", lang)
            for path, key in (
                ("/privacy", "policy.cookies_copy"), ("/terms", "policy.advisory_copy"),
                ("/acceptable-use", "policy.prohibited_copy"), ("/security", "policy.uploads_copy"),
                ("/support", "policy.contact_copy"),
            ):
                with self.subTest(language=lang, path=path):
                    page = self.client.get(path)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn(f'lang="{lang}"', page.text)
                    self.assertIn('data-i18n="policy.draft"', page.text)
                    self.assertIn(f'data-i18n="{key}"', page.text)
                    self.assertIn(f'id="{key.split(".")[1].removesuffix("_copy")}"', page.text)

    def test_stale_session_cannot_add_workspace_or_admin_navigation_to_public_pages(self):
        self.fixture.create_account()
        self.fixture.login()
        with self.client.session_transaction() as session:
            session["access_generation"] = -1
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('href="/analyzer"', page.text)
        self.assertNotIn('class="pg-header-account"', page.text)
        self.assertNotIn('id="aiChatInput"', page.text)
        self.assertIn('data-buddy-topic="sender"', page.text)
        self.assertEqual(self.client.get("/analyzer").location, "/quick-scan")
