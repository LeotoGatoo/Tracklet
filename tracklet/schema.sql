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

-- цели (минимум времени в категории за день) и лимиты (максимум)
CREATE TABLE IF NOT EXISTS goals (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,              -- goal | limit
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    minutes      INTEGER NOT NULL,
    scope        TEXT NOT NULL,              -- computer | phones | all
    warn_percent INTEGER NOT NULL DEFAULT 80, -- предупреждение о приближении к лимиту
    enabled      INTEGER NOT NULL DEFAULT 1,
    created_at   INTEGER NOT NULL,
    days         TEXT NOT NULL DEFAULT '1234567' -- дни недели, 1 — понедельник
);

-- показанные уведомления: каждое — не больше одного раза за день,
-- поэтому перезапуск программы и повторная синхронизация их не повторяют
CREATE TABLE IF NOT EXISTS goal_notifications (
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    day     TEXT NOT NULL,                   -- местная дата, ГГГГ-ММ-ДД
    event   TEXT NOT NULL,                   -- reached | warning | exceeded
    sent_at INTEGER NOT NULL,
    PRIMARY KEY (goal_id, day, event)
);

-- программы, приложения и сайты, которые не учитываются вовсе: не пишутся ни время, ни заголовки
CREATE TABLE IF NOT EXISTS excluded (
    kind TEXT NOT NULL,                      -- process | domain
    name TEXT NOT NULL,
    PRIMARY KEY (kind, name)
);
