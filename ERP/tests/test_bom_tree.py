from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from erp_production.db import Base
from erp_production.inventory import (
    add_bom_line,
    create_bom,
    delete_bom_line,
    move_bom_line,
    update_bom_line,
)
from erp_production.models import (
    Bom,
    BomAudit,
    BomLine,
    Item,
    RouteTemplate,
    RouteTemplateStep,
    StockBalance,
    Station,
    WorkOrder,
    WorkOrderOperation,
)
from erp_production.routes import _render_boms, _render_routes, get_bom_tree
from erp_production.schemas import BomCreate, BomLineInput, RouteStepInput, RouteTemplateCreate
from erp_production.routing import (
    create_route_template, delete_route_template, release_operation, snapshot_operations, validate_route,
)
from erp_production.outbox import request_release
from erp_production.work_orders import material_check


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def add_item(db: Session, code: str, item_type: str, *, active: bool = True, uom: str = "adet") -> Item:
    item = Item(code=code, name=f"{code} adı", uom=uom, item_type=item_type, active=active)
    db.add(item)
    db.flush()
    db.add(StockBalance(item_id=item.id, on_hand=Decimal("10")))
    db.flush()
    return item


def create_sample_bom(db: Session) -> tuple[Bom, Item, Item, Item]:
    product = add_item(db, "FG-01", "finished")
    steel = add_item(db, "RM-01", "raw", uom="kg")
    screw = add_item(db, "RM-02", "raw", uom="adet")
    bom = create_bom(db, BomCreate(product_item_id=product.id, version=1, active=True,
                                   lines=[BomLineInput(component_item_id=steel.id,
                                                       qty_per_unit=Decimal("1.2500"))]), "tester")
    return bom, product, steel, screw


def test_add_component_uses_stock_item_unit_and_audits(db: Session) -> None:
    bom, _, _, screw = create_sample_bom(db)
    updated = add_bom_line(db, bom, screw.id, Decimal("4.5"), None, "zehra")
    line = next(row for row in updated.lines if row.component_item_id == screw.id)
    audit = db.scalar(select(BomAudit).where(BomAudit.component_item_id == screw.id))
    assert line.qty_per_unit == Decimal("4.5000")
    assert line.component.uom == "adet"
    assert audit and audit.actor == "zehra" and audit.old_qty is None and audit.new_qty == Decimal("4.5000")


def test_missing_inactive_self_and_duplicate_components_are_rejected(db: Session) -> None:
    bom, product, _, _ = create_sample_bom(db)
    inactive = add_item(db, "RM-OFF", "raw", active=False)
    for item_id, message in ((9999, "aktif"), (inactive.id, "aktif"), (product.id, "kendisi")):
        with pytest.raises(HTTPException, match=message):
            add_bom_line(db, bom, item_id, Decimal("1"), None, "tester")
    with pytest.raises(HTTPException, match="zaten var"):
        add_bom_line(db, bom, bom.lines[0].component_item_id, Decimal("2"), None, "tester")


def test_existing_component_bom_cycle_is_rejected(db: Session) -> None:
    bom, product, _, _ = create_sample_bom(db)
    semi = add_item(db, "SF-01", "semi")
    child_bom = Bom(product_item_id=semi.id, version=1, active=True)
    child_bom.lines.append(BomLine(component_item_id=product.id, qty_per_unit=Decimal("1")))
    db.add(child_bom)
    db.commit()
    with pytest.raises(HTTPException, match="Döngü riski"):
        add_bom_line(db, bom, semi.id, Decimal("1"), None, "tester")


@pytest.mark.parametrize("qty", [Decimal("0"), Decimal("-1")])
def test_non_positive_quantity_is_rejected(qty: Decimal) -> None:
    with pytest.raises(ValueError, match="greater than 0"):
        BomLineInput(component_item_id=1, qty_per_unit=qty)


