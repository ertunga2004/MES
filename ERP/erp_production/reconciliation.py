"""On-demand comparison of ERP and MES production totals."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from erp_production.config import settings
from erp_production.db import SessionLocal
from erp_production.mes_events import process_event
from erp_production.mes_gateway import MesGateway, get_mes_gateway
from erp_production.models import MesReconciliation, WorkOrder, WorkOrderEvent
from erp_production.pilot_route import check_pilot_completion, latest_pilot_command, pilot_error
from erp_production.schemas import MesEvent
from erp_production.work_orders import get_work_order


def reconcile_work_order(
    db: Session, order: WorkOrder, expected_version: int, actor: str,
    gateway: MesGateway | None = None, *, reason: str | None = None,
) -> MesReconciliation:
    pilot_release = latest_pilot_command(db, order)
    if pilot_release is not None:
        return reconcile_pilot_order(db, order, pilot_release, expected_version, actor, reason)
    if any(operation.route_template_step_id is not None for operation in order.operations):
        raise HTTPException(status_code=409, detail={"code": "OPERATION_RECONCILIATION_REQUIRED", "message": "Rota kullanılan iş emirlerinde sayaçlar operasyon bazında MES olaylarıyla eşitlenir; iş emri seviyesinde eşitleme desteklenmiyor."})
    gateway = gateway or get_mes_gateway()
    if order.version != expected_version:
        raise HTTPException(status_code=409, detail={
            "code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.",
            "current_version": order.version,
        })
    try:
        progress = gateway.get_work_order_progress(order.mes_job_id)
    except Exception as exc:  # transport failures become reviewable history rows
        progress = None
        failure = f"{type(exc).__name__}: {exc}"[:1000]
    else:
        failure = "MES ilerleme bilgisi bulunamadı."

    now = datetime.now(timezone.utc)
    erp_total = order.completed_qty
    if not isinstance(progress, dict) or isinstance(progress.get("completed_qty_total"), bool) or not isinstance(progress.get("completed_qty_total"), int) or progress["completed_qty_total"] < 0:
        row = MesReconciliation(work_order_id=order.id, result="UNAVAILABLE", erp_completed_qty=erp_total,
                                mes_completed_qty=None, details=failure)
        order.reconciliation_flag = True
        order.mes_sync_status = "WARNING"
        order.version += 1
        db.add(row)
        db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                              reason=f"MES mutabakatı kullanılamıyor: {failure}", actor=actor))
        db.commit()
        db.refresh(row)
        return row

    mes_total = progress["completed_qty_total"]
    result = "MATCHED" if mes_total == erp_total else ("MES_AHEAD" if mes_total > erp_total else "ERP_AHEAD")
    if mes_total > erp_total:
        reported_at = progress.get("reported_at_utc")
        if isinstance(reported_at, str):
            try:
                event_time = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
            except ValueError:
                event_time = now
        else:
            event_time = now
        event = MesEvent(
            contract_version="1",
            source_event_id=f"reconcile-{uuid4()}",
            mes_job_id=order.mes_job_id,
            event_type="PROGRESS",
            occurred_at_utc=event_time if event_time.tzinfo else event_time.replace(tzinfo=timezone.utc),
            payload={"completed_qty_total": mes_total},
        )
        process_event(db, event)
        order = get_work_order(db, order.id)

    order.reconciled_completed_qty = mes_total
    order.last_reconciled_at = now
    parity = mes_total == order.completed_qty
    order.reconciliation_flag = not parity or order.stock_mismatch or order.target_exceeded
    if order.reconciliation_flag:
        order.mes_sync_status = "WARNING"
    elif order.mes_sync_status == "WARNING":
        order.mes_sync_status = "SYNCED"
    order.version += 1
    row = MesReconciliation(
        work_order_id=order.id,
        result=result,
        erp_completed_qty=erp_total,
        mes_completed_qty=mes_total,
        details=(f"Sayaçlar eşit: {mes_total}." if parity else
                 f"ERP={erp_total}, MES={mes_total}; ERP sayacı otomatik azaltılmadı."),
    )
    db.add(row)
    db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                          reason=f"MES mutabakatı {result}: ERP={erp_total}, MES={mes_total}", actor=actor))
    db.commit()
    db.refresh(row)
    return row


def reconcile_pilot_order(db, order, release, expected_version, actor, reason):
    reason = (reason or "").strip()
    if not 0 < len(reason) <= 350:
        raise pilot_error("RECONCILIATION_REQUIRED", "Pilot stok ve sayaç mutabakatı için gerekçe girin.")
    previous = order.status
    result = db.execute(update(WorkOrder).where(
        WorkOrder.id == order.id, WorkOrder.version == expected_version
    ).values(version=WorkOrder.version + 1))
    if result.rowcount != 1:
        db.rollback()
        raise pilot_error("VERSION_CONFLICT", "İş emri başka bir kullanıcı tarafından değiştirildi.")
    now = datetime.now(timezone.utc)
    row, problem = check_pilot_completion(db, order, release, now, review_reason=reason)
    if row is None:
        db.rollback()
        raise pilot_error("RECONCILIATION_REQUIRED", problem or "Dört operasyonun hedef ve sayaç kayıtları tamamlanmalıdır.")
    db.add(WorkOrderEvent(work_order_id=order.id, from_status=previous, to_status=order.status,
                          reason=f"Pilot stok ve sayaç mutabakatı: {reason}", actor=actor))
    db.commit()
    return row


def list_reconciliations(db: Session, work_order_id: int) -> list[MesReconciliation]:
    return list(db.scalars(select(MesReconciliation).where(MesReconciliation.work_order_id == work_order_id)
                           .order_by(MesReconciliation.id.desc())).all())


async def run_reconciliation_worker(stop_event: asyncio.Event, gateway: MesGateway | None = None) -> None:
    gateway = gateway or get_mes_gateway()
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.reconciliation_interval_seconds)
        except TimeoutError:
            try:
                await asyncio.to_thread(reconcile_open_work_orders, gateway)
            except Exception:
                pass


def reconcile_open_work_orders(gateway: MesGateway | None = None) -> None:
    gateway = gateway or get_mes_gateway()
    with SessionLocal() as db:
        orders = db.scalars(select(WorkOrder).where(
            WorkOrder.status.in_(("RELEASED", "IN_PROGRESS", "PAUSED", "COMPLETED"))
        ).order_by(WorkOrder.id)).all()
        orders = [order for order in orders
                  if len(order.operations) <= 1 and not any(op.route_template_step_id is not None for op in order.operations)]
        ids = [(order.id, order.version) for order in orders]
    for order_id, version in ids:
        with SessionLocal() as db:
            order = db.get(WorkOrder, order_id)
            if order is None or order.version != version:
                continue
            try:
                reconcile_work_order(db, order, version, "reconciliation-worker", gateway)
            except Exception:
                db.rollback()

