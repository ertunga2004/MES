from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from mes_web.stations import bridge, routes_kutu
from mes_web.stations.izleyici import kutulari_bagla
from mes_web.stations.kayit import Kayit, section
from mes_web.stations.ortam import RayOrtami
from test_fake_cihazlar import fake_mega
from test_stations import _Sink, _kayit, _manager


def stamp(second: int) -> str:
    return f"2026-12-15T09:00:{second:02d}+03:00"


def konveyoru_baslat(manager, oid: str, kutu: int, at: str = stamp(5)) -> None:
    """Kesimi ve bantlamasi bitmis bir emri teslim edilmis kutulariyla konveyorde baslatir."""
    def kur(state):
        data = section(state)
        for istasyon, adet in (("kesim", kutu * 2), ("bantlama", kutu)):
            bridge.station_row(state, oid, istasyon).update(durum="bitti", adet=adet, basladi_at=stamp(0), bitti_at=stamp(4))
        for i in range(1, kutu + 1):
            data.setdefault("kutular", {})[f"{oid}-K{i:03d}"] = {
                "order_id": oid, "durum": "teslim", "teslim_at": stamp(i), "karar": ""}
        return None, True

    manager.edit_stations(kur)
    kayit = Kayit(lambda: manager, _Sink, lambda: at)
    bridge.basla_kaydi(kayit, manager, "konveyor", {"request_id": f"konveyor-{oid}", "order_id": oid})


class KutuLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.manager = _manager(directory.name, qty=3)
        konveyoru_baslat(self.manager, "WO-1", 0)

    def _deliver(self, boxes: dict[str, int]) -> None:
        def set_boxes(state):
            section(state).setdefault("kutular", {}).update({
                key: {"order_id": "WO-1", "durum": "teslim", "teslim_at": stamp(second), "karar": ""}
                for key, second in boxes.items()
            })
            return None, True
        self.manager.edit_stations(set_boxes)

    def _produce(self, first_id: int, start: int, count: int) -> None:
        for index, line in enumerate(fake_mega.uret(["KIRMIZI"] * count, first_id)):
            self.manager.apply_mega_log(line, stamp(start + index))

    def _run_turn(self):
        return self.manager.edit_stations(kutulari_bagla)

    def _links(self):
        return self.manager.read_state()["stations"]["links"]

    def test_fifo_links_three_boxes_and_leaves_early_and_extra_enq_alone(self) -> None:
        self._produce(30, 0, 1)  # konveyor baslamadan once banda giren kutu eslenmez
        self._deliver({"WO-1-K003": 4, "WO-1-K001": 2, "WO-1-K002": 3})
        self._produce(1, 11, 4)
        before = self.manager.read_state()["itemsById"]
        self.assertEqual(self._run_turn(), (3, True))
        links = self._links()
        self.assertEqual([link["item_id"] for link in links.values()], ["1", "2", "3"])
        self.assertEqual([link["queued_at"] for link in links.values()],
                         [before[str(item)]["queued_at"] for item in (1, 2, 3)])
        self.assertEqual(list(links), ["WO-1-K001", "WO-1-K002", "WO-1-K003"])
        self.assertEqual(self._run_turn(), (0, False))
        self.assertEqual(self.manager.read_state()["itemsById"], before)

    def test_same_item_id_after_restart_links_to_new_cycle(self) -> None:
        self._deliver({"WO-1-K001": 1, "WO-1-K002": 2})
        self._produce(1, 6, 2)
        self.assertEqual(self._run_turn(), (2, True))
        old = self._links()
        self._deliver({"WO-1-K003": 13, "WO-1-K004": 14})
        self._produce(1, 15, 2)
        self.assertEqual(self._run_turn(), (2, True))
        state = self.manager.read_state()
        self.assertTrue(any(key.startswith("archived:1:") for key in state["itemsById"]))
        links = self._links()
        self.assertEqual({key: links[key] for key in old}, old)
        self.assertEqual(links["WO-1-K003"]["item_id"], old["WO-1-K001"]["item_id"])
        self.assertNotEqual(links["WO-1-K003"]["queued_at"], old["WO-1-K001"]["queued_at"])

        def remove_archive(state):
            archived = next(key for key in state["itemsById"] if key.startswith("archived:1:"))
            del state["itemsById"][archived]
            return None, True

        self.manager.edit_stations(remove_archive)
        self.assertEqual(self._run_turn(), (0, True))
        self.assertTrue(self._links()["WO-1-K001"]["kopuk"])
        self.assertFalse(self._links()["WO-1-K003"].get("kopuk", False))

    def test_routes_start_and_stop_the_background_turn(self) -> None:
        self._deliver({"WO-1-K001": 1})
        self._produce(1, 6, 1)
        sink = _Sink()
        ortam = RayOrtami(lambda: self.manager, lambda: sink, lambda: stamp(0),
                        Path(self.manager.path.parent), _kayit(self.manager, sink))
        ticked = Event()
        edit = self.manager.edit_stations

        def signal(operation):
            result = edit(operation)
            ticked.set()
            return result

        with patch.object(self.manager, "edit_stations", side_effect=signal):
            routes_kutu.baslat(ortam)
            try:
                self.assertTrue(ticked.wait(5))
            finally:
                routes_kutu.durdur()
        self.assertIsNone(routes_kutu._izleyici)
        self.assertEqual(self._links()["WO-1-K001"]["item_id"], "1")