def test_tree_endpoint_returns_flat_and_operation_grouped_tree(db: Session) -> None:
    bom, product, _, screw = create_sample_bom(db)
    add_bom_line(db, bom, screw.id, Decimal("2"), None, "tester")
    flat = get_bom_tree(bom.id, db)
    assert flat["product"]["uom"] == product.uom
    assert flat["route_grouped"] is False
    assert len(flat["groups"]) == 1 and len(flat["groups"][0]["components"]) == 2

    center = Station(code="CUT-01", name="Giyotin/Kesim", mes_station_key="cut", default_operation_name="Kesim")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([center, route])
    db.flush()
    db.add(RouteTemplateStep(route_template_id=route.id, seq=10, station_id=center.id, operation_name="Kesim",
                             step_type="TRANSFORM", input_item_id=None,
                             output_item_id=product.id, input_qty_per_output=Decimal("1")))
    db.flush()
    bom.lines[0].operation_seq = 10
    db.commit()
    grouped = get_bom_tree(bom.id, db)
    assert grouped["route_grouped"] is True
    assert grouped["groups"][0]["operation"] == "10 · Giyotin/Kesim"


def test_edit_delete_and_reorder_are_audited(db: Session) -> None:
    bom, _, _, screw = create_sample_bom(db)
    add_bom_line(db, bom, screw.id, Decimal("2"), None, "tester")
    db.refresh(bom)
    first, second = bom.lines
    update_bom_line(db, bom, first, Decimal("3.25"), None, "operator")
    move_bom_line(db, bom, second, -1, "operator")
    db.refresh(bom)
    assert bom.lines[0].id == second.id
    delete_bom_line(db, bom, second, "operator")
    actions = db.scalars(select(BomAudit.action).where(BomAudit.actor == "operator")).all()
    assert actions == ["UPDATE", "REORDER", "REMOVE"]


def test_existing_work_order_reads_current_bom_for_material_check(db: Session) -> None:
    bom, product, steel, screw = create_sample_bom(db)
    center = Station(code="WC-01", name="Kesim", mes_station_key="kesim", default_operation_name="Kesim")
    db.add(center)
    db.flush()
    order = WorkOrder(wo_no="WO-1", mes_job_id="JOB-1", product_item_id=product.id,
                      bom_id=bom.id, station_id=center.id, target_qty=2)
    db.add(order)
    db.commit()
    assert material_check(db, order)[0].item_id == steel.id
    add_bom_line(db, bom, screw.id, Decimal("4"), None, "tester")
    updated_check = material_check(db, order)
    assert {row.item_id for row in updated_check} == {steel.id, screw.id}


def test_bom_page_renders_tree_and_no_formula_entry(db: Session) -> None:
    bom, product, _, _ = create_sample_bom(db)
    center = Station(code="CUT-HTML", name="Giyotin/Kesim", mes_station_key="cut-html", default_operation_name="Kesim")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([center, route])
    db.flush()
    db.add(RouteTemplateStep(route_template_id=route.id, seq=10, station_id=center.id, operation_name="Kesim",
                             step_type="TRANSFORM", output_item_id=product.id,
                             input_qty_per_output=Decimal("1")))
    bom.lines[0].operation_seq = 10
    db.commit()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": "GET", "scheme": "http", "path": "/boms", "raw_path": b"/boms",
             "query_string": b"", "headers": [], "client": ("test", 1),
             "server": ("test", 80), "session": {}}
    response = _render_boms(Request(scope), db)
    html = response.body.decode()
    assert "tree-root" in html and "Bileşen ekle" in html
    assert "components_text" not in html and "BİLEŞEN_KODU" not in html


def test_route_uses_structured_step_fields_and_checks_order_and_station(db: Session) -> None:
    product = add_item(db, "FG-ROUTE", "finished")
    raw = add_item(db, "RM-ROUTE", "raw")
    station = Station(code="CUT-ROUTE", name="Giyotin", mes_station_key="cut-route")
    db.add(station)
    db.flush()
    step = RouteStepInput(seq=10, station_id=station.id, operation_name="Panel kesimi",
                          instructions="Ölçüyü kontrol et", output_item_id=product.id,
                          input_item_id=raw.id)
    route = RouteTemplateCreate(product_item_id=product.id, version=1, steps=[step])
    validate_route(db, route.product_item_id, route.steps)
    assert route.steps[0].model_dump()["operation_name"] == "Panel kesimi"
    with pytest.raises(ValueError, match="10, 20, 30"):
        RouteTemplateCreate(product_item_id=product.id, version=1, steps=[
            step.model_copy(update={"seq": 1})
        ])
    raw = add_item(db, "RM-ROUTE-OUT", "raw")
    with pytest.raises(HTTPException, match="yarı mamul veya mamul"):
        validate_route(db, product.id, [step.model_copy(update={"output_item_id": raw.id})])
    passthrough = step.model_copy(update={
        "step_type": "PASS_THROUGH", "input_item_id": product.id, "output_item_id": product.id,
        "input_qty": Decimal("2"), "output_qty": Decimal("1"),
    })
    with pytest.raises(HTTPException, match="kalemi ile miktarı aynı"):
        validate_route(db, product.id, [passthrough])
    station.active = False
    with pytest.raises(HTTPException, match="istasyonu aktif"):
        validate_route(db, product.id, route.steps)


