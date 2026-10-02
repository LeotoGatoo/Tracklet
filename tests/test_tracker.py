import pytest

from tracklet import db
from tracklet.tracker import Tracker


class FakeSource:
    def __init__(self):
        self.window = None
        self.idle = 0

    def active_window(self):
        return self.window

    def idle_seconds(self):
        return self.idle


@pytest.fixture
def setup(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    src = FakeSource()
    return conn, src, Tracker(conn, src, "pc", idle_limit=60)


def test_window_change_saves_segment(setup):
    conn, src, tracker = setup
    src.window = ("code.exe", "main.py")
    tracker.tick(100)
    tracker.tick(110)
    src.window = ("chrome.exe", "Docs")
    tracker.tick(120)

    rows = db.get_activity(conn, 0, 1000)
    assert [(r["process"], r["started_at"], r["ended_at"]) for r in rows] == [("code.exe", 100, 120)]


def test_idle_cuts_segment_at_last_input(setup):
    conn, src, tracker = setup
    src.window = ("code.exe", "main.py")
    tracker.tick(100)
    src.idle = 90
    tracker.tick(200)

    rows = db.get_activity(conn, 0, 1000)
    assert rows[0]["ended_at"] == 110


def test_short_segments_are_dropped(setup):
    conn, src, tracker = setup
    src.window = ("a.exe", "a")
    tracker.tick(100)
    src.window = ("b.exe", "b")
    tracker.tick(101)
    tracker.stop(110)

    rows = db.get_activity(conn, 0, 1000)
    assert [r["process"] for r in rows] == ["b.exe"]


def test_browser_url_is_attached(tmp_path):
    from tracklet.browser import BrowserState

    conn = db.connect(tmp_path / "b.db")
    src = FakeSource()
    state = BrowserState()
    tracker = Tracker(conn, src, "pc", browser=state)

    src.window = ("chrome.exe", "Docs")
    state.set("https://example.com/docs?token=secret#top")
    tracker.tick(100)
    src.window = ("code.exe", "main.py")
    tracker.tick(110)
    tracker.stop(120)

    rows = db.get_activity(conn, 0, 1000)
    assert rows[0]["url"] == "https://example.com/docs"
    assert rows[1]["url"] is None
