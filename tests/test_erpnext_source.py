from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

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


BOX = {"productCode": "BOX-RED", "productColor": "red", "quantity": 3}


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

    def test_poll_keeps_active_file_and_unlisted_erp_orders(self) -> None:
        self.manager.import_work_orders([
            {**BOX, "orderId": "ACTIVE"},
            {**BOX, "orderId": "FILE"},
            {**BOX, "orderId": "FILE-2"},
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
        self.assertEqual(orders["orderSequence"], ["ACTIVE", "FILE", "FILE-2", "ERP-OLD", "ERP-NEW"])
        self.assertEqual([orders["ordersById"][name]["status"] for name in orders["orderSequence"]],
                         ["active", "queued", "queued", "queued", "queued"])
        with patch.object(self.manager, "import_work_orders") as imported:
            self.assertFalse(hooks.poll(self.manager, self.config))
            imported.assert_not_called()
        self.assertEqual(self.manager.read_state()["workOrders"], orders)

    def test_order_from_older_version_is_checked_again_before_it_can_start(self) -> None:
        self.manager.import_work_orders([
            {**BOX, "orderId": name, "erpnext": {"name": name, "creation": "2026-12-14 14:10:00.000000"}}
            for name in ("ERP-IYI", "ERP-ROTASIZ")
        ])
        self.documents.update({name: {**erp_order(name), "docstatus": 1, "status": "Not Started"}
                               for name in ("ERP-IYI", "ERP-ROTASIZ")})
        self.documents["ERP-ROTASIZ"]["operations"] = []
        self.erp.list_open_work_orders.return_value = [{"name": "ERP-IYI"}, {"name": "ERP-ROTASIZ"}]
        hooks.poll(self.manager, self.config)
        orders = self.manager.read_state()["workOrders"]
        self.assertEqual(orders["orderSequence"], ["ERP-IYI"])
        self.assertEqual(orders["ordersById"]["ERP-IYI"]["erpnext"]["planlanan_baslangic"], "2026-12-15 08:00:00")
        self.assertEqual(source.for_manager(self.manager).status()["durum"], "degraded")

    def test_empty_or_offline_keeps_queue_and_exposes_cached_connection_status(self) -> None:
        self.manager.import_work_orders([{**BOX, "orderId": "FILE"}, {**BOX, "orderId": "FILE-2"}])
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

    def test_every_cancelled_order_in_the_field_is_marked_once_and_starts_no_new_station(self) -> None:
        self._start_cutting(6)
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
        self.manager.import_work_orders([{**BOX, "orderId": "ERP-2", "erpnext": {"name": "ERP-2"}}], replace_existing=False)
        bridge.basla_kaydi(self.kayit, self.manager, "kesim", {"order_id": "ERP-2", "request_id": "start-2"})
        self.documents["ERP-2"] = {"name": "ERP-2", "docstatus": 1, "status": "Closed"}
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertFalse(hooks.poll(self.manager, self.config))
        state = self.manager.read_state()
        ozet = bridge.emir_ozeti(state, "ERP-2")
        self.assertEqual((ozet["erp_iptal"], ozet["uyari"]), (True, bridge.ERP_IPTAL_UYARISI))
        self.assertEqual([e["order_id"] for e in bridge.gunun_emirleri(state)], ["ERP-2"])  # yalniz istasyonu acik olan
        with self.assertRaisesRegex(ValueError, "ERP_IPTAL"):
            bridge.basla_kaydi(self.kayit, self.manager, "bantlama", {"order_id": "ERP", "request_id": "tape"})
        events = [e for e in state["stations"]["events"] if e["event_type_id"] == 53]
        self.assertEqual(sorted(e["order_id"] for e in events), ["ERP", "ERP-2"])
        self.assertEqual([e[0] for e in self.sink.events].count("erpnext_emir_iptal"), 2)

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
        self.assertEqual(state["stations"]["aktif"], {"kesim": "ERP"})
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
        self.assertTrue(bridge.emir_ozeti(state, "ERP")["istasyonlar"]["kesim"]["bitir_acik"])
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
                    bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
        device(settled)
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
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
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish-seven"})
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
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
        state = self.manager.read_state()["stations"]
        self.assertEqual(state["orders"]["ERP"]["kesim"]["durum"], "bitti")
        self.assertEqual(state["ara_stok"].get("red", 0), 0)

    def test_cancel_after_cut_returns_allocated_band_once_when_taping_has_not_started(self) -> None:
        self._start_cutting(7)
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 1})
        self.assertTrue(hooks.poll(self.manager, self.config))
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 7})

    def test_cancelled_taping_completes_open_box_and_returns_unused_band(self) -> None:
        self._start_cutting(7)
        bridge.bitir_kaydi(self.kayit, self.manager, "kesim", {"request_id": "finish"})
        bridge.basla_kaydi(self.kayit, self.manager, "bantlama", {"request_id": "start-tape", "order_id": "ERP"})
        bantlama.adim_kaydi(self.kayit, adim=1, request_id="box-1")
        self.assertTrue(hooks.poll(self.manager, self.config))
        with self.assertRaisesRegex(ValueError, "ACIK_KUTU"):
            bridge.bitir_kaydi(self.kayit, self.manager, "bantlama", {"request_id": "finish-tape"})
        for step in range(2, 6):
            bantlama.adim_kaydi(self.kayit, adim=step, request_id=f"box-{step}")
        with self.assertRaisesRegex(ValueError, "ERP_IPTAL"):
            bantlama.adim_kaydi(self.kayit, adim=1, request_id="box-2-start")
        bridge.bitir_kaydi(self.kayit, self.manager, "bantlama", {"request_id": "finish-tape"})
        self.assertFalse(hooks.poll(self.manager, self.config))
        self.assertEqual(self.manager.read_state()["stations"]["ara_stok"], {"red": 5})
