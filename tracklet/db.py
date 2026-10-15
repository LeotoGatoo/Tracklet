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
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    columns = [r["name"] for r in conn.execute("PRAGMA table_info(activity)")]
    if "domain" not in columns:
        conn.execute("ALTER TABLE activity ADD COLUMN domain TEXT")
    return conn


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


def get_activity(conn, start, end):
    return conn.execute(
        "SELECT * FROM activity WHERE started_at >= ? AND started_at < ? ORDER BY started_at",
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
        "SELECT pc.process AS name, c.id AS category_id, c.name AS category"
        " FROM process_category pc JOIN categories c ON c.id = pc.category_id ORDER BY pc.process"
    ).fetchall()
    domains = conn.execute(
        "SELECT dc.domain AS name, c.id AS category_id, c.name AS category"
        " FROM domain_category dc JOIN categories c ON c.id = dc.category_id ORDER BY dc.domain"
    ).fetchall()
    return {"processes": [dict(r) for r in processes], "domains": [dict(r) for r in domains]}


def seed_defaults(conn):
    if conn.execute("SELECT 1 FROM categories LIMIT 1").fetchone():
        return
    ids = {name: add_category(conn, name, color) for name, color in DEFAULT_CATEGORIES}
    for process, name in DEFAULT_PROCESSES.items():
        set_process_category(conn, process, ids[name])
    for domain, name in DEFAULT_DOMAINS.items():
        set_domain_category(conn, domain, ids[name])


def time_by_category(conn, start, end):
    return conn.execute(
        "SELECT COALESCE(c.name, 'Без категории') AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ?"
        " GROUP BY category ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


def time_by_process(conn, start, end):
    return conn.execute(
        "SELECT a.process AS process, c.name AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a"
        " LEFT JOIN process_category pc ON pc.process = a.process"
        " LEFT JOIN categories c ON c.id = pc.category_id"
        " WHERE a.started_at >= ? AND a.started_at < ?"
        " GROUP BY a.process ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


def time_buckets(conn, start, end, step):
    rows = conn.execute(
        "SELECT a.started_at AS s, a.ended_at AS e, c.name AS category, c.color AS color"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ?",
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


def time_by_domain(conn, start, end):
    return conn.execute(
        "SELECT a.domain AS domain, c.name AS category, c.color AS color,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.started_at >= ? AND a.started_at < ? AND a.domain IS NOT NULL"
        " GROUP BY a.domain ORDER BY seconds DESC",
        (start, end),
    ).fetchall()


def add_device(conn, name, token_hash, now, reserved=()):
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
    return conn.execute("SELECT * FROM devices WHERE token_hash = ?", (token_hash,)).fetchone()


def list_devices(conn):
    return conn.execute(
        "SELECT id, name, created_at, last_sync_at FROM devices ORDER BY created_at"
    ).fetchall()


def delete_device(conn, device_id):
    cur = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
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
        conn.execute("UPDATE devices SET last_sync_at = ? WHERE id = ?", (now, device["id"]))
