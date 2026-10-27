import asyncio
import sys
import threading

import uvicorn

from tracklet import db, tracker
from tracklet.api import create_app
from tracklet.browser import BrowserState
from tracklet.sync import SYNC_PORT, Pairing, create_sync_app, serve_discovery

path = sys.argv[1] if len(sys.argv) > 1 else "tracklet.db"
browser = BrowserState()
pairing = Pairing()

conn = db.connect(path)
db.seed_defaults(conn)
db.backfill_labels(conn)
conn.close()

threading.Thread(target=tracker.run, args=(path, browser), daemon=True).start()

# интерфейс и весь API доступны только с этого компьютера,
# в локальную сеть открыт лишь порт синхронизации с телефоном
local = uvicorn.Server(uvicorn.Config(create_app(path, browser, pairing), host="127.0.0.1", port=8765))
network = uvicorn.Server(uvicorn.Config(create_sync_app(path, pairing), host="0.0.0.0", port=SYNC_PORT))


async def main():
    await serve_discovery()
    await asyncio.gather(local.serve(), network.serve())


asyncio.run(main())
