import sqlite3

import pytest

from tracklet import db, goals
from tracklet.tracker import Tracker

DAY, _, TODAY = goals.day_bounds(1_793_000_000)
NOON = DAY + 12 * 3600
NEXT_DAY = DAY + 36 * 3600


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "g.db")


def category(conn, name):
    return db.add_category(conn, name)


def goal(conn, kind, category_id, minutes, scope="computer", warn=80):
    return db.add_goal(conn, kind, category_id, minutes, scope, warn, True, 0)


def by_id(conn, now, live=None):
    return {item["id"]: item for item in goals.progress(conn, now, live)}


class Notifications(list):
    def __call__(self, title, text):
        self.append((title, text))


def test_day_is_clipped_by_local_midnight(conn):
    study = category(conn, "Учёба")
    db.set_process_category(conn, "code.exe", study)
    db.add_activity(conn, "pc", "code.exe", "", None, DAY - 600, DAY + 1200)  # 23:50–00:20
    g = goal(conn, "goal", study, 60)
    assert by_id(conn, NOON)[g]["seconds"] == 1200


def test_site_rule_wins_and_browser_time_is_not_counted_twice(conn):
    fun = category(conn, "Развлечения")
    other = category(conn, "Прочее")
    db.set_process_category(conn, "chrome.exe", other)
    db.set_domain_category(conn, "youtube.com", fun)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://www.youtube.com/watch", DAY + 100, DAY + 700)
    limit = goal(conn, "limit", fun, 60)
    browser = goal(conn, "limit", other, 60)
    items = by_id(conn, NOON)
    assert items[limit]["seconds"] == 600
    assert items[browser]["seconds"] == 0


def test_scopes_split_computer_and_phone(conn):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "com.zhiliaoapp.musically", fun)
    db.set_process_category(conn, "game.exe", fun)
    device_id, _ = db.add_device(conn, "Pixel", "h", 0)
    device = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    db.save_hourly_usage(conn, device, [{"start": DAY + 3600, "apps": [
        {"package": "com.zhiliaoapp.musically", "label": "TikTok", "seconds": 900}]}], NOON)
    db.add_activity(conn, "my-pc", "game.exe", "", None, DAY + 100, DAY + 400)
    pc, phone, both = (goal(conn, "limit", fun, 60, scope) for scope in ("computer", "phones", "all"))
    items = by_id(conn, NOON)
    assert (items[pc]["seconds"], items[phone]["seconds"], items[both]["seconds"]) == (300, 900, 1200)


def test_live_segment_counts_for_computer_only(conn):
    work = category(conn, "Разработка")
    db.set_process_category(conn, "code.exe", work)
    pc, phone = goal(conn, "goal", work, 60, "computer"), goal(conn, "goal", work, 60, "phones")
    live = {"process": "code.exe", "domain": None, "start": NOON - 1800, "end": NOON - 60}
    items = by_id(conn, NOON, live)
    assert items[pc]["seconds"] == 1740
    assert items[phone]["seconds"] == 0


class Source:
    def __init__(self):
        self.window = ("code.exe", "main.py")
        self.idle = 0

    def active_window(self):
        return self.window

    def idle_seconds(self):
        return self.idle


def test_live_segment_stops_at_last_input_and_disappears_on_pause(conn):
    source = Source()
    tracker = Tracker(conn, source, "pc", idle_limit=120)
    tracker.tick(NOON)
    source.idle = 90  # пользователь 90 секунд ничего не трогает, сегмент ещё не закрыт
    tracker.tick(NOON + 600)
    assert tracker.live_segment()["end"] == NOON + 510
    assert tracker.live.get()["end"] == NOON + 510

    tracker.stop(NOON + 600)  # пауза из меню
    assert tracker.live_segment() is None and tracker.live.get() is None


def test_states():
    assert goals.state_of("goal", 3599, 3600, 80) == "progress"
    assert goals.state_of("goal", 3600, 3600, 80) == "reached"
    assert goals.state_of("limit", 2879, 3600, 80) == "ok"
    assert goals.state_of("limit", 2880, 3600, 80) == "warning"
    assert goals.state_of("limit", 3600, 3600, 80) == "exceeded"


