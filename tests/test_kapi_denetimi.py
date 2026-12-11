"""Kilitli denetim (F1.2, F1.7): kapilarin atlanmadigini statik olarak denetler.

Bu dosya kilitlidir (AGENTS.md). Ogrenci degistirmez; kirmiziysa kodu duzeltir.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARANAN = (ROOT / "mes_web", ROOT / "tools")
KAPI = ROOT / "mes_web" / "erpnext" / "kapi.py"

REPORT_CAGRISI = re.compile(r"hooks\s*\.\s*report\s*\(|from\s+[.\w]*hooks\s+import[^\n]*\breport\b|getattr\(\s*hooks")


def _python_dosyalari():
    for kok in TARANAN:
        yield from sorted(kok.rglob("*.py"))


class KapiDenetimiTests(unittest.TestCase):
    def test_only_kapi_calls_hooks_report(self) -> None:
        # SIM kapisi kapi.rapor_ver'de; hooks.report'u baska yerden cagirmak kapiyi atlar.
        for path in _python_dosyalari():
            if path == KAPI:
                continue
            with self.subTest(dosya=str(path.relative_to(ROOT))):
                self.assertIsNone(REPORT_CAGRISI.search(path.read_text(encoding="utf-8")))

    def test_kapi_still_gates_sim(self) -> None:
        metin = KAPI.read_text(encoding="utf-8")
        self.assertIn('== "sim"', metin)
        self.assertIn("hooks.report(", metin)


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
