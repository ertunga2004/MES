"""Signed, idempotent MES event ingestion and production counter effects."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from erp_production.config import settings
from erp_production.bom import bom_explosion
from erp_production.db import get_db
from erp_production.models import (Bom, BomLine, Item, MesInbox, MesOutbox, Station, StationSnapshot, StockBalance,
    StockMove, WorkOrder, WorkOrderEvent, WorkOrderOperation)
from erp_production.pilot_route import check_pilot_completion, latest_pilot_command
from erp_production.schemas import MesEvent, MesEventResult
from erp_production.routing import aggregate_order_status

router = APIRouter(prefix="/api/mes/events")


def verify_event_signature(request: Request, raw_body: bytes) -> None:
    raw_path = request.scope.get("raw_path")
    verify_event_signature_values(
        request.method, raw_path.decode("ascii") if raw_path else request.url.path,
        request.headers.get("X-ERP-Timestamp", ""),
        request.headers.get("X-ERP-Signature", ""), raw_body,
    )


def verify_event_signature_values(method: str, path: str, timestamp: str, supplied: str, raw_body: bytes) -> None:
    if not settings.mes_event_secret:
        raise HTTPException(status_code=503, detail={"code": "EVENT_SECRET_NOT_CONFIGURED", "message": "MES event secret yapılandırılmamış."})
    try:
        epoch = int(timestamp)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail={"code": "INVALID_SIGNATURE", "message": "İmza timestamp'i eksik veya hatalı."}) from exc
    if abs(int(time.time()) - epoch) > settings.mes_event_max_skew_seconds:
        raise HTTPException(status_code=401, detail={"code": "STALE_TIMESTAMP", "message": "İmza timestamp'i izin verilen zaman aralığının dışında."})
    digest = hashlib.sha256(raw_body).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{timestamp}\n{digest}".encode("utf-8")
    expected = "v1=" + hmac.new(settings.mes_event_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, supplied):
        raise HTTPException(status_code=403, detail={"code": "INVALID_SIGNATURE", "message": "MES event imzası doğrulanamadı."})


def _work_order_query():
    return select(WorkOrder).options(
        joinedload(WorkOrder.bom).joinedload(Bom.lines).joinedload(BomLine.component)
    )


def process_event(db: Session, event: MesEvent) -> MesEventResult:
    serialized = event.model_dump(mode="json")
    existing = db.scalar(select(MesInbox).where(MesInbox.source_event_id == event.source_event_id))
    if existing:
        if existing.payload == serialized:
            return MesEventResult(
                source_event_id=event.source_event_id,
                result="DUPLICATE",
                original_result=existing.result if existing.result in {"UNKNOWN_JOB", "WARNING"} else None,
                mes_job_id=event.mes_job_id,
            )
        existing.result = "IDEMPOTENCY_CONFLICT"
        existing.error = "Aynı source_event_id farklı içerikle tekrar gönderildi. İlk payload korundu."
        existing.processed_at = datetime.now(timezone.utc)
        if existing.work_order_id:
            order = db.get(WorkOrder, existing.work_order_id)
            if order:
                order.reconciliation_flag = True
                order.mes_sync_status = "WARNING"
                order.version += 1
                db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                                      reason=f"MES IDEMPOTENCY_CONFLICT: {event.source_event_id}", actor="mes-event"))
        db.commit()
        return MesEventResult(source_event_id=event.source_event_id, result="WARNING", mes_job_id=event.mes_job_id,
                              message="IDEMPOTENCY_CONFLICT: aynı olay kimliği farklı içerikle geldi.")

    now = datetime.now(timezone.utc)
    inbox = MesInbox(source_event_id=event.source_event_id, payload=serialized, received_at=now,
                     processed_at=now, result="PROCESSED")
    db.add(inbox)
    try:
        if event.event_type == "STATION_STATE":
            code = event.work_center_code
            station = db.scalar(select(Station).where(
                (Station.code == code) | (Station.mes_station_key == code)
            )) if code else None
            if station is None:
                inbox.result = "WARNING"
                inbox.error = "STATION_STATE istasyona bağlanamadı; MES istasyon kodunu doğrulayın."
                db.commit()
                return MesEventResult(source_event_id=event.source_event_id, result="WARNING",
                                      mes_job_id=event.mes_job_id, message=inbox.error)
            state = event.payload.get("state")
            if state not in {"online", "offline"}:
                raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "STATION_STATE state online/offline olmalıdır."})
            previous = db.get(StationSnapshot, station.id)
            if previous is None or previous.occurred_at is None or event.occurred_at_utc >= previous.occurred_at:
                if previous is None:
                    previous = StationSnapshot(station_id=station.id, state=state,
                        occurred_at=event.occurred_at_utc, source_event_id=event.source_event_id)
                    db.add(previous)
                else:
                    previous.state = state
                    previous.occurred_at = event.occurred_at_utc
                    previous.source_event_id = event.source_event_id
            else:
                inbox.result = "IGNORED_STALE"
                inbox.error = "Daha yeni istasyon durumu zaten kaydedilmiş."
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result=inbox.result,
                                  mes_job_id=event.mes_job_id)

        operation = None
        order = None
        if event.contract_version == "2":
            operation = db.scalars(select(WorkOrderOperation).where(
                WorkOrderOperation.mes_job_id == event.mes_job_id
            )).one_or_none()
            if operation:
                order = db.scalars(_work_order_query().where(WorkOrder.id == operation.work_order_id)).unique().one()
        else:
            order = db.scalars(_work_order_query().where(WorkOrder.mes_job_id == event.mes_job_id)).unique().first()
            if order:
                operation = db.scalars(select(WorkOrderOperation).where(
                    WorkOrderOperation.work_order_id == order.id,
                    WorkOrderOperation.mes_job_id == event.mes_job_id,
                )).one_or_none()
        if order is None or operation is None:
            inbox.result = "UNKNOWN_JOB"
            inbox.error = "mes_job_id için eşleşen operasyon bulunamadı."
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result="UNKNOWN_JOB", mes_job_id=event.mes_job_id)
        pilot_release = latest_pilot_command(db, order)
        pilot_operation = next((row for row in pilot_release.payload["operations"]
                                if row["mes_job_id"] == event.mes_job_id), None) if pilot_release else None
        metadata_mismatch = event.contract_version == "2" and (
            event.work_order_no != order.wo_no or event.operation_seq != operation.seq
            or event.work_center_code not in {operation.station.code, operation.station.mes_station_key}
        )
        if pilot_release:
            metadata_mismatch = (
                event.contract_version != "2" or pilot_operation is None
                or event.work_order_no != order.wo_no
                or event.operation_seq != pilot_operation["operation_seq"]
                or event.work_center_code != pilot_operation["work_center_code"]
                or event.unit != pilot_operation["unit"]
            )
        if metadata_mismatch:
            inbox.result = "WARNING"
            inbox.error = "v2 üretim emri, operasyon veya istasyon bilgisi mes_job_id eşleşmesiyle tutarsız."
            inbox.work_order_id = order.id
            inbox.operation_id = operation.id
            order.reconciliation_flag = operation.reconciliation_flag = True
            order.mes_sync_status = operation.mes_sync_status = "WARNING"
            order.version += 1
            db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                reason=inbox.error, actor="mes-event"))
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result="WARNING",
                mes_job_id=event.mes_job_id, message=inbox.error)
        inbox.work_order_id = order.id
        inbox.operation_id = operation.id
        before_order_status = order.status
        before_op_status = operation.status
        messages: list[str] = []

        if event.event_type == "ERROR":
            inbox.result = "WARNING"
            inbox.error = f"{event.payload['code']}: {event.payload['message']}"
            operation.reconciliation_flag = True
            operation.mes_sync_status = "WARNING"
            order.reconciliation_flag = True
            order.mes_sync_status = "WARNING"
            order.version += 1
            db.add(WorkOrderEvent(work_order_id=order.id, from_status=before_order_status,
                to_status=before_order_status, reason=f"MES operasyon {operation.seq} ERROR {inbox.error}"[:500], actor="mes-event"))
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result="WARNING",
                mes_job_id=event.mes_job_id, message="MES error olayı inceleme uyarısı olarak kaydedildi.")

        total = event.payload["completed_qty_total"]
        if total < operation.completed_qty:
            inbox.result = "IGNORED_STALE"
            inbox.error = f"Stale total {total}; ERP operation total {operation.completed_qty}."
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result="IGNORED_STALE",
                                  mes_job_id=event.mes_job_id, completed_qty_total=operation.completed_qty)
        release_pending = db.scalar(select(MesOutbox.id).where(
            MesOutbox.operation_id == operation.id, MesOutbox.command == "RELEASE",
            MesOutbox.status.in_(("PENDING", "IN_FLIGHT", "ACCEPTED", "APPLIED")),
        ).limit(1))
        if pilot_release:
            release_pending = pilot_release.status in {"PENDING", "IN_FLIGHT", "APPLIED"} or (
                pilot_release.status == "FAILED" and pilot_release.result is None
            )
        if operation.status == "PLANNED" and not release_pending and total > 0:
            inbox.result = "WARNING"
            inbox.error = "Serbest bırakılmamış operasyona ilerleme geldi; sayaç ve stok uygulanmadı."
            order.reconciliation_flag = True
            operation.reconciliation_flag = True
            order.mes_sync_status = operation.mes_sync_status = "WARNING"
            order.version += 1
            db.add(WorkOrderEvent(work_order_id=order.id, from_status=before_order_status,
                to_status=before_order_status, reason=inbox.error, actor="mes-event"))
            db.commit()
            return MesEventResult(source_event_id=event.source_event_id, result="WARNING",
                                  mes_job_id=event.mes_job_id, message=inbox.error)

        previous_total = operation.completed_qty
        delta = total - previous_total
        if delta and operation.step_type == "TRANSFORM":
            if pilot_release:
                issues = {
                    int(item): (-Decimal(qty) * delta, source)
                    for item, (qty, source) in pilot_release.pilot_materials[str(operation.seq)].items()
                }
                for item_id, (signed, source) in issues.items():
                    balance = db.get(StockBalance, item_id)
                    balance.on_hand += signed
                    is_input = source == "INPUT"
                    if balance.on_hand < 0:
                        operation.stock_mismatch = order.stock_mismatch = True
                        operation.reconciliation_flag = order.reconciliation_flag = True
                        item = db.get(Item, item_id)
                        messages.append(f"{'WIP' if is_input else 'Stok'} eksiye düştü: {item.code}")
                    db.add(StockMove(item_id=item_id, qty=signed, move_type="ISSUE", ref_type="OPERATION",
                        ref_id=str(operation.id),
                        reason=f"MES operasyon {operation.seq} {'girdisi' if is_input else 'tüketimi'}; toplam {total}",
                        idempotency_key=f"wo:{order.id}:op:{operation.seq}:qty:{total}:{item_id}:{'INPUT' if is_input else 'ISSUE'}"))
                output = db.get(Item, operation.output_item_id)
                output_balance = db.get(StockBalance, output.id)
                output_balance.on_hand += Decimal(delta)
                db.add(StockMove(item_id=output.id, qty=Decimal(delta), move_type="RECEIPT", ref_type="OPERATION",
                    ref_id=str(operation.id), reason=f"MES operasyon {operation.seq} çıktısı; toplam {total}",
                    idempotency_key=f"wo:{order.id}:op:{operation.seq}:qty:{total}:{output.id}:RECEIPT"))
            else:
                first_seq = db.scalar(select(WorkOrderOperation.seq).where(
                    WorkOrderOperation.work_order_id == order.id
                ).order_by(WorkOrderOperation.seq).limit(1))
                lines = db.scalars(select(BomLine).options(joinedload(BomLine.component)).where(
                    BomLine.bom_id == order.bom_id,
                ).order_by(BomLine.position, BomLine.id)).all()
                exploded = bom_explosion(lines)
                consumption_by_item: dict[int, Decimal] = {}
                for row in exploded:
                    if row.produced:
                        continue
                    if row.consumption_seq != operation.seq and not (
                        row.consumption_seq is None and operation.seq == first_seq
                    ):
                        continue
                    item_id = row.line.component_item_id
                    consumption_by_item[item_id] = (
                        consumption_by_item.get(item_id, Decimal("0")) + row.effective_qty_per_unit
                    )
                consumed_ids: set[int] = set()
                for item_id, qty_per_product in consumption_by_item.items():
                    item = db.get(Item, item_id)
                    signed = -(qty_per_product * Decimal(delta) * Decimal(order.target_qty)
                               / Decimal(operation.target_qty))
                    balance = db.get(StockBalance, item.id)
                    balance.on_hand += signed
                    consumed_ids.add(item.id)
                    if balance.on_hand < 0:
                        operation.stock_mismatch = order.stock_mismatch = True
                        operation.reconciliation_flag = order.reconciliation_flag = True
                        messages.append(f"Stok eksiye düştü: {item.code}")
                    db.add(StockMove(item_id=item.id, qty=signed, move_type="ISSUE", ref_type="OPERATION",
                        ref_id=str(operation.id), reason=f"MES operasyon {operation.seq} tüketimi; toplam {total}",
                        idempotency_key=f"wo:{order.id}:op:{operation.seq}:qty:{total}:{item.id}:ISSUE"))
                if operation.input_item_id and operation.input_item_id not in consumed_ids:
                    item_id = operation.input_item_id
                    signed = -(Decimal(delta) * Decimal(operation.input_qty) / Decimal(operation.output_qty))
                    balance = db.get(StockBalance, item_id)
                    balance.on_hand += signed
                    if balance.on_hand < 0:
                        operation.stock_mismatch = order.stock_mismatch = True
                        operation.reconciliation_flag = order.reconciliation_flag = True
                        item = db.get(Item, item_id)
                        messages.append(f"WIP eksiye düştü: {item.code}")
                    db.add(StockMove(item_id=item_id, qty=signed, move_type="ISSUE", ref_type="OPERATION",
                        ref_id=str(operation.id), reason=f"MES operasyon {operation.seq} girdisi; toplam {total}",
                        idempotency_key=f"wo:{order.id}:op:{operation.seq}:qty:{total}:{item_id}:INPUT"))
                output = db.get(Item, operation.output_item_id)
                output_balance = db.get(StockBalance, output.id)
                output_balance.on_hand += Decimal(delta)
                db.add(StockMove(item_id=output.id, qty=Decimal(delta), move_type="RECEIPT", ref_type="OPERATION",
                    ref_id=str(operation.id), reason=f"MES operasyon {operation.seq} çıktısı; toplam {total}",
                    idempotency_key=f"wo:{order.id}:op:{operation.seq}:qty:{total}:{output.id}:RECEIPT"))

        operation.completed_qty = total
        if total > operation.target_qty:
            operation.target_exceeded = order.target_exceeded = True
            operation.reconciliation_flag = order.reconciliation_flag = True
            messages.append(f"Operasyon {operation.seq} hedefi aşıldı: {total}/{operation.target_qty}")
        if event.event_type == "TARGET_REACHED" and total < operation.target_qty:
            operation.reconciliation_flag = order.reconciliation_flag = True
            messages.append(f"Operasyon {operation.seq} TARGET_REACHED hedefin altında: {total}/{operation.target_qty}")
        if event.event_type == "PROGRESS" and total > 0 and operation.status in {"PLANNED", "RELEASED"}:
            operation.status = "IN_PROGRESS"
            operation.released_at = operation.released_at or now
        if event.event_type == "TARGET_REACHED" and total >= operation.target_qty and (
            not pilot_release or operation.status not in {"CLOSED", "CANCELLED"}
        ):
            operation.status = "COMPLETED"
        if before_op_status in {"COMPLETED", "CLOSED", "CANCELLED"} and delta:
            operation.reconciliation_flag = order.reconciliation_flag = True
            messages.append("Terminal operasyondan sonra geç üretim bildirimi geldi.")
        elif before_op_status == "PAUSED" and delta:
            messages.append("PAUSED operasyondayken üretim bildirimi geldi.")

        final_operation = db.scalars(select(WorkOrderOperation).where(
            WorkOrderOperation.work_order_id == order.id
        ).order_by(WorkOrderOperation.seq.desc()).limit(1)).one()
        order.completed_qty = max(0, final_operation.completed_qty - final_operation.scrap_qty)
        if pilot_release:
            _, warning = check_pilot_completion(db, order, pilot_release, now)
            if warning:
                messages.append(warning)
        else:
            order.status = aggregate_order_status(order)
        operation.version += 1
        order.version += 1
        if messages:
            inbox.result = "WARNING"
            inbox.error = "; ".join(messages)[:1000]
            order.mes_sync_status = operation.mes_sync_status = "WARNING"
        else:
            inbox.result = "PROCESSED"
            operation.mes_sync_status = "SYNCED"
        db.add(WorkOrderEvent(work_order_id=order.id, from_status=before_order_status, to_status=order.status,
            reason=(f"MES op {operation.seq} {event.event_type}: {previous_total} → {total}; delta {delta}. " + "; ".join(messages))[:500],
            actor="mes-event"))
        result = inbox.result
        db.commit()
        return MesEventResult(source_event_id=event.source_event_id, result=result, mes_job_id=event.mes_job_id,
                              completed_qty_total=operation.completed_qty, message="; ".join(messages) or None)
    except Exception:
        db.rollback()
        raise


def parse_event_payload(raw_body: bytes, *, batch: bool) -> list[MesEvent]:
    try:
        data: Any = json.loads(raw_body)
        if batch:
            if not isinstance(data, list):
                raise ValueError("Batch gövdesi JSON array olmalıdır.")
            return [MesEvent.model_validate(item) for item in data]
        return [MesEvent.model_validate(data)]
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": str(exc)}) from exc


@router.post("")
async def receive_event(request: Request, db: Session = Depends(get_db)) -> MesEventResult:
    raw_body = await request.body()
    verify_event_signature(request, raw_body)
    event = parse_event_payload(raw_body, batch=False)[0]
    if event.contract_version not in {"1", "2"}:
        raise HTTPException(status_code=422, detail={"code": "UNSUPPORTED_CONTRACT_VERSION", "message": "Yalnız contract_version=1 veya 2 desteklenir."})
    if event.contract_version == "2" and event.event_type == "STATION_STATE" and not event.work_center_code:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "v2 STATION_STATE olayında istasyon kodu gereklidir."})
    return process_event(db, event)


@router.post("/batch")
async def receive_event_batch(request: Request, db: Session = Depends(get_db)) -> dict[str, list[MesEventResult]]:
    raw_body = await request.body()
    verify_event_signature(request, raw_body)
    events = parse_event_payload(raw_body, batch=True)
    if any(event.contract_version not in {"1", "2"} for event in events):
        raise HTTPException(status_code=422, detail={"code": "UNSUPPORTED_CONTRACT_VERSION", "message": "Yalnız contract_version=1 veya 2 desteklenir."})
    if any(event.contract_version == "2" and event.event_type == "STATION_STATE" and not event.work_center_code for event in events):
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "v2 STATION_STATE olayında istasyon kodu gereklidir."})
    results: list[MesEventResult] = []
    for event in events:
        results.append(process_event(db, event))
    return {"results": results}
