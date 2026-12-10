from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from erp_production.db import Base
from erp_production.inventory import add_bom_line, create_bom
from erp_production.models import Item, StockBalance, Station, StationOperation, WorkOrder
from erp_production.routes import _render_boms, _render_work_order_detail, get_bom_tree, work_orders_create_form
from erp_production.routing import create_route_template, release_operation
from erp_production.schemas import (
    BomCreate, BomLineInput, RouteStepInput, RouteTemplateCreate, WorkOrderCreate, WorkOrderPlanRequest,
)
from erp_production.work_orders import create_work_order, plan_work_order, work_order_material_tree


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def add_item(db: Session, code: str, item_type: str) -> Item:
    item = Item(code=code, name=code, uom="adet", item_type=item_type, active=True)
    db.add(item)
    db.flush()
    db.add(StockBalance(item_id=item.id, on_hand=Decimal("100")))
    db.flush()
    return item


def sample_tree(db: Session, *, bom_output_qty: str = "2", raw_per_semi: str = "0.15",
                with_route: bool = True, suffix: str = "WARN"):
    product = add_item(db, f"FG-{suffix}", "finished")
    semi = add_item(db, f"SF-{suffix}", "semi")
    raw = add_item(db, f"RM-{suffix}", "raw")
    bom = create_bom(db, BomCreate(
        product_item_id=product.id, version=1, active=True,
        lines=[BomLineInput(component_item_id=semi.id, qty_per_unit=Decimal(bom_output_qty), operation_seq=10)],
    ), "tester")
    parent = bom.lines[0]
    add_bom_line(db, bom, raw.id, Decimal(raw_per_semi), None, "tester", parent_line_id=parent.id)
    cut_station = Station(code=f"ST-{suffix}-CUT", name="Giyotin", mes_station_key=f"st-{suffix.lower()}-cut")
    pack_station = Station(code=f"ST-{suffix}-PACK", name="Bantlama", mes_station_key=f"st-{suffix.lower()}-pack")
    db.add_all([cut_station, pack_station])
    db.flush()
    route = None
    if with_route:
        cut = StationOperation(station_id=cut_station.id, name=f"Kesim {suffix}")
        pack = StationOperation(station_id=pack_station.id, name=f"Paketleme {suffix}")
        db.add_all([cut, pack])
        db.flush()
        route = create_route_template(db, RouteTemplateCreate(
            product_item_id=product.id, version=1, active=True, steps=[
                RouteStepInput(seq=10, operation_id=cut.id,
                               input_item_id=raw.id, output_item_id=semi.id,
                               input_qty=Decimal("0.1"), output_qty=Decimal("1")),
                RouteStepInput(seq=20, operation_id=pack.id,
                               input_item_id=semi.id, output_item_id=product.id,
                               input_qty=Decimal("3"), output_qty=Decimal("1")),
            ],
        ))
    db.refresh(bom)
    return {"bom": bom, "product": product, "semi": semi, "raw": raw, "route": route,
            "cut_station": cut_station, "pack_station": pack_station}


def test_bom_tree_api_has_recursive_children_and_operation_warnings(db: Session) -> None:
    sample = sample_tree(db)

    tree = get_bom_tree(sample["bom"].id, db)

    root = tree["groups"][0]["components"][0]
    assert root["line_id"] > 0
    assert root["produced"] is True
    assert root["effective_qty_per_unit"] == Decimal("2.0000")
    assert root["children"][0]["code"] == sample["raw"].code
    assert root["children"][0]["consumption_seq"] == 10
    assert len(tree["warnings"]) == 1
    assert tree["warnings"][0]["line_id"] == root["line_id"]
    assert tree["warnings"][0]["kind"] == "output_ratio"


def test_work_order_form_uses_selected_products_active_bom_and_route(db: Session) -> None:
    sample_tree(db, suffix="FIRST")
    sample = sample_tree(db, suffix="SELECTED")
    product = sample["product"]
    bom = create_bom(db, BomCreate(
        product_item_id=product.id, version=2, active=True,
        lines=[BomLineInput(component_item_id=sample["raw"].id, qty_per_unit=Decimal("0.3"))],
    ), "tester")
    route = create_route_template(db, RouteTemplateCreate(
        product_item_id=product.id, version=2, active=True,
        steps=[RouteStepInput(seq=10, operation_id=sample["route"].steps[0].operation_id,
                              input_item_id=sample["raw"].id, output_item_id=product.id,
                              input_qty=Decimal("0.3"), output_qty=Decimal("1"))],
    ))
    request = Request({"type": "http", "method": "POST", "path": "/work-orders", "headers": [],
                       "session": {"csrf_token": "test-token"}})

    response = work_orders_create_form(request, product_item_id=product.id, target_qty=4, planned_start="",
                                      planned_end="", priority=0, submitted_csrf="test-token", db=db)

    assert response.status_code == 303
    order = db.scalars(select(WorkOrder)).one()
    assert order.product_item_id == product.id
    assert order.bom_id == bom.id
    assert [operation.route_template_step_id for operation in order.operations] == [route.steps[0].id]


