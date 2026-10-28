import threading
import time
from urllib.parse import urlsplit

BROWSER_PROCESSES = {"chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "firefox.exe"}


def clean_url(url):
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


class BrowserState:
    def __init__(self):
        self._lock = threading.Lock()
        self._url = None
        # когда расширение последний раз сообщало о вкладке — для страницы «Начало работы»
        self.last_seen = None

    def set(self, url):
        with self._lock:
            self._url = clean_url(url)
            self.last_seen = time.time()

    def get(self):
        with self._lock:
            return self._url
