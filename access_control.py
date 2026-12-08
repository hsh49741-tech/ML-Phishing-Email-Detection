"""Database-backed authorization for Flask and the local role operator."""

import sqlite3
from dataclasses import dataclass


class AccessUnavailable(Exception):
    """Authorization state cannot be read safely."""


@dataclass(frozen=True)
class Access:
    role: str
    disabled: bool
    generation: int
    username: str


def revoke_sessions(db, user_id):
    """Advance the account generation within the caller's credential transaction."""
    db.execute(
        """
        INSERT INTO account_access (user_id, session_generation) VALUES (?, 1)
        ON CONFLICT(user_id) DO UPDATE SET session_generation = session_generation + 1
        """,
        (user_id,),
    )


def read_access(db, user_id):
    try:
        row = db.execute(
            """
            SELECT COALESCE(a.role, 'user'), COALESCE(a.disabled, 0),
                   COALESCE(a.session_generation, 0), u.username
            FROM users AS u LEFT JOIN account_access AS a ON a.user_id = u.id
            WHERE u.id = ?
            """,
            (user_id,),
        ).fetchone()
    except sqlite3.OperationalError as error:
        if str(error) != "no such table: account_access":
            raise AccessUnavailable from error
        # Before migration 003, ordinary accounts work and nobody has admin access.
        # A missing access table after migration must never reactivate disabled accounts.
        try:
            schema = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            migrated = "phishguard_schema_migrations" in schema and db.execute(
                "SELECT 1 FROM phishguard_schema_migrations WHERE version = '003_admin_roles'"
            ).fetchone()
            if migrated or "admin_audit" in schema:
                raise AccessUnavailable
            user = db.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        except sqlite3.Error as fallback_error:
            raise AccessUnavailable from fallback_error
        return Access("user", False, 0, user[0]) if user is not None else None
    except sqlite3.Error as error:
        raise AccessUnavailable from error
    return Access(row[0], bool(row[1]), row[2], row[3]) if row is not None else None
