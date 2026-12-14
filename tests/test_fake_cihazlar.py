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

    def test_emqx_only_with_sim_root(self) -> None:
        cikti = io.StringIO()
        with contextlib.redirect_stdout(cikti):
            self.assertEqual(fake_mega.main(
                ["--renkler", "SARI", "--kuru", "--host", "broker.emqx.io", "--kok", "sau/iot/sim/mega/konveyor"]), 0)
        for kok in ("sau/iot/mega/konveyor", "sau/iot/giyotin", "sim/mega/konveyor", "sau/iot/simx/mega"):
            with self.assertRaises(SystemExit):
                fake_mega.hedef_denetle("broker.emqx.io", kok)
            with self.assertRaises(SystemExit):
                fake_giyotin.hedef_denetle("broker.emqx.io", kok)
        with self.assertRaises(SystemExit):
            fake_mega.hedef_denetle("test.mosquitto.org", "sau/iot/sim/mega/konveyor")
        self.assertEqual(fake_giyotin.hedef_denetle("broker.emqx.io", "sau/iot/sim/giyotin"), "broker.emqx.io")
        self.assertEqual(fake_giyotin.hedef_denetle("127.0.0.1", "sau/iot/giyotin"), "127.0.0.1")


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
        self.assertIn(("sim/giyotin/status", f"STATE|izin=1|busy=0|n=2|boot={self.cihaz.boot}|ust=150|alt=0|hiz=250", True),
                      self.yayinlar)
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


class FakeGiyotinAyarTests(unittest.TestCase):
    """B1.8 eki: ayar komutlari (giyotin-erpnext-tasarim.md 2.2)."""

    def setUp(self) -> None:
        self.yayinlar: list[tuple[str, str, bool]] = []
        self.cihaz = fake_giyotin.SahteGiyotin("sau/iot/giyotin", lambda k, y, r: self.yayinlar.append((k, y, r)),
                                               bekci_sn=0)

    def _log(self) -> list[str]:
        return [y for k, y, _ in self.yayinlar if k == "sau/iot/giyotin/log"]

    def test_space_separator_and_aliases(self) -> None:
        self.cihaz.komut("izin 1")
        self.assertTrue(self.cihaz.izin)
        self.cihaz.komut("DISARM")
        self.assertFalse(self.cihaz.izin)
        self.cihaz.komut("ARM")
        self.assertTrue(self.cihaz.kes())

    def test_settings_saved_and_reported(self) -> None:
        for k in ("UST 140", "ALT|5", "HIZ 200", "KAYDET", "AYAR?"):
            self.cihaz.komut(k)
        self.assertEqual(self._log(), ["OK|UST=140", "OK|ALT=5", "OK|HIZ=200", "OK|KAYDET",
                                       "AYAR|ust=140|alt=5|hiz=200|kayitli=1|kaynak=eeprom"])
        self.cihaz.komut("VARSAYILAN")
        self.cihaz.komut("AYAR?")
        self.assertEqual(self._log()[-1], "AYAR|ust=150|alt=0|hiz=250|kayitli=1|kaynak=ram")

    def test_settings_rejected_while_permitted_or_out_of_range(self) -> None:
        self.cihaz.komut("UST 181")
        self.cihaz.komut("HIZ 59")
        self.cihaz.komut("ALT 145")  # |150-145| < 10
        self.cihaz.komut("IZIN 1")
        self.cihaz.komut("UST 120")
        self.cihaz.komut("KAYDET")
        self.cihaz.komut("CUT 5")
        self.assertEqual(self._log(), ["ERR|ARALIK", "ERR|ARALIK", "ERR|ARALIK", "ERR|IZIN_ACIK", "ERR|IZIN_ACIK", "ERR|KOMUT"])
        self.assertEqual(self.cihaz.ayar, fake_giyotin.VARSAYILAN_AYAR)

    def test_setting_never_moves_or_counts(self) -> None:
        self.cihaz.komut("UST 120")
        self.assertEqual(self.cihaz.n, 0)
        self.assertFalse([y for k, y, _ in self.yayinlar if k.endswith("/evt")])


if __name__ == "__main__":
    unittest.main()
