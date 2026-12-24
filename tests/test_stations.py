from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.stations import bridge
from mes_web.stations.kayit import Kayit
from mes_web.stations.table import OLAYLAR, STATIONS, Station, station_event_type_ids, validate_table

TZ = timezone(timedelta(hours=3))


class _Sink:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self.order_states = 0

    def record_kiosk_event(self, event_type, payload, received_at) -> None:
        self.events.append((event_type, payload))

    def record_work_order_state(self, state, received_at) -> None:
        self.order_states += 1

    def record_system_oee_log(self, raw_line, received_at) -> None:
        self.events.append(("system", {"note": raw_line}))


def _manager(temp_dir: str, *, qty: int = 2, shift: bool = True, orders: int = 1) -> OeeRuntimeStateManager:
    manager = OeeRuntimeStateManager(Path(temp_dir) / "oee_runtime_state.json")
    manager.write_state(default_runtime_state())
    manager.import_work_orders(
        [{"orderId": f"WO-{i}", "productCode": "BOX-RED", "stockCode": "BOX-RED", "stockName": "Kirmizi Kutu",
          "productColor": "red", "quantity": qty} for i in range(1, orders + 1)],
        validate_ferp_labels=False,
    )
    if shift:
        manager.apply_control("shift_start", now=datetime(2026, 12, 11, 8, 0, 0, tzinfo=TZ))
    return manager


def _kayit(manager: OeeRuntimeStateManager, sink: _Sink | None = None) -> Kayit:
    sink = sink or _Sink()
    return Kayit(lambda: manager, lambda: sink, lambda: "2026-12-11T08:01:00.000+03:00")


def _hazirla(client, *istasyonlar: str) -> None:
    """Kiosk girisi: ise basla + kontrol listesi."""
    satirlar = {s.id: s for s in STATIONS}
    for sid in istasyonlar:
        client.post(f"/api/v2/istasyonlar/{sid}/ise-basla", json={"request_id": f"giris-{sid}"}).raise_for_status()
        client.post(f"/api/v2/istasyonlar/{sid}/kontrol", json={
            "request_id": f"kontrol-{sid}", "adimlar": list(satirlar[sid].kontrol)}).raise_for_status()


class StationTableTests(unittest.TestCase):
    def test_table_is_valid_and_avoids_main_names_and_numbers(self) -> None:
        self.assertEqual(validate_table(), [])
        self.assertEqual(sorted(no for no in station_event_type_ids().values() if no < 52), list(range(40, 52)))
        self.assertEqual(station_event_type_ids()["erpnext_emir_iptal"], 53)
        self.assertTrue(all(s.kontrol for s in STATIONS))
        bad = STATIONS + (Station("station1", "x", 9, "manual", "x", "x"),)
        self.assertEqual(validate_table(bad), ["station1: station1/station2 adi kullanilamaz"])
        self.assertIn("ayni olay numarasi iki kez", validate_table(STATIONS, OLAYLAR + (OLAYLAR[0],)))

    def test_excel_event_ids_come_from_table_and_do_not_shift_main_numbers(self) -> None:
        from mes_web.excel_runtime import EVENT_TYPE_IDS

        self.assertEqual(EVENT_TYPE_IDS["station2_quality_scrap"], 34)
        self.assertEqual(EVENT_TYPE_IDS["giyotin_kalkti"], 40)
        self.assertEqual(EVENT_TYPE_IDS["operasyon_tamamlandi"], 47)
        self.assertEqual(EVENT_TYPE_IDS["bantlama_adim"], 51)
        self.assertEqual([s.id for s in STATIONS if s.kind == "manual"], ["kesim", "bantlama", "paketleme"])


