"""Confirm a local administrator role change for an existing PhishGuard account."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from access_control import AccessUnavailable, read_access
from database import DATABASE_PATH


def change_role(path, username, action, confirm=input, output=print):
    if action not in ("promote", "demote"):
        raise ValueError("Unknown role action.")
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        if not db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = '003_admin_roles'"
        ).fetchone():
            raise ValueError("Apply migration 003_admin_roles first.")
        target = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if target is None:
            raise ValueError("No account was found for that exact username.")
        user_id = target[0]
        phrase = action + " " + username
        output(f"Database: {Path(path).resolve()}")
        output(f"Account: {username!r}")
        if confirm(f"Type {phrase!r} to confirm: ") != phrase:
            output("No role was changed.")
            return False

        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM users WHERE id = ? AND username = ?", (user_id, username)).fetchone():
            raise ValueError("The account changed before confirmation. Run the command again.")
        access = read_access(db, user_id)
        role = "admin" if action == "promote" else "user"
        if access.role == role:
            output(f"The account already has the {role} role.")
            return False
        if access.disabled:
            raise ValueError("Re-enable the user before promoting the account.")
        if action == "demote" and db.execute(
            "SELECT COUNT(*) FROM account_access WHERE role = 'admin' AND disabled = 0"
        ).fetchone()[0] <= 1:
            raise ValueError("The last active administrator cannot be demoted.")
        db.execute(
            """
            INSERT INTO account_access (user_id, role, session_generation) VALUES (?, ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET role = excluded.role,
                session_generation = account_access.session_generation + 1
            """,
            (user_id, role),
        )
        db.execute("INSERT INTO admin_audit (target_id, action) VALUES (?, ?)", (user_id, action))
    output(f"{username!r} is now {role}. The account must sign in again.")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("promote", "demote"))
    parser.add_argument("--username", required=True, help="The exact existing username.")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    try:
        change_role(args.database, args.username, args.action)
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "\nRole change cancelled.\n")
    except AccessUnavailable:
        parser.exit(1, "Role change failed: authorization tables are unavailable.\n")
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Role change failed: {error}\n")
