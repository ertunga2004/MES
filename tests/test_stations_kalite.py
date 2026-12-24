from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.stations import bridge, izleyici, routes_kutu
from mes_web.stations.izleyici import Kalite, kalite_ozeti
from mes_web.stations.kayit import section
from mes_web.stations.ortam import RayOrtami
from test_fake_cihazlar import fake_mega
from test_stations import _Sink, _kayit, _manager
from test_stations_link import konveyoru_baslat, stamp


class KaliteTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.manager = _manager(directory.name, qty=3, orders=2)
        self.sink = _Sink()
        self.kayit = _kayit(self.manager, self.sink)
        ortam = RayOrtami(lambda: self.manager, lambda: self.sink, lambda: stamp(50), Path(directory.name), self.kayit)
        self.kalite = Kalite(ortam)
        app = FastAPI()
        app.include_router(routes_kutu.build_router(ortam))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        konveyoru_baslat(self.manager, "WO-1", 3)
        self.saniye = 10
        self.istek = 0

    def _satir(self, line: str) -> None:
        self.manager.apply_mega_log(line, stamp(self.saniye))
        self.saniye += 1

    def _mega(self, *renkler: str, ilk: int = 700, yalniz_enq: bool = False) -> None:
        for line in fake_mega.uret(list(renkler), ilk):
            if not yalniz_enq or "QUEUE=ENQ" in line:
                self._satir(line)

    def _belirsiz(self, measure_id: int, final: str = "BELIRSIZ") -> None:
        self._satir(f"MEGA|TCS3200|STATE=MEASURING|MEASURE_ID={measure_id}|ITEM_ID=0|FINAL={final}|REVIEW=1")

    def _karar(self, box: str, karar: str, kod: int = 200):
        self.istek += 1
        yanit = self.client.post("/api/v2/kalite/karar", json={
            "request_id": f"k{self.istek}", "order_id": "WO-1", "box_id": box, "karar": karar})
        self.assertEqual(yanit.status_code, kod, yanit.text)
        return yanit.json()

    def _durumlar(self) -> list[str]:
        self.kalite.tur()
        return [k["durum"] for k in kalite_ozeti(self.manager.read_state())["kutular"]]

    def _bitir(self):
        self.istek += 1
        return bridge.bitir_kaydi(self.kayit, self.manager, "konveyor", {"request_id": f"b{self.istek}"})["olay"]

    def _sayac(self) -> tuple[int, int, int]:
        c = self.manager.read_state()["counts"]
        return c["good"], c["rework"], c["scrap"]

    def test_matching_boxes_are_good_by_default_and_finish_frees_the_belt(self) -> None:
        self._mega("KIRMIZI", "KIRMIZI", "KIRMIZI")
        self.assertEqual(self._durumlar(), ["saglam"] * 3)
        self.kalite.tur()
        olay = self._bitir()
        self.assertEqual((olay["erp_op"], olay["adet"]), ("Renk Ayirma", 3))
        state = self.manager.read_state()
        self.assertEqual(state["workOrders"]["activeOrderId"], "")
        self.assertEqual(state["workOrders"]["ordersById"]["WO-1"]["status"], "completed")
        self.assertEqual(bridge.aktif(state, "konveyor"), "")
        self.assertEqual([e["event_type_id"] for e in state["stations"]["events"]].count(48), 3)
        self.assertEqual(self._sayac(), (3, 0, 0))

    def test_mismatch_waits_for_operator_and_scrap_reduces_packing_target(self) -> None:
        self._mega("KIRMIZI", "MAVI", "KIRMIZI")
        self.assertEqual(self._durumlar(), ["saglam", "uyusmazlik", "saglam"])
        with self.assertRaisesRegex(ValueError, "KARAR_BEKLEYEN_KUTU"):
            self._bitir()
        self.assertEqual(self._sayac(), (2, 0, 0))  # kararsiz kutu OEE'de saglam gorunmez
        self.assertEqual(self._karar("WO-1-K002", "hurda")["event"]["event_type_id"], 49)
        self.assertEqual(self._sayac(), (2, 0, 1))
        self.assertEqual(self._bitir()["adet"], 2)
        ozet = bridge.emir_ozeti(self.manager.read_state(), "WO-1")
        self.assertEqual((ozet["siradaki"], ozet["istasyonlar"]["paketleme"]["minimum"]), ("paketleme", 2))

    def test_operator_can_change_a_default_decision_until_finish(self) -> None:
        self._mega("KIRMIZI", "KIRMIZI", "KIRMIZI")
        self._durumlar()
        self._karar("WO-1-K001", "hurda")
        self._karar("WO-1-K002", "rework")
        self.assertEqual(self._durumlar(), ["hurda", "rework", "saglam"])
        self.assertEqual(self._sayac(), (1, 1, 1))
        self._karar("WO-1-K001", "saglam")
        self.assertEqual(self._sayac(), (2, 1, 0))
        self._bitir()
        self.assertEqual(self._karar("WO-1-K001", "hurda", 409)["detail"], "ACTIVE_ORDER_MISMATCH")

    def test_uncertain_box_is_reworked_by_next_suitable_box(self) -> None:
        self._mega("KIRMIZI")
        self._belirsiz(90)
        self.assertEqual(self._durumlar(), ["saglam", "belirsiz", "bekliyor"])
        self.assertEqual(self._karar("WO-1-K002", "saglam", 409)["detail"], "BELIRSIZ_KUTU")
        self.assertEqual(self._karar("WO-1-K002", "rework")["event"]["event_type_id"], 58)
        self.assertEqual(self._durumlar()[1], "rework_bekleniyor")
        self._mega("KIRMIZI", "KIRMIZI", ilk=800)
        self.assertEqual(self._durumlar(), ["saglam", "rework", "saglam"])
        self.assertEqual(self._sayac(), (2, 1, 0))
        self.assertEqual(self._bitir()["adet"], 3)

    def test_refed_uncertain_box_counts_as_rework_without_a_click(self) -> None:
        self._belirsiz(90)
        self._mega("KIRMIZI", "KIRMIZI")
        self.assertEqual(self._durumlar(), ["belirsiz", "saglam", "saglam"])
        self._mega("KIRMIZI", ilk=800)
        self.assertEqual(self._durumlar(), ["rework", "saglam", "saglam"])

    def test_uncertain_twice_keeps_one_box_waiting(self) -> None:
        self._mega("KIRMIZI", "KIRMIZI")
        self._belirsiz(90)
        self._durumlar()
        self._karar("WO-1-K003", "rework")
        self._belirsiz(91)
        self.assertEqual(self._durumlar()[2], "belirsiz")
        self._karar("WO-1-K003", "hurda")
        self.assertEqual(self._durumlar()[2], "hurda")
        self.assertEqual(self._sayac(), (2, 0, 1))
        self.assertEqual(self._bitir()["adet"], 2)

    def test_box_dropped_by_full_mega_queue_waits_like_uncertain(self) -> None:
        self._belirsiz(90, final="KIRMIZI")
        self.assertEqual(self._durumlar(), ["belirsiz", "bekliyor", "bekliyor"])
        self.assertEqual(self.manager.read_state()["stations"]["belirsiz"][0]["neden"], "kuyruk_dolu")

    def test_extra_box_is_shown_but_not_written_to_the_order(self) -> None:
        self._mega("KIRMIZI", "KIRMIZI", "KIRMIZI", "KIRMIZI")
        self._durumlar()
        ozet = kalite_ozeti(self.manager.read_state())
        self.assertEqual((ozet["fazla"], ozet["saglam"], ozet["bitir_acik"]), (1, 3, True))
        self.assertEqual(self._sayac(), (3, 0, 0))
        self.assertEqual(self._bitir()["adet"], 3)

    def test_queue_size_and_limit_are_reported(self) -> None:
        self._mega(*["KIRMIZI"] * 6, yalniz_enq=True)
        ozet = kalite_ozeti(self.manager.read_state())
        self.assertEqual((ozet["kuyruk"], ozet["kuyruk_dolu"]), (izleyici.MEGA_KUYRUK_SINIRI, True))

    def test_all_scrap_skips_packing(self) -> None:
        self._mega("MAVI", "MAVI", "MAVI")
        self._durumlar()
        for no in (1, 2, 3):
            self._karar(f"WO-1-K00{no}", "hurda")
        self.assertEqual(self._bitir()["adet"], 0)
        ozet = bridge.emir_ozeti(self.manager.read_state(), "WO-1")
        self.assertEqual((ozet["siradaki"], ozet["istasyonlar"]["paketleme"]["durum"]), ("", "bitti"))

    def test_lost_action_leaves_boxes_waiting_for_a_decision(self) -> None:
        self._mega("KIRMIZI", "MAVI")
        self._durumlar()
        yanit = self.client.post("/api/v2/kalite/kayip", json={"request_id": "kayip", "order_id": "WO-1"}).json()
        self.assertEqual(yanit["kayip"], ["WO-1-K003"])
        self._karar("WO-1-K002", "saglam")
        self.assertEqual(self._bitir()["adet"], 2)

    def test_lost_boxes_become_scrap_once_and_late_item_stays_scrap(self) -> None:
        self._mega("KIRMIZI")
        self._mega("KIRMIZI", ilk=701, yalniz_enq=True)
        govde = {"request_id": "kayip", "order_id": "WO-1"}
        self.assertEqual(self.client.post("/api/v2/kalite/kayip", json=govde).json()["kayip"], ["WO-1-K002", "WO-1-K003"])
        self.assertTrue(self.client.post("/api/v2/kalite/kayip", json=govde).json()["duplicate"])
        self.assertEqual(self._sayac(), (1, 0, 1))  # K003 hic olculmedi; K002 bantta, tamamlaninca sayilir
        for line in fake_mega.uret(["KIRMIZI"], 701)[1:]:
            self._satir(line)
        self.kalite.tur()
        self.assertEqual(self._sayac(), (1, 0, 2))

    def test_good_needs_a_box_that_left_the_belt(self) -> None:
        self._mega("KIRMIZI", yalniz_enq=True)
        self.assertEqual(self._karar("WO-1-K001", "saglam", 409)["detail"], "KUTU_BANTTA")

    def test_only_the_conveyor_order_is_matched(self) -> None:
        def ikinci_emir(state):
            section(state)["kutular"]["WO-2-K001"] = {"order_id": "WO-2", "durum": "teslim", "teslim_at": stamp(0), "karar": ""}
            return None, True

        self.manager.edit_stations(ikinci_emir)
        self._mega("KIRMIZI", "KIRMIZI", "KIRMIZI", "KIRMIZI")
        self._durumlar()
        state = self.manager.read_state()
        self.assertNotIn("WO-2-K001", state["stations"]["links"])
        self.assertEqual(state["stations"]["kutular"]["WO-2-K001"]["karar"], "")

    def test_interrupted_finish_can_be_repeated(self) -> None:
        self._mega("KIRMIZI", "KIRMIZI", "KIRMIZI")
        self._durumlar()
        self.manager.accept_active_work_order()  # cekirdek kapandi, istasyon satiri yazilmadan kesildi
        self.assertEqual(self._bitir()["adet"], 3)

    def test_interrupted_start_can_be_repeated(self) -> None:
        def istasyon_satiri_kayip(state):
            state["stations"]["aktif"].pop("konveyor")
            state["stations"]["orders"]["WO-1"].pop("konveyor")
            return None, True

        self.manager.edit_stations(istasyon_satiri_kayip)
        bridge.basla_kaydi(self.kayit, self.manager, "konveyor", {"request_id": "tekrar", "order_id": "WO-1"})
        self.assertEqual(bridge.aktif(self.manager.read_state(), "konveyor"), "WO-1")

    def test_endpoints_validate_request_fields(self) -> None:
        for path in ("/api/v2/kalite/kayip", "/api/v2/kalite/karar"):
            for field, detail in (("request_id", "REQUEST_ID_GEREKLI"), ("order_id", "IS_EMRI_SECILMEDI")):
                for value in (None, "", " ", 12):
                    with self.subTest(path=path, field=field, value=value):
                        payload = {"request_id": "operator-1", "order_id": "WO-1", field: value}
                        response = self.client.post(path, json=payload)
                        self.assertEqual((response.status_code, response.json()["detail"]), (400, detail))
        self.assertEqual(self._karar("WO-1-K001", "belki", 409)["detail"], "KARAR_GECERSIZ")
        self.assertEqual(self._karar("YOK", "hurda", 409)["detail"], "KUTU_BULUNAMADI")


if __name__ == "__main__":
    unittest.main()
