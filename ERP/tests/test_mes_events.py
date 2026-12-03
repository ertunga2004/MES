from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from erp_production.db import Base
from erp_production.inventory import add_bom_line, create_bom
from erp_production.mes_events import process_event
from erp_production.models import (
    Bom, Item, MesInbox, Station, StockBalance, StockMove, WorkOrder, WorkOrderOperation,
)
from erp_production.schemas import BomCreate, BomLineInput, MesEvent
from erp_production.work_orders import material_check


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def add_item(db: Session, code: str, item_type: str, on_hand: str = "10") -> Item:
    item = Item(code=code, name=code, uom="adet", item_type=item_type, active=True)
    db.add(item)
    db.flush()
    db.add(StockBalance(item_id=item.id, on_hand=Decimal(on_hand)))
    db.flush()
    return item


def make_nested_order(db: Session) -> dict:
    product = add_item(db, "FG-MAVIKUTU", "finished", "0")
    band = add_item(db, "SF-KESILMIS-BANT", "semi", "0")
    pack = add_item(db, "SF-BANT-PAKET", "semi", "0")
    roll = add_item(db, "RM-MAVI-RULO", "raw", "10")
    box = add_item(db, "RM-BOS-KUTU", "raw", "10")
    bom = create_bom(db, BomCreate(
        product_item_id=product.id,
        version=1,
        active=True,
        lines=[
            BomLineInput(component_item_id=band.id, qty_per_unit=Decimal("2"), operation_seq=10),
            BomLineInput(component_item_id=box.id, qty_per_unit=Decimal("1"), operation_seq=20),
        ],
    ), "tester")
    band_line = next(line for line in bom.lines if line.component_item_id == band.id)
    add_bom_line(db, bom, roll.id, Decimal("0.05"), None, "tester", parent_line_id=band_line.id)
    add_bom_line(db, bom, pack.id, Decimal("1"), 10, "tester", parent_line_id=band_line.id)
    refreshed = db.scalars(select(Bom).where(Bom.id == bom.id)).one()
    pack_line = next(line for line in refreshed.lines if line.component_item_id == pack.id)
    add_bom_line(db, refreshed, roll.id, Decimal("0.05"), None, "tester", parent_line_id=pack_line.id)
    db.refresh(bom)

    cut_station = Station(code="CUT-MAVI", name="Giyotin", mes_station_key="cut-mavi")
    pack_station = Station(code="PACK-MAVI", name="Bantlama", mes_station_key="pack-mavi")
    db.add_all([cut_station, pack_station])
    db.flush()
    order = WorkOrder(
        wo_no="WO-MAVI-001", mes_job_id="JOB-MAVI-001", product_item_id=product.id,
        bom_id=bom.id, station_id=cut_station.id, target_qty=10, completed_qty=0,
        status="IN_PROGRESS", mes_sync_status="PENDING",
    )
    db.add(order)
    db.flush()
    cut = WorkOrderOperation(
        work_order_id=order.id, seq=10, station_id=cut_station.id, operation_name="Giyotin",
        step_type="TRANSFORM", input_item_id=roll.id, output_item_id=band.id,
        input_qty_per_output=Decimal("0.1"), input_qty=Decimal("0.1"), output_qty=Decimal("1"),
        mes_job_id="JOB-MAVI-CUT", target_qty=20, status="RELEASED", mes_sync_status="PENDING",
    )
    packaging = WorkOrderOperation(
        work_order_id=order.id, seq=20, station_id=pack_station.id, operation_name="Bantlama",
        step_type="TRANSFORM", input_item_id=band.id, output_item_id=product.id,
        input_qty_per_output=Decimal("2"), input_qty=Decimal("2"), output_qty=Decimal("1"),
        mes_job_id="JOB-MAVI-PACK", target_qty=10, status="RELEASED", mes_sync_status="PENDING",
    )
    db.add_all([cut, packaging])
    db.commit()
    db.refresh(order)
    return {
        "order": order, "bom": bom, "product": product, "band": band, "pack": pack,
        "roll": roll, "box": box, "cut": cut, "packaging": packaging,
    }


def event_for(operation: WorkOrderOperation, order: WorkOrder, total: int, source_id: str,
              event_type: str = "PROGRESS") -> MesEvent:
    return MesEvent(
        contract_version="2", source_event_id=source_id, mes_job_id=operation.mes_job_id,
        work_order_no=order.wo_no, operation_seq=operation.seq, work_center_code=operation.station.code,
        event_type=event_type, occurred_at_utc=datetime.now(timezone.utc),
        payload={"completed_qty_total": total},
    )


