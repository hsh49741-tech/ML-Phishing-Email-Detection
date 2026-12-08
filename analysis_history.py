"""Private, read-only searches over saved analysis summaries."""

from datetime import date
import re
import secrets
import unicodedata

from flask import make_response, render_template, request, session

from localization import CATALOGUE, current_language, translate
import saved_reports


PAGE_SIZE = 20
SORT_ORDERS = {
    "recent": "id DESC",
    "date_desc": "created_at DESC, id DESC",
    "date_asc": "created_at ASC, id DESC",
    "score_desc": "trust_score IS NULL, trust_score DESC, id DESC",
    "score_asc": "trust_score IS NULL, trust_score ASC, id DESC",
}
RISK_CATEGORIES = {
    "legitimate": "Likely Legitimate",
    "review": "Suspicious - Review Required",
    "phishing": "Potential Phishing",
}
SCORE_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


def _validated_filters(source, include_search):
    values = {
        "q": source.get("q", "").strip() if include_search else "",
        "risk": source.get("risk", ""),
        "from": source.get("from", ""),
        "to": source.get("to", ""),
        "sort": source.get("sort", "recent"),
    }
    invalid = False
    if len(values["q"]) > 64 or (values["q"] and not values["q"].isprintable()):
        values["q"], invalid = "", True
    if values["risk"] and values["risk"] not in RISK_CATEGORIES:
        values["risk"], invalid = "", True
    if values["sort"] not in SORT_ORDERS:
        values["sort"], invalid = "recent", True
    for key in ("from", "to"):
        value = values[key]
        if not value:
            continue
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError
            date.fromisoformat(value)
        except ValueError:
            values[key], invalid = "", True
    if values["from"] and values["to"] and values["from"] > values["to"]:
        values["from"] = values["to"] = ""
        invalid = True

    raw_page = source.get("page", "1")
    if re.fullmatch(r"[1-9][0-9]{0,8}", raw_page):
        page = int(raw_page)
    else:
        page, invalid = 1, True
    return values, page, invalid


def _search_key(text):
    return "".join(character for character in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(character))


def _search_conditions(values, user_id):
    conditions = ["user_id = ?"]
    parameters = [user_id]
    if values["risk"]:
        conditions.append("risk_level = ?")
        parameters.append(RISK_CATEGORIES[values["risk"]])
    if values["from"]:
        conditions.append("date(created_at) >= ?")
        parameters.append(values["from"])
    if values["to"]:
        conditions.append("date(created_at) <= ?")
        parameters.append(values["to"])

    if values["q"]:
        search = _search_key(values["q"])
        if not search.strip():
            search = values["q"].casefold()
        matches = ["instr(lower(ml_prediction), ?) > 0", "instr(lower(risk_level), ?) > 0"]
        parameters.extend([search, search])
        # Match the existing catalogue labels in either language, then query stored values.
        for field, group in (("ml_prediction", "prediction"), ("risk_level", "classification")):
            aliases = [
                stored for stored, message_key in CATALOGUE["terms"][group].items()
                if any(search in _search_key(label) for label in CATALOGUE["messages"][message_key].values())
            ]
            if aliases:
                marks = ", ".join("?" for _ in aliases)
                matches.append(f"{field} IN ({marks})")
                parameters.extend(aliases)

        score = search.translate(SCORE_DIGITS)
        if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,8})?", score) and float(score) <= 100:
            matches.append("trust_score = ?")
            parameters.append(float(score))
        conditions.append("(" + " OR ".join(matches) + ")")
    return conditions, parameters


def render_history(connect, user_id, *, show_saved=False):
    submitted = request.method == "POST"
    token = session.get("history_csrf")
    if submitted:
        request.max_content_length = 8 * 1024
        supplied = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode("ascii"), supplied.encode("utf-8")):
            response = make_response(translate("history.form_expired"), 403)
            response.mimetype = "text/plain"
            response.headers["Content-Language"] = current_language()
            response.headers["Cache-Control"] = "no-store"
            return response
    elif not token:
        token = session["history_csrf"] = secrets.token_hex(32)

    # Only the form body accepts search text. Direct URLs can use the structured filters.
    inputs = request.form if submitted else request.args
    values, page, invalid = _validated_filters(inputs, submitted)
    saved_only = show_saved and inputs.get("scope") == "saved"
    conditions, parameters = _search_conditions(values, user_id)
    sort_order = SORT_ORDERS[values["sort"]]

    with connect() as db:
        db.execute("BEGIN")
        saved_ready = show_saved and saved_reports.storage_ready(db)
        now = saved_reports.utc_now()
        if saved_only:
            if saved_ready:
                conditions.append("EXISTS (SELECT 1 FROM saved_analysis_reports s WHERE s.analysis_id = analysis_history.id AND s.expires_at_utc > ?)")
                parameters.append(now)
            else:
                conditions.append("0")
        # All query fragments and sort expressions come from fixed, allowlisted choices.
        where = " AND ".join(conditions)
        total = db.execute(
            "SELECT COUNT(*) FROM analysis_history WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        matched = total if len(conditions) == 1 else db.execute(
            f"SELECT COUNT(*) FROM analysis_history WHERE {where}", parameters
        ).fetchone()[0]
        last_page = max(1, (matched + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, last_page)
        offset = (page - 1) * PAGE_SIZE
        saved_column = "NULL AS report_key"
        saved_parameters = ()
        if saved_ready:
            # Only look up archives for History rows selected by the owner filter.
            saved_column = """(
                SELECT report_key FROM saved_analysis_reports
                WHERE analysis_id = analysis_history.id AND expires_at_utc > ?
            ) AS report_key"""
            saved_parameters = (now,)
        records = db.execute(
            f"""
            SELECT ml_prediction, trust_score, risk_level, created_at, {saved_column}
            FROM analysis_history
            WHERE {where}
            ORDER BY {sort_order}
            LIMIT ? OFFSET ?
            """,
            (*saved_parameters, *parameters, PAGE_SIZE, offset),
        ).fetchall()

    response = make_response(render_template(
        "history.html", records=records, history_count=total, matching_count=matched,
        filters=values, invalid_filters=invalid, risks=RISK_CATEGORIES, sorts=SORT_ORDERS,
        page=page, last_page=last_page, first=offset + 1, last=offset + len(records),
        history_csrf=token, saved_only=saved_only,
    ))
    response.headers["Cache-Control"] = "no-store"
    return response

