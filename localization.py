"""Shared presentation catalogue for Flask templates and the browser."""

import json
import re
from pathlib import Path

from flask import Response, g, request, session
from markupsafe import Markup

PREFERENCE = "phishguard_language"
CATALOGUE = json.loads(
    Path(__file__).with_name("translations.json").read_text(encoding="utf-8")
)
CATALOGUE_SCRIPT = "const pgTranslations = " + json.dumps(
    CATALOGUE, ensure_ascii=False, separators=(",", ":")
) + ";"


def current_language():
    return g.language


def language_cookie(response, language):
    response.set_cookie(
        PREFERENCE, language, max_age=31536000, samesite="Lax",
        secure=request.is_secure,
    )
    return response


def translate(key, **values):
    pair = CATALOGUE["messages"][key]
    return pair[current_language()].format_map(values)


def message(key, **values):
    return Markup('<span data-i18n="{}" data-i18n-values="{}">{}</span>').format(
        key, json.dumps(values, ensure_ascii=False), translate(key, **values)
    )


def term_key(group, value):
    return CATALOGUE["terms"][group].get(value)


def term_message(group, value):
    key = term_key(group, value)
    if key:
        return message(key)
    return value


def reason_message(value):
    match = re.fullmatch(r"The email contains (\d+) potentially suspicious phrase\(s\)\.", value)
    if match:
        return message("finding.phrase_count", count=match[1])
    return term_message("finding", value)


def init_localization(app, load_preferences):
    @app.before_request
    def select_language():
        preference = request.cookies.get(PREFERENCE)
        g.language = preference if preference in ("en", "ar") else "en"
        g.account_preferences = None
        if request.endpoint not in ("static", "localization_catalogue") and "user_id" in session:
            g.account_preferences = load_preferences(session["user_id"])
            if g.account_preferences and g.account_preferences["language"]:
                g.language = g.account_preferences["language"]

    @app.after_request
    def synchronize_account_language(response):
        # Keep the last displayed account language for public pages on this browser.
        if response.mimetype == "text/html" and g.account_preferences is not None:
            response.headers["Cache-Control"] = "no-store"
            saved_language = g.account_preferences["language"]
            if request.method == "GET" and saved_language and saved_language != request.cookies.get(PREFERENCE):
                language_cookie(response, saved_language)
        return response

    @app.get("/localization/catalogue.js")
    def localization_catalogue():
        response = Response(CATALOGUE_SCRIPT, mimetype="text/javascript")
        response.cache_control.no_cache = True
        response.add_etag()
        return response.make_conditional(request)

    app.jinja_env.globals.update(
        language=current_language,
        motion=lambda: (g.account_preferences or {}).get("motion", "system"),
        settings_ready=lambda: g.account_preferences is not None,
        t=translate,
        msg=message,
        term_msg=term_message,
        reason_msg=reason_message,
        translation_catalogue=CATALOGUE,
        language_cookie=PREFERENCE,
    )
