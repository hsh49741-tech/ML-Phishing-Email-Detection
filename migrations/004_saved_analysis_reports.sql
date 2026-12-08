BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS saved_analysis_reports (
    analysis_id INTEGER PRIMARY KEY
        REFERENCES analysis_history(id) ON DELETE CASCADE,
    report_key TEXT NOT NULL UNIQUE CHECK (length(report_key) = 22),
    schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
    saved_at_utc INTEGER NOT NULL CHECK (saved_at_utc >= 0),
    expires_at_utc INTEGER NOT NULL CHECK (expires_at_utc > saved_at_utc),
    evidence_json TEXT NOT NULL CHECK (
        length(CAST(evidence_json AS BLOB)) BETWEEN 1 AND 65536
        AND json_valid(evidence_json)
        AND json_type(evidence_json) = 'object'
    ),
    restricted_json TEXT NOT NULL CHECK (
        length(CAST(restricted_json AS BLOB)) BETWEEN 1 AND 32768
        AND json_valid(restricted_json)
        AND json_type(restricted_json) = 'object'
    )
);

CREATE INDEX IF NOT EXISTS idx_saved_analysis_reports_expiry
    ON saved_analysis_reports(expires_at_utc);

INSERT INTO phishguard_schema_migrations (version)
VALUES ('004_saved_analysis_reports')
ON CONFLICT (version) DO NOTHING;

COMMIT;
