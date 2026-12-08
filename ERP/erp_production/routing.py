"""Station catalogue, product routes, and work-order operation snapshots."""

from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from erp_production.bom import bom_explosion
from erp_production.models import (
    Bom, Item, MesOutbox, OperationScrap, RouteTemplate, RouteTemplateStep,
    Station, StationOperation, StockBalance, StockMove, WorkOrder, WorkOrderEvent, WorkOrderOperation,
)
from erp_production.packages import (
    validate_package_bom,
    validate_package_route,
    validate_station_package_metadata,
)
from erp_production.schemas import (
    RouteTemplateCreate, StationCreate, StationOperationCreate, StationOperationUpdate, StationUpdate,
)


@dataclass(frozen=True)
class RouteFlowPerUnit:
    seq: int
    input_item_id: int | None
    output_item_id: int
    input_qty_per_product: Decimal | None
    output_qty_per_product: Decimal


def route_flow_per_unit(steps: list) -> dict[int, RouteFlowPerUnit]:
    """Calculate each route step's input/output amounts for one final product."""
    ordered = sorted(steps, key=lambda step: step.seq)
    if not ordered:
        return {}
    if len({step.seq for step in ordered}) != len(ordered):
        raise ValueError("Rota operasyon sıraları benzersiz olmalıdır.")

    output_per_product: dict[int, Decimal] = {ordered[-1].seq: Decimal("1")}
    input_per_product: dict[int, Decimal | None] = {}
    for index in range(len(ordered) - 1, -1, -1):
        step = ordered[index]
        step_input_qty = Decimal(step.input_qty)
        step_output_qty = Decimal(step.output_qty)
        if step_input_qty <= 0 or step_output_qty <= 0:
            raise ValueError("Rota girdi ve çıktı miktarları pozitif olmalıdır.")
        output_qty = output_per_product[step.seq]
        input_qty = output_qty * step_input_qty / step_output_qty
        input_per_product[step.seq] = input_qty if step.input_item_id is not None else None
        if step.input_item_id is None:
            if index != 0:
                raise ValueError("Yalnız ilk rota operasyonu girdisiz olabilir.")
            continue
        if index > 0:
            output_per_product[ordered[index - 1].seq] = input_qty

    return {
        step.seq: RouteFlowPerUnit(
            seq=step.seq,
            input_item_id=step.input_item_id,
            output_item_id=step.output_item_id,
            input_qty_per_product=input_per_product[step.seq],
            output_qty_per_product=output_per_product[step.seq],
        )
        for step in ordered
    }


def station_query():
    return select(Station).options(selectinload(Station.operations)).order_by(Station.code)


def station_operation_query():
    return select(StationOperation).options(joinedload(StationOperation.station)).order_by(
        StationOperation.name
    )


def create_station(db: Session, data: StationCreate) -> Station:
    row = Station(**data.model_dump(), active=True)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="İstasyon kodu veya MES anahtarı zaten kayıtlı.") from exc
    db.refresh(row)
    return row


