import sqlite3

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from tracklet import db


class CategoryIn(BaseModel):
    name: str
    color: str | None = None


class ProcessCategoryIn(BaseModel):
    category_id: int


def create_app(db_path):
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

    return app


if __name__ == "__main__":
    import sys

    import uvicorn

    path = sys.argv[1] if len(sys.argv) > 1 else "tracklet.db"
    uvicorn.run(create_app(path), host="127.0.0.1", port=8765)
