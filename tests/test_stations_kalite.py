from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.erpnext import hooks
from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.stations import routes_kutu
from mes_web.stations.izleyici import Kalite
from mes_web.stations.kayit import section
from mes_web.stations.ortam import RayOrtami
from test_fake_cihazlar import fake_mega
from test_stations import _Sink, _kayit
from test_stations_link import stamp


class KaliteTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.manager = OeeRuntimeStateManager(Path(directory.name) / "state.json")
        self.manager.write_state(default_runtime_state())
        self.manager.import_work_orders([
            {"orderId": order_id, "productCode": "BOX-BLUE", "productColor": "blue", "quantity": 3}
            for order_id in ("WO", "NEXT")
        ])
        self.manager.apply_control("shift_start")
        self.manager.start_work_order("WO", operator_code="OP-1")
        self.sink = _Sink()
        self.kayit = _kayit(self.manager, self.sink)
        ortam = RayOrtami(lambda: self.manager, lambda: self.sink, lambda: stamp(0),
                        Path(directory.name), self.kayit)
        self.kalite = Kalite(ortam)
        app = FastAPI()
        app.include_router(routes_kutu.build_router(ortam))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def _teslim(self, count: int, *, iptal: bool = False, bantlama_bitti: bool = False) -> None:
        def update(state):
            data = section(state)
            boxes = data.setdefault("kutular", {})
            for i in range(1, count + 1):
                boxes.setdefault(f"WO-K{i:03d}", {
                    "order_id": "WO", "durum": "teslim", "teslim_at": stamp(i), "karar": "",
                })
            rows = data["orders"].setdefault("WO", {})
            if iptal:
                rows["erp_iptal"] = True
            if bantlama_bitti:
                rows["bantlama"] = {"durum": "bitti", "adet": count}
            return None, True
        self.manager.edit_stations(update)

    def _mega(self, colors: list[str], *, only_enq: bool = False) -> None:
        for index, line in enumerate(fake_mega.uret(colors, 700)):
            if not only_enq or "QUEUE=ENQ" in line:
                self.manager.apply_mega_log(line, stamp(10 + index))

    def _post(self, path: str, key: str = "operator-1", order_id: str = "WO"):
        return self.client.post(path, json={"request_id": key, "order_id": order_id})

    def _events(self) -> list[dict]:
        return self.manager.read_state()["stations"]["events"]

    def test_color_decisions_finish_and_short_close_with_good_quantity(self) -> None:
        self._teslim(3)
        self._mega(["MAVI", "MAVI", "KIRMIZI"])
        before = self.manager.read_state()["station1"]["componentBuffer"]["byColor"]
        self.assertEqual((before["blue"], before["red"]), (2, 1))
        self.kalite.tur()
        self.kalite.tur()
        events = self._events()
        self.assertEqual([event["event_type_id"] for event in events], [48, 48, 49, 47])
        self.assertEqual((events[-1]["erp_op"], events[-1]["adet"]), ("Renk Ayirma", 2))
        buffer = self.manager.read_state()["station1"]["componentBuffer"]["byColor"]
        self.assertEqual((buffer["blue"], buffer["red"]), (2, 0))
        quality = self.client.get("/api/v2/kalite").json()
        self.assertEqual((quality["konveyor"], quality["onay"], quality["hurda"]), ("bitti", 2, 1))
        self.assertIn("hurda kabına koy", quality["kutular"][-1]["uyari"])
        closed = self._post("/api/v2/is-emri/kapat-eksik").json()
        self.assertEqual((closed["status"], closed["order"]["goodQty"]), ("completed", 2))
        self.assertEqual(self._post("/api/v2/is-emri/kapat-eksik").json()["status"], "already_closed")
        self.manager.start_work_order("NEXT", operator_code="OP-1", transition_reason="sonraki")
        mismatch = self._post("/api/v2/is-emri/kapat-eksik")
        self.assertEqual((mismatch.status_code, mismatch.json()["detail"]), (409, "ACTIVE_ORDER_MISMATCH"))

    def test_same_hurda_resumes_after_buffer_decrement_before_excel_record(self) -> None:
        self._teslim(1)
        self._mega(["KIRMIZI"])
        write = self.kayit.kaydet

        def interrupted(olay, apply=None):
            if olay.get("kod") == "konveyor_hurda":
                raise OSError("kayıt kesildi")
            return write(olay, apply)

        with patch.object(self.kayit, "kaydet", side_effect=interrupted), self.assertRaises(OSError):
            self.kalite.tur()
        with patch.object(self.manager, "hurda_tampondan_dus", wraps=self.manager.hurda_tampondan_dus) as drop:
            self.kalite.tur()
            self.kalite.tur()
        drop.assert_called_once_with("red", anahtar="WO-K001", adet=1)
        state = self.manager.read_state()
        self.assertEqual(state["station1"]["componentBuffer"]["byColor"]["red"], 0)
        self.assertEqual(state["stations"]["hurda_tampon"], ["WO-K001"])
        self.assertEqual([event["event_type_id"] for event in self._events()], [49])

    def test_kayip_only_after_deliveries_and_preserves_already_completed_item(self) -> None:
        self._teslim(1)
        self._mega(["MAVI"])
        early = self._post("/api/v2/kalite/kayip")
        self.assertEqual((early.status_code, early.json()["detail"]), (409, "KUTULAR_BITMEDI"))
        self._teslim(3)
        self.assertTrue(self.client.get("/api/v2/kalite").json()["kayip_acik"])
        response = self._post("/api/v2/kalite/kayip").json()
        self.assertEqual(response["kayip"], ["WO-K002", "WO-K003"])
        self.assertTrue(self._post("/api/v2/kalite/kayip").json()["duplicate"])
        self.assertEqual([event["event_type_id"] for event in self._events()], [48, 49, 49, 47])
        self.assertEqual([event["okunan"] for event in self._events() if event["event_type_id"] == 49],
                         ["yok", "yok"])
        self.assertEqual(self.manager.read_state()["stations"].get("hurda_tampon", []), [])
        self.assertEqual(self._post("/api/v2/is-emri/kapat-eksik").json()["order"]["goodQty"], 1)

    def test_kayip_does_not_overwrite_a_result_arriving_during_the_request(self) -> None:
        self._teslim(3)
        self._mega(["MAVI"], only_enq=True)
        write = self.kayit.kaydet
        sent = False

        def complete_first(olay, apply=None):
            nonlocal sent
            if olay.get("neden") == "kayip" and not sent:
                sent = True
                for index, line in enumerate(fake_mega.uret(["MAVI"], 700)[1:], 20):
                    self.manager.apply_mega_log(line, stamp(index))
            return write(olay, apply)

        with patch.object(self.kayit, "kaydet", side_effect=complete_first):
            lost = self._post("/api/v2/kalite/kayip")
        self.assertEqual(lost.json()["kayip"], ["WO-K002", "WO-K003"])
        [approved] = [event for event in self._events() if event["event_type_id"] == 48]
        self.assertEqual(approved["box_id"], "WO-K001")

    def _cancel_requires_operator(self, *, enq: bool) -> None:
        self._teslim(1, iptal=True, bantlama_bitti=True)
        if enq:
            self._mega(["MAVI"], only_enq=True)
        with patch.object(hooks, "report", return_value={"status": "rejected"}) as report:
            self.kalite.tur()
            self.assertEqual(self._events(), [])
            self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "WO")
            self.assertEqual(self._post("/api/v2/kalite/kayip").json()["kayip"], ["WO-K001"])
            self.kalite.tur()
            self.kalite.tur()
        report.assert_called_once()
        self.assertTrue(report.call_args.args[0]["kisa_kapama"])
        self.assertEqual([event["event_type_id"] for event in self._events()], [49, 47])
        self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "")
        self.assertTrue(self._post("/api/v2/kalite/kayip").json()["duplicate"])
        self.manager.start_work_order("NEXT", operator_code="OP-1", transition_reason="sonraki")

    def test_cancel_without_enq_requires_operator_then_auto_closes_once(self) -> None:
        self._cancel_requires_operator(enq=False)

    def test_cancel_with_unfinished_enq_requires_operator_then_auto_closes_once(self) -> None:
        self._cancel_requires_operator(enq=True)

    def test_all_good_preserves_main_approval(self) -> None:
        self._teslim(3)
        self._mega(["MAVI"] * 3)
        self.kalite.tur()
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["ordersById"]["WO"]["status"], "pending_approval")
        self.assertEqual([event["event_type_id"] for event in self._events()], [48, 48, 48, 47])
        self.assertEqual(self._post("/api/v2/is-emri/kapat-eksik").status_code, 409)
