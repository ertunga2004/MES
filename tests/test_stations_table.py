"""Kilitli tablo denetimi (F1.3). `mes_web/stations/table.py` ogrenciye ACIKTIR (5. istasyon = bir satir),
ama bu degismezler bozulamaz. Bu dosya kilitlidir (AGENTS.md)."""
from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import re
import unittest

from mes_web.stations.table import OLAYLAR, STATIONS, validate_table

# Verilen numara geri alinmaz, yeniden kullanilmaz (ray-revizyon olay tablosu).
DONMUS_OLAYLAR = {
    40: "giyotin_kalkti", 41: "bantlama_kutu_bitti", 42: "giyotin_buton", 43: "giyotin_indi",
    44: "giyotin_izin_acildi", 45: "giyotin_izin_kapandi", 46: "istasyon_basladi", 47: "operasyon_tamamlandi",
    48: "konveyor_onay", 49: "konveyor_hurda", 50: "bantlama_kutu_basladi", 51: "bantlama_adim",
}


class StationTableInvariantTests(unittest.TestCase):
    def test_validate_table_is_clean(self) -> None:
        self.assertEqual(validate_table(), [])

    def test_station_rows(self) -> None:
        ids = [s.id for s in STATIONS]
        self.assertEqual(len(ids), len(set(ids)), "istasyon id benzersiz olmali")
        self.assertEqual(len({s.order for s in STATIONS}), len(STATIONS), "sira (order) benzersiz olmali")
        for s in STATIONS:
            with self.subTest(istasyon=s.id):
                self.assertRegex(s.id, r"^[a-z][a-z0-9_]*$")
                self.assertNotIn(s.id, {"station1", "station2"})
                self.assertIn(s.kind, {"manual", "builtin"})
                for alan in ("name", "erpnext_operation", "erpnext_workstation", "unit"):
                    self.assertTrue(str(getattr(s, alan)).strip(), f"{alan} bos")
                self.assertGreaterEqual(s.per_box, 1)
                self.assertGreater(s.order, 0)
        self.assertEqual({s.legacy_id for s in STATIONS if s.kind == "builtin"}, {"station1", "station2"})
        self.assertEqual([s.id for s in STATIONS if s.kind == "manual"][:2], ["kesim", "bantlama"])

    def test_event_numbers_are_frozen_unique_and_above_main(self) -> None:
        numaralar = [o.no for o in OLAYLAR]
        kodlar = [o.kod for o in OLAYLAR]
        self.assertEqual(len(numaralar), len(set(numaralar)))
        self.assertEqual(len(kodlar), len(set(kodlar)))
        tablo = {o.no: o.kod for o in OLAYLAR}
        for no, kod in DONMUS_OLAYLAR.items():
            self.assertEqual(tablo.get(no), kod, f"olay {no} degisti veya silindi")
        for o in OLAYLAR:
            with self.subTest(olay=o.kod):
                self.assertGreaterEqual(o.no, 40)
                self.assertTrue(re.fullmatch(r"[a-z][a-z0-9_]*", o.kod))
                self.assertTrue(o.kaynak.strip())

    def test_excel_main_numbers_untouched(self) -> None:
        from mes_web.excel_runtime import EVENT_TYPE_IDS

        tablo = {o.kod for o in OLAYLAR}
        main = {kod: no for kod, no in EVENT_TYPE_IDS.items() if kod not in tablo}
        self.assertTrue(all(no < 40 for no in main.values()), "main olay numarasi 40 ve ustune cikmaz")
        self.assertEqual(main["station2_quality_scrap"], 34)
        for o in OLAYLAR:
            self.assertEqual(EVENT_TYPE_IDS[o.kod], o.no)


if __name__ == "__main__":
    unittest.main()
