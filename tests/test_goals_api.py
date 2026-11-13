import threading
import time

from fastapi.testclient import TestClient

from tracklet import db, goals, tracker
from tracklet.api import create_app
from tracklet.app import Notifier
from tracklet.tracker import LiveActivity


def make_client(tmp_path, live=None):
    path = tmp_path / "a.db"
    conn = db.connect(path)
    fun = db.add_category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    conn.close()
    return TestClient(create_app(path, live=live)), fun


def test_goal_crud(tmp_path):
    client, fun = make_client(tmp_path)
    body = {"kind": "limit", "category_id": fun, "minutes": 60, "scope": "all"}
    goal_id = client.post("/api/goals", json=body).json()["id"]

    item = client.get("/api/goals").json()["goals"][0]
    assert item["warn_percent"] == 80 and item["enabled"] is True and item["state"] == "ok"

    assert client.put(f"/api/goals/{goal_id}", json={**body, "minutes": 30, "enabled": False}).status_code == 200
    item = client.get("/api/goals").json()["goals"][0]
    assert (item["minutes"], item["enabled"]) == (30, False)

    assert client.delete(f"/api/goals/{goal_id}").status_code == 204
    assert client.get("/api/goals").json()["goals"] == []
    assert client.delete(f"/api/goals/{goal_id}").status_code == 404


def test_goal_validation(tmp_path):
    client, fun = make_client(tmp_path)
    good = {"kind": "goal", "category_id": fun, "minutes": 60, "scope": "computer"}
    for bad in ({"kind": "wish"}, {"minutes": 0}, {"minutes": 24 * 60 + 1}, {"scope": "tv"}, {"warn_percent": 100}):
        assert client.post("/api/goals", json={**good, **bad}).status_code == 422
    assert client.post("/api/goals", json={**good, "category_id": 999}).status_code == 404
    assert client.put("/api/goals/999", json=good).status_code == 404


def test_progress_includes_live_segment(tmp_path):
    live = LiveActivity()
    client, fun = make_client(tmp_path, live)
    client.post("/api/goals", json={"kind": "limit", "category_id": fun, "minutes": 10, "scope": "computer"})
    now = time.time()
    live.set({"process": "game.exe", "domain": None, "start": now - 600, "end": now})
    assert client.get("/api/goals").json()["goals"][0]["state"] == "exceeded"


def test_notifications_switch(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/api/goals").json()["notifications"] is True
    client.put("/api/notifications", json={"enabled": False})
    assert client.get("/api/goals").json()["notifications"] is False


def test_notifier_uses_tray_icon_when_available(capsys):
    notifier = Notifier()
    notifier("Лимит исчерпан", "Развлечения: 1 ч")
    assert "Лимит исчерпан" in capsys.readouterr().out

    class Icon:
        HAS_NOTIFICATION = True
        shown = []

        def notify(self, text, title):
            self.shown.append((title, text))

    notifier.icon = Icon()
    notifier("Цель выполнена", "Учёба: 2 ч")
    assert Icon.shown == [("Цель выполнена", "Учёба: 2 ч")]


class Source:
    def active_window(self):
        return ("game.exe", "Игра")

    def idle_seconds(self):
        return 0


def test_tracker_loop_notifies_in_background(tmp_path, monkeypatch):
    # веб-интерфейс не нужен: проверку делает сам цикл трекера
    monkeypatch.setattr(goals, "CHECK_INTERVAL", 0)
    path = tmp_path / "loop.db"
    conn = db.connect(path)
    fun = db.add_category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    db.add_goal(conn, "limit", fun, 1, "computer", 80, True, 0)
    now = time.time()
    db.add_activity(conn, "pc", "game.exe", "", None, int(now) - 120, int(now) - 60)
    conn.close()

    sent = []
    stop = threading.Event()
    thread = threading.Thread(target=tracker.run, kwargs={
        "db_path": path, "stop": stop, "source": Source(), "interval": 0.05,
        "notify": lambda title, text: sent.append(title),
    })
    thread.start()
    time.sleep(0.5)
    stop.set()
    thread.join(timeout=2)
    assert sent == ["Лимит исчерпан"]
