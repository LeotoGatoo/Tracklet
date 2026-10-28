import socket
import sys
import threading
import time

from tracklet import db, icons
from tracklet.exeinfo import exe_description
from tracklet.browser import BROWSER_PROCESSES, BrowserState

IDLE_LIMIT = 120
MIN_SEGMENT = 2


class Tracker:
    def __init__(self, conn, source, device, idle_limit=IDLE_LIMIT, browser=None):
        self.conn = conn
        self.source = source
        self.browser = browser
        self.device = device
        self.idle_limit = idle_limit
        self.current = None
        self.started = None

    def tick(self, now):
        idle = self.source.idle_seconds()
        if idle >= self.idle_limit:
            self._switch(None, now - idle, now)
        else:
            self._switch(self._active_window(), now, now)

    def _active_window(self):
        win = self.source.active_window()
        if win is None:
            return None
        process, title = win
        url = None
        if self.browser and process in BROWSER_PROCESSES:
            url = self.browser.get()
        return process, title, url

    def stop(self, now):
        self._switch(None, now, now)

    def _switch(self, window, end, now):
        if window == self.current:
            return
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
def run(db_path, browser=None, stop=None, paused=None, source=None, interval=1.0):
    stop = stop or threading.Event()
    paused = paused or threading.Event()
    conn = db.connect(db_path)
    source = source or load_source()
    tracker = Tracker(conn, source, socket.gethostname(), browser=browser)
    checked = set()
    while not stop.is_set():
        now = time.time()
        if paused.is_set():
            tracker.stop(now)
        else:
            tracker.tick(now)
            if tracker.current and tracker.current[0] not in checked:
                checked.add(tracker.current[0])
                save_program_info(conn, source, tracker.current[0])
        stop.wait(interval)
    tracker.stop(time.time())
    conn.close()
