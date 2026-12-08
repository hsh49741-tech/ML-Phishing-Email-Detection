"""Read-only public pages and links into the existing Flask workflows."""
from flask import Blueprint, redirect, render_template, request, url_for

from content_checker import analyze_content
from scorer import calculate_trust_score
from url_checker import analyze_url

LINKS = [
    ("landing", "public.home"), ("analyzer", "public.analyzer"), ("features", "public.features"),
    ("method", "public.method"), ("awareness", "public.awareness"), ("about", "public.about"),
]


PUBLIC_INFORMATION = {
    "privacy": ("account", "guest", "submitted", "history", "learning", "assistant", "cookies", "choices"),
    "terms": ("purpose", "advisory", "responsibilities", "availability", "contact"),
    "acceptable-use": ("permitted", "prohibited", "protect", "fair_use", "contact"),
    "security": ("checks", "uploads", "account_safety", "report_problem"),
    "support": ("access", "analysis_help", "contact"),
}


def assessment_example():
    sender = "notices@workshop.example"
    subject = "Urgent account notice"
    url = "http://notice.example/notice"
    content = analyze_content(subject, "Verify your account at " + url)
    url_features = analyze_url(url, "workshop.example")
    domain = {"suspicious_domain": False, "domain_exists_format": True}

    def score(urls=(), phrases=0, probability=0):
        return calculate_trust_score(
            True, domain, urls,
            {"number_of_suspicious_phrases": phrases},
            {"phishing_probability": probability},
        )["trust_score"]

    phrases = content["number_of_suspicious_phrases"]
    url_only = score([url_features])
    return {
        "subject": subject,
        "sender": sender,
        "score": score([url_features], phrases, .8),
        "rules": 100 - score([url_features], phrases),
        "model": 100 - score(probability=.8),
        "findings": (
            ("no_https", "technical", "link", url,
             score([dict(url_features, uses_https=True)]) - url_only),
            ("host_mismatch", "heuristic", "at-sign", "notice.example / workshop.example",
             score([dict(url_features, domain_mismatch=False)]) - url_only),
            ("phrases", "heuristic", "scan-text", ", ".join(content["suspicious_phrases_found"]),
             100 - score(phrases=phrases)),
        ),
    }


def create_public_blueprint(is_signed_in):
    pages = Blueprint("public_site", __name__)
    pages.add_app_template_global(lambda: True, "public_ui_ready")

    @pages.app_context_processor
    def public_navigation():
        page = request.endpoint.removeprefix("public_site.") if request.endpoint else ""
        return {
            "public_links": [
                {"key": key, "label": label, "endpoint": f"public_site.{key}"} for key, label in LINKS
            ],
            "public_page": "analyzer" if request.endpoint == "guest_scan.quick_scan" else page,

        }

    @pages.get("/")
    @pages.get("/home")
    def landing():
        return render_template("public_home.html", example=assessment_example())

    @pages.get("/analyzer")
    def analyzer():
        if is_signed_in():
            return redirect(url_for("home"))
        return redirect(url_for("guest_scan.quick_scan"))

    @pages.get("/upload-email")
    def upload():
        if is_signed_in():
            return redirect(url_for("workspace_analyzer", input="file"))
        return render_template(
            "public_information.html", topic="upload",
            sections=(("guest_scope", "guest_note"),),
            actions=(("register", "auth.create"), ("login", "auth.sign_in"),
                     ("public_site.analyzer", "reference.analyze")),
        )

    @pages.get('/<any(privacy,terms,"acceptable-use",security,support):topic>')
    def information(topic):
        actions = (
            (("forgot_password", "reference.recover"),)
            if topic == "support"
            else (("public_site.method", "reference.read_method"),)
        )
        return render_template(
            "public_policy.html", topic=topic.replace("-", "_"),
            sections=PUBLIC_INFORMATION[topic], actions=actions,
        )

    @pages.get("/features")
    def features():
        return render_template("public_features.html")

    @pages.get("/how-it-works")
    def method():
        return render_template("public_method.html")

    @pages.get("/awareness")
    def awareness():
        return render_template("public_awareness.html")

    @pages.get("/about")
    def about():
        return render_template("public_about.html")

    return pages
