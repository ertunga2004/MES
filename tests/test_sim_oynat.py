from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from openpyxl import Workbook

from tools import sim_oynat


class SimOynatTests(unittest.TestCase):
    def setUp(self):
        gecici = self.enterContext(TemporaryDirectory())
        self.dosya = Path(gecici) / "gun-kopyasi.xlsx"

    def excel_yaz(self, *satirlar):
        kitap = Workbook()
        sayfa = kitap.active
        sayfa.title = "99_Raw_Logs"
        sayfa.append(("source_code", "raw_payload", "logged_at", "source_topic"))
        for satir in satirlar:
            sayfa.append(satir)
        kitap.save(self.dosya)
        kitap.close()

    def test_yalniz_mega_satirlari_icerigi_aynen_okunur(self):
        zaman = "2026-10-21T14:10:03.697+03:00"
        konu = "sau/iot/mega/konveyor/logs"
        self.excel_yaz(
            ("mega", " MEGA|ornek ", zaman, konu),
            ("tablet", "tablet olayi", "gecersiz zaman", "local/tablet"),
            ("mega", "ESP32|BRIDGE|ornek", "2026-10-21T11:10:05Z", konu),
        )
        once = self.dosya.read_bytes()
        kayitlar = sim_oynat.excel_oku(self.dosya)
        self.assertEqual([k.yuk for k in kayitlar], [" MEGA|ornek ", "ESP32|BRIDGE|ornek"])
        self.assertAlmostEqual((kayitlar[1].zaman - kayitlar[0].zaman).total_seconds(), 1.303)
        self.assertEqual(self.dosya.read_bytes(), once)

    def test_mega_satirinda_komut_ve_zaman_esitleme_reddedilir(self):
        for uc in ("cmd", "time_sync", "heartbeat"):
            with self.subTest(uc=uc):
                self.excel_yaz(("mega", "ornek", "2026-10-21T11:10:05Z", f"sau/iot/mega/konveyor/{uc}"))
                with self.assertRaisesRegex(ValueError, "2. satır"):
                    sim_oynat.excel_oku(self.dosya)

    def test_canli_logs_yolu_acilmaz(self):
        with self.assertRaisesRegex(ValueError, "kopya"):
            sim_oynat.excel_oku(self.dosya.parent / "logs" / "uretim.xlsx")

    def test_kuru_oynatim_mqtt_ve_http_kullanmaz(self):
        self.excel_yaz(("mega", "MEGA|ornek", "2026-10-21T11:10:05Z", "sau/iot/mega/konveyor/logs"))
        with patch("builtins.print") as yazdir, patch.object(sim_oynat, "canli_oynat") as canli:
            self.assertEqual(sim_oynat.main([str(self.dosya), "--kuru", "--hazirla", "EMIR-1"]), 0)
        canli.assert_not_called()
        self.assertIn("sau/iot/sim/mega/konveyor/logs", str(yazdir.call_args_list))
        self.assertIn("MEGA|ornek", str(yazdir.call_args_list))

    def test_yayin_sadece_iki_sim_konusuna_izin_verir(self):
        mqtt = Mock()
        for konu in (
            "sau/iot/mega/konveyor/logs",
            "sau/iot/giyotin/evt",
            "sau/iot/sim/mega/konveyor/cmd",
            "sau/iot/sim/mega/konveyor/time_sync",
        ):
            with self.subTest(konu=konu), self.assertRaises(ValueError):
                sim_oynat.yayinla(mqtt, konu, "ornek")
        mqtt.publish.assert_not_called()

    def test_hiz_carpani_ve_bes_saniyelik_heartbeat(self):
        simdi = 0.0
        olaylar = []
        baslangic = datetime(2026, 10, 21, tzinfo=timezone.utc)
        kayitlar = [
            sim_oynat.Kayit(baslangic, "ilk"),
            sim_oynat.Kayit(baslangic + timedelta(seconds=24), "son"),
        ]

        def bekle(saniye):
            nonlocal simdi
            simdi += saniye

        def gonder(konu, yuk):
            nonlocal simdi
            olaylar.append((simdi, konu, yuk))
            if konu == sim_oynat.SIM_HEARTBEAT:
                simdi += 0.25

        sim_oynat.zamanli_oynat(kayitlar, 2, gonder, saat=lambda: simdi, bekle=bekle)
        self.assertEqual(olaylar, [
            (0, sim_oynat.SIM_HEARTBEAT, "online"),
            (0.25, sim_oynat.SIM_LOGS, "ilk"),
            (5, sim_oynat.SIM_HEARTBEAT, "online"),
            (10, sim_oynat.SIM_HEARTBEAT, "online"),
            (12, sim_oynat.SIM_LOGS, "son"),
        ])

    def test_sim_bayragi_gercek_mqtt_kokunu_gizleyemez(self):
        istemci = Mock()
        istemci.get.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"kip": "sim"}}),
            Mock(**{"raise_for_status.return_value.json.return_value": {
                "command_permissions": {"mode": "read_only", "transport_topic": "sau/iot/mega/konveyor/cmd"},
                "connection": {"mqtt": {"connected": True}},
            }}),
        ]
        with self.assertRaisesRegex(ValueError, "SİM"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.post.assert_not_called()

    def test_hazirlik_gercek_kipte_http_yazmaz(self):
        istemci = Mock()
        istemci.get.return_value.json.return_value = {"kip": "gercek"}
        with self.assertRaisesRegex(ValueError, "SİM"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.get.assert_called_once_with("/api/v2/kip")
        istemci.post.assert_not_called()

    def test_hazirlik_vardiyayi_acar_ve_secilen_emri_baslatir(self):
        istemci = Mock()
        istemci.get.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"kip": "sim"}}),
            Mock(**{"raise_for_status.return_value.json.return_value": {
                "command_permissions": {
                    "mode": "read_only", "transport_topic": "sau/iot/sim/mega/konveyor/cmd",
                },
                "connection": {"mqtt": {"connected": True}},
            }}),
            Mock(**{"raise_for_status.return_value.json.return_value": {
                "operational_state": "idle_ready",
                "work_orders": {"active_order": None, "queue": [{"order_id": "WO-1"}]},
            }}),
        ]
        istemci.post.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"session": {"steps": [{"stepCode": "KONTROL"}]}}}),
            Mock(),
            Mock(**{"raise_for_status.return_value.json.return_value": {"order_id": "WO-1"}}),
        ]
        sim_oynat.sim_hazirla(istemci, "WO-1")
        cagri = istemci.post.call_args_list
        self.assertTrue(cagri[0].args[0].endswith("/shift/start"))
        self.assertEqual(cagri[1].kwargs["json"]["completed_steps"], [{"step_code": "KONTROL", "completed": True}])
        self.assertEqual(cagri[2].kwargs["json"]["order_id"], "WO-1")
