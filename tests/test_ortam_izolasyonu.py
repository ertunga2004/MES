from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import ast
import unittest
from pathlib import Path

from mes_web.config import AppConfig

TESTS_DIR = Path(__file__).resolve().parent


def _ilk_satir(agac: ast.Module, kosul) -> int | None:
    for dugum in ast.walk(agac):
        if isinstance(dugum, (ast.Import, ast.ImportFrom)) and kosul(dugum):
            return dugum.lineno
    return None


def _mes_web_mi(dugum: ast.AST) -> bool:
    if isinstance(dugum, ast.ImportFrom):
        return (dugum.module or "").split(".")[0] == "mes_web"
    return any(ad.name.split(".")[0] == "mes_web" for ad in dugum.names)


def _izolasyon_mu(dugum: ast.AST) -> bool:
    return isinstance(dugum, ast.Import) and any(ad.name == "ortam_izolasyonu" for ad in dugum.names)


class OrtamIzolasyonuTests(unittest.TestCase):
    """T0 (BILINEN-SORUNLAR S1): testler gercek logs/ klasorune yazmaz."""

    def test_yazilabilir_yollar_gecici_kokte(self) -> None:
        config = AppConfig.from_env()
        kok = ortam_izolasyonu.GECICI_KOK.resolve()
        gercek_logs = config.logs_dir.resolve()
        for yol in (
            config.oee_runtime_state_path,
            config.ferp_export_pending_dir,
            config.ferp_export_examples_dir,
            config.excel_workbook_path,
        ):
            with self.subTest(yol=str(yol)):
                cozulmus = Path(yol).resolve()
                self.assertTrue(cozulmus.is_relative_to(kok), f"{cozulmus} gecici kokte degil")
                self.assertFalse(cozulmus.is_relative_to(gercek_logs), f"{cozulmus} gercek logs/ altinda")

    def test_ag_yerel_kapali_porta_yonlu(self) -> None:
        config = AppConfig.from_env()
        self.assertEqual((config.mqtt_host, str(config.mqtt_port)), ("127.0.0.1", ortam_izolasyonu.KAPALI_PORT))
        self.assertEqual(config.erpnext_url, f"http://127.0.0.1:{ortam_izolasyonu.KAPALI_PORT}")
        try:
            import mes_web.app as app_module
        except ModuleNotFoundError:  # pragma: no cover - fastapi yoksa
            return
        self.assertEqual(app_module.config.mqtt_host, "127.0.0.1")

    def test_app_tekilleri_gecici_kokte(self) -> None:
        try:
            import mes_web.app as app_module
        except ModuleNotFoundError:  # pragma: no cover - fastapi yoksa
            self.skipTest("fastapi kurulu degil")
        kok = ortam_izolasyonu.GECICI_KOK.resolve()
        self.assertTrue(Path(app_module.config.oee_runtime_state_path).resolve().is_relative_to(kok))

    def test_her_mes_web_testi_once_izolasyonu_ice_aktarir(self) -> None:
        for dosya in sorted(TESTS_DIR.glob("test_*.py")):
            agac = ast.parse(dosya.read_text(encoding="utf-8"))
            ilk_mes_web = _ilk_satir(agac, _mes_web_mi)
            if ilk_mes_web is None:
                continue
            with self.subTest(dosya=dosya.name):
                izolasyon = _ilk_satir(agac, _izolasyon_mu)
                self.assertIsNotNone(izolasyon, f"{dosya.name}: 'import ortam_izolasyonu' yok")
                self.assertLess(izolasyon, ilk_mes_web, f"{dosya.name}: izolasyon mes_web'den sonra")


if __name__ == "__main__":
    unittest.main()
