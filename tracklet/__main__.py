import sys
import threading

import uvicorn

from tracklet import db, tracker
from tracklet.api import create_app
from tracklet.browser import BrowserState

path = sys.argv[1] if len(sys.argv) > 1 else "tracklet.db"
browser = BrowserState()

conn = db.connect(path)
db.seed_defaults(conn)
conn.close()

threading.Thread(target=tracker.run, args=(path, browser), daemon=True).start()
uvicorn.run(create_app(path, browser), host="127.0.0.1", port=8765)
