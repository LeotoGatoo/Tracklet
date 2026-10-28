CREATE TABLE IF NOT EXISTS categories (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#8a94a6'
);

CREATE TABLE IF NOT EXISTS process_category (
    process     TEXT PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS domain_category (
    domain      TEXT PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS activity (
    id           INTEGER PRIMARY KEY,
    device       TEXT NOT NULL,
    process      TEXT NOT NULL,
    window_title TEXT,
    url          TEXT,
    domain       TEXT,
    started_at   INTEGER NOT NULL,
    ended_at     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_activity_started ON activity(started_at);
CREATE INDEX IF NOT EXISTS idx_activity_process ON activity(process);

CREATE TABLE IF NOT EXISTS devices (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   INTEGER NOT NULL,
    last_sync_at INTEGER,
    revoked_at   INTEGER,
    client_id    TEXT
);

CREATE INDEX IF NOT EXISTS idx_activity_device ON activity(device, started_at);

-- понятные названия приложений Android (на телефоне процесс — это имя пакета)
CREATE TABLE IF NOT EXISTS app_labels (
    process TEXT PRIMARY KEY,
    label   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- значки программ (kind = process) и сайтов (kind = domain), PNG 64×64
CREATE TABLE IF NOT EXISTS icons (
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    png  BLOB NOT NULL,
    PRIMARY KEY (kind, name)
);