def create_station_operation(db: Session, station: Station, data: StationOperationCreate) -> StationOperation:
    validate_station_package_metadata(station, data.package_size, data.box_qty_per_package)
    row = StationOperation(
        station_id=station.id, name=data.name, active=True,
        package_size=data.package_size, box_qty_per_package=data.box_qty_per_package,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu operasyon adı başka bir istasyonda kullanılıyor.") from exc
    return db.scalars(station_operation_query().where(StationOperation.id == row.id)).one()


def update_station_operation(db: Session, row: StationOperation, data: StationOperationUpdate) -> StationOperation:
    values = data.model_dump(exclude_unset=True)
    package_fields = {"package_size", "box_qty_per_package"}
    if any(value is None for key, value in values.items() if key not in package_fields):
        raise HTTPException(status_code=422, detail="Operasyon alanları null bırakılamaz.")
    package_size = values.get("package_size", row.package_size)
    boxes_per_package = values.get("box_qty_per_package", row.box_qty_per_package)
    validate_station_package_metadata(row.station, package_size, boxes_per_package)
    package_metadata_changed = (
        package_size != row.package_size or boxes_per_package != row.box_qty_per_package
    )
    if package_metadata_changed and db.scalar(
        select(RouteTemplateStep.id)
        .join(RouteTemplate, RouteTemplate.id == RouteTemplateStep.route_template_id)
        .where(RouteTemplateStep.operation_id == row.id, RouteTemplate.active.is_(True))
        .limit(1)
    ):
        raise HTTPException(status_code=409, detail="Etkin rotada kullanılan paket operasyonunun boyut/oranı değiştirilemez; önce yeni rota sürümü oluşturun.")
    for key, value in values.items():
        setattr(row, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu operasyon adı başka bir istasyonda kullanılıyor.") from exc
    return db.scalars(station_operation_query().where(StationOperation.id == row.id)).one()


def delete_station_operation(db: Session, row: StationOperation) -> None:
    route_step_id = db.scalar(
        select(RouteTemplateStep.id).where(RouteTemplateStep.operation_id == row.id).limit(1)
    )
    if route_step_id is not None:
        raise HTTPException(
            status_code=409,
            detail="Bu operasyon ürün rotasında kullanıldığı için silinemez. Önce rotadaki kullanımı kaldırın.",
        )

    db.delete(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Bu operasyon ürün rotasında kullanıldığı için silinemez. Önce rotadaki kullanımı kaldırın.",
        ) from exc


def update_station(db: Session, row: Station, data: StationUpdate) -> Station:
    values = data.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise HTTPException(status_code=422, detail="İstasyon alanları null bırakılamaz.")
    for key, value in values.items():
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise HTTPException(status_code=422, detail="İstasyon alanları boş bırakılamaz.")
        setattr(row, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="MES anahtarı başka bir istasyonda kullanılıyor.") from exc
    db.refresh(row)
    return row


def route_query():
    return select(RouteTemplate).options(
        joinedload(RouteTemplate.product),
        joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.operation).joinedload(StationOperation.station),
        joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.input_item),
        joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.output_item),
    )


def validate_route(db: Session, product_item_id: int, steps: list) -> None:
    product = db.get(Item, product_item_id)
    if product is None or not product.active or product.item_type != "finished":
        raise HTTPException(status_code=422, detail="Rota ürünü aktif finished türünde olmalıdır.")
    if not steps:
        raise HTTPException(status_code=422, detail="Rota en az bir operasyon içermelidir.")
    ordered = sorted(steps, key=lambda step: step.seq)
    if [step.seq for step in ordered] != [10 * (index + 1) for index in range(len(ordered))]:
        raise HTTPException(status_code=422, detail="Rota adım sıraları 10, 20, 30 biçiminde artmalıdır.")
    operation_ids = [step.operation_id for step in ordered]
    if len(operation_ids) != len(set(operation_ids)):
        raise HTTPException(status_code=422, detail="Aynı operasyon rotada birden fazla kez kullanılamaz.")
    previous_output_id = None
    for index, step in enumerate(ordered):
        operation = db.get(StationOperation, step.operation_id)
        station = db.get(Station, operation.station_id) if operation else None
        output_item = db.get(Item, step.output_item_id)
        input_item = db.get(Item, step.input_item_id) if step.input_item_id else None
        if operation is None or not operation.active:
            raise HTTPException(status_code=422, detail=f"{step.seq}. adımın operasyonu aktif olmalıdır.")
        if station is None or not station.active:
            raise HTTPException(status_code=422, detail=f"{step.seq}. adımın istasyonu aktif olmalıdır.")
        if output_item is None or not output_item.active:
            raise HTTPException(status_code=422, detail=f"{step.seq}. adımın çıktı ürünü aktif olmalıdır.")
        if output_item.item_type not in {"semi", "finished"}:
            raise HTTPException(status_code=422, detail=f"{step.seq}. adımın çıktısı yarı mamul veya mamul olmalıdır.")
        if step.step_type == "PASS_THROUGH":
            if input_item is None or input_item.id != output_item.id or step.input_qty != step.output_qty:
                raise HTTPException(status_code=422, detail="PASS_THROUGH adımında girdi ve çıktı kalemi ile miktarı aynı olmalıdır.")
        elif input_item is not None and (not input_item.active or input_item.item_type == "finished"):
            raise HTTPException(status_code=422, detail="Operasyon girdisi aktif raw/semi ürün olmalıdır.")
        if index and step.input_item_id != previous_output_id:
            raise HTTPException(status_code=422, detail=f"{step.seq}. adımın girdisi önceki adımın çıktısıyla eşleşmelidir.")
        previous_output_id = step.output_item_id
    validate_package_route(db, product, ordered)


