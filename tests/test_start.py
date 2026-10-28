from fastapi.testclient import TestClient

from tracklet import db
from tracklet.api import create_app
from tracklet.app import TrackletApp
from tracklet.sync import Pairing, create_sync_app, ordered_addresses, parse_default_routes

ROUTE_PRINT = """
IPv4 Route Table
===========================================================================
Active Routes:
Network Destination        Netmask          Gateway       Interface  Metric
          0.0.0.0          0.0.0.0      192.168.1.1      192.168.1.2     35
          0.0.0.0          0.0.0.0         10.6.7.2         10.6.7.1      0
        127.0.0.0        255.0.0.0         On-link         127.0.0.1    331
===========================================================================
"""


def test_parse_default_routes():
    assert parse_default_routes(ROUTE_PRINT) == [("192.168.1.1", "192.168.1.2", 35), ("10.6.7.2", "10.6.7.1", 0)]


def test_home_network_address_goes_first():
    # два виртуальных адаптера без шлюза, домашняя сеть и VPN (у VPN метрика даже лучше)
    addresses = ["192.168.142.1", "192.168.116.1", "192.168.1.2", "10.6.7.1"]
    ordered = ordered_addresses(addresses, parse_default_routes(ROUTE_PRINT))
    assert ordered[0] == "192.168.1.2"
    assert set(ordered) == set(addresses)
    assert ordered_addresses(["192.168.5.5"], []) == ["192.168.5.5"]


def test_apk_download_on_sync_port(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK\x03\x04 fake apk")
    path = tmp_path / "s.db"
    db.connect(path).close()

    client = TestClient(create_sync_app(path, Pairing(), apk=lambda: apk))
    r = client.get("/download/tracklet.apk")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/vnd.android.package-archive"
    assert r.content == apk.read_bytes()

    missing = TestClient(create_sync_app(path, Pairing(), apk=lambda: None))
    assert missing.get("/download/tracklet.apk").status_code == 404


def test_start_status_and_qr(tmp_path):
    client = TestClient(create_app(tmp_path / "a.db"))
    info = client.get("/api/start").json()
    assert info["extension_connected"] is False and info["devices"] == 0

    client.post("/api/browser/tab", json={"url": "https://example.com/"})
    assert client.get("/api/start").json()["extension_connected"] is True

    qr = client.get("/api/qr.svg", params={"text": "http://192.168.1.2:8766/download/tracklet.apk"})
    assert qr.headers["content-type"].startswith("image/svg+xml") and b"<svg" in qr.content
    assert client.get("/api/qr.svg", params={"text": "x" * 301}).status_code == 422
    assert client.get("/start.html").status_code == 200


def test_first_run_flag(tmp_path):
    path = tmp_path / "new.db"
    assert TrackletApp(path).first_run is True
    assert TrackletApp(path).first_run is False
