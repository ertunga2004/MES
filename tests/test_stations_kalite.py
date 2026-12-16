from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.erpnext import hooks, kapi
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
        self._mega(["KIRMIZI"] * 3)
        self.assertEqual(self.manager.read_state()["station1"]["componentBuffer"]["byColor"]["red"], 3)
        write = self.kayit.kaydet
        repeat_results = []

        def interrupted(olay, apply=None):
            if olay.get("kod") == "konveyor_hurda":
                raise OSError("kayıt kesildi")
            return write(olay, apply)

        with patch.object(self.kayit, "kaydet", side_effect=interrupted), self.assertRaises(OSError):
            self.kalite.tur()
        self.assertEqual(self.manager.read_state()["station1"]["componentBuffer"]["byColor"]["red"], 2)
        drop_once = self.manager.hurda_tampondan_dus

        def replay(*args, **kwargs):
            result = drop_once(*args, **kwargs)
            repeat_results.append(result)
            return result

        with patch.object(self.manager, "hurda_tampondan_dus", side_effect=replay) as drop:
            self.kalite.tur()
            self.kalite.tur()
        drop.assert_called_once_with("red", anahtar="WO-K001", adet=1)
        [repeat] = repeat_results
        self.assertEqual((repeat["yinelenen"], repeat["dusen"]), (True, 0))
        state = self.manager.read_state()
        self.assertEqual(state["station1"]["componentBuffer"]["byColor"]["red"], 2)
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
        closed = self._post("/api/v2/is-emri/kapat-eksik")
        self.assertEqual(closed.status_code, 200)
        self.assertEqual((closed.json()["status"], closed.json()["order"]["goodQty"]), ("completed", 1))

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
        self._teslim(2, iptal=True)
        self._mega(["MAVI"])
        if enq:
            for line in fake_mega.uret(["MAVI"], 701):
                if "QUEUE=ENQ" in line:
                    self.manager.apply_mega_log(line, stamp(30))
        with (
            patch.object(hooks, "report", return_value={"status": "rejected"}) as report,
            patch.object(kapi, "kapat_kisa", wraps=kapi.kapat_kisa) as close,
        ):
            self.kalite.tur()
            self.assertEqual([event["event_type_id"] for event in self._events()], [48])
            self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "WO")
            early = self._post("/api/v2/kalite/kayip")
            self.assertEqual((early.status_code, early.json()["detail"]), (409, "KUTULAR_BITMEDI"))
            close.assert_not_called()
            self._teslim(2, iptal=True, bantlama_bitti=True)
            lost = self._post("/api/v2/kalite/kayip")
            self.assertEqual((lost.status_code, lost.json()["kayip"]), (200, ["WO-K002"]))
            self.kalite.tur()
            self.kalite.tur()
        close.assert_called_once()
        self.assertEqual(close.call_args.args, (self.manager, "erp_iptal"))
        self.assertEqual(close.call_args.kwargs["expected_order_id"], "WO")
        report.assert_called_once()
        result = report.call_args.args[0]
        self.assertTrue(result["kisa_kapama"])
        self.assertEqual((result["order"]["status"], result["order"]["goodQty"]), ("completed", 1))
        events = self._events()
        self.assertEqual([event["event_type_id"] for event in events], [48, 49, 47])
        self.assertEqual(events[1]["neden"], "kayip")
        self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "")
        self.assertTrue(self._post("/api/v2/kalite/kayip").json()["duplicate"])
        self.manager.start_work_order("NEXT", operator_code="OP-1", transition_reason="sonraki")

    def test_cancel_without_enq_requires_operator_then_auto_closes_once(self) -> None:
        self._cancel_requires_operator(enq=False)

    def test_cancel_with_unfinished_enq_requires_operator_then_auto_closes_once(self) -> None:
        self._cancel_requires_operator(enq=True)

    def test_cancelled_order_waits_for_conveyor_and_core_good_counts_to_match(self) -> None:
        self._teslim(0, iptal=True, bantlama_bitti=True)
        self._mega(["MAVI"])
        with (
            patch.object(hooks, "report", return_value={"status": "rejected"}) as report,
            patch.object(kapi, "kapat_kisa", wraps=kapi.kapat_kisa) as close,
        ):
            with self.assertLogs("mes_web.stations.izleyici", level="ERROR") as logs:
                self.kalite.tur()
                self.kalite.tur()
            self.assertEqual(len(logs.output), 1)
            self.assertIn("WO", logs.output[0])
            self.assertIn("onay=0", logs.output[0])
            self.assertIn("goodQty=1", logs.output[0])
            self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "WO")
            close.assert_not_called()
            report.assert_not_called()

            self._teslim(1, iptal=True, bantlama_bitti=True)
            self.kalite.tur()
            self.kalite.tur()
            close.assert_called_once()
            report.assert_called_once()
            closed = report.call_args.args[0]["order"]
            self.assertEqual((closed["status"], closed["goodQty"]), ("completed", 1))
        self.assertEqual(self.manager.read_state()["workOrders"]["activeOrderId"], "")

    def test_previous_order_does_not_finish_again_after_receipt_expires(self) -> None:
        self._teslim(3)
        self._mega(["MAVI", "MAVI", "KIRMIZI"])
        self.kalite.tur()
        self.assertEqual(self._post("/api/v2/is-emri/kapat-eksik").json()["status"], "completed")
        self.manager.start_work_order("NEXT", operator_code="OP-1", transition_reason="sonraki")

        def expire_previous_order(state):
            data = section(state)
            del data["orders"]["WO"]
            del data["receipts"]["konveyor-bitti-WO"]
            return None, True

        self.manager.edit_stations(expire_previous_order)
        snapshot = self.manager.read_state()
        self.assertEqual(snapshot["workOrders"]["activeOrderId"], "NEXT")
        self.assertIn("WO-K001", snapshot["stations"]["kutular"])
        self.kalite.tur()
        completions = [event["order_id"] for event in self._events() if event["event_type_id"] == 47]
        self.assertEqual(completions, ["WO"])

    def test_endpoints_reject_missing_empty_and_nonstring_request_fields(self) -> None:
        for path in ("/api/v2/kalite/kayip", "/api/v2/is-emri/kapat-eksik"):
            for field, detail in (("request_id", "REQUEST_ID_GEREKLI"), ("order_id", "IS_EMRI_SECILMEDI")):
                for value in (None, "", " ", 12):
                    with self.subTest(path=path, field=field, value=value):
                        payload = {"request_id": "operator-1", "order_id": "WO"}
                        if value is None:
                            del payload[field]
                        else:
                            payload[field] = value
                        response = self.client.post(path, json=payload)
                        self.assertEqual((response.status_code, response.json()["detail"]), (400, detail))

    def test_all_good_preserves_main_approval(self) -> None:
        self._teslim(3)
        self._mega(["MAVI"] * 3)
        self.kalite.tur()
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["ordersById"]["WO"]["status"], "pending_approval")
        self.assertEqual([event["event_type_id"] for event in self._events()], [48, 48, 48, 47])
        self.assertEqual(self._post("/api/v2/is-emri/kapat-eksik").status_code, 409)

    def test_kiosk_approval_before_quality_pass_still_records_conveyor_finish_once(self) -> None:
        self._teslim(3)
        self._mega(["MAVI"] * 3)
        self.assertEqual(self._events(), [])
        accepted = self.manager.accept_active_work_order()
        self.assertEqual(accepted["order"]["status"], "completed")
        self.assertEqual(accepted["state"]["workOrders"]["activeOrderId"], "")
        self.manager.start_work_order("NEXT", operator_code="OP-1", transition_reason="sonraki")

        self.kalite.tur()
        self.kalite.tur()
        events = self._events()
        self.assertEqual([event["event_type_id"] for event in events], [48, 48, 48, 47])
        self.assertEqual((events[-1]["order_id"], events[-1]["adet"]), ("WO", 3))
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["activeOrderId"], "NEXT")
        self.assertEqual(state["stations"]["orders"]["WO"]["konveyor"]["durum"], "bitti")

    def test_conveyor_finish_retries_after_last_decision_is_saved(self) -> None:
        self._teslim(3)
        self._mega(["MAVI"] * 3)
        self.manager.accept_active_work_order()
        write = self.kayit.kaydet

        def interrupted(event, apply=None):
            if event["kod"] == "operasyon_tamamlandi":
                raise OSError("Konveyör bitiş kaydı kesildi")
            return write(event, apply)

        with patch.object(self.kayit, "kaydet", side_effect=interrupted), self.assertRaises(OSError):
            self.kalite.tur()
        self.assertEqual([event["event_type_id"] for event in self._events()], [48, 48, 48])

        self.kalite.tur()
        self.kalite.tur()
        self.assertEqual([event["event_type_id"] for event in self._events()], [48, 48, 48, 47])
