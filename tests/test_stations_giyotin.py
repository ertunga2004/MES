from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import json
import tempfile
import unittest
from pathlib import Path
from socket import socketpair
from threading import Event, Lock, Thread
from types import SimpleNamespace
from unittest.mock import call, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from paho.mqtt.client import Client as PahoClient

from mes_web.excel_runtime import WorkbookProjector
from mes_web.stations import giyotin, routes_giyotin
from mes_web.stations.routes import build_station_router
from test_stations import _Sink, _hazirla, _manager
from tools.sim_hat import Hat

KOK = "sau/iot/sim/giyotin"
ZAMAN = "2026-12-15T10:00:00.000+03:00"


class GiyotinIzinHesabiTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "shift": {"active": True, "startedAt": "V1"},
            "workOrders": {"activeOrderId": "BASKA"},  # konveyorun emri giyotin iznini etkilemez
            "stations": {"oturum": {"kesim": {"vardiya": "V1", "tamam_at": ZAMAN}},
                         "aktif": {"kesim": "WO-1"}, "orders": {"WO-1": {"kesim": {"durum": "basladi"}}}},
        }
        self.emir = self.state["stations"]["orders"]["WO-1"]
        self.cihaz = {"online": True, "son_durum_zamani": 100.0}

    def hesapla(self, simdi=105.0):
        return giyotin.izin_hesapla(self.state, self.cihaz, simdi)

    def test_dort_kosul_dogruyken_izin_acik(self):
        with patch.dict("os.environ", {"MES_WEB_GIYOTIN_IZIN": "kapali"}):
            self.assertEqual(self.hesapla(), (True, ""))

    def test_vardiya_kapaninca_izin_kapali(self):
        self.state["shift"]["active"] = False
        self.assertEqual(self.hesapla(), (False, "vardiya_kapandi"))

    def test_yeni_vardiyada_kontrol_listesi_tamamlanmadan_izin_acilmaz(self):
        self.state["shift"]["startedAt"] = "V2"  # vardiyayi baska istasyon acti
        self.assertEqual(self.hesapla(), (False, "kontrol_gerekli"))
        self.state["stations"]["oturum"]["kesim"] = {"vardiya": "V2", "tamam_at": ""}
        self.assertEqual(self.hesapla(), (False, "kontrol_gerekli"))

    def test_kesim_baslamamissa_veya_bitmisse_izin_kapali(self):
        for durum in ("bekliyor", "bitti"):
            with self.subTest(durum=durum):
                self.emir["kesim"]["durum"] = durum
                self.assertEqual(self.hesapla(), (False, "is_emri_bitti"))

    def test_aktif_emir_yoksa_izin_kapali_ve_durum_degismez(self):
        self.state["stations"]["aktif"] = {}
        self.assertEqual(self.hesapla(), (False, "is_emri_bitti"))
        self.assertEqual(self.state["stations"]["orders"], {"WO-1": {"kesim": {"durum": "basladi"}}})

    def test_erp_iptali_izni_kapatir(self):
        self.emir["erp_iptal"] = True
        self.assertEqual(self.hesapla(), (False, "erp_iptal"))

    def test_heartbeat_cevrimdisiyken_izin_kapali(self):
        self.cihaz["online"] = False
        self.assertEqual(self.hesapla(), (False, "baglanti_koptu"))

    def test_canli_durum_on_saniye_ve_sinir_sonrasi(self):
        self.assertEqual(self.hesapla(simdi=110.0), (True, ""))
        self.assertEqual(self.hesapla(simdi=110.001), (False, "baglanti_koptu"))

    def test_canli_durum_yoksa_izin_kapali(self):
        self.cihaz["son_durum_zamani"] = None
        self.assertEqual(self.hesapla(), (False, "baglanti_koptu"))