def test_notifications_once_per_day_and_again_tomorrow(conn, tmp_path):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    goal(conn, "limit", fun, 60)
    sent = Notifications()

    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 100, DAY + 100 + 50 * 60)  # 50 мин = 83%
    goals.check(conn, NOON, None, sent)
    goals.check(conn, NOON + 30, None, sent)
    assert [t for t, _ in sent] == ["Лимит почти исчерпан"]

    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 4000, DAY + 4000 + 15 * 60)  # всего 65 мин
    goals.check(conn, NOON + 60, None, sent)
    goals.check(conn, NOON + 90, None, sent)
    assert [t for t, _ in sent] == ["Лимит почти исчерпан", "Лимит исчерпан"]

    # перезапуск программы — новое соединение с той же базой: повторов нет
    restarted = db.connect(tmp_path / "g.db")
    goals.check(restarted, NOON + 120, None, sent)
    assert len(sent) == 2

    # на следующий день прогресс считается заново, история при этом не удаляется
    db.add_activity(conn, "pc", "game.exe", "", None, NEXT_DAY - 3 * 3600, NEXT_DAY - 3 * 3600 + 70 * 60)
    goals.check(conn, NEXT_DAY, None, sent)
    assert [t for t, _ in sent][2:] == ["Лимит исчерпан"]
    assert db.get_activity(conn, DAY, DAY + 86400)  # вчерашние записи на месте


def test_warning_and_limit_crossed_at_once_give_one_notification(conn):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    g = goal(conn, "limit", fun, 30)
    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 100, DAY + 100 + 40 * 60)
    sent = Notifications()
    goals.check(conn, NOON, None, sent)
    assert [t for t, _ in sent] == ["Лимит исчерпан"]
    assert db.notified_events(conn, TODAY)[g] == {"warning", "exceeded"}


def test_goal_reached_includes_unfinished_segment(conn):
    study = category(conn, "Учёба")
    db.set_process_category(conn, "winword.exe", study)
    goal(conn, "goal", study, 60)
    db.add_activity(conn, "pc", "winword.exe", "", None, DAY + 100, DAY + 100 + 40 * 60)
    sent = Notifications()
    goals.check(conn, NOON, None, sent)
    assert sent == []
    live = {"process": "winword.exe", "domain": None, "start": NOON - 1500, "end": NOON}  # ещё 25 мин
    goals.check(conn, NOON, live, sent)
    assert sent == [("Цель выполнена", "Учёба: 1 ч 5 мин сегодня, цель — 1 ч")]


def test_repeated_phone_sync_does_not_repeat_notification(conn):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "com.zhiliaoapp.musically", fun)
    goal(conn, "limit", fun, 10, "all")
    device_id, _ = db.add_device(conn, "Pixel", "h", 0)
    device = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    hours = [{"start": DAY + 3600, "apps": [{"package": "com.zhiliaoapp.musically", "label": "TikTok", "seconds": 900}]}]
    sent = Notifications()
    for _ in range(3):
        db.save_hourly_usage(conn, device, hours, NOON)
        goals.check(conn, NOON, None, sent)
    assert [t for t, _ in sent] == ["Лимит исчерпан"]


def test_phone_only_and_disabled_goals_are_not_notified_on_computer(conn):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    db.set_process_category(conn, "com.zhiliaoapp.musically", fun)
    goal(conn, "limit", fun, 1, "phones")
    db.add_goal(conn, "limit", fun, 1, "computer", 80, False, 0)
    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 100, DAY + 1000)
    sent = Notifications()
    goals.check(conn, NOON, None, sent)
    assert sent == []


def test_changing_threshold_allows_new_notification_today(conn):
    fun = category(conn, "Развлечения")
    db.set_process_category(conn, "game.exe", fun)
    g = goal(conn, "limit", fun, 30)
    db.add_activity(conn, "pc", "game.exe", "", None, DAY + 100, DAY + 100 + 40 * 60)
    sent = Notifications()
    goals.check(conn, NOON, None, sent)
    db.update_goal(conn, g, "limit", fun, 45, "computer", 80, True, TODAY)  # лимит подняли до 45 мин
    goals.check(conn, NOON, None, sent)
    assert [t for t, _ in sent] == ["Лимит исчерпан", "Лимит почти исчерпан"]
    # 40 мин из 45 — только предупреждение; если цель просто выключить, отметки дня не сбрасываются
    db.update_goal(conn, g, "limit", fun, 45, "computer", 80, False, TODAY)
    assert db.notified_events(conn, TODAY)[g] == {"warning"}


def test_deleting_category_removes_its_goals(conn):
    fun = category(conn, "Развлечения")
    goal(conn, "limit", fun, 60)
    db.delete_category(conn, fun)
    assert db.list_goals(conn) == []


def test_old_database_gets_goal_tables_and_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, device TEXT NOT NULL, process TEXT NOT NULL,"
                " window_title TEXT, url TEXT, started_at INTEGER NOT NULL, ended_at INTEGER NOT NULL)")
    old.execute("INSERT INTO activity (device, process, started_at, ended_at) VALUES ('pc', 'a.exe', 1, 2)")
    old.commit()
    old.close()
    conn = db.connect(path)
    assert len(db.get_activity(conn, 0, 10)) == 1
    assert db.list_goals(conn) == []
