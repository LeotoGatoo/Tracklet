import asyncio
import base64
import hashlib
import ipaddress
import json
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from tracklet import db, icons

SYNC_PORT = 8766
CODE_TTL = 300
MAX_ATTEMPTS = 5
DISCOVER_REQUEST = b"TRACKLET_DISCOVER"


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def local_addresses():
    try:
        _, _, addresses = socket.gethostbyname_ex(socket.gethostname())
    except OSError:
        return []
    return [a for a in addresses if not a.startswith("127.")]


# Маршруты по умолчанию из «route print»: (шлюз, адрес компьютера, метрика).
def parse_default_routes(text):
    routes = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
            try:
                ipaddress.IPv4Address(parts[2])
                routes.append((parts[2], parts[3], int(parts[4])))
            except ValueError:
                continue
    return routes


# Какой из адресов компьютера, скорее всего, адрес в домашней сети — для QR-кода.
# У компьютера бывают адреса виртуальных адаптеров и VPN. Домашняя сеть — та, где есть шлюз
# в той же подсети; из таких предпочитаем типичные домашние диапазоны (192.168, затем 172.16–31, затем 10).
# Это догадка, поэтому остальные адреса тоже показываются пользователю.
def ordered_addresses(addresses, routes):
    def home_range(address):
        ip = ipaddress.IPv4Address(address)
        for rank, net in enumerate(("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")):
            if ip in ipaddress.IPv4Network(net):
                return rank
        return 3

    with_gateway = {}
    for gateway, address, metric in routes:
        same_net = ipaddress.IPv4Network(address + "/24", strict=False)
        if address in addresses and ipaddress.IPv4Address(gateway) in same_net:
            with_gateway[address] = metric
    return sorted(addresses, key=lambda a: (a not in with_gateway, home_range(a), with_gateway.get(a, 0)))


def addresses_for_phone():
    addresses = local_addresses()
    if sys.platform != "win32":
        return addresses
    try:
        out = subprocess.run(
            ["route", "print", "-4"], capture_output=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout.decode("cp866", "replace")
    except (OSError, subprocess.SubprocessError):
        return addresses
    return ordered_addresses(addresses, parse_default_routes(out))


# APK входит в установщик программы; при запуске из исходников берётся последняя release-сборка.
def find_apk():
    if getattr(sys, "frozen", False):
        path = Path(__file__).with_name("apk") / "tracklet.apk"
    else:
        path = Path(__file__).resolve().parent.parent / "android/app/build/outputs/apk/release/app-release.apk"
    return path if path.exists() else None


def discovery_reply(data):
    if data.strip() != DISCOVER_REQUEST:
        return None
    return json.dumps({"service": "tracklet", "port": SYNC_PORT, "name": socket.gethostname()}).encode()


class DiscoveryProtocol(asyncio.DatagramProtocol):
    """Отвечает на широковещательный запрос телефона, чтобы тот узнал адрес компьютера."""

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        reply = discovery_reply(data)
        if reply:
            self.transport.sendto(reply, addr)


async def serve_discovery():
    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(DiscoveryProtocol, local_addr=("0.0.0.0", SYNC_PORT))


class Pairing:
    """Одноразовый код сопряжения. Живёт в памяти, действует CODE_TTL секунд."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._lock = threading.Lock()
        self._code = None
        self._expires = 0
        self._attempts = 0

    def new_code(self):
        with self._lock:
            self._code = f"{secrets.randbelow(10**6):06d}"
            self._expires = self.clock() + CODE_TTL
            self._attempts = 0
            return self._code, int(self._expires)

    def use(self, code):
        with self._lock:
            if self._code is None or self.clock() > self._expires:
                return False
            if secrets.compare_digest(code, self._code):
                self._code = None
                return True
            # после нескольких неверных попыток код сгорает, чтобы его нельзя было подобрать
            self._attempts += 1
            if self._attempts >= MAX_ATTEMPTS:
                self._code = None
            return False


class PairIn(BaseModel):
    code: str = Field(min_length=6, max_length=6)
    name: str = Field(min_length=1, max_length=60)
    client_id: str | None = Field(default=None, min_length=8, max_length=64)


class AppUsageIn(BaseModel):
    package: str = Field(min_length=1, max_length=200)
    label: str = Field(max_length=200)
    seconds: int = Field(ge=0, le=3600)


class HourIn(BaseModel):
    start: int
    apps: list[AppUsageIn] = Field(max_length=500)


class UsageIn(BaseModel):
    hours: list[HourIn] = Field(max_length=24 * 40)


class IconsIn(BaseModel):
    # имя пакета → значок PNG в base64
    icons: dict[str, str] = Field(max_length=100)


def create_sync_app(db_path, pairing, clock=time.time, apk=find_apk):
    """Отдельное приложение для порта в локальной сети: только сопряжение и приём данных."""
    app = FastAPI(title="Tracklet sync", docs_url=None, redoc_url=None, openapi_url=None)

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    def get_device(authorization: str = Header(default=""), conn=Depends(get_conn)):
        token = authorization.removeprefix("Bearer ").strip()
        device = db.device_by_token_hash(conn, hash_token(token)) if token else None
        if device is None:
            raise HTTPException(401, "unknown device")
        return device

    # Скачивание приложения для телефона по QR-коду, ещё до сопряжения, поэтому без токена:
    # это просто файл приложения, никаких данных в нём нет.
    @app.get("/download/tracklet.apk")
    def download_apk():
        path = apk()
        if path is None:
            raise HTTPException(404, "no apk")
        return FileResponse(path, media_type="application/vnd.android.package-archive", filename="tracklet.apk")

    @app.post("/sync/pair")
    def pair(body: PairIn, conn=Depends(get_conn)):
        if not pairing.use(body.code):
            raise HTTPException(403, "wrong or expired code")
        token = secrets.token_urlsafe(32)
        device_id, name = db.add_device(
            conn, body.name.strip(), hash_token(token), int(clock()),
            reserved=[socket.gethostname()], client_id=body.client_id,
        )
        return {"device_id": device_id, "name": name, "token": token}

    @app.get("/sync/config")
    def config(device=Depends(get_device), conn=Depends(get_conn)):
        return db.phone_config(conn)

    @app.get("/sync/status")
    def status(device=Depends(get_device)):
        return {"name": device["name"]}

    @app.post("/sync/usage")
    def usage(body: UsageIn, device=Depends(get_device), conn=Depends(get_conn)):
        now = int(clock())
        for hour in body.hours:
            if hour.start % 3600 or hour.start > now:
                raise HTTPException(422, "hour start must be a past full hour")
        db.save_hourly_usage(conn, device, [h.model_dump() for h in body.hours], now)
        # в ответе — пакеты, значков которых у компьютера ещё нет: телефон пришлёт их отдельным запросом
        packages = {app.package for hour in body.hours for app in hour.apps} - db.excluded_sets(conn)[0]
        return {"saved_hours": len(body.hours), "missing_icons": db.missing_icons(conn, "process", packages)}

    @app.post("/sync/icons")
    def upload_icons(body: IconsIn, device=Depends(get_device), conn=Depends(get_conn)):
        saved = 0
        for package, data in body.icons.items():
            if len(package) > 200:
                continue
            try:
                png = icons.normalize(base64.b64decode(data, validate=True))
            except ValueError:
                continue
            db.save_icon(conn, "process", package, png)
            saved += 1
        return {"saved": saved}

    return app
