import pytest
from fastapi.testclient import TestClient

from tracklet import db
from tracklet.api import create_app
from tracklet.sync import CODE_TTL, MAX_ATTEMPTS, Pairing, create_sync_app

NOW = 1_700_002_800  # ровно начало часа


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "sync.db"
    db.connect(path).close()
    clock = Clock()
    pairing = Pairing(clock=clock)
    local = TestClient(create_app(path, pairing=pairing))
    network = TestClient(create_sync_app(path, pairing, clock=clock))
    return local, network, clock, path


def pair(local, network, name="Pixel"):
    code = local.post("/api/pairing").json()["code"]
    return network.post("/sync/pair", json={"code": code, "name": name})


def auth(token):
    return {"Authorization": "Bearer " + token}


def test_pairing_gives_token(env):
    local, network, _, _ = env
    r = pair(local, network)
    assert r.status_code == 200
    token = r.json()["token"]
    assert network.get("/sync/status", headers=auth(token)).json() == {"name": "Pixel"}
    assert local.get("/api/devices").json()[0]["name"] == "Pixel"


def test_code_is_one_time(env):
    local, network, _, _ = env
    code = local.post("/api/pairing").json()["code"]
    assert network.post("/sync/pair", json={"code": code, "name": "A"}).status_code == 200
    assert network.post("/sync/pair", json={"code": code, "name": "B"}).status_code == 403


def test_code_expires(env):
    local, network, clock, _ = env
    code = local.post("/api/pairing").json()["code"]
    clock.now += CODE_TTL + 1
    assert network.post("/sync/pair", json={"code": code, "name": "A"}).status_code == 403


def test_code_burns_after_wrong_attempts(env):
    local, network, _, _ = env
    code = local.post("/api/pairing").json()["code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(MAX_ATTEMPTS):
        network.post("/sync/pair", json={"code": wrong, "name": "X"})
    assert network.post("/sync/pair", json={"code": code, "name": "A"}).status_code == 403


def test_unknown_token_rejected(env):
    _, network, _, _ = env
    assert network.get("/sync/status").status_code == 401
    assert network.get("/sync/status", headers=auth("garbage")).status_code == 401
    assert network.post("/sync/usage", json={"hours": []}, headers=auth("garbage")).status_code == 401


def test_network_port_has_no_local_api(env):
    _, network, _, _ = env
    for path in ("/api/summary?start=0&end=1", "/api/devices", "/api/goals", "/", "/docs"):
        assert network.get(path).status_code == 404
    assert network.post("/api/pairing").status_code == 404


def test_usage_saved_and_resend_replaces(env):
    local, network, _, path = env
    token = pair(local, network).json()["token"]
    hour = NOW - 3600
    body = {"hours": [{"start": hour, "apps": [
        {"package": "com.google.android.youtube", "label": "YouTube", "seconds": 1200},
        {"package": "org.telegram.messenger", "label": "Telegram", "seconds": 300},
    ]}]}
    assert network.post("/sync/usage", json=body, headers=auth(token)).status_code == 200

    body["hours"][0]["apps"] = [{"package": "com.google.android.youtube", "label": "YouTube", "seconds": 1500}]
    network.post("/sync/usage", json=body, headers=auth(token))

    conn = db.connect(path)
    rows = db.get_activity(conn, 0, NOW + 1)
    assert [(r["device"], r["process"], r["ended_at"] - r["started_at"]) for r in rows] == [
        ("Pixel", "com.google.android.youtube", 1500)
    ]
    assert local.get("/api/devices").json()[0]["last_sync_at"] == NOW


def test_usage_validation(env):
    local, network, _, _ = env
    token = pair(local, network).json()["token"]
    bad_seconds = {"hours": [{"start": NOW - 3600, "apps": [{"package": "a", "label": "a", "seconds": 4000}]}]}
    not_aligned = {"hours": [{"start": NOW - 100, "apps": []}]}
    future = {"hours": [{"start": NOW + 3600, "apps": []}]}
    for body in (bad_seconds, not_aligned, future):
        assert network.post("/sync/usage", json=body, headers=auth(token)).status_code == 422


def test_deleted_device_loses_access(env):
    local, network, _, _ = env
    token = pair(local, network).json()["token"]
    device_id = local.get("/api/devices").json()[0]["id"]
    assert local.delete(f"/api/devices/{device_id}").status_code == 204
    assert network.get("/sync/status", headers=auth(token)).status_code == 401


def test_duplicate_names_get_suffix(env):
    local, network, _, _ = env
    pair(local, network, "Pixel")
    assert pair(local, network, "Pixel").json()["name"] == "Pixel 2"


def test_discovery_reply():
    import json

    from tracklet.sync import SYNC_PORT, discovery_reply

    reply = json.loads(discovery_reply(b"TRACKLET_DISCOVER"))
    assert reply["service"] == "tracklet" and reply["port"] == SYNC_PORT
    assert discovery_reply(b"something else") is None


def test_phone_config_needs_token_and_sends_only_what_phone_needs(env):
    local, network, _, path = env
    token = pair(local, network).json()["token"]
    conn = db.connect(path)
    fun = db.add_category(conn, "Развлечения", "#d9647a")
    db.set_process_category(conn, "com.zhiliaoapp.musically", fun)
    db.set_process_category(conn, "steam.exe", fun)
    db.set_domain_category(conn, "youtube.com", fun)
    phone_goal = db.add_goal(conn, "limit", fun, 45, "phones", 80, True, 0)
    db.add_goal(conn, "limit", fun, 60, "computer", 80, True, 0)
    db.add_goal(conn, "goal", fun, 60, "all", 80, True, 0)
    conn.close()

    assert network.get("/sync/config").status_code == 401
    config = network.get("/sync/config", headers=auth(token)).json()
    assert config["rules"] == {"com.zhiliaoapp.musically": fun}
    assert [g["id"] for g in config["goals"]] == [phone_goal]
    assert config["goals"][0] == {"id": phone_goal, "kind": "limit", "category_id": fun,
                                  "minutes": 45, "warn_percent": 80, "enabled": True, "days": "1234567"}
    assert {"id": fun, "name": "Развлечения", "color": "#d9647a"} in config["categories"]
