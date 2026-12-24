from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web içeri aktarımından önce.

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from mes_web.config import AppConfig
from mes_web.excel_runtime import ExcelRuntimeSink
from mes_web.stations import bridge
from mes_web.stations.kayit import Kayit
from mes_web.stations.routes import build_station_router
from test_stations import _Sink, _hazirla, _manager


ROOT = Path(__file__).resolve().parents[1]
STAMP = "2026-12-14T12:00:00.000+03:00"


class BantlamaTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.manager = _manager(temp.name, qty=3, orders=2)
        self.sink = _Sink()
        self.kayit = Kayit(lambda: self.manager, lambda: self.sink, lambda: STAMP)
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink, lambda: STAMP,
                                                ROOT / "mes_web" / "static"))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.request_count = 0
        _hazirla(self.client, "kesim", "bantlama")

    def istegim(self) -> str:
        self.request_count += 1
        return f"test-{self.request_count}"

    def istasyon(self, station: str, action: str, order_id: str = ""):
        return self.client.post(f"/api/v2/istasyonlar/{station}/{action}",
                                json={"request_id": self.istegim(), "order_id": order_id})

    def adim(self, step: int, request_id: str = ""):
        return self.client.post("/api/v2/bantlama/adim", json={"request_id": request_id or self.istegim(), "adim": step})

    def bantlamaya_basla(self, order_id: str = "WO-1", cuts: int = 6) -> None:
        self.assertEqual(self.istasyon("kesim", "basla", order_id).status_code, 200)
        for _ in range(cuts):
            bridge.kesim_kaydi(self.kayit, request_id=self.istegim())
        self.assertEqual(self.istasyon("kesim", "bitir").status_code, 200)
        self.assertEqual(self.istasyon("bantlama", "basla", order_id).status_code, 200)

    def kutuyu_tamamla(self, teslim_id: str = "") -> str:
        for step in range(1, 6):
            response = self.adim(step, teslim_id if step == 5 else "")
            self.assertEqual(response.status_code, 200, response.text)
        return response.json()["event"]["box_id"]

    def test_cutting_must_finish_and_taping_must_start(self) -> None:
        self.istasyon("kesim", "basla", "WO-1")
        response = self.adim(1)
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "BANTLAMA_BASLAMADI"))
        for _ in range(6):
            bridge.kesim_kaydi(self.kayit, request_id=self.istegim())
        self.istasyon("kesim", "bitir")
        response = self.adim(1)
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "BANTLAMA_BASLAMADI"))
        state = self.manager.read_state()
        progress = self.client.get("/api/v2/bantlama").json()
        self.assertEqual((progress["kalan_bant"], progress["siradaki_adim"]), (6, None))
        self.assertEqual(state, self.manager.read_state())

    def test_step_validation_and_skipping(self) -> None:
        for payload, detail in (({}, "REQUEST_ID_GEREKLI"), ({"request_id": "r", "adim": True}, "ADIM_GECERSIZ")):
            response = self.client.post("/api/v2/bantlama/adim", json=payload)
            self.assertEqual((response.status_code, response.json()["detail"]), (400, detail))
        self.bantlamaya_basla()
        self.assertEqual(self.adim(1).status_code, 200)
        before = self.manager.read_state()
        response = self.adim(3)
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "ADIM_SIRASI"))
        self.assertEqual(self.adim(1).json()["detail"], "ACIK_KUTU")
        self.assertEqual(before, self.manager.read_state())
        progress = self.client.get("/api/v2/bantlama").json()
        self.assertEqual((progress["aktif_kutu"]["box_id"], progress["adim"], progress["siradaki_adim"],
                          progress["kalan_bant"]), ("WO-1-K001", 1, 2, 4))

    def test_three_boxes_open_finish_and_duplicate_delivery_is_ignored(self) -> None:
        self.bantlamaya_basla()
        first = self.kutuyu_tamamla("teslim-ilk")
        duplicate = self.adim(5, "teslim-ilk").json()
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["event"]["box_id"], first)
        self.assertEqual([first, self.kutuyu_tamamla(), self.kutuyu_tamamla()],
                         ["WO-1-K001", "WO-1-K002", "WO-1-K003"])
        response = self.adim(1)
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "BANT_YOK"))
        progress = self.client.get("/api/v2/bantlama").json()
        self.assertEqual((progress["teslim_sayisi"], progress["kalan_bant"], progress["aktif_kutu"]), (3, 0, None))
        order = self.client.get("/api/v2/istasyonlar").json()["progress"]["order"]
        self.assertTrue(order["istasyonlar"]["bantlama"]["bitir_acik"])
        self.assertEqual(self.istasyon("bantlama", "bitir").status_code, 200)

    def test_cancelled_order_can_finish_open_box_only(self) -> None:
        self.bantlamaya_basla()
        self.assertEqual(self.adim(1).status_code, 200)

        def iptal(state):
            state["stations"]["orders"]["WO-1"]["erp_iptal"] = True
            return None, True

        self.manager.edit_stations(iptal)
        for step in range(2, 6):
            self.assertEqual(self.adim(step).status_code, 200)
        response = self.adim(1)
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "ERP_IPTAL"))

    def test_legacy_delivered_box_still_reserves_two_bands_and_its_id(self) -> None:
        self.bantlamaya_basla()
        bridge.kutu_bitti_kaydi(self.kayit, request_id=self.istegim(), box_id="WO-1-K001")
        progress = self.client.get("/api/v2/bantlama").json()
        self.assertEqual((progress["teslim_sayisi"], progress["kalan_bant"]), (1, 4))
        self.assertEqual(self.kutuyu_tamamla(), "WO-1-K002")

    def test_intermediate_stock_balance_across_two_red_orders(self) -> None:
        opening = 0
        for order_id, cuts in (("WO-1", 7), ("WO-2", 6)):
            self.assertEqual(self.istasyon("kesim", "basla", order_id).status_code, 200)
            for cut in range(1, cuts + 1):
                bridge.kesim_kaydi(self.kayit, request_id=self.istegim())
                if order_id == "WO-2" and cut in (5, 6):
                    order = self.client.get("/api/v2/istasyonlar").json()["progress"]["order"]
                    cutting = order["istasyonlar"]["kesim"]
                    self.assertEqual((cutting["adet"], cutting["minimum"]), (cut, 6))
                    self.assertIs(cutting["bitir_acik"], cut == 6)
            self.assertEqual(self.istasyon("kesim", "bitir").status_code, 200)
            self.assertEqual(self.istasyon("bantlama", "basla").status_code, 200)
            order = self.client.get("/api/v2/istasyonlar").json()["progress"]["order"]
            self.assertEqual(order["istasyonlar"]["kesim"]["minimum"], 6)
            self.assertEqual(self.client.get("/api/v2/bantlama").json()["ara_stok"], 1)
            for serial in range(1, 4):
                self.assertEqual(self.kutuyu_tamamla(), f"{order_id}-K{serial:03d}")
            progress = self.client.get("/api/v2/bantlama").json()
            self.assertEqual(progress["ara_stok"], opening + cuts - 2 * progress["teslim_sayisi"])
            self.assertEqual(progress["ara_stok"], 1)
            self.istasyon("bantlama", "bitir")
            self.manager.close_active_work_order_short("Bantlama masa provası", expected_order_id=order_id)
            opening = progress["ara_stok"]

    def test_excel_contains_box_step_events_once_in_order(self) -> None:
        workbook = self.directory / "mes.xlsx"
        env = {"MES_WEB_EXCEL_WORKBOOK_PATH": str(workbook), "MES_WEB_EXCEL_ENABLED": "true",
               "MES_WEB_EXCEL_TEMPLATE_PATH": str(ROOT / "MES_Konveyor_Veritabani_Sablonu.xlsx")}
        with patch.dict(os.environ, env, clear=False):
            self.sink = ExcelRuntimeSink(AppConfig.from_env())
            self.sink.start()
            try:
                self.bantlamaya_basla()
                self.kutuyu_tamamla("teslim-excel")
                self.adim(5, "teslim-excel")
            finally:
                self.sink.stop()
        book = load_workbook(workbook, read_only=True)
        try:
            rows = book["1_Olay_Logu"].values
            headers = list(next(rows))
            event_index, note_index = headers.index("event_type_id"), headers.index("notes")
            relevant = [row for row in rows if row[event_index] in (41, 50, 51)]
            self.assertEqual([row[event_index] for row in relevant], [50, 51, 51, 51, 41])
            self.assertTrue(all("box_id=WO-1-K001" in row[note_index] for row in relevant))
        finally:
            book.close()
