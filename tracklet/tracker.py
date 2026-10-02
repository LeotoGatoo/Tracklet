import socket
import sys
import time

from tracklet import db

IDLE_LIMIT = 120
MIN_SEGMENT = 2


class Tracker:
    def __init__(self, conn, source, device, idle_limit=IDLE_LIMIT):
        self.conn = conn
        self.source = source
        self.device = device
        self.idle_limit = idle_limit
        self.current = None
        self.started = None

    def tick(self, now):
        idle = self.source.idle_seconds()
        if idle >= self.idle_limit:
            self._switch(None, now - idle, now)
        else:
            self._switch(self.source.active_window(), now, now)

    def stop(self, now):
        self._switch(None, now, now)

    def _switch(self, window, end, now):
        if window == self.current:
            return
        if self.current is not None and end - self.started >= MIN_SEGMENT:
            process, title = self.current
            db.add_activity(
                self.conn, self.device, process, title, None, int(self.started), int(end)
            )
        self.current = window
        self.started = now


def load_source():
    if sys.platform == "win32":
        from tracklet.sources import windows
        return windows
    raise RuntimeError("unsupported platform: " + sys.platform)


def run(db_path, interval=1.0):
    conn = db.connect(db_path)
    tracker = Tracker(conn, load_source(), socket.gethostname())
    try:
        while True:
            tracker.tick(time.time())
            time.sleep(interval)
    except KeyboardInterrupt:
        tracker.stop(time.time())


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "tracklet.db")
