from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import asyncio
import dataclasses
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from mes_web.config import AppConfig
from mes_web.erpnext import hooks
from mes_web.oee_state import OeeRuntimeStateManager, build_work_order_snapshot, default_runtime_state
from mes_web.runtime import RuntimeService, SnapshotHub
from mes_web.store import DashboardStore

try:
    from fastapi.testclient import TestClient
    import mes_web.app as app_module
except ModuleNotFoundError:  # pragma: no cover
    TestClient = None
    app_module = None

TZ = timezone(timedelta(hours=3))
ORDER = {"orderId": "WO-RED", "productCode": "BOX-RED", "stockCode": "BOX-RED", "stockName": "Kirmizi Kutu",
         "productColor": "red", "quantity": 3}


def _feed(manager: OeeRuntimeStateManager, renkler: list[str]) -> None:
    """Sahte Mega: her renk icin ENQ + RELEASED (test_mes_web_oee_state deseni)."""
    for i, renk in enumerate(renkler):
        item_id, measure_id, stamp = str(100 + i), str(10 + i), f"2026-12-11T08:0{2 + i}:00+03:00"
        manager.apply_mega_log(f"MEGA|AUTO|QUEUE=ENQ|ITEM_ID={item_id}|MEASURE_ID={measure_id}|COLOR={renk}"
                               "|DECISION_SOURCE=CORE_STABLE|TRAVEL_MS=4500|PENDING=1", stamp)
        manager.apply_mega_log(f"MEGA|ROBOT|EVENT=RELEASED|ITEM_ID={item_id}|MEASURE_ID={measure_id}|TRIGGER=TIMER", stamp)


def _manager(d: str, orders: list[dict] | None = None) -> OeeRuntimeStateManager:
    manager = OeeRuntimeStateManager(Path(d) / "oee_runtime_state.json")
    manager.write_state(default_runtime_state())
    manager.import_work_orders(orders or [ORDER], validate_ferp_labels=False)
    return manager