def test_material_check_explodes_nested_leaves_and_counts_route_input_once(db: Session) -> None:
    sample = make_nested_order(db)

    rows = material_check(db, sample["order"])

    assert [row.item_id for row in rows] == [sample["roll"].id]
    assert rows[0].required_qty == Decimal("2.0000")
    assert rows[0].depth == 2
    assert rows[0].operation_seq == 10
    assert rows[0].parent_item_id is None  # The same roll appears under two branches.
    assert rows[0].produced is False


def test_nested_mes_events_consume_once_and_duplicate_event_is_idempotent(db: Session) -> None:
    sample = make_nested_order(db)
    order, cut, packaging = sample["order"], sample["cut"], sample["packaging"]
    cut_event = event_for(cut, order, 20, "EVT-MAVI-CUT")
    pack_event = event_for(packaging, order, 10, "EVT-MAVI-PACK", "TARGET_REACHED")

    assert process_event(db, cut_event).result == "PROCESSED"
    assert process_event(db, cut_event).result == "DUPLICATE"
    assert process_event(db, pack_event).result == "PROCESSED"

    db.refresh(sample["order"])
    balances = {item.id: db.get(StockBalance, item.id).on_hand for item in
                (sample["roll"], sample["band"], sample["box"], sample["product"])}
    assert balances == {
        sample["roll"].id: Decimal("8.0000"),
        sample["band"].id: Decimal("0.0000"),
        sample["box"].id: Decimal("0.0000"),
        sample["product"].id: Decimal("10.0000"),
    }

    moves = db.scalars(select(StockMove).order_by(StockMove.id)).all()
    roll_issues = [move for move in moves if move.item_id == sample["roll"].id and move.move_type == "ISSUE"]
    assert len(roll_issues) == 1
    assert roll_issues[0].qty == Decimal("-2.0000")
    assert len([move for move in moves if move.item_id == sample["band"].id and move.move_type == "RECEIPT"]) == 1
    assert len([move for move in moves if move.item_id == sample["band"].id and move.move_type == "ISSUE"]) == 1
    assert len([move for move in moves if move.item_id == sample["box"].id and move.move_type == "ISSUE"]) == 1
    assert len([move for move in moves if move.item_id == sample["product"].id and move.move_type == "RECEIPT"]) == 1
    assert db.scalar(select(MesInbox).where(MesInbox.source_event_id == "EVT-MAVI-CUT")).result == "PROCESSED"


def test_single_level_legacy_bom_event_consumption_remains_unchanged(db: Session) -> None:
    product = add_item(db, "FG-LEGACY-EVENT", "finished", "0")
    raw = add_item(db, "RM-LEGACY-EVENT", "raw", "10")
    bom = create_bom(db, BomCreate(
        product_item_id=product.id, version=1, active=True,
        lines=[BomLineInput(component_item_id=raw.id, qty_per_unit=Decimal("1.5"))],
    ), "tester")
    station = Station(code="ST-LEGACY-EVENT", name="Montaj", mes_station_key="st-legacy-event")
    db.add(station)
    db.flush()
    order = WorkOrder(
        wo_no="WO-LEGACY-EVENT", mes_job_id="JOB-LEGACY-EVENT", product_item_id=product.id,
        bom_id=bom.id, station_id=station.id, target_qty=2, status="IN_PROGRESS",
    )
    db.add(order)
    db.flush()
    operation = WorkOrderOperation(
        work_order_id=order.id, seq=10, station_id=station.id, operation_name="Montaj",
        step_type="TRANSFORM", input_item_id=None, output_item_id=product.id,
        input_qty_per_output=Decimal("1"), input_qty=Decimal("1"), output_qty=Decimal("1"),
        mes_job_id="JOB-LEGACY-EVENT-OP", target_qty=2, status="RELEASED", mes_sync_status="PENDING",
    )
    db.add(operation)
    db.commit()
    db.refresh(order)

    result = process_event(db, event_for(operation, order, 2, "EVT-LEGACY-EVENT", "TARGET_REACHED"))

    assert result.result == "PROCESSED"
    assert db.get(StockBalance, raw.id).on_hand == Decimal("7.0000")
    assert db.get(StockBalance, product.id).on_hand == Decimal("2.0000")
