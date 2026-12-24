from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from itertools import count
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.stations import bridge
from mes_web.stations.izleyici import Kalite
from mes_web.stations.kayit import section
from mes_web.stations.ortam import RayOrtami
from mes_web.stations.routes import build_station_router
from test_fake_cihazlar import fake_mega
from test_stations import _Sink, _hazirla, _kayit, _manager
from test_stations_link import stamp


class TraceTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.manager = _manager(tmp.name)
        self.sink = _Sink()
        self.kayit = _kayit(self.manager, self.sink)
        ortam = RayOrtami(lambda: self.manager, lambda: self.sink, lambda: stamp(0),
                         self.directory, self.kayit)
        self.kalite = Kalite(ortam)
        ticks = count()
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink,
                                                lambda: stamp(next(ticks)), self.directory))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.request_no = 0

    def _post(self, path: str, **payload):
        self.request_no += 1
        result = self.client.post(path, json={"request_id": f"trace-{self.request_no}", **payload})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_cut_tape_and_conveyor_decisions_trace_by_box(self) -> None:
        _hazirla(self.client, "kesim", "bantlama", "konveyor")
        self._post("/api/v2/istasyonlar/kesim/basla", order_id="WO-1")
        for cut in range(4):
            bridge.kesim_kaydi(self.kayit, request_id=f"cut-{cut}")
        self._post("/api/v2/istasyonlar/kesim/bitir")
        self._post("/api/v2/istasyonlar/bantlama/basla", order_id="WO-1")
        boxes = {}
        for _ in range(2):
            times = []
            for step in range(1, 6):
                event = self._post("/api/v2/bantlama/adim", adim=step)["event"]
                times.append(event["ts"])
            self.assertEqual(times, sorted(set(times)))
            boxes[event["box_id"]] = times
        self._post("/api/v2/istasyonlar/bantlama/bitir")
        self._post("/api/v2/istasyonlar/konveyor/basla", order_id="WO-1")
        for index, line in enumerate(fake_mega.uret(["KIRMIZI", "MAVI"], 700)):
            self.manager.apply_mega_log(line, stamp(40 + index))
        self.kalite.tur()
        self._post("/api/v2/kalite/karar", order_id="WO-1", box_id="WO-1-K002", karar="hurda")
        self._post("/api/v2/istasyonlar/konveyor/bitir")
        before = self.manager.read_state()
        self.assertFalse(before["workOrders"]["activeOrderId"])
        for box_id, item, decision in zip(boxes, ("700", "701"), ("onay", "hurda")):
            with self.subTest(box_id=box_id):
                response = self.client.get(f"/api/v2/izleme/{box_id}")
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual((result["box_id"], result["order_id"]), (box_id, "WO-1"))
                self.assertEqual((result["kesim"]["durum"], result["kesim"]["adet"]), ("bitti", 4))
                self.assertEqual([step["adim"] for step in result["bantlama"]["adimlar"]], [1, 2, 3, 4, 5])
                self.assertEqual([step["ts"] for step in result["bantlama"]["adimlar"]], boxes[box_id])
                self.assertEqual((result["konveyor"]["item_id"], result["konveyor"]["karar"]), (item, decision))
                self.assertEqual(result["konveyor"]["queued_at"], before["stations"]["links"][box_id]["queued_at"])
                self.assertEqual(result["konveyor"]["measure_id"], before["stations"]["links"][box_id]["measure_id"])
        self.assertEqual(self.manager.read_state(), before)

    def test_unknown_and_legacy_boxes(self) -> None:
        response = self.client.get("/api/v2/izleme/UNKNOWN")
        self.assertEqual((response.status_code, response.json()["detail"]), (404, "KUTU_BULUNAMADI"))

        def seed_legacy(state):
            section(state)["orders"]["WO-1"] = {"bantlama": {"kutular": ["WO-1-K001"]}}
            return None, True

        self.manager.edit_stations(seed_legacy)
        response = self.client.get("/api/v2/izleme/WO-1-K001")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["order_id"], "WO-1")
        self.assertEqual(result["bantlama"]["durum"], "teslim")
        self.assertIsNone(result["kesim"])
        self.assertEqual(result["bantlama"]["adimlar"], [])
        self.assertIsNone(result["konveyor"]["item_id"])

    def test_partial_box_returns_only_confirmed_steps_without_a_link(self) -> None:
        def seed_partial(state):
            section(state)["kutular"] = {"WO-1-K001": {
                "order_id": "WO-1", "durum": "bantlaniyor", "adim": 2, "basladi_at": stamp(5),
            }}
            return None, True

        self.manager.edit_stations(seed_partial)
        result = self.client.get("/api/v2/izleme/WO-1-K001").json()
        tape = result["bantlama"]
        self.assertEqual((tape["durum"], tape["tamamlanan_adim"]), ("bantlaniyor", 2))
        self.assertEqual([(step["adim"], step["ts"]) for step in tape["adimlar"]], [(1, stamp(5)), (2, None)])
        self.assertIsNone(result["kesim"])
        self.assertIsNone(result["konveyor"]["item_id"])
        self.assertIsNone(result["konveyor"]["karar"])

    def test_lost_box_and_expired_conveyor_cycle_keep_recorded_decisions(self) -> None:
        def seed_history(state):
            data = section(state)
            data["kutular"] = {
                "WO-1-K001": {"order_id": "WO-1", "durum": "teslim", "adim": 5,
                              "karar": "hurda", "okunan": "yok", "beklenen": "red", "karar_nedeni": "kayip"},
                "WO-1-K002": {"order_id": "WO-1", "durum": "teslim", "adim": 5, "karar": "hurda"},
            }
            data["links"] = {
                "WO-1-K001": {"item_id": "", "measure_id": ""},
                "WO-1-K002": {"item_id": "700", "queued_at": stamp(20), "measure_id": "701", "kopuk": True},
            }
            return None, True

        self.manager.edit_stations(seed_history)
        lost = self.client.get("/api/v2/izleme/WO-1-K001").json()
        self.assertEqual((lost["konveyor"]["karar"], lost["konveyor"]["neden"]), ("hurda", "kayip"))
        self.assertEqual((lost["konveyor"]["okunan"], lost["konveyor"]["beklenen"]), ("yok", "red"))
        self.assertIsNone(lost["konveyor"]["item_id"])
        self.assertIsNone(lost["konveyor"]["measure_id"])
        self.assertTrue(all(step["ts"] is None for step in lost["bantlama"]["adimlar"]))
        expired = self.client.get("/api/v2/izleme/WO-1-K002").json()["konveyor"]
        self.assertEqual((expired["item_id"], expired["measure_id"], expired["queued_at"]), ("700", "701", stamp(20)))
        self.assertTrue(expired["kopuk"])
