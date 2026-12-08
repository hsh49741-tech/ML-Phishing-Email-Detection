BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS account_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    language TEXT CHECK (language IN ('en', 'ar')),
    motion TEXT NOT NULL DEFAULT 'system' CHECK (motion IN ('system', 'reduced', 'full')),
    password_window INTEGER NOT NULL DEFAULT 0,
    password_attempts INTEGER NOT NULL DEFAULT 0 CHECK (password_attempts >= 0)
);

CREATE TABLE IF NOT EXISTS phishguard_schema_migrations (
    version TEXT PRIMARY KEY NOT NULL,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO phishguard_schema_migrations (version)
VALUES ('002_account_settings')
ON CONFLICT (version) DO NOTHING;

COMMIT;
