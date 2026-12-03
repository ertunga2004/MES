"""Transactional outbox commands and the single-process delivery worker."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from erp_production.config import settings
from erp_production.db import SessionLocal
from erp_production.mes_gateway import CommandResponse, MesGateway, get_mes_gateway
from erp_production.models import MesOutbox, WorkOrder, WorkOrderEvent, WorkOrderOperation
from erp_production.pilot_route import check_pilot_completion, compile_pilot_route, latest_pilot_command, uses_pilot_route
from erp_production.work_orders import get_work_order
from erp_production.routing import aggregate_order_status

ACTIVE_OUTBOX_STATES = ("PENDING", "IN_FLIGHT", "ACCEPTED")


def _utc_string(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def request_release(
    db: Session,
    work_order: WorkOrder,
    expected_version: int,
    actor: str,
) -> tuple[WorkOrder, MesOutbox]:
    if work_order.version != expected_version:
        raise HTTPException(
            status_code=409,
            detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.", "current_version": work_order.version},
        )
    if uses_pilot_route(db, work_order):
        if work_order.status != "PLANNED" or any(op.status != "PLANNED" for op in work_order.operations):
            raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız planlanmış pilot rotası bırakılabilir."})
        last = latest_pilot_command(db, work_order)
        if last and last.status == "FAILED" and last.result is None:
            raise HTTPException(status_code=409, detail={"code": "RETRY_REQUIRED", "message": "Sonuç belirsiz; aynı request_id ile yeniden deneyin."})
        payload, materials = compile_pilot_route(db, work_order)
        row = _queue_command(db, work_order, expected_version, actor, "RELEASE_ROUTE", payload,
                             "MES RELEASE_ROUTE kuyruğa alındı", pilot_materials=materials)
        return get_work_order(db, work_order.id), row
    if len(work_order.operations) > 1 or any(operation.route_template_step_id is not None for operation in work_order.operations):
        raise HTTPException(status_code=409, detail={"code": "OPERATION_RELEASE_REQUIRED", "message": "Rota kullanılan iş emirleri operasyon adımı üzerinden MES'e bırakılmalıdır."})
    if not work_order.operations:
        raise HTTPException(status_code=422, detail={
            "code": "OPERATION_SNAPSHOT_REQUIRED",
            "message": "MES'e bırakmadan önce iş emrine katalogdan operasyon anlık görüntüsü eklenmelidir.",
        })
    if work_order.status not in {"PLANNED", "PAUSED"}:
        raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız PLANNED iş emri bırakılabilir veya PAUSED iş emri sürdürülebilir."})
    active = db.scalar(
        select(MesOutbox.id)
        .where(MesOutbox.work_order_id == work_order.id, MesOutbox.status.in_(ACTIVE_OUTBOX_STATES))
        .limit(1)
    )
    if active:
        raise HTTPException(status_code=409, detail={"code": "COMMAND_PENDING", "message": "Bu iş emri için MES komutu hâlâ bekliyor."})
    last_release = db.scalar(
        select(MesOutbox)
        .where(MesOutbox.work_order_id == work_order.id, MesOutbox.command == "RELEASE")
        .order_by(MesOutbox.id.desc())
        .limit(1)
    )
    if last_release and last_release.status == "FAILED" and last_release.result is None:
        raise HTTPException(status_code=409, detail={"code": "RETRY_REQUIRED", "message": "Sonuç belirsiz; aynı request_id ile yeniden deneyin."})

    request_id = str(uuid4())
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "contract_version": "1",
        "request_id": request_id,
        "command": "RELEASE",
        "mes_job_id": work_order.mes_job_id,
        "work_center_code": work_order.station.code,
        "operation_name": work_order.operations[0].operation_name,
        "instructions": (work_order.operations[0].instructions[:500]
                         if work_order.operations[0].instructions else None),
        "issued_at": _utc_string(now),
        "product_code": work_order.product.code,
        "target_qty": work_order.target_qty,
        "completed_qty": work_order.completed_qty,
        "planned_start": _utc_string(work_order.planned_start),
        "planned_end": _utc_string(work_order.planned_end),
    }
    outbox = MesOutbox(
        request_id=request_id,
        work_order_id=work_order.id,
        command="RELEASE",
        payload=payload,
        status="PENDING",
        attempts=0,
        next_attempt_at=now,
    )
    result = db.execute(
        update(WorkOrder)
        .where(WorkOrder.id == work_order.id, WorkOrder.version == expected_version, WorkOrder.status == work_order.status)
        .values(mes_sync_status="PENDING", version=WorkOrder.version + 1)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri eşzamanlı olarak değiştirildi."})
    db.add(outbox)
    db.add(
        WorkOrderEvent(
            work_order_id=work_order.id,
            from_status=work_order.status,
            to_status=work_order.status,
            reason=f"MES RELEASE kuyruğa alındı ({request_id})",
            actor=actor,
        )
    )
    db.commit()
    updated_order = get_work_order(db, work_order.id)
    db.refresh(outbox)
    return updated_order, outbox


def _queue_command(db: Session, work_order: WorkOrder, expected_version: int, actor: str,
                   command: str, payload: dict[str, Any], reason: str, *, pilot_materials=None) -> MesOutbox:
    if work_order.version != expected_version:
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.", "current_version": work_order.version})
    active = db.scalar(select(MesOutbox.id).where(
        MesOutbox.work_order_id == work_order.id, MesOutbox.status.in_(ACTIVE_OUTBOX_STATES)
    ).limit(1))
    if active:
        raise HTTPException(status_code=409, detail={"code": "COMMAND_PENDING", "message": "Bu iş emri için MES komutu hâlâ bekliyor."})
    now = datetime.now(timezone.utc)
    request_id = str(uuid4())
    common = {"request_id": request_id, "command": command, "issued_at": _utc_string(now)}
    if command == "RELEASE_ROUTE":
        payload = {"contract_version": "3", **common, **payload}
    else:
        payload = {"contract_version": "1", **common, "mes_job_id": work_order.mes_job_id,
                   "work_center_code": work_order.station.code, **payload}
    row = MesOutbox(request_id=request_id, work_order_id=work_order.id, command=command, payload=payload,
                    pilot_materials=pilot_materials, status="PENDING", attempts=0, next_attempt_at=now)
    old_status = work_order.status
    result = db.execute(update(WorkOrder).where(
        WorkOrder.id == work_order.id, WorkOrder.version == expected_version, WorkOrder.status == old_status
    ).values(mes_sync_status="PENDING", version=WorkOrder.version + 1))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri eşzamanlı olarak değiştirildi."})
    db.add(row)
    db.add(WorkOrderEvent(work_order_id=work_order.id, from_status=old_status, to_status=old_status,
                          reason=f"{reason} ({request_id})", actor=actor))
    db.commit()
    db.refresh(row)
    return row


def request_pause(db: Session, work_order: WorkOrder, expected_version: int, actor: str) -> MesOutbox:
    if uses_pilot_route(db, work_order) or any(operation.route_template_step_id is not None for operation in work_order.operations):
        raise HTTPException(status_code=409, detail={"code": "OPERATION_PAUSE_REQUIRED", "message": "Rota kullanılan iş emirleri operasyon bazında duraklatılır."})
    if work_order.status != "IN_PROGRESS":
        raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız IN_PROGRESS iş emri duraklatılabilir."})
    return _queue_command(db, work_order, expected_version, actor, "PAUSE", {}, "MES PAUSE kuyruğa alındı")


def request_close(db: Session, work_order: WorkOrder, expected_version: int, actor: str, reason: str,
                  user_reason: str | None = None) -> MesOutbox:
    if uses_pilot_route(db, work_order) or any(operation.route_template_step_id is not None for operation in work_order.operations):
        raise HTTPException(status_code=409, detail={"code": "OPERATION_CLOSE_REQUIRED", "message": "Rota kullanılan iş emirleri operasyon bazında kapatılır."})
    if reason == "COMPLETED":
        if work_order.status != "COMPLETED":
            raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız COMPLETED iş emri kapatılabilir."})
        if work_order.reconciliation_flag or work_order.last_reconciled_at is None or work_order.reconciled_completed_qty != work_order.completed_qty:
            raise HTTPException(status_code=409, detail={"code": "RECONCILIATION_REQUIRED", "message": "Kapatmadan önce MES ile eşit sayaç mutabakatı gerekir."})
    elif reason == "CANCELLED":
        if work_order.status not in {"RELEASED", "IN_PROGRESS", "PAUSED"}:
            raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "MES'e kapatma yalnız aktif iş emri için kullanılabilir."})
    else:
        raise HTTPException(status_code=422, detail="CLOSE reason COMPLETED veya CANCELLED olmalıdır.")
    return _queue_command(db, work_order, expected_version, actor, "CLOSE",
                          {"final_completed_qty": work_order.completed_qty, "reason": reason},
                          f"MES CLOSE({reason}) kuyruğa alındı" + (f": {user_reason.strip()}" if user_reason else ""))


def retry_outbox(db: Session, outbox: MesOutbox, expected_version: int, actor: str) -> MesOutbox:
    if outbox.status != "FAILED":
        raise HTTPException(status_code=409, detail={"code": "INVALID_RETRY", "message": "Yalnızca FAILED komut yeniden denenebilir."})
    work_order = get_work_order(db, outbox.work_order_id)
    if work_order.version != expected_version:
        raise HTTPException(
            status_code=409,
            detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.", "current_version": work_order.version},
        )
    if work_order.status not in {"PLANNED", "RELEASED", "IN_PROGRESS", "PAUSED", "COMPLETED"}:
        raise HTTPException(status_code=409, detail={"code": "INVALID_WORK_ORDER_STATE", "message": "Bu durumdaki iş emrine MES komutu retry edilemez."})
    if outbox.command == "RELEASE_ROUTE" and latest_pilot_command(db, work_order).id != outbox.id:
        raise HTTPException(status_code=409, detail={"code": "INVALID_RETRY", "message": "Yalnız son pilot komutu yeniden denenebilir."})

    now = datetime.now(timezone.utc)
    if outbox.result == "REJECTED":
        new_request_id = str(uuid4())
        payload = dict(outbox.payload)
        payload["request_id"] = new_request_id
        payload["issued_at"] = _utc_string(now)
        retry = MesOutbox(
            request_id=new_request_id,
            work_order_id=work_order.id,
            command=outbox.command,
            operation_id=outbox.operation_id,
            payload=payload,
            pilot_materials=outbox.pilot_materials,
            status="PENDING",
            attempts=0,
            next_attempt_at=now,
        )
        db.add(retry)
        reason = f"Kesin MES reddi sonrası yeni deneme oluşturuldu ({new_request_id})"
    elif outbox.result is None:
        outbox.status = "PENDING"
        outbox.attempts = 0
        outbox.next_attempt_at = now
        outbox.last_error = None
        outbox.updated_at = now
        retry = outbox
        reason = f"Belirsiz MES sonucu aynı request_id ile yeniden denenecek ({outbox.request_id})"
    else:
        raise HTTPException(status_code=409, detail={"code": "INVALID_RETRY", "message": "Bu MES sonucu yeniden denenemez."})

    work_order.mes_sync_status = "PENDING"
    work_order.version += 1
    db.add(
        WorkOrderEvent(
            work_order_id=work_order.id,
            from_status=work_order.status,
            to_status=work_order.status,
            reason=reason,
            actor=actor,
        )
    )
    db.commit()
    db.refresh(retry)
    return retry


def _dispatch(gateway: MesGateway, command: str, payload: dict[str, Any]) -> CommandResponse:
    if command == "RELEASE_ROUTE":
        response = gateway.release_route(payload)
        if response.result not in {"APPLIED", "REJECTED"}:
            raise ValueError("Pilot rota için MES kesin bir sonuç döndürmelidir.")
        return response
    if command == "RELEASE":
        return gateway.release_work_order(payload)
    if command == "PAUSE":
        return gateway.pause_work_order(payload)
    if command == "CLOSE":
        return gateway.close_work_order(payload)
    raise ValueError(f"Tanınmayan MES komutu: {command}")


def recover_in_flight() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.execute(
            update(MesOutbox)
            .where(MesOutbox.status == "IN_FLIGHT")
            .values(status="PENDING", next_attempt_at=now, last_error="İşçi yeniden başladığı için güvenli tekrar kuyruğa alındı.")
        )
        db.commit()


def process_one_outbox(gateway: MesGateway | None = None) -> bool:
    gateway = gateway or get_mes_gateway()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        candidate_id = db.scalar(
            select(MesOutbox.id)
            .where(
                MesOutbox.status == "PENDING",
                or_(MesOutbox.next_attempt_at.is_(None), MesOutbox.next_attempt_at <= now),
            )
            .order_by(MesOutbox.id)
            .limit(1)
        )
        if candidate_id is None:
            return False
        candidate = db.get(MesOutbox, candidate_id)
        attempt_number = candidate.attempts + 1
        result = db.execute(
            update(MesOutbox)
            .where(MesOutbox.id == candidate_id, MesOutbox.status == "PENDING")
            .values(status="IN_FLIGHT", attempts=MesOutbox.attempts + 1, updated_at=now)
        )
        if result.rowcount != 1:
            db.rollback()
            return False
        command = candidate.command
        payload = dict(candidate.payload)
        db.commit()
        outbox_id = candidate_id

    try:
        response = _dispatch(gateway, command, payload)
    except Exception as exc:
        _record_transport_failure(outbox_id, attempt_number, exc)
        return True

    _record_response(outbox_id, response)
    return True


def _record_response(outbox_id: int, response: CommandResponse) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        outbox = db.get(MesOutbox, outbox_id)
        if outbox is None or outbox.status != "IN_FLIGHT":
            return
        work_order = db.get(WorkOrder, outbox.work_order_id)
        operation = db.get(WorkOrderOperation, outbox.operation_id) if outbox.operation_id else None
        outbox.result = response.result
        outbox.response_payload = response.payload
        outbox.last_error = response.message or response.code
        outbox.updated_at = now
        if response.result == "ACCEPTED":
            outbox.status = "ACCEPTED"
            outbox.next_attempt_at = None
            if work_order:
                if operation:
                    operation.mes_sync_status = "PENDING"
                db.add(
                    WorkOrderEvent(
                        work_order_id=work_order.id,
                        from_status=work_order.status,
                        to_status=work_order.status,
                        reason=f"MES {outbox.command} ACCEPTED; final sonuç bekleniyor ({outbox.request_id})",
                        actor="mes-gateway",
                    )
                )
        elif response.result == "REJECTED":
            outbox.status = "FAILED"
            outbox.next_attempt_at = None
            if work_order:
                if operation:
                    operation.mes_sync_status = "FAILED"
                    statuses = [row.mes_sync_status for row in work_order.operations]
                    work_order.mes_sync_status = next((value for value in ("WARNING", "FAILED", "PENDING") if value in statuses), "SYNCED")
                else:
                    work_order.mes_sync_status = "FAILED"
                work_order.version += 1
                db.add(
                    WorkOrderEvent(
                        work_order_id=work_order.id,
                        from_status=work_order.status,
                        to_status=work_order.status,
                        reason=f"MES {outbox.command} reddedildi: {response.code or response.message or 'REJECTED'}",
                        actor="mes-gateway",
                    )
                )
        elif response.result == "APPLIED":
            outbox.status = "APPLIED"
            outbox.next_attempt_at = None
            if work_order:
                previous_status = work_order.status
                if outbox.command == "RELEASE_ROUTE":
                    for row in work_order.operations:
                        if row.status == "PLANNED" and work_order.status not in {"CANCELLED", "CLOSED"}:
                            row.status = "RELEASED"
                        row.released_at = row.released_at or now
                        if not row.reconciliation_flag:
                            row.mes_sync_status = "SYNCED"
                        row.version += 1
                    if work_order.status == "PLANNED":
                        work_order.status = "RELEASED"
                    work_order.released_at = work_order.released_at or now
                    check_pilot_completion(db, work_order, outbox, now)
                elif operation:
                    if operation.status in {"PLANNED", "PAUSED"} and outbox.command == "RELEASE":
                        operation.status = "RELEASED" if operation.status == "PLANNED" else "IN_PROGRESS"
                        operation.released_at = operation.released_at or now
                    elif operation.status == "IN_PROGRESS" and outbox.command == "PAUSE":
                        operation.status = "PAUSED"
                    elif outbox.command == "CLOSE" and outbox.payload.get("reason") == "COMPLETED":
                        operation.status = "CLOSED"
                        operation.closed_at = now
                    elif outbox.command == "CLOSE" and outbox.payload.get("reason") == "CANCELLED":
                        operation.status = "CANCELLED"
                        operation.closed_at = now
                    operation.mes_sync_status = "SYNCED"
                    operation.version += 1
                    work_order.status = aggregate_order_status(work_order)
                    statuses = [row.mes_sync_status for row in work_order.operations]
                    work_order.mes_sync_status = next((value for value in ("WARNING", "FAILED", "PENDING") if value in statuses), "SYNCED")
                elif work_order.status == "PLANNED" and outbox.command == "RELEASE":
                    work_order.status = "RELEASED"
                elif work_order.status == "PAUSED" and outbox.command == "RELEASE":
                    work_order.status = "IN_PROGRESS"
                elif work_order.status == "IN_PROGRESS" and outbox.command == "PAUSE":
                    work_order.status = "PAUSED"
                elif outbox.command == "CLOSE" and outbox.payload.get("reason") == "COMPLETED":
                    work_order.status = "CLOSED"
                    work_order.closed_at = now
                elif outbox.command == "CLOSE" and outbox.payload.get("reason") == "CANCELLED":
                    work_order.status = "CANCELLED"
                    work_order.closed_at = now
                if operation:
                    if work_order.status in {"CLOSED", "CANCELLED"}:
                        work_order.mes_sync_status = "WARNING" if work_order.mes_sync_status == "WARNING" else work_order.mes_sync_status
                    if outbox.command == "RELEASE":
                        work_order.released_at = work_order.released_at or now
                elif work_order.status in {"CLOSED", "CANCELLED"}:
                    expected_terminal = {"COMPLETED": "CLOSED", "CANCELLED": "CANCELLED"}.get(outbox.payload.get("reason"))
                    if outbox.command == "CLOSE" and work_order.status == expected_terminal:
                        work_order.mes_sync_status = "SYNCED"
                    else:
                        work_order.mes_sync_status = "WARNING"
                else:
                    work_order.mes_sync_status = (
                        "WARNING" if outbox.command == "RELEASE_ROUTE" and work_order.reconciliation_flag else "SYNCED"
                    )
                    if outbox.command == "RELEASE":
                        work_order.released_at = work_order.released_at or now
                work_order.version += 1
                db.add(
                    WorkOrderEvent(
                        work_order_id=work_order.id,
                        from_status=previous_status,
                        to_status=work_order.status,
                        reason=f"MES {outbox.command} APPLIED ({outbox.request_id})",
                        actor="mes-gateway",
                    )
                )
        else:
            outbox.status = "FAILED"
            outbox.last_error = f"Mock/mes gateway tanınmayan sonucu verdi: {response.result}"
        db.commit()


def _record_transport_failure(outbox_id: int, attempt_number: int, error: Exception) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        outbox = db.get(MesOutbox, outbox_id)
        if outbox is None or outbox.status != "IN_FLIGHT":
            return
        work_order = db.get(WorkOrder, outbox.work_order_id)
        operation = db.get(WorkOrderOperation, outbox.operation_id) if outbox.operation_id else None
        outbox.last_error = f"{type(error).__name__}: {error}"[:1000]
        outbox.updated_at = now
        if attempt_number >= settings.outbox_max_attempts:
            outbox.status = "FAILED"
            outbox.next_attempt_at = None
            if work_order:
                if operation:
                    operation.mes_sync_status = "FAILED"
                    operation.version += 1
                    statuses = [row.mes_sync_status for row in work_order.operations]
                    work_order.mes_sync_status = next((value for value in ("WARNING", "FAILED", "PENDING") if value in statuses), "SYNCED")
                else:
                    work_order.mes_sync_status = "FAILED"
                work_order.version += 1
                db.add(
                    WorkOrderEvent(
                        work_order_id=work_order.id,
                        from_status=work_order.status,
                        to_status=work_order.status,
                        reason=f"MES {outbox.command} sonucu belirsiz; deneme sınırı aşıldı: {outbox.last_error}",
                        actor="mes-gateway",
                    )
                )
        else:
            delay = min(settings.outbox_base_delay_seconds * (2 ** (attempt_number - 1)), 300)
            outbox.status = "PENDING"
            outbox.next_attempt_at = now + timedelta(seconds=delay)
        db.commit()


async def run_outbox_worker(stop_event: asyncio.Event, gateway: MesGateway | None = None) -> None:
    while not stop_event.is_set():
        try:
            processed = await asyncio.to_thread(process_one_outbox, gateway)
        except Exception:
            processed = False
        if not processed:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=1.0)
            except TimeoutError:
                pass