class GiyotinTests(unittest.TestCase):
    def setUp(self):
        klasor = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.manager, self.sink = _manager(klasor, qty=3), _Sink()
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink, lambda: ZAMAN, Path(klasor)))
        self.enterContext(patch.dict("os.environ", {"MES_WEB_GIYOTIN_KOK": KOK}))
        self.paho_factory = self.enterContext(patch.object(giyotin, "_mqtt_istemcisi"))
        self.paho = self.paho_factory.return_value
        self.client = self.enterContext(TestClient(app))
        self.assertEqual(self.client.get("/api/v2/giyotin").status_code, 200)

    def mesaj(self, kanal, yuk, retain=False):
        self.paho.on_message(self.paho, None, SimpleNamespace(topic=f"{KOK}/{kanal}", payload=yuk.encode(), retain=retain))

    def durum(self, n, *, busy=0, boot="T1", retain=False):
        self.mesaj("status", f"STATE|izin=1|busy={busy}|n={n}|boot={boot}|ust=150|alt=0|hiz=250|yeni=alan", retain)

    def basla(self):
        _hazirla(self.client, "kesim")
        res = self.client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b1", "order_id": "WO-1"})
        self.assertEqual(res.status_code, 200, res.text)

    def olaylar(self):
        return [e for e in self.client.get("/api/v2/olaylar").json()["events"] if e["event_type_id"] in (40, 42, 43)]

    def saklanan_durum(self):
        return self.manager.read_state()["stations"]["giyotin_durum"]

    def test_ayri_istemci_yalniz_dort_konuyu_dinler(self):
        self.paho.connect_async.assert_called_once_with("127.0.0.1", 1, 60)
        self.assertTrue(self.paho_factory.call_args.kwargs["client_id"].startswith("mes-web-giyotin-"))
        self.paho.on_connect(self.paho, None, {}, 0, None)
        self.assertEqual(self.paho.subscribe.call_args_list, [call(f"{KOK}/{kanal}") for kanal in ("status", "evt", "heartbeat", "log")])
        self.paho.publish.assert_not_called()

    def test_excel_42_43_40_ve_tekrarlanan_up_tek_kesim(self):
        self.basla()
        self.durum(0, retain=True)
        for olay in ("BTN|1", "DOWN|1", "UP|1", "UP|1"):
            self.mesaj("evt", olay)
        self.assertEqual([e["event_type_id"] for e in self.olaylar()], [42, 43, 40])
        projector = WorkbookProjector()
        satirlar = [projector.consume_kiosk_event({**payload, "event_type": kod}, ZAMAN)["1_Olay_Logu"][0]
                    for kod, payload in self.sink.events if kod.startswith("giyotin_")]
        self.assertEqual([satir["event_type_id"] for satir in satirlar], [42, 43, 40])
        kesim = self.client.get("/api/v2/istasyonlar?istasyon=kesim").json()["progress"]["order"]["istasyonlar"]["kesim"]
        self.assertEqual(kesim["adet"], 1)

    def test_sim_cevrimi_emir_degisiminde_yeni_emre_yazilmaz(self):
        self.manager.import_work_orders([{
            "order_id": "WO-2", "stock_code": "BOX-RED", "stock_name": "Kırmızı Kutu",
            "qty": 3, "color": "red", "cycle_time_sec": 15,
        }], replace_existing=False)
        self.basla()

        def ilet(konu, yuk):
            if konu.startswith(f"{KOK}/"):
                self.mesaj(konu.rsplit("/", 1)[-1], yuk)

        def izin(emir):
            hat.komut(None, None, SimpleNamespace(
                topic=f"{KOK}/cmd", payload=f"IZIN|1|wo={emir}".encode(), retain=False,
            ))

        hat = Hat(ilet)
        hat.nabiz()
        izin("WO-1")
        hat.olay("KESIM_BASLADI;A;;")
        self.manager.edit_stations(lambda state: (state["stations"]["aktif"].pop("kesim"), True))
        cevap = self.client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b2", "order_id": "WO-2"})
        self.assertEqual(cevap.status_code, 200, cevap.text)
        izin("WO-2")
        hat.olay("KESIM_BITTI;A;;")
        hat.durum()  # Aynı durum kaydı tekrar gelebilir.

        kesim = self.manager.read_state()["stations"]["orders"]["WO-2"]["kesim"]
        self.assertEqual(kesim.get("adet", 0), 0)
        kalkis = [e for e in self.olaylar() if e["event_type_id"] == 40]
        self.assertEqual([(e["order_id"], e["sayildi"], e.get("neden")) for e in kalkis],
                         [("WO-1", False, "IS_EMRI_DEGISTI")])
        excel = [yuk["note"] for kod, yuk in self.sink.events if kod == "giyotin_kalkti"]
        self.assertEqual(len(excel), 1)
        self.assertTrue(excel[0].startswith("order=WO-1;"))

        hat.olay("KESIM_BASLADI;B;;")
        hat.olay("KESIM_BITTI;B;;")
        hat.durum()
        kesim = self.manager.read_state()["stations"]["orders"]["WO-2"]["kesim"]
        self.assertEqual(kesim["adet"], 1)
        kalkis = [e for e in self.olaylar() if e["event_type_id"] == 40]
        self.assertEqual([(e["order_id"], e["sayildi"]) for e in kalkis], [("WO-1", False), ("WO-2", True)])

    def test_yarim_cevrim_sayilmaz_ve_status_kayip_up_boslugunu_kapatir(self):
        self.basla()
        self.durum(10)
        self.durum(11, busy=1)
        self.assertEqual(self.olaylar(), [])
        self.mesaj("evt", "UP|11")
        self.durum(12, busy=1)
        self.assertEqual([(e["n"], e["kaynak"]) for e in self.olaylar()], [(11, "giyotin")])
        self.mesaj("evt", "UP|13")
        self.durum(13)
        self.mesaj("evt", "UP|12")
        self.assertEqual([(e["n"], e["kaynak"]) for e in self.olaylar()], [(11, "giyotin"), (13, "giyotin"), (12, "durum")])
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 13)

    def test_retained_ve_yeni_boot_taban_alinir_canli_kayit_korunur(self):
        self.basla()
        self.durum(9, retain=True)
        ilk = self.saklanan_durum()
        self.assertEqual((ilk["sayilan_boot"], ilk["sayilan_n"]), ("T1", 9))
        self.assertFalse(ilk.get("canli"))
        self.durum(9)
        self.durum(2, boot="T2", retain=True)
        kayit = self.saklanan_durum()
        self.assertEqual(kayit["canli"], {"izin": 1, "busy": 0, "n": 9, "boot": "T1", "at": ZAMAN})
        self.assertEqual((kayit["son"]["boot"], kayit["sayilan_boot"], kayit["sayilan_n"]), ("T2", "T2", 2))
        self.assertEqual(self.olaylar(), [])
        self.durum(3, boot="T2")
        self.assertEqual([(e["boot"], e["n"]) for e in self.olaylar()], [("T2", 3)])

    def test_tamamlanmis_state_yuz_adimlik_boslugu_telafi_eder(self):
        self.basla()
        self.durum(0)
        self.durum(100)
        self.assertEqual([e["n"] for e in self.olaylar()], list(range(1, 101)))
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 100)

    def test_yuz_bir_adimlik_sicrama_taze_durumu_gosterir_ama_kayit_uretmez(self):
        self.basla()
        self.durum(0)
        self.mesaj("heartbeat", "online")
        self.durum(101)
        for olay in ("BTN|101", "DOWN|101", "UP|101"):
            self.mesaj("evt", olay)
        self.assertEqual(len(self.olaylar()), 0)
        durum = self.saklanan_durum()
        self.assertEqual((durum["son"]["n"], durum["canli"]["n"], durum["sayilan_boot"], durum["sayilan_n"]),
                         (101, 101, "T1", 0))
        uctaki_durum = self.client.get("/api/v2/giyotin").json()
        self.assertEqual((uctaki_durum["n"], uctaki_durum["bagli"]), (101, True))

    def test_tek_bozuk_state_sonrasi_normal_sayactan_devam_eder(self):
        self.basla()
        self.durum(10)
        self.durum(5000)
        self.durum(11)
        self.assertEqual([(e["n"], e["kaynak"]) for e in self.olaylar()], [(11, "durum")])
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 11)

    def test_ayni_boot_retained_mesaj_yalniz_son_alani_gunceller(self):
        self.basla()
        self.durum(10)
        onceki = self.saklanan_durum()
        self.durum(11, retain=True)
        durum = self.saklanan_durum()
        self.assertEqual(durum["son"]["n"], 11)
        for alan in ("canli", "sayilan_boot", "sayilan_n"):
            self.assertEqual(durum[alan], onceki[alan], alan)
        self.assertEqual(self.olaylar(), [])
        self.durum(11)
        self.assertEqual([(e["n"], e["kaynak"]) for e in self.olaylar()], [(11, "durum")])

    def test_ayni_boot_retained_mesaj_sicrama_adayini_korur(self):
        self.basla()
        self.durum(10)
        self.durum(5000)
        self.durum(11, retain=True)
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 10)
        with self.assertLogs("mes_web.stations.giyotin", level="WARNING"):
            self.durum(5001)
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 5001)
        self.assertEqual(self.olaylar(), [])

    def test_yalniz_iki_tutarli_canli_state_yeni_taban_olur(self):
        self.basla()
        self.durum(10)
        self.durum(5000, retain=True)
        self.durum(5000, busy=1)
        self.durum(5001, retain=True)
        durum = self.saklanan_durum()
        self.assertEqual(durum["canli"], {"izin": 1, "busy": 1, "n": 5000, "boot": "T1", "at": ZAMAN})
        self.assertEqual((durum["son"]["n"], durum["sayilan_n"]), (5001, 10))
        self.durum(4999)
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 10)
        self.durum(5100)
        self.assertEqual(self.saklanan_durum()["sayilan_n"], 10)
        with self.assertLogs("mes_web.stations.giyotin", level="WARNING") as uyari:
            self.durum(5200)
        self.assertIn("boot='T1' eski_n=10 yeni_n=5200", uyari.output[0])
        self.assertFalse(self.olaylar())
        durum = self.saklanan_durum()
        self.assertEqual((durum["sayilan_boot"], durum["sayilan_n"]), (durum["canli"]["boot"], durum["canli"]["n"]))
        self.mesaj("evt", "UP|5201")
        self.mesaj("evt", "UP|5201")
        self.assertEqual([e["n"] for e in self.olaylar()], [5201])

    def test_yeni_taban_alinirken_surmekte_olan_kesim_up_bekler(self):
        self.basla()
        self.durum(10)
        self.durum(5000)
        with self.assertLogs("mes_web.stations.giyotin", level="WARNING"):
            self.durum(5001, busy=1)
        durum = self.saklanan_durum()
        self.assertEqual((durum["canli"]["n"], durum["canli"]["busy"], durum["sayilan_n"]), (5001, 1, 5000))
        self.assertFalse(self.olaylar())
        self.mesaj("evt", "UP|5001")
        self.assertEqual([e["n"] for e in self.olaylar()], [5001])

    def test_kesim_baslamadan_gelen_up_kaydedilir_ama_sayilmaz(self):
        self.durum(0)
        self.mesaj("evt", "UP|1")
        olay, = self.olaylar()
        self.assertEqual((olay["durum"], olay["sayildi"]), ("izinsiz", False))
        self.basla()
        self.durum(1)
        self.assertEqual(len(self.olaylar()), 1)

    def test_uc_taze_durumu_ve_son_yaniti_gosterir(self):
        with patch("mes_web.stations.giyotin.monotonic", return_value=20) as saat:
            self.assertFalse(self.client.get("/api/v2/giyotin").json()["bagli"])
            self.mesaj("heartbeat", "online")
            self.durum(0, retain=True)
            self.assertFalse(self.client.get("/api/v2/giyotin").json()["bagli"])
            self.durum(0)
            self.mesaj("log", "AYAR|UST=150")
            for kanal, yuk in (("log", "BILINMEYEN"), ("status", "STATE|n=bozuk"), ("evt", "UP|x"), ("cmd", "UP|3")):
                self.mesaj(kanal, yuk)
            self.assertEqual(self.client.get("/api/v2/giyotin").json(), {
                "bagli": True, "izin": False, "kural": False, "neden": "yayin_yetkisi_yok", "n": 0, "boot": "T1",
                "ust": 150, "alt": 0, "hiz": 250, "son_yanit": "AYAR|UST=150", "son_gorulme": ZAMAN,
            })
            saat.return_value = 30.001
            self.assertFalse(self.client.get("/api/v2/giyotin").json()["bagli"])
            self.durum(0)
            self.mesaj("heartbeat", "offline")
            self.assertFalse(self.client.get("/api/v2/giyotin").json()["bagli"])
            self.mesaj("heartbeat", "online")
            self.assertFalse(self.client.get("/api/v2/giyotin").json()["bagli"])


    def test_yayin_yetkisi_yokken_kural_api_de_gorunur_ve_yayin_yok(self):
        self.manager.apply_control("shift_stop")
        self.paho.on_connect(self.paho, None, {}, 0, None)
        dinleyici = routes_giyotin._dinleyici
        dinleyici._izin_turu()
        self.manager.apply_control("shift_start")
        self.basla()
        self.mesaj("heartbeat", "online")
        self.durum(0)
        dinleyici._izin_turu()
        ozet = self.client.get("/api/v2/giyotin").json()
        self.assertEqual((ozet["izin"], ozet["kural"], ozet["neden"]), (False, True, "yayin_yetkisi_yok"))
        self.mesaj("heartbeat", "offline")
        dinleyici._izin_turu()
        self.paho.publish.assert_not_called()
        self.assertFalse(self.izin_olaylari())

    def izin_olaylari(self):
        return [(e["event_type_id"], e.get("neden")) for e in self.manager.read_state()["stations"].get("events", [])
                if e["event_type_id"] in (44, 45)]