def test_bom_route_warnings_respect_tolerance_and_absent_route(db: Session) -> None:
    matching = sample_tree(db, bom_output_qty="3.0001", raw_per_semi="0.1")
    assert get_bom_tree(matching["bom"].id, db)["warnings"] == []

    missing_route = sample_tree(db, with_route=False, suffix="NO-ROUTE")
    assert get_bom_tree(missing_route["bom"].id, db)["warnings"] == []


def test_bom_tree_warns_for_leaf_input_ratio_and_unproduced_component(db: Session) -> None:
    sample = sample_tree(db, bom_output_qty="3", raw_per_semi="0.2")
    unproduced = add_item(db, "SF-NO-ROUTE-OUTPUT", "semi")
    extra_raw = add_item(db, "RM-UNPRODUCED", "raw")
    extra_parent_bom = add_bom_line(db, sample["bom"], unproduced.id, Decimal("1"), 30, "tester")
    extra_parent = next(line for line in extra_parent_bom.lines if line.component_item_id == unproduced.id)
    add_bom_line(db, sample["bom"], extra_raw.id, Decimal("1"), None, "tester",
                 parent_line_id=extra_parent.id)

    tree = get_bom_tree(sample["bom"].id, db)

    assert {warning["kind"] for warning in tree["warnings"]} == {"input_ratio", "unproduced"}
    assert any(warning["item_id"] == sample["raw"].id for warning in tree["warnings"])
    assert any(warning["item_id"] == unproduced.id for warning in tree["warnings"])


def test_route_ratio_warning_does_not_block_draft_planning(db: Session) -> None:
    sample = sample_tree(db)
    order = create_work_order(db, WorkOrderCreate(
        product_item_id=sample["product"].id, bom_id=sample["bom"].id,
        route_template_id=sample["route"].id, target_qty=1,
    ), "tester")

    planned = plan_work_order(db, order, WorkOrderPlanRequest(expected_version=order.version), "tester")

    assert planned.status == "PLANNED"


def test_operation_release_checks_effective_nested_consumption(db: Session) -> None:
    sample = sample_tree(db, bom_output_qty="3", raw_per_semi="0.2")
    order = create_work_order(db, WorkOrderCreate(
        product_item_id=sample["product"].id, bom_id=sample["bom"].id,
        route_template_id=sample["route"].id, target_qty=1,
    ), "tester")
    planned = plan_work_order(db, order, WorkOrderPlanRequest(expected_version=order.version), "tester")
    first_operation = min(planned.operations, key=lambda operation: operation.seq)
    sample["raw"].stock_balance.on_hand = Decimal("0.5")
    db.commit()

    with pytest.raises(HTTPException, match="yeterli stok"):
        release_operation(db, first_operation.id, first_operation.version, "tester")


def test_work_order_material_tree_shows_recursive_need_and_ignores_produced_shortage(db: Session) -> None:
    sample = sample_tree(db)
    order = create_work_order(db, WorkOrderCreate(
        product_item_id=sample["product"].id, bom_id=sample["bom"].id,
        route_template_id=sample["route"].id, target_qty=4,
    ), "tester")
    sample["semi"].stock_balance.on_hand = Decimal("0")
    sample["raw"].stock_balance.on_hand = Decimal("0.5")
    db.commit()

    tree = work_order_material_tree(db, order)

    assert len(tree) == 1
    assert tree[0]["produced"] is True
    assert tree[0]["required_qty"] == Decimal("8.0000")
    assert tree[0]["shortage_qty"] == Decimal("0")
    assert tree[0]["children"][0]["required_qty"] == Decimal("1.2000")
    assert tree[0]["children"][0]["shortage_qty"] == Decimal("0.7000")


def test_bom_and_work_order_pages_render_nested_material_tree(db: Session) -> None:
    sample = sample_tree(db)
    order = create_work_order(db, WorkOrderCreate(
        product_item_id=sample["product"].id, bom_id=sample["bom"].id,
        route_template_id=sample["route"].id, target_qty=4,
    ), "tester")
    request = Request({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": "/", "raw_path": b"/",
        "query_string": b"", "headers": [], "client": ("test", 1),
        "server": ("test", 80), "session": {},
    })

    bom_html = _render_boms(request, db).body.decode()
    order_html = _render_work_order_detail(request, db, order).body.decode()

    assert "RM-WARN" in bom_html and "SF-WARN" in bom_html
    assert 'name="parent_line_id"' in bom_html
    assert "Üretilen" in bom_html and "BOM miktarı" in bom_html
    assert "Malzeme ihtiyaç ağacı" in order_html
    assert "Gerekli" in order_html and "Mevcut" in order_html and "Eksik" in order_html
    assert "RM-WARN" in order_html and "SF-WARN" in order_html
    assert "BOM miktarı" in order_html
