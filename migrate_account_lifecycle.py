"""Apply migration 006 to an explicitly selected PhishGuard database."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from account_lifecycle import VERSION

MIGRATION = Path(__file__).with_name("migrations") / "006_account_lifecycle.sql"


def migrate(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        if not db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = '005_guest_scan_allowance'"
        ).fetchone():
            raise ValueError("Apply migration 005_guest_scan_allowance first.")
        if db.execute("SELECT 1 FROM phishguard_schema_migrations WHERE version = ?", (VERSION,)).fetchone():
            if db.execute("SELECT 1 FROM account_lifecycle_totals WHERE id = 1").fetchone() is None:
                raise ValueError("Account lifecycle baseline is missing.")
            db.execute("SELECT event_type, occurred_at_utc FROM account_lifecycle_events LIMIT 0")
            triggers = db.execute(
                """SELECT COUNT(*) FROM sqlite_schema WHERE type='trigger' AND tbl_name='users'
                   AND name IN ('account_lifecycle_user_created', 'account_lifecycle_user_deleted')"""
            ).fetchone()[0]
            if triggers != 2:
                raise ValueError("An account lifecycle trigger is missing. Review database recovery before continuing.")
            return
        db.executescript(MIGRATION.read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Account lifecycle migration 006 failed: {error}\n")
    print(f"Account lifecycle migration 006 verified for {args.database.resolve()}")
