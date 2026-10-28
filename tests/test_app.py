import threading
import time

from tracklet import autostart, db, tracker
from tracklet.tray import make_icon


class FakeSource:
    def __init__(self):
        self.window = ("code.exe", "main.py")

    def active_window(self):
        return self.window

    def idle_seconds(self):
        return 0


def test_pause_closes_segment_and_stop_flushes(tmp_path, monkeypatch):
    monkeypatch.setattr(tracker, "MIN_SEGMENT", 0)
    path = tmp_path / "run.db"
    stop, paused, source = threading.Event(), threading.Event(), FakeSource()
    thread = threading.Thread(target=tracker.run, args=(path, None, stop, paused, source, 0.02))
    thread.start()

    time.sleep(0.2)
    paused.set()
    time.sleep(0.2)
    rows_on_pause = len(db.get_activity(db.connect(path), 0, 2**31))

    source.window = ("game.exe", "game")
    time.sleep(0.2)
    rows_while_paused = len(db.get_activity(db.connect(path), 0, 2**31))

    paused.clear()
    time.sleep(0.2)
    stop.set()
    thread.join(timeout=2)

    rows = db.get_activity(db.connect(path), 0, 2**31)
    assert not thread.is_alive()
    assert rows_on_pause == 1  # на паузе сегмент сразу записан
    assert rows_while_paused == 1  # на паузе ничего не пишется
    assert [r["process"] for r in rows] == ["code.exe", "game.exe"]  # при остановке дописан последний


def test_autostart_command_uses_pythonw_and_launcher():
    command = autostart.command()
    assert "pythonw.exe" in command
    assert command.endswith('Tracklet.pyw"')
    assert autostart.LAUNCHER.exists()


def test_tray_icon_changes_on_pause():
    active, paused = make_icon(False), make_icon(True)
    assert active.size == (64, 64)
    assert active.getpixel((32, 8)) != paused.getpixel((32, 8))


def test_installed_program_uses_its_own_exe_and_appdata(tmp_path, monkeypatch):
    from tracklet import app

    monkeypatch.setattr(autostart.sys, "frozen", True, raising=False)
    monkeypatch.setattr(autostart.sys, "executable", r"C:\Programs\Tracklet\Tracklet.exe")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert autostart.command() == '"C:\\Programs\\Tracklet\\Tracklet.exe"'
    assert app.data_dir() == tmp_path / "Tracklet"
    assert (tmp_path / "Tracklet").is_dir()


def test_source_run_keeps_data_in_project():
    from tracklet import app

    assert (app.data_dir() / "tracklet" / "app.py").exists()
