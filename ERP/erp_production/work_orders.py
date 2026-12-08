"""Work-order planning rules, material checks, and transition auditing."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from erp_production.config import settings
from erp_production.bom import bom_explosion, bom_route_warnings, build_bom_nodes
from erp_production.models import (
    Bom,
    BomLine,
    Item,
    MesOutbox,
    RouteTemplate,
    RouteTemplateStep,
    StockBalance,
    Station,
    StationOperation,
    WorkOrder,
    WorkOrderEvent,
    WorkOrderOperation,
)
from erp_production.packages import validate_package_bom, validate_package_item_metadata
from erp_production.schemas import (
    MaterialCheckRead,
    WorkOrderCancelRequest,
    WorkOrderCreate,
    WorkOrderPlanRequest,
    WorkOrderUpdate,
)
from erp_production.routing import route_flow_per_unit, snapshot_operations

TERMINAL_STATES = {"CLOSED", "CANCELLED"}
ALLOWED_TRANSITIONS = {
    "DRAFT": {"PLANNED", "CANCELLED"},
    "PLANNED": {"RELEASED", "CANCELLED"},
    "RELEASED": {"CANCELLED"},
    "IN_PROGRESS": {"PAUSED", "CANCELLED"},
    "PAUSED": {"IN_PROGRESS", "CANCELLED"},
    "COMPLETED": {"CLOSED"},
    "CLOSED": set(),
    "CANCELLED": set(),
}


def work_order_query():
    return select(WorkOrder).options(
        joinedload(WorkOrder.product),
        joinedload(WorkOrder.bom),
        joinedload(WorkOrder.station),
        joinedload(WorkOrder.operations).joinedload(WorkOrderOperation.station),
        joinedload(WorkOrder.operations).joinedload(WorkOrderOperation.input_item),
        joinedload(WorkOrder.operations).joinedload(WorkOrderOperation.output_item),
    )


def get_work_order(db: Session, work_order_id: int) -> WorkOrder:
    work_order = db.scalars(work_order_query().where(WorkOrder.id == work_order_id)).unique().one_or_none()
    if work_order is None:
        raise HTTPException(status_code=404, detail="İş emri bulunamadı.")
    return work_order


def _validate_references(db: Session, data: WorkOrderCreate) -> None:
    product = db.get(Item, data.product_item_id)
    bom = db.get(Bom, data.bom_id)
    operation = db.get(StationOperation, data.operation_id) if data.operation_id else None
    station = db.get(Station, operation.station_id) if operation else None
    route = db.get(RouteTemplate, data.route_template_id) if data.route_template_id else None
    if product is None or product.item_type != "finished":
        raise HTTPException(status_code=422, detail="İş emri ürünü mamul türünde olmalıdır.")
    if bom is None or bom.product_item_id != product.id:
        raise HTTPException(status_code=422, detail="Seçilen BOM, iş emri ürünüyle eşleşmiyor.")
    if data.route_template_id and (route is None or route.product_item_id != product.id):
        raise HTTPException(status_code=422, detail="Seçilen rota şablonu ürünle eşleşmiyor.")
    if data.route_template_id and route and not route.active:
        raise HTTPException(status_code=422, detail="Yalnız aktif rota şablonu yeni iş emrinde kullanılabilir.")
    if route:
        route_steps = db.scalars(select(RouteTemplateStep).where(
            RouteTemplateStep.route_template_id == route.id
        ).options(joinedload(RouteTemplateStep.operation))).all()
        if any(not step.operation.active or not step.operation.station.active for step in route_steps):
            raise HTTPException(status_code=422, detail="Seçili rota pasif operasyon veya istasyon içeriyor.")
        route_seqs = {step.seq for step in route_steps}
        if route_seqs and db.scalar(select(BomLine.id).where(
            BomLine.bom_id == bom.id, BomLine.operation_seq.is_not(None),
            BomLine.operation_seq.not_in(route_seqs),
        ).limit(1)):
            raise HTTPException(status_code=422, detail="BOM içinde seçili rotada bulunmayan operasyon sırası var.")
    if product is not None and product.package_size is not None:
        if not product.active or not bom.active or route is None or not route.active:
            raise HTTPException(status_code=422, detail="Paket SKU iş emri için aktif ürün, BOM ve tam rota gereklidir.")
        validate_package_item_metadata(
            db, item_id=product.id, item_type=product.item_type, uom=product.uom,
            package_size=product.package_size, package_box_item_id=product.package_box_item_id,
            minimum_stock=product.minimum_stock,
        )
        route_steps = db.scalars(select(RouteTemplateStep).where(
            RouteTemplateStep.route_template_id == route.id
        ).options(joinedload(RouteTemplateStep.operation).joinedload(StationOperation.station))).all()
        validate_package_bom(db, product, bom, route_steps)
    if not data.route_template_id and (operation is None or not operation.active or station is None or not station.active):
        raise HTTPException(status_code=422, detail="Aktif operasyon ve bağlı istasyon bulunamadı.")


def create_work_order(db: Session, data: WorkOrderCreate, actor: str) -> WorkOrder:
    _validate_references(db, data)
    template = db.get(RouteTemplate, data.route_template_id) if data.route_template_id else None
    if template:
        first_step = db.scalars(select(RouteTemplateStep).where(
            RouteTemplateStep.route_template_id == template.id
        ).order_by(RouteTemplateStep.seq).limit(1)).one()
        first_station_id = first_step.operation.station_id
    else:
        # Reference validation above guarantees this catalog operation exists.
        first_station_id = db.get(StationOperation, data.operation_id).station_id
    uid = uuid4().hex.upper()
    mes_job_id = f"TEST-{uid}" if settings.environment == "test" else f"ERP-WO-{uid}"
    work_order = WorkOrder(
        wo_no=f"WO-{datetime.now(timezone.utc).year}-{uid[:8]}",
        mes_job_id=mes_job_id,
        product_item_id=data.product_item_id,
        bom_id=data.bom_id,
        station_id=first_station_id,
        target_qty=data.target_qty,
        planned_start=data.planned_start,
        planned_end=data.planned_end,
        priority=data.priority,
        completed_qty=0,
        status="DRAFT",
        mes_sync_status="PENDING",
        version=1,
    )
    db.add(work_order)
    try:
        db.flush()
        snapshot_operations(db, work_order, template, data.operation_id)
        db.flush()
        db.add(
            WorkOrderEvent(
                work_order_id=work_order.id,
                from_status=None,
                to_status="DRAFT",
                reason="İş emri oluşturuldu",
                actor=actor,
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="İş emri veya MES kimliği çakıştı; yeniden deneyin.") from exc
    return get_work_order(db, work_order.id)


def material_check(db: Session, work_order: WorkOrder) -> list[MaterialCheckRead]:
    operations = sorted(work_order.operations, key=lambda operation: operation.seq)
    lines = db.scalars(
        select(BomLine).options(joinedload(BomLine.component))
        .where(BomLine.bom_id == work_order.bom_id)
        .order_by(BomLine.position, BomLine.id)
    ).all()
    exploded = bom_explosion(lines)
    first_operation = operations[0] if operations else None
    selected = [row for row in exploded if not row.produced and (
        first_operation is None
        or row.consumption_seq == first_operation.seq
        or row.consumption_seq is None
    )]
    grouped: dict[int, list] = {}
    for row in selected:
        grouped.setdefault(row.line.component_item_id, []).append(row)

    result: list[MaterialCheckRead] = []
    for item_id, rows in grouped.items():
        component = rows[0].line.component
        balance = db.get(StockBalance, item_id)
        available = balance.on_hand if balance else Decimal("0")
        required_per_product = sum((row.effective_qty_per_unit for row in rows), start=Decimal("0"))
        parent_ids = {row.parent_item.id for row in rows if row.parent_item is not None}
        required = required_per_product * work_order.target_qty
        result.append(MaterialCheckRead(
            item_id=item_id, item_code=component.code, item_name=component.name, uom=component.uom,
            required_qty=required, available_qty=available,
            shortage_qty=max(required - available, Decimal("0")),
            depth=min(row.depth for row in rows),
            operation_seq=rows[0].consumption_seq,
            parent_item_id=next(iter(parent_ids)) if len(parent_ids) == 1 else None,
            produced=False,
        ))

    if first_operation and first_operation.input_item_id and first_operation.step_type == "TRANSFORM":
        if first_operation.input_item_id not in grouped:
            input_item = db.get(Item, first_operation.input_item_id)
            balance = db.get(StockBalance, first_operation.input_item_id)
            available = balance.on_hand if balance else Decimal("0")
            required = (Decimal(first_operation.target_qty) * Decimal(first_operation.input_qty)
                        / Decimal(first_operation.output_qty))
            result.append(MaterialCheckRead(
                item_id=input_item.id, item_code=input_item.code, item_name=input_item.name,
                uom=input_item.uom, required_qty=required, available_qty=available,
                shortage_qty=max(required - available, Decimal("0")), depth=1,
                operation_seq=first_operation.seq, parent_item_id=None, produced=False,
            ))
    return result


def work_order_material_tree(db: Session, work_order: WorkOrder) -> list[dict[str, object]]:
    lines = db.scalars(
        select(BomLine).options(joinedload(BomLine.component))
        .where(BomLine.bom_id == work_order.bom_id)
        .order_by(BomLine.position, BomLine.id)
    ).all()
    exploded = bom_explosion(lines)
    operations = sorted(work_order.operations, key=lambda operation: operation.seq)
    flow = route_flow_per_unit(operations) if operations else {}
    warnings = bom_route_warnings(exploded, operations, flow)
    balances = {row.item_id: row.on_hand for row in db.scalars(select(StockBalance)).all()}
    component_ids = {row.line.component_item_id for row in exploded}
    below_bom_ids = {
        child.product_item_id: child.id for child in db.scalars(select(Bom).where(
            Bom.active.is_(True), Bom.product_item_id.in_(component_ids or [-1]),
        )).all()
    }
    return build_bom_nodes(
        exploded, balances, warnings, target_qty=work_order.target_qty, below_bom_ids=below_bom_ids,
    )


def _validate_for_planning(db: Session, work_order: WorkOrder) -> list[MaterialCheckRead]:
    product = db.get(Item, work_order.product_item_id)
    bom = db.get(Bom, work_order.bom_id)
    station = db.get(Station, work_order.station_id) if work_order.station_id else None
    if product is None or not product.active or product.item_type != "finished":
        raise HTTPException(status_code=422, detail={"code": "PRODUCT_INVALID", "message": "Ürün aktif ve mamul türünde olmalıdır."})
    if bom is None or not bom.active or bom.product_item_id != product.id:
        raise HTTPException(status_code=422, detail={"code": "BOM_INVALID", "message": "Ürünün aktif BOM sürümü seçilmelidir."})
    if not work_order.operations and (station is None or not station.active or not station.mes_station_key):
        raise HTTPException(status_code=422, detail={"code": "STATION_INVALID", "message": "Aktif ve MES eşlemesi olan istasyon seçilmelidir."})
    if work_order.target_qty <= 0:
        raise HTTPException(status_code=422, detail={"code": "TARGET_INVALID", "message": "Hedef miktar pozitif olmalıdır."})
    if (work_order.planned_start is None) != (work_order.planned_end is None):
        raise HTTPException(status_code=422, detail={"code": "SCHEDULE_INVALID", "message": "Plan başlangıç ve bitiş zamanı birlikte girilmelidir."})
    if work_order.planned_start and work_order.planned_end and work_order.planned_end < work_order.planned_start:
        raise HTTPException(status_code=422, detail={"code": "SCHEDULE_INVALID", "message": "Plan bitişi başlangıçtan önce olamaz."})

    materials = material_check(db, work_order)
    if not materials:
        raise HTTPException(status_code=422, detail={"code": "BOM_EMPTY", "message": "Aktif BOM'da en az bir bileşen bulunmalıdır."})
    invalid_component = next(
        (line for line in materials if (component := db.get(Item, line.item_id)) is None or not component.active),
        None,
    )
    if invalid_component:
        raise HTTPException(status_code=422, detail={"code": "BOM_COMPONENT_INACTIVE", "message": f"{invalid_component.item_code} pasif olduğu için planlanamaz."})
    shortages = [line for line in materials if line.shortage_qty > 0]
    if shortages:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INSUFFICIENT_MATERIAL",
                "message": "Malzeme yetersizliği nedeniyle iş emri planlanamadı.",
                "materials": [
                    {
                        "item_code": line.item_code,
                        "item_name": line.item_name,
                        "uom": line.uom,
                        "required_qty": str(line.required_qty),
                        "available_qty": str(line.available_qty),
                        "shortage_qty": str(line.shortage_qty),
                    }
                    for line in shortages
                ],
            },
        )
    return materials


def _assert_version_and_transition(
    db: Session,
    work_order: WorkOrder,
    expected_version: int,
    destination: str,
) -> None:
    if work_order.version != expected_version:
        raise HTTPException(
            status_code=409,
            detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.", "current_version": work_order.version},
        )
    if destination not in ALLOWED_TRANSITIONS.get(work_order.status, set()):
        raise HTTPException(
            status_code=409,
            detail={"code": "INVALID_TRANSITION", "message": f"{work_order.status} durumundan {destination} durumuna geçişe izin verilmiyor."},
        )


def update_draft_work_order(db: Session, work_order: WorkOrder, data: WorkOrderUpdate, actor: str) -> WorkOrder:
    if work_order.status != "DRAFT":
        raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız DRAFT iş emri düzenlenebilir."})
    _validate_references(db, data)
    template = db.get(RouteTemplate, data.route_template_id) if data.route_template_id else None
    station_id = db.get(StationOperation, data.operation_id).station_id if data.operation_id else None
    if template:
        first_step = db.scalars(select(RouteTemplateStep).where(
            RouteTemplateStep.route_template_id == template.id
        ).order_by(RouteTemplateStep.seq).limit(1)).one()
        station_id = first_step.operation.station_id
    if work_order.version != data.expected_version:
        raise HTTPException(
            status_code=409,
            detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi.", "current_version": work_order.version},
        )
    result = db.execute(
        update(WorkOrder)
        .where(WorkOrder.id == work_order.id, WorkOrder.version == data.expected_version, WorkOrder.status == "DRAFT")
        .values(
            product_item_id=data.product_item_id,
            bom_id=data.bom_id,
            station_id=station_id,
            target_qty=data.target_qty,
            planned_start=data.planned_start,
            planned_end=data.planned_end,
            priority=data.priority,
            version=WorkOrder.version + 1,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri eşzamanlı olarak değiştirildi."})
    db.query(WorkOrderOperation).filter(WorkOrderOperation.work_order_id == work_order.id).delete(synchronize_session=False)
    db.flush()
    work_order.station_id = station_id
    work_order.product_item_id = data.product_item_id
    work_order.target_qty = data.target_qty
    snapshot_operations(db, work_order, template, data.operation_id)
    db.add(
        WorkOrderEvent(
            work_order_id=work_order.id,
            from_status="DRAFT",
            to_status="DRAFT",
            reason="Taslak iş emri bilgileri güncellendi",
            actor=actor,
        )
    )
    for operation in work_order.operations:
        if operation.status == "DRAFT":
            operation.status = "PLANNED"
            operation.version += 1
    db.commit()
    return get_work_order(db, work_order.id)


def plan_work_order(db: Session, work_order: WorkOrder, data: WorkOrderPlanRequest, actor: str) -> WorkOrder:
    _assert_version_and_transition(db, work_order, data.expected_version, "PLANNED")
    _validate_for_planning(db, work_order)
    result = db.execute(
        update(WorkOrder)
        .where(WorkOrder.id == work_order.id, WorkOrder.version == data.expected_version, WorkOrder.status == "DRAFT")
        .values(status="PLANNED", version=WorkOrder.version + 1)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri eşzamanlı olarak değiştirildi."})
    db.add(
        WorkOrderEvent(
            work_order_id=work_order.id,
            from_status="DRAFT",
            to_status="PLANNED",
            reason=data.reason,
            actor=actor,
        )
    )
    db.commit()
    return get_work_order(db, work_order.id)


def cancel_work_order(db: Session, work_order: WorkOrder, data: WorkOrderCancelRequest, actor: str) -> WorkOrder:
    _assert_version_and_transition(db, work_order, data.expected_version, "CANCELLED")
    pending_command = db.scalar(
        select(MesOutbox.id)
        .where(
            MesOutbox.work_order_id == work_order.id,
            MesOutbox.status.in_(("PENDING", "IN_FLIGHT", "ACCEPTED")),
        )
        .limit(1)
    )
    if pending_command:
        raise HTTPException(
            status_code=409,
            detail={"code": "COMMAND_PENDING", "message": "MES komutu sonuçlanmadan normal iptal yapılamaz."},
        )
    result = db.execute(
        update(WorkOrder)
        .where(
            WorkOrder.id == work_order.id,
            WorkOrder.version == data.expected_version,
            WorkOrder.status == work_order.status,
        )
        .values(status="CANCELLED", version=WorkOrder.version + 1, closed_at=datetime.now(timezone.utc))
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri eşzamanlı olarak değiştirildi."})
    db.add(
        WorkOrderEvent(
            work_order_id=work_order.id,
            from_status=work_order.status,
            to_status="CANCELLED",
            reason=data.reason,
            actor=actor,
        )
    )
    for operation in work_order.operations:
        if operation.status not in {"CLOSED", "CANCELLED"}:
            operation.status = "CANCELLED"
            operation.closed_at = datetime.now(timezone.utc)
            operation.version += 1
    db.commit()
    return get_work_order(db, work_order.id)


def force_cancel_work_order(db: Session, work_order: WorkOrder, data: WorkOrderCancelRequest, actor: str) -> WorkOrder:
    if work_order.version != data.expected_version:
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "İş emri başka bir kullanıcı tarafından değiştirildi."})
    pending = db.scalars(select(MesOutbox).where(
        MesOutbox.work_order_id == work_order.id,
        MesOutbox.status.in_(("PENDING", "IN_FLIGHT", "ACCEPTED")),
    )).all()
    if not pending:
        raise HTTPException(status_code=409, detail={"code": "NO_PENDING_COMMAND", "message": "Zorla iptal için bekleyen MES komutu yok."})
    previous_status = work_order.status
    for command in pending:
        command.status = "CANCELLED"
        command.updated_at = datetime.now(timezone.utc)
        command.last_error = "Kullanıcı pending komutu zorla iptal etti; MES tarafında uygulanmış olabilir."
    for operation in work_order.operations:
        if operation.status not in {"CLOSED", "CANCELLED"}:
            operation.status = "CANCELLED"
            operation.mes_sync_status = "WARNING"
            operation.closed_at = datetime.now(timezone.utc)
            operation.version += 1
    work_order.status = "CANCELLED"
    work_order.mes_sync_status = "WARNING"
    work_order.closed_at = datetime.now(timezone.utc)
    work_order.version += 1
    db.add(WorkOrderEvent(work_order_id=work_order.id, from_status=previous_status, to_status="CANCELLED",
                          reason=f"Zorla iptal edildi; MES komutu uygulanmış olabilir. {data.reason}", actor=actor))
    db.commit()
    return get_work_order(db, work_order.id)


def list_work_order_events(db: Session, work_order_id: int) -> list[WorkOrderEvent]:
    return list(
        db.scalars(
            select(WorkOrderEvent)
            .where(WorkOrderEvent.work_order_id == work_order_id)
            .order_by(WorkOrderEvent.created_at, WorkOrderEvent.id)
        ).all()
    )

