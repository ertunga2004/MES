"""Paketleme kalite karari OEE renk kirilimina da yazilir (23 Aralik hat testi, madde 7)."""

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mes_web.oee_state import OeeRuntimeStateManager


def _an(dakika: int, saniye: int = 0) -> datetime:
    return datetime(2026, 4, 2, 8, dakika, saniye, tzinfo=timezone.utc)


def _paket(order_id: str, color: str) -> dict:
    return {
        "workOrderId": order_id,
        "productId": order_id,
        "productName": order_id,
        "productColor": color,
        "targetQty": 1,
        "materials": [
            {"itemCode": "KUTU", "itemName": "Kutu", "itemType": "box", "color": color, "qtyPerUnit": 1},
            {"itemCode": "KAGIT", "itemName": "Kagit Paket", "itemType": "package", "qtyPerUnit": 1},
        ],
        "operations": [{"opNo": 10, "stationId": "station2", "operationName": "Paketle", "standardTimeSec": 10}],
    }


class RenkKirilimiTests(unittest.TestCase):
    def test_paket_kalite_karari_emrin_rengine_yazilir(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            manager = OeeRuntimeStateManager(Path(temp_dir) / "oee_runtime_state.json")
            manager.import_work_orders([_paket("PKT-K", "red"), _paket("PKT-S", "yellow")], now=_an(0))
            manager.apply_control("shift_start", now=_an(1))
            for dakika, order_id, kalite in ((2, "PKT-K", "GOOD"), (4, "PKT-S", "SCRAP")):
                manager.start_work_order(order_id, operator_code="OP", now=_an(dakika))
                manager.start_package_cycle(now=_an(dakika, 5))
                manager.finish_package_cycle(now=_an(dakika, 15))
                manager.finalize_package_cycle_quality(kalite, now=_an(dakika, 20))
                manager.accept_active_work_order(now=_an(dakika, 30))

            counts = manager.read_state()["counts"]

            self.assertEqual(counts["byColor"]["red"], {"total": 1, "good": 1, "rework": 0, "scrap": 0})
            self.assertEqual(counts["byColor"]["yellow"], {"total": 1, "good": 0, "rework": 0, "scrap": 1})
            self.assertEqual(counts["byColor"]["blue"]["total"], 0)
            self.assertEqual(sum(row["total"] for row in counts["byColor"].values()), counts["total"])

    def test_karisik_renkli_paket_yalniz_genel_toplama_girer(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            manager = OeeRuntimeStateManager(Path(temp_dir) / "oee_runtime_state.json")
            karisik = _paket("PKT-UNCOLORED", "red")
            del karisik["productColor"]
            karisik["materials"].append(
                {"itemCode": "KUTU-M", "itemName": "Kutu", "itemType": "box", "color": "blue", "qtyPerUnit": 1})
            manager.import_work_orders([karisik], now=_an(0))
            manager.apply_control("shift_start", now=_an(1))
            manager.start_work_order("PKT-UNCOLORED", operator_code="OP", now=_an(2))
            manager.start_package_cycle(now=_an(2, 5))
            manager.finish_package_cycle(now=_an(2, 15))
            manager.finalize_package_cycle_quality("GOOD", now=_an(2, 20))

            counts = manager.read_state()["counts"]

            self.assertEqual(counts["total"], 1)
            self.assertEqual(sum(row["total"] for row in counts["byColor"].values()), 0)


if __name__ == "__main__":
    unittest.main()
