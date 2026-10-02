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
