from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web içeri aktarımından önce.

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import httpx

from mes_web.erpnext.client import ErpNextClient
from mes_web.erpnext.errors import ErpResponseError, ErpUnavailable
from mes_web.erpnext.mapper import WorkOrderMappingError, map_work_order, map_work_orders
from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from test_fake_cihazlar import fake_mega


ROTA = ("Kesim", "Bantlama", "Renk Ayirma", "Paketleme")


def operasyonlar(aciklama="Paketi getir\nKutuyu koy\n", rota=ROTA):
    return [{"operation": ad, "description": aciklama if ad == "Paketleme" else ad} for ad in rota]


def erp_order(name="MFG-WO-1", color="red", qty=3.0):
    return {"name": name, "production_item": f"ATL-KUTU-{color.upper()}", "item_name": "Atölye kutusu",
            "mes_color": color, "qty": qty, "bom_no": f"BOM-{name}", "creation": "2026-12-14 14:10:00.000000",
            "planned_start_date": "2026-12-15 08:00:00", "operations": operasyonlar()}


def bom(color="red"):
    return [{"item_code": "ATL-KUTU-RENKSIZ", "qty": 1}, {"item_code": f"ATL-BANT-{color.upper()}", "qty": 2}]


class ErpNextMapperTests(unittest.TestCase):
    def manager(self) -> OeeRuntimeStateManager:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        manager = OeeRuntimeStateManager(Path(directory.name) / "oee.json")
        manager.write_state(default_runtime_state())
        return manager

    def test_imports_one_box_order_and_preserves_erpnext_identity(self) -> None:
        source = erp_order()
        summary = {"name": source["name"], "bom_no": "BOM-STALE", "qty": 99, "creation": "stale"}
        get_work_order = Mock(return_value=source)
        get_bom_items = Mock(return_value=bom())
        [mapped] = map_work_orders(
            [summary], get_work_order=get_work_order, get_bom_items=get_bom_items
        )
        get_work_order.assert_called_once_with(source["name"])
        get_bom_items.assert_called_once_with(source["bom_no"])
        self.assertEqual(mapped["requirements"], [{"renk": "red", "qty": 3}])
        manager = self.manager()
        manager.import_work_orders([mapped], replace_existing=False)
        orders = manager.read_state()["workOrders"]["ordersById"]
        self.assertEqual(list(orders), ["MFG-WO-1"])
        imported = orders["MFG-WO-1"]
        self.assertEqual((imported["productColor"], imported["quantity"], imported["materials"]), ("red", 3, []))
        self.assertEqual(imported["erpnext"], {
            **{k: source[k] for k in ("name", "creation", "bom_no")},
            "planlanan_baslangic": "2026-12-15 08:00:00", "paketleme_adimlari": ["Paketi getir", "Kutuyu koy"]})
        self.assertEqual((imported["requirements"][0]["color"], imported["requirements"][0]["quantity"]), ("red", 3))

    def test_packing_steps_accept_html_and_empty_description(self) -> None:
        for aciklama, adimlar in (
            ("<div><p>Paketi getir</p><p>K\u0131lavuz &amp; kart<br>Bantla</p></div>", ["Paketi getir", "Kılavuz & kart", "Bantla"]),
            ("", []), (None, []),
        ):
            with self.subTest(aciklama=aciklama):
                mapped = map_work_order({**erp_order(), "operations": operasyonlar(aciklama)}, bom())
                self.assertEqual(mapped["erpnext"]["paketleme_adimlari"], adimlar)

    def test_order_without_the_four_operations_in_order_is_skipped_with_a_warning(self) -> None:
        for rota in ((), ROTA[:3], (ROTA[1], ROTA[0], *ROTA[2:]), (*ROTA, "Kesim")):
            with self.subTest(rota=rota), self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
                self.assertEqual(map_work_orders(
                    [{"name": "WO"}], get_work_order=lambda name: {**erp_order(name), "operations": operasyonlar(rota=rota)},
                    get_bom_items=lambda name: bom()), [])
                self.assertIn("Operasyonlar sırasıyla Kesim, Bantlama, Renk Ayirma, Paketleme olmalı", logs.output[0])

    def test_bad_bom_and_incomplete_order_do_not_block_valid_orders(self) -> None:
        source = [erp_order("NO-BOM"), erp_order("WRONG-BOM"), erp_order("VALID", "blue")]
        source[0].pop("bom_no")
        summaries = [{"name": order["name"]} for order in source]
        details = {order["name"]: order for order in source}
        records = {"BOM-WRONG-BOM": bom("yellow"), "BOM-VALID": bom("blue")}
        with self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
            mapped = map_work_orders(
                summaries, get_work_order=details.__getitem__, get_bom_items=records.__getitem__
            )
        self.assertEqual([row["orderId"] for row in mapped], ["VALID"])
        self.assertIn("NO-BOM", logs.output[0])
        self.assertIn("bom_no", logs.output[0])
        self.assertIn("WRONG-BOM", logs.output[1])
        manager = self.manager()
        manager.import_work_orders(mapped, replace_existing=False)
        self.assertEqual(list(manager.read_state()["workOrders"]["ordersById"]), ["VALID"])

    def test_malformed_bom_response_does_not_block_the_next_order(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            name = request.url.path.rsplit("/", 1)[-1]
            if request.url.path.startswith("/api/resource/Work Order/"):
                return httpx.Response(200, json={"data": erp_order(name)})
            data = {
                "BOM-MISSING-ITEMS": {},
                "BOM-INVALID-ITEMS": {"items": [False]},
                "BOM-GOOD": {"items": bom()},
            }
            return httpx.Response(200, json={"data": data[name]})

        summaries = [{"name": name} for name in ("MISSING-ITEMS", "INVALID-ITEMS", "GOOD")]
        with ErpNextClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
                mapped = map_work_orders(
                    summaries, get_work_order=client.get_work_order, get_bom_items=client.get_bom_items
                )

        for name, log in zip(("MISSING-ITEMS", "INVALID-ITEMS"), logs.output, strict=True):
            self.assertIn(name, log)
            self.assertIn("BOM yanıt biçimi geçersiz", log)
        manager = self.manager()
        manager.import_work_orders(mapped, replace_existing=False)
        self.assertEqual(list(manager.read_state()["workOrders"]["ordersById"]), ["GOOD"])

    def test_invalid_order_names_are_logged_without_their_contents(self) -> None:
        get_work_order = Mock()
        summaries = [{"name": {"extra": "log-disinda"}}, {"name": "   "}]
        with self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
            mapped = map_work_orders(
                summaries, get_work_order=get_work_order, get_bom_items=Mock()
            )
        get_work_order.assert_not_called()
        self.assertEqual(mapped, [])
        self.assertEqual(len(logs.output), len(summaries))
        for log in logs.output:
            self.assertIn("adsız emir", log)
            self.assertNotIn("log-disinda", log)

    def test_invalid_document_names_do_not_block_the_next_order(self) -> None:
        bad_boms = {"DOT-BOM": ".", "DOT-DOT-BOM": ".."}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/api/resource/Work Order/"):
                name = request.url.path.rsplit("/", 1)[-1]
                order = erp_order(name)
                if name in bad_boms:
                    order["bom_no"] = bad_boms[name]
                return httpx.Response(200, json={"data": order})
            self.assertEqual(request.url.path, "/api/resource/BOM/BOM-GOOD")
            return httpx.Response(200, json={"data": {"items": bom()}})

        bad_orders = (".", "..", *bad_boms)
        summaries = [{"name": name} for name in (*bad_orders, "GOOD")]
        with ErpNextClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
                mapped = map_work_orders(
                    summaries, get_work_order=client.get_work_order, get_bom_items=client.get_bom_items
                )
        for name, log in zip(bad_orders, logs.output, strict=True):
            self.assertIn(f"{name!r} atlandı. Belge adı geçersiz.", log)
        manager = self.manager()
        manager.import_work_orders(mapped, replace_existing=False)
        self.assertEqual(list(manager.read_state()["workOrders"]["ordersById"]), ["GOOD"])

    def test_bom_requires_exact_items_and_quantities_in_stock_units(self) -> None:
        wrong_qty = [bom()[0], {**bom()[1], "stock_qty": 3}]
        invalid = (wrong_qty, [bom()[0], bom()[0]], bom() + [{"item_code": "OTHER", "qty": 1}])
        for materials in invalid:
            with self.subTest(materials=materials), self.assertRaisesRegex(WorkOrderMappingError, "BOM"):
                map_work_order(erp_order(), materials)
        stock_qty = [{**row, "qty": "0.5", "stock_qty": row["qty"]} for row in bom()]
        self.assertEqual(map_work_order(erp_order(), stock_qty)["quantity"], 3)

    def test_invalid_box_quantities_do_not_round_into_valid_orders(self) -> None:
        for qty in (0, -1, 1.5, True, "NaN", None):
            with self.subTest(qty=qty), self.assertRaisesRegex(WorkOrderMappingError, "qty"):
                map_work_order(erp_order(qty=qty), bom())

    def test_missing_detail_or_bom_is_skipped_but_connection_failure_propagates(self) -> None:
        def read_order(name):
            if name == "MISSING-ORDER":
                raise ErpResponseError("not found", status_code=404)
            return erp_order(name)

        def read_bom(name):
            if name == "BOM-MISSING-BOM":
                raise ErpResponseError("not found", status_code=404)
            if name == "BOM-OFFLINE":
                raise ErpUnavailable("offline")
            if name == "BOM-DENIED":
                raise ErpResponseError("forbidden", status_code=403)
            return bom()

        with self.assertLogs("mes_web.erpnext.mapper", level="WARNING") as logs:
            mapped = map_work_orders(
                [{"name": "MISSING-ORDER"}, {"name": "MISSING-BOM"}, {"name": "GOOD"}],
                get_work_order=read_order,
                get_bom_items=read_bom,
            )
        self.assertEqual([row["orderId"] for row in mapped], ["GOOD"])
        self.assertIn("İş emri bulunamadı", logs.output[0])
        self.assertIn("BOM bulunamadı", logs.output[1])
        with self.assertRaises(ErpUnavailable):
            map_work_orders(
                [{"name": "OFFLINE"}], get_work_order=read_order, get_bom_items=read_bom
            )
        with self.assertRaises(ErpResponseError) as denied:
            map_work_orders(
                [{"name": "DENIED"}], get_work_order=read_order, get_bom_items=read_bom
            )
        self.assertEqual(denied.exception.status_code, 403)

    def test_k1_two_same_color_releases_count_and_survive_reimport(self) -> None:
        manager = self.manager()
        mapped = map_work_orders(
            [{"name": "MFG-WO-1"}], get_work_order=erp_order, get_bom_items=lambda name: bom()
        )
        manager.import_work_orders(mapped, replace_existing=False)
        manager.start_work_order("MFG-WO-1", operator_code="OP-1")
        for index, line in enumerate(fake_mega.uret(["KIRMIZI", "KIRMIZI"], 500)):
            if "PICKPLACE_DONE" not in line:
                manager.apply_mega_log(line, f"2026-12-14T09:00:{index:02d}+03:00")
        before = manager.read_state()["workOrders"]["ordersById"]["MFG-WO-1"]
        self.assertEqual((before["completedQty"], before["requirements"][0]["completedQty"]), (2, 2))
        manager.import_work_orders(mapped, replace_existing=False)
        after = manager.read_state()["workOrders"]["ordersById"]["MFG-WO-1"]
        self.assertEqual((after["completedQty"], after["requirements"][0]["completedQty"]), (2, 2))
