BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS account_lifecycle_totals (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    started_at_utc INTEGER NOT NULL CHECK (started_at_utc > 0),
    baseline_accounts INTEGER NOT NULL CHECK (baseline_accounts >= 0),
    registrations INTEGER NOT NULL DEFAULT 0 CHECK (registrations >= 0),
    deletions INTEGER NOT NULL DEFAULT 0 CHECK (deletions >= 0)
);

CREATE TABLE IF NOT EXISTS account_lifecycle_events (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL CHECK (event_type IN ('created', 'deleted')),
    occurred_at_utc INTEGER NOT NULL CHECK (occurred_at_utc >= 0 AND occurred_at_utc % 60 = 0)
);

CREATE INDEX IF NOT EXISTS idx_lifecycle_events_time
    ON account_lifecycle_events (occurred_at_utc, id);
CREATE INDEX IF NOT EXISTS idx_lifecycle_events_type_time
    ON account_lifecycle_events (event_type, occurred_at_utc, id);

INSERT INTO account_lifecycle_totals (id, started_at_utc, baseline_accounts)
VALUES (1, unixepoch(), (SELECT COUNT(*) FROM users))
ON CONFLICT (id) DO NOTHING;

-- Existing rows establish the baseline. Only subsequent committed writes create events.
CREATE TRIGGER IF NOT EXISTS account_lifecycle_user_created
AFTER INSERT ON users
BEGIN
    UPDATE account_lifecycle_totals SET registrations = registrations + 1 WHERE id = 1;
    SELECT CASE WHEN changes() <> 1 THEN RAISE(ABORT, 'Account lifecycle totals unavailable') END;
    INSERT INTO account_lifecycle_events (event_type, occurred_at_utc)
    VALUES ('created', unixepoch() / 60 * 60);
END;

CREATE TRIGGER IF NOT EXISTS account_lifecycle_user_deleted
AFTER DELETE ON users
BEGIN
    UPDATE account_lifecycle_totals SET deletions = deletions + 1 WHERE id = 1;
    SELECT CASE WHEN changes() <> 1 THEN RAISE(ABORT, 'Account lifecycle totals unavailable') END;
    INSERT INTO account_lifecycle_events (event_type, occurred_at_utc)
    VALUES ('deleted', unixepoch() / 60 * 60);
END;

INSERT INTO phishguard_schema_migrations (version) VALUES ('006_account_lifecycle')
ON CONFLICT (version) DO NOTHING;

COMMIT;
