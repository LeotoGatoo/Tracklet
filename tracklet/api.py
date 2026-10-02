import sqlite3

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from tracklet import db
from tracklet.browser import BrowserState


class CategoryIn(BaseModel):
    name: str
    color: str | None = None


class TabIn(BaseModel):
    url: str | None = None


class ProcessCategoryIn(BaseModel):
    category_id: int


def create_app(db_path, browser=None):
    browser = browser or BrowserState()
    app = FastAPI(title="Tracklet")

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    @app.get("/api/activity")
    def activity(start: int, end: int, conn=Depends(get_conn)):
        return [dict(r) for r in db.get_activity(conn, start, end)]

    @app.get("/api/summary")
    def summary(start: int, end: int, conn=Depends(get_conn)):
        return {
            "by_category": [dict(r) for r in db.time_by_category(conn, start, end)],
            "by_process": [dict(r) for r in db.time_by_process(conn, start, end)],
        }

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

    @app.put("/api/processes/{process}/category")
    def set_category(process: str, body: ProcessCategoryIn, conn=Depends(get_conn)):
        try:
            db.set_process_category(conn, process, body.category_id)
        except sqlite3.IntegrityError:
            raise HTTPException(404, "category not found")
        return {"process": process, "category_id": body.category_id}

    @app.post("/api/browser/tab", status_code=204)
    def browser_tab(body: TabIn):
        browser.set(body.url)

    return app