def test_route_quantity_pairs_use_each_item_unit_and_allow_semi_finished_output(db: Session) -> None:
    bom, product, raw, _ = create_sample_bom(db)
    semi = add_item(db, "SF-QUANTITY", "semi", uom="kg")
    cut = Station(code="CUT-QUANTITY", name="Kesim", mes_station_key="cut-quantity")
    pack = Station(code="PACK-QUANTITY", name="Paketleme", mes_station_key="pack-quantity")
    db.add_all([cut, pack])
    db.flush()
    route = RouteTemplateCreate(product_item_id=product.id, version=1, active=True, steps=[
        RouteStepInput(seq=10, station_id=cut.id, operation_name="Kesim", input_item_id=raw.id,
                       output_item_id=semi.id, input_qty=Decimal("2"), output_qty=Decimal("5")),
        RouteStepInput(seq=20, station_id=pack.id, operation_name="Paketleme", input_item_id=semi.id,
                       output_item_id=product.id, input_qty=Decimal("3"), output_qty=Decimal("2")),
    ])
    template = create_route_template(db, route)
    order = WorkOrder(wo_no="WO-QUANTITY", mes_job_id="JOB-QUANTITY", product_item_id=product.id,
                      bom_id=bom.id, station_id=cut.id, target_qty=10, status="PLANNED",
                      mes_sync_status="PENDING")
    db.add(order)
    db.flush()
    operations = snapshot_operations(db, order, template)
    db.flush()
    assert template.steps[0].input_qty == Decimal("2.0000")
    assert template.steps[0].output_qty == Decimal("5.0000")
    assert template.steps[0].input_qty_per_output == Decimal("0.4000")
    assert [op.target_qty for op in operations] == [15, 10]
    assert [op.input_qty for op in operations] == [Decimal("2.0000"), Decimal("3.0000")]
    step_ids = {op.route_template_step_id for op in operations}
    delete_route_template(db, template)
    db.refresh(operations[0])
    assert db.get(RouteTemplate, template.id) is None
    assert operations[0].route_template_step_id is None
    assert operations[0].operation_name == "Kesim"
    assert operations[0].input_qty == Decimal("2.0000")
    assert step_ids


def test_route_page_has_form_rows_and_escapes_instructions(db: Session) -> None:
    product = add_item(db, "FG-FORM", "finished")
    semi = add_item(db, "SF-FORM", "semi")
    raw = add_item(db, "RM-FORM", "raw")
    station = Station(code="CUT-FORM", name="Giyotin", mes_station_key="cut-form")
    db.add(station)
    db.flush()
    route = RouteTemplate(product_item_id=product.id, version=1, active=True, steps=[
        RouteTemplateStep(seq=10, station_id=station.id, operation_name="Kesim",
                          instructions="<script>alert(1)</script>", step_type="TRANSFORM",
                          output_item_id=product.id, input_qty_per_output=Decimal("1")),
    ])
    db.add(route)
    db.commit()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": "GET", "scheme": "http", "path": "/routes", "raw_path": b"/routes",
             "query_string": b"", "headers": [], "client": ("test", 1),
             "server": ("test", 80), "session": {}}
    html = _render_routes(Request(scope), db).body.decode()
    assert 'name="steps_json"' not in html and "step_type" in html
    assert "Adım ekle" in html and "Kesim" in html
    output_select = html.split('name="output_item_id"', 1)[1].split('</select>', 1)[0]
    assert 'value="' + str(semi.id) + '"' in output_select
    assert 'value="' + str(product.id) + '"' in output_select
    assert 'value="' + str(raw.id) + '"' not in output_select
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert f'href="/routes/{route.id}/edit"' in html
    assert f'action="/routes/{route.id}/delete"' in html
    edit_html = _render_routes(Request(scope), db, edit_route=route).body.decode()
    assert f'name="edit_route_id" value="{route.id}"' in edit_html
    assert 'name="version" type="number" min="1" value="2" readonly' in edit_html
    assert 'name="operation_name" value="Kesim"' in edit_html


