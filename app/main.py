import os
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Load .env from project root without overriding already-set OS env vars
_ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
if os.path.isfile(_ENV_PATH):
    with open(_ENV_PATH, "r", encoding="utf-8") as _ef:
        for _line in _ef:
            _line = _line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _k, _v = _line.split("=", 1)
            _k = _k.strip()
            _v = _v.strip().strip('"').strip("'")
            if _k and _v:
                os.environ.setdefault(_k, _v)

from app.auth import get_current_user, require_non_requester
from app.database import engine
from app.models.tables import Base
from app.routers import (
    parts,
    forecast,
    stockout,
    overstock,
    orders,
    dashboard,
    whatif,
    suppliers,
    auth,
    anomalies,
    urgent,
    docs,
    assistant,
    notifications,
    imports,
    users,
    part_requests,
)
from app.seed import seed

# Create all tables and seed data on startup
Base.metadata.create_all(bind=engine)
with engine.begin() as _conn:
    _cols = {row[1] for row in _conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
    if "account_status" not in _cols:
        _conn.exec_driver_sql("ALTER TABLE users ADD COLUMN account_status TEXT NOT NULL DEFAULT 'Approved'")
    _po_cols = {row[1] for row in _conn.exec_driver_sql("PRAGMA table_info(purchase_orders)").fetchall()}
    if "created_by_email" not in _po_cols:
        _conn.exec_driver_sql("ALTER TABLE purchase_orders ADD COLUMN created_by_email TEXT")
seed()

app = FastAPI(
    title="SpareFlow API",
    version="1.0.0",
    description="SpareFlow — Predict · Procure · Perform (MF03)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

_auth_dep = [Depends(get_current_user)]
_non_req_dep = [Depends(require_non_requester)]

app.include_router(dashboard.router, dependencies=_non_req_dep)
app.include_router(parts.router, dependencies=_auth_dep)
app.include_router(forecast.router, dependencies=_non_req_dep)
app.include_router(stockout.router, dependencies=_non_req_dep)
app.include_router(overstock.router, dependencies=_non_req_dep)
app.include_router(orders.router, dependencies=_auth_dep)
app.include_router(part_requests.router, dependencies=_auth_dep)
app.include_router(whatif.router, dependencies=_non_req_dep)
app.include_router(suppliers.router, dependencies=_non_req_dep)
app.include_router(auth.router)
app.include_router(anomalies.router, dependencies=_non_req_dep)
app.include_router(urgent.router, dependencies=_auth_dep)
app.include_router(docs.router, dependencies=_auth_dep)
app.include_router(assistant.router, dependencies=_auth_dep)
app.include_router(notifications.router, dependencies=_non_req_dep)
app.include_router(imports.router, dependencies=_auth_dep)
app.include_router(users.router, dependencies=_auth_dep)


@app.exception_handler(Exception)
async def safe_internal_error_handler(_request: Request, _exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again."},
    )


_DIST_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "spareparts-frontend", "dist")
_ASSETS_DIR = os.path.join(_DIST_DIR, "assets")
if os.path.isdir(_ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=_ASSETS_DIR), name="frontend_assets")


@app.get("/vite.svg")
def vite_svg():
    svg_path = os.path.join(_DIST_DIR, "vite.svg")
    if os.path.isfile(svg_path):
        return FileResponse(svg_path)
    return JSONResponse(status_code=404, content={"detail": "Not found"})


@app.get("/")
def root():
    index_path = os.path.join(_DIST_DIR, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path)
    return {"message": "SpareFlow API running", "docs": "/docs"}
