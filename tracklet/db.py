import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = Path(__file__).with_name("schema.sql")

# приоритет: правило для домена, затем правило для процесса
CATEGORY_JOINS = (
    " LEFT JOIN domain_category dc ON dc.domain = a.domain"
    " LEFT JOIN process_category pc ON pc.process = a.process"
    " LEFT JOIN categories c ON c.id = COALESCE(dc.category_id, pc.category_id)"
)

# Записи компьютера и телефонов лежат в одной таблице и различаются полем device.
# Устройство считается телефоном, если оно есть в таблице devices (в том числе отключённое).
SCOPES = {
    "all": "",
    "computer": " AND a.device NOT IN (SELECT name FROM devices)",
    "phones": " AND a.device IN (SELECT name FROM devices)",
}

DEFAULTS_VERSION = 2
DEFAULT_CATEGORIES = [
    ("Разработка", "#5b8def"),
    ("Учёба", "#3fb68b"),
    ("Общение", "#e8a33d"),
    ("Развлечения", "#d9647a"),
    ("Прочее", "#8a94a6"),
]
DEFAULT_PROCESSES = {
    "code.exe": "Разработка",
    "pycharm64.exe": "Разработка",
    "windowsterminal.exe": "Разработка",
    "telegram.exe": "Общение",
    "discord.exe": "Общение",
    "steam.exe": "Развлечения",
    "spotify.exe": "Развлечения",
    "winword.exe": "Учёба",
    "powerpnt.exe": "Учёба",
    # Android
    "org.telegram.messenger": "Общение",
    "com.whatsapp": "Общение",
    "com.vkontakte.android": "Общение",
    "com.discord": "Общение",
    "com.google.android.gm": "Общение",
    "com.google.android.youtube": "Развлечения",
    "com.zhiliaoapp.musically": "Развлечения",
    "com.instagram.android": "Развлечения",
    "com.spotify.music": "Развлечения",
    "ru.yandex.music": "Развлечения",
    "com.google.android.apps.docs": "Учёба",
    "com.duolingo": "Учёба",
}
DEFAULT_DOMAINS = {
    "github.com": "Разработка",
    "stackoverflow.com": "Разработка",
    "youtube.com": "Развлечения",
    "twitch.tv": "Развлечения",
    "web.telegram.org": "Общение",
    "wikipedia.org": "Учёба",
}


def connect(path):
    # FastAPI может открыть соединение в одном потоке, а выполнить запрос в другом.
    # Одно соединение используется только одним запросом и по очереди, поэтому проверку потока отключаем.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    add_missing_column(conn, "activity", "domain", "TEXT")
    add_missing_column(conn, "devices", "revoked_at", "INTEGER")
    return conn


def add_missing_column(conn, table, column, column_type):
    columns = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    conn.commit()


def domain_of(url):
    if not url:
        return None
    host = urlsplit(url).hostname
    if host and host.startswith("www."):
        host = host[4:]
    return host


def add_activity(conn, device, process, title, url, started_at, ended_at):
    cur = conn.execute(
        "INSERT INTO activity (device, process, window_title, url, domain, started_at, ended_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (device, process, title, url, domain_of(url), started_at, ended_at),
    )
    conn.commit()
    return cur.lastrowid


def get_activity(conn, start, end, scope="all"):
    return conn.execute(
        "SELECT * FROM activity a WHERE a.started_at >= ? AND a.started_at < ?" + SCOPES[scope] +
        " ORDER BY a.started_at",
        (start, end),
    ).fetchall()


def add_category(conn, name, color=None):
    if color is None:
        cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
    else:
        cur = conn.execute("INSERT INTO categories (name, color) VALUES (?, ?)", (name, color))
    conn.commit()
    return cur.lastrowid


def list_categories(conn):
    return conn.execute("SELECT * FROM categories ORDER BY name").fetchall()


def delete_category(conn, category_id):
    cur = conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    conn.commit()
    return cur.rowcount > 0


