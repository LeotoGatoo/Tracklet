import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from tracklet.defaults import DEFAULT_CATEGORIES, DEFAULTS_VERSION, DOMAIN_RULES, PROCESS_RULES

SCHEMA = Path(__file__).with_name("schema.sql")

# Приоритет: правило для домена, затем правило для процесса.
# Правило домена действует и на поддомены; из подходящих берётся самое длинное, то есть самое точное:
# для «mail.google.com» правило «mail.google.com» важнее правила «google.com».
DOMAIN_CATEGORY = (
    "(SELECT dc.category_id FROM domain_category dc"
    " WHERE a.domain = dc.domain OR a.domain LIKE '%.' || dc.domain"
    " ORDER BY LENGTH(dc.domain) DESC LIMIT 1)"
)
CATEGORY_JOINS = (
    " LEFT JOIN process_category pc ON pc.process = a.process"
    " LEFT JOIN categories c ON c.id = COALESCE(" + DOMAIN_CATEGORY + ", pc.category_id)"
)

# Записи компьютера и телефонов лежат в одной таблице и различаются полем device.
# Устройство считается телефоном, если оно есть в таблице devices (в том числе отключённое).
SCOPES = {
    "all": "",
    "computer": " AND a.device NOT IN (SELECT name FROM devices)",
    "phones": " AND a.device IN (SELECT name FROM devices)",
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
    add_missing_column(conn, "devices", "client_id", "TEXT")
    add_missing_column(conn, "goals", "days", "TEXT NOT NULL DEFAULT '1234567'")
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


# Перенос настроек между компьютерами: категории и правила, без статистики.
# Правила ссылаются на категории по названию, потому что номера категорий в разных базах разные.
def export_settings(conn):
    rules = conn.execute(
        "SELECT 'process' AS kind, pc.process AS name, c.name AS category"
        " FROM process_category pc JOIN categories c ON c.id = pc.category_id"
        " UNION ALL"
        " SELECT 'domain', dc.domain, c.name"
        " FROM domain_category dc JOIN categories c ON c.id = dc.category_id"
    ).fetchall()
    return {
        "format": "tracklet-settings",
        "version": 1,
        "categories": [{"name": r["name"], "color": r["color"]} for r in list_categories(conn)],
        "process_rules": {r["name"]: r["category"] for r in rules if r["kind"] == "process"},
        "domain_rules": {r["name"]: r["category"] for r in rules if r["kind"] == "domain"},
    }


# replace=False — добавить к своим: недостающие категории и правила добавляются, свои не меняются.
# replace=True — заменить: все категории и правила удаляются и загружаются из файла.
def import_settings(conn, data, replace):
    added = {"categories": 0, "rules": 0, "skipped": 0}
    with conn:
        if replace:
            conn.execute("DELETE FROM process_category")
            conn.execute("DELETE FROM domain_category")
            conn.execute("DELETE FROM categories")
        ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories")}
        for category in data["categories"]:
            if category["name"] not in ids:
                cur = conn.execute(
                    "INSERT INTO categories (name, color) VALUES (?, ?)", (category["name"], category["color"])
                )
                ids[category["name"]] = cur.lastrowid
                added["categories"] += 1
        for table, column, rules in (
            ("process_category", "process", data["process_rules"]),
            ("domain_category", "domain", data["domain_rules"]),
        ):
            for name, category in rules.items():
                exists = conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (name,)).fetchone()
                if exists or category not in ids:
                    added["skipped"] += 1
                    continue
                conn.execute(f"INSERT INTO {table} ({column}, category_id) VALUES (?, ?)", (name, ids[category]))
                added["rules"] += 1
    return added


