import socket
import sys
import threading
import time

from tracklet import db, goals, icons
from tracklet.exeinfo import exe_description
from tracklet.browser import BROWSER_PROCESSES

IDLE_LIMIT = 120
MIN_SEGMENT = 2


class LiveActivity:
    """Текущий сегмент, ещё не записанный в базу, — для интерфейса и проверки целей."""

    def __init__(self):
        self._lock = threading.Lock()
        self._segment = None

    def set(self, segment):
        with self._lock:
            self._segment = segment

    def get(self):
        with self._lock:
            return self._segment


class Tracker:
    def __init__(self, conn, source, device, idle_limit=IDLE_LIMIT, browser=None, live=None):
        self.conn = conn
        self.source = source
        self.browser = browser
        self.device = device
        self.idle_limit = idle_limit
        self.live = live or LiveActivity()
        self.current = None
        self.started = None
        self.last_input = None
        # программы и сайты из списка «не учитывать»: для них окно считается как бы отсутствующим
        self.excluded = (set(), set())

    def tick(self, now):
        idle = self.source.idle_seconds()
        self.last_input = now - idle
        if idle >= self.idle_limit:
            self._switch(None, now - idle, now)
        else:
            self._switch(self._active_window(), now, now)
        self.live.set(self.live_segment())

    # Текущий сегмент считается до последнего ввода, а не до «сейчас»: время, пока пользователь
    # ничего не трогает, в учёт не попадает. На паузе и после долгого простоя сегмента нет вовсе.
    def live_segment(self):
        if self.current is None:
            return None
        process, _, url = self.current
        end = max(self.started, self.last_input or self.started)
        return {"process": process, "domain": db.domain_of(url), "start": self.started, "end": end}

    def _active_window(self):
        win = self.source.active_window()
        if win is None:
            return None
        process, title = win
        url = None
        if self.browser and process in BROWSER_PROCESSES:
            url = self.browser.get()
        processes, domains = self.excluded
        if process in processes or db.domain_excluded(db.domain_of(url), domains):
            return None
        return process, title, url

    def stop(self, now):
        self._switch(None, now, now)
        self.live.set(None)

    def _switch(self, window, end, now):
        if window == self.current:
            return
        # Сначала убираем «живой» сегмент, потом пишем его в базу. Интерфейс читает базу раньше,
        # чем живой сегмент, поэтому один и тот же отрезок не может попасть в подсчёт дважды.
        self.live.set(None)
        if self.current is not None and end - self.started >= MIN_SEGMENT:
            process, title, url = self.current
            db.add_activity(
                self.conn, self.device, process, title, url, int(self.started), int(end)
            )
        self.current = window
        self.started = now


# Значок и понятное название программы достаются из её .exe один раз,
# когда программа впервые попала в учёт за время работы трекера.
def save_program_info(conn, source, process):
    path_of = getattr(source, "path_of", None)
    path = path_of(process) if path_of else None
    if not path:
        return
    if not db.get_icon(conn, "process", process):
        try:
            png = icons.exe_icon(path)
        except (OSError, ValueError):
            png = None
        if png:
            db.save_icon(conn, "process", process, png)
    if not db.get_label(conn, process):
        label = exe_description(path)
        if label:
            db.save_label(conn, process, label)


def load_source():
    if sys.platform == "win32":
        from tracklet.sources import windows
        return windows
    raise RuntimeError("unsupported platform: " + sys.platform)


# stop — остановить трекер (выход из программы), paused — пауза из меню в трее.
# На паузе текущий сегмент закрывается, и новые не начинаются.
# notify(заголовок, текст) — показ уведомления о целях и лимитах; проверка идёт здесь же,
# в потоке трекера, раз в CHECK_INTERVAL секунд — и при закрытом веб-интерфейсе тоже.
def run(db_path, browser=None, stop=None, paused=None, source=None, interval=1.0, live=None, notify=None):
    stop = stop or threading.Event()
    paused = paused or threading.Event()
    conn = db.connect(db_path)
    source = source or load_source()
    tracker = Tracker(conn, source, socket.gethostname(), browser=browser, live=live)
    checked = set()
    next_check = 0
    next_cleanup = 0
    while not stop.is_set():
        now = time.time()
        # раз в CHECK_INTERVAL: перечитать список «не учитывать» и проверить цели
        check_now = now >= next_check
        if check_now:
            next_check = now + goals.CHECK_INTERVAL
            tracker.excluded = db.excluded_sets(conn)
        if now >= next_cleanup:
            next_cleanup = now + 3600
            db.apply_retention(conn, now)
        if paused.is_set():
            tracker.stop(now)
        else:
            tracker.tick(now)
            if tracker.current and tracker.current[0] not in checked:
                checked.add(tracker.current[0])
                save_program_info(conn, source, tracker.current[0])
        if check_now and notify and db.get_meta(conn, "notifications", "on") == "on":
            goals.check(conn, now, tracker.live_segment(), notify)
        stop.wait(interval)
    tracker.stop(time.time())
    conn.close()
