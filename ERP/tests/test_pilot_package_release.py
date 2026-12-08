import json
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from erp_production import pilot_route
from erp_production.db import Base
from erp_production.models import Bom, BomLine, Item, Station, StockBalance, WorkOrder, WorkOrderOperation
from erp_production.work_orders import get_work_order


@pytest.fixture
def yellow_package(tmp_path):
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        def item(code, item_type, on_hand, **metadata):
            row = Item(code=code, name=code, item_type=item_type, uom="adet", active=True, **metadata)
            db.add(row)
            db.flush()
            db.add(StockBalance(item_id=row.id, on_hand=Decimal(on_hand)))
            return row

        roll = item("RULO-S", "raw", 90)
        roll.uom = "rulo"
        tape = item("KB-S", "semi", 0)
        blank = item("KUTU-STD", "raw", 90)
        carton = item("P003", "semi", 0)
        wrap = item("AMB", "semi", 30)
        sku = item("PKT-B-SARI", "finished", 0, package_size="P3", box_equivalent=3,
                   package_box_item_id=carton.id, minimum_stock=0)
        bom = Bom(product_item_id=sku.id, version=2, active=True)
        db.add(bom)
        db.flush()
        carton_line = BomLine(bom_id=bom.id, component_item_id=carton.id, qty_per_unit=3, operation_seq=40)
        db.add(carton_line)
        db.flush()
        tape_line = BomLine(bom_id=bom.id, component_item_id=tape.id, qty_per_unit=2, operation_seq=10,
                            parent_line_id=carton_line.id)
        db.add(tape_line)
        db.flush()
        db.add_all([
            BomLine(bom_id=bom.id, component_item_id=blank.id, qty_per_unit=1, parent_line_id=carton_line.id),
            BomLine(bom_id=bom.id, component_item_id=roll.id, qty_per_unit=Decimal("0.5"),
                    parent_line_id=tape_line.id),
            BomLine(bom_id=bom.id, component_item_id=wrap.id, qty_per_unit=1),
        ])
        stations = [Station(code=code.upper() + "-01", name=code, mes_station_key=code)
                    for code in ("giyotin", "bantlama", "konveyor", "paketleme")]
        db.add_all(stations)
        db.flush()
        order = WorkOrder(wo_no="WO-PREVIEW-YELLOW", mes_job_id="ERP-PREVIEW-YELLOW",
                          product_item_id=sku.id, bom_id=bom.id, station_id=stations[0].id,
                          target_qty=30, status="PLANNED")
        db.add(order)
        db.flush()
        for index, (station, source, output, input_qty, target) in enumerate(zip(
            stations, (roll, tape, carton, carton), (tape, carton, carton, sku),
            ("0.5", "2", "1", "3"), (180, 90, 90, 30), strict=True
        ), 1):
            package_metadata = {"package_size": "P3", "box_qty_per_package": 3} if index == 4 else {}
            db.add(WorkOrderOperation(
                work_order_id=order.id, seq=index * 10, station_id=station.id, operation_name=station.name,
                step_type="PASS_THROUGH" if index == 3 else "TRANSFORM",
                input_item_id=source.id, output_item_id=output.id, input_qty=Decimal(input_qty), output_qty=1,
                input_qty_per_output=Decimal(input_qty), target_qty=target, mes_job_id=f"ERP-PREVIEW-{index}",
                **package_metadata,
            ))
        db.commit()
        catalog = tmp_path / "catalog.json"
        catalog.write_text(json.dumps({
            "work_centers": {station.code: station.mes_station_key for station in stations},
            "products": {"PKT-B-SARI": {"color": "yellow", "boxes_per_package": 3,
                "packaging_material_item_codes": ["AMB"],
                "outputs": dict(zip(pilot_route.PILOT_STATIONS, ("KB-S", "P003", "P003", "PKT-B-SARI"), strict=True)),
            }},
        }), encoding="utf-8")
        settings = replace(pilot_route.settings, environment="development", mes_gateway_mode="http",
                           mes_pilot_catalog_path=str(catalog))
        yield db, get_work_order(db, order.id), settings, (roll, tape, blank, carton, wrap)
    engine.dispose()


@pytest.mark.parametrize("explicit_operations", [False, True])
def test_package_release_uses_nested_bom_and_route_targets(yellow_package, monkeypatch, explicit_operations):
    db, order, settings, (roll, tape, blank, carton, wrap) = yellow_package
    if explicit_operations:
        lines = {line.component_item_id: line for line in order.bom.lines}
        lines[carton.id].operation_seq = 20
        lines[wrap.id].operation_seq = 40
    monkeypatch.setattr(pilot_route, "settings", settings)
    payload, materials = pilot_route.compile_pilot_route(db, order)
    assert [row["target_qty"] for row in payload["operations"]] == [180, 90, 90, 30]
    per_output = {seq: {int(item): Decimal(rate) for item, (rate, _) in rows.items()}
                  for seq, rows in materials.items()}
    assert per_output == {
        "10": {roll.id: Decimal("0.5")},
        "20": {tape.id: Decimal("2"), blank.id: Decimal("1")},
        "40": {carton.id: Decimal("3"), wrap.id: Decimal("1")},
    }
