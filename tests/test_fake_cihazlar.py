from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.parsers import parse_mega_event_from_log

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _yukle(ad: str):
    spec = importlib.util.spec_from_file_location(ad, TOOLS / f"{ad}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


fake_mega = _yukle("fake_mega")
fake_giyotin = _yukle("fake_giyotin")


class FakeMegaTests(unittest.TestCase):
    def test_lines_come_from_golden_fixture_template(self) -> None:
        satirlar = fake_mega.uret(["KIRMIZI", "MAVI"], 1000)
        self.assertEqual(len(satirlar), 6)
        self.assertIn("QUEUE=ENQ|ITEM_ID=1000|MEASURE_ID=1000|COLOR=KIRMIZI", satirlar[0])
        self.assertIn("EVENT=RELEASED|ITEM_ID=1000", satirlar[1])
        self.assertIn("EVENT=PICKPLACE_DONE|ITEM_ID=1001|MEASURE_ID=1001|COLOR=MAVI", satirlar[5])
        self.assertTrue(all(s.startswith("MEGA|") and "BRIDGE_" not in s and "SRC_MS" not in s for s in satirlar))
        self.assertTrue(all(parse_mega_event_from_log(s) for s in satirlar))
        with self.assertRaisesRegex(ValueError, "bilinmeyen renk"):
            fake_mega.uret(["MOR"], 1)

    def test_lines_drive_conveyor_work_order(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = OeeRuntimeStateManager(Path(d) / "s.json")
            manager.write_state(default_runtime_state())
            manager.import_work_orders([{"orderId": "WO-RED", "productCode": "BOX-RED", "stockCode": "BOX-RED",
                                         "stockName": "Kirmizi Kutu", "productColor": "red", "quantity": 3}],
                                       validate_ferp_labels=False)
            manager.start_work_order("WO-RED", operator_code="OP-1")
            for i, satir in enumerate(fake_mega.uret(["KIRMIZI", "KIRMIZI", "MAVI"], 500)):
                manager.apply_mega_log(satir, f"2026-12-11T09:00:{i:02d}+03:00")
            state = manager.read_state()
            self.assertEqual(state["workOrders"]["ordersById"]["WO-RED"]["completedQty"], 2)
            self.assertEqual(sorted(state["itemsById"]), ["500", "501", "502"])

    def test_only_local_broker_and_dry_run(self) -> None:
        with self.assertRaises(SystemExit):
            fake_mega.main(["--renkler", "SARI", "--host", "broker.emqx.io"])
        cikti = io.StringIO()
        with contextlib.redirect_stdout(cikti):
            self.assertEqual(fake_mega.main(["--renkler", "SARI", "--kuru", "--kok", "sim/mega/konveyor"]), 0)
        self.assertEqual(len(cikti.getvalue().splitlines()), 3)
        self.assertTrue(cikti.getvalue().startswith("sim/mega/konveyor/logs MEGA|AUTO|QUEUE=ENQ"))


class FakeGiyotinTests(unittest.TestCase):
    def setUp(self) -> None:
        self.yayinlar: list[tuple[str, str, bool]] = []
        self.zaman = [100.0]
        self.cihaz = fake_giyotin.SahteGiyotin("sim/giyotin/", lambda k, y, r: self.yayinlar.append((k, y, r)),
                                               bekci_sn=5.0, saat=lambda: self.zaman[0])

    def _olaylar(self) -> list[str]:
        return [y for k, y, _ in self.yayinlar if k == "sim/giyotin/evt"]

    def test_no_cut_without_permission(self) -> None:
        self.assertFalse(self.cihaz.kes())
        self.assertEqual(self.yayinlar, [])

    def test_permission_cut_sequence_and_close(self) -> None:
        self.cihaz.komut("IZIN|1|wo=WO-1")
        self.assertTrue(self.cihaz.kes())
        self.assertTrue(self.cihaz.kes())
        self.assertEqual(self._olaylar(), ["BTN|1", "DOWN|1", "UP|1", "BTN|2", "DOWN|2", "UP|2"])
        self.assertIn(("sim/giyotin/status", f"STATE|izin=1|busy=0|n=2|boot={self.cihaz.boot}", True), self.yayinlar)
        self.cihaz.komut("IZIN|0")
        self.assertFalse(self.cihaz.kes())
        self.assertEqual(len(self._olaylar()), 6)

    def test_watchdog_closes_stale_permission(self) -> None:
        self.cihaz.komut("IZIN|1")
        self.zaman[0] += 4.0
        self.assertTrue(self.cihaz.kes())
        self.zaman[0] += 2.0  # son IZIN|1'den 6 sn sonra
        self.assertFalse(self.cihaz.kes())
        self.assertFalse(self.cihaz.izin)
        self.cihaz.komut("IZIN|1")  # tazeleme yeniden acar
        self.assertTrue(self.cihaz.kes())

    def test_ignores_unknown_commands_and_rejects_remote_broker(self) -> None:
        self.cihaz.komut("CUT|5")
        self.cihaz.komut("IZIN|")
        self.assertFalse(self.cihaz.izin)
        with self.assertRaises(SystemExit):
            fake_giyotin.main(["--host", "broker.emqx.io"])


if __name__ == "__main__":
    unittest.main()
