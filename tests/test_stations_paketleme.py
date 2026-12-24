from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.oee_state import OeeRuntimeStateManager
from mes_web.stations import bridge, paketleme
from mes_web.stations.izleyici import Kalite
from mes_web.stations.kayit import Kayit
from mes_web.stations.ortam import RayOrtami
from mes_web.stations.routes import build_station_router
from mes_web.stations.table import STATIONS
from test_fake_cihazlar import fake_mega
from test_stations import _Sink, _hazirla, _manager
from test_stations_link import stamp


class PaketBolmeTests(unittest.TestCase):
    def test_pairs_first_then_single(self) -> None:
        self.assertEqual([paketleme.paket_bol(n) for n in range(6)], [[], [1], [2], [2, 1], [2, 2], [2, 2, 1]])

    def test_steps_come_from_erpnext_and_box_step_repeats(self) -> None:
        self.assertEqual(paketleme.adimlar({}, 1), list(paketleme.VARSAYILAN_ADIMLAR))
        order = {"erpnext": {"paketleme_adimlari": ["Kutuyu koy", "Etiketle"]}}
        self.assertEqual(paketleme.adimlar(order, 2), ["1. kutuyu koy", "2. kutuyu koy", "Etiketle"])


class DortIstasyonTests(unittest.TestCase):
    """Iki emir ayni anda farkli istasyonlarda; bir emir dort istasyonu bastan sona gezer."""

    def setUp(self) -> None:
        klasor = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.manager, self.sink = _manager(klasor, qty=3, orders=2, shift=False), _Sink()
        self.saniye = 0
        self.kayit = Kayit(lambda: self.manager, lambda: self.sink, self.simdi)
        ortam = RayOrtami(lambda: self.manager, lambda: self.sink, self.simdi, Path(klasor), self.kayit)
        self.kalite = Kalite(ortam)
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink, self.simdi, Path(klasor)))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.no = 0

    def simdi(self) -> str:
        self.saniye += 1
        return f"2026-12-24T09:{self.saniye // 60:02d}:{self.saniye % 60:02d}+03:00"

    def post(self, yol: str, kod: int = 200, **govde):
        self.no += 1
        yanit = self.client.post(f"/api/v2/{yol}", json={"request_id": f"r{self.no}", **govde})
        self.assertEqual(yanit.status_code, kod, yanit.text)
        return yanit.json()

    def kes_ve_bantla(self, oid: str) -> None:
        self.post("istasyonlar/kesim/basla", order_id=oid)
        for i in range(6):
            bridge.kesim_kaydi(self.kayit, request_id=f"{oid}-up-{i}")
        self.post("istasyonlar/kesim/bitir")
        self.post("istasyonlar/bantlama/basla", order_id=oid)
        for _ in range(3):
            for adim in range(1, 6):
                self.post("bantlama/adim", adim=adim)
        self.post("istasyonlar/bantlama/bitir")

    def test_first_login_opens_shift_and_checklist_is_required_per_station(self) -> None:
        self.assertEqual(self.post("istasyonlar/kesim/basla", 409, order_id="WO-1")["detail"], "VARDIYA_KAPALI")
        self.post("istasyonlar/kesim/ise-basla")
        self.assertTrue(self.manager.read_state()["shift"]["active"])
        self.assertIn("system", [kod for kod, _ in self.sink.events])
        self.assertEqual(self.post("istasyonlar/kesim/kontrol", 409, adimlar=["Servo bölgesi boş"])["detail"], "KONTROL_EKSIK")
        _hazirla(self.client, "kesim")
        self.post("istasyonlar/kesim/basla", order_id="WO-1")
        self.assertEqual(self.post("istasyonlar/bantlama/kontrol", 409, adimlar=[])["detail"], "ISE_BASLANMADI")
        baslangic = self.manager.read_state()["shift"]["startedAt"]
        _hazirla(self.client, "bantlama")
        self.assertEqual(self.manager.read_state()["shift"]["startedAt"], baslangic)

    def test_two_orders_run_at_two_stations_and_full_route_finishes(self) -> None:
        _hazirla(self.client, *(s.id for s in STATIONS))
        self.kes_ve_bantla("WO-1")
        self.assertEqual(self.post("istasyonlar/paketleme/basla", 409, order_id="WO-1")["detail"], "KONVEYOR_BITMEDI")
        self.post("istasyonlar/konveyor/basla", order_id="WO-1")
        self.post("istasyonlar/kesim/basla", order_id="WO-2")
        state = self.manager.read_state()
        self.assertEqual(state["stations"]["aktif"], {"konveyor": "WO-1", "kesim": "WO-2"})
        self.assertEqual(state["workOrders"]["activeOrderId"], "WO-1")
        bridge.kesim_kaydi(self.kayit, request_id="iki-up")
        for line in fake_mega.uret(["KIRMIZI"] * 3, 700):
            self.manager.apply_mega_log(line, self.simdi())
        self.kalite.tur()
        state = self.manager.read_state()
        self.assertEqual(state["stations"]["orders"]["WO-2"]["kesim"]["adet"], 1)
        self.assertEqual(state["stations"]["orders"]["WO-1"]["kesim"]["adet"], 6)
        self.post("istasyonlar/konveyor/bitir")
        self.post("istasyonlar/paketleme/basla", order_id="WO-1")

        paketler = self.client.get("/api/v2/paketleme").json()["paketler"]
        self.assertEqual([(p["boyut"], len(p["adimlar"]), len(p["kutular"])) for p in paketler], [(2, 6, 2), (1, 5, 1)])
        self.assertEqual(self.post("paketleme/adim", 409, paket=2, adim=1)["detail"], "ADIM_SIRASI")
        self.post("paketleme/adim", paket=1, adim=1)
        # Yeniden baslatma: durum dosyadan okunur, yarim paket kaldigi adimdan surer.
        yeniden = OeeRuntimeStateManager(self.manager.path)
        yeniden.deactivate_active_shift_on_startup()
        self.assertEqual(paketleme.progress(yeniden.read_state())["siradaki_adim"], 2)
        self.assertEqual(yeniden.read_state()["stations"]["aktif"], {"kesim": "WO-2", "paketleme": "WO-1"})
        for adim in range(2, 7):
            son = self.post("paketleme/adim", paket=1, adim=adim)["event"]
        self.assertEqual((son["event_type_id"], son["adet"], son["kutular"]), (55, 2, "WO-1-K001,WO-1-K002"))
        self.assertEqual(self.post("istasyonlar/paketleme/bitir", 409)["detail"], "MINIMUM_ALTINDA")
        for adim in range(1, 6):
            self.post("paketleme/adim", paket=2, adim=adim)
        olay = self.post("istasyonlar/paketleme/bitir")["event"]
        self.assertEqual((olay["erp_op"], olay["adet"]), ("Paketleme", 3))
        ozet = bridge.emir_ozeti(self.manager.read_state(), "WO-1")
        self.assertEqual((ozet["siradaki"], {r["durum"] for r in ozet["istasyonlar"].values()}), ("", {"bitti"}))

    def test_old_and_future_orders_are_hidden_and_open_ones_stay(self) -> None:
        def kur(state):
            orders = state["workOrders"]["ordersById"]
            orders["WO-2"]["erpnext"] = {"planlanan_baslangic": "2099-01-01 08:00:00"}
            orders["ESKI"] = {**orders["WO-1"], "orderId": "ESKI", "status": "completed"}
            return None, True

        self.manager.edit_stations(kur)
        self.assertEqual([e["order_id"] for e in bridge.gunun_emirleri(self.manager.read_state())], ["WO-1"])
        _hazirla(self.client, "kesim", "bantlama")
        self.kes_ve_bantla("WO-1")
        self.assertEqual(bridge.gunun_emirleri(self.manager.read_state())[0]["siradaki"], "konveyor")


if __name__ == "__main__":
    unittest.main()
