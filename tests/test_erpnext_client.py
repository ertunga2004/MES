from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web içeri aktarımından önce.

import json
import unittest
from unittest.mock import patch

import httpx

from mes_web.erpnext.client import ErpNextClient
from mes_web.erpnext.errors import ErpResponseError, ErpUnavailable


class ErpNextClientTests(unittest.TestCase):
    def client(self, handler) -> ErpNextClient:
        client = ErpNextClient(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        return client

    def test_ping_uses_get_and_returns_true_for_pong(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "127.0.0.1")
            self.assertEqual(request.url.port, 8081)
            self.assertEqual(request.url.path, "/api/method/ping")
            return httpx.Response(200, json={"message": "pong"})

        self.assertTrue(self.client(handler).ping())

    def test_ping_returns_false_for_unexpected_message(self) -> None:
        self.assertFalse(self.client(lambda _: httpx.Response(200, json={"message": "ok"})).ping())

    def test_open_orders_page_and_exclude_smoke_descriptions(self) -> None:
        offsets = []
        smoke = {"name": "WO-SMOKE", "description": "MES-TEST"}
        smoke_2 = {"name": "WO-SMOKE-2", "description": "MES-TEST tam 134049"}
        regular = {"name": "WO-1", "description": "MES-ATL KIRMIZI"}
        blank = {"name": "WO-2", "description": None}

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/api/resource/Work Order")
            params = request.url.params
            filters = json.loads(params["filters"])
            self.assertIn(["production_item", "like", "ATL-%"], filters)
            self.assertIn(["docstatus", "=", 1], filters)
            self.assertIn(["status", "not in", ["Closed", "Stopped", "Completed", "Cancelled"]], filters)
            self.assertIn("description", json.loads(params["fields"]))
            self.assertEqual(params["order_by"], "name asc")
            self.assertEqual(params["limit_page_length"], "2")
            offset = int(params["limit_start"])
            offsets.append(offset)
            pages = {0: [regular, smoke], 2: [smoke_2, blank], 4: []}
            return httpx.Response(200, json={"data": pages[offset]})

        with patch("mes_web.erpnext.client._PAGE_SIZE", 2):
            self.assertEqual(self.client(handler).list_open_work_orders(), [regular, blank])
        self.assertEqual(offsets, [0, 2, 4])

    def test_read_single_work_order_includes_closed_status(self) -> None:
        order = {"name": "WO-1", "docstatus": 2, "status": "Cancelled"}

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/api/resource/Work Order/WO-1")
            self.assertEqual(request.url.query, b"")
            return httpx.Response(200, json={"data": order})

        self.assertEqual(self.client(handler).get_work_order("WO-1"), order)

    def test_get_bom_items_reads_child_rows_from_bom(self) -> None:
        rows = [{"item_code": "ATL-KUTU-RENKSIZ", "qty": 1}, {"item_code": "ATL-BANT-RED", "qty": 2}]

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/api/resource/BOM/BOM-1")
            return httpx.Response(200, json={"data": {"name": "BOM-1", "items": rows}})

        self.assertEqual(self.client(handler).get_bom_items("BOM-1"), rows)

    def test_get_item_encodes_name_as_a_single_path_segment(self) -> None:
        item = {"name": "ATL-BANT/RED +1", "stock_uom": "Nos"}

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.raw_path, b"/api/resource/Item/ATL-BANT%2FRED%20%2B1")
            return httpx.Response(200, json={"data": item})

        self.assertEqual(self.client(handler).get_item(item["name"]), item)

    def test_connection_and_timeout_errors_are_unavailable(self) -> None:
        for error in (httpx.ConnectError, httpx.ReadTimeout):
            with self.subTest(error=error):
                def handler(request: httpx.Request) -> httpx.Response:
                    raise error("transport detail", request=request)

                with self.assertRaisesRegex(ErpUnavailable, "ulaşılamadı"):
                    self.client(handler).ping()

    def test_http_errors_keep_status_without_exposing_response_body(self) -> None:
        denied = self.client(lambda _: httpx.Response(403, text="private error detail"))
        with self.assertRaises(ErpResponseError) as caught:
            denied.get_item("ATL-BANT-RED")
        self.assertEqual(caught.exception.status_code, 403)
        self.assertNotIn("private error detail", str(caught.exception))

        unavailable = self.client(lambda _: httpx.Response(503))
        with self.assertRaises(ErpUnavailable):
            unavailable.ping()

    def test_malformed_document_and_list_are_rejected(self) -> None:
        for payload in ("not JSON", '{"data":[false]}'):
            with self.subTest(payload=payload):
                client = self.client(lambda _: httpx.Response(200, text=payload))
                with self.assertRaises(ErpResponseError):
                    client.list_open_work_orders()
                with self.assertRaises(ErpResponseError):
                    client.get_work_order("WO-1")
