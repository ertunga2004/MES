"""FastAPI application and the first local browser screens."""

from __future__ import annotations

import asyncio
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import select
from starlette.middleware.sessions import SessionMiddleware

from erp_production.config import PROJECT_ROOT, settings
from erp_production.db import get_db
from erp_production.routes import api as production_api, ui as production_ui
from erp_production.outbox import recover_in_flight, run_outbox_worker
from erp_production.mes_events import router as mes_event_router
from erp_production.reconciliation import run_reconciliation_worker
from erp_production.imports import router as imports_router
from erp_production.quantities import register_qty_filter

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
register_qty_filter(templates)


def _migrate_database() -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate()
    settings.data_directory.mkdir(parents=True, exist_ok=True)
    _migrate_database()
    recover_in_flight()
    stop_worker = asyncio.Event()
    worker_task = asyncio.create_task(run_outbox_worker(stop_worker), name="mes-outbox-worker")
    reconciliation_task = asyncio.create_task(run_reconciliation_worker(stop_worker), name="mes-reconciliation-worker")
    try:
        yield
    finally:
        stop_worker.set()
        await asyncio.gather(worker_task, reconciliation_task)


app = FastAPI(title="ERP Üretim", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret or secrets.token_urlsafe(48),
    session_cookie="erp_session",
    same_site="lax",
    https_only=False,
    max_age=60 * 60 * 8,
)
app.include_router(production_api)
app.include_router(production_ui)
app.include_router(mes_event_router)
app.include_router(imports_router)
if settings.environment == "test":
    from erp_production.simulator import router as mes_simulator_router

    app.include_router(mes_simulator_router)


@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)) -> Response:
    from erp_production.models import Station, WorkOrder, WorkOrderOperation, StationSnapshot
    from erp_production.routing import station_query

    active_stations = db.scalars(station_query().where(Station.active.is_(True))).all()
    selected_station_id = request.query_params.get("station_id", "")
    visible_stations = active_stations
    if selected_station_id.isdigit():
        selected_id = int(selected_station_id)
        if any(station.id == selected_id for station in active_stations):
            visible_stations = [station for station in active_stations if station.id == selected_id]
        else:
            selected_station_id = ""
    else:
        selected_station_id = ""
    stations = []
    for station in visible_stations:
        snapshot = db.get(StationSnapshot, station.id)
        operation = db.scalars(select(WorkOrderOperation).where(
            WorkOrderOperation.station_id == station.id,
            WorkOrderOperation.status.in_(("RELEASED", "IN_PROGRESS", "PAUSED")),
        ).order_by(WorkOrderOperation.id.desc()).limit(1)).first()
        order = db.get(WorkOrder, operation.work_order_id) if operation else None
        stations.append({"station": station, "state": snapshot.state if snapshot else "unknown",
                         "last_seen": snapshot.occurred_at if snapshot else None,
                         "operation": operation, "order": order})
    active_orders = db.scalars(select(WorkOrder).where(
        WorkOrder.status.in_(("PLANNED", "RELEASED", "IN_PROGRESS", "PAUSED"))
    ).order_by(WorkOrder.priority.desc(), WorkOrder.created_at.desc()).limit(12)).all()
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={"active_stations": active_stations, "stations": stations,
                 "selected_station_id": selected_station_id,
                 "active_orders": active_orders, "environment": settings.environment},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "application": "erp-production"}

