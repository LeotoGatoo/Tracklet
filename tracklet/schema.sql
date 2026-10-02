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
