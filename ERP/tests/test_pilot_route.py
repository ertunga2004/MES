import re
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from erp_production import outbox
from erp_production.config import settings
from erp_production.db import Base
from erp_production.inventory import create_bom
from erp_production.mes_events import process_event
from erp_production.mes_gateway import MockMesGateway
from erp_production.models import Item, MesOutbox, MesReconciliation, RouteTemplate, Station, StockBalance, StockMove
from erp_production.pilot_route import PILOT_STATIONS
from erp_production.reconciliation import reconcile_work_order
from erp_production.routing import create_route_template, release_operation
from erp_production.schemas import BomCreate, MesEvent, RouteTemplateCreate, WorkOrderCreate, WorkOrderPlanRequest
from erp_production.work_orders import create_work_order, get_work_order, plan_work_order


WORK_CENTERS = {f"{station.upper()}-01": station for station in PILOT_STATIONS}
PILOT_CATALOG = {
    "work_centers": WORK_CENTERS,
    "products": {"KUTU-MAVI": {
        "color": "blue", "empty_box_item_code": "KUTU-BOS",
        "outputs": dict(zip(PILOT_STATIONS, ("BANT-KESILMIS", "KUTU-BANTLI", "KUTU-BANTLI", "KUTU-MAVI"), strict=True)),
    }},
}


def seed_pilot(db):
    items = {}
    for code, kind, starting in (
        ("BANT-HAM", "raw", 10), ("KUTU-BOS", "raw", 10), ("BANT-KESILMIS", "semi", 0),
        ("KUTU-BANTLI", "semi", 0), ("KUTU-MAVI", "finished", 0),
    ):
        item = Item(code=code, name=code, uom="adet", item_type=kind, active=True)
        db.add(item)
        db.flush()
        db.add(StockBalance(item_id=item.id, on_hand=Decimal(starting)))
        items[code] = item
    stations = {}
    for code, station in WORK_CENTERS.items():
        row = db.scalar(select(Station).where(Station.code == code))
        if row is None:
            row = Station(code=code, name=station, mes_station_key=station, active=True)
            db.add(row)
            db.flush()
        stations[station] = row.id
    template = create_route_template(db, RouteTemplateCreate.model_validate({
        "product_item_id": items["KUTU-MAVI"].id, "version": 1, "active": True,
        "steps": [
            {"seq": index * 10, "station_id": stations[station], "operation_name": station,
             "step_type": "PASS_THROUGH" if station == "konveyor" else "TRANSFORM",
             "input_item_id": items[input_code].id, "output_item_id": items[output_code].id,
             "input_qty": input_qty, "output_qty": output_qty}
            for index, (station, input_code, output_code, input_qty, output_qty) in enumerate((
                ("giyotin", "BANT-HAM", "BANT-KESILMIS", 1, 2),
                ("bantlama", "BANT-KESILMIS", "KUTU-BANTLI", 2, 1),
                ("konveyor", "KUTU-BANTLI", "KUTU-BANTLI", 1, 1),
                ("paketleme", "KUTU-BANTLI", "KUTU-MAVI", 1, 1),
            ), 1)
        ],
    }))
    bom = create_bom(db, BomCreate.model_validate({
        "product_item_id": items["KUTU-MAVI"].id, "version": 1, "active": True,
        "lines": [{"component_item_id": items["BANT-HAM"].id, "qty_per_unit": "1", "operation_seq": 10},
                  {"component_item_id": items["KUTU-BOS"].id, "qty_per_unit": "1", "operation_seq": 20}],
    }), "pilot-test")
    order = create_work_order(db, WorkOrderCreate(product_item_id=items["KUTU-MAVI"].id,
        bom_id=bom.id, route_template_id=template.id, target_qty=1), "pilot-test")
    order = plan_work_order(db, order, WorkOrderPlanRequest(expected_version=order.version), "pilot-test")
    return order, {code: row.id for code, row in items.items()}


@pytest.fixture
def pilot_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'pilot.sqlite3'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=True)
    monkeypatch.setattr(outbox, "SessionLocal", sessions)
    monkeypatch.setitem(settings.__dict__, "mes_pilot_catalog", PILOT_CATALOG)
    with sessions() as db:
        yield db
    engine.dispose()


