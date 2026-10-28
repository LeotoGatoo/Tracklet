import base64
import io
import sys

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tracklet import db, icons, tracker
from tracklet.api import create_app
from tracklet.sync import Pairing, create_sync_app


def png_bytes(size=(32, 32), color=(255, 0, 0, 255)):
    out = io.BytesIO()
    Image.new("RGBA", size, color).save(out, "PNG")
    return out.getvalue()


def b64(data):
    return base64.b64encode(data).decode()


def test_normalize_makes_square_png():
    data = icons.normalize(png_bytes((100, 40)))
    image = Image.open(io.BytesIO(data))
    assert image.format == "PNG" and image.size == (64, 64)


def test_normalize_rejects_garbage():
    for bad in (b"", b"<script>alert(1)</script>", b"x" * (icons.MAX_INPUT + 1)):
        with pytest.raises(ValueError):
            icons.normalize(bad)


@pytest.mark.skipif(sys.platform != "win32", reason="значки .exe есть только в Windows")
def test_exe_icon_from_python_itself():
    data = icons.exe_icon(sys.executable)
    assert Image.open(io.BytesIO(data)).size == (64, 64)
    assert icons.exe_icon(r"C:\no\such\program.exe") is None


def test_site_icon_flow(tmp_path):
    client = TestClient(create_app(tmp_path / "i.db"))
    assert client.post("/api/browser/tab", json={"url": "https://www.github.com/x?a=1"}).json() == {"need_icon": True}
    assert client.get("/api/icons/domain/github.com").status_code == 404

    r = client.post("/api/browser/icon", json={"url": "https://github.com/x", "png": b64(png_bytes())})
    assert r.status_code == 204
    icon = client.get("/api/icons/domain/github.com")
    assert icon.headers["content-type"] == "image/png"
    assert client.post("/api/browser/tab", json={"url": "https://github.com/y"}).json() == {"need_icon": False}

    assert client.post("/api/browser/icon", json={"url": "https://a.com", "png": b64(b"not an image")}).status_code == 422
    assert client.post("/api/browser/icon", json={"url": "chrome://settings", "png": b64(png_bytes())}).status_code == 422
    assert client.get("/api/icons/secret/github.com").status_code == 404


def test_phone_icons_flow(tmp_path):
    path = tmp_path / "p.db"
    db.connect(path).close()
    pairing = Pairing()
    local = TestClient(create_app(path, pairing=pairing))
    network = TestClient(create_sync_app(path, pairing))
    code = local.post("/api/pairing").json()["code"]
    token = network.post("/sync/pair", json={"code": code, "name": "Pixel"}).json()["token"]
    auth = {"Authorization": "Bearer " + token}

    hour = 1_700_002_800
    body = {"hours": [{"start": hour, "apps": [{"package": "org.telegram.messenger", "label": "Telegram", "seconds": 60}]}]}
    assert network.post("/sync/usage", json=body, headers=auth).json()["missing_icons"] == ["org.telegram.messenger"]

    sent = {"org.telegram.messenger": b64(png_bytes()), "broken.app": b64(b"garbage")}
    assert network.post("/sync/icons", json={"icons": sent}, headers=auth).json() == {"saved": 1}
    assert network.post("/sync/usage", json=body, headers=auth).json()["missing_icons"] == []
    assert local.get("/api/icons/process/org.telegram.messenger").status_code == 200
    assert network.post("/sync/icons", json={"icons": sent}).status_code == 401


def test_tracker_saves_program_icon_and_name_once(tmp_path):
    conn = db.connect(tmp_path / "t.db")

    class Source:
        def path_of(self, process):
            return sys.executable

    tracker.save_program_info(conn, Source(), "python.exe")
    tracker.save_program_info(conn, Source(), "python.exe")
    if sys.platform == "win32":
        assert db.get_icon(conn, "process", "python.exe") is not None
        assert db.get_label(conn, "python.exe") == "Python"
    tracker.save_program_info(conn, object(), "other.exe")  # источник без путей — просто ничего не делаем


@pytest.mark.skipif(sys.platform != "win32", reason="описание .exe есть только в Windows")
def test_exe_description():
    from tracklet.exeinfo import exe_description

    assert exe_description(sys.executable) == "Python"
    assert exe_description(r"C:\no\such\program.exe") is None
