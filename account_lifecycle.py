"""Read non-identifying lifecycle events and current account directory data."""

from dataclasses import dataclass
from datetime import date, datetime, timezone
import sqlite3
from time import time

VERSION = "006_account_lifecycle"
RETENTION_SECONDS = 90 * 24 * 60 * 60
EVENT_TYPES = ("all", "created", "deleted")
EPOCH = date(1970, 1, 1)


def event_cutoff():
    return int(time()) - RETENTION_SECONDS


def page_number(candidate):
    if len(candidate) <= 9 and candidate.isascii() and candidate.isdecimal():
        return max(1, int(candidate))
    return 1


def utc_date(value):
    if not value:
        return None
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use the ISO calendar date format.")
    return parsed


def utc_minute(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="minutes")[:16]


@dataclass(frozen=True)
class ActivityFilters:
    search: str
    status: str
    event_type: str
    start: date | None
    end: date | None
    user_page: int
    event_page: int

    @classmethod
    def from_form(cls, form, statuses):
        search = form.get("search", "").strip()
        if len(search) > 254 or any(not char.isprintable() for char in search):
            raise ValueError("Invalid account search.")
        start = utc_date(form.get("start"))
        end = utc_date(form.get("end"))
        if start and end and start > end:
            raise ValueError("End date precedes the start date.")
        status = form.get("status", "all")
        event_type = form.get("event_type", "all")
        section, _, requested_page = form.get("paginate", "").partition(":")
        user_page, event_page = 1, 1
        if section == "users":
            user_page = page_number(requested_page)
            event_page = page_number(form.get("event_page", "1"))
        elif section == "events":
            event_page = page_number(requested_page)
            user_page = page_number(form.get("user_page", "1"))
        return cls(
            search, status if status in statuses else "all",
            event_type if event_type in EVENT_TYPES else "all",
            start, end, user_page, event_page,
        )


def page_of(db, source, parameters, columns, ordering, page, size):
    total = db.execute("SELECT COUNT(*) " + source, parameters).fetchone()[0]
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    rows = db.execute("SELECT " + columns + " " + source + " ORDER BY " + ordering + " LIMIT ? OFFSET ?",
                      (*parameters, size, (page - 1) * size)).fetchall()
    return {"rows": rows, "page": page, "pages": pages, "total": total}


def registered_users(db, filters, user_filter, page_size):
    conditions = [user_filter]
    parameters = [filters.status] * 4
    if filters.search:
        conditions.append("(instr(lower(u.username), lower(?)) > 0 OR instr(lower(u.email), lower(?)) > 0)")
        parameters.extend((filters.search, filters.search))
    if filters.start:
        conditions.append("date(u.created_at) >= ?")
        parameters.append(filters.start.isoformat())
    if filters.end:
        conditions.append("date(u.created_at) <= ?")
        parameters.append(filters.end.isoformat())
    source = "FROM users AS u LEFT JOIN account_access AS a ON a.user_id = u.id WHERE " + " AND ".join(conditions)
    return page_of(
        db, source, parameters,
        """u.username, u.email, strftime('%Y-%m-%dT%H:%M', u.created_at) AS joined,
           COALESCE(a.role, 'user') AS role, COALESCE(a.disabled, 0) AS disabled""",
        "u.created_at DESC, u.id DESC", filters.user_page, page_size,
    )


def recent_events(db, filters, page_size):
    conditions = ["occurred_at_utc > ?"]
    parameters = [event_cutoff()]
    if filters.event_type != "all":
        conditions.append("event_type = ?")
        parameters.append(filters.event_type)
    if filters.start:
        conditions.append("occurred_at_utc >= ?")
        parameters.append((filters.start - EPOCH).days * 86400)
    if filters.end:
        conditions.append("occurred_at_utc < ?")
        parameters.append(((filters.end - EPOCH).days + 1) * 86400)
    return page_of(
        db, "FROM account_lifecycle_events WHERE " + " AND ".join(conditions),
        parameters, "event_type, occurred_at_utc",
        "occurred_at_utc DESC, id DESC", filters.event_page, page_size,
    )


def tracking_totals(db):
    if not db.execute("SELECT 1 FROM phishguard_schema_migrations WHERE version = ?", (VERSION,)).fetchone():
        return None
    totals = db.execute(
        "SELECT started_at_utc, baseline_accounts, registrations, deletions FROM account_lifecycle_totals WHERE id = 1"
    ).fetchone()
    if totals is None:
        raise sqlite3.DatabaseError("Account lifecycle baseline unavailable.")
    return totals