def _validate_active_package_bom_for_route(db: Session, template: RouteTemplate) -> None:
    product = db.get(Item, template.product_item_id)
    if product is None or product.package_size is None:
        return
    bom = db.scalar(select(Bom).where(
        Bom.product_item_id == product.id,
        Bom.active.is_(True),
    ))
    if bom is not None:
        validate_package_bom(db, product, bom, template.steps)
def create_route_template(db: Session, data: RouteTemplateCreate) -> RouteTemplate:
    validate_route(db, data.product_item_id, data.steps)
    template = RouteTemplate(
        product_item_id=data.product_item_id, version=data.version, active=False,
        steps=[RouteTemplateStep(**step.model_dump()) for step in sorted(data.steps, key=lambda row: row.seq)],
    )
    db.add(template)
    try:
        db.flush()
        if data.active:
            _validate_active_package_bom_for_route(db, template)
            db.query(RouteTemplate).filter(
                RouteTemplate.product_item_id == template.product_item_id,
                RouteTemplate.id != template.id,
                RouteTemplate.active.is_(True),
            ).update({RouteTemplate.active: False}, synchronize_session=False)
            template.active = True
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu ürünün rota sürümü zaten kayıtlı.") from exc
    return db.scalars(route_query().where(RouteTemplate.id == template.id)).unique().one()


def activate_route_template(db: Session, template: RouteTemplate) -> RouteTemplate:
    validate_route(db, template.product_item_id, template.steps)
    _validate_active_package_bom_for_route(db, template)
    db.query(RouteTemplate).filter(
        RouteTemplate.product_item_id == template.product_item_id,
        RouteTemplate.id != template.id,
        RouteTemplate.active.is_(True),
    ).update({RouteTemplate.active: False}, synchronize_session=False)
    template.active = True
    db.commit()
    return db.scalars(route_query().where(RouteTemplate.id == template.id)).unique().one()


def delete_route_template(db: Session, template: RouteTemplate) -> None:
    step_ids = [step.id for step in template.steps]
    if step_ids:
        operations = db.scalars(select(WorkOrderOperation).where(
            WorkOrderOperation.route_template_step_id.in_(step_ids)
        )).all()
        for operation in operations:
            # The operation row contains its own immutable snapshot; only detach the source link.
            operation.route_template_step_id = None
    db.delete(template)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rota şablonu kullanımda olduğu için silinemedi.") from exc