def test_user_interface_templates_use_station_naming() -> None:
    template_dir = Path(__file__).resolve().parents[1] / "erp_production" / "templates"
    visible_text = "\n".join(path.read_text() for path in template_dir.rglob("*.html"))
    assert "İş merkezi" not in visible_text
    assert "iş merkezi" not in visible_text
    assert "work-centers" not in visible_text


def test_api_removes_old_work_center_path() -> None:
    from erp_production.app import app

    paths = set(app.openapi()["paths"])
    assert "/api/v1/stations" in paths
    assert "/api/v1/work-centers" not in paths


def test_operation_description_is_snapshotted_and_legacy_release_payload_is_additive(db: Session) -> None:
    bom, product, raw, _ = create_sample_bom(db)
    station = Station(code="CUT-SNAPSHOT", name="Giyotin", mes_station_key="cut-snapshot",
                      default_operation_name="Sac kesimi")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([station, route])
    db.flush()
    step = RouteTemplateStep(route_template_id=route.id, seq=10, station_id=station.id,
                             operation_name="Panel kesimi", instructions="x" * 700,
                             step_type="TRANSFORM", input_item_id=raw.id, output_item_id=product.id,
                             input_qty_per_output=Decimal("1"))
    db.add(step)
    db.flush()
    order = WorkOrder(wo_no="WO-SNAPSHOT", mes_job_id="JOB-SNAPSHOT", product_item_id=product.id,
                      bom_id=bom.id, station_id=station.id, target_qty=2, status="PLANNED",
                      mes_sync_status="PENDING")
    db.add(order)
    db.flush()
    operations = snapshot_operations(db, order, route)
    db.flush()
    step.operation_name = "Değişti"
    db.commit()
    assert operations[0].operation_name == "Panel kesimi"
    assert operations[0].instructions == "x" * 700
    routed_release = release_operation(db, operations[0].id, operations[0].version, "tester")
    assert routed_release.payload["contract_version"] == "2"
    assert routed_release.payload["operation_name"] == "Panel kesimi"
    assert routed_release.payload["instructions"] == "x" * 500

    legacy = WorkOrder(wo_no="WO-LEGACY", mes_job_id="JOB-LEGACY", product_item_id=product.id,
                       bom_id=bom.id, station_id=station.id, target_qty=2, status="PLANNED",
                       mes_sync_status="PENDING")
    legacy.operations.append(WorkOrderOperation(
        seq=10, station_id=station.id, operation_name="Sac kesimi", instructions="y" * 700,
        step_type="TRANSFORM", output_item_id=product.id, input_qty_per_output=Decimal("1"),
        mes_job_id="JOB-LEGACY", target_qty=2, status="PLANNED", mes_sync_status="PENDING",
    ))
    db.add(legacy)
    db.commit()
    _updated, outbox = request_release(db, legacy, legacy.version, "tester")
    assert outbox.payload["contract_version"] == "1"
    assert outbox.payload["operation_name"] == "Sac kesimi"
    assert outbox.payload["instructions"] == "y" * 500


