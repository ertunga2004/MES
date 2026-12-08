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
from erp_production.bom import bom_explosion
from erp_production.inventory import (
    add_bom_line,
    create_bom,
    delete_bom_line,
    move_bom_line,
    update_bom,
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
    StationOperation,
    WorkOrder,
    WorkOrderOperation,
)
from erp_production.routes import _bom_read, _render_boms, _render_routes, api_add_bom_line, get_bom_tree
from erp_production.schemas import (
    BomCreate, BomLineInput, BomUpdate, RouteStepInput, RouteTemplateCreate, WorkOrderCreate,
)
from erp_production.routing import (
    create_route_template, delete_route_template, release_operation, route_flow_per_unit, snapshot_operations,
    validate_route,
)
from erp_production.outbox import request_release
from erp_production.work_orders import _validate_references, material_check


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


def add_operation(db: Session, station: Station, name: str) -> StationOperation:
    operation = StationOperation(station_id=station.id, name=name)
    db.add(operation)
    db.flush()
    return operation


def test_tree_endpoint_returns_flat_and_operation_grouped_tree(db: Session) -> None:
    bom, product, _, screw = create_sample_bom(db)
    add_bom_line(db, bom, screw.id, Decimal("2"), None, "tester")
    flat = get_bom_tree(bom.id, db)
    assert flat["product"]["uom"] == product.uom
    assert flat["route_grouped"] is False
    assert len(flat["groups"]) == 1 and len(flat["groups"][0]["components"]) == 2

    center = Station(code="CUT-01", name="Giyotin/Kesim", mes_station_key="cut")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([center, route])
    db.flush()
    db.add(RouteTemplateStep(route_template_id=route.id, seq=10, operation_id=add_operation(db, center, "Kesim").id,
                             step_type="TRANSFORM", input_item_id=None,
                             output_item_id=product.id, input_qty_per_output=Decimal("1")))
    db.flush()
    bom.lines[0].operation_seq = 10
    db.commit()
    grouped = get_bom_tree(bom.id, db)
    assert grouped["route_grouped"] is True
    assert grouped["groups"][0]["operation"] == "10 · Kesim"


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
    center = Station(code="WC-01", name="Kesim", mes_station_key="kesim")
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
    center = Station(code="CUT-HTML", name="Giyotin/Kesim", mes_station_key="cut-html")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([center, route])
    db.flush()
    db.add(RouteTemplateStep(route_template_id=route.id, seq=10, operation_id=add_operation(db, center, "Kesim").id,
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


def test_bom_page_has_compact_creation_and_labeled_row_metrics(db: Session) -> None:
    bom, _, steel, _ = create_sample_bom(db)
    db.get(StockBalance, steel.id).on_hand = Decimal("0")
    db.flush()
    html = _render_boms(_route_request("/boms"), db).body.decode()

    assert '<nav class="page-navigation" aria-label="Sayfa gezinmesi" hidden>' in html
    assert '<details class="bom-create-disclosure">' in html
    assert "<summary>Yeni BOM oluştur</summary>" in html
    assert 'class="tree-status-actions"' in html
    assert 'class="component-metric-label">Miktar</span>' in html
    assert 'class="component-metric-label">Stok</span>' in html
    assert 'class="component-metric-label">Eksik</span>' in html


def test_bom_action_menu_scrolls_into_view_when_opened(db: Session) -> None:
    create_sample_bom(db)
    html = _render_boms(_route_request("/boms"), db).body.decode()

    assert "menu.scrollIntoView({ block: 'nearest', inline: 'nearest' });" in html


def test_hidden_bom_forms_remain_hidden_when_panel_is_open() -> None:
    css = Path("erp_production/static/css/app.css").read_text(encoding="utf-8")

    assert "[hidden] { display: none !important; }" in css


def test_bom_page_renders_accessible_row_actions_and_hides_list_units(db: Session) -> None:
    bom, product, steel, screw = create_sample_bom(db)
    assembly = add_item(db, "SF-MENU", "semi")
    updated = add_bom_line(db, bom, assembly.id, Decimal("1"), 10, "tester")
    parent = next(line for line in updated.lines if line.component_item_id == assembly.id)
    add_bom_line(db, bom, screw.id, Decimal("0.1"), None, "tester", parent_line_id=parent.id)
    root_component = next(line for line in bom.lines if line.component_item_id == steel.id)

    html = _render_boms(_route_request("/boms"), db).body.decode()
    root_menu = html.split(f'id="bom-menu-root-{bom.id}"', 1)[1].split("</ul>", 1)[0]
    semi_menu = html.split(f'id="bom-menu-line-{parent.id}"', 1)[1].split("</ul>", 1)[0]
    raw_menu = html.split(f'id="bom-menu-line-{root_component.id}"', 1)[1].split("</ul>", 1)[0]
    tree = html.split(f'<article class="bom-tree" id="bom-{bom.id}"', 1)[1].split("</article>", 1)[0]

    assert 'aria-haspopup="menu"' in html and 'aria-expanded="false"' in html
    assert 'role="menu"' in html and 'role="menuitem"' in html
    assert root_menu.count('role="menuitem"') == 2
    assert "BOM’u komple sil" in root_menu
    assert 'data-bom-open-form="add-sibling"' in root_menu and "Bileşen ekle" in root_menu
    assert "Alt bileşen ekle" not in root_menu
    assert 'data-bom-open-form="add-sibling"' in semi_menu
    assert 'data-bom-open-form="add-child"' in semi_menu and "Alt bileşen ekle" in semi_menu
    for label in ("Düzenle", "Yukarı taşı", "Aşağı taşı", "Sil"):
        assert label in semi_menu
    assert 'data-bom-open-form="add-child"' not in raw_menu
    assert 'data-bom-open-form="add-sibling"' in raw_menu
    assert 'class="bom-inline-panel"' in tree and 'data-bom-inline-panel' in tree and 'hidden' in tree
    assert 'data-bom-async' in tree
    assert f'name="parent_line_id" value="{parent.id}"' in tree
    assert "/ mamul" not in tree
    trigger_rows = [part.split("</button>", 1)[0] for part in html.split("data-bom-action-trigger")[1:]]
    assert all(not any(unit in row for unit in ("kg", "rulo", "adet")) for row in trigger_rows)
    edit_form = tree.split('class="component-edit-form"', 1)[1].split("</form>", 1)[0]
    assert "Birim: kg" in edit_form
    assert "1,25" in tree and 'data-uom="kg"' in html
    assert "Birim: ${option.dataset.uom}" in html
    tree_api = get_bom_tree(bom.id, db)
    assert tree_api["product"]["uom"] == product.uom
    steel_api = next(row for row in tree_api["groups"][0]["components"] if row["code"] == steel.code)
    assert steel_api["uom"] == "kg"


def test_route_uses_structured_step_fields_and_checks_order_and_station(db: Session) -> None:
    product = add_item(db, "FG-ROUTE", "finished")
    raw = add_item(db, "RM-ROUTE", "raw")
    station = Station(code="CUT-ROUTE", name="Giyotin", mes_station_key="cut-route")
    db.add(station)
    db.flush()
    step = RouteStepInput(seq=10, operation_id=add_operation(db, station, "Panel kesimi").id,
                          instructions="Ölçüyü kontrol et", output_item_id=product.id,
                          input_item_id=raw.id)
    route = RouteTemplateCreate(product_item_id=product.id, version=1, steps=[step])
    validate_route(db, route.product_item_id, route.steps)
    assert db.get(StationOperation, step.operation_id).name == "Panel kesimi"
    with pytest.raises(ValueError, match="10, 20, 30"):
        RouteTemplateCreate(product_item_id=product.id, version=1, steps=[
            step.model_copy(update={"seq": 1})
        ])
    raw = add_item(db, "RM-ROUTE-OUT", "raw")
    with pytest.raises(HTTPException, match="yarı mamul veya mamul"):
        validate_route(db, product.id, [step.model_copy(update={"output_item_id": raw.id})])
    inactive_semi = add_item(db, "SF-ROUTE-INACTIVE", "semi", active=False)
    with pytest.raises(HTTPException, match="çıktı ürünü aktif olmalıdır"):
        validate_route(db, product.id, [step.model_copy(update={"output_item_id": inactive_semi.id})])
    passthrough = step.model_copy(update={
        "step_type": "PASS_THROUGH", "input_item_id": product.id, "output_item_id": product.id,
        "input_qty": Decimal("2"), "output_qty": Decimal("1"),
    })
    with pytest.raises(HTTPException, match="kalemi ile miktarı aynı"):
        validate_route(db, product.id, [passthrough])
    station.active = False
    with pytest.raises(HTTPException, match="istasyonu aktif"):
        validate_route(db, product.id, route.steps)


def test_route_accepts_active_semi_as_last_output(db: Session) -> None:
    product = add_item(db, "FG-ROUTE-SEMI-OUT", "finished")
    raw = add_item(db, "RM-ROUTE-SEMI-OUT", "raw")
    semi = add_item(db, "SF-ROUTE-SEMI-OUT", "semi")
    station = Station(code="CUT-SEMI-OUT", name="Giyotin", mes_station_key="cut-semi-out")
    db.add(station)
    db.flush()

    template = create_route_template(db, RouteTemplateCreate(
        product_item_id=product.id,
        version=1,
        active=True,
        steps=[RouteStepInput(
            seq=10,
            operation_id=add_operation(db, station, "Kesim").id,
            input_item_id=raw.id,
            output_item_id=semi.id,
            input_qty=Decimal("1"),
            output_qty=Decimal("1"),
        )],
    ))

    assert template.steps[0].output_item_id == semi.id


def test_route_quantity_pairs_use_each_item_unit_and_allow_semi_finished_output(db: Session) -> None:
    bom, product, raw, _ = create_sample_bom(db)
    semi = add_item(db, "SF-QUANTITY", "semi", uom="kg")
    cut = Station(code="CUT-QUANTITY", name="Kesim", mes_station_key="cut-quantity")
    pack = Station(code="PACK-QUANTITY", name="Paketleme", mes_station_key="pack-quantity")
    db.add_all([cut, pack])
    db.flush()
    route = RouteTemplateCreate(product_item_id=product.id, version=1, active=True, steps=[
        RouteStepInput(seq=10, operation_id=add_operation(db, cut, "Kesim").id, input_item_id=raw.id,
                       output_item_id=semi.id, input_qty=Decimal("2"), output_qty=Decimal("5")),
        RouteStepInput(seq=20, operation_id=add_operation(db, pack, "Paketleme").id, input_item_id=semi.id,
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
        RouteTemplateStep(seq=10, operation_id=add_operation(db, station, "Kesim").id,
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
    assert 'name="operation_id"' in edit_html
    assert "Kesim · " in edit_html
    assert "data-station-label" in edit_html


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
    station = Station(code="CUT-SNAPSHOT", name="Giyotin", mes_station_key="cut-snapshot")
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add_all([station, route])
    db.flush()
    operation = add_operation(db, station, "Panel kesimi")
    step = RouteTemplateStep(route_template_id=route.id, seq=10, operation_id=operation.id, instructions="x" * 700,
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
    operation.name = "Değişti"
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
        assert connection.execute(
            "SELECT step.seq, operation.name, step.instructions, operation.station_id "
            "FROM route_template_steps AS step "
            "JOIN station_operations AS operation ON operation.id=step.operation_id "
            "WHERE step.id=1"
        ).fetchone() == (10, "Giyotin 01 işlemi", None, 1)
        assert connection.execute("SELECT seq,operation_name FROM work_order_operations WHERE work_order_id=1").fetchone() == (10, "Giyotin 01 işlemi")
        assert connection.execute("SELECT operation_seq FROM bom_lines WHERE id=1").fetchone() == (10,)
        assert connection.execute("SELECT input_qty,output_qty FROM route_template_steps WHERE id=1").fetchone() == (1.25, 1)
        assert connection.execute("SELECT input_qty,output_qty FROM work_order_operations WHERE id=1").fetchone() == (1.25, 1)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT count(*) FROM stations WHERE code='KAPLAMA-01'").fetchone()[0] == 0


def _route_request(path: str) -> Request:
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
        "query_string": b"", "headers": [], "client": ("test", 1),
        "server": ("test", 80), "session": {},
    }
    return Request(scope)


def test_route_editor_keeps_step_order_and_passthrough_controls(db: Session) -> None:
    product = add_item(db, "FG-EDITOR", "finished")
    raw = add_item(db, "RM-EDITOR", "raw")
    semi = add_item(db, "SF-EDITOR", "semi")
    stations = [
        Station(code=f"ST-EDITOR-{index}", name=f"İstasyon {index}", mes_station_key=f"station-editor-{index}")
        for index in range(1, 4)
    ]
    db.add_all(stations)
    db.flush()
    route = RouteTemplate(product_item_id=product.id, version=1, active=True, steps=[
        RouteTemplateStep(seq=10, operation_id=add_operation(db, stations[0], "Kesim").id,
                          step_type="TRANSFORM", input_item_id=raw.id, output_item_id=semi.id,
                          input_qty=Decimal("0.1"), output_qty=Decimal("1")),
        RouteTemplateStep(seq=20, operation_id=add_operation(db, stations[1], "Aktarma").id,
                          step_type="PASS_THROUGH", input_item_id=semi.id, output_item_id=semi.id,
                          input_qty=Decimal("1"), output_qty=Decimal("1")),
        RouteTemplateStep(seq=30, operation_id=add_operation(db, stations[2], "Paketleme").id,
                          step_type="TRANSFORM", input_item_id=semi.id, output_item_id=product.id,
                          input_qty=Decimal("1"), output_qty=Decimal("1")),
    ])
    db.add(route)
    db.commit()

    html = _render_routes(_route_request("/routes"), db, edit_route=route).body.decode()

    assert html.count('class="route-step-row"') == 3
    assert 'name="seq" value="10"' in html
    assert 'name="seq" value="20"' in html
    assert 'name="seq" value="30"' in html
    for field in ("operation_id", "step_type", "input_item_id", "input_qty",
                  "output_item_id", "output_qty", "instructions", "seq"):
        assert f'name="{field}"' in html
    for marker in ("data-step", "data-type", "data-input", "data-output", "data-input-mirror",
                   "data-output-mirror", "data-up", "data-down", "data-remove"):
        assert marker in html
    assert 'data-number>1<' in html and 'data-number>2<' in html and 'data-number>3<' in html
    assert "PASS_THROUGH" in html
    assert "input.disabled = i > 0" in html
    assert "outputQty.readOnly = row.querySelector('[data-type]').value === 'PASS_THROUGH'" in html
    assert "output.disabled = outputLocked" in html
    assert "const outputLocked = row.querySelector('[data-type]').value === 'PASS_THROUGH';" in html
    assert 'name="instructions"' in html and "<details" in html
    assert "fieldset" not in html


def test_defined_routes_render_as_vertical_timelines(db: Session) -> None:
    product = add_item(db, "FG-TIMELINE", "finished")
    raw = add_item(db, "RM-TIMELINE", "raw", uom="rulo")
    semi = add_item(db, "SF-TIMELINE", "semi", uom="bant")
    stations = [
        Station(code=f"ST-TIMELINE-{index}", name=f"İş istasyonu {index}", mes_station_key=f"timeline-{index}")
        for index in range(1, 3)
    ]
    db.add_all(stations)
    db.flush()
    route = RouteTemplate(product_item_id=product.id, version=2, active=True, steps=[
        RouteTemplateStep(seq=10, operation_id=add_operation(db, stations[0], "Kesim").id,
                          instructions="Bant ölçüsünü kontrol et", step_type="TRANSFORM",
                          input_item_id=raw.id, output_item_id=semi.id,
                          input_qty=Decimal("0.1"), output_qty=Decimal("1")),
        RouteTemplateStep(seq=20, operation_id=add_operation(db, stations[1], "Montaj").id,
                          step_type="TRANSFORM", input_item_id=semi.id, output_item_id=product.id,
                          input_qty=Decimal("2"), output_qty=Decimal("1")),
    ])
    db.add(route)
    db.commit()

    html = _render_routes(_route_request("/routes"), db).body.decode()
    defined = html.split("<h2>Tanımlı rotalar</h2>", 1)[1]

    assert 'class="route-timeline"' in defined
    assert defined.count('class="route-timeline-step"') == 2
    assert "10" in defined and "20" in defined
    assert "ST-TIMELINE-1" in defined and "ST-TIMELINE-2" in defined
    assert "Kesim" in defined and "Montaj" in defined
    assert "0,1 rulo" in defined and "2 bant" in defined
    assert "→" in defined
    assert "Bant ölçüsünü kontrol et" in defined
    assert "<details" in defined
    assert 'class="route-status-badge badge ' in defined
    assert f'href="/routes/{route.id}/edit"' in defined
    assert f'action="/routes/{route.id}/delete"' in defined
    assert "<br>" not in defined


def _add_nested_parent(db: Session, bom: Bom, component: Item, operation_seq: int | None = 10) -> BomLine:
    updated = add_bom_line(db, bom, component.id, Decimal("1"), operation_seq, "tester")
    db.refresh(updated)
    return next(line for line in updated.lines if line.component_item_id == component.id and line.parent_line_id is None)


def test_add_nested_bom_component_uses_parent_and_audits_parent_component(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-NESTED", "semi")
    roll = add_item(db, "RM-NESTED", "raw", uom="rulo")
    parent = _add_nested_parent(db, bom, assembly)

    updated = add_bom_line(db, bom, roll.id, Decimal("0.1"), None, "tester", parent_line_id=parent.id)
    child = next(line for line in updated.lines if line.component_item_id == roll.id)
    audit = db.scalar(select(BomAudit).where(BomAudit.component_item_id == roll.id))

    assert child.parent_line_id == parent.id
    assert child.bom_id == bom.id
    assert child.qty_per_unit == Decimal("0.1000")
    assert audit and audit.parent_component_item_id == assembly.id


def test_nested_bom_allows_same_component_under_different_parents_only(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    first_assembly = add_item(db, "SF-BRANCH-1", "semi")
    second_assembly = add_item(db, "SF-BRANCH-2", "semi")
    raw = add_item(db, "RM-BRANCH", "raw")
    first = _add_nested_parent(db, bom, first_assembly)
    second = _add_nested_parent(db, bom, second_assembly)

    add_bom_line(db, bom, raw.id, Decimal("1"), None, "tester", parent_line_id=first.id)
    add_bom_line(db, bom, raw.id, Decimal("2"), None, "tester", parent_line_id=second.id)
    with pytest.raises(HTTPException, match="zaten var"):
        add_bom_line(db, bom, raw.id, Decimal("3"), None, "tester", parent_line_id=first.id)

    assert db.scalar(select(BomLine.id).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id == first.id, BomLine.component_item_id == raw.id
    ))
    assert db.scalar(select(BomLine.id).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id == second.id, BomLine.component_item_id == raw.id
    ))


def test_nested_bom_rejects_ineligible_parent_and_finished_child(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    raw_parent = _add_nested_parent(db, bom, add_item(db, "RM-NONPARENT", "raw"))
    semi_without_operation = add_item(db, "SF-NO-OP", "semi")
    no_operation_parent = _add_nested_parent(db, bom, semi_without_operation, operation_seq=None)
    finished = add_item(db, "FG-CHILD", "finished")
    raw_child = add_item(db, "RM-CHILD", "raw")

    with pytest.raises(HTTPException, match="yarı mamul"):
        add_bom_line(db, bom, raw_child.id, Decimal("1"), None, "tester", parent_line_id=raw_parent.id)
    with pytest.raises(HTTPException, match="operasyon"):
        add_bom_line(db, bom, raw_child.id, Decimal("1"), None, "tester", parent_line_id=no_operation_parent.id)
    with pytest.raises(HTTPException, match="raw/semi"):
        add_bom_line(db, bom, finished.id, Decimal("1"), None, "tester", parent_line_id=no_operation_parent.id)


def test_nested_bom_rejects_ancestor_and_finished_product_cycles(db: Session) -> None:
    bom, product, _, _ = create_sample_bom(db)
    first_assembly = add_item(db, "SF-CYCLE-1", "semi")
    second_assembly = add_item(db, "SF-CYCLE-2", "semi")
    first = _add_nested_parent(db, bom, first_assembly)
    second_bom = add_bom_line(db, bom, second_assembly.id, Decimal("1"), 10, "tester", parent_line_id=first.id)
    second = next(line for line in second_bom.lines if line.component_item_id == second_assembly.id)

    with pytest.raises(HTTPException, match="Döngü"):
        add_bom_line(db, bom, first_assembly.id, Decimal("1"), None, "tester", parent_line_id=second.id)
    with pytest.raises(HTTPException, match="Döngü"):
        add_bom_line(db, bom, product.id, Decimal("1"), None, "tester", parent_line_id=second.id)


def test_nested_bom_depth_is_limited_to_four_levels(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assemblies = [add_item(db, f"SF-DEPTH-{index}", "semi") for index in range(1, 5)]
    parent = _add_nested_parent(db, bom, assemblies[0])
    for item in assemblies[1:]:
        updated = add_bom_line(db, bom, item.id, Decimal("1"), 10, "tester", parent_line_id=parent.id)
        parent = next(line for line in updated.lines if line.component_item_id == item.id)
    depth = 1
    cursor = parent
    while cursor.parent_line_id is not None:
        cursor = db.get(BomLine, cursor.parent_line_id)
        depth += 1
    assert depth == 4
    fifth = add_item(db, "SF-DEPTH-5", "semi")
    with pytest.raises(HTTPException, match="4 seviyeyi"):
        add_bom_line(db, bom, fifth.id, Decimal("1"), 10, "tester", parent_line_id=parent.id)


def test_parent_with_children_cannot_change_operation_and_delete_audits_descendants(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-DELETE", "semi")
    raw = add_item(db, "RM-DELETE", "raw")
    parent = _add_nested_parent(db, bom, assembly)
    add_bom_line(db, bom, raw.id, Decimal("2"), None, "tester", parent_line_id=parent.id)
    db.refresh(bom)

    with pytest.raises(HTTPException, match="operasyonu"):
        update_bom_line(db, bom, parent, Decimal("1.5"), None, "tester")
    with pytest.raises(HTTPException, match="operasyonu"):
        update_bom_line(db, bom, parent, Decimal("1.5"), 20, "tester")

    delete_bom_line(db, bom, parent, "tester")
    assert not db.scalars(select(BomLine).where(BomLine.bom_id == bom.id,
                                                 BomLine.component_item_id.in_([assembly.id, raw.id]))).all()
    removed = db.scalars(select(BomAudit).where(BomAudit.action == "REMOVE")).all()
    assert {row.component_item_id for row in removed} >= {assembly.id, raw.id}
    assert any(row.component_item_id == raw.id and row.parent_component_item_id == assembly.id for row in removed)


def test_produced_component_can_be_reassigned_to_its_route_producer(db: Session) -> None:
    bom, product, _, raw = create_sample_bom(db)
    assembly = add_item(db, "SF-TAPED-BOX", "semi")
    parent = _add_nested_parent(db, bom, assembly, operation_seq=30)
    add_bom_line(db, bom, raw.id, Decimal("1"), None, "tester", parent_line_id=parent.id)
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    station = Station(code="ST-TAPE", name="Bantlama", mes_station_key="st-tape")
    db.add_all([route, station])
    db.flush()
    for seq, name, step_type, input_id, output_id in (
        (10, "Bantlama", "TRANSFORM", None, assembly.id),
        (20, "Kalite", "PASS_THROUGH", assembly.id, assembly.id),
        (30, "Paketleme", "TRANSFORM", assembly.id, product.id),
    ):
        route.steps.append(RouteTemplateStep(
            seq=seq, operation_id=add_operation(db, station, name).id, step_type=step_type,
            input_item_id=input_id, output_item_id=output_id,
        ))
    db.flush()

    update_bom_line(db, bom, parent, Decimal("1"), 10, "tester")
    assert parent.operation_seq == 10
    assert get_bom_tree(bom.id, db)["warnings"] == []
    child = next(row for row in bom_explosion(bom.lines) if row.parent_line is parent)
    assert child.consumption_seq == 10

    with pytest.raises(HTTPException, match="üretim operasyonu"):
        update_bom_line(db, bom, parent, Decimal("1"), 20, "tester")


def test_nested_bom_child_update_and_move_stay_within_siblings(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-CHILD-ORDER", "semi")
    first_raw = add_item(db, "RM-CHILD-FIRST", "raw")
    second_raw = add_item(db, "RM-CHILD-SECOND", "raw")
    parent = _add_nested_parent(db, bom, assembly)
    updated = add_bom_line(db, bom, first_raw.id, Decimal("1"), None, "tester", parent_line_id=parent.id)
    first = next(line for line in updated.lines if line.component_item_id == first_raw.id)
    updated = add_bom_line(db, bom, second_raw.id, Decimal("2"), None, "tester", parent_line_id=parent.id)
    second = next(line for line in updated.lines if line.component_item_id == second_raw.id)

    update_bom_line(db, bom, first, Decimal("1.25"), None, "tester", parent_line_id=parent.id)
    move_bom_line(db, bom, second, -1, "tester")

    siblings = db.scalars(select(BomLine).where(
        BomLine.parent_line_id == parent.id,
    ).order_by(BomLine.position, BomLine.id)).all()
    assert [line.component_item_id for line in siblings] == [second_raw.id, first_raw.id]
    assert siblings[1].qty_per_unit == Decimal("1.2500")
    child_update = db.scalar(select(BomAudit).where(
        BomAudit.action == "UPDATE", BomAudit.component_item_id == first_raw.id,
    ))
    assert child_update and child_update.parent_component_item_id == assembly.id


def test_nested_bom_update_roundtrip_preserves_line_ids_and_parent(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-ROUNDTRIP", "semi")
    raw = add_item(db, "RM-ROUNDTRIP", "raw")
    parent = _add_nested_parent(db, bom, assembly)
    nested_bom = add_bom_line(db, bom, raw.id, Decimal("0.5"), None, "tester", parent_line_id=parent.id)
    nested_id = next(line.id for line in nested_bom.lines if line.component_item_id == raw.id)
    db.refresh(bom)
    original_ids = {line.id for line in bom.lines}

    data = BomUpdate(lines=[
        BomLineInput(component_item_id=line.component_item_id, qty_per_unit=line.qty_per_unit,
                     operation_seq=line.operation_seq, parent_line_id=line.parent_line_id)
        for line in bom.lines
    ])
    updated = update_bom(db, bom, data, "tester")
    response = _bom_read(updated)

    assert {line.id for line in updated.lines} == original_ids
    child_read = next(line for line in response.lines if line.component_item_id == raw.id)
    assert child_read.id == nested_id
    assert child_read.parent_line_id == parent.id


def test_work_order_route_validation_includes_nested_bom_operations(db: Session) -> None:
    bom, product, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-ROUTE-VALIDATION", "semi")
    raw = add_item(db, "RM-ROUTE-VALIDATION", "raw")
    parent = _add_nested_parent(db, bom, assembly, operation_seq=10)
    add_bom_line(db, bom, raw.id, Decimal("1"), 20, "tester", parent_line_id=parent.id)
    route = RouteTemplate(product_item_id=product.id, version=1, active=True)
    db.add(route)
    db.flush()
    station = Station(code="ST-VALIDATION", name="Kesim", mes_station_key="st-validation")
    db.add(station)
    db.flush()
    db.add(RouteTemplateStep(
        route_template_id=route.id, seq=10, operation_id=add_operation(db, station, "Kesim").id,
        step_type="TRANSFORM", output_item_id=product.id,
    ))
    db.flush()
    request = WorkOrderCreate(
        product_item_id=product.id, bom_id=bom.id, route_template_id=route.id, target_qty=1,
    )

    with pytest.raises(HTTPException, match="BOM içinde seçili rotada bulunmayan"):
        _validate_references(db, request)


def test_nested_bom_api_accepts_parent_and_reads_line_identity(db: Session) -> None:
    bom, _, _, _ = create_sample_bom(db)
    assembly = add_item(db, "SF-API-PARENT", "semi")
    raw = add_item(db, "RM-API-CHILD", "raw")
    parent = _add_nested_parent(db, bom, assembly)

    response = api_add_bom_line(
        bom.id,
        BomLineInput(component_item_id=raw.id, qty_per_unit=Decimal("0.25"), parent_line_id=parent.id),
        _route_request("/api/v1/boms"),
        db,
    )

    child = next(line for line in response.lines if line.component_item_id == raw.id)
    assert child.id > 0
    assert child.parent_line_id == parent.id


def test_bom_explosion_multiplies_path_quantities_and_inherits_leaf_operation(db: Session) -> None:
    bom, _, steel, _ = create_sample_bom(db)
    steel_line = next(line for line in bom.lines if line.component_item_id == steel.id)
    steel_line.operation_seq = 40
    level_one = add_item(db, "SF-EXPLODE-1", "semi")
    level_two = add_item(db, "SF-EXPLODE-2", "semi")
    level_three = add_item(db, "SF-EXPLODE-3", "semi")
    raw = add_item(db, "RM-EXPLODE-LEAF", "raw")

    root_bom = add_bom_line(db, bom, level_one.id, Decimal("2"), 10, "tester")
    root = next(line for line in root_bom.lines if line.component_item_id == level_one.id)
    child_bom = add_bom_line(db, bom, level_two.id, Decimal("3"), 20, "tester", parent_line_id=root.id)
    child = next(line for line in child_bom.lines if line.component_item_id == level_two.id)
    nested_bom = add_bom_line(db, bom, level_three.id, Decimal("4"), 30, "tester", parent_line_id=child.id)
    nested = next(line for line in nested_bom.lines if line.component_item_id == level_three.id)
    add_bom_line(db, bom, raw.id, Decimal("5"), None, "tester", parent_line_id=nested.id)
    db.refresh(bom)

    exploded = bom_explosion(bom.lines)
    by_component = {row.line.component_item_id: row for row in exploded}

    assert by_component[level_one.id].produced is True
    assert by_component[level_one.id].depth == 1
    assert by_component[level_one.id].effective_qty_per_unit == Decimal("2.0000")
    assert by_component[level_two.id].produced is True
    assert by_component[level_two.id].effective_qty_per_unit == Decimal("6.0000")
    assert by_component[level_three.id].produced is True
    assert by_component[level_three.id].effective_qty_per_unit == Decimal("24.0000")
    assert by_component[raw.id].produced is False
    assert by_component[raw.id].depth == 4
    assert by_component[raw.id].effective_qty_per_unit == Decimal("120.0000")
    assert by_component[raw.id].consumption_seq == 30
    assert by_component[raw.id].parent_item.id == level_three.id
    assert by_component[steel.id].consumption_seq == 40


def test_bom_explosion_rejects_orphans_cycles_and_trees_over_four_levels() -> None:
    def row(line_id: int, parent_line_id: int | None, item_type: str, operation_seq: int | None) -> BomLine:
        return BomLine(
            id=line_id, bom_id=1, parent_line_id=parent_line_id, component_item_id=line_id,
            component=Item(id=line_id, code=f"I-{line_id}", name=f"Kalem {line_id}", uom="adet",
                           item_type=item_type, active=True),
            qty_per_unit=Decimal("1"), operation_seq=operation_seq, position=line_id,
        )

    with pytest.raises(ValueError, match="aynı ağaç içinde olmayan"):
        bom_explosion([row(1, 9, "raw", None)])
    with pytest.raises(ValueError, match="kök satırdan erişilemeyen"):
        bom_explosion([row(1, 2, "semi", 10), row(2, 1, "semi", 20)])
    deep_tree = [
        row(1, None, "semi", 10), row(2, 1, "semi", 20), row(3, 2, "semi", 30),
        row(4, 3, "semi", 40), row(5, 4, "raw", None),
    ]
    with pytest.raises(ValueError, match="4 seviyeyi"):
        bom_explosion(deep_tree)


def test_route_flow_per_unit_propagates_reverse_ratios_and_pass_through() -> None:
    steps = [
        RouteTemplateStep(seq=10, step_type="TRANSFORM", input_item_id=1, output_item_id=2,
                          input_qty=Decimal("2"), output_qty=Decimal("5")),
        RouteTemplateStep(seq=20, step_type="PASS_THROUGH", input_item_id=2, output_item_id=2,
                          input_qty=Decimal("1"), output_qty=Decimal("1")),
        RouteTemplateStep(seq=30, step_type="TRANSFORM", input_item_id=2, output_item_id=3,
                          input_qty=Decimal("3"), output_qty=Decimal("2")),
    ]

    flow = route_flow_per_unit(steps)

    assert flow[30].output_qty_per_product == Decimal("1")
    assert flow[30].input_qty_per_product == Decimal("1.5")
    assert flow[20].input_qty_per_product == Decimal("1.5")
    assert flow[20].output_qty_per_product == Decimal("1.5")
    assert flow[10].output_qty_per_product == Decimal("1.5")
    assert flow[10].input_qty_per_product == Decimal("0.6")


def test_route_flow_per_unit_accepts_step_without_input() -> None:
    step = RouteTemplateStep(seq=10, step_type="TRANSFORM", input_item_id=None, output_item_id=1,
                             input_qty=Decimal("1"), output_qty=Decimal("1"))

    flow = route_flow_per_unit([step])

    assert flow[10].input_item_id is None
    assert flow[10].input_qty_per_product is None
    assert flow[10].output_qty_per_product == Decimal("1")