def test_work_order_http_response_uses_station_code(tmp_path, monkeypatch):
    from erp_production.app import app
    from erp_production.db import get_db

    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'http.sqlite3'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    monkeypatch.setitem(settings.__dict__, 'username', 'operator')
    monkeypatch.setitem(settings.__dict__, 'password', 'test-only-password')

    def database():
        with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    try:
        with sessions() as db:
            existing, _ = seed_pilot(db)
            route_id = db.scalar(select(RouteTemplate.id).where(RouteTemplate.product_item_id == existing.product_item_id))
            fields = {'product_item_id': existing.product_item_id, 'bom_id': existing.bom_id, 'route_template_id': route_id}
        with closing(TestClient(app, raise_server_exceptions=False)) as client:
            # This test owns its database and uses the real login, session and JSON routes.
            form = client.get('/login')
            csrf = re.search('name="csrf_token" value="([^"]+)"', form.text).group(1)
            login = client.post('/login', data={'username': settings.username, 'password': settings.password,
                                                'csrf_token': csrf}, follow_redirects=False)
            assert login.status_code == 303
            response = client.post('/api/v1/work-orders', json={**fields, 'target_qty': 1})
            assert response.status_code == 201, response.text
            created = response.json()
            detail = client.get(f"/api/v1/work-orders/{created['id']}")
            operations = client.get(f"/api/v1/work-orders/{created['id']}/operations")
            assert detail.status_code == operations.status_code == 200
            expected = list(WORK_CENTERS)
            for rows in (created['operations'], detail.json()['operations'], operations.json()):
                assert [row['station_code'] for row in rows] == expected
    finally:
        engine.dispose()


def for_operation(order, op, total, *, target=True, unit="adet"):
    return MesEvent(
        contract_version="2", source_event_id=str(uuid4()), mes_job_id=op.mes_job_id,
        work_order_no=order.wo_no, operation_seq=op.seq, work_center_code=op.station.code,
        unit=unit, event_type="TARGET_REACHED" if target else "PROGRESS",
        occurred_at_utc=datetime.now(timezone.utc), payload={"completed_qty_total": total},
    )


def test_full_route_retries_same_request_and_reconciles_verified_packing(pilot_db):
    db = pilot_db
    order, items = seed_pilot(db)
    order_id = order.id
    with pytest.raises(HTTPException) as error:
        release_operation(db, order.operations[0].id, order.operations[0].version, "pilot-test")
    assert error.value.detail["code"] == "ROUTE_RELEASE_REQUIRED"
    order, release = outbox.request_release(db, order, order.version, "pilot-test")
    release_id, request_id, body = release.id, release.request_id, release.payload
    assert order.status == "PLANNED" and release.command == "RELEASE_ROUTE"
    assert body["contract_version"] == "3"
    assert [op["target_qty"] for op in body["operations"]] == [2, 1, 1, 1]
    assert [op["operation_seq"] for op in body["operations"]] == [10, 20, 30, 40]
    assert [op["mes_job_id"] for op in body["operations"]] == [op.mes_job_id for op in order.operations]
    assert "pilot_materials" not in body
    gateway = MockMesGateway()
    gateway.queue_result("TIMEOUT")
    assert outbox.process_one_outbox(gateway)
    db.expire_all()
    release = db.get(MesOutbox, release_id)
    assert release.status == "PENDING" and release.result is None
    release.next_attempt_at = datetime.now(timezone.utc)
    db.commit()

    order = get_work_order(db, order_id)
    # The first production event can prove progress before the lost release reply is recovered.
    early = for_operation(order, order.operations[0], 1, target=False)
    assert process_event(db, early).result == "PROCESSED"
    assert order.status == "IN_PROGRESS"
    # The released BOM snapshot survives changes to the ERP master data.
    order.bom.lines[0].qty_per_unit = Decimal(2)
    db.commit()
    assert outbox.process_one_outbox(gateway)
    db.expire_all()
    release = db.get(MesOutbox, release_id)
    assert (release.status, release.request_id, release.payload) == ("APPLIED", request_id, body)
    order = get_work_order(db, order_id)
    assert order.status == "IN_PROGRESS"
    assert [op.status for op in order.operations] == ["IN_PROGRESS", "RELEASED", "RELEASED", "RELEASED"]
    for index, total in enumerate((2, 1, 1, 1)):
        event = for_operation(order, order.operations[index], total)
        assert process_event(db, event).result == "PROCESSED"
    assert process_event(db, event).result == "DUPLICATE"
    assert order.status == "COMPLETED" and order.completed_qty == 1
    assert db.scalar(select(MesReconciliation)).result == "MATCHED"
    balances = {code: db.get(StockBalance, item_id).on_hand for code, item_id in items.items()}
    assert balances == {"BANT-HAM": 9, "KUTU-BOS": 9, "BANT-KESILMIS": 0, "KUTU-BANTLI": 0, "KUTU-MAVI": 1}
    assert list(db.scalars(select(StockMove).where(StockMove.ref_id == str(order.operations[2].id)))) == []
    assert len(list(db.scalars(select(StockMove).where(
        StockMove.item_id == items["KUTU-MAVI"], StockMove.move_type == "RECEIPT")))) == 1