def snapshot_operations(
    db: Session, order: WorkOrder, template: RouteTemplate | None = None,
    operation_id: int | None = None,
) -> list[WorkOrderOperation]:
    if template is None:
        catalog_operation = db.get(StationOperation, operation_id) if operation_id else None
        if catalog_operation is None or not catalog_operation.active or not catalog_operation.station.active:
            raise HTTPException(status_code=422, detail="Tek operasyonlu iş emri aktif katalog operasyonu gerektirir.")
        operation = WorkOrderOperation(
            work_order_id=order.id, seq=10, station_id=catalog_operation.station_id,
            operation_name=catalog_operation.name,
            instructions=None,
            step_type="TRANSFORM", input_item_id=None, output_item_id=order.product_item_id,
            input_qty_per_output=Decimal("1"), mes_job_id=order.mes_job_id,
            target_qty=order.target_qty, completed_qty=order.completed_qty,
            status="PLANNED" if order.status == "DRAFT" else order.status,
            mes_sync_status=order.mes_sync_status, reconciliation_flag=order.reconciliation_flag,
            stock_mismatch=order.stock_mismatch, target_exceeded=order.target_exceeded,
            released_at=order.released_at, closed_at=order.closed_at, version=order.version,
        )
        db.add(operation)
        return [operation]

    steps = sorted(template.steps, key=lambda row: row.seq)
    targets = [order.target_qty] * len(steps)
    for index in range(len(steps) - 2, -1, -1):
        ratio = Decimal(steps[index + 1].input_qty) / Decimal(steps[index + 1].output_qty)
        targets[index] = int((Decimal(targets[index + 1]) * ratio).to_integral_value(rounding=ROUND_CEILING))
    operations = []
    for step, target in zip(steps, targets, strict=True):
        op_uuid = uuid4().hex.upper()
        mes_job_id = f"TEST-{op_uuid}" if order.mes_job_id.startswith("TEST-") else f"ERP-{op_uuid}"
        operation = WorkOrderOperation(
            work_order_id=order.id, route_template_step_id=step.id, seq=step.seq,
            station_id=step.operation.station_id, operation_name=step.operation.name, instructions=step.instructions,
            step_type=step.step_type,
            input_item_id=step.input_item_id, output_item_id=step.output_item_id,
            input_qty_per_output=step.input_qty_per_output, mes_job_id=mes_job_id,
            input_qty=step.input_qty, output_qty=step.output_qty,
            package_size=step.operation.package_size,
            box_qty_per_package=step.operation.box_qty_per_package,
            target_qty=target, status="PLANNED", mes_sync_status="PENDING", version=1,
        )
        db.add(operation)
        operations.append(operation)
    return operations


def operation_read(operation: WorkOrderOperation) -> dict:
    return {
        "id": operation.id, "seq": operation.seq, "mes_job_id": operation.mes_job_id,
        "station_id": operation.station_id, "station_code": operation.station.code,
        "station_name": operation.station.name, "operation_name": operation.operation_name,
        "instructions": operation.instructions, "step_type": operation.step_type,
        "input_item_id": operation.input_item_id,
        "input_item_code": operation.input_item.code if operation.input_item else None,
        "input_uom": operation.input_item.uom if operation.input_item else None,
        "output_item_id": operation.output_item_id, "output_item_code": operation.output_item.code,
        "output_uom": operation.output_item.uom,
        "input_qty": operation.input_qty, "output_qty": operation.output_qty,
        "input_qty_per_output": Decimal(operation.input_qty) / Decimal(operation.output_qty),
        "package_size": operation.package_size,
        "box_qty_per_package": operation.box_qty_per_package,
        "target_qty": operation.target_qty, "completed_qty": operation.completed_qty,
        "good_qty": max(0, operation.completed_qty - operation.scrap_qty), "scrap_qty": operation.scrap_qty,
        "status": operation.status, "mes_sync_status": operation.mes_sync_status,
    }


def work_order_operation_query():
    return select(WorkOrderOperation).options(
        joinedload(WorkOrderOperation.station),
        joinedload(WorkOrderOperation.input_item),
        joinedload(WorkOrderOperation.output_item),
    )


