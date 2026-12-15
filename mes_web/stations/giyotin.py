"""Giyotin MQTT olaylarını dinler, istasyon kayıtlarına aktarır ve izin kuralını hesaplar."""

from __future__ import annotations

import logging
import os
import socket
from threading import Event, Lock, Thread
from time import monotonic

from ..config import AppConfig
from . import bridge
from .ortam import RayOrtami

_LOG = logging.getLogger(__name__)
_KANALLAR = ("status", "evt", "heartbeat", "log")
_OLAY_KODLARI = {"BTN": "giyotin_buton", "DOWN": "giyotin_indi"}
_AYARLAR = ("ust", "alt", "hiz")
_DURUM_GECERLILIK_SANIYE = 10
_IZIN_KONTROL_SANIYE = 0.25
_IZIN_TAZELEME_SANIYE = 2
# Brokera gelen tek bir bozuk sayaç değeri sınırsız üretim kaydı üretemez.
_MAKS_SAYAC_SICRAMASI = 100


def _sayi(deger: str) -> int | None:
    try:
        sayi = int(deger)
    except ValueError:
        return None
    return sayi if sayi >= 0 else None


def _cihaz_guncel(online: bool, son_durum_zamani: float | None, simdi: float) -> bool:
    return online and son_durum_zamani is not None and 0 <= simdi - son_durum_zamani <= _DURUM_GECERLILIK_SANIYE


def izin_hesapla(state: dict, cihaz: dict, simdi: float) -> tuple[bool, str]:
    """MES ve cihaz durumunun anlık görüntüsünden izin kuralını hesaplar."""
    if (state.get("shift") or {}).get("active") is not True:
        return False, "vardiya_kapandi"

    oid = bridge.active_order_id(state)
    emirler = (state.get("stations") or {}).get("orders") or {}
    emir = emirler.get(oid) or {}
    if oid and emir.get("erp_iptal"):
        return False, "erp_iptal"
    if not oid or (emir.get("kesim") or {}).get("durum") != bridge.BASLADI:
        return False, "is_emri_bitti"
    if not _cihaz_guncel(cihaz.get("online", False), cihaz.get("son_durum_zamani"), simdi):
        return False, "baglanti_koptu"
    return True, ""


class GiyotinDinleyici:
    def __init__(self, ortam: RayOrtami):
        self._ortam = ortam
        self._kok = os.getenv("MES_WEB_GIYOTIN_KOK", "sau/iot/giyotin").rstrip("/")
        self._istemci = None
        self._kilit = Lock()
        self._online = False
        self._mqtt_bagli = False
        self._yayin_yetkisi = os.getenv("MES_WEB_GIYOTIN_IZIN", "kapali") == "acik"
        self._izin_dur = Event()
        self._izin_is_parcacigi: Thread | None = None
        # None: henüz yayınlanmadı, boş dizge: kapalı, emir kimliği: açık.
        self._gonderilen_izin: str | None = None
        self._son_izin_yayini: float | None = None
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
        if self._yayin_yetkisi:
            is_parcacigi = Thread(target=self._izin_dongusu, name="giyotin-izin", daemon=True)
            is_parcacigi.start()
            self._izin_is_parcacigi = is_parcacigi

    def durdur(self) -> None:
        self._izin_dur.set()
        if self._izin_is_parcacigi is not None:
            self._izin_is_parcacigi.join()
        if self._istemci is not None:
            try:
                self._istemci.disconnect()
            finally:
                self._istemci.loop_stop()

    def _baglandi(self, istemci, _veri, _bayraklar, sonuc, _ozellikler):
        if sonuc == 0:
            for kanal in _KANALLAR:
                istemci.subscribe(f"{self._kok}/{kanal}")
            with self._kilit:
                self._mqtt_bagli = True
                self._son_izin_yayini = None

    def _koptu(self, _istemci, _veri, _bayraklar, _sonuc, _ozellikler):
        with self._kilit:
            self._mqtt_bagli = False
            self._online = False
            self._son_durum_zamani = None

    def _cihaz_durumu(self) -> dict:
        return {"online": self._online, "son_durum_zamani": self._son_durum_zamani}

    def _izin_dongusu(self) -> None:
        while not self._izin_dur.is_set():
            try:
                self._izin_turu()
            except Exception:
                _LOG.exception("Giyotin izin turu tamamlanamadı")
            self._izin_dur.wait(_IZIN_KONTROL_SANIYE)

    def _izin_turu(self) -> None:
        if not self._yayin_yetkisi:
            return

        state = self._ortam.get_manager().read_state()
        with self._kilit:
            if not self._mqtt_bagli or self._izin_dur.is_set():
                return

            simdi = monotonic()
            onceki = self._gonderilen_izin
            kural, neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
            hedef = bridge.active_order_id(state) if kural else ""
            if onceki is None:
                hedef, neden = "", "mes_yeniden_basladi"
            degisti = hedef != onceki
            if (not degisti and self._son_izin_yayini is not None
                    and simdi - self._son_izin_yayini < _IZIN_TAZELEME_SANIYE):
                return

            yuk = f"IZIN|1|wo={hedef}" if hedef else "IZIN|0"
            if self._istemci.publish(f"{self._kok}/cmd", yuk).rc != 0:
                return
            self._gonderilen_izin = hedef
            self._son_izin_yayini = simdi

        if degisti:
            olay = {"kod": "giyotin_izin_acildi" if hedef else "giyotin_izin_kapandi",
                    "istasyon": "kesim", "order_id": hedef or onceki or bridge.active_order_id(state)}
            if not hedef:
                olay["neden"] = neden
            self._ortam.kayit.kaydet(olay)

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
        elif not retained:
            self._sayaci_guncelle(n, busy)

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

    def _sayaci_guncelle(self, n: int, busy: int) -> None:
        if self._sira_gecerli(n):
            if n >= self._sayilan_n:
                self._sicrama_adayi = None
            if busy == 0:
                for eksik in range(self._sayilan_n + 1, n + 1):
                    self._kesim_kaydet(eksik, "durum")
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
        state = self._ortam.get_manager().read_state()
        with self._kilit:
            simdi = monotonic()
            kural, neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
            return {"bagli": _cihaz_guncel(self._online, self._son_durum_zamani, simdi),
                    "izin": self._mqtt_bagli and bool(self._gonderilen_izin),
                    "kural": kural, "neden": neden if self._yayin_yetkisi else "yayin_yetkisi_yok",
                    "n": self._son.get("n", 0), "boot": self._son.get("boot", ""),
                    **{alan: self._son.get(alan) for alan in _AYARLAR},
                    "son_yanit": self._son_yanit, "son_gorulme": self._son_gorulme}
