# Administrator Account Activity

Open **Admin Dashboard → Account Activity** or go to `/admin/account-activity` while signed in as an administrator. Search the current directory by username or email. The status filter applies to current accounts, the event-type filter applies to lifecycle events, and the UTC date range applies to both. Each table has its own pagination.

The live account and administrator totals reflect the current database. Migration 006 captures the existing account count as a baseline. Registration and deletion counters start at zero and measure committed changes from that point forward. A database awaiting migration displays the existing directory and marks tracking as pending.

## Migration 006

Apply this migration to a disposable copy first. Applying it to a live database requires a separate approved maintenance window and a fresh verified backup. Run these commands from the PhishGuard project directory in PowerShell.

```powershell
$activityDb = 'C:\path\to\isolated-copy.db'
.\venv\Scripts\python.exe -B .\migrate_account_lifecycle.py --database $activityDb
```

The migration requires migration 005. It installs two new tables, indexes and transaction-bound `AFTER INSERT` and `AFTER DELETE` triggers on `users`. Existing rows establish the baseline without creating events. The triggers record successful writes to `users` and roll back with the account operation. Keep maintenance imports and restores outside the running installation unless the operator has explicitly accounted for their effect on the counters. The migration script verifies the required tables and triggers when rerun without resetting the baseline or counters.

For a live cutover, stop Flask, take an online SQLite backup to a separate path, verify integrity, foreign keys, and restoration, apply migration 006 to the explicitly selected live file, and verify the existing tables and counts before restarting Flask from the usual terminal. No additional Flask environment variable is required. The source deployment can be rolled back independently. Preserve the additive tables and triggers if the installation is to keep recording activity. A database restore would discard newer writes, so it is an explicit maintenance operation that requires preservation of any later data.

## Retention and privacy

Lifecycle rows contain an internal event ID, event type, and UTC time rounded to the minute. They have no account identifier or foreign key, username, email, password, IP address, report data or conversation content. These records do not join to the separate sign-in or administrative audit logs. In a small installation, timing can still be correlated with outside information, so access remains restricted to administrators.

The page filters out events when they reach 90 days. Run the pruning command daily after activation to remove expired detail records from storage. It prints only the number removed. It leaves cumulative counters and the original tables intact.

```powershell
.\venv\Scripts\python.exe -B .\prune_account_lifecycle.py --database $activityDb
```

The cumulative counters are retained for the life of the installation. Backup copies follow the operator’s backup retention policy.

Existing sign-in logs remain separate. They retain the submitted email, result and timestamp, and have no automatic pruning schedule. On account deletion, the foreign key is cleared while those fields remain. Those rows are not reliable evidence of registration or deletion. Web administrators do not gain access to another user’s email content, History details, saved reports, or AI conversations. Existing administrator and audit-linked account protections continue to apply.
