"""Giyotin MQTT olaylarını dinler ve istasyon kayıtlarına aktarır."""

from __future__ import annotations

import logging
import os
import socket
from threading import Lock
from time import monotonic

from ..config import AppConfig
from . import bridge
from .ortam import RayOrtami

_LOG = logging.getLogger(__name__)
_KANALLAR = ("status", "evt", "heartbeat", "log")
_OLAY_KODLARI = {"BTN": "giyotin_buton", "DOWN": "giyotin_indi"}
_AYARLAR = ("ust", "alt", "hiz")
# Brokera gelen tek bir bozuk sayaç değeri sınırsız üretim kaydı üretemez.
_MAKS_SAYAC_SICRAMASI = 100


def _sayi(deger: str) -> int | None:
    try:
        sayi = int(deger)
    except ValueError:
        return None
    return sayi if sayi >= 0 else None


class GiyotinDinleyici:
    def __init__(self, ortam: RayOrtami):
        self._ortam = ortam
        self._kok = os.getenv("MES_WEB_GIYOTIN_KOK", "sau/iot/giyotin").rstrip("/")
        self._istemci = None
        self._kilit = Lock()
        self._online = False
        self._son_durum_zamani: float | None = None
        self._son_gorulme = ""
        self._son_yanit = ""
        self._son: dict[str, str | int | None] = {}

        # MQTT iş parçacığı bu sırayı tek başına günceller. Arada kayıp UP varsa,
        # daha ileride gelen UP tekrar sayılmaz ve boşluk bir sonraki STATE ile kapanır.
        self._boot = ""
        self._sayilan_n = 0
        self._sicrama_adayi: int | None = None
        self._ileride_sayilan: set[int] = set()

    def baslat(self) -> None:
        from paho.mqtt import client as mqtt

        config = AppConfig.from_env()
        kimlik = f"mes-web-giyotin-{socket.gethostname()}-{os.getpid()}"
        self._istemci = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=kimlik)
        self._istemci.on_connect = self._baglandi
        self._istemci.on_disconnect = self._koptu
        self._istemci.on_message = self._mesaj
        self._istemci.connect_async(config.mqtt_host, config.mqtt_port, config.mqtt_keepalive)
        self._istemci.loop_start()

    def durdur(self) -> None:
        if self._istemci is not None:
            try:
                self._istemci.disconnect()
            finally:
                self._istemci.loop_stop()

    def _baglandi(self, istemci, _veri, _bayraklar, sonuc, _ozellikler):
        if sonuc == 0:
            for kanal in _KANALLAR:
                istemci.subscribe(f"{self._kok}/{kanal}")

    def _koptu(self, _istemci, _veri, _bayraklar, _sonuc, _ozellikler):
        with self._kilit:
            self._online = False
            self._son_durum_zamani = None

    def _mesaj(self, _istemci, _veri, mesaj):
        kok, _, kanal = mesaj.topic.rpartition("/")
        if kok != self._kok or kanal not in _KANALLAR:
            return
        yuk = mesaj.payload.decode("utf-8", "replace").strip()
        try:
            if kanal == "status":
                self._durum_al(yuk, mesaj.retain)
            elif kanal == "evt":
                self._olay_al(yuk)
            elif kanal == "heartbeat" and yuk in ("online", "offline"):
                with self._kilit:
                    self._online = yuk == "online"
                    if not self._online:
                        self._son_durum_zamani = None
            elif kanal == "log" and yuk.startswith(("OK|", "ERR|", "AYAR|", "BOOT|")):
                with self._kilit:
                    self._son_yanit = yuk
        except Exception:
            _LOG.exception("Giyotin MQTT mesajı işlenemedi (%s)", kanal)

    def _durum_al(self, yuk: str, retained: bool):
        baslik, *parcalar = yuk.split("|")
        if baslik != "STATE":
            return
        alanlar = dict(parca.split("=", 1) for parca in parcalar if "=" in parca)
        n = _sayi(alanlar.get("n", ""))
        boot = alanlar.get("boot", "")
        izin, busy = (_sayi(alanlar.get(alan, "")) for alan in ("izin", "busy"))
        if n is None or not boot or izin not in (0, 1) or busy not in (0, 1):
            return
        yeni_boot = self._boot != boot
        at = self._ortam.now_text()
        alindi = monotonic()
        if yeni_boot:
            self._boot, self._sayilan_n = boot, n
            self._sicrama_adayi = None
            self._ileride_sayilan.clear()
        else:
            self._sayaci_guncelle(n, busy, retained)

        durum = {"izin": izin, "busy": busy, "n": n, "boot": boot}
        ayarlar = {alan: _sayi(alanlar.get(alan, "")) for alan in _AYARLAR}
        son_durum = {**durum, **ayarlar}
        ek = {"son": son_durum}
        if not retained:
            ek["canli"] = {**durum, "at": at}
        self._durum_kaydet(ek)
        with self._kilit:
            self._son = son_durum
            if yeni_boot:
                self._son_durum_zamani = None
            if not retained:
                self._son_gorulme = at
                self._son_durum_zamani = alindi

    def _sayaci_guncelle(self, n: int, busy: int, retained: bool) -> None:
        if self._sira_gecerli(n):
            if not retained and n >= self._sayilan_n:
                self._sicrama_adayi = None
            if busy == 0:
                for eksik in range(self._sayilan_n + 1, n + 1):
                    self._kesim_kaydet(eksik, "durum")
            return
        if retained:
            return

        ilk = self._sicrama_adayi
        if ilk is None or not 0 <= n - ilk <= _MAKS_SAYAC_SICRAMASI:
            self._sicrama_adayi = n
            return

        eski_n = self._sayilan_n
        # busy=1 olan çevrim henüz tamamlanmadı ve ilk UP geldiğinde sayılmalı.
        self._sayilan_n = n - busy
        self._sicrama_adayi = None
        self._ileride_sayilan.clear()
        _LOG.warning("Giyotin sayaç tabanı güncellendi: boot=%r eski_n=%d yeni_n=%d",
                     self._boot, eski_n, self._sayilan_n)

    def _olay_al(self, yuk: str):
        olay, _, sira = yuk.partition("|")
        n = _sayi(sira)
        if not self._boot or n is None or n == 0 or not self._sira_gecerli(n):
            return
        if olay == "UP":
            self._kesim_kaydet(n, "giyotin")
            self._durum_kaydet({})
        elif olay in _OLAY_KODLARI:
            self._ortam.kayit.kaydet({
                "kod": _OLAY_KODLARI[olay], "istasyon": "kesim", "boot": self._boot, "n": n,
                "request_id": f"giyotin-{self._boot}-{n}-{olay}",
            })

    def _sira_gecerli(self, n: int) -> bool:
        return n - self._sayilan_n <= _MAKS_SAYAC_SICRAMASI

    def _kesim_kaydet(self, n: int, kaynak: str) -> None:
        if n <= self._sayilan_n or n in self._ileride_sayilan:
            return
        bridge.kesim_kaydi(self._ortam.kayit, request_id=f"giyotin-{self._boot}-{n}-UP",
                           n=n, boot=self._boot, kaynak=kaynak)
        self._ileride_sayilan.add(n)
        while self._sayilan_n + 1 in self._ileride_sayilan:
            self._sayilan_n += 1
            self._ileride_sayilan.remove(self._sayilan_n)

    def _durum_kaydet(self, ek: dict):
        def guncelle(state):
            stations = state["stations"]
            onceki = stations.get("giyotin_durum", {})
            yeni = {"son": {}, "canli": {}, **onceki, **ek,
                    "sayilan_boot": self._boot, "sayilan_n": self._sayilan_n}
            if yeni == onceki:
                return None, False
            stations["giyotin_durum"] = yeni
            return None, True

        self._ortam.get_manager().edit_stations(guncelle)

    def ozet(self) -> dict:
        with self._kilit:
            son = self._son_durum_zamani
            return {"bagli": self._online and son is not None and monotonic() - son <= 10,
                    "izin": False, "kural": False, "neden": "",
                    "n": self._son.get("n", 0), "boot": self._son.get("boot", ""),
                    **{alan: self._son.get(alan) for alan in _AYARLAR},
                    "son_yanit": self._son_yanit, "son_gorulme": self._son_gorulme}
