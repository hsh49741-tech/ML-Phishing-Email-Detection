"""Delete expired saved analysis reports from an explicitly selected database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from saved_reports import utc_now


def prune(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        return db.execute(
            "DELETE FROM saved_analysis_reports WHERE expires_at_utc <= ?", (utc_now(),)
        ).rowcount


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = prune(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Saved reports cleanup failed: {error}\n")
    print(f"Expired saved reports deleted: {count}")
