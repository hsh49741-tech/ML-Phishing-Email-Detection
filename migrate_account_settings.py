"""Apply the additive account settings migration to an existing PhishGuard database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from database import DATABASE_PATH

MIGRATION = Path(__file__).resolve().parent / "migrations" / "002_account_settings.sql"


def migrate(database_path):
    uri = Path(database_path).resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        users = connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'users'"
        ).fetchone()
        if not users:
            raise ValueError("The selected database is missing the PhishGuard users table.")
        connection.executescript(MIGRATION.read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Account settings migration failed: {error}\n")
    print(f"Account settings migration 002 verified for {args.database.resolve()}")