def set_process_category(conn, process, category_id):
    conn.execute(
        "INSERT INTO process_category (process, category_id) VALUES (?, ?)"
        " ON CONFLICT(process) DO UPDATE SET category_id = excluded.category_id",
        (process, category_id),
    )
    conn.commit()


def set_domain_category(conn, domain, category_id):
    conn.execute(
        "INSERT INTO domain_category (domain, category_id) VALUES (?, ?)"
        " ON CONFLICT(domain) DO UPDATE SET category_id = excluded.category_id",
        (domain, category_id),
    )
    conn.commit()


def delete_process_rule(conn, process):
    cur = conn.execute("DELETE FROM process_category WHERE process = ?", (process,))
    conn.commit()
    return cur.rowcount > 0


def delete_domain_rule(conn, domain):
    cur = conn.execute("DELETE FROM domain_category WHERE domain = ?", (domain,))
    conn.commit()
    return cur.rowcount > 0


def list_rules(conn):
    processes = conn.execute(
        "SELECT pc.process AS name, l.label AS label, c.id AS category_id, c.name AS category"
        " FROM process_category pc JOIN categories c ON c.id = pc.category_id"
        " LEFT JOIN app_labels l ON l.process = pc.process"
        " ORDER BY COALESCE(l.label, pc.process)"
    ).fetchall()
    domains = conn.execute(
        "SELECT dc.domain AS name, c.id AS category_id, c.name AS category"
        " FROM domain_category dc JOIN categories c ON c.id = dc.category_id ORDER BY dc.domain"
    ).fetchall()
    return {"processes": [dict(r) for r in processes], "domains": [dict(r) for r in domains]}


# Набор по умолчанию дополняется при обновлении программы (DEFAULTS_VERSION).
# Добавляются только правила, которых ещё нет, и только для существующих категорий,
# поэтому правила пользователя не перезаписываются.
def seed_defaults(conn):
    version = int(get_meta(conn, "defaults_version", 0))
    if version >= DEFAULTS_VERSION:
        return
    if not conn.execute("SELECT 1 FROM categories LIMIT 1").fetchone():
        for name, color in DEFAULT_CATEGORIES:
            add_category(conn, name, color)
    ids = {r["name"]: r["id"] for r in list_categories(conn)}
    for process, name in DEFAULT_PROCESSES.items():
        has_rule = conn.execute("SELECT 1 FROM process_category WHERE process = ?", (process,)).fetchone()
        if name in ids and not has_rule:
            set_process_category(conn, process, ids[name])
    for domain, name in DEFAULT_DOMAINS.items():
        has_rule = conn.execute("SELECT 1 FROM domain_category WHERE domain = ?", (domain,)).fetchone()
        if name in ids and not has_rule:
            set_domain_category(conn, domain, ids[name])
    set_meta(conn, "defaults_version", DEFAULTS_VERSION)


# Данные, присланные с телефона до появления таблицы app_labels, уже содержат названия
# в поле window_title — переносим их один раз.
def backfill_labels(conn):
    if get_meta(conn, "labels_backfilled"):
        return
    conn.execute(
        "INSERT OR IGNORE INTO app_labels (process, label)"
        " SELECT process, MAX(window_title) FROM activity"
        " WHERE device IN (SELECT name FROM devices) AND window_title IS NOT NULL"
        " GROUP BY process"
    )
    set_meta(conn, "labels_backfilled", 1)