# Набор по умолчанию (tracklet/defaults.py) применяется по версиям: в новой базе — целиком,
# при обновлении — только то, что появилось после уже применённой версии.
def seed_defaults(conn):
    version = int(get_meta(conn, "defaults_version", 0))
    if version >= DEFAULTS_VERSION:
        return
    fresh = not conn.execute("SELECT 1 FROM categories LIMIT 1").fetchone()
    existing = {r["name"] for r in list_categories(conn)}
    for name, color, since in DEFAULT_CATEGORIES:
        # базовые категории создаются только в новой базе: в старой пользователь мог их удалить
        if name not in existing and (fresh or since > max(version, 1)):
            add_category(conn, name, color)

    ids = {r["name"]: r["id"] for r in list_categories(conn)}
    for since in sorted(PROCESS_RULES):
        if since <= version:
            continue
        for process, name in PROCESS_RULES[since].items():
            has_rule = conn.execute("SELECT 1 FROM process_category WHERE process = ?", (process,)).fetchone()
            if name in ids and not has_rule:
                set_process_category(conn, process, ids[name])
    for since in sorted(DOMAIN_RULES):
        if since <= version:
            continue
        for domain, name in DOMAIN_RULES[since].items():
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
# Телефон присылает постоянный идентификатор (client_id), который не стирается при отключении.
# Повторное подключение того же телефона продолжает его историю: старая запись получает новый токен,
# а старый токен перестаёт действовать. Другой телефон той же модели будет отдельным устройством.
def add_device(conn, name, token_hash, now, reserved=(), client_id=None):
    same = None
    if client_id:
        same = conn.execute("SELECT id, name FROM devices WHERE client_id = ?", (client_id,)).fetchone()
        if same is None:
            # устройство подключено до появления client_id — узнаём его по имени
            same = conn.execute(
                "SELECT id, name FROM devices WHERE name = ? AND client_id IS NULL", (name,)
            ).fetchone()
    else:
        same = conn.execute(
            "SELECT id, name FROM devices WHERE name = ? AND revoked_at IS NOT NULL AND client_id IS NULL", (name,)
        ).fetchone()
    if same:
        conn.execute(
            "UPDATE devices SET token_hash = ?, revoked_at = NULL, client_id = COALESCE(?, client_id) WHERE id = ?",
            (token_hash, client_id, same["id"]),
        )
        conn.commit()
        return same["id"], same["name"]

    taken = {r["name"] for r in conn.execute("SELECT name FROM devices")} | set(reserved)
    unique, n = name, 2
    while unique in taken:
        unique = f"{name} {n}"
        n += 1
    cur = conn.execute(
        "INSERT INTO devices (name, token_hash, created_at, client_id) VALUES (?, ?, ?, ?)",
        (unique, token_hash, now, client_id),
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
    # приложения из списка «не учитывать» компьютер не сохраняет, даже если телефон их прислал
    excluded = excluded_sets(conn)[0]
    with conn:
        for hour in hours:
            conn.execute(
                "DELETE FROM activity WHERE device = ? AND started_at = ?", (device["name"], hour["start"])
            )
            for app in hour["apps"]:
                if app["package"] in excluded:
                    continue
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


def get_icon(conn, kind, name):
    row = conn.execute("SELECT png FROM icons WHERE kind = ? AND name = ?", (kind, name)).fetchone()
    return row["png"] if row else None


def save_icon(conn, kind, name, png):
    conn.execute(
        "INSERT INTO icons (kind, name, png) VALUES (?, ?, ?)"
        " ON CONFLICT(kind, name) DO UPDATE SET png = excluded.png",
        (kind, name, png),
    )
    conn.commit()


def missing_icons(conn, kind, names):
    have = {r["name"] for r in conn.execute("SELECT name FROM icons WHERE kind = ?", (kind,))}
    return sorted(set(names) - have)


def get_label(conn, process):
    row = conn.execute("SELECT label FROM app_labels WHERE process = ?", (process,)).fetchone()
    return row["label"] if row else None


def save_label(conn, process, label):
    conn.execute(
        "INSERT INTO app_labels (process, label) VALUES (?, ?)"
        " ON CONFLICT(process) DO UPDATE SET label = excluded.label",
        (process, label),
    )
    conn.commit()


# Время по категориям за интервал с обрезкой по его границам: сегмент 23:50–00:20
# попадает в сегодняшний день только своими 20 минутами. Нужно для дневных целей и лимитов.
def category_seconds(conn, start, end, scope="all"):
    rows = conn.execute(
        "SELECT c.id AS category_id, SUM(MIN(a.ended_at, ?) - MAX(a.started_at, ?)) AS seconds"
        " FROM activity a" + CATEGORY_JOINS +
        " WHERE a.ended_at > ? AND a.started_at < ?" + SCOPES[scope] +
        " GROUP BY c.id",
        (end, start, start, end),
    ).fetchall()
    return {r["category_id"]: r["seconds"] for r in rows}


# Категория одной программы или сайта — тем же SQL, что и для сохранённых записей,
# чтобы для ещё не записанного сегмента действовали те же правила и тот же приоритет.
def category_of(conn, process, domain):
    row = conn.execute(
        "SELECT c.id AS id FROM (SELECT ? AS process, ? AS domain) a" + CATEGORY_JOINS, (process, domain)
    ).fetchone()
    return row["id"]


def list_goals(conn):
    return conn.execute(
        "SELECT g.*, c.name AS category, c.color AS color FROM goals g"
        " JOIN categories c ON c.id = g.category_id ORDER BY g.enabled DESC, g.kind, c.name"
    ).fetchall()


def get_goal(conn, goal_id):
    return conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()


ALL_DAYS = "1234567"


def add_goal(conn, kind, category_id, minutes, scope, warn_percent, enabled, now, days=ALL_DAYS):
    cur = conn.execute(
        "INSERT INTO goals (kind, category_id, minutes, scope, warn_percent, enabled, created_at, days)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, category_id, minutes, scope, warn_percent, int(enabled), now, days),
    )
    conn.commit()
    return cur.lastrowid


# Если поменялись порог, категория или устройства, сегодняшние уведомления по цели сбрасываются:
# старые относились к другим условиям, а для новых предупреждение должно прийти заново.
def update_goal(conn, goal_id, kind, category_id, minutes, scope, warn_percent, enabled, today, days=ALL_DAYS):
    old = get_goal(conn, goal_id)
    if old is None:
        return False
    with conn:
        conn.execute(
            "UPDATE goals SET kind = ?, category_id = ?, minutes = ?, scope = ?, warn_percent = ?, enabled = ?,"
            " days = ? WHERE id = ?",
            (kind, category_id, minutes, scope, warn_percent, int(enabled), days, goal_id),
        )
        changed = (old["kind"], old["category_id"], old["minutes"], old["scope"], old["warn_percent"], old["days"]) != (
            kind, category_id, minutes, scope, warn_percent, days
        )
        if changed:
            conn.execute("DELETE FROM goal_notifications WHERE goal_id = ? AND day = ?", (goal_id, today))
    return True


def delete_goal(conn, goal_id):
    cur = conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
    conn.commit()
    return cur.rowcount > 0


# Отметка «уведомление показано». Возвращает True, только если отметки ещё не было —
# это и гарантирует, что каждое уведомление появится один раз за день.
def mark_notified(conn, goal_id, day, event, now):
    cur = conn.execute(
        "INSERT OR IGNORE INTO goal_notifications (goal_id, day, event, sent_at) VALUES (?, ?, ?, ?)",
        (goal_id, day, event, now),
    )
    conn.commit()
    return cur.rowcount == 1


def notified_events(conn, day):
    rows = conn.execute("SELECT goal_id, event FROM goal_notifications WHERE day = ?", (day,)).fetchall()
    result = {}
    for r in rows:
        result.setdefault(r["goal_id"], set()).add(r["event"])
    return result


def last_phone_sync(conn):
    return conn.execute("SELECT MAX(last_sync_at) AS t FROM devices WHERE revoked_at IS NULL").fetchone()["t"]


# Настройки, которые нужны телефону для своей проверки целей: категории, правила для приложений
# и цели с областью «телефон». Правила для программ компьютера и для сайтов телефону не нужны —
# по принципу минимизации они не передаются.
def phone_config(conn):
    rules = conn.execute("SELECT process, category_id FROM process_category").fetchall()
    phone_goals = conn.execute(
        "SELECT id, kind, category_id, minutes, warn_percent, enabled, days FROM goals WHERE scope = 'phones'"
    ).fetchall()
    excluded = conn.execute("SELECT name FROM excluded WHERE kind = 'process'").fetchall()
    return {
        "excluded": [r["name"] for r in excluded if not r["name"].endswith((".exe", ".bin"))],
        "categories": [{"id": r["id"], "name": r["name"], "color": r["color"]} for r in list_categories(conn)],
        "rules": {r["process"]: r["category_id"] for r in rules if not r["process"].endswith((".exe", ".bin"))},
        "goals": [dict(r, enabled=bool(r["enabled"])) for r in phone_goals],
    }


# ----- «не учитывать» -----

def excluded_sets(conn):
    rows = conn.execute("SELECT kind, name FROM excluded").fetchall()
    return ({r["name"] for r in rows if r["kind"] == "process"}, {r["name"] for r in rows if r["kind"] == "domain"})


# как и правила категорий, исключение сайта действует и на его поддомены
def domain_excluded(domain, domains):
    return domain is not None and any(domain == d or domain.endswith("." + d) for d in domains)


def list_excluded(conn):
    processes, domains = excluded_sets(conn)
    labels = {r["process"]: r["label"] for r in conn.execute("SELECT process, label FROM app_labels")}
    return {
        "processes": [{"name": p, "label": labels.get(p)} for p in sorted(processes)],
        "domains": sorted(domains),
    }


# Уже записанное по программе или сайту удаляется сразу: раз пользователь не хочет это учитывать,
# в истории не должно оставаться ни времени, ни заголовков окон.
def add_excluded(conn, kind, name):
    with conn:
        conn.execute("INSERT OR IGNORE INTO excluded (kind, name) VALUES (?, ?)", (kind, name))
        if kind == "process":
            cur = conn.execute("DELETE FROM activity WHERE process = ?", (name,))
        else:
            cur = conn.execute("DELETE FROM activity WHERE domain = ? OR domain LIKE ?", (name, "%." + name))
    return cur.rowcount


def remove_excluded(conn, kind, name):
    cur = conn.execute("DELETE FROM excluded WHERE kind = ? AND name = ?", (kind, name))
    conn.commit()
    return cur.rowcount > 0


# ----- выгрузка и удаление данных -----

def export_rows(conn, start, end):
    return conn.execute(
        "SELECT a.device, a.process, l.label, a.window_title, a.url, a.domain,"
        "       COALESCE(c.name, 'Без категории') AS category, a.started_at, a.ended_at"
        " FROM activity a" + CATEGORY_JOINS +
        " LEFT JOIN app_labels l ON l.process = a.process"
        " WHERE a.started_at >= ? AND a.started_at < ? ORDER BY a.started_at",
        (start, end),
    ).fetchall()


def delete_period(conn, start, end):
    cur = conn.execute("DELETE FROM activity WHERE started_at >= ? AND started_at < ?", (start, end))
    conn.commit()
    return cur.rowcount


def months_ago(now, months):
    t = time.localtime(now)
    return int(time.mktime((t.tm_year, t.tm_mon - months, t.tm_mday, 0, 0, 0, 0, 0, -1)))


# Срок хранения: записи старше N месяцев удаляются автоматически (0 — хранить всё).
def apply_retention(conn, now):
    months = int(get_meta(conn, "retention_months", 0))
    if not months:
        return 0
    cur = conn.execute("DELETE FROM activity WHERE ended_at < ?", (months_ago(now, months),))
    conn.commit()
    return cur.rowcount


def data_info(conn):
    row = conn.execute("SELECT COUNT(*) AS n, MIN(started_at) AS oldest FROM activity").fetchone()
    return {"rows": row["n"], "oldest": row["oldest"], "retention_months": int(get_meta(conn, "retention_months", 0))}