def release_operation(db: Session, operation_id: int, expected_version: int, actor: str) -> MesOutbox:
    from erp_production.pilot_route import pilot_error, uses_pilot_route

    operation = db.scalars(work_order_operation_query().where(WorkOrderOperation.id == operation_id)).unique().one_or_none()
    if operation is None:
        raise HTTPException(status_code=404, detail="Operasyon bulunamadı.")
    order = db.get(WorkOrder, operation.work_order_id)
    if uses_pilot_route(db, order):
        raise pilot_error("ROUTE_RELEASE_REQUIRED", "Bu pilot emir bütün rotasıyla MES'e bırakılmalıdır.")
    if order.status in {"CLOSED", "CANCELLED", "COMPLETED"}:
        raise HTTPException(status_code=409, detail={"code": "INVALID_WORK_ORDER_STATE", "message": "Kapalı veya tamamlanmış iş emrinde operasyon bırakılamaz."})
    if operation.version != expected_version:
        raise HTTPException(status_code=409, detail={"code": "VERSION_CONFLICT", "message": "Operasyon başka bir kullanıcı tarafından değiştirildi."})
    if operation.status not in {"PLANNED", "PAUSED"}:
        raise HTTPException(status_code=409, detail={"code": "INVALID_TRANSITION", "message": "Yalnız PLANNED veya PAUSED operasyon serbest bırakılabilir."})
    previous = db.scalars(select(WorkOrderOperation).where(
        WorkOrderOperation.work_order_id == order.id, WorkOrderOperation.seq < operation.seq
    ).order_by(WorkOrderOperation.seq.desc()).limit(1)).first()
    if previous and previous.status != "COMPLETED":
        raise HTTPException(status_code=409, detail={"code": "PREVIOUS_OPERATION_INCOMPLETE", "message": "Önceki operasyon tamamlanmadan sonraki adım MES'e bırakılamaz."})
    active = db.scalar(select(MesOutbox.id).where(
        MesOutbox.operation_id == operation.id, MesOutbox.status.in_(("PENDING", "IN_FLIGHT", "ACCEPTED"))
    ).limit(1))
    if active:
        raise HTTPException(status_code=409, detail={"code": "COMMAND_PENDING", "message": "Bu operasyon için MES komutu bekliyor."})
    bom_consumption: dict[int, Decimal] = {}
    first_seq = min(row.seq for row in order.operations)
    if order.bom_id:
        from erp_production.models import BomLine
        lines = db.scalars(select(BomLine).where(BomLine.bom_id == order.bom_id)).all()
        for row in bom_explosion(lines):
            if row.produced or (row.consumption_seq != operation.seq and not (
                row.consumption_seq is None and operation.seq == first_seq
            )):
                continue
            item_id = row.line.component_item_id
            bom_consumption[item_id] = bom_consumption.get(item_id, Decimal("0")) + row.effective_qty_per_unit

    if (operation.input_item_id and operation.step_type == "TRANSFORM"
            and operation.input_item_id not in bom_consumption):
        balance = db.get(StockBalance, operation.input_item_id)
        needed = Decimal(operation.target_qty) * Decimal(operation.input_qty) / Decimal(operation.output_qty)
        if balance is None or balance.on_hand < needed:
            raise HTTPException(status_code=409, detail={"code": "WIP_SHORTAGE", "message": "Operasyon girdisi için yeterli stok/WIP yok."})
    for item_id, qty_per_product in bom_consumption.items():
        balance = db.get(StockBalance, item_id)
        needed = Decimal(order.target_qty) * qty_per_product
        if balance is None or balance.on_hand < needed:
            item = db.get(Item, item_id)
            raise HTTPException(status_code=409, detail={"code": "MATERIAL_SHORTAGE", "message": f"{item.code} bileşeni için yeterli stok yok."})
    request_id = str(uuid4())
    now = datetime.now(timezone.utc)
    payload = {
        "contract_version": "2", "request_id": request_id, "command": "RELEASE",
        "mes_job_id": operation.mes_job_id, "work_order_no": order.wo_no,
        "operation_seq": operation.seq, "operation_total": len(order.operations),
        "operation_name": operation.operation_name,
        "instructions": operation.instructions[:500] if operation.instructions else None,
        "step_type": operation.step_type, "work_center_code": operation.station.code,
        "output_item_code": operation.output_item.code, "product_code": order.product.code,
        "target_qty": operation.target_qty, "completed_qty": operation.completed_qty,
        "issued_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    outbox = MesOutbox(request_id=request_id, work_order_id=order.id, operation_id=operation.id,
                       command="RELEASE", payload=payload, status="PENDING", attempts=0, next_attempt_at=now)
    operation.mes_sync_status = "PENDING"
    operation.version += 1
    order.version += 1
    db.add(outbox)
    db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                          reason=f"Operasyon {operation.seq} MES RELEASE kuyruğuna alındı ({request_id})", actor=actor))
    db.commit()
    db.refresh(outbox)
    return outbox


