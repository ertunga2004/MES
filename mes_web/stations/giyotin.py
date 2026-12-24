"""Giyotin MQTT olaylarını dinler, istasyon kayıtlarına aktarır ve izin kuralını hesaplar."""

from __future__ import annotations

import logging
import os
import re
import socket
from collections import deque
from threading import Condition, Event, Lock, Thread
from time import monotonic
from uuid import uuid4

from ..config import AppConfig
from . import bridge
from .ortam import RayOrtami
from .table import station_by_id

_LOG = logging.getLogger(__name__)
_KANALLAR = ("status", "evt", "heartbeat", "log")
_OLAY_KODLARI = {"BTN": "giyotin_buton", "DOWN": "giyotin_indi"}
_AYARLAR = ("ust", "alt", "hiz")
_DURUM_GECERLILIK_SANIYE = 10
_IZIN_KONTROL_SANIYE = 0.1
_IZIN_TAZELEME_SANIYE = 1.5
_IZIN_KAPANIS_SANIYE = 1.0
_AYAR_KOMUTU = re.compile(r"(?:UST|ALT|HIZ) [0-9]{1,3}|KAYDET|AYAR\?|VARSAYILAN")
_AYAR_YANIT_ON_EKLERI = ("OK|", "ERR|", "AYAR|")
_AYAR_YANIT_SANIYE = 2.0
_AYAR_KARANTINA_SANIYE = 3.0
_AYAR_SONUC_SINIRI = 50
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


_KESIM = station_by_id("kesim")


def izin_hesapla(state: dict | None, cihaz: dict, simdi: float) -> tuple[bool, str]:
    """MES ve cihaz durumunun anlık görüntüsünden izin kuralını hesaplar."""
    if not isinstance(state, dict) or not isinstance(vardiya := state.get("shift"), dict):
        return False, "durum_gecersiz"
    if vardiya.get("active") is not True:
        return False, "vardiya_kapandi"

    istasyonlar = state.get("stations", {})
    emirler = istasyonlar.get("orders", {}) if isinstance(istasyonlar, dict) else None
    if not isinstance(emirler, dict):
        return False, "durum_gecersiz"
    oid = bridge.aktif(state, "kesim")
    emir = emirler.get(oid, {})
    if not isinstance(emir, dict) or not isinstance(kesim := emir.get("kesim", {}), dict):
        return False, "durum_gecersiz"
    if oid and emir.get("erp_iptal"):
        return False, "erp_iptal"
    if not oid or kesim.get("durum") != bridge.BASLADI:
        return False, "is_emri_bitti"
    if not bridge.oturum(state, _KESIM)["tamam"]:  # vardiyayi baska istasyon acmis olabilir
        return False, "kontrol_gerekli"
    if not _cihaz_guncel(cihaz.get("online", False), cihaz.get("son_durum_zamani"), simdi):
        return False, "baglanti_koptu"
    return True, ""


def _mqtt_istemcisi(*, client_id, baglanti_kilidi, baglanti_sifirla):
    from paho.mqtt.client import CallbackAPIVersion, Client

    class OturumIstemcisi(Client):
        def reconnect(self):
            # Paho soketi değiştirirken önceki oturumun komutu yeni sokete yazılamaz.
            with baglanti_kilidi:
                baglanti_sifirla()
                return super().reconnect()

    return OturumIstemcisi(CallbackAPIVersion.VERSION2, client_id=client_id)


class GiyotinKomutHatasi(ValueError):
    pass


