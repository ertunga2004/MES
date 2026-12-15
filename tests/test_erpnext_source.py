from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.config import AppConfig
from mes_web.erpnext import client, hooks, source
from mes_web.erpnext.errors import ErpResponseError, ErpUnavailable
from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.stations import bantlama, bridge
from mes_web.stations.kayit import Kayit
from mes_web.stations.routes import build_station_router
from test_erpnext_mapper import bom, erp_order
from test_stations import _Sink
from tools import paket_emri_yukle


BOX = {"productCode": "BOX-RED", "productColor": "red", "quantity": 3}
PACKAGE = {
    "orderId": "PACKAGE",
    "productCode": "PKT-A",
    "quantity": 2,
    "materials": [{"itemCode": "BOX-RED", "itemType": "box", "color": "red", "qtyPerUnit": 1}],
    "operations": [{"opNo": 10, "stationId": "station2", "operationName": "Paketle", "standardTimeSec": 12}],
}


class ErpNextSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.manager = OeeRuntimeStateManager(Path(directory.name) / "state.json")
        self.manager.write_state(default_runtime_state())
        self.config = replace(AppConfig.from_env(), work_order_source="erpnext", kip="gercek")
        self.enterContext(patch("mes_web.erpnext.source._ENV_FILE", Path(directory.name) / ".env"))
        self.erp = Mock(spec=client.ErpNextClient)
        self.erp.list_open_work_orders.return_value = []
        self.erp.get_bom_items.return_value = bom()
        self.documents = {}
        self.erp.get_work_order.side_effect = self.documents.__getitem__
        factory = self.enterContext(patch.object(client, "ErpNextClient"))
        factory.return_value.__enter__.return_value = self.erp
        self.sink = _Sink()
        self.kayit = Kayit(lambda: self.manager, lambda: self.sink, lambda: datetime.now().astimezone().isoformat())

    def test_poll_keeps_active_file_package_and_unlisted_erp_orders(self) -> None:
        self.manager.import_work_orders([
            {**BOX, "orderId": "ACTIVE"},
            {**BOX, "orderId": "FILE"},
            PACKAGE,
            {**BOX, "orderId": "ERP-OLD", "erpnext": {"name": "ERP-OLD"}},
        ])
        self.manager.start_work_order("ACTIVE", operator_code="OP-1")
        self.documents.update(
            {"ERP-OLD": {"name": "ERP-OLD", "docstatus": 1, "status": "Not Started"},
             "ERP-NEW": {**erp_order("ERP-NEW"), "docstatus": 1, "status": "Not Started"}}
        )
        self.erp.list_open_work_orders.return_value = [{"name": "ERP-NEW"}]
        with patch.object(self.manager, "import_work_orders", wraps=self.manager.import_work_orders) as imported:
            self.assertTrue(hooks.poll(self.manager, self.config))
            self.assertIs(imported.call_args.kwargs["replace_existing"], False)

        orders = self.manager.read_state()["workOrders"]
        self.assertEqual(orders["activeOrderId"], "ACTIVE")
        self.assertEqual(orders["orderSequence"], ["ACTIVE", "FILE", "PACKAGE", "ERP-OLD", "ERP-NEW"])
        self.assertEqual([orders["ordersById"][name]["status"] for name in orders["orderSequence"]],
                         ["active", "queued", "queued", "queued", "queued"])
        with patch.object(self.manager, "import_work_orders") as imported:
            self.assertFalse(hooks.poll(self.manager, self.config))
            imported.assert_not_called()
        self.assertEqual(self.manager.read_state()["workOrders"], orders)

    def test_empty_or_offline_keeps_queue_and_exposes_cached_connection_status(self) -> None:
        self.manager.import_work_orders([{**BOX, "orderId": "FILE"}, PACKAGE])
        before = self.manager.read_state()
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink,
                                                lambda: "", self.manager.path.parent))
        with TestClient(app) as api, patch.object(self.manager, "import_work_orders") as imported:
            self.assertFalse(hooks.poll(self.manager, self.config))
            connected = api.get("/api/v2/erpnext").json()
            self.assertEqual(connected["durum"], "connected")
            self.erp.list_open_work_orders.side_effect = ErpResponseError("denied", status_code=403)
            self.assertFalse(hooks.poll(self.manager, self.config))
            self.assertEqual(api.get("/api/v2/erpnext").json()["durum"], "degraded")
            self.erp.list_open_work_orders.side_effect = ErpUnavailable("offline")
            self.assertFalse(hooks.poll(self.manager, self.config))
            offline = api.get("/api/v2/erpnext").json()
            self.assertEqual(offline["durum"], "offline")
            self.assertEqual(offline["son_basarili_yoklama"], connected["son_basarili_yoklama"])
            imported.assert_not_called()
        self.assertEqual(self.manager.read_state(), before)

    def test_drops_only_confirmed_queued_erp_orders(self) -> None:
        states = {
            "CANCELLED": {"docstatus": 2},
            "CLOSED": {"docstatus": 1, "status": "Closed"},
            "STOPPED": {"docstatus": 1, "status": "Stopped"},
            "COMPLETED": {"docstatus": 1, "status": "Completed"},
            "OPEN": {"docstatus": 1, "status": "Not Started"},
        }
        ids = (*states, "MISSING")
        self.manager.import_work_orders([{**BOX, "orderId": name, "erpnext": {"name": name}} for name in ids])
        self.documents.update({name: {"name": name, **state} for name, state in states.items()})
        self.documents["STALE"] = {**erp_order("STALE"), "docstatus": 2}
        self.erp.list_open_work_orders.return_value = [{"name": "STALE"}]

        def read(name):
            if name == "MISSING":
                raise ErpResponseError("not found", status_code=404)
            return self.documents[name]

        self.erp.get_work_order.side_effect = read
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["workOrders"]["orderSequence"], ["OPEN", "MISSING"])
        self.assertEqual(source.for_manager(self.manager).status()["durum"], "degraded")

    def _start_cutting(self, count: int) -> None:
        self.manager.import_work_orders([{**BOX, "orderId": "ERP", "erpnext": {"name": "ERP"}}])
        self.manager.apply_control("shift_start")
        bridge.basla_kaydi(self.kayit, self.manager, "kesim", {"order_id": "ERP", "request_id": "start"})
        for index in range(count):
            bridge.kesim_kaydi(self.kayit, request_id=f"cut-{index}")
        self.documents["ERP"] = {"name": "ERP", "docstatus": 2}
        source.for_manager(self.manager).kayit = self.kayit
        self.addCleanup(setattr, source.for_manager(self.manager), "kayit", None)

    def test_cancelled_active_order_warns_once_and_never_starts_another_station(self) -> None:
        self.manager.import_work_orders([{**BOX, "orderId": "ERP", "erpnext": {"name": "ERP"}}])
        self.manager.apply_control("shift_start")
        self.manager.start_work_order("ERP", operator_code="OP-1")
        self.documents["ERP"] = {"name": "ERP", "docstatus": 2}
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink,
                                                lambda: "", self.manager.path.parent))
        with TestClient(app) as api:
            self.assertTrue(hooks.poll(self.manager, self.config))
            self.assertFalse(hooks.poll(self.manager, self.config))
            progress = api.get("/api/v2/istasyonlar").json()["progress"]["order"]
            self.assertTrue(progress["erp_iptal"])
            self.assertEqual(progress["uyari"], bridge.ERP_IPTAL_UYARISI)
            blocked = api.post("/api/v2/istasyonlar/bantlama/basla", json={"request_id": "start-tape"})
            self.assertEqual((blocked.status_code, blocked.json()["detail"]), (409, "ERP_IPTAL"))
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["activeOrderId"], "ERP")
        [event] = state["stations"]["events"]
        self.assertEqual(event["event_type_id"], 53)
        self.assertEqual(event["ts"], state["stations"]["orders"]["ERP"]["erp_iptal_at"])
        [(code, excel)] = self.sink.events
        self.assertEqual(code, "erpnext_emir_iptal")
        self.assertIn(bridge.ERP_IPTAL_UYARISI, excel["note"])

    def test_queued_order_403_does_not_block_confirmed_active_cancellation(self) -> None:
        self._start_cutting(0)
        self.manager.import_work_orders(
            [{**BOX, "orderId": "DENIED", "erpnext": {"name": "DENIED"}}], replace_existing=False
        )

        def read(name):
            if name == "DENIED":
                raise ErpResponseError("denied", status_code=403)
            return self.documents[name]

        self.erp.get_work_order.side_effect = read
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertFalse(hooks.poll(self.manager, self.config))
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["orderSequence"], ["ERP", "DENIED"])
        self.assertEqual(state["workOrders"]["ordersById"]["DENIED"]["status"], "queued")
        self.assertEqual(state["workOrders"]["activeOrderId"], "ERP")
        self.assertTrue(state["stations"]["orders"]["ERP"]["erp_iptal"])
        self.assertEqual(sum(event["event_type_id"] == 53 for event in state["stations"]["events"]), 1)
        self.assertEqual(source.for_manager(self.manager).status()["durum"], "degraded")

    def test_new_order_or_bom_403_does_not_block_other_documents(self) -> None:
        self._start_cutting(0)
        self.documents.update({name: {**erp_order(name), "docstatus": 1} for name in ("DENIED-BOM", "GOOD")})
        self.erp.list_open_work_orders.return_value = [{"name": name} for name in ("DENIED-ORDER", "DENIED-BOM", "GOOD")]

        def read_order(name):
            if name == "DENIED-ORDER":
                raise ErpResponseError("denied", status_code=403)
            return self.documents[name]

        def read_bom(name):
            if name == "BOM-DENIED-BOM":
                raise ErpResponseError("denied", status_code=403)
            return bom()

        self.erp.get_work_order.side_effect = read_order
        self.erp.get_bom_items.side_effect = read_bom
        with self.assertLogs("mes_web.erpnext.mapper", level="WARNING"):
            self.assertTrue(hooks.poll(self.manager, self.config))
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["orderSequence"], ["ERP", "GOOD"])
        self.assertTrue(state["stations"]["orders"]["ERP"]["erp_iptal"])
        self.assertEqual(source.for_manager(self.manager).status()["durum"], "degraded")

    def test_cancelled_cut_waits_for_new_live_idle_and_counted_state(self) -> None:
        self._start_cutting(3)
        self.assertTrue(hooks.poll(self.manager, self.config))
        state = self.manager.read_state()
        self.assertTrue(bridge.progress(state)["order"]["istasyonlar"]["kesim"]["bitir_acik"])
        cancelled = datetime.fromisoformat(state["stations"]["orders"]["ERP"]["erp_iptal_at"])
        older = (cancelled - timedelta(seconds=1)).isoformat()
        newer = (cancelled + timedelta(seconds=1)).isoformat()
        settled = {"izin": 0, "busy": 0, "boot": "B1", "n": 3, "at": newer}

        def device(live: dict, *, counted_boot: str = "B1", counted_n: int = 3) -> None:
            def apply(state):
                state["stations"]["giyotin_durum"] = {
                    "son": {**settled, "boot": "RETAINED", "izin": 1},
                    "canli": live, "sayilan_boot": counted_boot, "sayilan_n": counted_n,
                }
                return None, True
            self.manager.edit_stations(apply)

        for live, boot, n in (({**settled, "at": older}, "B1", 3),
                              ({**settled, "izin": 1}, "B1", 3),
                              ({**settled, "busy": 1}, "B1", 3),
                              (settled, "OLD", 3), (settled, "B1", 2)):
            with self.subTest(live=live, counted=(boot, n)):
                device(live, counted_boot=boot, counted_n=n)
                with self.assertRaisesRegex(ValueError, "GIYOTIN_SONUC_BEKLENIYOR"):
                    bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish"})
        device(settled)
        bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish"})
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 3})

    def test_cancelled_cut_returns_all_seven_cuts_once(self) -> None:
        self._start_cutting(7)
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"].get("red", 0), 0)

        def settle(state):
            cancelled = datetime.fromisoformat(state["stations"]["orders"]["ERP"]["erp_iptal_at"])
            state["stations"]["giyotin_durum"] = {
                "canli": {"izin": 0, "busy": 0, "boot": "B1", "n": 7,
                          "at": (cancelled + timedelta(seconds=1)).isoformat()},
                "sayilan_boot": "B1", "sayilan_n": 7,
            }
            return None, True

        self.manager.edit_stations(settle)
        bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish-seven"})
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"]["red"], 7)
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"]["red"], 7)

    def test_cancelled_cut_with_no_up_can_finish_at_new_boot_baseline(self) -> None:
        self._start_cutting(0)
        self.assertTrue(hooks.poll(self.manager, self.config))

        def apply(state):
            cancelled = datetime.fromisoformat(state["stations"]["orders"]["ERP"]["erp_iptal_at"])
            state["stations"]["giyotin_durum"] = {
                "canli": {"izin": 0, "busy": 0, "boot": "B2", "n": 7,
                          "at": (cancelled + timedelta(seconds=1)).isoformat()},
                "sayilan_boot": "B2", "sayilan_n": 7,
            }
            return None, True

        self.manager.edit_stations(apply)
        bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish"})
        state = self.manager.read_state()["stations"]
        self.assertEqual(state["orders"]["ERP"]["kesim"]["durum"], "bitti")
        self.assertEqual(state["ara_stok"].get("red", 0), 0)

    def test_cancel_after_cut_returns_allocated_band_once_when_taping_has_not_started(self) -> None:
        self._start_cutting(7)
        bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish"})
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 1})
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 7})

    def test_cancelled_taping_completes_open_box_and_returns_unused_band(self) -> None:
        self._start_cutting(7)
        bridge.bitir_kaydi(self.kayit, "kesim", {"request_id": "finish"})
        bridge.basla_kaydi(self.kayit, self.manager, "bantlama", {"request_id": "start-tape"})
        bantlama.adim_kaydi(self.kayit, adim=1, request_id="box-1")
        self.assertTrue(hooks.poll(self.manager, self.config))
        with self.assertRaisesRegex(ValueError, "ACIK_KUTU"):
            bridge.bitir_kaydi(self.kayit, "bantlama", {"request_id": "finish-tape"})
        for step in range(2, 6):
            bantlama.adim_kaydi(self.kayit, adim=step, request_id=f"box-{step}")
        with self.assertRaisesRegex(ValueError, "ERP_IPTAL"):
            bantlama.adim_kaydi(self.kayit, adim=1, request_id="box-2-start")
        bridge.bitir_kaydi(self.kayit, "bantlama", {"request_id": "finish-tape"})
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 5})

    def test_package_loader_sends_only_packages_and_keeps_erp_queue(self) -> None:
        self.manager.import_work_orders([{**BOX, "orderId": "ERP", "erpnext": {"name": "ERP"}}])
        fixture = self.manager.path.with_name("orders.json")
        fixture.write_text(json.dumps({"orders": [{**BOX, "orderId": "FILE"},
                                                   {**PACKAGE, "erpnext": {"name": "SHOULD-BE-CLEARED"}}]}),
                           encoding="utf-8")

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual((request.url.host, request.method, request.url.path),
                             ("127.0.0.1", "POST", paket_emri_yukle.IMPORT_PATH))
            payload = json.loads(request.content)
            self.assertEqual(payload, {"orders": [{**PACKAGE, "erpnext": {}}], "replace_existing": False})
            self.manager.import_work_orders(payload["orders"], replace_existing=payload["replace_existing"])
            return httpx.Response(200)

        self.assertEqual(paket_emri_yukle.yukle(fixture, 8080, transport=httpx.MockTransport(handler)), 1)
        self.assertEqual(self.manager.read_state()["workOrders"]["orderSequence"], ["ERP", "PACKAGE"])
