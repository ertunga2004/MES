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
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import select

    from erp_production.db import SessionLocal
    from erp_production.models import Bom, BomLine, Item, Station, StockBalance, WorkOrder, WorkOrderEvent

    migration = Config(str(settings.data_directory.parent / "alembic.ini"))
    project_alembic = settings.data_directory.parent / "alembic.ini"
    if not project_alembic.exists():
        from erp_production.config import PROJECT_ROOT
        migration = Config(str(PROJECT_ROOT / "alembic.ini"))
    migration.attributes["database_url"] = settings.database_url
    command.upgrade(migration, "head")

    with SessionLocal() as db:
        existing_order = db.scalar(select(WorkOrder).where(WorkOrder.mes_job_id == "TEST-DEMO-001"))
        if existing_order:
            print("Demo verisi zaten mevcut: TEST-DEMO-001")
            return
        raw = db.scalar(select(Item).where(Item.code == "DEMO-RAW-01"))
        if raw is None:
            raw = Item(code="DEMO-RAW-01", name="Demo sac", uom="kg", item_type="raw", active=True)
            db.add(raw)
            db.flush()
            db.add(StockBalance(item_id=raw.id, on_hand=Decimal("1000")))
        finished = db.scalar(select(Item).where(Item.code == "DEMO-FG-01"))
        if finished is None:
            finished = Item(code="DEMO-FG-01", name="Demo parça", uom="adet", item_type="finished", active=True)
            db.add(finished)
            db.flush()
            db.add(StockBalance(item_id=finished.id, on_hand=Decimal("0")))
        station = db.scalar(select(Station).where(Station.code == "GIYOTIN-01"))
        if station is None:
            raise RuntimeError("GIYOTIN-01 istasyonu migrasyonda bulunamadı.")
        bom = db.scalar(select(Bom).where(Bom.product_item_id == finished.id, Bom.version == 1))
        if bom is None:
            bom = Bom(product_item_id=finished.id, version=1, active=True,
                      lines=[BomLine(component_item_id=raw.id, qty_per_unit=Decimal("2.0000"))])
            db.add(bom)
            db.flush()
        db.add(WorkOrder(wo_no="WO-DEMO-001", mes_job_id="TEST-DEMO-001", product_item_id=finished.id,
                         bom_id=bom.id, station_id=station.id, target_qty=10, completed_qty=0,
                         status="PLANNED", mes_sync_status="PENDING", version=1))
        db.flush()
        order = db.scalar(select(WorkOrder).where(WorkOrder.mes_job_id == "TEST-DEMO-001"))
        db.add(WorkOrderEvent(work_order_id=order.id, from_status=None, to_status="PLANNED",
                              reason="Test demo seed", actor="seed-demo"))
        db.commit()
    print("Demo veri oluşturuldu: TEST-DEMO-001 (10 adet hedef, 1000 kg demo hammadde).")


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

