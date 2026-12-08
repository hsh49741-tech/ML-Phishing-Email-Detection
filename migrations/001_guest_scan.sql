BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS guest_scan_claims (
    token_hash TEXT PRIMARY KEY NOT NULL,
    expires_at INTEGER NOT NULL,
    claimed_at INTEGER
);

CREATE INDEX IF NOT EXISTS guest_scan_claims_expiry
    ON guest_scan_claims (expires_at);

CREATE TABLE IF NOT EXISTS guest_scan_rate_limits (
    bucket TEXT PRIMARY KEY NOT NULL,
    expires_at INTEGER NOT NULL,
    hits INTEGER NOT NULL CHECK (hits > 0)
);

CREATE INDEX IF NOT EXISTS guest_scan_rate_limits_expiry
    ON guest_scan_rate_limits (expires_at);

CREATE TABLE IF NOT EXISTS phishguard_schema_migrations (
    version TEXT PRIMARY KEY NOT NULL,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO phishguard_schema_migrations (version)
VALUES ('001_guest_scan')
ON CONFLICT (version) DO NOTHING;

COMMIT;
