"""Apply the additive admin roles migration to an existing PhishGuard database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from database import DATABASE_PATH

MIGRATION = Path(__file__).with_name("migrations") / "003_admin_roles.sql"


def migrate(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        if not db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = '002_account_settings'"
        ).fetchone():
            raise ValueError("Apply migration 002_account_settings first.")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'users' AND type = 'table'").fetchone():
            raise ValueError("The selected database is missing the PhishGuard users table.")
        db.executescript(MIGRATION.read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Admin migration failed: {error}\n")
    print(f"Admin migration 003 verified for {args.database.resolve()}")