class ConfigTests(unittest.TestCase):
    def test_defaults_and_choices(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            for name in ("MES_WEB_WORK_ORDER_SOURCE", "MES_WEB_KIP", "MES_WEB_ERPNEXT_URL"):
                os.environ.pop(name, None)
            config = AppConfig.from_env()
        self.assertEqual((config.work_order_source, config.erpnext_url, config.kip), ("file", "http://127.0.0.1:8081", "gercek"))
        with patch.dict(os.environ, {"MES_WEB_KIP": "SIM", "MES_WEB_WORK_ORDER_SOURCE": "erpnext"}, clear=False):
            config = AppConfig.from_env()
        self.assertEqual((config.kip, config.work_order_source), ("sim", "erpnext"))
        with patch.dict(os.environ, {"MES_WEB_KIP": "simulasyon"}, clear=False):
            with self.assertRaisesRegex(ValueError, "MES_WEB_KIP"):
                AppConfig.from_env()

    def test_empty_hooks_do_nothing(self) -> None:
        self.assertFalse(hooks.poll(None, None))
        self.assertEqual(hooks.report({}, None), {"status": "disabled"})


class RuntimeSourceTests(unittest.TestCase):
    def _run_service(self, d: str, source: str, state: dict | None = None, poll=None, kip: str = "gercek") -> tuple[RuntimeService, list[int]]:
        state_path = Path(d) / "oee_runtime_state.json"
        state_path.write_text(json.dumps(state) if state else "{}", encoding="utf-8")
        orders_dir = Path(d) / "work_orders"
        orders_dir.mkdir(exist_ok=True)
        (orders_dir / "orders.json").write_text(json.dumps({"orders": [{**ORDER, "orderId": "WO-FILE"}]}), encoding="utf-8")
        env = {"MES_WEB_OEE_RUNTIME_STATE_PATH": str(state_path), "MES_WEB_WORK_ORDERS_DIR": str(orders_dir),
               "MES_WEB_WORK_ORDER_SOURCE": source, "MES_WEB_ERPNEXT_POLL_SEC": "1", "MES_WEB_KIP": kip}
        polls: list[int] = []

        def fake_poll(manager, config):
            polls.append(1)
            if poll is not None:
                return poll(manager, config)
            return False

        with patch.dict(os.environ, env, clear=False), patch.object(hooks, "poll", fake_poll):
            config = AppConfig.from_env()
            store = DashboardStore(config)
            service = RuntimeService(config, store, SnapshotHub(store, coalesce_ms=config.ws_coalesce_ms))
            service.excel_sink.start = lambda: None
            service.excel_sink.stop = lambda: None
            service.mqtt_client.start = lambda: True
            service.mqtt_client.stop = lambda: None

            async def run() -> None:
                await service.start()
                await asyncio.sleep(0.2)
                await service.stop()

            asyncio.run(run())
        return service, polls

    def test_default_file_source_keeps_old_startup_import(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            service, polls = self._run_service(d, "file")
            self.assertIn("WO-FILE", service.oee_manager.read_state()["workOrders"]["ordersById"])
            self.assertEqual(polls, [])

    def test_erpnext_source_down_keeps_queue_and_skips_file(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            onceki = _manager(d).read_state()

            def down(manager, config):
                raise ConnectionError("ERPNext kapali")

            service, polls = self._run_service(d, "erpnext", state=onceki, poll=down)
            orders = service.oee_manager.read_state()["workOrders"]["ordersById"]
            self.assertEqual(polls, [1])
            self.assertEqual(sorted(orders), ["WO-RED"])
            self.assertEqual(orders["WO-RED"]["status"], "queued")


    def test_sim_never_polls_erpnext(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            service, polls = self._run_service(d, "erpnext", state=_manager(d).read_state(), kip="sim")
            self.assertEqual(polls, [])
            self.assertIsNone(service._erpnext_task)


class ShortCloseTests(unittest.TestCase):
    def test_short_close_keeps_good_qty(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            manager.apply_control("shift_start", now=datetime(2026, 12, 11, 8, 0, 0, tzinfo=TZ))
            manager.start_work_order("WO-RED", operator_code="OP-1", now=datetime(2026, 12, 11, 8, 1, 0, tzinfo=TZ))
            _feed(manager, ["KIRMIZI", "KIRMIZI", "MAVI"])  # 3 hedef, 2 eslesen, 1 uyusmaz
            self.assertEqual(manager.read_state()["workOrders"]["ordersById"]["WO-RED"]["status"], "active")
            with self.assertRaisesRegex(ValueError, "SHORT_CLOSE_REASON_REQUIRED"):
                manager.close_active_work_order_short("", expected_order_id="WO-RED")
            with self.assertRaisesRegex(ValueError, "EXPECTED_ORDER_ID_REQUIRED"):
                manager.close_active_work_order_short("neden", expected_order_id="")
            with self.assertRaisesRegex(ValueError, "WORK_ORDER_PENDING_APPROVAL_NOT_FOUND"):
                manager.accept_active_work_order()  # main bunu kapatamiyordu (bulgu 2)
            result = manager.close_active_work_order_short("konveyor hurda 1", expected_order_id="WO-RED", now=datetime(2026, 12, 11, 8, 10, 0, tzinfo=TZ))
            self.assertEqual(result["order"]["goodQty"], 2)
            state = manager.read_state()  # dosyadan: kalici mi
            order = state["workOrders"]["ordersById"]["WO-RED"]
            # goodQty alani dosya normalizasyonunda dusuyor; kalici olan completedQty ve ondan
            # yeniden hesaplanan anlik goruntu (Excel 7_Is_Emirleri good_qty de buradan).
            snapshot = build_work_order_snapshot(state, order, now=datetime(2026, 12, 11, 8, 11, 0, tzinfo=TZ))
            self.assertEqual((order["status"], order["completedQty"], snapshot["goodQty"]), ("completed", 2, 2))
            self.assertEqual(state["workOrders"]["activeOrderId"], "")
            self.assertEqual(state["workOrders"]["completionLog"][0]["eventType"], "completed_short")
            tekrar = manager.close_active_work_order_short("tekrar", expected_order_id="WO-RED")  # idempotent
            self.assertTrue(tekrar["already_closed"])
            self.assertEqual(manager.read_state()["workOrders"]["completionLog"], state["workOrders"]["completionLog"])
            with self.assertRaisesRegex(ValueError, "ACTIVE_WORK_ORDER_NOT_FOUND"):
                manager.close_active_work_order_short("tekrar", expected_order_id="WO-YOK")

    def test_drop_queued_orders_only_removes_queued(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            orders = [{**ORDER, "orderId": oid} for oid in ("WO-A", "WO-B", "WO-C")]
            manager = _manager(d, orders)
            manager.start_work_order("WO-A", operator_code="OP-1")
            result = manager.drop_queued_orders(["WO-A", "WO-B", "YOK"])
            self.assertEqual(result["dropped"], ["WO-B"])
            work_orders = manager.read_state()["workOrders"]
            self.assertEqual(sorted(work_orders["ordersById"]), ["WO-A", "WO-C"])
            self.assertEqual(work_orders["orderSequence"], ["WO-A", "WO-C"])
            self.assertEqual(work_orders["activeOrderId"], "WO-A")

    def test_erpnext_passthrough_field_survives_round_trip(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, [{**ORDER, "erpnext": {"name": "MFG-WO-0001", "bom_no": "BOM-1"}}])
            order = manager.read_state()["workOrders"]["ordersById"]["WO-RED"]
            self.assertEqual(order["erpnext"], {"name": "MFG-WO-0001", "bom_no": "BOM-1"})


class KapatKisaTests(unittest.TestCase):
    """K-c: tek kapama girisi erpnext.kapi.kapat_kisa (B2.8 ve ogrenci kodu cagirir)."""

    def _kapat(self, d: str, kip: str) -> tuple[dict, list, OeeRuntimeStateManager]:
        from mes_web.erpnext import kapi

        manager = _manager(d)
        manager.apply_control("shift_start")
        manager.start_work_order("WO-RED", operator_code="OP-1")
        _feed(manager, ["KIRMIZI", "KIRMIZI", "MAVI"])
        calls: list = []
        sink = _Sink()
        config = dataclasses.replace(AppConfig.from_env(), kip=kip)
        with patch.object(hooks, "report", lambda result, cfg: calls.append(result["order"]["orderId"]) or {"status": "queued"}):
            result = kapi.kapat_kisa(manager, "konveyor hurda 1", expected_order_id="WO-RED", config=config, sink=sink)
            ikinci = kapi.kapat_kisa(manager, "konveyor hurda 1", expected_order_id="WO-RED", config=config, sink=sink)
        self.assertEqual((ikinci["already_closed"], ikinci["erpnext_report"]), (True, {"status": "already_closed"}))
        self.assertEqual(sink.order_states, 1)  # tekrar cagri Excel'e ve ERPNext'e ikinci kez gitmez
        return result, calls, manager

    def test_gercek_closes_and_reports_once(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            result, calls, manager = self._kapat(d, "gercek")
            self.assertEqual(manager.read_state()["workOrders"]["ordersById"]["WO-RED"]["status"], "completed")
        self.assertEqual((result["order"]["goodQty"], result["erpnext_report"], calls), (2, {"status": "queued"}, ["WO-RED"]))

    def test_sim_closes_without_report(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            result, calls, manager = self._kapat(d, "sim")
            self.assertEqual(manager.read_state()["workOrders"]["ordersById"]["WO-RED"]["status"], "completed")
        self.assertEqual((calls, result["erpnext_report"]), ([], {"status": "skipped", "reason": "sim"}))

    def test_no_active_order_raises_and_reports_nothing(self) -> None:
        from mes_web.erpnext import kapi

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            calls: list = []
            with patch.object(hooks, "report", lambda result, cfg: calls.append(1)):
                with self.assertRaisesRegex(ValueError, "ACTIVE_WORK_ORDER_NOT_FOUND"):
                    kapi.kapat_kisa(_manager(d), "x", expected_order_id="WO-RED", config=AppConfig.from_env())
            self.assertEqual(calls, [])

    def test_race_with_other_active_order_changes_nothing(self) -> None:
        from mes_web.erpnext import kapi

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, [{**ORDER, "orderId": "WO-A", "quantity": 1}, {**ORDER, "orderId": "WO-B"}])
            manager.apply_control("shift_start")
            manager.start_work_order("WO-A", operator_code="OP-1")
            _feed(manager, ["KIRMIZI"])
            manager.accept_active_work_order()  # operator A'yi kiosktan onayladi
            manager.start_work_order("WO-B", operator_code="OP-1")  # ve B'yi baslatti
            once = manager.read_state()["workOrders"]
            calls: list = []
            with patch.object(hooks, "report", lambda result, cfg: calls.append(1)):
                with self.assertRaisesRegex(ValueError, "ACTIVE_ORDER_MISMATCH"):
                    kapi.kapat_kisa(manager, "A icin hurda", expected_order_id="WO-A", config=AppConfig.from_env())
            sonra = manager.read_state()["workOrders"]
            self.assertEqual((sonra["activeOrderId"], sonra["ordersById"]["WO-B"]["status"]), ("WO-B", "active"))
            self.assertEqual(sonra["completionLog"], once["completionLog"])
            self.assertEqual(calls, [])


class _Sink:
    def __init__(self) -> None:
        self.order_states = 0

    def record_work_order_state(self, state, received_at) -> None:
        self.order_states += 1

    def record_kiosk_event(self, event_type, payload, received_at) -> None:
        return


@unittest.skipIf(TestClient is None, "fastapi yok")
class AppHookTests(unittest.TestCase):
    def _pending_manager(self, d: str) -> OeeRuntimeStateManager:
        manager = _manager(d, [{**ORDER, "quantity": 1}])
        manager.apply_control("shift_start")
        manager.start_work_order("WO-RED", operator_code="OP-1")
        _feed(manager, ["KIRMIZI"])
        self.assertEqual(manager.read_state()["workOrders"]["ordersById"]["WO-RED"]["status"], "pending_approval")
        return manager

    def _accept(self, d: str, kip: str) -> tuple[dict, list]:
        manager = self._pending_manager(d)
        config = dataclasses.replace(app_module.config, kip=kip)
        calls: list = []
        runtime = type("R", (), {"excel_sink": _Sink(), "oee_manager": manager})()
        with patch.object(app_module, "config", config), patch.object(app_module, "oee_state_manager", manager), \
                patch.object(app_module, "runtime_service", runtime), \
                patch.object(hooks, "report", lambda result, cfg: calls.append(result["order"]["orderId"]) or {"status": "queued"}):
            client = TestClient(app_module.create_app())
            body = client.post(f"/api/modules/{config.module_id}/work-orders/accept-active").json()
            client.close()
        return body, calls

    def test_gercek_reports_accepted_order(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            body, calls = self._accept(d, "gercek")
        self.assertEqual((body["status"], body["erpnext_report"], calls), ("accepted", {"status": "queued"}, ["WO-RED"]))

    def test_sim_never_calls_report(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            body, calls = self._accept(d, "sim")
        self.assertEqual((body["status"], calls), ("accepted", []))
        self.assertEqual(body["erpnext_report"], {"status": "skipped", "reason": "sim"})

    def test_health_answers_within_one_second_while_report_is_slow(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = self._pending_manager(d)
            basladi, birak = threading.Event(), threading.Event()

            def slow_report(result, cfg):
                basladi.set()
                birak.wait(5)  # report icine ag cagrisi koyan ogrenci kodu: 5 sn'ye kadar cevap yok
                return {"status": "queued"}

            class _Runtime:
                excel_sink = _Sink()
                oee_manager = manager

                async def start(self) -> None:
                    return

                async def stop(self) -> None:
                    return

            config = dataclasses.replace(app_module.config, kip="gercek")
            patches = [patch.object(app_module, "config", config), patch.object(app_module, "oee_state_manager", manager),
                       patch.object(app_module, "runtime_service", _Runtime()), patch.object(hooks, "report", slow_report)]
            for p in patches:
                p.start()
            cevap: dict = {}
            try:
                with TestClient(app_module.create_app()) as client:  # tek olay dongusu
                    is_parcacigi = threading.Thread(target=lambda: cevap.update(
                        client.post(f"/api/modules/{config.module_id}/work-orders/accept-active").json()))
                    is_parcacigi.start()
                    self.assertTrue(basladi.wait(3), "report cagrilmadi")
                    t0 = time.monotonic()
                    res = client.get("/health")
                    sure = time.monotonic() - t0
                    birak.set()
                    is_parcacigi.join(5)
            finally:
                birak.set()
                for p in reversed(patches):
                    p.stop()
            self.assertEqual(res.status_code, 200)
            self.assertLess(sure, 1.0)
            self.assertEqual(cevap.get("erpnext_report"), {"status": "queued"})

    def test_health_answers_within_one_second_while_erpnext_is_slow(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            basladi, birak = threading.Event(), threading.Event()

            def slow_poll(mgr, cfg):
                basladi.set()
                birak.wait(5)  # yavas ERPNext: 5 sn'ye kadar cevap yok
                return False

            env = {"MES_WEB_OEE_RUNTIME_STATE_PATH": str(manager.path), "MES_WEB_WORK_ORDER_SOURCE": "erpnext"}
            with patch.dict(os.environ, env, clear=False):
                config = AppConfig.from_env()
            store = DashboardStore(config)
            hub = SnapshotHub(store, coalesce_ms=config.ws_coalesce_ms)
            service = RuntimeService(config, store, hub)
            service.excel_sink.start = lambda: None
            service.excel_sink.stop = lambda: None
            service.mqtt_client.start = lambda: True
            service.mqtt_client.stop = lambda: None
            patches = [patch.object(app_module, name, value) for name, value in (
                ("config", config), ("store", store), ("hub", hub), ("runtime_service", service), ("oee_state_manager", service.oee_manager))]
            patches.append(patch.object(hooks, "poll", slow_poll))
            for p in patches:
                p.start()
            try:
                with TestClient(app_module.create_app()) as client:
                    self.assertTrue(basladi.wait(3), "ERPNext turu baslamadi")
                    t0 = time.monotonic()
                    res = client.get("/health")
                    sure = time.monotonic() - t0
                    birak.set()
            finally:
                birak.set()
                for p in reversed(patches):
                    p.stop()
            self.assertEqual(res.status_code, 200)
            self.assertLess(sure, 1.0)


if __name__ == "__main__":
    unittest.main()
