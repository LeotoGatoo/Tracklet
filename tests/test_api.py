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


def test_browser_tab_accepts_and_cleans_url(tmp_path):
    from tracklet.browser import BrowserState

    state = BrowserState()
    c = TestClient(create_app(tmp_path / "x.db", state))
    assert c.post("/api/browser/tab", json={"url": "https://a.com/p?q=1"}).json() == {"need_icon": True}
    assert state.get() == "https://a.com/p"
    c.post("/api/browser/tab", json={"url": "chrome://settings"})
    assert state.get() is None


def test_domain_rules_crud(client):
    cat = client.post("/api/categories", json={"name": "Учёба"}).json()["id"]
    assert client.put("/api/domains/wikipedia.org/category", json={"category_id": cat}).status_code == 200

    rules = client.get("/api/rules").json()
    assert rules["domains"][0]["name"] == "wikipedia.org"

    assert client.delete("/api/domains/wikipedia.org/category").status_code == 204
    assert client.delete("/api/domains/wikipedia.org/category").status_code == 404


def test_buckets_endpoint(client):
    r = client.get("/api/buckets", params={"start": 0, "end": 7200, "by": "hour"})
    assert r.status_code == 200
    assert r.json()[0]["seconds"] == 90
    assert client.get("/api/buckets", params={"start": 0, "end": 1, "by": "year"}).status_code == 400


def test_index_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Tracklet" in r.text


def test_delete_category_removes_its_rules(client):
    cat = client.post("/api/categories", json={"name": "Учёба"}).json()["id"]
    client.put("/api/domains/wikipedia.org/category", json={"category_id": cat})

    assert client.delete(f"/api/categories/{cat}").status_code == 204
    assert client.get("/api/rules").json()["domains"] == []
    assert client.delete(f"/api/categories/{cat}").status_code == 404


def test_static_pages_are_served(client):
    for path in ("/apps.html", "/sites.html", "/devices.html", "/devices.js", "/goals.html", "/goals.js", "/data.html", "/data.js", "/categories.html", "/common.js", "/list.js", "/categories.js", "/app.js", "/style.css"):
        assert client.get(path).status_code == 200


def test_browser_status_shows_received_url(tmp_path):
    c = TestClient(create_app(tmp_path / "s.db"))
    assert c.get("/api/browser/status").json() == {"app": "tracklet", "url": None}
    c.post("/api/browser/tab", json={"url": "https://github.com/x?token=1"})
    assert c.get("/api/browser/status").json()["url"] == "https://github.com/x"


def test_category_input_is_checked(client):
    assert client.post("/api/categories", json={"name": ""}).status_code == 422
    assert client.post("/api/categories", json={"name": "x" * 61}).status_code == 422
    assert client.post("/api/categories", json={"name": "Спорт", "color": "red"}).status_code == 422
    assert client.post("/api/categories", json={"name": "Спорт", "color": "#22aa66"}).status_code == 201
