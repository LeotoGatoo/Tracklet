import base64
import csv
import io
import json
import sqlite3
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tracklet import db, goals, icons
from tracklet.browser import BrowserState, clean_url
from tracklet.sync import SYNC_PORT, Pairing, addresses_for_phone, find_apk, local_addresses
from tracklet.tracker import LiveActivity

WEB_DIR = Path(__file__).with_name("web")
STEPS = {"hour": 3600, "day": 86400}
DeviceScope = Query("all", pattern="^(all|computer|phones)$")


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str | None = Field(default=None, pattern="^#[0-9a-fA-F]{6}$")


class TabIn(BaseModel):
    url: str | None = None


class TabIconIn(BaseModel):
    url: str = Field(max_length=2000)
    png: str = Field(max_length=400_000)  # картинка в base64


class CategoryFileIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(pattern="^#[0-9a-fA-F]{6}$")


class SettingsIn(BaseModel):
    format: str = Field(pattern="^tracklet-settings$")
    version: int
    categories: list[CategoryFileIn] = Field(max_length=200)
    process_rules: dict[str, str] = Field(max_length=5000)
    domain_rules: dict[str, str] = Field(max_length=5000)


class ProcessCategoryIn(BaseModel):
    category_id: int


class GoalIn(BaseModel):
    kind: str = Field(pattern="^(goal|limit)$")
    category_id: int
    minutes: int = Field(ge=1, le=24 * 60)
    scope: str = Field(pattern="^(computer|phones|all)$")
    warn_percent: int = Field(default=80, ge=50, le=95)
    enabled: bool = True
    days: str = Field(default=db.ALL_DAYS, pattern="^[1-7]{1,7}$")

    def days_set(self):
        return "".join(sorted(set(self.days)))


class SwitchIn(BaseModel):
    enabled: bool


class PeriodIn(BaseModel):
    start: int
    end: int


class RetentionIn(BaseModel):
    months: int = Field(ge=0, le=120)


class ExcludedIn(BaseModel):
    kind: str = Field(pattern="^(process|domain)$")
    name: str = Field(min_length=1, max_length=200)


# Программы Windows трекер хранит в нижнем регистре, домены регистр не различают,
# а имена пакетов Android различают (com.Slack) — их оставляем как есть.
def normalize_excluded(kind, name):
    name = name.strip()
    if kind == "domain":
        name = name.lower()
        return db.domain_of(name if "://" in name else "http://" + name) or name
    return name.lower() if name.lower().endswith((".exe", ".bin")) else name


