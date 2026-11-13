import csv
import io
import time

import pytest
from fastapi.testclient import TestClient

from tracklet import db, goals
from tracklet.api import create_app
from tracklet.tracker import Tracker

DAY, _, _ = goals.day_bounds(1_793_000_000)  # пятница, 13 ноября 2026
NOON = DAY + 12 * 3600


@pytest.fixture
def path(tmp_path):
    conn = db.connect(tmp_path / "d.db")
    study = db.add_category(conn, "Учёба")
    db.set_process_category(conn, "winword.exe", study)
    db.add_activity(conn, "pc", "winword.exe", "Курсовая.docx", None, DAY + 100, DAY + 700)
    db.add_activity(conn, "pc", "chrome.exe", "Банк", "https://online.bank.ru/cards", DAY + 800, DAY + 900)
    db.add_activity(conn, "pc", "chrome.exe", "Видео", "https://youtube.com/watch", DAY + 900, DAY + 1000)
    conn.close()
    return tmp_path / "d.db"


# ----- экспорт и удаление -----

def test_export_csv_opens_in_excel_and_has_categories(path):
    client = TestClient(create_app(path))
    r = client.get("/api/export", params={"start": DAY, "end": DAY + 86400})
    assert "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")  # BOM, чтобы Excel прочитал кириллицу
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert [(x["process"], x["category"], x["seconds"]) for x in rows][0] == ("winword.exe", "Учёба", "600")


def test_export_json_and_empty_period(path):
    client = TestClient(create_app(path))
    data = client.get("/api/export", params={"start": DAY, "end": DAY + 86400, "format": "json"}).json()
    assert len(data) == 3 and data[0]["window_title"] == "Курсовая.docx"
    assert client.get("/api/export", params={"start": 0, "end": 1}).status_code == 200


def test_delete_period(path):
    client = TestClient(create_app(path))
    assert client.post("/api/data/delete", json={"start": DAY, "end": DAY + 750}).json() == {"deleted": 1}
    assert client.get("/api/data").json()["rows"] == 2


def test_retention_deletes_old_records(tmp_path):
    conn = db.connect(tmp_path / "r.db")
    now = time.time()
    db.add_activity(conn, "pc", "a.exe", "", None, int(now) - 200 * 86400, int(now) - 200 * 86400 + 60)
    db.add_activity(conn, "pc", "b.exe", "", None, int(now) - 10 * 86400, int(now) - 10 * 86400 + 60)
    assert db.apply_retention(conn, now) == 0  # по умолчанию хранится всё
    db.set_meta(conn, "retention_months", 3)
    assert db.apply_retention(conn, now) == 1
    assert [r["process"] for r in db.get_activity(conn, 0, 2**31)] == ["b.exe"]


# ----- «не учитывать» -----

def test_excluding_site_removes_its_history_and_subdomains(path):
    client = TestClient(create_app(path))
    r = client.post("/api/excluded", json={"kind": "domain", "name": "https://www.Bank.ru/"})
    assert r.json() == {"name": "bank.ru", "deleted": 1}
    info = client.get("/api/data").json()
    assert info["rows"] == 2 and info["excluded"]["domains"] == ["bank.ru"]
    assert client.delete("/api/excluded/domain/bank.ru").status_code == 204
    assert client.delete("/api/excluded/domain/bank.ru").status_code == 404


class Source:
    def __init__(self):
        self.window = ("telegram.exe", "Личная переписка")

    def active_window(self):
        return self.window

    def idle_seconds(self):
        return 0


def test_tracker_does_not_record_excluded_program(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    source = Source()
    tracker = Tracker(conn, source, "pc")
    tracker.excluded = ({"telegram.exe"}, set())
    tracker.tick(NOON)
    assert tracker.live_segment() is None
    source.window = ("code.exe", "main.py")
    tracker.tick(NOON + 10)
    tracker.stop(NOON + 20)
    assert [r["process"] for r in db.get_activity(conn, 0, 2**31)] == ["code.exe"]


def test_phone_apps_from_exclusion_list_are_not_saved(tmp_path):
    conn = db.connect(tmp_path / "p.db")
    db.add_excluded(conn, "process", "com.bank.app")
    device_id, _ = db.add_device(conn, "Pixel", "h", 0)
    device = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    db.save_hourly_usage(conn, device, [{"start": DAY, "apps": [
        {"package": "com.bank.app", "label": "Банк", "seconds": 60},
        {"package": "org.telegram.messenger", "label": "Telegram", "seconds": 60},
    ]}], NOON)
    assert [r["process"] for r in db.get_activity(conn, 0, 2**31)] == ["org.telegram.messenger"]
    assert db.phone_config(conn)["excluded"] == ["com.bank.app"]


# ----- цели по дням недели -----

def test_weekday_goal_only_counts_and_notifies_on_its_days(tmp_path):
    conn = db.connect(tmp_path / "w.db")
    fun = db.add_category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    weekend = db.add_goal(conn, "limit", fun, 10, "computer", 80, True, 0, days="67")
    weekdays = db.add_goal(conn, "limit", fun, 10, "computer", 80, True, 0, days="12345")
    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 100, DAY + 1300)

    items = {i["id"]: i for i in goals.progress(conn, NOON)}
    assert items[weekend]["active"] is False and items[weekdays]["active"] is True

    sent = []
    goals.check(conn, NOON, None, lambda title, text: sent.append(title))
    assert sent == ["Лимит исчерпан"]  # только будничный лимит: 13 ноября — пятница
    assert weekend not in db.notified_events(conn, goals.day_bounds(NOON)[2])


def test_weekday_api_validation_and_normalization(tmp_path):
    client = TestClient(create_app(tmp_path / "v.db"))
    cat = client.post("/api/categories", json={"name": "Учёба"}).json()["id"]
    body = {"kind": "goal", "category_id": cat, "minutes": 60, "scope": "computer"}
    goal_id = client.post("/api/goals", json={**body, "days": "5115"}).json()["id"]
    assert client.get("/api/goals").json()["goals"][0]["days"] == "15"
    for bad in ("", "8", "1a"):
        assert client.post("/api/goals", json={**body, "days": bad}).status_code == 422
    assert client.put(f"/api/goals/{goal_id}", json=body).status_code == 200
    assert client.get("/api/goals").json()["goals"][0]["days"] == "1234567"


def test_old_goals_table_gets_days_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, color TEXT NOT NULL DEFAULT '#8a94a6');"
        "INSERT INTO categories (name) VALUES ('Учёба');"
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, category_id INTEGER NOT NULL,"
        " minutes INTEGER NOT NULL, scope TEXT NOT NULL, warn_percent INTEGER NOT NULL DEFAULT 80,"
        " enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);"
        "INSERT INTO goals (kind, category_id, minutes, scope, created_at) VALUES ('goal', 1, 60, 'computer', 0);"
    )
    old.close()
    conn = db.connect(path)
    assert db.list_goals(conn)[0]["days"] == "1234567"


def test_exclusion_names_keep_android_case(tmp_path):
    client = TestClient(create_app(tmp_path / "c.db"))
    assert client.post("/api/excluded", json={"kind": "process", "name": " com.Slack "}).json()["name"] == "com.Slack"
    assert client.post("/api/excluded", json={"kind": "process", "name": "Telegram.EXE"}).json()["name"] == "telegram.exe"
