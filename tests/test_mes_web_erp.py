import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from mes_web import app as app_module
from mes_web.config import AppConfig
from mes_web.erp_contract import PILOT_STATIONS
from mes_web.erp_delivery import ErpSettings, deliver_next_event, signed_headers
from mes_web.line_dashboard import station_progress
from mes_web.mqtt_runtime import MqttIngestClient
from mes_web.oee_state import OeeRuntimeStateManager
from mes_web.station_access import RELEASE_ROUTE_PATH
from mes_web.tablet_production import board_for_order


CENTERS = dict(zip(PILOT_STATIONS, ("GIYOTIN-01", "BANTLAMA-01", "KONVEYOR-01", "PAKETLEME-01")))
OUTPUTS = dict(zip(PILOT_STATIONS, ("BANT-KESILMIS", "KUTU-BANTLI", "KUTU-BANTLI", "KUTU-MAVI")))
CATALOG = {"work_centers": {code: station for station, code in CENTERS.items()},
           "products": {"KUTU-MAVI": {"color": "blue", "outputs": OUTPUTS}}}
ORDER = "WO-2026-000123"
TOKEN = "test-command-token"
SECRET = "dev-only-example-secret"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SETTINGS = ErpSettings(httpx.URL("http://127.0.0.1:8000/api/mes/events"), TOKEN, SECRET, CATALOG)


def release_body():
    return {
        "contract_version": "3", "request_id": str(uuid4()), "command": "RELEASE_ROUTE",
        "issued_at": "2026-11-29T08:15:30Z", "work_order_no": ORDER, "product_code": "KUTU-MAVI",
        "product_color": "blue", "target_qty": 1, "unit": "adet",
        "operations": [
            {"operation_seq": index, "mes_job_id": f"{ORDER}-{station.upper()}",
             "work_center_code": CENTERS[station], "station_code": station, "target_qty": 2 if index == 1 else 1,
             "unit": "adet", "step_type": "PASS_THROUGH" if station == "konveyor" else "TRANSFORM",
             "output_item_code": OUTPUTS[station]}
            for index, station in enumerate(PILOT_STATIONS, 1)
        ],
    }


class ErpReleaseTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "state.json"
        self.manager = OeeRuntimeStateManager(self.path)
        self.enterContext(patch.dict(os.environ, {
            "MES_WEB_WORKSPACE_ACCESS_ENABLED": "1",
            "MES_WEB_WORKSPACE_STATE_PATH": str(root / "workspace.sqlite"),
            "MES_WEB_WORKSPACE_DEMO_DATA": "0",
        }))
        self.enterContext(patch.object(app_module, "oee_state_manager", self.manager))
        self.enterContext(patch.object(app_module.runtime_service, "erp", SETTINGS))
        self.store = self.enterContext(patch.object(app_module, "store"))
        self.app = app_module.create_app()
        self.client = self.make_client("https://mes.local")

    def make_client(self, url):
        client = TestClient(self.app, base_url=url)
        self.addCleanup(client.close)
        return client

    def test_release_persists_four_station_jobs_without_starting_and_replays_after_restart(self):
        self.manager.import_work_orders([{"order_id": "LOCAL", "quantity": 3}])
        body = release_body()
        response = self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["result"], "APPLIED")
        self.store.refresh_oee_runtime_state.assert_called_once()

        restarted = OeeRuntimeStateManager(self.path)
        state = restarted.read_state()
        self.assertEqual(state["workOrders"]["activeOrderId"], "")
        self.assertEqual(state["workOrders"]["orderSequence"], ["LOCAL", ORDER])
        self.assertEqual(state["erpIntegration"]["events"], {})
        status, replay, changed = restarted.release_erp_route(body, CATALOG)
        self.assertEqual((status, replay, changed), (200, response.json(), False))
        conflict = self.client.post(RELEASE_ROUTE_PATH, json={**body, "target_qty": 2}, headers=AUTH)
        self.assertEqual((conflict.status_code, conflict.json()["error"]["code"]), (409, "IDEMPOTENCY_CONFLICT"))
        new_id_same_order = self.client.post(RELEASE_ROUTE_PATH, json=release_body(), headers=AUTH)
        self.assertEqual((new_id_same_order.status_code, new_id_same_order.json()["applied_at_utc"]),
                         (200, response.json()["applied_at_utc"]))
        changed_route = release_body()
        changed_route["operations"][0]["mes_job_id"] += "-X"
        conflict = self.client.post(RELEASE_ROUTE_PATH, json=changed_route, headers=AUTH)
        self.assertEqual((conflict.status_code, conflict.json()["error"]["code"]), (409, "INVALID_WORK_ORDER_STATE"))

        restarted.import_work_orders([{"order_id": "OTHER", "quantity": 2}], replace_existing=True)
        with self.assertRaisesRegex(ValueError, "ERP_WORK_ORDER_IMMUTABLE"):
            restarted.import_work_orders([{"order_id": ORDER, "quantity": 3}])
        restarted.start_work_order(ORDER)
        state = restarted.read_state()
        for operation in body["operations"]:
            board = board_for_order(state, operation["station_code"])
            self.assertEqual(board["erpOrder"]["stationOrderId"], operation["mes_job_id"])

    def test_pr11_v3_release_maps_all_kiosks_and_replays_without_duplicates(self):
        fixture = Path(__file__).with_name("fixtures") / "at_zeze_pr11_release_v3.json"
        body = json.loads(fixture.read_text(encoding="utf-8"))
        order_id = body["work_order_no"]

        first = self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual((first.json()["result"], first.json()["work_order_state"]), ("APPLIED", "RELEASED"))
        before = self.manager.read_state()
        self.assertEqual(before["workOrders"]["activeOrderId"], "")
        self.assertEqual(before["erpIntegration"]["events"], {})

        repeat = self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH)
        self.assertEqual((repeat.status_code, repeat.json()), (200, first.json()))
        self.assertEqual(self.manager.read_state(), before)
        self.assertEqual(before["workOrders"]["orderSequence"], [order_id])

        self.manager.start_work_order(order_id)
        state = self.manager.read_state()
        route = state["workOrders"]["ordersById"][order_id]["stationOrders"]
        self.assertEqual(set(route), {"giyotin", "bantlama", "konveyor", "paketleme"})
        for operation in body["operations"]:
            station = operation["station_code"]
            with self.subTest(station=station):
                response = self.client.get(f"/api/workspace/tablet/{station}")
                self.assertEqual(response.status_code, 200, response.text)
                board = response.json()
                self.assertEqual(board["erpOrder"]["stationOrderId"], operation["mes_job_id"])
                self.assertEqual(board["erpOrder"]["operationSeq"], operation["operation_seq"])
                self.assertEqual(board["stationProgress"]["target"], operation["target_qty"])
                self.assertEqual(board["stationProgress"]["unit"], operation["unit"])
                self.assertEqual(board["stationProgress"]["completed"], 0)
                self.assertEqual(route[station]["target_qty"], operation["target_qty"])
                if station == "giyotin":
                    self.assertEqual(board["giyotinOrders"]["pending"][0]["operationSeq"], operation["operation_seq"])

    def test_three_box_packages_keep_all_four_recipe_targets_after_activation(self):
        product = {"color": "yellow", "outputs": {**OUTPUTS, "paketleme": "PKT-B-SARI"},
                   "boxes_per_package": 3}
        catalog = {**CATALOG, "products": {"PKT-B-SARI": product}}
        body = release_body()
        body.update(product_code="PKT-B-SARI", product_color="yellow", target_qty=30)
        targets = (180, 90, 90, 30)
        for operation, target in zip(body["operations"], targets, strict=True):
            operation.update(target_qty=target, output_item_code=product["outputs"][operation["station_code"]])

        status, response, changed = self.manager.release_erp_route(body, catalog)
        self.assertEqual((status, response["result"], changed), (200, "APPLIED", True), response)
        self.manager.start_work_order(ORDER)
        state = OeeRuntimeStateManager(self.path).read_state()
        order = state["workOrders"]["ordersById"][ORDER]
        self.assertEqual(order["quantity"], 30)
        for operation, target in zip(body["operations"], targets, strict=True):
            station = operation["station_code"]
            board = board_for_order(state, station)
            self.assertEqual(board["erpOrder"]["stationOrderId"], operation["mes_job_id"])
            self.assertEqual(station_progress(station, board, order)["target"], target)
        self.assertEqual(board_for_order(state, "paketleme")["goals"]["yellow"], 90)

    def test_three_verified_boxes_emit_one_package_on_seal(self):
        product = {"color": "blue", "outputs": OUTPUTS, "boxes_per_package": 3}
        catalog = {**CATALOG, "products": {"KUTU-MAVI": product}}
        body = release_body()
        for op, target in zip(body["operations"], (6, 3, 3, 1), strict=True):
            op["target_qty"] = target
        status, response, _ = self.manager.release_erp_route(body, catalog)
        self.assertEqual(status, 200, response)
        self.manager.start_work_order(ORDER)
        key = board_for_order(self.manager.read_state(), "giyotin")["erpOrder"]["key"]

        def action(station, name, **fields):
            return self.manager.edit_tablet_production(
                station, name, {"orderKey": key, **fields}, {"operator": "Preview", "startedAt": 1}
            )

        action("giyotin", "cut", requestId="cut-6", orderId=ORDER, color="blue", count=6,
               length=100, lot="TEST", result="good", shield=True)
        self.manager.receive_tablet_boxes({"orderKey": key, "reference": "DEPOT-3", "quantity": 3},
                                          {"operator": "Preview"}, workspace_shift=False)
        for index in range(3):
            box = f"BOX-{index}"
            action("bantlama", "start", box=box, color="blue")
            for step in range(5):
                action("bantlama", "step", activeBoxId=box, index=step, checked=True)
            action("bantlama", "finish", activeBoxId=box, outcome="good")
            action("konveyor", "manual-exit", box=box, observedColor="blue", delivered=True, reason="Preview")
            action("paketleme", "pack", box=box, size="P3", count=1, label=f"TEST-{index}", weight=80, protected=True)
        action("paketleme", "seal", confirmed=True)
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["ordersById"][ORDER]["status"], "completed")
        closure = state["cuttingWorkflow"]["tabletRuns"][key]["erpClosure"]
        self.assertEqual(closure["quality_summary"]["GOOD"], 1)
        self.assertEqual(len(closure["station_flow"]), 1)
        self.store.get_dashboard_snapshot.return_value = app_module.runtime_service.store.get_dashboard_snapshot(
            app_module.config.module_id
        )
        panel = self.client.get("/api/workspace/line")
        self.assertEqual(panel.status_code, 200, panel.text)
        completed = next(row for row in panel.json()["completed"] if row["id"] == ORDER)
        self.assertEqual((completed["good"], completed["target"]), (1, 1))
        packages = [json.loads(row["body"]) for row in state["erpIntegration"]["events"].values()]
        packages = [event for event in packages if event["mes_job_id"] == body["operations"][-1]["mes_job_id"]]
        self.assertEqual([(event["event_type"], event["payload"]["completed_qty_total"]) for event in packages],
                         [("TARGET_REACHED", 1)])

    def test_conveyor_shows_live_sensor_count_before_any_box_is_matched(self):
        catalog = {**CATALOG, "products": {
            "KUTU-MAVI": {**CATALOG["products"]["KUTU-MAVI"], "boxes_per_package": 3},
        }}
        body = release_body()
        body["target_qty"] = 3
        for operation, target in zip(body["operations"], (18, 9, 9, 3), strict=True):
            operation["target_qty"] = target
        self.assertEqual(self.manager.release_erp_route(body, catalog)[0], 200)
        self.manager.start_work_order(ORDER)
        self.manager.apply_control("shift_start")
        config = AppConfig()
        mqtt = MqttIngestClient(config, self.store, oee_state_manager=self.manager)
        url = "/api/workspace/tablet/konveyor"

        def mega(payload):
            mqtt._on_message(None, None, SimpleNamespace(topic=config.topics["logs"], payload=payload, retain=False))

        for index in (1, 2):
            measurement = f"MEGA|TCS3200|STATE=MEASURING|ITEM_ID={index}|MEASURE_ID={index}|FINAL=MAVI"
            mega(measurement)
            mega(measurement)
            # The kiosk must count the reading immediately, even with no Bantlama handoff.
            board = self.client.get(url).json()
            progress = board["stationProgress"]
            self.assertEqual((progress["sensorCount"], progress["completed"], progress["target"]), (index, 0, 9))
            self.assertEqual(board["lineMeasurements"], [])
            mega(f"MEGA|AUTO|QUEUE=ENQ|ITEM_ID={index}|MEASURE_ID={index}|COLOR=MAVI|TRAVEL_MS=50")
            mega(f"MEGA|ROBOT|EVENT=RELEASED|ITEM_ID={index}|MEASURE_ID={index}")

        persisted = OeeRuntimeStateManager(self.path).read_state()
        self.assertEqual(persisted["counts"]["good"], 2)
        self.assertEqual(persisted["erpIntegration"]["events"], {})
        self.assertEqual(board_for_order(persisted, "konveyor")["sensorCount"], 2)

    def test_validation_and_access_reject_partial_routes_and_persist_definitive_rejections(self):
        body = release_body()
        self.assertEqual(self.client.post(RELEASE_ROUTE_PATH, json=body).status_code, 401)
        tablet = self.make_client("https://mes.local:18783")
        self.assertEqual(tablet.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH).status_code, 403)
        lan = self.make_client("http://mes.local")
        self.assertEqual(lan.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH).status_code, 403)
        with patch.object(app_module.runtime_service, "erp", None):
            self.assertEqual(self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH).status_code, 404)
        body["operations"].pop()
        response = self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["result"], "REJECTED")
        restarted = OeeRuntimeStateManager(self.path)
        self.assertEqual(restarted.read_state()["workOrders"]["ordersById"], {})
        self.assertEqual(restarted.release_erp_route(body, CATALOG), (422, response.json(), False))
        unsupported = self.client.post(RELEASE_ROUTE_PATH, json={**release_body(), "contract_version": "2"}, headers=AUTH)
        self.assertEqual((unsupported.status_code, unsupported.json()["error"]["code"]),
                         (422, "UNSUPPORTED_CONTRACT_VERSION"))

    def test_simultaneous_releases_apply_only_once_and_failed_write_is_retryable(self):
        body = release_body()
        with patch.object(self.manager, "write_state", side_effect=OSError("disk failure")):
            response = self.client.post(RELEASE_ROUTE_PATH, json=body, headers=AUTH)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("result", response.json())
        self.assertFalse(self.path.exists())
        with ThreadPoolExecutor(max_workers=3) as executor:
            results = list(executor.map(lambda _: self.manager.release_erp_route(body, CATALOG), range(3)))
        self.assertEqual(sum(result[2] for result in results), 1)
        self.assertEqual([result[1] for result in results], [results[0][1]] * 3)
        self.assertEqual(self.manager.read_state()["workOrders"]["orderSequence"], [ORDER])


class ErpDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def test_three_boxes_produce_one_package_and_one_erp_receipt_event(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        manager = OeeRuntimeStateManager(root / "runtime.json")
        body = release_body()
        catalog = {**CATALOG, "products": {
            "KUTU-MAVI": {**CATALOG["products"]["KUTU-MAVI"], "boxes_per_package": 3},
        }}
        targets = (6, 3, 3, 1)
        for operation, target in zip(body["operations"], targets):
            operation["target_qty"] = target
        self.assertEqual(manager.release_erp_route(body, catalog)[0], 200)
        self.assertFalse(manager.release_erp_route(body, catalog)[2])
        manager.start_work_order(ORDER)
        state = manager.read_state()
        order = state["workOrders"]["ordersById"][ORDER]
        order_key = board_for_order(state, "giyotin")["erpOrder"]["key"]
        shift = {"operator": "Test", "startedAt": int(time.time() * 1000)}

        def action(station, name, **fields):
            manager.edit_tablet_production(station, name, {"orderKey": order_key, **fields}, shift)

        for station, target in zip(PILOT_STATIONS, targets):
            self.assertEqual(station_progress(station, board_for_order(state, station), order)["target"], target)
        action("giyotin", "cut", orderId=ORDER, color="blue", requestId="cuts",
               count=6, length=100, lot="BANT-1", result="good", shield=True)
        manager.receive_tablet_boxes({"orderKey": order_key, "reference": "DEPOT-1", "quantity": 3},
                                     shift, workspace_shift=False)
        for number in range(1, 4):
            box = f"BOX-{number}"
            action("bantlama", "start", box=box, color="blue")
            for index in range(5):
                action("bantlama", "step", activeBoxId=box, index=index, checked=True)
            action("bantlama", "finish", activeBoxId=box, outcome="good")
            action("konveyor", "manual-exit", box=box, observedColor="blue", reason="Test", delivered=True)
            action("paketleme", "pack", box=box, size="B", count=1, label=box, weight=100, protected=True)
            if number < 3:
                with self.assertRaisesRegex(HTTPException, "tüm renk hedeflerini"):
                    action("paketleme", "seal", confirmed=True)
        action("paketleme", "seal", confirmed=True)
        state = manager.read_state()
        order = state["workOrders"]["ordersById"][ORDER]
        self.assertEqual((order["status"], order["completedQty"]), ("completed", 1))
        events = [json.loads(row["body"]) for row in state["erpIntegration"]["events"].values()]
        packing_events = [event for event in events if event["mes_job_id"] == body["operations"][-1]["mes_job_id"]]
        self.assertEqual([(event["event_type"], event["payload"]["completed_qty_total"])
                          for event in packing_events], [("TARGET_REACHED", 1)])

    def test_hmac_matches_contract_example(self):
        body = (b'{"contract_version":"1","source_event_id":"sim-1","mes_job_id":null,"event_type":"STATION_STATE",'
                b'"occurred_at_utc":"2026-11-28T10:15:30Z","payload":{"state":"online"}}')
        headers = signed_headers("/api/mes/events", body, SECRET, 1795860930)
        self.assertEqual(headers["X-ERP-Signature"],
                         "v1=b54084e79d31fbcdb80f35eef3d2fd5dd809d96da449bc04521733fd9a20ecfc")

    async def test_retried_warning_ack_keeps_event_in_attention(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        manager = OeeRuntimeStateManager(root / "runtime.json")
        manager.release_erp_route(release_body(), CATALOG)
        manager.start_work_order(ORDER)
        key = board_for_order(manager.read_state(), "giyotin")["erpOrder"]["key"]
        manager.edit_tablet_production("giyotin", "cut", {
            "orderKey": key, "requestId": "warning-cut", "orderId": ORDER, "color": "blue",
            "count": 1, "length": 100, "lot": "BANT-1", "result": "good", "shield": True,
        }, {"operator": "giyotin", "startedAt": int(time.time() * 1000)})

        source_id = "giyotin:manual:warning-cut"

        def reply(request):
            return httpx.Response(200, json={
                "source_event_id": json.loads(request.content)["source_event_id"],
                "result": "DUPLICATE", "original_result": "WARNING",
            })

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            self.assertTrue(await deliver_next_event(SETTINGS, manager, client))
        row = manager.read_state()["erpIntegration"]["events"][source_id]
        self.assertEqual((row["status"], row["outcome"]), ("attention", "WARNING"))

    async def test_full_route_survives_outage_restart_and_lost_ack(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "runtime.json"
        manager = OeeRuntimeStateManager(path)
        manager.release_erp_route(release_body(), CATALOG)
        manager.start_work_order(ORDER)
        order_key = board_for_order(manager.read_state(), "giyotin")["erpOrder"]["key"]
        shift_start = int(time.time() * 1000)

        def action(station, name, **fields):
            return manager.edit_tablet_production(station, name, {"orderKey": order_key, **fields},
                                                  {"operator": station, "startedAt": shift_start})

        cut = dict(orderId=ORDER, color="blue", count=1, length=100, lot="BANT-1", result="good", shield=True)
        action("giyotin", "cut", requestId="cut-1", **cut)
        state = manager.read_state()
        order = state["workOrders"]["ordersById"][ORDER]
        for station, expected in {"giyotin": (1, 2), "bantlama": (0, 1), "konveyor": (0, 1), "paketleme": (0, 1)}.items():
            progress = station_progress(station, board_for_order(state, station), order)
            self.assertEqual((progress["completed"], progress["target"]), expected)
        action("giyotin", "cut", requestId="cut-2", **cut)
        action("giyotin", "cut", requestId="cut-2", **cut)
        manager.receive_tablet_boxes({"orderKey": order_key, "reference": "DEPOT-1", "quantity": 1},
                                     {"operator": "Depo"}, workspace_shift=False)
        action("bantlama", "start", box="BOX-1", color="blue")
        for index in range(5):
            action("bantlama", "step", activeBoxId="BOX-1", index=index, checked=True)
        action("bantlama", "finish", activeBoxId="BOX-1", outcome="good")
        config = AppConfig()
        mqtt = MqttIngestClient(config, self.enterContext(patch.object(app_module, "store")), oee_state_manager=manager)

        def mega(payload):
            mqtt._on_message(None, None, SimpleNamespace(topic=config.topics["logs"], payload=payload, retain=False))

        mega("MEGA|TCS3200|STATE=MEASURING|ITEM_ID=92|MEASURE_ID=802|FINAL=BLUE")
        mega("MEGA|AUTO|QUEUE=ENQ|ITEM_ID=92|MEASURE_ID=802|COLOR=BLUE|TRAVEL_MS=50")
        action("konveyor", "match", box="BOX-1", lineItemId="92", measurement="802")
        self.assertEqual(len(manager.read_state()["erpIntegration"]["events"]), 3)
        mega("MEGA|ROBOT|EVENT=RELEASED|ITEM_ID=92|MEASURE_ID=802")
        action("paketleme", "pack", box="BOX-1", size="S", count=1, label="ETK-1", weight=80, protected=True)
        self.assertEqual(len(manager.read_state()["erpIntegration"]["events"]), 4)
        action("paketleme", "seal", confirmed=True)
        action("paketleme", "seal", confirmed=True)
        before = manager.read_state()
        self.assertEqual(before["workOrders"]["ordersById"][ORDER]["status"], "completed")
        self.assertEqual(board_for_order(before, "paketleme")["erpDelivery"]["status"], "http_pending")
        events = before["erpIntegration"]["events"]
        self.assertEqual(len(events), 5)
        packing_id = before["cuttingWorkflow"]["tabletRuns"][order_key]["boxes"][0]["packingEvent"]["event_uid"]
        self.assertEqual(list(events)[-1], packing_id)

        attempts, received, stock_changes = [], {}, []
        now = 1795940000

        def accept_event(request):
            body = request.content
            timestamp = request.headers["X-ERP-Timestamp"]
            canonical = f"POST\n/api/mes/events\n{timestamp}\n{hashlib.sha256(body).hexdigest()}"
            self.assertEqual(request.headers["X-ERP-Signature"], "v1=" + hmac.digest(
                SECRET.encode(), canonical.encode(), "sha256").hex())
            event = json.loads(body)
            source = event["source_event_id"]
            self.assertEqual(event["contract_version"], "2")
            self.assertEqual(event["work_order_no"], ORDER)
            self.assertEqual(event["unit"], "adet")
            self.assertTrue(event["occurred_at_utc"].endswith("Z"))
            attempts.append((body, timestamp))
            if len(attempts) == 1:
                raise httpx.ConnectError("ERP down", request=request)
            outcome = "DUPLICATE" if source in received else "PROCESSED"
            if outcome == "PROCESSED":
                received[source] = event
                if source == packing_id:
                    stock_changes.append(event["payload"]["completed_qty_total"])
                    raise httpx.ReadTimeout("ERP committed, reply lost", request=request)
            return httpx.Response(200, json={"source_event_id": source, "result": outcome})

        async with httpx.AsyncClient(transport=httpx.MockTransport(accept_event)) as client:
            self.assertTrue(await deliver_next_event(SETTINGS, manager, client, clock=lambda: now))
            self.assertEqual(board_for_order(manager.read_state(), "paketleme")["erpDelivery"]["status"], "http_attention")
            self.assertFalse(await deliver_next_event(SETTINGS, manager, client, clock=lambda: now))
            manager = OeeRuntimeStateManager(path)
            now += 5
            while await deliver_next_event(SETTINGS, manager, client, clock=lambda: now):
                pass
            now += 5
            self.assertTrue(await deliver_next_event(SETTINGS, manager, client, clock=lambda: now))
            self.assertFalse(await deliver_next_event(SETTINGS, manager, client, clock=lambda: now))
        self.assertEqual(attempts[0][0], attempts[1][0])
        self.assertNotEqual(attempts[0][1], attempts[1][1])
        self.assertEqual(attempts[-2][0], attempts[-1][0])
        self.assertNotEqual(attempts[-2][1], attempts[-1][1])
        self.assertEqual(stock_changes, [1])
        self.assertEqual(
            [(event["operation_seq"], event["event_type"], event["payload"]["completed_qty_total"])
             for event in received.values()],
            [(1, "PROGRESS", 1), (1, "TARGET_REACHED", 2), (2, "TARGET_REACHED", 1),
             (3, "TARGET_REACHED", 1), (4, "TARGET_REACHED", 1)],
        )
        self.assertEqual([event["work_center_code"] for event in received.values()],
                         [CENTERS["giyotin"], *CENTERS.values()])
        self.assertEqual(board_for_order(manager.read_state(), "paketleme")["erpDelivery"]["status"], "http_delivered")
