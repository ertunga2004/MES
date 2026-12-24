"""Kutu kalite karari OEE renk kirilimina da yazilir (23 Aralik hat testi, madde 7)."""

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mes_web.oee_state import OeeRuntimeStateManager


def _an(dakika: int, saniye: int = 0) -> datetime:
    return datetime(2026, 4, 2, 8, dakika, saniye, tzinfo=timezone.utc)


def _emir(order_id: str, color: str) -> dict:
    return {"order_id": order_id, "stock_code": f"KUTU-{color}", "product_color": color, "qty": 1, "cycle_time_sec": 10}


class RenkKirilimiTests(unittest.TestCase):
    def test_kalite_karari_kutunun_rengine_yazilir(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            manager = OeeRuntimeStateManager(Path(temp_dir) / "oee_runtime_state.json")
            manager.import_work_orders([_emir("WO-K", "red"), _emir("WO-S", "yellow")], now=_an(0))
            manager.apply_control("shift_start", now=_an(1))
            for dakika, order_id, item_id, renk, kalite in ((2, "WO-K", 11, "KIRMIZI", "GOOD"), (4, "WO-S", 12, "SARI", "SCRAP")):
                manager.start_work_order(order_id, operator_code="OP", now=_an(dakika))
                manager.apply_mega_log(
                    f"MEGA|AUTO|QUEUE=ENQ|ITEM_ID={item_id}|MEASURE_ID={item_id}|COLOR={renk}|DECISION_SOURCE=CORE_STABLE|TRAVEL_MS=100|PENDING=1",
                    _an(dakika, 5).isoformat(),
                )
                manager.apply_mega_log(
                    f"MEGA|ROBOT|EVENT=RELEASED|ITEM_ID={item_id}|MEASURE_ID={item_id}|TRIGGER=TIMER", _an(dakika, 15).isoformat()
                )
                manager.accept_active_work_order(now=_an(dakika, 30))
                manager.apply_quality_override(str(item_id), kalite, now=_an(dakika, 40))

            counts = manager.read_state()["counts"]

            self.assertEqual(counts["byColor"]["red"], {"total": 1, "good": 1, "rework": 0, "scrap": 0})
            self.assertEqual(counts["byColor"]["yellow"], {"total": 1, "good": 0, "rework": 0, "scrap": 1})
            self.assertEqual(counts["byColor"]["blue"]["total"], 0)
            self.assertEqual(sum(row["total"] for row in counts["byColor"].values()), counts["total"])


if __name__ == "__main__":
    unittest.main()
