import ortam_izolasyonu  # noqa: F401  MES testleri üretim kayıtlarını kullanmaz.

from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from openpyxl import Workbook

from mes_web.stations import routes_ikiz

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

        sim_oynat.zamanli_oynat(sim_oynat.oynatma_plani(kayitlar, 2), gonder, saat=lambda: simdi, bekle=bekle)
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
            Mock(**{"raise_for_status.return_value.json.return_value": {"kip": "sim", "veri_ayrik": True}}),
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
        istemci.get.return_value.raise_for_status.return_value.json.return_value = {"kip": "gercek"}
        with self.assertRaisesRegex(ValueError, "SİM"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.get.assert_called_once_with("/api/v2/kip", params={"ayrim": "true"})
        istemci.post.assert_not_called()

    def hazirlik_istemcisi(self, durum):
        istemci = Mock()
        istemci.get.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"kip": "sim", "veri_ayrik": True}}),
            Mock(**{"raise_for_status.return_value.json.return_value": {
                "command_permissions": {
                    "mode": "read_only", "transport_topic": "sau/iot/sim/mega/konveyor/cmd",
                },
                "connection": {"mqtt": {"connected": True}},
            }}),
            Mock(**{"raise_for_status.return_value.json.return_value": {
                "operational_state": durum,
                "work_orders": {"active_order": None, "queue": [{"order_id": "WO-1"}]},
            }}),
        ]
        return istemci

    def test_hazirlik_vardiyayi_acar_ve_secilen_emri_baslatir(self):
        istemci = self.hazirlik_istemcisi("idle_ready")
        istemci.post.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"session": {"deviceId": "sim-oynat-deneme", "steps": [{"stepCode": "KONTROL"}]}}}),
            Mock(),
            Mock(**{"raise_for_status.return_value.json.return_value": {"order_id": "WO-1"}}),
        ]
        with patch.object(sim_oynat, "uuid4", return_value=SimpleNamespace(hex="deneme")):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        cagri = istemci.post.call_args_list
        self.assertTrue(cagri[0].args[0].endswith("/shift/start"))
        self.assertEqual(cagri[1].kwargs["json"]["completed_steps"], [{"step_code": "KONTROL", "completed": True}])
        self.assertEqual(cagri[2].kwargs["json"]["order_id"], "WO-1")

    def test_yarim_acilis_listesine_dokunulmaz(self):
        istemci = self.hazirlik_istemcisi("opening_checklist")
        with self.assertRaisesRegex(ValueError, "açılış kontrol listesi"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.post.assert_not_called()

    def test_emir_baslatma_409_cli_hatasi_verir_ve_vardiyayi_kapatmaz(self):
        self.excel_yaz(("mega", "ilk", "2026-10-21T11:10:03Z", sim_oynat.KAYNAK_LOGS))
        istemci = self.hazirlik_istemcisi("idle_ready")
        hata = httpx.HTTPStatusError(
            "emir başlatılamadı",
            request=httpx.Request("POST", sim_oynat.SIM_HTTP),
            response=httpx.Response(409),
        )
        istemci.post.side_effect = [
            Mock(**{"raise_for_status.return_value.json.return_value": {"session": {"deviceId": "sim-oynat-deneme", "steps": []}}}),
            Mock(),
            Mock(**{"raise_for_status.side_effect": hata}),
        ]
        def hazirla(_plan, emir_id):
            sim_oynat.sim_hazirla(istemci, emir_id)

        stderr = StringIO()
        with (
            patch.object(sim_oynat, "uuid4", return_value=SimpleNamespace(hex="deneme")),
            patch.object(sim_oynat, "canli_oynat", side_effect=hazirla),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as cikis,
        ):
            sim_oynat.main([str(self.dosya), "--hazirla", "WO-1"])

        self.assertEqual(cikis.exception.code, 1)
        self.assertIn("SİM vardiyası açık kaldı", stderr.getvalue())
        self.assertEqual(
            [cagri.args[0] for cagri in istemci.post.call_args_list],
            [f"{sim_oynat.KIOSK}/{uc}" for uc in ("shift/start", "maintenance/complete", "work-orders/start")],
        )

    def test_ayrilmamis_veri_yolunda_kioska_yazilmaz(self):
        istemci = Mock()
        istemci.get.return_value.raise_for_status.return_value.json.return_value = {
            "kip": "sim", "veri_ayrik": False,
        }
        with self.assertRaisesRegex(ValueError, "logs/sim"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.post.assert_not_called()

    def test_kip_ucu_gercek_dizinleri_ve_simden_cikan_yollari_reddeder(self):
        app = FastAPI()
        app.include_router(routes_ikiz.build_router(SimpleNamespace()))
        logs = self.dosya.parent.resolve() / "logs"
        sim = logs / "sim"
        yollar = {
            "oee_runtime_state_path": sim / "oee_runtime_state.json",
            "excel_workbook_path": sim / "MES_SIM.xlsx",
            "ferp_export_pending_dir": sim / "ferp_exports/pending",
            "ferp_export_examples_dir": sim / "ferp_exports/examples",
        }
        config = SimpleNamespace(kip="sim", logs_dir=logs, **yollar)
        with patch.object(routes_ikiz.AppConfig, "from_env", return_value=config), TestClient(app) as http:
            self.assertEqual(http.get("/api/v2/kip").json(), {"kip": "sim"})
            self.assertIs(http.get("/api/v2/kip?ayrim=true").json().get("veri_ayrik"), True)
            for anahtar, yol in yollar.items():
                with self.subTest(anahtar=anahtar), patch.object(config, anahtar, logs / yol.name):
                    self.assertIs(http.get("/api/v2/kip?ayrim=true").json().get("veri_ayrik"), False)

    def test_gercek_yoldaki_sim_hedefli_sembolik_bag_reddedilir(self):
        logs = self.dosya.parent.resolve() / "logs"
        sim = logs / "sim"
        yollar = {
            "oee_runtime_state_path": sim / "oee_runtime_state.json",
            "excel_workbook_path": sim / "MES_SIM.xlsx",
            "ferp_export_pending_dir": sim / "ferp_exports/pending",
            "ferp_export_examples_dir": sim / "ferp_exports/examples",
        }
        config = SimpleNamespace(logs_dir=logs, **yollar)
        for anahtar, sim_hedefi in yollar.items():
            gercek_yol = logs / sim_hedefi.name

            def sembolik_bagi_coz(yol):
                return sim_hedefi if yol == gercek_yol else yol

            # Windows'ta sembolik bağ oluşturmak özel izin gerektirebilir.
            with (
                self.subTest(anahtar=anahtar),
                patch.object(config, anahtar, gercek_yol),
                patch.object(Path, "resolve", sembolik_bagi_coz),
            ):
                self.assertFalse(routes_ikiz._sim_verisi_ayrik(config))

    def test_sim_hedefine_cozulen_dosyanin_ust_dizini_gercekse_reddedilir(self):
        logs = self.dosya.parent.resolve() / "logs"
        sim = logs / "sim"
        bagli_dizin = sim / "dis-dizin"
        durum_dosyasi = bagli_dizin / "state.json"
        config = SimpleNamespace(
            logs_dir=logs,
            oee_runtime_state_path=durum_dosyasi,
            excel_workbook_path=sim / "MES_SIM.xlsx",
            ferp_export_pending_dir=sim / "ferp_exports/pending",
            ferp_export_examples_dir=sim / "ferp_exports/examples",
        )
        cozumler = {bagli_dizin: logs, durum_dosyasi: sim / "state.json"}
        with patch.object(Path, "resolve", lambda yol: cozumler.get(yol, yol)):
            self.assertFalse(routes_ikiz._sim_verisi_ayrik(config))

    def test_geri_giden_damga_dosya_sirasini_bozmaz(self):
        baslangic = datetime(2026, 10, 21, tzinfo=timezone.utc)
        kayitlar = [
            sim_oynat.Kayit(baslangic + timedelta(seconds=fark), yuk)
            for fark, yuk in [(0, "ilk"), (10, "ikinci"), (-5, "üçüncü"), (15, "son")]
        ]
        self.assertEqual(
            [(saniye, kayit.yuk) for saniye, kayit in sim_oynat.oynatma_plani(kayitlar, 1)],
            [(0, "ilk"), (10, "ikinci"), (10, "üçüncü"), (15, "son")],
        )

    def test_gecersiz_damga_satir_numarasiyla_reddedilir(self):
        self.excel_yaz(("mega", "ornek", "bozuk damga", sim_oynat.KAYNAK_LOGS))
        with self.assertRaisesRegex(ValueError, "2. satır: geçersiz logged_at"):
            sim_oynat.excel_oku(self.dosya)

    def test_cok_kucuk_hiz_yayindan_once_reddedilir(self):
        self.excel_yaz(
            ("mega", "ilk", "2026-10-21T11:10:03Z", sim_oynat.KAYNAK_LOGS),
            ("mega", "son", "2026-10-21T11:10:05Z", sim_oynat.KAYNAK_LOGS),
        )
        with patch.object(sim_oynat, "canli_oynat") as canli, self.assertRaises(SystemExit) as hata:
            sim_oynat.main([str(self.dosya), "--hiz", "1e-20"])
        self.assertEqual(hata.exception.code, 1)
        canli.assert_not_called()

    def test_yavas_heartbeat_logu_ac_birakmaz(self):
        simdi = 0
        kayit = sim_oynat.Kayit(datetime(2026, 10, 21, tzinfo=timezone.utc), "ilk")
        konular = []

        def gonder(konu, _yuk):
            nonlocal simdi
            konular.append(konu)
            if len(konular) > 2:
                self.fail("Log satırı geciken heartbeat yüzünden ilerlemedi.")
            simdi += 6

        sim_oynat.zamanli_oynat([(0, kayit)], gonder, saat=lambda: simdi)
        self.assertEqual(konular, [sim_oynat.SIM_HEARTBEAT, sim_oynat.SIM_LOGS])

    def test_mqtt_dongusu_baslamazsa_baglanti_kapatilir(self):
        istemci = Mock()
        istemci.loop_start.side_effect = RuntimeError("iş parçacığı başlatılamadı")
        with patch.object(sim_oynat.mqtt, "Client", return_value=istemci):
            with self.assertRaisesRegex(RuntimeError, "başlatılamadı"):
                sim_oynat.canli_oynat([], None)
        istemci.disconnect.assert_called_once()
        istemci.loop_stop.assert_called_once()


    def test_ayni_anda_baska_cihaz_acilisa_baslarsa_tamamlanmaz(self):
        istemci = self.hazirlik_istemcisi("idle_ready")
        istemci.post.return_value.raise_for_status.return_value.json.return_value = {
            "session": {"deviceId": "operator-kiosk", "steps": [{"stepCode": "KONTROL"}]},
        }
        with self.assertRaisesRegex(ValueError, "başka bir cihaz"):
            sim_oynat.sim_hazirla(istemci, "WO-1")
        istemci.post.assert_called_once()
        self.assertTrue(istemci.post.call_args.args[0].endswith("/shift/start"))
