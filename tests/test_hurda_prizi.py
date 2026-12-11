from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import tempfile
import unittest
from pathlib import Path

from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state


def _manager(d: str, **renkler: int) -> OeeRuntimeStateManager:
    manager = OeeRuntimeStateManager(Path(d) / "s.json")
    state = default_runtime_state()
    state["station1"]["componentBuffer"]["byColor"].update(renkler)
    manager.write_state(state)
    return manager


def _tampon(manager: OeeRuntimeStateManager) -> dict[str, int]:
    return manager.read_state()["station1"]["componentBuffer"]["byColor"]


class HurdaPriziTests(unittest.TestCase):
    """P-hurda: hurdaya ayrilan kutu paketleme tamponundan duser (Atolye prizi, B2.8 cagirir)."""

    def test_hurda_yalniz_kendi_rengini_dusurur(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, red=2, blue=1)
            sonuc = manager.hurda_tampondan_dus("red", anahtar="KUTU-1")
            self.assertEqual(sonuc, {"renk": "red", "onceki": 2, "sonraki": 1, "dusen": 1, "yinelenen": False})
            tampon = _tampon(manager)
            self.assertEqual((tampon["red"], tampon["blue"]), (1, 1))

    def test_renk_adi_normallesir(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, yellow=1)
            self.assertEqual(manager.hurda_tampondan_dus("SARI", anahtar="KUTU-1")["renk"], "yellow")
            self.assertEqual(_tampon(manager)["yellow"], 0)

    def test_sifirin_altina_inmez_ve_bos_tamponda_yazmaz(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, red=1)
            self.assertEqual(manager.hurda_tampondan_dus("red", anahtar="KUTU-1", adet=3)["dusen"], 1)
            self.assertEqual(manager.hurda_tampondan_dus("red", anahtar="KUTU-2")["dusen"], 0)
            self.assertEqual(_tampon(manager)["red"], 0)

    def test_gecersiz_adet_reddedilir(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, red=1)
            for adet in (0, -1, True, 1.5):
                with self.assertRaises(ValueError):
                    manager.hurda_tampondan_dus("red", anahtar="KUTU-1", adet=adet)
            for anahtar in ("", "  ", None):
                with self.assertRaises(ValueError):
                    manager.hurda_tampondan_dus("red", anahtar=anahtar)
            self.assertEqual(_tampon(manager)["red"], 1)

    def test_ayni_kutu_ikinci_kez_dusmez(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d, red=3)
            self.assertFalse(manager.hurda_tampondan_dus("red", anahtar="KUTU-7")["yinelenen"])
            tekrar = manager.hurda_tampondan_dus("red", anahtar="KUTU-7")
            self.assertEqual((tekrar["dusen"], tekrar["yinelenen"]), (0, True))
            self.assertEqual(_tampon(manager)["red"], 2)
            self.assertEqual(manager.read_state()["stations"]["hurda_tampon"], ["KUTU-7"])


if __name__ == "__main__":
    unittest.main()
