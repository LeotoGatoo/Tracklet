from fastapi.testclient import TestClient

from tracklet import db
from tracklet.api import create_app


def client_with(tmp_path, name, setup):
    path = tmp_path / name
    conn = db.connect(path)
    setup(conn)
    conn.close()
    return TestClient(create_app(path)), path


def source_settings(conn):
    work = db.add_category(conn, "Работа", "#123456")
    fun = db.add_category(conn, "Отдых", "#abcdef")
    db.set_process_category(conn, "code.exe", work)
    db.set_domain_category(conn, "youtube.com", fun)
    db.add_activity(conn, "pc", "code.exe", "секретный проект.docx", "https://example.com/private", 0, 60)


def test_export_contains_settings_but_no_activity(tmp_path):
    client, _ = client_with(tmp_path, "a.db", source_settings)
    r = client.get("/api/settings/export")
    assert "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["process_rules"] == {"code.exe": "Работа"}
    assert data["domain_rules"] == {"youtube.com": "Отдых"}
    assert "секретный" not in r.text and "example.com" not in r.text


def test_replace_makes_copy_of_settings(tmp_path):
    source, _ = client_with(tmp_path, "a.db", source_settings)
    exported = source.get("/api/settings/export").json()

    def other(conn):
        db.set_process_category(conn, "game.exe", db.add_category(conn, "Игры", "#000000"))

    target, path = client_with(tmp_path, "b.db", other)
    assert target.post("/api/settings/import", params={"mode": "replace"}, json=exported).status_code == 200
    assert target.get("/api/settings/export").json() == exported


def test_merge_keeps_own_rules_and_adds_missing(tmp_path):
    source, _ = client_with(tmp_path, "a.db", source_settings)
    exported = source.get("/api/settings/export").json()

    def own(conn):
        db.set_process_category(conn, "code.exe", db.add_category(conn, "Учёба", "#3fb68b"))

    target, _ = client_with(tmp_path, "b.db", own)
    result = target.post("/api/settings/import", json=exported).json()
    assert result == {"categories": 2, "rules": 1, "skipped": 1}

    after = target.get("/api/settings/export").json()
    assert after["process_rules"] == {"code.exe": "Учёба"}  # своё правило не тронуто
    assert after["domain_rules"] == {"youtube.com": "Отдых"}  # недостающее добавлено


def test_invalid_file_rejected(tmp_path):
    client, _ = client_with(tmp_path, "a.db", lambda conn: None)
    bad = [
        {"format": "something-else", "version": 1, "categories": [], "process_rules": {}, "domain_rules": {}},
        {"format": "tracklet-settings", "version": 1, "categories": [{"name": "X", "color": "red"}],
         "process_rules": {}, "domain_rules": {}},
        {"hello": "world"},
    ]
    for body in bad:
        assert client.post("/api/settings/import", json=body).status_code == 422
    assert client.post("/api/settings/import", params={"mode": "wipe"}, json=bad[0]).status_code == 422