def test_revision_0009_preserves_existing_bom_rows(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["ERP_DATA_DIR"] = str(tmp_path)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0008_multi_center_routing"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    db_path = tmp_path / "erp.sqlite3"
    import sqlite3

    with sqlite3.connect(db_path) as connection:
        connection.execute("INSERT INTO items (id,code,name,uom,item_type,active) VALUES (1,'FG','Finished','adet','finished',1)")
        connection.execute("INSERT INTO items (id,code,name,uom,item_type,active) VALUES (2,'RM1','Raw 1','kg','raw',1)")
        connection.execute("INSERT INTO items (id,code,name,uom,item_type,active) VALUES (3,'RM2','Raw 2','adet','raw',1)")
        connection.execute("INSERT INTO boms (id,product_item_id,version,active) VALUES (1,1,1,1)")
        connection.execute("INSERT INTO bom_lines (id,bom_id,component_item_id,qty_per_unit,operation_seq) VALUES (1,1,2,1.5,NULL)")
        connection.execute("INSERT INTO bom_lines (id,bom_id,component_item_id,qty_per_unit,operation_seq) VALUES (2,1,3,4,NULL)")
        connection.commit()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute("SELECT component_item_id, qty_per_unit, position FROM bom_lines ORDER BY position").fetchall()
        assert rows == [(2, 1.5, 0), (3, 4, 1)]
        assert connection.execute("SELECT COUNT(*) FROM bom_audits").fetchone()[0] == 0


def test_revision_0010_renames_station_data_and_backfills_operation_details(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["ERP_DATA_DIR"] = str(tmp_path)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0008_multi_center_routing"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    db_path = tmp_path / "erp.sqlite3"
    import sqlite3

    with sqlite3.connect(db_path) as connection:
        connection.execute("INSERT INTO items (id,code,name,uom,item_type,active) VALUES (1,'FG','Mamul','adet','finished',1)")
        connection.execute("INSERT INTO items (id,code,name,uom,item_type,active) VALUES (2,'RM','Hammadde','kg','raw',1)")
        connection.execute("INSERT INTO boms (id,product_item_id,version,active) VALUES (1,1,1,1)")
        connection.execute("INSERT INTO work_orders (id,wo_no,mes_job_id,product_item_id,bom_id,work_center_id,target_qty,completed_qty,status,mes_sync_status,reconciliation_flag,stock_mismatch,target_exceeded,priority,version,created_at) VALUES (1,'WO-OLD','JOB-OLD',1,1,1,2,0,'PLANNED','PENDING',0,0,0,0,1,'2026-01-01T00:00:00Z')")
        connection.execute("INSERT INTO work_order_operations (id,work_order_id,seq,work_center_id,step_type,output_item_id,input_qty_per_output,mes_job_id,target_qty,completed_qty,scrap_qty,status,mes_sync_status,reconciliation_flag,stock_mismatch,target_exceeded,version) VALUES (1,1,10,1,'TRANSFORM',1,1.25,'JOB-OLD',2,0,0,'PLANNED','PENDING',0,0,0,1)")
        connection.execute("INSERT INTO route_templates (id,product_item_id,version,active,created_at) VALUES (1,1,1,1,'2026-01-01T00:00:00Z')")
        connection.execute("INSERT INTO route_template_steps (id,route_template_id,seq,work_center_id,step_type,input_item_id,output_item_id,input_qty_per_output) VALUES (1,1,1,1,'TRANSFORM',2,1,1.25)")
        connection.execute("INSERT INTO bom_lines (id,bom_id,component_item_id,qty_per_unit,operation_seq) VALUES (1,1,2,1,1)")
        connection.commit()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='work_centers'").fetchone() is None
        assert connection.execute("SELECT station_id FROM work_orders WHERE id=1").fetchone() == (1,)
        assert connection.execute("SELECT seq,operation_name,instructions FROM route_template_steps WHERE id=1").fetchone() == (10, "Giyotin 01 işlemi", None)
        assert connection.execute("SELECT seq,operation_name FROM work_order_operations WHERE work_order_id=1").fetchone() == (10, "Giyotin 01 işlemi")
        assert connection.execute("SELECT operation_seq FROM bom_lines WHERE id=1").fetchone() == (10,)
        assert connection.execute("SELECT input_qty,output_qty FROM route_template_steps WHERE id=1").fetchone() == (1.25, 1)
        assert connection.execute("SELECT input_qty,output_qty FROM work_order_operations WHERE id=1").fetchone() == (1.25, 1)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT count(*) FROM stations WHERE code='KAPLAMA-01'").fetchone()[0] == 0
