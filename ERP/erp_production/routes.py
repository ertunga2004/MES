"""Product, BOM, and inventory screens and APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from erp_production.config import PROJECT_ROOT
from erp_production.bom import bom_explosion, bom_route_warnings, build_bom_nodes
from erp_production.db import get_db
from erp_production.inventory import (
    create_bom,
    add_bom_line,
    create_item,
    delete_bom,
    delete_bom_line,
    delete_item,
    move_stock,
    move_bom_line,
    update_bom,
    update_bom_line,
    update_item,
)
from erp_production.models import (Bom, BomLine, Item, MesInbox, MesOutbox, MesReconciliation,
    RouteTemplate, RouteTemplateStep, Station, StationOperation, StationSnapshot, StockBalance, StockMove,
    WorkOrder, WorkOrderOperation)
from erp_production.schemas import (
    BomCreate,
    BomLineInput,
    BomLineRead,
    BomRead,
    BomUpdate,
    ItemCreate,
    ItemRead,
    ItemUpdate,
    StockMovementCreate,
    StockMovementRead,
    WorkOrderCancelRequest,
    WorkOrderCreate,
    WorkOrderEventRead,
    WorkOrderPlanRequest,
    WorkOrderRead,
    WorkOrderUpdate,
    ExpectedVersionRequest,
    MesOutboxRead,
    MesReconciliationRead,
    MesReconciliationRequest,
    StationCreate,
    StationRead,
    StationOperationCreate,
    StationOperationRead,
    StationOperationUpdate,
    StationUpdate,
    RouteTemplateCreate,
    RouteTemplateRead,
    RouteStepInput,
    OperationScrapCreate,
    WorkOrderOperationRead,
)
from erp_production.security import csrf_token, current_actor, validate_csrf
from erp_production.quantities import QuantityInput, parse_quantity, register_qty_filter
from erp_production.work_orders import (
    cancel_work_order,
    create_work_order,
    force_cancel_work_order,
    get_work_order,
    list_work_order_events,
    material_check,
    work_order_material_tree,
    plan_work_order,
    update_draft_work_order,
    work_order_query,
)
from erp_production.outbox import request_close, request_pause, request_release, retry_outbox
from erp_production.pilot_route import PILOT_STATIONS, uses_pilot_route
from erp_production.reconciliation import list_reconciliations, reconcile_work_order
from erp_production.routing import (
    activate_route_template, station_query, create_route_template, create_station, create_station_operation,
    delete_station_operation,
    delete_route_template, station_operation_query, work_order_operation_query, operation_read, release_operation, route_flow_per_unit,
    route_query, update_station, update_station_operation, record_operation_scrap,
)

api = APIRouter(prefix="/api/v1")
ui = APIRouter()
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "erp_production" / "templates"))
register_qty_filter(templates)


def _utc_iso(value) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _local_datetime_value(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo("Europe/Istanbul")).strftime("%Y-%m-%dT%H:%M")


def _work_order_read(work_order: WorkOrder) -> WorkOrderRead:
    return WorkOrderRead(
        id=work_order.id,
        wo_no=work_order.wo_no,
        mes_job_id=work_order.mes_job_id,
        product_item_id=work_order.product_item_id,
        product_code=work_order.product.code,
        product_name=work_order.product.name,
        bom_id=work_order.bom_id,
        bom_version=work_order.bom.version,
        station_id=work_order.station_id,
        station_code=work_order.station.code if work_order.station else None,
        target_qty=work_order.target_qty,
        completed_qty=work_order.completed_qty,
        status=work_order.status,
        mes_sync_status=work_order.mes_sync_status,
        planned_start=work_order.planned_start,
        planned_end=work_order.planned_end,
        priority=work_order.priority,
        version=work_order.version,
        operations=[WorkOrderOperationRead(**operation_read(operation))
                    for operation in sorted(work_order.operations, key=lambda row: row.seq)],
    )


def _render_work_orders(request: Request, db: Session, error: str | None = None, status_code: int = 200,
                        *, form_values: dict | None = None):
    orders = db.scalars(work_order_query().order_by(WorkOrder.created_at.desc(), WorkOrder.id.desc())).unique().all()
    products = db.scalars(select(Item).where(Item.active.is_(True), Item.item_type == "finished").order_by(Item.code)).all()
    boms = db.scalars(select(Bom).where(Bom.active.is_(True)).order_by(Bom.product_item_id)).all()
    routes = db.scalars(route_query().where(RouteTemplate.active.is_(True)).order_by(RouteTemplate.product_item_id)).unique().all()
    return templates.TemplateResponse(
        request=request,
        name="work_orders.html",
        context={"orders": orders, "products": products,
                 "bom_by_product": {bom.product_item_id: bom for bom in boms},
                 "route_by_product": {route.product_item_id: route for route in routes},
                 "form_values": form_values or {}, "csrf_token": csrf_token(request), "error": error},
        status_code=status_code,
    )


def _error_message(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        detail = exc.detail
        return str(detail.get("message", detail)) if isinstance(detail, dict) else str(detail)
    if isinstance(exc, ValidationError):
        return "; ".join(error["msg"] for error in exc.errors())
    return str(exc)


def _form_operation_seq(value: str) -> int | None:
    if not value.strip():
        return None
    try:
        seq = int(value)
    except ValueError as exc:
        raise ValueError("Operasyon sırası pozitif tam sayı olmalıdır.") from exc
    if seq <= 0:
        raise ValueError("Operasyon sırası pozitif tam sayı olmalıdır.")
    return seq


def _bom_read(bom: Bom) -> BomRead:
    return BomRead(
        id=bom.id,
        product_item_id=bom.product_item_id,
        product_code=bom.product.code,
        product_name=bom.product.name,
        version=bom.version,
        active=bom.active,
        lines=[
            BomLineRead(
                id=line.id,
                component_item_id=line.component_item_id,
                component_code=line.component.code,
                component_name=line.component.name,
                qty_per_unit=line.qty_per_unit,
                operation_seq=line.operation_seq,
                parent_line_id=line.parent_line_id,
            )
            for line in bom.lines
        ],
    )


def _bom_tree_api_node(node: dict[str, object]) -> dict[str, object]:
    return {
        "line_id": node["line_id"],
        "parent_line_id": node["parent_line_id"],
        "parent_item_id": node["parent_item_id"],
        "component_item_id": node["component_item_id"],
        "code": node["code"],
        "name": node["name"],
        "uom": node["uom"],
        "item_type": node["item_type"],
        "qty_per_unit": node["qty_per_unit"],
        "effective_qty_per_unit": node["effective_qty_per_unit"],
        "required_qty": node["required_qty"],
        "available_qty": node["available_qty"],
        "on_hand": node["on_hand"],
        "shortage_qty": node["shortage_qty"],
        "below_bom_id": node["below_bom_id"],
        "operation_seq": node["operation_seq"],
        "production_seq": node["production_seq"],
        "consumption_seq": node["consumption_seq"],
        "produced": node["produced"],
        "depth": node["depth"],
        "warnings": node["warnings"],
        "children": [_bom_tree_api_node(child) for child in node["children"]],
    }


def _route_read(route: RouteTemplate) -> RouteTemplateRead:
    return RouteTemplateRead(
        id=route.id, product_item_id=route.product_item_id, product_code=route.product.code,
        product_name=route.product.name, version=route.version, active=route.active,
        steps=[{
            "id": step.id, "seq": step.seq, "operation_id": step.operation_id,
            "station_id": step.operation.station_id,
            "station_code": step.operation.station.code, "station_name": step.operation.station.name,
            "operation_name": step.operation.name, "instructions": step.instructions,
            "step_type": step.step_type, "input_item_id": step.input_item_id,
            "input_item_code": step.input_item.code if step.input_item else None,
            "input_uom": step.input_item.uom if step.input_item else None,
            "output_item_id": step.output_item_id, "output_item_code": step.output_item.code,
            "output_uom": step.output_item.uom,
            "input_qty": step.input_qty, "output_qty": step.output_qty,
            "input_qty_per_output": Decimal(step.input_qty) / Decimal(step.output_qty),
            "package_size": step.operation.package_size,
            "box_qty_per_package": step.operation.box_qty_per_package,
        } for step in sorted(route.steps, key=lambda row: row.seq)],
    )


def _bom_query():
    return select(Bom).options(
        joinedload(Bom.product),
        joinedload(Bom.lines).joinedload(BomLine.component),
    )


def _render_items(request: Request, db: Session, error: str | None = None, status_code: int = 200):
    items = db.scalars(select(Item).options(
        joinedload(Item.stock_balance), joinedload(Item.package_box_item),
    ).order_by(Item.code)).unique().all()
    package_box_items = db.scalars(select(Item).where(
        Item.active.is_(True), Item.item_type == "semi", func.lower(Item.uom) == "adet",
    ).order_by(Item.code)).all()
    return templates.TemplateResponse(
        request=request,
        name="items.html",
        context={"items": items, "package_box_items": package_box_items,
                 "csrf_token": csrf_token(request), "error": error},
        status_code=status_code,
    )


def _render_boms(request: Request, db: Session, error: str | None = None, status_code: int = 200):
    boms = db.scalars(_bom_query().order_by(Bom.product_item_id, Bom.version.desc())).unique().all()
    products = db.scalars(
        select(Item).where(Item.active.is_(True), Item.item_type == "finished").order_by(Item.code)
    ).all()
    components = db.scalars(
        select(Item).where(Item.active.is_(True), Item.item_type.in_(("raw", "semi"))).order_by(Item.code)
    ).all()
    route_rows = db.scalars(select(RouteTemplate).where(
        RouteTemplate.active.is_(True), RouteTemplate.product_item_id.in_([bom.product_item_id for bom in boms] or [0]),
    ).options(joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.operation)
              .joinedload(StationOperation.station))).unique().all()
    route_by_product = {route.product_item_id: route for route in route_rows}
    balances = {row.item_id: row.on_hand for row in db.scalars(select(StockBalance)).all()}
    below_bom_ids = {row.product_item_id: row.id for row in boms if row.active}
    bom_views = []
    for bom in boms:
        route = route_by_product.get(bom.product_item_id)
        steps = sorted(route.steps, key=lambda step: step.seq) if route else []
        exploded = bom_explosion(bom.lines)
        flow = route_flow_per_unit(steps) if steps else {}
        warnings = bom_route_warnings(exploded, steps, flow)
        nodes = build_bom_nodes(exploded, balances, warnings, below_bom_ids=below_bom_ids)
        grouped: dict[int | None, list[dict[str, object]]] = {}
        route_seqs = {step.seq for step in steps}
        for node in nodes:
            seq = node["production_seq"] if node["produced"] else node["consumption_seq"]
            grouped.setdefault(seq, []).append(node)
        if steps:
            groups = [{"seq": step.seq, "name": f"{step.seq} · {step.operation.name}",
                       "lines": grouped.get(step.seq, [])} for step in steps if grouped.get(step.seq)]
            unassigned = [node for seq, rows in grouped.items() if seq not in route_seqs for node in rows]
            if unassigned:
                groups.append({"seq": None, "name": "Operasyonsuz / hazır gelen kalemler", "lines": unassigned})
        else:
            groups = [{"seq": None, "name": None, "lines": nodes}] if nodes else []
        bom_views.append({"bom": bom, "route": route, "groups": groups, "steps": steps,
                          "warnings": warnings})
    return templates.TemplateResponse(
        request=request,
        name="boms.html",
        context={"boms": boms, "bom_views": bom_views, "products": products, "components": components,
                 "balances": balances, "route_by_product": route_by_product,
                 "csrf_token": csrf_token(request), "error": error},
        status_code=status_code,
    )


def _render_work_order_detail(request: Request, db: Session, order: WorkOrder, error: str | None = None, status_code: int = 200):
    operations = sorted(order.operations, key=lambda row: row.seq)
    pilot_route_candidate = uses_pilot_route(db, order)
    outbox_rows = db.scalars(
        select(MesOutbox).where(MesOutbox.work_order_id == order.id).order_by(MesOutbox.id.desc())
    ).all()
    route_release_note = None
    if tuple(operation.station.mes_station_key for operation in operations) == PILOT_STATIONS:
        if order.status in {"PLANNED", "RELEASED"} and not pilot_route_candidate:
            if any(entry.command == "RELEASE" for entry in outbox_rows):
                route_release_note = "Bu emir operasyon bazında bırakılmış. Tam rota için yeni bir emir planlayın."
            elif order.status == "PLANNED":
                route_release_note = "Bu ürünü ERP pilot kataloğuna ekleyin ve ERP’yi yeniden başlatın."
        elif order.status == "DRAFT":
            route_release_note = "Tam rotayı göndermek için emri Planlamaya al düğmesiyle planlayın."
    return templates.TemplateResponse(
        request=request,
        name="work_order_detail.html",
        context={
            "order": order,
            "pilot_route_candidate": pilot_route_candidate,
            "route_release_note": route_release_note,
            "operations": operations,
            "scrap_request_ids": {operation.id: str(uuid4()) for operation in order.operations},
            "materials": material_check(db, order),
            "material_tree": work_order_material_tree(db, order),
            "events": list_work_order_events(db, order.id),
            "outbox_rows": outbox_rows,
            "inbox_rows": db.scalars(
                select(MesInbox).where(MesInbox.work_order_id == order.id).order_by(MesInbox.id.desc()).limit(20)
            ).all(),
            "reconciliation_rows": list_reconciliations(db, order.id),
            "csrf_token": csrf_token(request),
            "error": error,
        },
        status_code=status_code,
    )


@api.get("/items", response_model=list[ItemRead])
def list_items(db: Session = Depends(get_db)) -> list[Item]:
    return list(db.scalars(select(Item).order_by(Item.code)).all())


@api.get("/stations", response_model=list[StationRead])
def api_list_stations(db: Session = Depends(get_db)) -> list[Station]:
    return list(db.scalars(station_query()).all())


@api.post("/stations", response_model=StationRead, status_code=status.HTTP_201_CREATED)
def api_create_station(data: StationCreate, db: Session = Depends(get_db)) -> Station:
    return create_station(db, data)


@api.patch("/stations/{station_id}", response_model=StationRead)
def api_update_station(station_id: int, data: StationUpdate, db: Session = Depends(get_db)) -> Station:
    station = db.get(Station, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail="İstasyon bulunamadı.")
    return update_station(db, station, data)


@api.post("/stations/{station_id}/operations", response_model=StationOperationRead,
          status_code=status.HTTP_201_CREATED)
def api_create_station_operation(station_id: int, data: StationOperationCreate,
                                 db: Session = Depends(get_db)) -> StationOperation:
    station = db.get(Station, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail="İstasyon bulunamadı.")
    return create_station_operation(db, station, data)


@api.patch("/stations/{station_id}/operations/{operation_id}", response_model=StationOperationRead)
def api_update_station_operation(station_id: int, operation_id: int, data: StationOperationUpdate,
                                 db: Session = Depends(get_db)) -> StationOperation:
    row = db.get(StationOperation, operation_id)
    if row is None or row.station_id != station_id:
        raise HTTPException(status_code=404, detail="İstasyona bağlı operasyon bulunamadı.")
    return update_station_operation(db, row, data)


@api.get("/route-templates", response_model=list[RouteTemplateRead])
def api_list_route_templates(db: Session = Depends(get_db)) -> list[RouteTemplateRead]:
    rows = db.scalars(route_query().order_by(RouteTemplate.product_item_id, RouteTemplate.version.desc())).unique().all()
    return [_route_read(row) for row in rows]


@api.post("/route-templates", response_model=RouteTemplateRead, status_code=status.HTTP_201_CREATED)
def api_create_route_template(data: RouteTemplateCreate, db: Session = Depends(get_db)) -> RouteTemplateRead:
    return _route_read(create_route_template(db, data))


@api.post("/route-templates/{route_id}/activate", response_model=RouteTemplateRead)
def api_activate_route_template(route_id: int, db: Session = Depends(get_db)) -> RouteTemplateRead:
    route = db.scalars(route_query().where(RouteTemplate.id == route_id)).unique().one_or_none()
    if route is None:
        raise HTTPException(status_code=404, detail="Rota şablonu bulunamadı.")
    return _route_read(activate_route_template(db, route))


@api.get("/dashboard/stations")
def api_station_dashboard(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    stations = db.scalars(station_query().where(Station.active.is_(True))).all()
    rows = []
    for station in stations:
        snapshot = db.get(StationSnapshot, station.id)
        active = db.scalars(
            select(WorkOrderOperation).options(joinedload(WorkOrderOperation.work_order))
            .where(WorkOrderOperation.station_id == station.id,
                   WorkOrderOperation.status.in_(("RELEASED", "IN_PROGRESS", "PAUSED")))
            .order_by(WorkOrderOperation.id.desc()).limit(1)
        ).first()
        rows.append({
            "station_id": station.id, "station_code": station.code, "station_name": station.name,
            "mes_station_key": station.mes_station_key,
            "mes_state": snapshot.state if snapshot else "unknown",
            "last_seen_at": _utc_iso(snapshot.occurred_at) if snapshot else None,
            "work_order_no": active.work_order.wo_no if active else None,
            "operation_seq": active.seq if active else None,
            "completed_qty": active.completed_qty if active else 0,
            "target_qty": active.target_qty if active else 0,
            "operation_status": active.status if active else None,
            "warning": "stok uyuşmazlığı" if active and active.stock_mismatch else None,
        })
    return rows


@api.get("/work-orders/{work_order_id}/operations", response_model=list[WorkOrderOperationRead])
def api_work_order_operations(work_order_id: int, db: Session = Depends(get_db)) -> list[WorkOrderOperationRead]:
    order = get_work_order(db, work_order_id)
    rows = db.scalars(work_order_operation_query().where(WorkOrderOperation.work_order_id == order.id)
                      .order_by(WorkOrderOperation.seq)).unique().all()
    return [WorkOrderOperationRead(**operation_read(row)) for row in rows]


@api.post("/operations/{operation_id}/release", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_release_operation(operation_id: int, data: ExpectedVersionRequest, request: Request,
                          db: Session = Depends(get_db)) -> MesOutboxRead:
    return MesOutboxRead.model_validate(release_operation(
        db, operation_id, data.expected_version, current_actor(request)
    ))


@api.post("/operations/{operation_id}/scrap", response_model=WorkOrderOperationRead)
def api_record_operation_scrap(operation_id: int, data: OperationScrapCreate, request: Request,
                               db: Session = Depends(get_db)) -> WorkOrderOperationRead:
    operation = record_operation_scrap(db, operation_id, data.qty, data.reason,
                                       current_actor(request), data.request_id)
    operation = db.scalars(work_order_operation_query().where(WorkOrderOperation.id == operation.id)).unique().one()
    return WorkOrderOperationRead(**operation_read(operation))


@api.post("/items", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
def api_create_item(data: ItemCreate, db: Session = Depends(get_db)) -> Item:
    return create_item(db, data)


@api.get("/items/{item_id}", response_model=ItemRead)
def get_item(item_id: int, db: Session = Depends(get_db)) -> Item:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    return item


@api.patch("/items/{item_id}", response_model=ItemRead)
def api_update_item(item_id: int, data: ItemUpdate, db: Session = Depends(get_db)) -> Item:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    return update_item(db, item, data)


@api.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def api_delete_item(item_id: int, db: Session = Depends(get_db)) -> Response:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    delete_item(db, item)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api.get("/boms", response_model=list[BomRead])
def list_boms(db: Session = Depends(get_db)) -> list[BomRead]:
    boms = db.scalars(_bom_query().order_by(Bom.product_item_id, Bom.version.desc())).unique().all()
    return [_bom_read(bom) for bom in boms]


@api.post("/boms", response_model=BomRead, status_code=status.HTTP_201_CREATED)
def api_create_bom(data: BomCreate, request: Request, db: Session = Depends(get_db)) -> BomRead:
    return _bom_read(create_bom(db, data, current_actor(request)))


@api.get("/boms/{bom_id}", response_model=BomRead)
def get_bom(bom_id: int, db: Session = Depends(get_db)) -> BomRead:
    bom = db.scalars(_bom_query().where(Bom.id == bom_id)).unique().one_or_none()
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    return _bom_read(bom)


@api.patch("/boms/{bom_id}", response_model=BomRead)
def api_update_bom(bom_id: int, data: BomUpdate, request: Request, db: Session = Depends(get_db)) -> BomRead:
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    updated = update_bom(db, bom, data, current_actor(request))
    return _bom_read(updated)


@api.get("/boms/{bom_id}/tree")
def get_bom_tree(bom_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    bom = db.scalars(_bom_query().where(Bom.id == bom_id)).unique().one_or_none()
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    route = db.scalars(select(RouteTemplate).where(
        RouteTemplate.product_item_id == bom.product_item_id, RouteTemplate.active.is_(True),
    ).options(joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.operation)
              .joinedload(StationOperation.station))).unique().one_or_none()
    steps = sorted(route.steps, key=lambda step: step.seq) if route else []
    balances = {row.item_id: row.on_hand for row in db.scalars(select(StockBalance)).all()}
    exploded = bom_explosion(bom.lines)
    flow = route_flow_per_unit(steps) if steps else {}
    warnings = bom_route_warnings(exploded, steps, flow)
    component_ids = {row.line.component_item_id for row in exploded}
    below_bom_ids = {
        child.product_item_id: child.id for child in db.scalars(select(Bom).where(
            Bom.active.is_(True), Bom.product_item_id.in_(component_ids or [-1]),
        )).all()
    }
    nodes = build_bom_nodes(exploded, balances, warnings, below_bom_ids=below_bom_ids)
    grouped: dict[int | None, list[dict[str, object]]] = {}
    route_seqs = {step.seq for step in steps}
    for node in nodes:
        seq = node["production_seq"] if node["produced"] else node["consumption_seq"]
        grouped.setdefault(seq, []).append(node)
    route_names = {step.seq: f"{step.seq} · {step.operation.name}" for step in steps}
    if steps:
        groups = [{
            "operation_seq": step.seq,
            "operation": route_names[step.seq],
            "components": [_bom_tree_api_node(node) for node in grouped.get(step.seq, [])],
        } for step in steps if grouped.get(step.seq)]
        unassigned = [node for seq, rows in grouped.items() if seq not in route_seqs for node in rows]
        if unassigned:
            groups.append({
                "operation_seq": None,
                "operation": "Operasyonsuz / hazır gelen kalemler",
                "components": [_bom_tree_api_node(node) for node in unassigned],
            })
    else:
        groups = ([{
            "operation_seq": None,
            "operation": None,
            "components": [_bom_tree_api_node(node) for node in nodes],
        }] if nodes else [])
    return {
        "bom_id": bom.id,
        "version": bom.version,
        "active": bom.active,
        "product": {"item_id": bom.product.id, "code": bom.product.code, "name": bom.product.name,
                    "uom": bom.product.uom},
        "route_grouped": bool(route),
        "groups": groups,
        "warnings": warnings,
    }


@api.post("/boms/{bom_id}/lines", response_model=BomRead, status_code=status.HTTP_201_CREATED)
def api_add_bom_line(bom_id: int, data: BomLineInput, request: Request,
                     db: Session = Depends(get_db)) -> BomRead:
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    updated = add_bom_line(db, bom, data.component_item_id, data.qty_per_unit, data.operation_seq,
                            current_actor(request), parent_line_id=data.parent_line_id)
    return _bom_read(updated)


@api.patch("/boms/{bom_id}/lines/{line_id}", response_model=BomRead)
def api_update_bom_line(bom_id: int, line_id: int, data: BomLineInput, request: Request,
                        db: Session = Depends(get_db)) -> BomRead:
    bom = db.get(Bom, bom_id)
    line = db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    if line.component_item_id != data.component_item_id:
        raise HTTPException(status_code=422, detail="Bir satırın bileşeni değiştirilemez; mevcut satırı silip yeni bileşen ekleyin.")
    updated = update_bom_line(db, bom, line, data.qty_per_unit, data.operation_seq,
                              current_actor(request),
                              parent_line_id=(data.parent_line_id if "parent_line_id" in data.model_fields_set
                                              else line.parent_line_id))
    return _bom_read(updated)


@api.delete("/boms/{bom_id}/lines/{line_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def api_delete_bom_line(bom_id: int, line_id: int, request: Request,
                        db: Session = Depends(get_db)) -> Response:
    bom = db.get(Bom, bom_id)
    line = db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    delete_bom_line(db, bom, line, current_actor(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api.post("/boms/{bom_id}/lines/{line_id}/move", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def api_move_bom_line(bom_id: int, line_id: int, direction: int, request: Request,
                      db: Session = Depends(get_db)) -> Response:
    if direction not in (-1, 1):
        raise HTTPException(status_code=422, detail="Sıralama yönü -1 veya 1 olmalıdır.")
    bom = db.get(Bom, bom_id)
    line = db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    move_bom_line(db, bom, line, direction, current_actor(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api.delete("/boms/{bom_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def api_delete_bom(bom_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    delete_bom(db, bom, current_actor(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api.get("/stock/balances")
def list_stock_balances(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    rows = db.execute(
        select(Item.id, Item.code, Item.name, Item.uom, StockBalance.on_hand)
        .join(StockBalance, StockBalance.item_id == Item.id)
        .order_by(Item.code)
    ).all()
    return [
        {"item_id": row.id, "item_code": row.code, "item_name": row.name,
         "uom": row.uom, "on_hand": row.on_hand}
        for row in rows
    ]


@api.get("/stock/movements", response_model=list[StockMovementRead])
def list_stock_movements(
    item_id: int | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[StockMovementRead]:
    limit = min(max(limit, 1), 500)
    query = select(StockMove).options(joinedload(StockMove.item)).order_by(StockMove.created_at.desc(), StockMove.id.desc())
    if item_id is not None:
        query = query.where(StockMove.item_id == item_id)
    moves = db.scalars(query.limit(limit)).unique().all()
    return [
        StockMovementRead(
            id=move.id,
            item_id=move.item_id,
            item_code=move.item.code,
            item_name=move.item.name,
            qty=move.qty,
            move_type=move.move_type,
            reason=move.reason,
            created_at=_utc_iso(move.created_at),
        )
        for move in moves
    ]


@api.post("/stock/movements", response_model=StockMovementRead, status_code=status.HTTP_201_CREATED)
def api_create_stock_movement(data: StockMovementCreate, db: Session = Depends(get_db)) -> StockMovementRead:
    movement = move_stock(db, data)
    movement = db.scalar(select(StockMove).options(joinedload(StockMove.item)).where(StockMove.id == movement.id))
    return StockMovementRead(
        id=movement.id,
        item_id=movement.item_id,
        item_code=movement.item.code,
        item_name=movement.item.name,
        qty=movement.qty,
        move_type=movement.move_type,
        reason=movement.reason,
        created_at=_utc_iso(movement.created_at),
    )


@api.get("/work-orders", response_model=list[WorkOrderRead])
def api_list_work_orders(db: Session = Depends(get_db)) -> list[WorkOrderRead]:
    orders = db.scalars(work_order_query().order_by(WorkOrder.created_at.desc(), WorkOrder.id.desc())).unique().all()
    return [_work_order_read(order) for order in orders]


@api.post("/work-orders", response_model=WorkOrderRead, status_code=status.HTTP_201_CREATED)
def api_create_work_order(
    data: WorkOrderCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> WorkOrderRead:
    order = create_work_order(db, data, current_actor(request))
    return _work_order_read(order)


@api.get("/work-orders/{work_order_id}", response_model=WorkOrderRead)
def api_get_work_order(work_order_id: int, db: Session = Depends(get_db)) -> WorkOrderRead:
    return _work_order_read(get_work_order(db, work_order_id))


@api.patch("/work-orders/{work_order_id}", response_model=WorkOrderRead)
def api_update_work_order(
    work_order_id: int,
    data: WorkOrderUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> WorkOrderRead:
    order = get_work_order(db, work_order_id)
    updated = update_draft_work_order(db, order, data, current_actor(request))
    return _work_order_read(updated)


@api.get("/work-orders/{work_order_id}/materials")
def api_work_order_materials(work_order_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    order = get_work_order(db, work_order_id)
    return [line.model_dump(mode="json") for line in material_check(db, order)]


@api.get("/work-orders/{work_order_id}/events", response_model=list[WorkOrderEventRead])
def api_work_order_events(work_order_id: int, db: Session = Depends(get_db)) -> list[WorkOrderEventRead]:
    get_work_order(db, work_order_id)
    return [
        WorkOrderEventRead(
            id=event.id,
            from_status=event.from_status,
            to_status=event.to_status,
            reason=event.reason,
            actor=event.actor,
            created_at=event.created_at,
        )
        for event in list_work_order_events(db, work_order_id)
    ]


@api.post("/work-orders/{work_order_id}/plan", response_model=WorkOrderRead)
def api_plan_work_order(
    work_order_id: int,
    data: WorkOrderPlanRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> WorkOrderRead:
    order = get_work_order(db, work_order_id)
    planned = plan_work_order(db, order, data, current_actor(request))
    return _work_order_read(planned)


@api.post("/work-orders/{work_order_id}/cancel", response_model=WorkOrderRead)
def api_cancel_work_order(
    work_order_id: int,
    data: WorkOrderCancelRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> WorkOrderRead:
    order = get_work_order(db, work_order_id)
    if order.status in {"RELEASED", "IN_PROGRESS", "PAUSED"}:
        request_close(db, order, data.expected_version, current_actor(request), "CANCELLED", data.reason)
        return _work_order_read(get_work_order(db, order.id))
    cancelled = cancel_work_order(db, order, data, current_actor(request))
    return _work_order_read(cancelled)


@api.post("/work-orders/{work_order_id}/force-cancel", response_model=WorkOrderRead)
def api_force_cancel_work_order(work_order_id: int, data: WorkOrderCancelRequest, request: Request,
                                db: Session = Depends(get_db)) -> WorkOrderRead:
    order = get_work_order(db, work_order_id)
    result = force_cancel_work_order(db, order, data, current_actor(request))
    return _work_order_read(result)


@api.post("/work-orders/{work_order_id}/release", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_release_work_order(
    work_order_id: int,
    data: ExpectedVersionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MesOutboxRead:
    order = get_work_order(db, work_order_id)
    _updated, outbox = request_release(db, order, data.expected_version, current_actor(request))
    return MesOutboxRead.model_validate(outbox)


@api.get("/mes-outbox/{outbox_id}", response_model=MesOutboxRead)
def api_get_outbox(outbox_id: int, db: Session = Depends(get_db)) -> MesOutboxRead:
    outbox = db.get(MesOutbox, outbox_id)
    if outbox is None:
        raise HTTPException(status_code=404, detail="MES outbox kaydı bulunamadı.")
    return MesOutboxRead.model_validate(outbox)


@api.get("/work-orders/{work_order_id}/outbox", response_model=list[MesOutboxRead])
def api_work_order_outbox(work_order_id: int, db: Session = Depends(get_db)) -> list[MesOutboxRead]:
    get_work_order(db, work_order_id)
    rows = db.scalars(
        select(MesOutbox).where(MesOutbox.work_order_id == work_order_id).order_by(MesOutbox.id.desc())
    ).all()
    return [MesOutboxRead.model_validate(row) for row in rows]


@api.post("/mes-outbox/{outbox_id}/retry", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_retry_outbox(
    outbox_id: int,
    data: ExpectedVersionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MesOutboxRead:
    outbox = db.get(MesOutbox, outbox_id)
    if outbox is None:
        raise HTTPException(status_code=404, detail="MES outbox kaydı bulunamadı.")
    retried = retry_outbox(db, outbox, data.expected_version, current_actor(request))
    return MesOutboxRead.model_validate(retried)


@api.post("/work-orders/{work_order_id}/reconcile", response_model=MesReconciliationRead)
def api_reconcile_work_order(
    work_order_id: int,
    data: MesReconciliationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MesReconciliation:
    order = get_work_order(db, work_order_id)
    return reconcile_work_order(db, order, data.expected_version, current_actor(request), reason=data.reason)


@api.post("/work-orders/{work_order_id}/pause", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_pause_work_order(work_order_id: int, data: ExpectedVersionRequest, request: Request, db: Session = Depends(get_db)) -> MesOutboxRead:
    order = get_work_order(db, work_order_id)
    return MesOutboxRead.model_validate(request_pause(db, order, data.expected_version, current_actor(request)))


@api.post("/work-orders/{work_order_id}/resume", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_resume_work_order(work_order_id: int, data: ExpectedVersionRequest, request: Request, db: Session = Depends(get_db)) -> MesOutboxRead:
    order = get_work_order(db, work_order_id)
    _updated, row = request_release(db, order, data.expected_version, current_actor(request))
    return MesOutboxRead.model_validate(row)


@api.post("/work-orders/{work_order_id}/close", response_model=MesOutboxRead, status_code=status.HTTP_202_ACCEPTED)
def api_close_work_order(work_order_id: int, data: ExpectedVersionRequest, request: Request, db: Session = Depends(get_db)) -> MesOutboxRead:
    order = get_work_order(db, work_order_id)
    row = request_close(db, order, data.expected_version, current_actor(request), "COMPLETED")
    return MesOutboxRead.model_validate(row)


@api.get("/work-orders/{work_order_id}/reconciliations", response_model=list[MesReconciliationRead])
def api_list_reconciliations(work_order_id: int, db: Session = Depends(get_db)) -> list[MesReconciliation]:
    get_work_order(db, work_order_id)
    return list_reconciliations(db, work_order_id)


@ui.post("/work-orders/{work_order_id}/release")
def work_order_release_form(
    work_order_id: int,
    request: Request,
    expected_version: int = Form(...),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        request_release(db, order, expected_version, current_actor(request))
    except HTTPException as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/operations/{operation_id}/release")
def work_order_operation_release_form(work_order_id: int, operation_id: int, request: Request,
                                      expected_version: int = Form(...),
                                      submitted_csrf: str = Form(..., alias="csrf_token"),
                                      db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    operation = db.get(WorkOrderOperation, operation_id)
    if operation is None or operation.work_order_id != order.id:
        raise HTTPException(status_code=404, detail="Operasyon bulunamadı.")
    try:
        release_operation(db, operation.id, expected_version, current_actor(request))
    except HTTPException as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/operations/{operation_id}/scrap")
def work_order_operation_scrap_form(work_order_id: int, operation_id: int, request: Request,
                                    qty: int = Form(...), reason: str = Form(...), request_id: str = Form(...),
                                    submitted_csrf: str = Form(..., alias="csrf_token"),
                                    db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    operation = db.get(WorkOrderOperation, operation_id)
    if operation is None or operation.work_order_id != order.id:
        raise HTTPException(status_code=404, detail="Operasyon bulunamadı.")
    try:
        record_operation_scrap(db, operation_id, qty, reason, current_actor(request), request_id)
    except HTTPException as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/pause")
def work_order_pause_form(work_order_id: int, request: Request,
                          expected_version: int = Form(...),
                          submitted_csrf: str = Form(..., alias="csrf_token"),
                          db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        request_pause(db, order, expected_version, current_actor(request))
    except HTTPException as exc:
        return _render_work_order_detail(request, db, get_work_order(db, work_order_id), _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/resume")
def work_order_resume_form(work_order_id: int, request: Request,
                           expected_version: int = Form(...),
                           submitted_csrf: str = Form(..., alias="csrf_token"),
                           db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        request_release(db, order, expected_version, current_actor(request))
    except HTTPException as exc:
        return _render_work_order_detail(request, db, get_work_order(db, work_order_id), _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/close")
def work_order_close_form(work_order_id: int, request: Request,
                          expected_version: int = Form(...),
                          submitted_csrf: str = Form(..., alias="csrf_token"),
                          db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        request_close(db, order, expected_version, current_actor(request), "COMPLETED")
    except HTTPException as exc:
        return _render_work_order_detail(request, db, get_work_order(db, work_order_id), _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/mes-outbox/{outbox_id}/retry")
def outbox_retry_form(
    outbox_id: int,
    request: Request,
    expected_version: int = Form(...),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    outbox = db.get(MesOutbox, outbox_id)
    if outbox is None:
        raise HTTPException(status_code=404, detail="MES outbox kaydı bulunamadı.")
    work_order_id = outbox.work_order_id
    try:
        retry_outbox(db, outbox, expected_version, current_actor(request))
    except HTTPException as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/reconcile")
def work_order_reconcile_form(
    work_order_id: int,
    request: Request,
    expected_version: int = Form(...),
    reason: str = Form(default=""),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        reconcile_work_order(db, order, expected_version, current_actor(request), reason=reason)
    except HTTPException as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.get("/work-orders", response_class=HTMLResponse)
def work_orders_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return _render_work_orders(request, db)


@ui.get("/mes-inbox", response_class=HTMLResponse)
def mes_inbox_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    inbox_rows = db.scalars(
        select(MesInbox).where(MesInbox.result != "PROCESSED").order_by(MesInbox.received_at.desc()).limit(200)
    ).all()
    failed_commands = db.scalars(
        select(MesOutbox).where(MesOutbox.status == "FAILED").order_by(MesOutbox.updated_at.desc()).limit(100)
    ).all()
    return templates.TemplateResponse(
        request=request,
        name="mes_inbox.html",
        context={"inbox_rows": inbox_rows, "failed_commands": failed_commands},
    )


def _station_page_context(request: Request, db: Session, *, error: str | None = None,
                          open_station: str | None = None) -> dict:
    usage_rows = db.execute(
        select(RouteTemplateStep.operation_id, func.count(RouteTemplateStep.id))
        .group_by(RouteTemplateStep.operation_id)
    ).all()
    return {
        "stations": db.scalars(station_query()).all(),
        "operation_route_usage": dict(usage_rows),
        "csrf_token": csrf_token(request),
        "error": error,
        "open_station": open_station,
    }


@ui.get("/stations", response_class=HTMLResponse)
def stations_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    context = _station_page_context(request, db, open_station=request.query_params.get("open_station"))
    return templates.TemplateResponse(request=request, name="stations.html", context=context)


@ui.post("/stations", response_class=HTMLResponse)
def station_create_form(request: Request, code: str = Form(...), name: str = Form(...),
                        mes_station_key: str = Form(...),
                        submitted_csrf: str = Form(..., alias="csrf_token"),
                        db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    try:
        station = create_station(db, StationCreate(code=code, name=name, mes_station_key=mes_station_key))
    except (HTTPException, ValidationError) as exc:
        return templates.TemplateResponse(request=request, name="stations.html",
            context=_station_page_context(request, db, error=_error_message(exc)), status_code=409)
    return RedirectResponse(f"/stations?open_station={station.id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/stations/{station_id}/operations")
def station_operation_create_form(station_id: int, request: Request, name: str = Form(...),
                                  package_size: str = Form(""),
                                  box_qty_per_package: str = Form(""),
                                  submitted_csrf: str = Form(..., alias="csrf_token"),
                                  db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    station = db.get(Station, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail="İstasyon bulunamadı.")
    try:
        create_station_operation(db, station, StationOperationCreate(
            name=name, package_size=package_size or None,
            box_qty_per_package=box_qty_per_package or None,
        ))
    except (HTTPException, ValidationError) as exc:
        error_status = exc.status_code if isinstance(exc, HTTPException) else 422
        return templates.TemplateResponse(request=request, name="stations.html",
            context=_station_page_context(request, db, error=_error_message(exc),
                                          open_station=str(station_id)), status_code=error_status)
    return RedirectResponse(f"/stations?open_station={station_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/stations/{station_id}/operations/{operation_id}/update")
def station_operation_update_form(station_id: int, operation_id: int, request: Request,
                                  name: str = Form(...), active: bool = Form(False),
                                  package_size: str = Form(""),
                                  box_qty_per_package: str = Form(""),
                                  submitted_csrf: str = Form(..., alias="csrf_token"),
                                  db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    operation = db.get(StationOperation, operation_id)
    if operation is None or operation.station_id != station_id:
        raise HTTPException(status_code=404, detail="İstasyona bağlı operasyon bulunamadı.")
    try:
        update_station_operation(db, operation, StationOperationUpdate(
            name=name, active=active, package_size=package_size or None,
            box_qty_per_package=box_qty_per_package or None,
        ))
    except (HTTPException, ValidationError) as exc:
        error_status = exc.status_code if isinstance(exc, HTTPException) else 422
        return templates.TemplateResponse(request=request, name="stations.html",
            context=_station_page_context(request, db, error=_error_message(exc),
                                          open_station=str(station_id)), status_code=error_status)
    return RedirectResponse(f"/stations?open_station={station_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/stations/{station_id}/operations/{operation_id}/delete")
def station_operation_delete_form(station_id: int, operation_id: int, request: Request,
                                  submitted_csrf: str = Form(..., alias="csrf_token"),
                                  db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    operation = db.get(StationOperation, operation_id)
    if operation is None or operation.station_id != station_id:
        raise HTTPException(status_code=404, detail="İstasyona bağlı operasyon bulunamadı.")
    try:
        delete_station_operation(db, operation)
    except HTTPException as exc:
        return templates.TemplateResponse(request=request, name="stations.html",
            context=_station_page_context(request, db, error=_error_message(exc),
                                          open_station=str(station_id)))
    return RedirectResponse(f"/stations?open_station={station_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/stations/{station_id}/update")
def station_update_form(station_id: int, request: Request, name: str = Form(...),
                        mes_station_key: str = Form(...),
                        active: bool = Form(False), submitted_csrf: str = Form(..., alias="csrf_token"),
                        db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    station = db.get(Station, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail="İstasyon bulunamadı.")
    try:
        update_station(db, station, StationUpdate(name=name, mes_station_key=mes_station_key, active=active))
    except HTTPException as exc:
        return templates.TemplateResponse(request=request, name="stations.html",
            context=_station_page_context(request, db, error=_error_message(exc),
                                          open_station=str(station_id)), status_code=exc.status_code)
    return RedirectResponse(f"/stations?open_station={station_id}", status_code=status.HTTP_303_SEE_OTHER)


def _render_routes(request: Request, db: Session, error: str | None = None, status_code: int = 200,
                   edit_route: RouteTemplate | None = None):
    routes = db.scalars(route_query().order_by(RouteTemplate.product_item_id, RouteTemplate.version.desc())).unique().all()
    products = db.scalars(select(Item).where(Item.active.is_(True), Item.item_type == "finished").order_by(Item.code)).all()
    operations = db.scalars(station_operation_query().join(StationOperation.station).where(
        StationOperation.active.is_(True), Station.active.is_(True)
    ).order_by(Station.code, StationOperation.name)).unique().all()
    items = db.scalars(select(Item).where(Item.active.is_(True)).order_by(Item.code)).all()
    next_version = 1
    if edit_route:
        next_version = (db.scalar(select(func.max(RouteTemplate.version)).where(
            RouteTemplate.product_item_id == edit_route.product_item_id)) or 0) + 1
    return templates.TemplateResponse(request=request, name="routes.html", context={
        "routes": routes, "products": products, "operations": operations, "items": items,
        "edit_route": edit_route, "next_version": next_version,
        "csrf_token": csrf_token(request), "error": error,
    }, status_code=status_code)


@ui.get("/routes", response_class=HTMLResponse)
def route_templates_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return _render_routes(request, db)


@ui.get("/routes/{route_id}/edit", response_class=HTMLResponse)
def route_template_edit_page(route_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    route = db.scalars(route_query().where(RouteTemplate.id == route_id)).unique().one_or_none()
    if route is None:
        raise HTTPException(status_code=404, detail="Rota şablonu bulunamadı.")
    return _render_routes(request, db, edit_route=route)


@ui.post("/routes", response_class=HTMLResponse)
def route_template_create_form(request: Request, product_item_id: int = Form(...), version: int = Form(...),
                    seq: list[int] = Form(...), operation_id: list[int] = Form(...),
                    instructions: list[str] = Form(...),
                               step_type: list[str] = Form(...), input_item_id: list[str] = Form(...),
                               output_item_id: list[int] = Form(...),
                               input_qty: list[QuantityInput] = Form(...), output_qty: list[QuantityInput] = Form(...),
                               edit_route_id: int | None = Form(None),
                               active: bool = Form(False),
                               submitted_csrf: str = Form(..., alias="csrf_token"),
                               db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    try:
        field_lengths = {len(seq), len(operation_id), len(instructions), len(step_type),
                         len(input_item_id), len(output_item_id), len(input_qty), len(output_qty)}
        if len(field_lengths) != 1:
            raise ValueError("Rota adımlarındaki alanlar tutarlı değil; sayfayı yenileyip tekrar deneyin.")
        steps = [RouteStepInput(
            seq=seq[index], operation_id=operation_id[index],
            instructions=instructions[index] or None, step_type=step_type[index],
            input_item_id=int(input_item_id[index]) if input_item_id[index].strip() else None,
            output_item_id=output_item_id[index], input_qty=input_qty[index], output_qty=output_qty[index],
        ) for index in range(len(seq))]
        if edit_route_id:
            version = (db.scalar(select(func.max(RouteTemplate.version)).where(
                RouteTemplate.product_item_id == product_item_id)) or 0) + 1
        data = RouteTemplateCreate(product_item_id=product_item_id, version=version, active=active,
                                   steps=steps)
        create_route_template(db, data)
    except (HTTPException, ValidationError, ValueError, TypeError) as exc:
        code = exc.status_code if isinstance(exc, HTTPException) else 422
        edit_route = db.scalars(route_query().where(RouteTemplate.id == edit_route_id)).unique().one_or_none() if edit_route_id else None
        return _render_routes(request, db, _error_message(exc), code, edit_route)
    return RedirectResponse("/routes", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/routes/{route_id}/activate")
def route_template_activate_form(route_id: int, request: Request,
                                submitted_csrf: str = Form(..., alias="csrf_token"),
                                db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    route = db.scalars(route_query().where(RouteTemplate.id == route_id)).unique().one_or_none()
    if route is None:
        raise HTTPException(status_code=404, detail="Rota şablonu bulunamadı.")
    activate_route_template(db, route)
    return RedirectResponse("/routes", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/routes/{route_id}/delete")
def route_template_delete_form(route_id: int, request: Request,
                               submitted_csrf: str = Form(..., alias="csrf_token"),
                               db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    route = db.scalars(route_query().where(RouteTemplate.id == route_id)).unique().one_or_none()
    if route is None:
        raise HTTPException(status_code=404, detail="Rota şablonu bulunamadı.")
    delete_route_template(db, route)
    return RedirectResponse("/routes", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders", response_class=HTMLResponse)
def work_orders_create_form(
    request: Request,
    product_item_id: int = Form(...),
    target_qty: int = Form(...),
    planned_start: str = Form(""),
    planned_end: str = Form(""),
    priority: int = Form(0),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    try:
        references = db.execute(
            select(Bom.id, RouteTemplate.id)
            .join(Item, Item.id == Bom.product_item_id)
            .join(RouteTemplate, RouteTemplate.product_item_id == Item.id)
            .where(Item.id == product_item_id, Item.active.is_(True), Item.item_type == "finished",
                   Bom.active.is_(True), RouteTemplate.active.is_(True))
        ).one_or_none()
        if references is None:
            raise HTTPException(status_code=422, detail="Seçilen mamul için aktif BOM ve etkin ürün rotası gereklidir.")
        bom_id, route_template_id = references
        data = WorkOrderCreate(
            product_item_id=product_item_id,
            bom_id=bom_id,
            route_template_id=route_template_id,
            target_qty=target_qty,
            planned_start=datetime.fromisoformat(planned_start) if planned_start else None,
            planned_end=datetime.fromisoformat(planned_end) if planned_end else None,
            priority=priority,
        )
        create_work_order(db, data, current_actor(request))
    except (HTTPException, ValidationError, ValueError, InvalidOperation) as exc:
        return _render_work_orders(request, db, _error_message(exc), 409, form_values={
            "product_item_id": product_item_id, "target_qty": target_qty, "planned_start": planned_start,
            "planned_end": planned_end, "priority": priority,
        })
    return RedirectResponse("/work-orders", status_code=status.HTTP_303_SEE_OTHER)


@ui.get("/work-orders/{work_order_id}", response_class=HTMLResponse)
def work_order_detail_page(
    work_order_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    order = get_work_order(db, work_order_id)
    return _render_work_order_detail(request, db, order)


@ui.get("/work-orders/{work_order_id}/edit", response_class=HTMLResponse)
def work_order_edit_page(
    work_order_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    order = get_work_order(db, work_order_id)
    if order.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Yalnız DRAFT iş emri düzenlenebilir.")
    products = db.scalars(select(Item).where(Item.active.is_(True), Item.item_type == "finished").order_by(Item.code)).all()
    boms = db.scalars(select(Bom).where(Bom.active.is_(True)).order_by(Bom.product_item_id)).all()
    stations = db.scalars(select(Station).where(Station.active.is_(True)).order_by(Station.code)).all()
    routes = db.scalars(route_query().where(RouteTemplate.product_item_id == order.product_item_id,
                                            RouteTemplate.active.is_(True))).unique().all()
    return templates.TemplateResponse(
        request=request,
        name="work_order_edit.html",
        context={"order": order, "products": products, "boms": boms, "stations": stations, "routes": routes,
                 "csrf_token": csrf_token(request), "error": None,
                 "planned_start_local": _local_datetime_value(order.planned_start),
                 "planned_end_local": _local_datetime_value(order.planned_end)},
    )


@ui.post("/work-orders/{work_order_id}/edit", response_class=HTMLResponse)
def work_order_edit_form(
    work_order_id: int,
    request: Request,
    expected_version: int = Form(...),
    product_item_id: int = Form(...),
    bom_id: int = Form(...),
    operation_id: int | None = Form(None),
    route_template_id: int | None = Form(None),
    target_qty: int = Form(...),
    planned_start: str = Form(""),
    planned_end: str = Form(""),
    priority: int = Form(0),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        data = WorkOrderUpdate(
            expected_version=expected_version,
            product_item_id=product_item_id,
            bom_id=bom_id,
            operation_id=operation_id,
            route_template_id=route_template_id,
            target_qty=target_qty,
            planned_start=datetime.fromisoformat(planned_start) if planned_start else None,
            planned_end=datetime.fromisoformat(planned_end) if planned_end else None,
            priority=priority,
        )
        update_draft_work_order(db, order, data, current_actor(request))
    except (HTTPException, ValidationError, ValueError, InvalidOperation) as exc:
        order = get_work_order(db, work_order_id)
        products = db.scalars(select(Item).where(Item.active.is_(True), Item.item_type == "finished").order_by(Item.code)).all()
        boms = db.scalars(select(Bom).where(Bom.active.is_(True)).order_by(Bom.product_item_id)).all()
        stations = db.scalars(select(Station).where(Station.active.is_(True)).order_by(Station.code)).all()
        routes = db.scalars(route_query().where(RouteTemplate.product_item_id == order.product_item_id,
                                                RouteTemplate.active.is_(True))).unique().all()
        return templates.TemplateResponse(
            request=request,
            name="work_order_edit.html",
            context={"order": order, "products": products, "boms": boms, "stations": stations, "routes": routes,
                     "csrf_token": csrf_token(request), "error": _error_message(exc),
                     "planned_start_local": planned_start,
                     "planned_end_local": planned_end},
            status_code=409,
        )
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/plan", response_class=HTMLResponse)
def work_order_plan_form(
    work_order_id: int,
    request: Request,
    expected_version: int = Form(...),
    reason: str = Form("Planlandı"),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        plan_work_order(
            db, order,
            WorkOrderPlanRequest(expected_version=expected_version, reason=reason),
            current_actor(request),
        )
    except (HTTPException, ValidationError) as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/cancel", response_class=HTMLResponse)
def work_order_cancel_form(
    work_order_id: int,
    request: Request,
    expected_version: int = Form(...),
    reason: str = Form(...),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        if order.status in {"RELEASED", "IN_PROGRESS", "PAUSED"}:
            request_close(db, order, expected_version, current_actor(request), "CANCELLED", reason)
        else:
            cancel_work_order(
                db, order,
                WorkOrderCancelRequest(expected_version=expected_version, reason=reason),
                current_actor(request),
            )
    except (HTTPException, ValidationError) as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/work-orders/{work_order_id}/force-cancel")
def work_order_force_cancel_form(work_order_id: int, request: Request,
                                 expected_version: int = Form(...), reason: str = Form(...),
                                 submitted_csrf: str = Form(..., alias="csrf_token"),
                                 db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    order = get_work_order(db, work_order_id)
    try:
        data = WorkOrderCancelRequest(expected_version=expected_version, reason=reason)
        force_cancel_work_order(db, order, data, current_actor(request))
    except (HTTPException, ValidationError) as exc:
        order = get_work_order(db, work_order_id)
        return _render_work_order_detail(request, db, order, _error_message(exc), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse(f"/work-orders/{work_order_id}", status_code=status.HTTP_303_SEE_OTHER)


@ui.get("/items", response_class=HTMLResponse)
def items_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return _render_items(request, db)


@ui.post("/items", response_class=HTMLResponse)
def items_create_form(
    request: Request,
    code: str = Form(...),
    name: str = Form(...),
    uom: str = Form(...),
    item_type: str = Form(...),
    package_size: str = Form(""),
    package_box_item_id: str = Form(""),
    minimum_stock: str = Form(""),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    try:
        create_item(db, ItemCreate(
            code=code, name=name, uom=uom, item_type=item_type,
            package_size=package_size or None,
            package_box_item_id=package_box_item_id or None,
            minimum_stock=minimum_stock or None,
        ))
    except (HTTPException, ValidationError) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return _render_items(request, db, str(message), 409)
    return RedirectResponse("/items", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/items/{item_id}/update")
def items_update_form(
    item_id: int,
    request: Request,
    code: str = Form(...),
    name: str = Form(...),
    uom: str = Form(...),
    item_type: str = Form(...),
    active: bool = Form(False),
    package_size: str = Form(""),
    package_box_item_id: str = Form(""),
    minimum_stock: str = Form(""),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    try:
        update_item(db, item, ItemUpdate(
            code=code, name=name, uom=uom, item_type=item_type, active=active,
            package_size=package_size or None,
            package_box_item_id=package_box_item_id or None,
            minimum_stock=minimum_stock or None,
        ))
    except (HTTPException, ValidationError) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return _render_items(request, db, str(message), 409)
    return RedirectResponse("/items", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/items/{item_id}/delete")
def items_delete_form(
    item_id: int,
    request: Request,
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    try:
        delete_item(db, item)
    except HTTPException as exc:
        return _render_items(request, db, str(exc.detail), exc.status_code)
    return RedirectResponse("/items", status_code=status.HTTP_303_SEE_OTHER)


@ui.get("/boms", response_class=HTMLResponse)
def boms_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return _render_boms(request, db)


@ui.post("/boms/{bom_id}/active")
def bom_active_form(bom_id: int, request: Request, active: bool = Form(...),
                    submitted_csrf: str = Form(..., alias="csrf_token"), db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    update_bom(db, bom, BomUpdate(active=active), current_actor(request))
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms", response_class=HTMLResponse)
def boms_create_form(
    request: Request,
    product_item_id: int = Form(...),
    version: int = Form(...),
    component_item_id: int = Form(...),
    qty_per_unit: QuantityInput = Form(...),
    operation_seq: str = Form(""),
    active: bool = Form(False),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    try:
        line = BomLineInput(component_item_id=component_item_id, qty_per_unit=qty_per_unit,
                            operation_seq=_form_operation_seq(operation_seq))
        create_bom(db, BomCreate(product_item_id=product_item_id, version=version, active=active, lines=[line]),
                   current_actor(request))
    except (HTTPException, ValidationError, ValueError, InvalidOperation) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return _render_boms(request, db, str(message), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms/{bom_id}/lines", response_class=HTMLResponse)
def bom_line_add_form(
    bom_id: int, request: Request, component_item_id: int = Form(...), qty_per_unit: QuantityInput = Form(...),
    operation_seq: str = Form(""), parent_line_id: int | None = Form(None),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    try:
        add_bom_line(db, bom, component_item_id, qty_per_unit, _form_operation_seq(operation_seq),
                     current_actor(request), parent_line_id=parent_line_id)
    except (HTTPException, ValidationError, ValueError) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return _render_boms(request, db, str(message), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms/{bom_id}/lines/{line_id}", response_class=HTMLResponse)
def bom_line_update_form(
    bom_id: int, line_id: int, request: Request, qty_per_unit: QuantityInput = Form(...),
    operation_seq: str = Form(""), parent_line_id: int | None = Form(None),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    bom, line = db.get(Bom, bom_id), db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    try:
        update_bom_line(db, bom, line, qty_per_unit, _form_operation_seq(operation_seq),
                        current_actor(request), parent_line_id=parent_line_id)
    except (HTTPException, ValidationError, ValueError) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return _render_boms(request, db, str(message), exc.status_code if isinstance(exc, HTTPException) else 422)
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms/{bom_id}/lines/{line_id}/delete")
def bom_line_delete_form(bom_id: int, line_id: int, request: Request,
                         submitted_csrf: str = Form(..., alias="csrf_token"), db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    bom, line = db.get(Bom, bom_id), db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    delete_bom_line(db, bom, line, current_actor(request))
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms/{bom_id}/lines/{line_id}/move")
def bom_line_move_form(bom_id: int, line_id: int, request: Request, direction: int = Form(...),
                       submitted_csrf: str = Form(..., alias="csrf_token"), db: Session = Depends(get_db)):
    validate_csrf(request, submitted_csrf)
    if direction not in (-1, 1):
        raise HTTPException(status_code=422, detail="Sıralama yönü -1 veya 1 olmalıdır.")
    bom, line = db.get(Bom, bom_id), db.get(BomLine, line_id)
    if bom is None or line is None or line.bom_id != bom_id:
        raise HTTPException(status_code=404, detail="BOM bileşen satırı bulunamadı.")
    move_bom_line(db, bom, line, direction, current_actor(request))
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.post("/boms/{bom_id}/delete")
def bom_delete_form(
    bom_id: int,
    request: Request,
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    bom = db.get(Bom, bom_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="BOM bulunamadı.")
    try:
        delete_bom(db, bom, current_actor(request))
    except HTTPException as exc:
        return _render_boms(request, db, str(exc.detail), exc.status_code)
    return RedirectResponse("/boms", status_code=status.HTTP_303_SEE_OTHER)


@ui.get("/stock", response_class=HTMLResponse)
def stock_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    items = db.scalars(select(Item).options(joinedload(Item.stock_balance)).order_by(Item.code)).all()
    movements = db.scalars(
        select(StockMove).options(joinedload(StockMove.item)).order_by(StockMove.created_at.desc(), StockMove.id.desc()).limit(100)
    ).unique().all()
    return templates.TemplateResponse(
        request=request,
        name="stock.html",
        context={"items": items, "active_items": [item for item in items if item.active],
                 "movements": movements, "csrf_token": csrf_token(request), "error": None},
    )


@ui.post("/stock/movements", response_class=HTMLResponse)
def stock_move_form(
    request: Request,
    item_id: int = Form(...),
    move_type: str = Form(...),
    quantity: str = Form(...),
    reason: str = Form(""),
    submitted_csrf: str = Form(..., alias="csrf_token"),
    db: Session = Depends(get_db),
):
    validate_csrf(request, submitted_csrf)
    try:
        move_stock(
            db,
            StockMovementCreate(
                item_id=item_id,
                move_type=move_type,
                quantity=parse_quantity(quantity),
                reason=reason or None,
            ),
        )
    except (HTTPException, ValidationError, InvalidOperation) as exc:
        message = exc.detail if isinstance(exc, HTTPException) else str(exc)
        items = db.scalars(select(Item).options(joinedload(Item.stock_balance)).order_by(Item.code)).all()
        movements = db.scalars(select(StockMove).options(joinedload(StockMove.item)).order_by(StockMove.created_at.desc(), StockMove.id.desc()).limit(100)).unique().all()
        return templates.TemplateResponse(
            request=request,
            name="stock.html",
            context={"items": items, "active_items": [item for item in items if item.active],
                     "movements": movements, "csrf_token": csrf_token(request), "error": str(message)},
            status_code=409,
        )
    return RedirectResponse("/stock", status_code=status.HTTP_303_SEE_OTHER)