class StationStateTests(unittest.TestCase):
    def test_stations_section_survives_state_file_round_trip(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = OeeRuntimeStateManager(Path(d) / "s.json")
            state = manager.read_state()
            state["stations"] = {"orders": {"WO-1": {"kesim": {"durum": "basladi", "adet": 3}}}}
            manager.write_state(state)
            self.assertEqual(manager.read_state()["stations"]["orders"]["WO-1"]["kesim"]["adet"], 3)

    def test_edit_stations_writes_only_when_changed(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = OeeRuntimeStateManager(Path(d) / "s.json")
            manager.write_state(default_runtime_state())

            def degistir(state):
                state["stations"]["x"] = 1
                return "ok", False

            self.assertEqual(manager.edit_stations(degistir), ("ok", False))
            self.assertNotIn("x", manager.read_state()["stations"])

    def test_station_orders_are_bounded(self) -> None:
        state = default_runtime_state()
        for i in range(bridge.MAX_ORDERS + 5):
            bridge.station_row(state, f"WO-{i}", "kesim")
        orders = state["stations"]["orders"]
        self.assertEqual(len(orders), bridge.MAX_ORDERS)
        self.assertNotIn("WO-0", orders)
        self.assertIn(f"WO-{bridge.MAX_ORDERS + 4}", orders)

    def test_old_state_file_without_stations_still_loads(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "s.json"
            old = default_runtime_state()
            old.pop("stations")
            path.write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual(OeeRuntimeStateManager(path).read_state()["stations"], {})


class StationLifecycleTests(unittest.TestCase):
    def test_start_requires_open_shift(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, shift=False)
            with self.assertRaisesRegex(ValueError, "VARDIYA_KAPALI"):
                bridge.basla_kaydi(_kayit(manager), manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            self.assertEqual(manager.read_state()["stations"], {})

    def test_cut_start_leaves_core_order_queued_and_station_takes_one_order(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, orders=2)
            sonuc = bridge.basla_kaydi(_kayit(manager), manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            self.assertEqual(sonuc["olay"]["event_type_id"], 46)
            state = manager.read_state()
            self.assertEqual(state["workOrders"]["activeOrderId"], "")
            self.assertEqual(state["workOrders"]["ordersById"]["WO-1"]["status"], "queued")
            self.assertEqual(state["stations"]["aktif"], {"kesim": "WO-1"})
            with self.assertRaisesRegex(ValueError, "BASKA_IS_EMRI_AKTIF"):
                bridge.basla_kaydi(_kayit(manager), manager, "kesim", {"request_id": "b2", "order_id": "WO-2"})
            with self.assertRaisesRegex(ValueError, "ZATEN_BASLADI"):
                bridge.basla_kaydi(_kayit(manager), manager, "kesim", {"request_id": "b3"})
            self.assertEqual(manager.drop_queued_orders(["WO-1", "WO-2"])["dropped"], ["WO-2"])

    def test_finish_below_minimum_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, qty=3)
            kayit = _kayit(manager)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            for i in range(5):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}", n=i + 1, boot="B1")
            with self.assertRaisesRegex(ValueError, "MINIMUM_ALTINDA"):
                bridge.bitir_kaydi(kayit, manager, "kesim", {"request_id": "f1"})
            row = manager.read_state()["stations"]["orders"]["WO-1"]["kesim"]
            self.assertEqual((row["durum"], row["adet"]), ("basladi", 5))

    def test_extra_cuts_are_free_and_go_to_buffer_stock(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, qty=2)  # minimum = 2 kutu x 2 bant = 4
            kayit = _kayit(manager)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            for i in range(4 + 3):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}", n=i + 1, boot="B1")
            prog = bridge.emir_ozeti(manager.read_state(), "WO-1")["istasyonlar"]["kesim"]
            self.assertEqual((prog["adet"], prog["minimum"], prog["fazla"], prog["bitir_acik"]), (7, 4, 3, True))
            olay = bridge.bitir_kaydi(kayit, manager, "kesim", {"request_id": "f1"})["olay"]
            self.assertEqual((olay["event_type_id"], olay["erp_op"], olay["adet"], olay["fazla"]), (47, "Kesim", 7, 3))
            state = manager.read_state()
            self.assertEqual(state["stations"]["ara_stok"], {"red": 3})
            self.assertEqual(state["stations"]["orders"]["WO-1"]["kesim"]["durum"], "bitti")
            gec = bridge.kesim_kaydi(kayit, request_id="up-late", n=99, boot="B1")["olay"]  # bitti sonrasi UP
            self.assertEqual((gec["durum"], gec["sayildi"], gec["neden"]), ("izinsiz", False, "KESIM_BASLAMADI"))
            self.assertEqual(manager.read_state()["stations"]["orders"]["WO-1"]["kesim"]["adet"], 7)

    def test_unpermitted_cut_is_recorded_but_not_counted(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            sink = _Sink()
            kayit = _kayit(manager, sink)
            sonuc = bridge.kesim_kaydi(kayit, request_id="up-erken", n=1, boot="B9")  # Basla'dan once
            self.assertFalse(sonuc["yinelenen"])
            state = manager.read_state()
            self.assertEqual([(e["kod"], e["durum"], e["sayildi"]) for e in state["stations"]["events"]],
                             [("giyotin_kalkti", "izinsiz", False)])
            self.assertNotIn("WO-1", state["stations"]["orders"])
            self.assertEqual(sink.events[0][0], "giyotin_kalkti")
            self.assertIn("durum=izinsiz", sink.events[0][1]["note"])
            self.assertIn("neden=KESIM_BASLAMADI", sink.events[0][1]["note"])
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            sayilan = bridge.kesim_kaydi(kayit, request_id="up-1", n=2, boot="B9")["olay"]
            self.assertEqual((sayilan["durum"], sayilan["adet"]), ("sayildi", 1))

    def test_taping_does_not_start_before_cutting_is_finished(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, qty=1)
            kayit = _kayit(manager)
            with self.assertRaisesRegex(ValueError, "IS_EMRI_SECILMEDI"):
                bridge.basla_kaydi(kayit, manager, "bantlama", {"request_id": "t0"})
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            with self.assertRaisesRegex(ValueError, "KESIM_BITMEDI"):
                bridge.basla_kaydi(kayit, manager, "bantlama", {"request_id": "t1", "order_id": "WO-1"})
            for i in range(2):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}")
            bridge.bitir_kaydi(kayit, manager, "kesim", {"request_id": "f1"})
            olay = bridge.basla_kaydi(kayit, manager, "bantlama", {"request_id": "t2", "order_id": "WO-1"})["olay"]
            self.assertEqual((olay["istasyon"], olay["order_id"]), ("bantlama", "WO-1"))

    def test_taping_finish_opens_after_minimum_boxes(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, qty=2)
            sink = _Sink()
            kayit = _kayit(manager, sink)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            for i in range(4):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}")
            bridge.bitir_kaydi(kayit, manager, "kesim", {"request_id": "f1"})
            with self.assertRaisesRegex(ValueError, "BANTLAMA_BASLAMADI"):
                bridge.kutu_bitti_kaydi(kayit, request_id="k0", box_id="WO-1-K001")
            bridge.basla_kaydi(kayit, manager, "bantlama", {"request_id": "t1", "order_id": "WO-1"})
            olay = bridge.kutu_bitti_kaydi(kayit, request_id="k1", box_id="WO-1-K001")["olay"]
            self.assertEqual((olay["event_type_id"], olay["adet"], olay["box_id"]), (41, 1, "WO-1-K001"))
            with self.assertRaisesRegex(ValueError, "KUTU_ZATEN_SAYILDI"):
                bridge.kutu_bitti_kaydi(kayit, request_id="k1-yeni", box_id="WO-1-K001")
            prog = bridge.emir_ozeti(manager.read_state(), "WO-1")["istasyonlar"]["bantlama"]
            self.assertEqual((prog["adet"], prog["minimum"], prog["bitir_acik"]), (1, 2, False))
            with self.assertRaisesRegex(ValueError, "MINIMUM_ALTINDA"):
                bridge.bitir_kaydi(kayit, manager, "bantlama", {"request_id": "f2"})
            bridge.kutu_bitti_kaydi(kayit, request_id="k2", box_id="WO-1-K002")
            self.assertTrue(bridge.emir_ozeti(manager.read_state(), "WO-1")["istasyonlar"]["bantlama"]["bitir_acik"])
            son = bridge.bitir_kaydi(kayit, manager, "bantlama", {"request_id": "f3"})["olay"]
            self.assertEqual((son["erp_op"], son["adet"], son["fazla"]), ("Bantlama", 2, 0))
            self.assertEqual([e[0] for e in sink.events].count("bantlama_kutu_bitti"), 2)
            self.assertIn("box_id=WO-1-K002", [e[1]["note"] for e in sink.events if e[0] == "bantlama_kutu_bitti"][-1])

    def test_same_request_id_is_counted_once(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            sink = _Sink()
            kayit = _kayit(manager, sink)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            bridge.kesim_kaydi(kayit, request_id="same", n=1, boot="B1")
            ikinci = bridge.kesim_kaydi(kayit, request_id="same", n=1, boot="B1")
            self.assertTrue(ikinci["yinelenen"])
            self.assertEqual(manager.read_state()["stations"]["orders"]["WO-1"]["kesim"]["adet"], 1)
            self.assertEqual([e[0] for e in sink.events], ["istasyon_basladi", "giyotin_kalkti"])

    def test_conveyor_state_untouched_by_station_records(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            kayit = _kayit(manager)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"})
            before = manager.read_state()
            for i in range(5):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}")
            bridge.bitir_kaydi(kayit, manager, "kesim", {"request_id": "f1"})
            after = manager.read_state()
            for key in ("counts", "station1", "station2", "itemsById", "queueOrder", "workOrders"):
                self.assertEqual(before[key], after[key], key)

    def test_fifth_station_is_one_table_row(self) -> None:
        extra = STATIONS + (Station("kalite", "Kalite", 5, "manual", "Kalite", "Kalite Masasi", "kutu", 1,
                                    needs="bantlama"),)
        self.assertEqual(validate_table(extra), [])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            kayit = _kayit(manager)
            bridge.basla_kaydi(kayit, manager, "kesim", {"request_id": "b1", "order_id": "WO-1"}, extra)
            with self.assertRaisesRegex(ValueError, "BANTLAMA_BITMEDI"):
                bridge.basla_kaydi(kayit, manager, "kalite", {"request_id": "q1", "order_id": "WO-1"}, extra)
            self.assertIn("kalite", bridge.emir_ozeti(manager.read_state(), "WO-1", extra)["istasyonlar"])


try:
    from fastapi.testclient import TestClient
    import mes_web.app as app_module
except ModuleNotFoundError:  # pragma: no cover
    TestClient = None
    app_module = None


class StationApiTests(unittest.TestCase):
    def _client(self, manager, sink):
        if TestClient is None:
            self.skipTest("fastapi yok")
        runtime = type("R", (), {"excel_sink": sink, "oee_manager": manager})()
        for p in (patch.object(app_module, "oee_state_manager", manager), patch.object(app_module, "runtime_service", runtime)):
            p.start()
            self.addCleanup(p.stop)
        client = TestClient(app_module.create_app())
        self.addCleanup(client.close)
        return client

    def test_shift_closed_start_returns_409(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            client = self._client(_manager(d, shift=False), _Sink())
            res = client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b1", "order_id": "WO-1"})
            self.assertEqual((res.status_code, res.json()["detail"]), (409, "VARDIYA_KAPALI"))

    def test_tablet_page_lifecycle_and_event_feed(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, qty=1)
            sink = _Sink()
            client = self._client(manager, sink)
            self.assertEqual(client.get("/istasyon/kesim").status_code, 200)
            self.assertEqual(client.get("/istasyon/station1").status_code, 404)
            self.assertEqual(client.get("/istasyon/konveyor").status_code, 404)
            self.assertEqual(client.post("/api/v2/istasyonlar/kesim/basla", json={}).status_code, 400)
            liste = client.get("/api/v2/istasyonlar?istasyon=kesim").json()
            self.assertEqual((liste["vardiya_acik"], liste["progress"]["order"]), (True, None))
            self.assertEqual([e["order_id"] for e in liste["progress"]["emirler"]], ["WO-1"])
            self.assertEqual(client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b0", "order_id": "WO-1"}).json()["detail"], "KONTROL_GEREKLI")
            _hazirla(client, "kesim", "bantlama")
            self.assertEqual(client.post("/api/v2/istasyonlar/bantlama/basla", json={"request_id": "t0", "order_id": "WO-1"}).json()["detail"], "KESIM_BITMEDI")
            self.assertEqual(client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b1", "order_id": "WO-1"}).status_code, 200)
            res = client.post("/api/v2/istasyonlar/kesim/bitir", json={"request_id": "f0"})
            self.assertEqual((res.status_code, res.json()["detail"]), (409, "MINIMUM_ALTINDA"))
            kayit = Kayit(lambda: manager, lambda: sink, lambda: "t")
            for i in range(3):
                bridge.kesim_kaydi(kayit, request_id=f"up-{i}")
            self.assertEqual(client.post("/api/v2/istasyonlar/kesim/bitir", json={"request_id": "f1"}).status_code, 200)
            progress = client.get("/api/v2/istasyonlar?istasyon=kesim").json()["progress"]
            self.assertIsNone(progress["order"])
            self.assertEqual(progress["emirler"][0]["istasyonlar"]["kesim"]["durum"], "bitti")
            self.assertEqual(progress["ara_stok"], {"red": 1})
            olaylar = client.get("/api/v2/olaylar").json()["events"]
            self.assertEqual([e["kod"] for e in olaylar], ["istasyon_ise_basladi", "istasyon_kontrol_tamam"] * 2 + ["istasyon_basladi"] + ["giyotin_kalkti"] * 3 + ["operasyon_tamamlandi"])
            self.assertEqual(len(client.get("/api/v2/olaylar", params={"after": olaylar[-2]["seq"]}).json()["events"]), 1)
            self.assertIn(client.post("/api/v2/olaylar/sim", json={"run_id": "r"}).status_code, (404, 405))
            self.assertEqual([e[0] for e in sink.events][-1], "operasyon_tamamlandi")


if __name__ == "__main__":
    unittest.main()