def create_app(db_path, browser=None, pairing=None, live=None):
    browser = browser or BrowserState()
    pairing = pairing or Pairing()
    live = live or LiveActivity()
    app = FastAPI(title="Tracklet")

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    @app.get("/api/activity")
    def activity(start: int, end: int, device: str = DeviceScope, conn=Depends(get_conn)):
        return [dict(r) for r in db.get_activity(conn, start, end, device)]

    @app.get("/api/summary")
    def summary(start: int, end: int, device: str = DeviceScope, conn=Depends(get_conn)):
        return {
            "by_category": [dict(r) for r in db.time_by_category(conn, start, end, device)],
            "by_process": [dict(r) for r in db.time_by_process(conn, start, end, device)],
            "by_domain": [dict(r) for r in db.time_by_domain(conn, start, end, device)],
        }

    @app.get("/api/buckets")
    def buckets(start: int, end: int, by: str = "hour", device: str = DeviceScope, conn=Depends(get_conn)):
        if by not in STEPS:
            raise HTTPException(400, "by must be hour or day")
        return db.time_buckets(conn, start, end, STEPS[by], device)

    @app.get("/api/categories")
    def categories(conn=Depends(get_conn)):
        return [dict(r) for r in db.list_categories(conn)]

    @app.post("/api/categories", status_code=201)
    def create_category(body: CategoryIn, conn=Depends(get_conn)):
        try:
            cat_id = db.add_category(conn, body.name, body.color)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "category already exists")
        return {"id": cat_id, "name": body.name}

    @app.delete("/api/categories/{category_id}", status_code=204)
    def delete_category(category_id: int, conn=Depends(get_conn)):
        if not db.delete_category(conn, category_id):
            raise HTTPException(404, "category not found")

    @app.put("/api/processes/{process}/category")
    def set_category(process: str, body: ProcessCategoryIn, conn=Depends(get_conn)):
        try:
            db.set_process_category(conn, process, body.category_id)
        except sqlite3.IntegrityError:
            raise HTTPException(404, "category not found")
        return {"process": process, "category_id": body.category_id}

    @app.put("/api/domains/{domain}/category")
    def set_domain_category(domain: str, body: ProcessCategoryIn, conn=Depends(get_conn)):
        try:
            db.set_domain_category(conn, domain, body.category_id)
        except sqlite3.IntegrityError:
            raise HTTPException(404, "category not found")
        return {"domain": domain, "category_id": body.category_id}

    @app.get("/api/rules")
    def rules(conn=Depends(get_conn)):
        return db.list_rules(conn)

    @app.delete("/api/processes/{process}/category", status_code=204)
    def delete_process_rule(process: str, conn=Depends(get_conn)):
        if not db.delete_process_rule(conn, process):
            raise HTTPException(404, "rule not found")

    @app.delete("/api/domains/{domain}/category", status_code=204)
    def delete_domain_rule(domain: str, conn=Depends(get_conn)):
        if not db.delete_domain_rule(conn, domain):
            raise HTTPException(404, "rule not found")

    @app.get("/api/goals")
    def list_goals(conn=Depends(get_conn)):
        now = time.time()
        return {
            "goals": goals.progress(conn, now, live.get),
            "notifications": db.get_meta(conn, "notifications", "on") == "on",
            "phone_synced_at": db.last_phone_sync(conn),
            "has_phone": bool(db.list_devices(conn)),
            "now": int(now),
        }

    @app.post("/api/goals", status_code=201)
    def create_goal(body: GoalIn, conn=Depends(get_conn)):
        try:
            goal_id = db.add_goal(
                conn, body.kind, body.category_id, body.minutes, body.scope,
                body.warn_percent, body.enabled, int(time.time()), body.days_set(),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(404, "category not found")
        return {"id": goal_id}

    @app.put("/api/goals/{goal_id}")
    def update_goal(goal_id: int, body: GoalIn, conn=Depends(get_conn)):
        _, _, today = goals.day_bounds(time.time())
        try:
            found = db.update_goal(
                conn, goal_id, body.kind, body.category_id, body.minutes, body.scope,
                body.warn_percent, body.enabled, today, body.days_set(),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(404, "category not found")
        if not found:
            raise HTTPException(404, "goal not found")
        return {"id": goal_id}

    @app.delete("/api/goals/{goal_id}", status_code=204)
    def delete_goal(goal_id: int, conn=Depends(get_conn)):
        if not db.delete_goal(conn, goal_id):
            raise HTTPException(404, "goal not found")

    # общий переключатель уведомлений на компьютере; сами цели при этом продолжают считаться
    @app.put("/api/notifications")
    def set_notifications(body: SwitchIn, conn=Depends(get_conn)):
        db.set_meta(conn, "notifications", "on" if body.enabled else "off")
        return {"enabled": body.enabled}

    @app.get("/api/data")
    def data(conn=Depends(get_conn)):
        return {**db.data_info(conn), "excluded": db.list_excluded(conn)}

    # Выгрузка своих данных за период: CSV открывается в Excel (BOM — чтобы кириллица читалась), JSON — для программ.
    @app.get("/api/export")
    def export(start: int, end: int, format: str = Query("csv", pattern="^(csv|json)$"), conn=Depends(get_conn)):
        rows = []
        for r in db.export_rows(conn, start, end):
            rows.append({
                "device": r["device"],
                "process": r["process"],
                "app": r["label"] or r["process"],
                "window_title": r["window_title"] or "",
                "url": r["url"] or "",
                "category": r["category"],
                "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["started_at"])),
                "end": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ended_at"])),
                "seconds": r["ended_at"] - r["started_at"],
            })
        name = "tracklet-" + time.strftime("%Y-%m-%d", time.localtime(start))
        if format == "json":
            body = json.dumps(rows, ensure_ascii=False, indent=1).encode("utf-8")
            media = "application/json"
        else:
            out = io.StringIO()
            writer = csv.DictWriter(out, fieldnames=list(rows[0]) if rows else ["device"], delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
            body = out.getvalue().encode("utf-8-sig")
            media = "text/csv"
        headers = {"Content-Disposition": f'attachment; filename="{name}.{format}"'}
        return Response(body, media_type=media, headers=headers)

    @app.post("/api/data/delete")
    def delete_data(body: PeriodIn, conn=Depends(get_conn)):
        return {"deleted": db.delete_period(conn, body.start, body.end)}

    @app.put("/api/data/retention")
    def set_retention(body: RetentionIn, conn=Depends(get_conn)):
        db.set_meta(conn, "retention_months", body.months)
        return {"deleted": db.apply_retention(conn, time.time())}

    @app.post("/api/excluded")
    def add_excluded(body: ExcludedIn, conn=Depends(get_conn)):
        name = normalize_excluded(body.kind, body.name)
        return {"name": name, "deleted": db.add_excluded(conn, body.kind, name)}

    @app.delete("/api/excluded/{kind}/{name}", status_code=204)
    def remove_excluded(kind: str, name: str, conn=Depends(get_conn)):
        if not db.remove_excluded(conn, kind, name):
            raise HTTPException(404, "not excluded")

    @app.get("/api/start")
    def start(conn=Depends(get_conn)):
        addresses = addresses_for_phone()
        has_urls = conn.execute("SELECT 1 FROM activity WHERE url IS NOT NULL LIMIT 1").fetchone()
        return {
            "extension_connected": browser.last_seen is not None or has_urls is not None,
            "devices": len(db.list_devices(conn)),
            "apk": find_apk() is not None,
            "port": SYNC_PORT,
            "addresses": addresses,
        }

    # QR-код рисуется на компьютере — без внешних сервисов
    @app.get("/api/qr.svg")
    def qr(text: str = Query(max_length=300)):
        import qrcode
        import qrcode.image.svg

        out = io.BytesIO()
        qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2).save(out)
        return Response(out.getvalue(), media_type="image/svg+xml")

    @app.get("/api/settings/export")
    def export_settings(conn=Depends(get_conn)):
        headers = {"Content-Disposition": 'attachment; filename="tracklet-settings.json"'}
        return JSONResponse(db.export_settings(conn), headers=headers)

    @app.post("/api/settings/import")
    def import_settings(
        body: SettingsIn,
        mode: str = Query("merge", pattern="^(merge|replace)$"),
        conn=Depends(get_conn),
    ):
        return db.import_settings(conn, body.model_dump(), replace=mode == "replace")

    @app.post("/api/pairing")
    def new_pairing_code():
        code, expires_at = pairing.new_code()
        return {"code": code, "expires_at": expires_at, "addresses": local_addresses(), "port": SYNC_PORT}

    @app.get("/api/devices")
    def devices(conn=Depends(get_conn)):
        return [dict(r) for r in db.list_devices(conn)]

    @app.delete("/api/devices/{device_id}", status_code=204)
    def delete_device(device_id: int, conn=Depends(get_conn)):
        if not db.revoke_device(conn, device_id, int(time.time())):
            raise HTTPException(404, "device not found")

    # в ответе — нужен ли значок этого сайта: расширение пришлёт его один раз
    @app.post("/api/browser/tab")
    def browser_tab(body: TabIn, conn=Depends(get_conn)):
        browser.set(body.url)
        domain = db.domain_of(browser.get())
        return {"need_icon": domain is not None and db.get_icon(conn, "domain", domain) is None}

    @app.post("/api/browser/icon", status_code=204)
    def browser_icon(body: TabIconIn, conn=Depends(get_conn)):
        domain = db.domain_of(clean_url(body.url))
        if domain is None:
            raise HTTPException(422, "not a web page")
        try:
            png = icons.normalize(base64.b64decode(body.png, validate=True))
        except ValueError:
            raise HTTPException(422, "not an image")
        db.save_icon(conn, "domain", domain, png)

    @app.get("/api/icons/{kind}/{name}")
    def icon(kind: str, name: str, conn=Depends(get_conn)):
        png = db.get_icon(conn, kind, name) if kind in ("process", "domain") else None
        if png is None:
            raise HTTPException(404, "no icon")
        return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=3600"})

    # окно расширения показывает, что Tracklet запущен и какой адрес он получил
    @app.get("/api/browser/status")
    def browser_status():
        return {"app": "tracklet", "url": browser.get()}

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True))
    return app

