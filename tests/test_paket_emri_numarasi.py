from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import unittest

from tools import paket_emri_yukle


class PaketEmriNumarasiTests(unittest.TestCase):
    def test_her_yukleme_yeni_emir_numarasi_verir(self) -> None:
        orders = paket_emri_yukle.paket_emirleri(paket_emri_yukle.SOURCE)
        ilk = paket_emri_yukle.yeni_numarali(orders, "250900")
        sonraki = paket_emri_yukle.yeni_numarali(orders, "251000")

        self.assertEqual(ilk[0]["order_id"], "WO-PKT-RED-001-250900")
        self.assertEqual(ilk[0]["ferp_labels"]["lblMMFB0_NUMBER"], ilk[0]["order_id"])
        self.assertFalse({row["order_id"] for row in ilk} & {row["order_id"] for row in sonraki})
        self.assertNotIn("order_id", orders[0])


if __name__ == "__main__":
    unittest.main()
