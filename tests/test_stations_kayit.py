from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.stations import kayit as kayit_modulu
from mes_web.stations.kayit import Kayit

ROOT = Path(__file__).resolve().parents[1]


class _Sink:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def record_kiosk_event(self, event_type, payload, received_at) -> None:
        self.events.append((event_type, payload))

    def record_work_order_state(self, state, received_at) -> None:
        return


def _manager(d: str) -> OeeRuntimeStateManager:
    manager = OeeRuntimeStateManager(Path(d) / "s.json")
    manager.write_state(default_runtime_state())
    return manager


class KayitKapisiTests(unittest.TestCase):
    def test_each_kaydet_writes_one_row_to_real_workbook(self) -> None:
        try:
            from openpyxl import load_workbook
        except ModuleNotFoundError:
            self.skipTest("openpyxl yok")
        from mes_web.config import AppConfig
        from mes_web.excel_runtime import ExcelRuntimeSink

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            workbook_path = Path(d) / "mes.xlsx"
            env = {"MES_WEB_EXCEL_WORKBOOK_PATH": str(workbook_path), "MES_WEB_EXCEL_ENABLED": "true",
                   "MES_WEB_EXCEL_TEMPLATE_PATH": str(ROOT / "MES_Konveyor_Veritabani_Sablonu.xlsx")}
            with patch.dict(os.environ, env, clear=False):  # yol ortamdan her cagrida okunur
                sink = ExcelRuntimeSink(AppConfig.from_env())
                sink.start()
                manager = _manager(d)
                kayit = Kayit(lambda: manager, lambda: sink, lambda: "2026-12-11T08:01:00.000+03:00")
                kayit.kaydet({"kod": "giyotin_buton", "istasyon": "kesim", "request_id": "r1", "n": 1, "boot": "B7"})
                kayit.kaydet({"kod": "giyotin_buton", "istasyon": "kesim", "request_id": "r1", "n": 1, "boot": "B7"})
                kayit.kaydet({"kod": "bantlama_kutu_basladi", "istasyon": "bantlama", "request_id": "r2",
                              "order_id": "WO-1", "box_id": "WO-1-K001"})
                sink.stop()
            sheet = load_workbook(workbook_path)["1_Olay_Logu"]
            headers = [c.value for c in sheet[1]]
            rows = [dict(zip(headers, [c.value for c in r])) for r in sheet.iter_rows(min_row=2) if r[0].value is not None]
            yeni = [r for r in rows if (r["event_type_id"] or 0) >= 40]
            self.assertEqual([(r["event_type_code"], r["event_type_id"], r["station_id"]) for r in yeni],
                             [("giyotin_buton", 42, "kesim"), ("bantlama_kutu_basladi", 50, "bantlama")])
            self.assertIn("n=1", yeni[0]["notes"])
            self.assertIn("boot=B7", yeni[0]["notes"])
            self.assertIn("box_id=WO-1-K001", yeni[1]["notes"])
            self.assertEqual([e["seq"] for e in manager.read_state()["stations"]["events"]], [1, 2])

    def test_unknown_code_and_failed_apply_write_nothing(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            sink = _Sink()
            kayit = Kayit(lambda: manager, lambda: sink, lambda: "t")
            with self.assertRaisesRegex(ValueError, "OLAY_KODU_YOK"):
                kayit.kaydet({"kod": "kesim_kaydedildi", "request_id": "x"})

            def bozuk(state, olay):
                state["stations"]["kirli"] = True
                raise ValueError("DENEME_HATASI")

            with self.assertRaisesRegex(ValueError, "DENEME_HATASI"):
                kayit.kaydet({"kod": "istasyon_basladi", "request_id": "y"}, bozuk)
            self.assertEqual(manager.read_state()["stations"], {})
            self.assertEqual(sink.events, [])

    def test_event_list_keeps_last_200(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            manager = _manager(d)
            kayit = Kayit(lambda: manager, lambda: _Sink(), lambda: "t")
            for i in range(kayit_modulu.MAX_EVENTS + 5):
                kayit.kaydet({"kod": "giyotin_buton", "request_id": f"r{i}"})
            events = manager.read_state()["stations"]["events"]
            self.assertEqual((len(events), events[0]["seq"], events[-1]["seq"]), (200, 6, 205))

    def test_only_kayit_module_writes_excel(self) -> None:
        # Kural: Excel'e yalniz stations/kayit.py yazar. Tek izinli istisna: erpnext/kapi.py kisa kapamadan
        # sonra is emri durumunu record_work_order_state ile gonderir (AGENTS.md). Kapsam: ogrenci alanlari.
        sink_cagrisi = re.compile(r"\brecord_(kiosk_event|work_order_state|quality_override|system_oee_log|local_counts_reset|[a-z_]+)\s*\(")
        dogrudan = re.compile(r"\bWorkbook\s*\(|\.save\s*\(|load_workbook\s*\((?![^)]*read_only\s*=\s*True)")
        istisna = {ROOT / "mes_web" / "stations" / "kayit.py": None,
                   ROOT / "mes_web" / "erpnext" / "kapi.py": {"record_work_order_state"}}
        for kok in (ROOT / "mes_web" / "stations", ROOT / "mes_web" / "erpnext", ROOT / "tools"):
            for path in sorted(kok.rglob("*.py")):
                metin = path.read_text(encoding="utf-8")
                with self.subTest(dosya=str(path.relative_to(ROOT))):
                    self.assertIsNone(dogrudan.search(metin), "openpyxl ile dogrudan Excel yazimi")
                    if path in istisna and istisna[path] is None:
                        continue
                    izinli = istisna.get(path, set())
                    bulunan = {m.group(0).split("(")[0].strip() for m in sink_cagrisi.finditer(metin)}
                    self.assertEqual(bulunan - izinli, set())

if __name__ == "__main__":
    unittest.main()
