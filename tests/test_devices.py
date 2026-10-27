import sqlite3

import pytest
from fastapi.testclient import TestClient

from tracklet import db
from tracklet.api import create_app

HOUR = 1_700_002_800


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "d.db")


def phone(conn, name="Pixel"):
    device_id, _ = db.add_device(conn, name, "hash-" + name, 0)
    return conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()


def sync(conn, device, apps):
    hours = [{"start": HOUR, "apps": [{"package": p, "label": l, "seconds": s} for p, l, s in apps]}]
    db.save_hourly_usage(conn, device, hours, HOUR + 3600)


def test_phone_apps_get_labels(conn):
    sync(conn, phone(conn), [("com.zhiliaoapp.musically", "TikTok", 600)])
    db.add_activity(conn, "my-pc", "code.exe", "main.py", None, HOUR, HOUR + 60)

    labels = {r["process"]: r["label"] for r in db.time_by_process(conn, 0, HOUR * 2)}
    assert labels == {"com.zhiliaoapp.musically": "TikTok", "code.exe": None}


def test_scopes_split_computer_and_phones(conn):
    sync(conn, phone(conn), [("org.telegram.messenger", "Telegram", 300)])
    db.add_activity(conn, "my-pc", "code.exe", "main.py", None, HOUR, HOUR + 60)

    def processes(scope):
        return {r["process"] for r in db.time_by_process(conn, 0, HOUR * 2, scope)}

    assert processes("all") == {"org.telegram.messenger", "code.exe"}
    assert processes("computer") == {"code.exe"}
    assert processes("phones") == {"org.telegram.messenger"}
    assert sum(b["seconds"] for b in db.time_buckets(conn, HOUR, HOUR + 3600, 3600, "phones")) == 300


def test_revoked_device_data_stays_with_phones(conn):
    device = phone(conn)
    sync(conn, device, [("org.telegram.messenger", "Telegram", 300)])
    assert db.revoke_device(conn, device["id"], 1)

    assert db.device_by_token_hash(conn, "hash-Pixel") is None
    assert db.list_devices(conn) == []
    assert {r["process"] for r in db.time_by_process(conn, 0, HOUR * 2, "phones")} == {"org.telegram.messenger"}


def test_repairing_revoked_device_keeps_history(conn):
    device = phone(conn)
    db.revoke_device(conn, device["id"], 1)

    device_id, name = db.add_device(conn, "Pixel", "new-hash", 2)
    assert (device_id, name) == (device["id"], "Pixel")
    assert db.device_by_token_hash(conn, "new-hash")["id"] == device["id"]


def test_new_defaults_do_not_restore_deleted_rules(conn):
    db.seed_defaults(conn)
    db.delete_process_rule(conn, "org.telegram.messenger")
    db.seed_defaults(conn)
    rules = {r["name"] for r in db.list_rules(conn)["processes"]}
    assert "org.telegram.messenger" not in rules
    assert "com.google.android.youtube" in rules


def test_defaults_added_to_existing_database(conn):
    # база, созданная до появления правил для Android: категории есть, отметки версии нет
    work = db.add_category(conn, "Общение")
    db.set_process_category(conn, "code.exe", work)
    db.seed_defaults(conn)

    rules = {r["name"]: r["category"] for r in db.list_rules(conn)["processes"]}
    assert rules["org.telegram.messenger"] == "Общение"
    assert rules["code.exe"] == "Общение"
    assert "com.google.android.youtube" not in rules  # категории «Развлечения» нет


def test_old_devices_table_gets_revoked_column(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE devices (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,"
        " token_hash TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL, last_sync_at INTEGER)"
    )
    old.commit()
    old.close()

    conn = db.connect(path)
    device = phone(conn)
    assert db.revoke_device(conn, device["id"], 1)


def test_api_device_param(tmp_path):
    path = tmp_path / "api.db"
    conn = db.connect(path)
    sync(conn, phone(conn), [("org.telegram.messenger", "Telegram", 300)])
    db.add_activity(conn, "my-pc", "code.exe", "main.py", None, HOUR, HOUR + 60)
    conn.close()
    client = TestClient(create_app(path))

    params = {"start": 0, "end": HOUR * 2}
    phones = client.get("/api/summary", params={**params, "device": "phones"}).json()
    assert [p["label"] for p in phones["by_process"]] == ["Telegram"]
    computer = client.get("/api/buckets", params={**params, "by": "day", "device": "computer"}).json()
    assert sum(b["seconds"] for b in computer) == 60
    assert client.get("/api/summary", params={**params, "device": "tv"}).status_code == 422


def test_backfill_labels_from_old_phone_rows(conn):
    device = phone(conn)
    conn.execute(
        "INSERT INTO activity (device, process, window_title, started_at, ended_at) VALUES (?, ?, ?, ?, ?)",
        (device["name"], "org.telegram.messenger", "Telegram", HOUR, HOUR + 60),
    )
    db.add_activity(conn, "my-pc", "code.exe", "секретный документ.txt", None, HOUR, HOUR + 60)
    db.backfill_labels(conn)

    labels = {r["process"]: r["label"] for r in db.time_by_process(conn, 0, HOUR * 2)}
    # заголовки окон компьютера не должны становиться «названиями»
    assert labels == {"org.telegram.messenger": "Telegram", "code.exe": None}
