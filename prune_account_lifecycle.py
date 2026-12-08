"""Remove expired lifecycle event details while preserving cumulative counters."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from account_lifecycle import event_cutoff, tracking_totals


def prune(path):
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if tracking_totals(db) is None:
            raise ValueError("Apply migration 006_account_lifecycle first.")
        return db.execute(
            "DELETE FROM account_lifecycle_events WHERE occurred_at_utc <= ?", (event_cutoff(),)
        ).rowcount


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        removed = prune(args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Account lifecycle pruning failed: {error}\n")
    print(f"Expired account lifecycle events deleted: {removed}")
