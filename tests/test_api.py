import pytest
from fastapi.testclient import TestClient

from tracklet import db
from tracklet.api import create_app


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "api.db"
    conn = db.connect(path)
    db.add_activity(conn, "pc", "code.exe", "main.py", None, 100, 160)
    db.add_activity(conn, "pc", "game.exe", "x", None, 200, 230)
    conn.close()
    return TestClient(create_app(path))


def test_activity_range(client):
    r = client.get("/api/activity", params={"start": 0, "end": 180})
    assert [a["process"] for a in r.json()] == ["code.exe"]


def test_category_flow(client):
    r = client.post("/api/categories", json={"name": "Работа"})
    assert r.status_code == 201
    cat_id = r.json()["id"]

    assert client.post("/api/categories", json={"name": "Работа"}).status_code == 409

    r = client.put("/api/processes/code.exe/category", json={"category_id": cat_id})
    assert r.status_code == 200

    summary = client.get("/api/summary", params={"start": 0, "end": 1000}).json()
    by_cat = {c["category"]: c["seconds"] for c in summary["by_category"]}
    assert by_cat == {"Работа": 60, "Без категории": 30}
    assert summary["by_process"][0]["process"] == "code.exe"


def test_set_unknown_category(client):
    r = client.put("/api/processes/code.exe/category", json={"category_id": 999})
    assert r.status_code == 404
