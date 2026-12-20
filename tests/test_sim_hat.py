import ortam_izolasyonu  # noqa: F401

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mes_web.parsers import parse_mega_event_from_log
from tools import sim_hat, sim_oynat


ORNEK = Path(__file__).resolve().parents[1] / "simulation" / "anylogic" / "ornek" / "kareler.json"


class SimHatTests(unittest.TestCase):
    def setUp(self):
        self.yayin = Mock()
        self.simdi = 1
        self.hat = sim_hat.Hat(self.yayin, saat=lambda: self.simdi)

    def izin(self, yuk, *, retain=False, konu=sim_hat.GIYOTIN_CMD):
        self.hat.komut(None, None, SimpleNamespace(topic=konu, retain=retain, payload=yuk.encode()))

    def giyotin_olaylari(self):
        return [
            yuk for (konu, yuk), _ in self.yayin.call_args_list
            if konu == f"{sim_oynat.SIM_GIYOTIN}/evt"
        ]

    def test_kareler_tekrarsiz_ve_mega_sozlesmesiyle_uyumlu(self):
        self.izin("IZIN|1|wo=B46-ORNEK")
        for kare in json.loads(ORNEK.read_text()):
            self.hat.kare(kare)
            self.hat.kare(kare)
        olaylar = [
            parse_mega_event_from_log(yuk)
            for (konu, yuk), _ in self.yayin.call_args_list if konu == sim_oynat.SIM_LOGS
        ]
        self.assertEqual([olay["event_type"] for olay in olaylar], ["queue_enq", "pick_released", "pickplace_done"])
        self.assertEqual(len({olay["item_id"] for olay in olaylar}), 1)
        self.assertTrue(olaylar[0]["item_id"].isdigit())
        self.assertEqual([olaylar[0]["color"], olaylar[-1]["color"]], ["red", "red"])
        self.assertEqual(self.giyotin_olaylari(), ["BTN|1", "DOWN|1", "UP|1"])

    def test_kapali_bayat_retained_ve_gercek_izin_kesim_baslatmaz(self):
        self.izin("IZIN|1|wo=WO-1", retain=True)
        self.izin("IZIN|1|wo=WO-1", konu="sau/iot/giyotin/cmd")
        self.hat.olay("KESIM_BASLADI;A;;")
        self.izin("IZIN|1")
        self.hat.olay("KESIM_BASLADI;EMIRSIZ;;")
        self.izin("IZIN|1|wo=WO-1")
        self.simdi += sim_hat.IZIN_SURESI
        self.hat.olay("KESIM_BASLADI;B;;")
        self.hat.olay("KESIM_BITTI;B;;")
        self.assertEqual(self.giyotin_olaylari(), [])

    def test_izin_kapaninca_mevcut_cevrim_biter_yeni_cevrim_baslamaz(self):
        self.izin("IZIN|1|wo=WO-1")
        self.hat.olay("KESIM_BASLADI;A;;")
        self.izin("IZIN|0")
        self.hat.olay("KESIM_BITTI;A;;")
        self.hat.olay("KESIM_BASLADI;B;;")
        self.assertEqual(self.giyotin_olaylari(), ["BTN|1", "DOWN|1", "UP|1"])

    def test_eksik_olay_sirasinda_kare_gonderilmez(self):
        kare = json.loads(ORNEK.read_text())[2]
        kare["events"][-1]["seq"] += 1
        with self.assertRaisesRegex(ValueError, "Beklenen olay 2"):
            self.hat.kare(kare)
        self.yayin.assert_not_called()

    def test_kuru_mod_mqtt_oturumu_baslatmaz(self):
        with patch.object(sim_hat, "canli") as canli, patch("builtins.print"):
            self.assertEqual(sim_hat.main([str(ORNEK), "--kuru"]), 0)
        canli.assert_not_called()
        with self.assertRaises(ValueError):
            sim_oynat.yayinla(Mock(), sim_hat.GIYOTIN_CMD, "IZIN|1")
