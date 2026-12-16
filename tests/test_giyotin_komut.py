from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mes_web.stations import giyotin, routes_giyotin
from mes_web.stations.routes import build_station_router
from test_stations import _Sink, _manager

KOK = "sau/iot/sim/giyotin"
UC = "/api/v2/giyotin/komut"


class GiyotinKomutTests(unittest.TestCase):
    def istemci(self, *, yetki="acik", canli=True):
        klasor = self.enterContext(tempfile.TemporaryDirectory())
        self.manager, sink = _manager(klasor, shift=False), _Sink()
        app = FastAPI()
        app.include_router(build_station_router(lambda: self.manager, lambda: sink, lambda: "t", Path(klasor)))
        self.enterContext(patch.dict("os.environ", {"MES_WEB_GIYOTIN_KOK": KOK, "MES_WEB_GIYOTIN_IZIN": "acik"}))
        if yetki is None:
            os.environ.pop("MES_WEB_GIYOTIN_IZIN")
        else:
            os.environ["MES_WEB_GIYOTIN_IZIN"] = yetki
        self.enterContext(patch.object(giyotin.GiyotinDinleyici, "_izin_dongusu"))
        self.paho = self.enterContext(patch.object(giyotin, "_mqtt_istemcisi")).return_value
        self.paho.publish.return_value.rc = 0
        self.http = self.enterContext(TestClient(app))
        self.paho.on_connect(self.paho, None, {}, 0, None)
        routes_giyotin._dinleyici._izin_turu()
        self.paho.publish.reset_mock()
        if canli:
            self.mesaj("heartbeat", "online")
            self.durum()
        return self.http

    def komut(self, komut="UST 140", istek="t1"):
        return self.http.post(UC, json={"request_id": istek, "komut": komut})

    def mesaj(self, kanal, yanit, retain=False):
        self.paho.on_message(self.paho, None, SimpleNamespace(
            topic=f"{KOK}/{kanal}", payload=yanit.encode(), retain=retain,
        ))

    def durum(self, *, izin=0, busy=0, retain=False):
        self.mesaj("status", f"STATE|izin={izin}|busy={busy}|n=0|boot=T1", retain=retain)

    def kesimi_hazirla(self):
        self.manager.apply_control("shift_start")
        self.assertEqual(self.http.post("/api/v2/istasyonlar/kesim/basla", json={
            "request_id": "basla", "order_id": "WO-1",
        }).status_code, 200)

    @contextmanager
    def yayin_yaniti(self, yanitla):
        self.paho.publish.side_effect = yanitla
        try:
            yield
        finally:
            self.paho.publish.side_effect = None

    def test_yetki_kapaliyken_yayin_yok(self):
        self.istemci(yetki=None)
        self.assertNotIn("MES_WEB_GIYOTIN_IZIN", os.environ)
        yanit = self.komut()
        self.assertEqual((yanit.status_code, yanit.json()["detail"]), (409, "GIYOTIN_AYAR_KAPALI"))
        self.paho.publish.assert_not_called()

    def test_izin_ve_liste_disi_komutlar_yayinlanmaz(self):
        self.istemci()
        for komut in ("IZIN 1", "IZIN|0", "ARM", "STATUS", "UST 1234", "HIZ -40", "UST １２", "ALT 1\nKAYDET"):
            with self.subTest(komut=komut):
                yanit = self.komut(komut)
                self.assertEqual((yanit.status_code, yanit.json()["detail"]), (400, "GECERSIZ_KOMUT"))
        self.paho.publish.assert_not_called()

    def test_beyaz_liste_komutlari_ve_yanit(self):
        self.istemci()
        komutlar = {
            " ust 140 ": ("UST 140", "OK|UST=140"),
            "alt 10": ("ALT 10", "OK|ALT=10"),
            "hiz 250": ("HIZ 250", "OK|HIZ=250"),
            "kaydet": ("KAYDET", "OK|KAYDET"),
            "ayar?": ("AYAR?", "AYAR|ust=140"),
            "varsayilan": ("VARSAYILAN", "OK|VARSAYILAN"),
        }
        for i, (girdi, (beklenen_komut, satir)) in enumerate(komutlar.items()):
            with self.subTest(komut=girdi):
                def cevapla(konu, yayin):
                    self.assertEqual((konu, yayin), (f"{KOK}/cmd", beklenen_komut))
                    self.mesaj("log", satir)
                    return self.paho.publish.return_value

                with self.yayin_yaniti(cevapla):
                    yanit = self.komut(girdi, f"k{i}")
                    self.assertEqual(yanit.status_code, 200, yanit.text)
                    self.assertEqual(yanit.json(), {"durum": "yanitlandi", "yanit": satir})

    def test_izin_acikken_yayin_yok(self):
        self.istemci()
        self.manager.apply_control("shift_start")
        self.assertEqual(self.http.post("/api/v2/istasyonlar/kesim/basla", json={
            "request_id": "basla", "order_id": "WO-1",
        }).status_code, 200)
        self.mesaj("heartbeat", "online")
        self.mesaj("status", "STATE|izin=0|busy=0|n=0|boot=T1")
        dinleyici = routes_giyotin._dinleyici
        dinleyici._izin_turu()
        self.paho.publish.reset_mock()
        with patch.object(dinleyici, "_izin_durumu_oku") as oku:
            yanit = self.komut()
        oku.assert_not_called()
        self.assertEqual((yanit.status_code, yanit.json()["detail"]), (409, "IZIN_ACIK"))
        self.paho.publish.assert_not_called()

    def test_kural_dogru_ama_izin_henuz_yayinlanmamisken_ayar_engellenir(self):
        self.istemci()
        self.kesimi_hazirla()
        self.assertTrue(self.http.get("/api/v2/giyotin").json()["kural"])
        self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
        dinleyici = routes_giyotin._dinleyici

        def kilitli_durum_oku():
            self.assertTrue(dinleyici._ayar_acma_kilidi.locked())
            return self.manager.read_state()

        with patch.object(dinleyici, "_izin_durumu_oku", side_effect=kilitli_durum_oku):
            yanit = self.komut()
        self.assertEqual((yanit.status_code, yanit.json()["detail"]), (409, "IZIN_ACIK"))
        self.paho.publish.assert_not_called()

    def test_yalniz_taze_canli_ve_bos_cihazda_ayar_yayinlanir(self):
        self.istemci(canli=False)
        self.mesaj("heartbeat", "online")

        def reddedilir(neden):
            yanit = self.komut()
            self.assertEqual((yanit.status_code, yanit.json()["detail"]), (409, neden))
            self.paho.publish.assert_not_called()

        reddedilir("CIHAZ_DURUMU_YOK")
        self.durum(retain=True)
        reddedilir("CIHAZ_DURUMU_YOK")
        self.durum(busy=1)
        reddedilir("CIHAZ_MESGUL")
        self.durum(izin=1)
        self.durum(retain=True)
        reddedilir("IZIN_ACIK")
        self.durum()
        with patch.object(giyotin, "monotonic", return_value=giyotin.monotonic() + 10.01):
            reddedilir("CIHAZ_DURUMU_YOK")
        self.paho.on_disconnect(self.paho, None, {}, 0, None)
        self.paho.on_connect(self.paho, None, {}, 0, None)
        self.mesaj("heartbeat", "online")
        self.durum(retain=True)
        reddedilir("CIHAZ_DURUMU_YOK")

    def test_canli_mesgul_durum_disk_kaydi_beklerken_ayari_engeller(self):
        self.istemci()
        dinleyici = routes_giyotin._dinleyici
        kayitta, birak = Event(), Event()

        def kaydi_beklet(_ek):
            kayitta.set()
            birak.wait(3)

        with (patch.object(dinleyici, "_durum_kaydet", side_effect=kaydi_beklet),
              patch.object(giyotin, "_AYAR_YANIT_SANIYE", 0.04)):
            mesaj = Thread(target=lambda: self.durum(busy=1), daemon=True)
            mesaj.start()
            try:
                self.assertTrue(kayitta.wait(1))
                yanit = self.komut()
                self.assertEqual((yanit.status_code, yanit.json()["detail"]), (409, "CIHAZ_MESGUL"))
                self.paho.publish.assert_not_called()
            finally:
                birak.set()
                mesaj.join(2)
            self.assertFalse(mesaj.is_alive())

    @contextmanager
    def ayar_yaniti_beklerken(self):
        yayinlandi = Event()
        sonuc = []

        def yayin(_konu, komut):
            if komut == "UST 140":
                yayinlandi.set()
            return self.paho.publish.return_value

        with self.yayin_yaniti(yayin):
            istek = Thread(target=lambda: sonuc.append(self.komut()), daemon=True)
            istek.start()
            try:
                self.assertTrue(yayinlandi.wait(1))
                yield sonuc
            finally:
                self.mesaj("log", "OK|UST=140")
                istek.join(3)
                self.assertFalse(istek.is_alive())

    def test_ayar_yaniti_beklerken_acma_yayinlanmaz(self):
        self.istemci()
        dinleyici = routes_giyotin._dinleyici
        with self.ayar_yaniti_beklerken() as sonuc:
            self.kesimi_hazirla()
            dinleyici._izin_turu()
            self.assertFalse(self.http.get("/api/v2/giyotin").json()["izin"])
            self.paho.publish.assert_called_once_with(f"{KOK}/cmd", "UST 140")
        self.assertEqual(sonuc[0].json()["yanit"], "OK|UST=140")
        dinleyici._izin_turu()
        self.assertEqual(self.paho.publish.call_args.args[1], "IZIN|1|wo=WO-1")

    def test_ayar_yaniti_beklerken_yeniden_baglanti_kapamasi_ilk_turda_yayinlanir(self):
        self.istemci()
        dinleyici = routes_giyotin._dinleyici
        with self.ayar_yaniti_beklerken() as sonuc:
            baglanti_at = giyotin.monotonic()
            self.paho.on_disconnect(self.paho, None, {}, 0, None)
            self.paho.on_connect(self.paho, None, {}, 0, None)
            self.mesaj("heartbeat", "online")
            self.durum()
            with patch.object(giyotin, "monotonic", return_value=baglanti_at + 0.1):
                dinleyici._izin_turu()
            self.assertEqual([c.args[1] for c in self.paho.publish.call_args_list], ["UST 140", "IZIN|0"])
            self.assertFalse(sonuc)

    def test_ayar_yaniti_beklerken_kapama_iki_saniye_dolmadan_tazelenir(self):
        self.istemci()
        dinleyici = routes_giyotin._dinleyici
        baslangic = dinleyici._sonraki_izin_yayini - giyotin._IZIN_TAZELEME_SANIYE
        with self.ayar_yaniti_beklerken() as sonuc:
            self.kesimi_hazirla()
            with patch.object(giyotin, "monotonic", return_value=baslangic + 1.49):
                dinleyici._izin_turu()
            self.paho.publish.assert_called_once_with(f"{KOK}/cmd", "UST 140")
            with patch.object(giyotin, "monotonic", return_value=baslangic + 1.51):
                dinleyici._izin_turu()
            self.assertEqual([c.args[1] for c in self.paho.publish.call_args_list], ["UST 140", "IZIN|0"])
            self.assertFalse(sonuc)

    def test_eszamanli_ikinci_istek_yayinlanmaz(self):
        self.istemci()
        yayinlandi = Event()
        sonuc = []

        def yayin(*_):
            yayinlandi.set()
            return self.paho.publish.return_value

        with self.yayin_yaniti(yayin):
            ilk = Thread(target=lambda: sonuc.append(self.komut()), daemon=True)
            ilk.start()
            try:
                self.assertTrue(yayinlandi.wait(1))
                ikinci = self.komut("ALT 20", "t2")
                self.assertEqual((ikinci.status_code, ikinci.json()["detail"]), (409, "GIYOTIN_MESGUL"))
            finally:
                self.mesaj("log", "OK|UST=140")
                ilk.join(3)
        self.assertEqual(sonuc[0].json()["yanit"], "OK|UST=140")
        self.paho.publish.assert_called_once_with(f"{KOK}/cmd", "UST 140")

    def test_gecikmis_yanit_karantinada_sadece_son_yanita_yazilir(self):
        self.istemci()
        with patch.object(giyotin, "_AYAR_YANIT_SANIYE", 0.04):
            ilk = self.komut()
        self.assertEqual(ilk.json(), {"durum": "gonderildi", "yanit": None})
        self.mesaj("log", "OK|UST=140")
        self.assertEqual(self.http.get("/api/v2/giyotin").json()["son_yanit"], "OK|UST=140")
        ikinci = self.komut("ALT 20", "t2")
        self.assertEqual((ikinci.status_code, ikinci.json()["detail"]), (409, "GIYOTIN_MESGUL"))
        self.assertEqual(self.paho.publish.call_count, 1)

        def yanitla(*_):
            self.mesaj("log", "OK|UST=140", retain=True)
            self.mesaj("log", "BOOT|T1")
            self.mesaj("log", "OK|ALT=20")
            return self.paho.publish.return_value

        with (patch.object(giyotin, "monotonic", return_value=giyotin.monotonic() + 3.1),
              self.yayin_yaniti(yanitla)):
            self.assertEqual(self.komut("ALT 20", "t2").json()["yanit"], "OK|ALT=20")

    def test_ayni_istek_kimligi_ikinci_kez_yayinlanmaz(self):
        self.istemci()

        def yanitla(*_):
            self.mesaj("log", "ERR|ARALIK")
            return self.paho.publish.return_value

        with self.yayin_yaniti(yanitla):
            ilk = self.komut("UST 200")
            tekrar = self.komut("UST 200")
        self.assertEqual(tekrar.json(), {**ilk.json(), "yinelenen": True})
        self.paho.publish.assert_called_once_with(f"{KOK}/cmd", "UST 200")
