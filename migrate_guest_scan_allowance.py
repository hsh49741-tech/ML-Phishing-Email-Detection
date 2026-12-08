"""Apply migration 005 to an explicitly selected PhishGuard database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


VERSION = "005_guest_scan_allowance"


def migrate(database_path):
    uri = Path(database_path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = '001_guest_scan'"
        ).fetchone():
            raise ValueError("Apply migration 001_guest_scan first.")
        if db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = ?", (VERSION,)
        ).fetchone():
            db.execute("SELECT successful_scans FROM guest_scan_claims LIMIT 0")
            return

        db.execute("""
            ALTER TABLE guest_scan_claims ADD COLUMN successful_scans INTEGER NOT NULL
            DEFAULT 0 CHECK (successful_scans IN (0, 1, 2, 3))
        """)
        db.execute("UPDATE guest_scan_claims SET successful_scans = 1 WHERE claimed_at IS NOT NULL")
        db.execute("INSERT INTO phishguard_schema_migrations (version) VALUES (?)", (VERSION,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Guest scan migration 005 failed: {error}\n")
    print(f"Guest scan migration 005 verified for {args.database.resolve()}")
