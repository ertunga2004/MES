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

        # Keep the products used in the ERP walkthrough available in a fresh demo database.
        sample_items = {
            row[0]: item(*row)
            for row in (
                ("P002", "MAVİ KUTU", "adet", "finished", "80"),
                ("P001", "KIRMIZI KUTU", "adet", "finished", "200"),
                ("P003", "SARI KUTU", "adet", "finished", "0"),
                ("RULO-M", "Mavi Bant", "rulo", "raw", "2000"),
                ("RULO-K", "Kırmızı Bant", "rulo", "raw", "5000"),
                ("RULO-S", "Sarı Bant", "rulo", "raw", "0"),
                ("KUTU-STD", "KUTU", "adet", "raw", "12920"),
                ("KB-K", "Kesilmiş Kırmızı Bant", "mm", "semi", "0"),
                ("KB-M", "Kesilmiş Mavi Bant", "mm", "semi", "0"),
                ("KB-S", "Kesilmiş Sarı Bant", "mm", "semi", "0"),
                ("BMK", "Bantlanmış Mavi Kutu", "adet", "semi", "0"),
                ("BKK", "Bantlanmış Kırmızı Kutu", "adet", "semi", "0"),
                ("BSK", "Bantlanmış Sarı Kutu", "adet", "semi", "0"),
            )
        }
        sample_stations = {
            code: db.scalar(select(Station).where(Station.code == code))
            for code in ("GIYOTIN-01", "BANTLAMA-01", "KONVEYOR-01", "PAKETLEME-01")
        }
        if any(station is None for station in sample_stations.values()):
            raise RuntimeError("Örnek ürün rotaları için dört üretim istasyonu bulunmalıdır.")
        sample_operations = {
            "GIYOTIN-01": operation(sample_stations["GIYOTIN-01"], "Kesme"),
            "BANTLAMA-01": operation(sample_stations["BANTLAMA-01"], "Bantlama işlemi"),
            "KONVEYOR-01": operation(sample_stations["KONVEYOR-01"], "Kalite Kontrol"),
            "PAKETLEME-01": operation(sample_stations["PAKETLEME-01"], "Paketleme işlemi"),
        }

        for product_code, semi_code, tape_code, roll_code, bom_active in (
            ("P001", "BKK", "KB-K", "RULO-K", True),
            ("P002", "BMK", "KB-M", "RULO-M", False),
            ("P003", "BSK", "KB-S", "RULO-S", True),
        ):
            product = sample_items[product_code]
            semi = sample_items[semi_code]
            tape = sample_items[tape_code]
            roll = sample_items[roll_code]
            empty_box = sample_items["KUTU-STD"]
            sample_bom = db.scalar(select(Bom).where(
                Bom.product_item_id == product.id, Bom.version == 1,
            ))
            if sample_bom is None:
                sample_bom = create_bom(db, BomCreate(
                    product_item_id=product.id, version=1, active=bom_active,
                    lines=[BomLineInput(
                        component_item_id=semi.id, qty_per_unit=Decimal("1"), operation_seq=30,
                    )],
                ), "seed-demo")
            semi_line = db.scalar(select(BomLine).where(
                BomLine.bom_id == sample_bom.id,
                BomLine.parent_line_id.is_(None),
                BomLine.component_item_id == semi.id,
            ))
            if semi_line is None:
                sample_bom = add_bom_line(
                    db, sample_bom, semi.id, Decimal("1"), 30, "seed-demo",
                )
                semi_line = db.scalar(select(BomLine).where(
                    BomLine.bom_id == sample_bom.id,
                    BomLine.parent_line_id.is_(None),
                    BomLine.component_item_id == semi.id,
                ))
            if semi_line is None:
                raise RuntimeError(f"{product_code} örnek BOM'unda yarı mamul satırı oluşturulamadı.")

            for component, qty, operation_seq, parent_id in (
                (empty_box, Decimal("1"), 20, semi_line.id),
                (tape, Decimal("2"), 10, semi_line.id),
            ):
                exists = db.scalar(select(BomLine.id).where(
                    BomLine.bom_id == sample_bom.id,
                    BomLine.parent_line_id == parent_id,
                    BomLine.component_item_id == component.id,
                ))
                if exists is None:
                    sample_bom = add_bom_line(
                        db, sample_bom, component.id, qty, operation_seq, "seed-demo",
                        parent_line_id=parent_id,
                    )
            tape_line = db.scalar(select(BomLine).where(
                BomLine.bom_id == sample_bom.id,
                BomLine.parent_line_id == semi_line.id,
                BomLine.component_item_id == tape.id,
            ))
            if tape_line is None:
                raise RuntimeError(f"{product_code} örnek BOM'unda bant satırı oluşturulamadı.")
            roll_exists = db.scalar(select(BomLine.id).where(
                BomLine.bom_id == sample_bom.id,
                BomLine.parent_line_id == tape_line.id,
                BomLine.component_item_id == roll.id,
            ))
            if roll_exists is None:
                add_bom_line(
                    db, sample_bom, roll.id, Decimal("0.5"), None, "seed-demo",
                    parent_line_id=tape_line.id,
                )

            sample_route = db.scalar(select(RouteTemplate).where(
                RouteTemplate.product_item_id == product.id, RouteTemplate.version == 3,
            ))
            if sample_route is None:
                sample_route = create_route_template(db, RouteTemplateCreate(
                    product_item_id=product.id, version=3, active=True,
                    steps=[
                        RouteStepInput(
                            seq=10, operation_id=sample_operations["GIYOTIN-01"].id,
                            input_item_id=roll.id, output_item_id=tape.id,
                            input_qty=Decimal("0.5"), output_qty=Decimal("1"),
                        ),
                        RouteStepInput(
                            seq=20, operation_id=sample_operations["BANTLAMA-01"].id,
                            input_item_id=tape.id, output_item_id=semi.id,
                            input_qty=Decimal("2"), output_qty=Decimal("1"),
                        ),
                        RouteStepInput(
                            seq=30, operation_id=sample_operations["KONVEYOR-01"].id,
                            step_type="PASS_THROUGH", input_item_id=semi.id, output_item_id=semi.id,
                            input_qty=Decimal("1"), output_qty=Decimal("1"),
                        ),
                        RouteStepInput(
                            seq=40, operation_id=sample_operations["PAKETLEME-01"].id,
                            input_item_id=semi.id, output_item_id=product.id,
                            input_qty=Decimal("1"), output_qty=Decimal("1"),
                        ),
                    ],
                ))
            elif not sample_route.active:
                sample_route.active = True
                db.commit()
        db.commit()
    print("Demo verisi hazır: Mavi Kutu dahil renkli kutu ürünleri, stokları, çok seviyeli BOM'ları ve rotaları kaydedildi.")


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