def time_by_category(conn, start, end, scope="all"):
    return conn.execute(
        "SELECT COALESCE(c.name, 'Без категории') AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ?" + SCOPES[scope] +
        " GROUP BY category ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


def time_by_process(conn, start, end, scope="all"):
    return conn.execute(
        "SELECT a.process AS process, l.label AS label, c.name AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a"
        " LEFT JOIN process_category pc ON pc.process = a.process"
        " LEFT JOIN categories c ON c.id = pc.category_id"
        " LEFT JOIN app_labels l ON l.process = a.process"
        " WHERE a.started_at >= ? AND a.started_at < ?" + SCOPES[scope] +
        " GROUP BY a.process ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


def time_buckets(conn, start, end, step, scope="all"):
    rows = conn.execute(
        "SELECT a.started_at AS s, a.ended_at AS e, c.name AS category, c.color AS color"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ?" + SCOPES[scope],
        (start, end),
    ).fetchall()
    buckets = {}
    for r in rows:
        t = r["s"]
        while t < r["e"]:
            index = (t - start) // step
            piece_end = min(r["e"], start + (index + 1) * step)
            slot = buckets.setdefault(index, {})
            key = (r["category"], r["color"])
            slot[key] = slot.get(key, 0) + (piece_end - t)
            t = piece_end
    result = []
    for index in sorted(buckets):
        slot = buckets[index]
        (category, color), _ = max(slot.items(), key=lambda kv: kv[1])
        result.append({
            "index": index,
            "seconds": sum(slot.values()),
            "category": category,
            "color": color,
        })
    return result


def time_by_domain(conn, start, end, scope="all"):
    return conn.execute(
        "SELECT a.domain AS domain, c.name AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ? AND a.domain IS NOT NULL" + SCOPES[scope] +
        " GROUP BY a.domain ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


# Если отключённое устройство подключают заново под тем же именем,
# это то же устройство: оно получает новый токен и продолжает свою историю.
def add_device(conn, name, token_hash, now, reserved=()):
    revoked = conn.execute(
        "SELECT id FROM devices WHERE name = ? AND revoked_at IS NOT NULL", (name,)
    ).fetchone()
    if revoked:
        conn.execute(
            "UPDATE devices SET token_hash = ?, revoked_at = NULL WHERE id = ?", (token_hash, revoked["id"])
        )
        conn.commit()
        return revoked["id"], name

    taken = {r["name"] for r in conn.execute("SELECT name FROM devices")} | set(reserved)
    unique, n = name, 2
    while unique in taken:
        unique = f"{name} {n}"
        n += 1
    cur = conn.execute(
        "INSERT INTO devices (name, token_hash, created_at) VALUES (?, ?, ?)",
        (unique, token_hash, now),
    )
    conn.commit()
    return cur.lastrowid, unique


def device_by_token_hash(conn, token_hash):
    return conn.execute(
        "SELECT * FROM devices WHERE token_hash = ? AND revoked_at IS NULL", (token_hash,)
    ).fetchone()


def list_devices(conn):
    return conn.execute(
        "SELECT id, name, created_at, last_sync_at FROM devices WHERE revoked_at IS NULL ORDER BY created_at"
    ).fetchall()


# Устройство не удаляется, а помечается отключённым: его токен перестаёт действовать,
# а уже полученная статистика по-прежнему считается статистикой телефона.
def revoke_device(conn, device_id, now):
    cur = conn.execute(
        "UPDATE devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (now, device_id)
    )
    conn.commit()
    return cur.rowcount > 0


# Телефон присылает время по часам: за каждый час — полный список приложений.
# Час, присланный повторно, полностью заменяет старые записи этого часа.
def save_hourly_usage(conn, device, hours, now):
    with conn:
        for hour in hours:
            conn.execute(
                "DELETE FROM activity WHERE device = ? AND started_at = ?", (device["name"], hour["start"])
            )
            for app in hour["apps"]:
                conn.execute(
                    "INSERT INTO activity (device, process, window_title, url, domain, started_at, ended_at)"
                    " VALUES (?, ?, ?, NULL, NULL, ?, ?)",
                    (device["name"], app["package"], app["label"], hour["start"], hour["start"] + app["seconds"]),
                )
                conn.execute(
                    "INSERT INTO app_labels (process, label) VALUES (?, ?)"
                    " ON CONFLICT(process) DO UPDATE SET label = excluded.label",
                    (app["package"], app["label"]),
                )
        conn.execute("UPDATE devices SET last_sync_at = ? WHERE id = ?", (now, device["id"]))