class GiyotinYetkiliGonderimTests(unittest.TestCase):
    def setUp(self):
        self.saat = self.enterContext(patch.object(giyotin, "monotonic", return_value=100.0))
        klasor = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.manager, self.sink = _manager(klasor, qty=3, shift=False), _Sink()
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: self.sink, lambda: ZAMAN, Path(klasor)))
        self.enterContext(patch.dict("os.environ", {"MES_WEB_GIYOTIN_KOK": KOK, "MES_WEB_GIYOTIN_IZIN": "acik"}))
        self.enterContext(patch.object(giyotin.GiyotinDinleyici, "_izin_dongusu", create=True))
        self.paho = self.enterContext(patch.object(giyotin, "_mqtt_istemcisi")).return_value
        self.paho.publish.return_value.rc = 0
        self.http = self.enterContext(TestClient(app))
        self.dinleyici = routes_giyotin._dinleyici
        self.paho.on_connect(self.paho, None, {}, 0, None)

    def mesaj(self, kanal, yuk):
        self.paho.on_message(self.paho, None, SimpleNamespace(
            topic=f"{KOK}/{kanal}", payload=yuk.encode(), retain=False,
        ))

    def tur(self, zaman):
        self.saat.return_value = zaman
        self.dinleyici._izin_turu()

    def kesimi_hazirla(self):
        self.manager.apply_control("shift_start")
        _hazirla(self.http, "kesim")
        yanit = self.http.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "b1", "order_id": "WO-1"})
        self.assertEqual(yanit.status_code, 200, yanit.text)
        self.mesaj("heartbeat", "online")
        self.mesaj("status", "STATE|izin=0|busy=0|n=0|boot=T1")

    def kesimi_baslat(self):
        self.kesimi_hazirla()
        self.tur(100.25)
        ozet = self.http.get("/api/v2/giyotin").json()
        self.assertEqual((ozet["izin"], ozet["kural"], ozet["neden"]), (True, True, ""))

    def gonderilen(self):
        return [c.args for c in self.paho.publish.call_args_list]

    def izin_olaylari(self):
        return [(e["event_type_id"], e.get("neden")) for e in self.manager.read_state()["stations"].get("events", [])
                if e["event_type_id"] in (44, 45)]

    def test_acilista_ve_kural_yanlisken_bir_bucuk_saniyede_bir_kapatir(self):
        self.tur(100)
        self.tur(101.49)
        self.assertEqual(self.gonderilen(), [(f"{KOK}/cmd", "IZIN|0")])
        self.tur(101.5)
        self.assertEqual(self.gonderilen(), [(f"{KOK}/cmd", "IZIN|0")] * 2)
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi")])

    def test_heartbeat_offline_sonraki_turda_kapatir(self):
        self.tur(100)
        self.kesimi_baslat()
        self.mesaj("heartbeat", "offline")
        self.tur(100.5)
        self.assertEqual(self.gonderilen()[-2:], [(f"{KOK}/cmd", "IZIN|1|wo=WO-1"), (f"{KOK}/cmd", "IZIN|0")])
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi"), (44, None), (45, "baglanti_koptu")])
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])

    def test_erp_iptali_sonraki_turda_kapatir_ve_yalniz_bir_olay_yazar(self):
        self.tur(100)
        self.kesimi_baslat()

        def iptal(state):
            state["stations"]["orders"]["WO-1"]["erp_iptal"] = True
            return None, True

        self.manager.edit_stations(iptal)
        self.tur(100.5)
        self.tur(102.5)
        self.assertEqual(self.gonderilen()[-2:], [(f"{KOK}/cmd", "IZIN|0")] * 2)
        self.assertEqual(self.izin_olaylari().count((45, "erp_iptal")), 1)

    def test_vardiya_kapaninca_sonraki_turda_kapatir(self):
        self.tur(100)
        self.kesimi_baslat()
        self.manager.apply_control("shift_stop")
        self.tur(100.5)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
        self.assertEqual(self.izin_olaylari()[-1], (45, "vardiya_kapandi"))

    def test_is_bitince_kapatir_ve_fazla_kesimi_sayar(self):
        self.tur(100)
        self.kesimi_baslat()
        for sira in range(1, 8):
            self.mesaj("evt", f"UP|{sira}")
        yanit = self.http.post("/api/v2/istasyonlar/kesim/bitir", json={"request_id": "b2", "order_id": "WO-1"})
        self.assertEqual(yanit.status_code, 200, yanit.text)
        self.assertEqual((yanit.json()["event"]["adet"], yanit.json()["event"]["fazla"]), (7, 1))
        self.tur(100.5)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
        self.assertEqual(self.izin_olaylari()[-1], (45, "is_emri_bitti"))

    def test_basarisiz_yayin_izin_olayi_yazmaz_ve_sonraki_turda_dener(self):
        self.paho.publish.return_value.rc = 4
        self.tur(100)
        self.assertFalse(self.izin_olaylari())
        self.paho.publish.return_value.rc = 0
        self.tur(100.25)
        self.assertEqual(self.gonderilen(), [(f"{KOK}/cmd", "IZIN|0")] * 2)
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi")])


    def test_yeniden_baglaninca_taze_cihazla_bile_ilk_basarili_yayin_kapamadir(self):
        self.tur(100)
        self.kesimi_baslat()
        self.paho.on_disconnect(self.paho, None, {}, 0, None)
        self.paho.on_connect(self.paho, None, {}, 0, None)
        self.mesaj("heartbeat", "online")
        self.mesaj("status", "STATE|izin=1|busy=0|n=0|boot=T1")
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])

        self.paho.publish.return_value.rc = 4
        self.tur(100.35)
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        self.paho.publish.return_value.rc = 0
        self.tur(100.45)
        self.tur(100.55)
        self.assertEqual(self.gonderilen()[-3:], [
            (f"{KOK}/cmd", "IZIN|0"), (f"{KOK}/cmd", "IZIN|0"), (f"{KOK}/cmd", "IZIN|1|wo=WO-1"),
        ])
        self.assertEqual(self.izin_olaylari()[-2:], [(45, "baglanti_koptu"), (44, None)])

    def test_basarisiz_kapama_api_de_kapali_ve_kural_duzelse_bile_yeniden_denenir(self):
        self.tur(100)
        self.kesimi_baslat()
        self.paho.publish.return_value.rc = 4
        self.mesaj("heartbeat", "offline")
        self.tur(100.35)
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        self.assertEqual(self.izin_olaylari()[-1], (44, None))

        self.mesaj("heartbeat", "online")
        self.mesaj("status", "STATE|izin=1|busy=0|n=0|boot=T1")
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        self.paho.publish.return_value.rc = 0
        self.tur(100.45)
        self.assertEqual(self.gonderilen()[-2:], [(f"{KOK}/cmd", "IZIN|0")] * 2)
        self.assertEqual(self.izin_olaylari()[-1], (45, "baglanti_koptu"))

    def test_bozuk_emir_durumu_kapama_yayinlar(self):
        self.tur(100)
        self.kesimi_baslat()
        for bozuk_alan in ("orders", "kesim"):
            with self.subTest(alan=bozuk_alan):
                state = self.manager.read_state()
                if bozuk_alan == "orders":
                    state["stations"]["orders"] = ["WO-1"]
                else:
                    state["stations"]["orders"]["WO-1"]["kesim"] = ["basladi"]
                with patch.object(self.manager, "read_state", return_value=state), patch.object(self.dinleyici._ortam.kayit, "kaydet"):
                    self.tur(101.0 if bozuk_alan == "orders" else 102.5)
                    self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
                    self.assertEqual(self.http.get("/api/v2/giyotin").json()["neden"], "durum_gecersiz")

    def test_okunamayan_durum_izin_acikken_kapama_yayinlar(self):
        self.tur(100)
        self.kesimi_baslat()
        with patch.object(self.manager, "read_state", side_effect=OSError("test")), patch.object(self.dinleyici._ortam.kayit, "kaydet"):
            self.tur(100.35)
            ozet = self.http.get("/api/v2/giyotin").json()
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
        self.assertEqual((ozet["izin"], ozet["kural"]), (False, False))

    def test_yayin_sirasinda_baglanti_degisiminde_eski_yayin_gecersizdir(self):
        self.tur(100)
        self.kesimi_baslat()

        def yayin_yeniden_baglan(*_):
            self.assertTrue(self.dinleyici._baglanti_kilidi.locked())
            if not self.dinleyici._kilit.acquire(blocking=False):
                self.fail("MQTT yayininda durum kilidi tutuluyor")
            self.dinleyici._kilit.release()
            self.paho.on_disconnect(self.paho, None, {}, 0, None)
            self.paho.on_connect(self.paho, None, {}, 0, None)
            return self.paho.publish.return_value

        with patch.object(self.paho.publish, "side_effect", yayin_yeniden_baglan):
            self.tur(102)
        self.mesaj("heartbeat", "online")
        self.mesaj("status", "STATE|izin=1|busy=0|n=0|boot=T1")
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        self.tur(102.1)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))

    def test_normal_kapanis_kapama_yayini_dener_ve_acma_yapmaz(self):
        self.tur(100)
        self.kesimi_baslat()
        self.dinleyici.durdur()
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
        self.paho.publish.return_value.wait_for_publish.assert_called_once()
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        self.tur(101)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))


    def test_gercek_durum_okumasi_attributeerror_verirse_izin_kapanir(self):
        self.tur(100)
        self.kesimi_baslat()
        state = self.manager.read_state()
        state["counts"]["byColor"]["red"] = [1]
        self.manager.path.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaises(AttributeError):
            self.manager.read_state()
        with self.assertLogs(giyotin.__name__, level="ERROR"):
            self.tur(100.35)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])

    def test_beklenmedik_hesap_hatasi_durumunda_kapama_denenir(self):
        self.tur(100)
        self.kesimi_baslat()
        with (patch.object(giyotin, "izin_hesapla", side_effect=RuntimeError("beklenmedik hesap hatası")),
              self.assertLogs(giyotin.__name__, level="ERROR")):
            self.tur(100.35)
        self.assertEqual(self.gonderilen()[-1], (f"{KOK}/cmd", "IZIN|0"))

    def test_acma_oncesi_ikinci_okumada_vardiya_kapaliysa_kapama_yayinlar(self):
        self.tur(100)
        self.kesimi_hazirla()
        acik = self.manager.read_state()
        kapali = {**acik, "shift": {**acik["shift"], "active": False}}
        okumalar = iter((acik, kapali))
        with patch.object(self.manager, "read_state", side_effect=lambda: next(okumalar, kapali)):
            self.tur(100.25)
        self.assertEqual(self.gonderilen(), [(f"{KOK}/cmd", "IZIN|0")] * 2)

    def test_takilan_tur_varken_durdur_baglantidan_once_kapama_yayinlar(self):
        self.tur(100)
        self.kesimi_baslat()
        okumada, birak = Event(), Event()
        adimlar = []
        state = self.manager.read_state()

        def takilan_okuma():
            okumada.set()
            birak.wait(4)
            return state

        def kapama_yayini(_konu, payload):
            adimlar.append(payload)
            return self.paho.publish.return_value

        with (patch.object(self.manager, "read_state", side_effect=takilan_okuma),
              patch.object(self.paho.publish, "side_effect", kapama_yayini),
              patch.object(self.paho.disconnect, "side_effect", lambda: adimlar.append("disconnect"))):
            worker = Thread(target=self.tur, args=(102,), daemon=True)
            self.dinleyici._izin_is_parcacigi = worker
            worker.start()
            try:
                self.assertTrue(okumada.wait(1))
                self.dinleyici.durdur()
                self.assertEqual(adimlar, ["IZIN|0", "disconnect"])
            finally:
                birak.set()
                worker.join(2)

    def test_olay_kaydi_basarisizsa_sonraki_turda_ayni_kimlikle_yeniden_dener(self):
        self.tur(100)
        self.kesimi_hazirla()
        kayit = self.dinleyici._ortam.kayit
        asil_kaydet = kayit.kaydet
        with (patch.object(kayit, "kaydet", side_effect=OSError("geçici kayıt hatası")) as kaydet,
              self.assertLogs(giyotin.__name__, level="ERROR")):
            self.tur(100.25)
            ilk_kayit = kaydet.call_args.args[0]
        with patch.object(kayit, "kaydet", wraps=asil_kaydet) as tekrar:
            self.tur(100.35)
            self.assertEqual(tekrar.call_args.args[0]["request_id"], ilk_kayit["request_id"])
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi"), (44, None)])
        self.assertEqual(self.gonderilen().count((f"{KOK}/cmd", "IZIN|1|wo=WO-1")), 1)

    def test_birikmis_izin_olaylari_tur_basina_bir_kayitla_sirayla_yazilir(self):
        kayit = self.dinleyici._ortam.kayit
        asil_kaydet = kayit.kaydet

        def izin_olayi_hatasi(olay, *args):
            if olay["kod"] in ("giyotin_izin_acildi", "giyotin_izin_kapandi"):
                raise OSError("geçici kayıt hatası")
            return asil_kaydet(olay, *args)

        with (patch.object(kayit, "kaydet", side_effect=izin_olayi_hatasi),
              self.assertLogs(giyotin.__name__, level="ERROR")):
            self.tur(100)
            self.kesimi_baslat()
        self.assertEqual(self.izin_olaylari(), [])
        self.tur(100.35)
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi")])
        self.tur(100.45)
        self.assertEqual(self.izin_olaylari(), [(45, "mes_yeniden_basladi"), (44, None)])

    def test_basarili_acma_yayinindan_sonra_kopusta_olay_kaybolmaz(self):
        self.tur(100)
        self.kesimi_hazirla()

        def yayin_ve_kopus(*_):
            self.paho.on_disconnect(self.paho, None, {}, 0, None)
            return self.paho.publish.return_value

        with patch.object(self.paho.publish, "side_effect", yayin_ve_kopus):
            self.tur(100.25)
        self.assertEqual(self.izin_olaylari()[-1], (44, None))
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])


