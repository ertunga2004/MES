"""Kilitli denetim (F1.2, F1.7): kapilarin atlanmadigini statik olarak denetler.

Bu dosya kilitlidir (AGENTS.md). Ogrenci degistirmez; kirmiziysa kodu duzeltir.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARANAN = (ROOT / "mes_web", ROOT / "tools")
YAZICI = ROOT / "mes_web" / "erpnext"
SMOKE = ROOT / "tools" / "erpnext_smoke.py"  # yalniz kendi MES-TEST emrine yazar


def _python_dosyalari():
    for kok in TARANAN:
        yield from sorted(kok.rglob("*.py"))


class KapiDenetimiTests(unittest.TestCase):
    def test_only_erpnext_package_writes_to_erpnext(self) -> None:
        # SIM kapisi hooks.poll'da; yaziciyi baska yerden kullanmak kapiyi atlar.
        for path in _python_dosyalari():
            if YAZICI in path.parents or path == SMOKE:
                continue
            with self.subTest(dosya=str(path.relative_to(ROOT))):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"ErpNextWriter|erpnext[ .]+(import )?.*\breporter\b")

    def test_poll_and_runtime_still_gate_sim(self) -> None:
        self.assertIn('config.kip == "sim"', (YAZICI / "hooks.py").read_text(encoding="utf-8"))
        self.assertIn('self.config.kip != "sim"', (ROOT / "mes_web" / "runtime.py").read_text(encoding="utf-8"))


class KilitListesiTests(unittest.TestCase):
    def _arac(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("kilit_denetimi", ROOT / "tools" / "kilit_denetimi.py")
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        return modul

    def test_tool_list_matches_agents_md(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for desen in self._arac().KILITLI:
            with self.subTest(desen=desen):
                self.assertIn(f"`{desen}`", agents)

    def test_tool_flags_locked_paths(self) -> None:
        arac = self._arac()
        for yol in ("mes_web/stations/kayit.py", "tests/ortam_izolasyonu.py", "CPP/mega.cpp", "tests/test_contract_topics.py",
                    "tests/fixtures/mega_golden.jsonl", "mes_web\\erpnext\\kapi.py"):
            self.assertTrue(arac.kilitli_mi(yol), yol)
        for yol in ("mes_web/stations/table.py", "mes_web/stations/bridge.py", "mes_web/erpnext/hooks.py", "tests/test_stations.py"):
            self.assertFalse(arac.kilitli_mi(yol), yol)


if __name__ == "__main__":
    unittest.main()
