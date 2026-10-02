import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def add_activity(conn, device, process, title, url, started_at, ended_at):
    cur = conn.execute(
        "INSERT INTO activity (device, process, window_title, url, started_at, ended_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (device, process, title, url, started_at, ended_at),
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


def set_process_category(conn, process, category_id):
    conn.execute(
        "INSERT INTO process_category (process, category_id) VALUES (?, ?)"
        " ON CONFLICT(process) DO UPDATE SET category_id = excluded.category_id",
        (process, category_id),
    )
    conn.commit()


def time_by_category(conn, start, end):
    return conn.execute(
        "SELECT COALESCE(c.name, 'Без категории') AS category,"
        "       SUM(a.ended_at - a.started_at) AS seconds"
        " FROM activity a"
        " LEFT JOIN process_category pc ON pc.process = a.process"
        " LEFT JOIN categories c ON c.id = pc.category_id"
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


def list_categories(conn):
    return conn.execute("SELECT * FROM categories ORDER BY name").fetchall()
