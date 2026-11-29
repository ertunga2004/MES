"""Test-only HTML controls for signed MES events and Mock command outcomes."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp_production.config import PROJECT_ROOT, settings
from erp_production.db import get_db
from erp_production.mes_events import parse_event_payload, process_event, verify_event_signature_values
from erp_production.mes_gateway import mock_mes_gateway
from erp_production.models import MesOutbox, WorkOrder
from erp_production.security import csrf_token, require_ui_authenticated, validate_csrf

router = APIRouter(dependencies=[Depends(require_ui_authenticated)])
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "erp_production" / "templates"))


def _page(request: Request, db: Session, output: str | None = None) -> HTMLResponse:
    orders = db.scalars(select(WorkOrder).order_by(WorkOrder.created_at.desc())).all()
    commands = db.scalars(select(MesOutbox).order_by(MesOutbox.id.desc()).limit(100)).all()
    return templates.TemplateResponse(request=request, name="mes_simulator.html", context={
        "csrf_token": csrf_token(request), "orders": orders, "commands": commands, "output": output,
    })


@router.get("/dev/mes-simulator", response_class=HTMLResponse)
def simulator_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    if settings.environment != "test":
        raise HTTPException(status_code=404)
    return _page(request, db)


@router.post("/dev/mes-simulator/command-result", response_class=HTMLResponse)
def queue_command_result(
    request: Request,
    result: str = Form(...),
    code: str = Form("MES_REJECTED"),
    message: str = Form("Mock MES komutu reddetti."),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    if settings.environment != "test":
        raise HTTPException(status_code=404)
    validate_csrf(request, submitted_csrf)
    try:
        mock_mes_gateway.queue_result(result, code or None, message or None)
    except ValueError as exc:
        return _page(request, db, str(exc))
    return _page(request, db, f"Bir sonraki Mock MES komutu için {result} sonucu kuyruğa alındı.")


@router.post("/dev/mes-simulator/send-event", response_class=HTMLResponse)
def send_simulated_event(
    request: Request,
    event_type: str = Form(...),
    work_order_id: int | None = Form(None),
    completed_qty_total: int = Form(0),
    station_state: str = Form("online"),
    error_code: str = Form("CYCLE_UNCERTAIN"),
    error_message: str = Form("Çevrim sonucu operatör doğrulaması bekliyor."),
    duplicate: bool = Form(False),
    stale: bool = Form(False),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    if settings.environment != "test":
        raise HTTPException(status_code=404)
    validate_csrf(request, submitted_csrf)
    order = db.get(WorkOrder, work_order_id) if work_order_id else None
    if work_order_id and order is None:
        return _page(request, db, "İş emri bulunamadı.")
    event_payload: dict
    if event_type in {"PROGRESS", "TARGET_REACHED"}:
        event_payload = {"completed_qty_total": completed_qty_total}
    elif event_type == "STATION_STATE":
        event_payload = {"state": station_state}
    elif event_type == "ERROR":
        event_payload = {"code": error_code, "message": error_message}
    else:
        return _page(request, db, "Desteklenmeyen event türü.")
    event = {
        "contract_version": "1",
        "source_event_id": f"sim-{uuid4()}",
        "mes_job_id": order.mes_job_id if order else None,
        "event_type": event_type,
        "occurred_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "payload": event_payload,
    }
    if event_type != "STATION_STATE" and order is None:
        return _page(request, db, "Bu event için bir iş emri seçin.")
    event_rows = [event]
    if stale and event_type in {"PROGRESS", "TARGET_REACHED"}:
        event_rows.append({**event, "source_event_id": f"sim-{uuid4()}",
                           "payload": {"completed_qty_total": max(0, completed_qty_total - 1)}})
    if duplicate:
        event_rows.append(event)

    body = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(time.time()))
    canonical = f"POST\n/api/mes/events\n{timestamp}\n{hashlib.sha256(body).hexdigest()}".encode("utf-8")
    signature = "v1=" + hmac.new(settings.mes_event_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    verify_event_signature_values("POST", "/api/mes/events", timestamp, signature, body)
    parsed = parse_event_payload(body, batch=False)[0]
    results = [process_event(db, parsed).model_dump(mode="json")]
    for row in event_rows[1:]:
        if row is event:
            results.append(process_event(db, parsed).model_dump(mode="json"))
        else:
            stale_body = json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            stale_timestamp = str(int(time.time()))
            stale_canonical = f"POST\n/api/mes/events\n{stale_timestamp}\n{hashlib.sha256(stale_body).hexdigest()}".encode("utf-8")
            stale_signature = "v1=" + hmac.new(settings.mes_event_secret.encode("utf-8"), stale_canonical, hashlib.sha256).hexdigest()
            verify_event_signature_values("POST", "/api/mes/events", stale_timestamp, stale_signature, stale_body)
            results.append(process_event(db, parse_event_payload(stale_body, batch=False)[0]).model_dump(mode="json"))
    if order and event_type in {"PROGRESS", "TARGET_REACHED"}:
        mock_mes_gateway.record_progress(order.mes_job_id, completed_qty_total,
                                         "COMPLETED" if event_type == "TARGET_REACHED" else "IN_PROGRESS")
    output = json.dumps({"request_body": event, "timestamp": timestamp, "signature": signature, "results": results},
                        ensure_ascii=False, indent=2)
    return _page(request, db, output)