def record_operation_scrap(db: Session, operation_id: int, qty: int, reason: str, actor: str, request_id: str) -> WorkOrderOperation:
    operation = db.scalars(work_order_operation_query().where(WorkOrderOperation.id == operation_id)).unique().one_or_none()
    if operation is None:
        raise HTTPException(status_code=404, detail="Operasyon bulunamadı.")
    prior = db.scalar(select(OperationScrap).where(OperationScrap.request_id == request_id))
    if prior:
        if prior.operation_id != operation.id or prior.qty != qty or prior.reason != reason:
            raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": "Iskarta isteği aynı kimlikle farklı içerikle tekrarlandı."})
        return operation
    if qty <= 0 or not reason.strip():
        raise HTTPException(status_code=422, detail="Iskarta miktarı pozitif, nedeni zorunludur.")
    if operation.scrap_qty + qty > operation.completed_qty:
        raise HTTPException(status_code=409, detail="Iskarta miktarı operasyonun bildirilen üretimini aşamaz.")
    if operation.step_type == "TRANSFORM":
        balance = db.get(StockBalance, operation.output_item_id)
        if balance is None or balance.on_hand < qty:
            raise HTTPException(status_code=409, detail="Iskarta edilecek yarı mamul stoğu yeterli değil; sonraki operasyonda tüketilmiş olabilir.")
        balance.on_hand -= Decimal(qty)
        db.add(StockMove(item_id=operation.output_item_id, qty=Decimal(-qty), move_type="SCRAP",
                         ref_type="OPERATION", ref_id=str(operation.id), reason=reason.strip(),
                         idempotency_key=f"op:{operation.id}:scrap:{request_id}"))
    operation.scrap_qty += qty
    db.add(OperationScrap(operation_id=operation.id, qty=qty, reason=reason.strip(), actor=actor, request_id=request_id))
    order = db.get(WorkOrder, operation.work_order_id)
    final_op = db.scalars(select(WorkOrderOperation).where(
        WorkOrderOperation.work_order_id == order.id
    ).order_by(WorkOrderOperation.seq.desc()).limit(1)).one()
    order.completed_qty = max(0, final_op.completed_qty - final_op.scrap_qty)
    order.version += 1
    operation.version += 1
    db.add(WorkOrderEvent(work_order_id=order.id, from_status=order.status, to_status=order.status,
                          reason=f"Operasyon {operation.seq}: {qty} {operation.output_item.uom} ıskarta; {reason.strip()}"[:500], actor=actor))
    db.commit()
    return operation


def aggregate_order_status(order: WorkOrder) -> str:
    operations = list(order.operations)
    if not operations:
        return order.status
    if all(op.status == "CLOSED" for op in operations):
        return "CLOSED"
    if all(op.status == "CANCELLED" for op in operations):
        return "CANCELLED"
    final = max(operations, key=lambda op: op.seq)
    if final.status == "COMPLETED" and final.completed_qty - final.scrap_qty >= final.target_qty:
        return "COMPLETED"
    if any(op.status == "IN_PROGRESS" for op in operations):
        return "IN_PROGRESS"
    if any(op.status == "PAUSED" for op in operations):
        return "PAUSED"
    if any(op.status in {"RELEASED", "COMPLETED", "CLOSED"} for op in operations):
        return "RELEASED"
    return "PLANNED" if order.status != "DRAFT" else "DRAFT"
