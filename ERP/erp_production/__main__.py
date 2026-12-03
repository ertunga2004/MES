"""Command line entry point: run the local server or create a database backup."""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import uvicorn

from erp_production.config import settings


def create_backup() -> Path:
    settings.validate()
    settings.data_directory.mkdir(parents=True, exist_ok=True)
    backup_directory = settings.data_directory / "backups"
    backup_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    target_path = backup_directory / f"erp-{timestamp}.sqlite3"
    with sqlite3.connect(settings.database_path) as source:
        with sqlite3.connect(target_path) as target:
            source.backup(target)
    return target_path


def seed_demo_data() -> None:
    if settings.environment != "test":
        raise RuntimeError("Demo seed yalnız ERP_ENVIRONMENT=test ortamında çalışır.")
    if settings.mes_gateway_mode != "mock":
        raise RuntimeError("Demo seed yalnız ERP_MES_GATEWAY=mock ortamında çalışır.")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import select

    from erp_production.db import SessionLocal
    from erp_production.inventory import add_bom_line, create_bom
    from erp_production.models import (
        Bom, BomLine, Item, RouteTemplate, Station, StationOperation, StockBalance, WorkOrder, WorkOrderEvent,
    )
    from erp_production.routing import create_route_template, snapshot_operations
    from erp_production.schemas import BomCreate, BomLineInput, RouteStepInput, RouteTemplateCreate

    migration = Config(str(settings.data_directory.parent / "alembic.ini"))
    project_alembic = settings.data_directory.parent / "alembic.ini"
    if not project_alembic.exists():
        from erp_production.config import PROJECT_ROOT
        migration = Config(str(PROJECT_ROOT / "alembic.ini"))
    migration.attributes["database_url"] = settings.database_url
    command.upgrade(migration, "head")

    with SessionLocal() as db:
        def item(code: str, name: str, uom: str, item_type: str, opening_stock: str) -> Item:
            row = db.scalar(select(Item).where(Item.code == code))
            if row is None:
                row = Item(code=code, name=name, uom=uom, item_type=item_type, active=True)
                db.add(row)
                db.flush()
            if db.get(StockBalance, row.id) is None:
                db.add(StockBalance(item_id=row.id, on_hand=Decimal(opening_stock)))
                db.flush()
            return row

        finished = item("FG-MAVI-KUTU", "Mavi Kutu", "adet", "finished", "0")
        band = item("SF-KESILMIS-MAVI-BANT", "Kesilmiş Mavi Bant", "bant", "semi", "0")
        roll = item("RM-MAVI-BANT-RULOSU", "Mavi Bant Rulosu", "rulo", "raw", "20")
        empty_box = item("RM-BOS-KUTU", "Boş Kutu", "adet", "raw", "100")
        cut_station = db.scalar(select(Station).where(Station.code == "GIYOTIN-01"))
        pack_station = db.scalar(select(Station).where(Station.code == "BANTLAMA-01"))
        if cut_station is None or pack_station is None:
            raise RuntimeError("Demo için GIYOTIN-01 ve BANTLAMA-01 istasyonları bulunmalıdır.")

        def operation(station: Station, name: str) -> StationOperation:
            row = db.scalar(select(StationOperation).where(StationOperation.name == name))
            if row is not None and row.station_id != station.id:
                raise RuntimeError(f"{name} operasyonu başka bir istasyona bağlı.")
            if row is None:
                row = StationOperation(station_id=station.id, name=name, active=True)
                db.add(row)
                db.flush()
            elif not row.active:
                row.active = True
                db.flush()
            return row

        cut_operation = operation(cut_station, "Giyotin")
        pack_operation = operation(pack_station, "Bantlama")

        bom = db.scalar(select(Bom).where(Bom.product_item_id == finished.id, Bom.version == 1))
        if bom is None:
            bom = create_bom(db, BomCreate(
                product_item_id=finished.id,
                version=1,
                active=True,
                lines=[
                    BomLineInput(component_item_id=band.id, qty_per_unit=Decimal("2"), operation_seq=10),
                    BomLineInput(component_item_id=empty_box.id, qty_per_unit=Decimal("1"), operation_seq=20),
                ],
            ), "seed-demo")
        band_line = db.scalar(select(BomLine).where(
            BomLine.bom_id == bom.id, BomLine.component_item_id == band.id,
        ))
        if band_line is None:
            raise RuntimeError("Mavi Kutu BOM'unda Kesilmiş Mavi Bant satırı bulunamadı.")
        roll_line = db.scalar(select(BomLine.id).where(
            BomLine.bom_id == bom.id, BomLine.parent_line_id == band_line.id,
            BomLine.component_item_id == roll.id,
        ))
        if roll_line is None:
            add_bom_line(db, bom, roll.id, Decimal("0.1"), None, "seed-demo", parent_line_id=band_line.id)

        route = db.scalar(select(RouteTemplate).where(
            RouteTemplate.product_item_id == finished.id, RouteTemplate.version == 1,
        ))
        if route is None:
            route = create_route_template(db, RouteTemplateCreate(
                product_item_id=finished.id,
                version=1,
                active=True,
                steps=[
                    RouteStepInput(
                        seq=10, operation_id=cut_operation.id,
                        instructions="Her 1 bant için 0,1 rulo kullanın.",
                        input_item_id=roll.id, output_item_id=band.id,
                        input_qty=Decimal("0.1"), output_qty=Decimal("1"),
                    ),
                    RouteStepInput(
                        seq=20, operation_id=pack_operation.id,
                        instructions="2 kesilmiş bandı 1 boş kutu ile paketleyin.",
                        input_item_id=band.id, output_item_id=finished.id,
                        input_qty=Decimal("2"), output_qty=Decimal("1"),
                    ),
                ],
            ))
        elif not route.active:
            route.active = True
            db.commit()

        order = db.scalar(select(WorkOrder).where(WorkOrder.mes_job_id == "TEST-DEMO-001"))
        if order is None:
            order = WorkOrder(
                wo_no="WO-DEMO-001", mes_job_id="TEST-DEMO-001", product_item_id=finished.id,
                bom_id=bom.id, station_id=cut_station.id, target_qty=10, completed_qty=0,
                status="DRAFT", mes_sync_status="PENDING", version=1,
            )
            db.add(order)
            db.flush()
            snapshot_operations(db, order, route)
            db.flush()
            db.add(WorkOrderEvent(work_order_id=order.id, from_status=None, to_status="DRAFT",
                                  reason="Test demo seed", actor="seed-demo"))
            db.commit()
        elif not order.operations:
            snapshot_operations(db, order, route)
            db.commit()
        db.commit()
    print("Demo veri hazır: TEST-DEMO-001 · Mavi Kutu (10 adet hedef; Giyotin → Bantlama).")


def main() -> None:
    parser = argparse.ArgumentParser(prog="erp_production")
    parser.add_argument("command", nargs="?", choices=("serve", "backup", "seed-demo"), default="serve")
    args = parser.parse_args()

    if args.command == "backup":
        destination = create_backup()
        print(f"Yedek oluşturuldu: {destination}")
        return

    if args.command == "seed-demo":
        settings.validate()
        seed_demo_data()
        return

    settings.validate()
    uvicorn.run("erp_production.app:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    main()