def test_wrong_units_and_stock_mismatch_require_review(pilot_db):
    db = pilot_db
    order, items = seed_pilot(db)
    order_id = order.id
    outbox.request_release(db, order, order.version, "pilot-test")
    assert outbox.process_one_outbox(MockMesGateway())
    db.expire_all()
    order = get_work_order(db, order_id)
    wrong = for_operation(order, order.operations[0], 2, unit="kutu")
    assert process_event(db, wrong).result == "WARNING"
    duplicate = process_event(db, wrong)
    assert (duplicate.result, duplicate.original_result) == ("DUPLICATE", "WARNING")
    assert order.operations[0].completed_qty == 0
    db.get(StockBalance, items["KUTU-BOS"]).on_hand = Decimal(0)
    db.commit()
    for index, total in enumerate((2, 1, 1, 1)):
        process_event(db, for_operation(order, order.operations[index], total))
    assert order.status == "IN_PROGRESS" and order.reconciliation_flag and order.stock_mismatch
    with pytest.raises(HTTPException) as error:
        reconcile_work_order(db, order, order.version, "pilot-test", reason="Sayaçlar kontrol edildi.")
    assert error.value.detail["code"] == "RECONCILIATION_REQUIRED"
    db.get(StockBalance, items["KUTU-BOS"]).on_hand = Decimal(3)
    db.commit()
    result = reconcile_work_order(db, order, order.version, "pilot-test", reason="Stok ve sayaçlar kontrol edildi.")
    assert result.result == "MATCHED"
    assert order.status == "COMPLETED" and not order.reconciliation_flag


def test_missing_empty_box_stock_blocks_pilot_release(pilot_db):
    db = pilot_db
    order, items = seed_pilot(db)
    db.get(StockBalance, items["KUTU-BOS"]).on_hand = Decimal(0)
    db.commit()
    with pytest.raises(HTTPException) as error:
        outbox.request_release(db, order, order.version, "pilot-test")
    assert error.value.detail["code"] == "MATERIALS_INSUFFICIENT"
    assert db.scalar(select(MesOutbox)) is None
    assert order.status == "PLANNED"


def test_definite_rejection_retry_gets_new_id_and_preserves_route(pilot_db):
    db = pilot_db
    order, _ = seed_pilot(db)
    order_id = order.id
    _, first = outbox.request_release(db, order, order.version, "pilot-test")
    first_id = first.id
    gateway = MockMesGateway()
    gateway.queue_result("REJECTED", "ITEM_UNKNOWN")
    assert outbox.process_one_outbox(gateway)
    db.expire_all()
    order = get_work_order(db, order_id)
    first = db.get(MesOutbox, first_id)
    assert (order.status, first.status, first.result) == ("PLANNED", "FAILED", "REJECTED")
    retry = outbox.retry_outbox(db, first, order.version, "pilot-test")
    assert retry.request_id != first.request_id
    assert retry.payload["operations"] == first.payload["operations"]
    assert retry.pilot_materials == first.pilot_materials
    assert outbox.process_one_outbox(gateway)
    db.expire_all()
    assert get_work_order(db, order_id).status == "RELEASED"
