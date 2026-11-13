import asyncio
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from tracklet import db, tracker
from tracklet.api import create_app
from tracklet.browser import BrowserState
from tracklet.sync import SYNC_PORT, Pairing, create_sync_app, serve_discovery
from tracklet.tracker import LiveActivity

LOCAL_PORT = 8765
URL = f"http://127.0.0.1:{LOCAL_PORT}"


# Установленная программа (Tracklet.exe, собранный PyInstaller) хранит данные в профиле пользователя.
# При запуске из исходников база лежит в папке проекта, как при разработке.
# В обоих случаях путь не зависит от текущей папки: при автозапуске она системная.
def data_dir():
    if getattr(sys, "frozen", False):
        path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Tracklet"
        path.mkdir(parents=True, exist_ok=True)
        return path
    return Path(__file__).resolve().parent.parent


class Notifier:
    """Уведомления о целях и лимитах: системные уведомления Windows через значок в трее.
    Пока значка нет (запуск с --console или самое начало работы) — только запись в журнал."""

    def __init__(self):
        self.icon = None

    def __call__(self, title, text):
        print(f"[уведомление] {title}: {text}", flush=True)
        if self.icon is not None and self.icon.HAS_NOTIFICATION:
            self.icon.notify(text, title)


def already_running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", LOCAL_PORT)) == 0


class TrackletApp:
    """Трекер в своём потоке и оба сервера в другом; главный поток остаётся для значка в трее."""

    def __init__(self, db_path):
        self.db_path = db_path
        self.first_run = not Path(db_path).exists()
        self.stop = threading.Event()
        self.paused = threading.Event()
        browser = BrowserState()
        pairing = Pairing()
        self.live = LiveActivity()
        self.notifier = Notifier()

        conn = db.connect(db_path)
        db.seed_defaults(conn)
        db.backfill_labels(conn)
        db.apply_retention(conn, time.time())
        conn.close()

        # интерфейс и весь API доступны только с этого компьютера,
        # в локальную сеть открыт лишь порт синхронизации с телефоном
        self.local = uvicorn.Server(uvicorn.Config(
            create_app(db_path, browser, pairing, self.live), host="127.0.0.1", port=LOCAL_PORT
        ))
        self.network = uvicorn.Server(uvicorn.Config(
            create_sync_app(db_path, pairing), host="0.0.0.0", port=SYNC_PORT
        ))
        self.tracker_thread = threading.Thread(
            target=tracker.run,
            kwargs={
                "db_path": db_path, "browser": browser, "stop": self.stop, "paused": self.paused,
                "live": self.live, "notify": self.notifier,
            },
            daemon=True,
        )
        self.server_thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self):
        async def main():
            await serve_discovery()
            await asyncio.gather(self.local.serve(), self.network.serve())

        asyncio.run(main())

    def start(self):
        self.tracker_thread.start()
        self.server_thread.start()

    def shutdown(self):
        self.stop.set()
        self.local.should_exit = True
        self.network.should_exit = True
        # трекер дописывает текущий сегмент перед выходом
        self.tracker_thread.join(timeout=5)
        self.server_thread.join(timeout=5)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    console = "--console" in sys.argv
    db_path = Path(args[0]) if args else data_dir() / "tracklet.db"

    # без консоли (pythonw или Tracklet.exe) выводу некуда писать — пишем в файл рядом с базой
    if sys.stdout is None:
        log = open(db_path.with_suffix(".log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    # второй запуск (например, автозапуск и ярлык) просто открывает уже работающий интерфейс
    if already_running():
        webbrowser.open(URL)
        return

    app = TrackletApp(db_path)
    app.start()
    if app.first_run:
        webbrowser.open(URL + "/start.html")
    if console:
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            app.shutdown()
    else:
        from tracklet.tray import run_tray
        run_tray(app)
