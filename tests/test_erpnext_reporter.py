from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import json
import os
import tempfile
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx

from mes_web.config import AppConfig
from mes_web.erpnext import client, hooks, kapi, outbox, reporter, source
from mes_web.oee_state import OeeRuntimeStateManager
from test_erpnext_hooks import _feed, _manager


NAME = "MFG-WO-1"
CREATION = "2026-12-15 11:00:00.000000"


class FakeErpNext:
    def __init__(self, qty: int = 3) -> None:
        self.order = {"name": NAME, "qty": qty, "creation": CREATION, "docstatus": 1, "status": "Not Started"}
        self.stock = None
        self.writes = []
        self.close_fails = False
        self.lose_create_reply = False
        self.lose_submit_reply = False
        self.lose_close_reply = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == f"/api/resource/Work Order/{NAME}" and method == "GET":
            return httpx.Response(200, json={"data": self.order})
        if path == "/api/resource/Work Order" and method == "GET":
            return httpx.Response(200, json={"data": []})
        if path == "/api/resource/Stock Entry" and method == "GET":
            identity = json.loads(request.url.params["filters"])[0][2]
            matching = self.stock and self.stock["mes_notification_id"] == identity
            return httpx.Response(200, json={"data": [self.stock] if matching else []})
        if path == "/api/resource/Stock Entry/STOCK-1" and method == "GET":
            return httpx.Response(200, json={"data": self.stock})
        body = json.loads(request.content)
        self.writes.append((method, path))
        if path.endswith(".make_stock_entry") and method == "POST":
            return httpx.Response(200, json={"message": {
                "work_order": body["work_order_id"], "purpose": body["purpose"], "fg_completed_qty": body["qty"],
                "use_multi_level_bom": 0, "from_warehouse": "Stores - ATL", "to_warehouse": "Finished Goods - ATL",
            }})
        if path == "/api/resource/Stock Entry" and method == "POST":
            if self.stock is not None:
                raise AssertionError("Yinelenen Stock Entry")
            self.stock = {**body, "name": "STOCK-1"}
            if self.lose_create_reply:
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json={"data": self.stock})
        if path == "/api/method/frappe.client.submit" and method == "POST":
            assert body["doc"]["name"] == "STOCK-1" and self.stock["docstatus"] == 0
            self.stock["docstatus"] = 1
            self.order["status"] = "Completed" if self.stock["fg_completed_qty"] == self.order["qty"] else "In Process"
            if self.lose_submit_reply:
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json={"message": self.stock})
        if path == f"/api/resource/Work Order/{NAME}" and method == "PUT":
            self.order.update(body)
            return httpx.Response(200, json={"data": self.order})
        if path.endswith(".close_work_order") and method == "POST":
            assert body == {"work_order": NAME, "status": "Closed"}
            if self.close_fails:
                return httpx.Response(500)
            self.order["status"] = "Closed"
            if self.lose_close_reply:
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json={"message": "Closed"})
        raise AssertionError((method, path))


class ReporterTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.dict(os.environ, {"MES_WEB_OEE_RUNTIME_STATE_PATH": str(self.root / "oee_runtime_state.json")}))
        self.config = replace(AppConfig.from_env(), erpnext_url="http://erpnext.invalid",
                              work_order_source="erpnext", kip="gercek")
        self.directory = outbox.folder(self.config.oee_runtime_state_path)
        self.erp = FakeErpNext()
        transport = httpx.MockTransport(self.erp)
        self.enterContext(patch.object(reporter, "ErpNextWriter", partial(reporter.ErpNextWriter, transport=transport)))
        self.enterContext(patch.object(client, "ErpNextClient", partial(client.ErpNextClient, transport=transport)))

    def _start(self, good: int) -> OeeRuntimeStateManager:
        manager = _manager(str(self.root), [{
            "orderId": NAME, "productCode": "BOX-RED", "productColor": "red", "quantity": 3,
            "erpnext": {"name": NAME, "creation": CREATION},
        }])
        manager.apply_control("shift_start")
        manager.start_work_order(NAME, operator_code="OP-1")
        _feed(manager, ["KIRMIZI"] * good)
        return manager

    def _short(self, good: int):
        manager = self._start(good)
        return kapi.kapat_kisa(manager, "eksik", expected_order_id=NAME, config=self.config)

    def _job(self) -> dict:
        [path] = self.directory.glob("*.json")
        return json.loads(path.read_text(encoding="utf-8"))

    def _flush(self) -> bool:
        return reporter.flush(self.directory, self.config.erpnext_url, None)

    def test_mes_approval_enqueues_once_and_poll_submits_one_manufacture(self) -> None:
        manager = self._start(3)
        result = manager.accept_active_work_order()
        first = kapi.rapor_ver(result, self.config)
        self.assertEqual(first["status"], "queued")
        self.assertEqual(kapi.rapor_ver(result, self.config), first)
        self.assertEqual(self.erp.writes, [])
        self.assertFalse(hooks.poll(manager, self.config))
        self.assertEqual(self._job()["status"], "sent")
        self.assertEqual((self.erp.stock["fg_completed_qty"], self.erp.stock["docstatus"]), (3, 1))
        self.assertEqual(self.erp.stock["mes_notification_id"], first["notification_id"] + "-FG")
        self.assertEqual((self.erp.stock["from_warehouse"], self.erp.stock["to_warehouse"]),
                         ("Stores - ATL", "Finished Goods - ATL"))
        self.assertEqual(self.erp.stock["use_multi_level_bom"], 0)
        self.assertEqual(kapi.rapor_ver(result, self.config)["status"], "sent")
        self.assertEqual(len(self.erp.writes), 3)

    def test_partial_close_retries_only_close_after_server_failure(self) -> None:
        result = self._short(2)
        self.assertEqual(result["order"]["goodQty"], 2)
        self.erp.close_fails = True
        self.assertTrue(self._flush())
        job = self._job()
        self.assertEqual((job["status"], job["fg"], job["close"]), ("queued", "sent", "pending"))
        self.erp.close_fails = False
        before = len(self.erp.writes)
        self.assertFalse(self._flush())
        self.assertEqual(len(self.erp.writes) - before, 1)
        self.assertTrue(self.erp.writes[-1][1].endswith(".close_work_order"))
        self.assertEqual(self.erp.order["mes_notification_id"], job["id"] + "-CLOSE")
        self.assertEqual(self.erp.stock["fg_completed_qty"], 2)

    def test_lost_create_submit_and_close_replies_are_reconciled_from_disk(self) -> None:
        self._short(2)
        self.erp.lose_create_reply = self.erp.lose_submit_reply = self.erp.lose_close_reply = True
        for _ in range(3):
            self.assertTrue(self._flush())
        self.assertFalse(self._flush())
        self.assertEqual((self._job()["fg"], self._job()["close"], self._job()["status"]), ("sent", "sent", "sent"))
        self.assertEqual(self.erp.writes.count(("POST", "/api/resource/Stock Entry")), 1)
        self.assertEqual(self.erp.writes.count(("POST", "/api/method/frappe.client.submit")), 1)
        self.assertEqual(sum(path.endswith(".close_work_order") for _, path in self.erp.writes), 1)

    def test_zero_good_only_closes_order(self) -> None:
        self.assertEqual(self._short(0)["erpnext_report"]["status"], "queued")
        self.assertFalse(self._flush())
        self.assertIsNone(self.erp.stock)
        self.assertEqual(self.erp.order["status"], "Closed")
        self.assertEqual(self._job()["fg"], "skipped")

    def test_cancelled_order_is_rejected_without_a_write(self) -> None:
        self._short(2)
        self.erp.order.update(docstatus=2, status="Cancelled")
        self.assertFalse(self._flush())
        self.assertFalse(self._flush())
        self.assertEqual(self._job()["status"], "rejected")
        self.assertEqual(self.erp.writes, [])

    def test_non_erp_orders_sim_and_disk_failure(self) -> None:
        for product in ("BOX-RED", "PKT-A"):
            result = {"order": {"productCode": product, "erpnext": {}, "goodQty": 1}}
            self.assertEqual(kapi.rapor_ver(result, self.config), {"status": "skipped", "reason": "erpnext_disi"})
        manager = self._start(0)
        result = kapi.kapat_kisa(manager, "eksik", expected_order_id=NAME, config=replace(self.config, kip="sim"))
        self.assertEqual(result["erpnext_report"], {"status": "skipped", "reason": "sim"})
        self.assertFalse(self.directory.exists())
        self.directory.write_text("occupied", encoding="utf-8")
        with self.assertLogs("mes_web.erpnext.outbox", level="ERROR"):
            self.assertEqual(kapi.rapor_ver(result, self.config), {"status": "error", "reason": "outbox_yazilamadi"})
        self.assertEqual(source.for_manager(manager).status()["hatalar"], [{"neden": "outbox_yazilamadi", "emir": NAME}])
        self.assertEqual(manager.read_state()["workOrders"]["ordersById"][NAME]["status"], "completed")
