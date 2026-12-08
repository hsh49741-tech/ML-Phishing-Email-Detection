"""An account's analysis totals and recent History activity."""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, make_response, render_template, session

from analysis_history import RISK_CATEGORIES


def create_dashboard_blueprint(connect, login_required):
    dashboard = Blueprint("user_dashboard", __name__)
    dashboard.add_app_template_global(lambda: True, "dashboard_ready")

    @dashboard.get("/dashboard")
    @login_required
    def view():
        user_id = session["user_id"]
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=13)
        with connect() as db:
            # Keep counts and the recent list on the same read snapshot.
            db.execute("BEGIN")
            totals = dict(db.execute(
                "SELECT risk_level, COUNT(*) FROM analysis_history WHERE user_id = ? GROUP BY risk_level",
                (user_id,),
            ).fetchall())
            recent = db.execute(
                """SELECT risk_level, created_at FROM analysis_history
                   WHERE user_id = ? ORDER BY id DESC LIMIT 6""",
                (user_id,),
            ).fetchall()

            activity = dict(db.execute(
                """SELECT date(created_at), COUNT(*) FROM analysis_history
                   WHERE user_id = ? AND date(created_at) BETWEEN ? AND ?
                   GROUP BY date(created_at)""",
                (user_id, start.isoformat(), end.isoformat()),
            ).fetchall())

        days = [(day.isoformat(), activity.get(day.isoformat(), 0))
                for day in (start + timedelta(days=i) for i in range(14))]
        total = sum(totals.values())
        categories = [(key, label, totals.get(label, 0)) for key, label in RISK_CATEGORIES.items()]
        other = total - sum(count for _, _, count in categories)
        if other:
            categories.append(("unknown", None, other))
        response = make_response(render_template(
            "dashboard.html", total=total, categories=categories, recent=recent,
            known_risks=set(RISK_CATEGORIES.values()), days=days, peak=max(activity.values(), default=0),
        ))
        response.headers["Cache-Control"] = "no-store"
        return response

    return dashboard