class GiyotinDinleyici:
    def __init__(self, ortam: RayOrtami):
        self._ortam = ortam
        self._kok = os.getenv("MES_WEB_GIYOTIN_KOK", "sau/iot/giyotin").rstrip("/")
        self._istemci = None
        self._kilit = Lock()
        self._baglanti_kilidi = Lock()
        self._ayar_acma_kilidi = Lock()
        self._ayar_bekleme = Condition(self._kilit)
        self._ayar_son_tarih: float | None = None
        self._ayar_nesli = 0
        self._ayar_engel_at = 0.0
        self._ayar_yaniti: str | None = None
        self._ayar_sonuclari: dict[str, dict[str, str | None]] = {}
        self._online = False
        self._mqtt_bagli = False
        self._baglanti_nesli = 0
        self._yayin_yetkisi = os.getenv("MES_WEB_GIYOTIN_IZIN", "kapali") == "acik"
        self._izin_dur = Event()
        self._kapanis_yayini_bitti = Event()
        self._bekleyen_izin_olaylari: deque[dict] = deque()
        self._izin_is_parcacigi: Thread | None = None
        # None: henüz yayınlanmadı, boş dizge: kapalı, emir kimliği: açık.
        self._gonderilen_izin: str | None = None
        self._kapama_nedeni: str | None = None
        self._sonraki_izin_yayini = 0.0
        self._son_durum_zamani: float | None = None
        self._canli_izin_busy: tuple[int, int] | None = None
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
        config = AppConfig.from_env()
        kimlik = f"mes-web-giyotin-{socket.gethostname()}-{os.getpid()}"
        self._istemci = _mqtt_istemcisi(client_id=kimlik, baglanti_kilidi=self._baglanti_kilidi,
                                       baglanti_sifirla=self._baglanti_sifirla)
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
        if self._izin_dur.is_set():
            return
        self._izin_dur.set()
        son = monotonic() + _IZIN_KAPANIS_SANIYE
        try:
            self._kapanis_izni(son)
        except Exception:
            _LOG.exception("Giyotin kapanış izni gönderilemedi")
        finally:
            self._kapanis_yayini_bitti.set()
        if self._izin_is_parcacigi is not None:
            self._izin_is_parcacigi.join(timeout=max(0.0, son - monotonic()))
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
                self._baglanti_nesli += 1
                self._mqtt_bagli = True
                self._online = False
                self._son_durum_zamani = None
                self._kapama_nedeni = "mes_yeniden_basladi" if self._gonderilen_izin is None else "baglanti_koptu"

    def _koptu(self, _istemci, _veri, _bayraklar, _sonuc, _ozellikler):
        self._baglanti_sifirla()

    def _baglanti_sifirla(self):
        with self._kilit:
            self._baglanti_nesli += 1
            self._mqtt_bagli = False
            self._online = False
            self._son_durum_zamani = None

    def _cihaz_durumu(self) -> dict:
        return {"online": self._online, "son_durum_zamani": self._son_durum_zamani}

    def _izin_durumu_oku(self) -> dict | None:
        try:
            return self._ortam.get_manager().read_state()
        except Exception:
            return None

    def _izin_dongusu(self) -> None:
        while not self._izin_dur.is_set():
            self._izin_turu()
            with self._kilit:
                kalan = self._sonraki_izin_yayini - monotonic()
            bekleme = min(_IZIN_KONTROL_SANIYE, kalan) if kalan > 0 else _IZIN_KONTROL_SANIYE
            self._izin_dur.wait(bekleme)
        self._kapanis_yayini_bitti.wait(timeout=_IZIN_KAPANIS_SANIYE)
        while self._izin_olayi_kaydet():
            pass

    def _izin_turu(self) -> None:
        if not self._yayin_yetkisi or self._izin_dur.is_set():
            return

        try:
            self._izin_turu_uygula()
        except Exception:
            _LOG.exception("Giyotin izin turu tamamlanamadı, kapama deneniyor")
            with self._kilit:
                nesil = self._baglanti_nesli
                self._kapama_nedeni = self._kapama_nedeni or "durum_gecersiz"
                neden = self._kapama_nedeni
            try:
                self._izin_yayinla(nesil, "", neden, "")
            except Exception:
                _LOG.exception("Giyotin izin kapaması sonraki turda tekrar denenecek")

        self._izin_olayi_kaydet()

    def _izin_turu_uygula(self) -> None:
        state = self._izin_durumu_oku()
        with self._kilit:
            if not self._mqtt_bagli:
                return
            simdi = monotonic()
            kural, neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
            oid = bridge.aktif(state, "kesim") if isinstance(state, dict) else ""
            ayar_bekleniyor = self._ayar_son_tarih is not None
            hedef = oid if kural and self._kapama_nedeni is None and not ayar_bekleniyor else ""
            if ayar_bekleniyor and kural:
                neden = "ayar_bekleniyor"
            if (hedef == self._gonderilen_izin and self._kapama_nedeni is None
                    and simdi < self._sonraki_izin_yayini):
                return
            if not hedef:
                self._kapama_nedeni = self._kapama_nedeni or neden
                neden = self._kapama_nedeni
            nesil = self._baglanti_nesli

        if not hedef:
            self._izin_yayinla(nesil, hedef, neden, oid)
            return

        # Ayar ve açma aynı kilidi kullanır. Kapama bu kilidi beklemez.
        if self._ayar_acma_kilidi.acquire(blocking=False):
            try:
                self._izin_yayinla(nesil, hedef, neden, oid)
            finally:
                self._ayar_acma_kilidi.release()

    def _kapanis_izni(self, son: float) -> None:
        if not self._yayin_yetkisi:
            return
        with self._kilit:
            if not self._mqtt_bagli:
                return
            nesil = self._baglanti_nesli
        self._izin_yayinla(nesil, "", "mes_kapandi", "", kapanis_son=son)

    def _izin_yayinla(self, nesil: int, hedef: str, neden: str, oid: str,
                      *, kapanis_son: float | None = None) -> None:
        # İkinci disk okuması kilit dışında kalır. Durdur, takılan bir okumayı beklemeden kapatabilir.
        state = self._izin_durumu_oku() if hedef else None
        if kapanis_son is None:
            kilit_alindi = self._baglanti_kilidi.acquire(blocking=False)
        else:
            kilit_alindi = self._baglanti_kilidi.acquire(timeout=max(0.0, kapanis_son - monotonic()))
        if not kilit_alindi:
            return
        try:
            with self._kilit:
                if not self._mqtt_bagli or nesil != self._baglanti_nesli:
                    return
                if self._izin_dur.is_set() and kapanis_son is None:
                    return
                simdi = monotonic()
                if kapanis_son is not None and simdi >= kapanis_son:
                    return
                if hedef:
                    kural, guncel_neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
                    if not kural or bridge.aktif(state, "kesim") != hedef or self._kapama_nedeni is not None:
                        self._kapama_nedeni = self._kapama_nedeni or guncel_neden or "is_emri_bitti"
                        hedef, neden = "", self._kapama_nedeni

            yuk = f"IZIN|1|wo={hedef}" if hedef else "IZIN|0"
            yayin = self._istemci.publish(f"{self._kok}/cmd", yuk)
            if yayin.rc != 0:
                return

            with self._kilit:
                onceki = self._gonderilen_izin
                self._gonderilen_izin = hedef
                if hedef != onceki:
                    olay = {"kod": "giyotin_izin_acildi" if hedef else "giyotin_izin_kapandi",
                            "istasyon": "kesim", "order_id": hedef or onceki or oid,
                            "request_id": uuid4().hex}
                    if not hedef:
                        olay["neden"] = neden
                    self._bekleyen_izin_olaylari.append(olay)
                if self._mqtt_bagli and nesil == self._baglanti_nesli:
                    self._sonraki_izin_yayini = simdi + _IZIN_TAZELEME_SANIYE
                    self._kapama_nedeni = None
                    if hedef and not _cihaz_guncel(self._online, self._son_durum_zamani, monotonic()):
                        self._kapama_nedeni = "baglanti_koptu"
        finally:
            self._baglanti_kilidi.release()
        if kapanis_son is not None:
            yayin.wait_for_publish(timeout=max(0.0, kapanis_son - monotonic()))

    def _izin_olayi_kaydet(self) -> bool:
        # Normal turda tek kayıt denenir. Birikmiş olaylar izin yayınını geciktirmez.
        with self._kilit:
            if not self._bekleyen_izin_olaylari:
                return False
            olay = self._bekleyen_izin_olaylari[0]
        try:
            if "ts" not in olay:
                olay["ts"] = self._ortam.now_text()
            self._ortam.kayit.kaydet(olay)
        except Exception:
            _LOG.exception("Giyotin izin olayı kaydedilemedi, sonraki turda tekrar denenecek")
            return False
        with self._kilit:
            self._bekleyen_izin_olaylari.popleft()
        return True

    def ayar_komutu(self, request_id: str, komut: str) -> dict:
        if not self._yayin_yetkisi:
            raise GiyotinKomutHatasi("GIYOTIN_AYAR_KAPALI")
        komut = komut.strip().upper()
        if _AYAR_KOMUTU.fullmatch(komut) is None:
            raise GiyotinKomutHatasi("GECERSIZ_KOMUT")

        with self._kilit:
            if (eski := self._ayar_sonuclari.get(request_id)) is not None:
                return {**eski, "yinelenen": True}
            if self._gonderilen_izin:
                raise GiyotinKomutHatasi("IZIN_ACIK")

        if not self._ayar_acma_kilidi.acquire(blocking=False):
            raise GiyotinKomutHatasi("GIYOTIN_MESGUL")
        try:
            return self._ayar_komutunu_gonder(request_id, komut)
        finally:
            self._ayar_acma_kilidi.release()

    def _ayar_komutunu_gonder(self, request_id: str, komut: str) -> dict:
        # Durum, ayar/açma kilidi altında yeniden okunur. Disk okuması MQTT kapamasını engellemez.
        state = self._izin_durumu_oku()
        if not self._baglanti_kilidi.acquire(blocking=False):
            raise GiyotinKomutHatasi("GIYOTIN_MESGUL")
        try:
            with self._kilit:
                if (eski := self._ayar_sonuclari.get(request_id)) is not None:
                    return {**eski, "yinelenen": True}
                simdi = monotonic()
                if self._ayar_son_tarih is not None or simdi < self._ayar_engel_at:
                    raise GiyotinKomutHatasi("GIYOTIN_MESGUL")
                if not self._mqtt_bagli or self._izin_dur.is_set():
                    raise GiyotinKomutHatasi("GIYOTIN_BAGLI_DEGIL")
                kural, neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
                if kural or self._gonderilen_izin:
                    raise GiyotinKomutHatasi("IZIN_ACIK")
                if neden == "durum_gecersiz":
                    raise GiyotinKomutHatasi("GIYOTIN_DURUM_GECERSIZ")
                if (self._canli_izin_busy is None
                        or not _cihaz_guncel(self._online, self._son_durum_zamani, simdi)):
                    raise GiyotinKomutHatasi("CIHAZ_DURUMU_YOK")
                izin, busy = self._canli_izin_busy
                if izin != 0:
                    raise GiyotinKomutHatasi("IZIN_ACIK")
                if busy != 0:
                    raise GiyotinKomutHatasi("CIHAZ_MESGUL")
                if self._kapama_nedeni is not None:
                    raise GiyotinKomutHatasi("GIYOTIN_MESGUL")
                son = simdi + _AYAR_YANIT_SANIYE
                self._ayar_son_tarih = son
                self._ayar_nesli = self._baglanti_nesli
                self._ayar_yaniti = None

            try:
                if self._istemci.publish(f"{self._kok}/cmd", komut).rc != 0:
                    raise GiyotinKomutHatasi("GIYOTIN_YAYIN_BASARISIZ")
            except Exception as hata:
                with self._kilit:
                    self._ayar_son_tarih = None
                raise GiyotinKomutHatasi("GIYOTIN_YAYIN_BASARISIZ") from hata
        finally:
            self._baglanti_kilidi.release()

        with self._ayar_bekleme:
            self._ayar_bekleme.wait_for(lambda: self._ayar_yaniti is not None, timeout=max(0.0, son - monotonic()))
            yanit = self._ayar_yaniti
            self._ayar_son_tarih = None
            if yanit is None:
                self._ayar_engel_at = monotonic() + _AYAR_KARANTINA_SANIYE
            sonuc = {"durum": "gonderildi" if yanit is None else "yanitlandi", "yanit": yanit}
            self._ayar_sonuclari[request_id] = sonuc
            if len(self._ayar_sonuclari) > _AYAR_SONUC_SINIRI:
                del self._ayar_sonuclari[next(iter(self._ayar_sonuclari))]
            return sonuc.copy()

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
            elif kanal == "log" and yuk.startswith((*_AYAR_YANIT_ON_EKLERI, "BOOT|")):
                with self._ayar_bekleme:
                    self._son_yanit = yuk
                    if (not mesaj.retain and yuk.startswith(_AYAR_YANIT_ON_EKLERI)
                            and self._ayar_son_tarih is not None and monotonic() <= self._ayar_son_tarih
                            and self._ayar_nesli == self._baglanti_nesli and self._ayar_yaniti is None):
                        self._ayar_yaniti = yuk
                        self._ayar_bekleme.notify()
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
        durum = {"izin": izin, "busy": busy, "n": n, "boot": boot}
        ayarlar = {alan: _sayi(alanlar.get(alan, "")) for alan in _AYARLAR}
        son_durum = {**durum, **ayarlar}

        # Ayar kapısı son canlı veriyi sayaç ve disk işlemleri bitmeden görmeli.
        with self._kilit:
            self._son = son_durum
            if yeni_boot:
                self._son_durum_zamani = None
                self._canli_izin_busy = None
            if not retained:
                self._son_gorulme = at
                self._son_durum_zamani = alindi
                self._canli_izin_busy = (izin, busy)

        sim_hat = self._sim_hat_boot(boot)
        if yeni_boot:
            self._boot = boot
            self._sayilan_n = max(0, n - busy) if sim_hat else n
            self._sicrama_adayi = None
            self._ileride_sayilan.clear()
        elif not retained:
            if sim_hat:
                # Sadece bu sayaç için açıkça bildirilen emirle tamamlanmış çevrimi kaydet.
                emir = alanlar.get("wo", "")
                if busy == 0 and emir.strip():
                    self._kesim_kaydet(n, "durum", beklenen_emir=emir)
            else:
                self._sayaci_guncelle(n, busy)

        ek = {"son": son_durum}
        if not retained:
            ek["canli"] = {**durum, "at": at}
        self._durum_kaydet(ek)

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
            if not self._sim_hat_boot(self._boot):
                self._kesim_kaydet(n, "giyotin")
                self._durum_kaydet({})
        elif olay in _OLAY_KODLARI:
            self._ortam.kayit.kaydet({
                "kod": _OLAY_KODLARI[olay], "istasyon": "kesim", "boot": self._boot, "n": n,
                "request_id": f"giyotin-{self._boot}-{n}-{olay}",
            })

    def _sira_gecerli(self, n: int) -> bool:
        return n - self._sayilan_n <= _MAKS_SAYAC_SICRAMASI

    def _sim_hat_boot(self, boot: str) -> bool:
        return self._kok == "sau/iot/sim/giyotin" and boot.startswith("SIMHAT-")

    def _kesim_kaydet(self, n: int, kaynak: str, *, beklenen_emir: str | None = None) -> None:
        if n <= self._sayilan_n or n in self._ileride_sayilan:
            return
        bridge.kesim_kaydi(self._ortam.kayit, request_id=f"giyotin-{self._boot}-{n}-UP",
                           n=n, boot=self._boot, kaynak=kaynak, beklenen_emir=beklenen_emir)
        if beklenen_emir is not None:
            self._sayilan_n = n
            return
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
        state = self._izin_durumu_oku()
        with self._kilit:
            simdi = monotonic()
            kural, neden = izin_hesapla(state, self._cihaz_durumu(), simdi)
            return {"bagli": _cihaz_guncel(self._online, self._son_durum_zamani, simdi),
                    "izin": (self._mqtt_bagli and kural and self._kapama_nedeni is None
                             and not self._izin_dur.is_set()
                             and self._gonderilen_izin == bridge.aktif(state, "kesim")),
                    "kural": kural, "neden": neden if self._yayin_yetkisi else "yayin_yetkisi_yok",
                    "n": self._son.get("n", 0), "boot": self._son.get("boot", ""),
                    **{alan: self._son.get(alan) for alan in _AYARLAR},
                    "son_yanit": self._son_yanit, "son_gorulme": self._son_gorulme}
