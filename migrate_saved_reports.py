"""Apply migration 004 to the explicitly selected existing PhishGuard database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

MIGRATION = Path(__file__).with_name("migrations") / "004_saved_analysis_reports.sql"


def migrate(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        if not db.execute(
            "SELECT 1 FROM phishguard_schema_migrations WHERE version = '003_admin_roles'"
        ).fetchone():
            raise ValueError("Apply migration 003_admin_roles first.")
        if not db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'analysis_history'"
        ).fetchone():
            raise ValueError("The selected database has no PhishGuard analysis history table.")
        if db.execute("SELECT json_valid('{}')").fetchone() != (1,):
            raise ValueError("The selected SQLite runtime must support JSON validation.")
        db.executescript(MIGRATION.read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Saved reports migration failed: {error}\n")
    print(f"Saved reports migration 004 verified for {args.database.resolve()}")
