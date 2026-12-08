BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS account_access (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1) AND (role = 'user' OR disabled = 0)),
    session_generation INTEGER NOT NULL DEFAULT 0 CHECK (session_generation >= 0)
);

CREATE TABLE IF NOT EXISTS admin_audit (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER REFERENCES users(id),
    target_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL CHECK (action IN ('disable', 'enable', 'promote', 'demote')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((actor_id IS NULL) = (action IN ('promote', 'demote')))
);

INSERT INTO phishguard_schema_migrations (version)
VALUES ('003_admin_roles')
ON CONFLICT (version) DO NOTHING;

COMMIT;
