import pytest

from tracklet import db


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "test.db")


def test_add_and_get_activity(conn):
    db.add_activity(conn, "pc", "code.exe", "main.py", None, 100, 160)
    db.add_activity(conn, "pc", "chrome.exe", "Docs", "https://example.com", 200, 230)

    rows = db.get_activity(conn, 0, 180)
    assert [r["process"] for r in rows] == ["code.exe"]


def test_time_by_category(conn):
    work = db.add_category(conn, "Работа")
    db.set_process_category(conn, "code.exe", work)
    db.add_activity(conn, "pc", "code.exe", "a", None, 0, 60)
    db.add_activity(conn, "pc", "code.exe", "b", None, 60, 100)
    db.add_activity(conn, "pc", "game.exe", "c", None, 100, 130)

    result = {r["category"]: r["seconds"] for r in db.time_by_category(conn, 0, 1000)}
    assert result == {"Работа": 100, "Без категории": 30}


def test_set_process_category_overwrites(conn):
    a = db.add_category(conn, "Работа")
    b = db.add_category(conn, "Отдых")
    db.set_process_category(conn, "app.exe", a)
    db.set_process_category(conn, "app.exe", b)
    db.add_activity(conn, "pc", "app.exe", "x", None, 0, 10)

    result = db.time_by_category(conn, 0, 100)
    assert result[0]["category"] == "Отдых"


def test_domain_rule_overrides_process_rule(conn):
    work = db.add_category(conn, "Работа")
    fun = db.add_category(conn, "Развлечения")
    db.set_process_category(conn, "chrome.exe", work)
    db.set_domain_category(conn, "youtube.com", fun)
    db.add_activity(conn, "pc", "chrome.exe", "Docs", "https://docs.example.com/a", 0, 50)
    db.add_activity(conn, "pc", "chrome.exe", "Video", "https://www.youtube.com/watch", 50, 80)

    result = {r["category"]: r["seconds"] for r in db.time_by_category(conn, 0, 100)}
    assert result == {"Работа": 50, "Развлечения": 30}
    domains = {r["domain"] for r in db.time_by_domain(conn, 0, 100)}
    assert domains == {"docs.example.com", "youtube.com"}


def test_seed_defaults_runs_once(conn):
    db.seed_defaults(conn)
    count = len(db.list_categories(conn))
    db.seed_defaults(conn)
    assert len(db.list_categories(conn)) == count
    assert any(r["name"] == "code.exe" for r in db.list_rules(conn)["processes"])


def test_old_database_gets_domain_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE activity (id INTEGER PRIMARY KEY, device TEXT NOT NULL, process TEXT NOT NULL,"
        " window_title TEXT, url TEXT, started_at INTEGER NOT NULL, ended_at INTEGER NOT NULL)"
    )
    old.commit()
    old.close()

    conn = db.connect(path)
    db.add_activity(conn, "pc", "a.exe", "t", "https://x.org/p", 0, 5)
    assert db.get_activity(conn, 0, 10)[0]["domain"] == "x.org"


def test_time_buckets_split_across_hours(conn):
    dev = db.add_category(conn, "Разработка", "#5b8def")
    db.set_process_category(conn, "code.exe", dev)
    db.add_activity(conn, "pc", "code.exe", "a", None, 3000, 4200)
    db.add_activity(conn, "pc", "game.exe", "b", None, 4200, 4260)

    result = db.time_buckets(conn, 0, 7200, 3600)
    assert [(b["index"], b["seconds"]) for b in result] == [(0, 600), (1, 660)]
    assert result[1]["category"] == "Разработка"


def test_connection_can_be_used_from_another_thread(tmp_path):
    import threading

    conn = db.connect(tmp_path / "t.db")
    errors = []

    def use():
        try:
            db.list_categories(conn)
        except Exception as e:
            errors.append(e)

    thread = threading.Thread(target=use)
    thread.start()
    thread.join()
    assert errors == []