class GiyotinBrokerTests(unittest.TestCase):
    def test_paho_yeniden_baglanti_soketi_degistirmeden_once_eski_oturumu_kapatir(self):
        kilit = Lock()
        adimlar = []

        def sifirla():
            self.assertTrue(kilit.locked())
            adimlar.append("sifirla")

        def yeniden_baglan(_istemci):
            self.assertTrue(kilit.locked())
            adimlar.append("yeniden_baglan")
            return 0

        istemci = giyotin._mqtt_istemcisi(client_id="test", baglanti_kilidi=kilit, baglanti_sifirla=sifirla)
        with patch.object(PahoClient, "reconnect", yeniden_baglan):
            self.assertEqual(istemci.reconnect(), 0)
        self.assertEqual(adimlar, ["sifirla", "yeniden_baglan"])
        self.assertFalse(kilit.locked())

    def test_broker_baglantisi_basarisizken_uygulama_acilir(self):
        hata = Event()

        asil_istemci = giyotin._mqtt_istemcisi

        def baglanti_hatasi_izlenen_istemci(*args, **kwargs):
            istemci = asil_istemci(*args, **kwargs)
            istemci.on_connect_fail = lambda *_: hata.set()
            return istemci

        def is_parcacigi_soketleri():
            # Paho'nun iç uyandırma soketleri için TCP portu açmadan gerçek broker bağlantısını dene.
            oku, yaz = socketpair()
            oku.setblocking(False)
            yaz.setblocking(False)
            return oku, yaz

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as klasor:
            manager, sink = _manager(klasor), _Sink()
            app = FastAPI()
            app.include_router(build_station_router(lambda: manager, lambda: sink, lambda: ZAMAN, Path(klasor)))
            with (
                patch.dict("os.environ", {"MES_WEB_MQTT_HOST": "127.0.0.1", "MES_WEB_MQTT_PORT": "1"}),
                patch.object(giyotin, "_mqtt_istemcisi", side_effect=baglanti_hatasi_izlenen_istemci),
                patch("paho.mqtt.client._socketpair_compat", side_effect=is_parcacigi_soketleri),
                TestClient(app) as istemci,
            ):
                self.assertTrue(hata.wait(5), "Paho kapalı broker için bağlantı hatası bildirmedi")
                yanit = istemci.get("/api/v2/giyotin")
                self.assertEqual(yanit.status_code, 200)
                self.assertIs(yanit.json()["bagli"], False)
