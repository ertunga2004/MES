"""Geçmiş bir MES Excel kopyasındaki konveyör kayıtlarını SİM'e oynat.

Önce "Baslaticilar/MES Web.command" sim veya "Baslaticilar\\MES Web.cmd" sim ile SİM'i aç.
Önizleme: python tools/sim_oynat.py gun-kopyasi.xlsx --hiz 10 --kuru
Oynatma:  python tools/sim_oynat.py gun-kopyasi.xlsx --hiz 10 --hazirla EMIR-ID

--hazirla, SİM'e önceden yüklenmiş emri seçer ve gerekirse vardiyayı açar.
Vardiyayı araç açtığında SİM durumunda bir sim-oynat-<uuid> cihaz kaydı oluşur.

Yol denetiminin sınırı: SİM Excel'ine eklenmiş sabit bağlantıları (hard link)
ve FERP örnek dizininin içindeki sembolik bağlantılı dosyaları denetlemez.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4
from zipfile import BadZipFile

import httpx
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
import paho.mqtt.client as mqtt


KAYNAK_LOGS = "sau/iot/mega/konveyor/logs"
SIM_LOGS = "sau/iot/sim/mega/konveyor/logs"
SIM_HEARTBEAT = "sau/iot/sim/mega/konveyor/heartbeat"
SIM_GIYOTIN = "sau/iot/sim/giyotin"
SIM_YAYIN_KONULARI = (
    SIM_LOGS, SIM_HEARTBEAT, f"{SIM_GIYOTIN}/evt", f"{SIM_GIYOTIN}/status", f"{SIM_GIYOTIN}/heartbeat",
)
SIM_BROKER = "broker.emqx.io"
SIM_HTTP = "http://127.0.0.1:8090"
MODUL = "/api/modules/konveyor_main"
KIOSK = f"{MODUL}/kiosk"
CIHAZ = "kiosk-test-1"
SAYFA = "99_Raw_Logs"
MQTT_BAGLANTI_ZAMAN_ASIMI = 8
MQTT_YAYIN_ZAMAN_ASIMI = 4
MAKS_KAYIT_ARALIGI = 3600


@dataclass(frozen=True)
class Kayit:
    zaman: datetime
    yuk: str


def excel_oku(dosya: Path) -> list[Kayit]:
    dosya = dosya.resolve()
    if any(parca.casefold() == "logs" for parca in dosya.parts[:-1]):
        raise ValueError("Excel'in logs dışında bulunan bir kopyasını verin.")
    kitap = load_workbook(dosya, read_only=True, data_only=True)
    try:
        if SAYFA not in kitap.sheetnames:
            raise ValueError(f"Excel'de {SAYFA} sayfası yok.")
        satirlar = kitap[SAYFA].values
        baslik = next(satirlar, ())
        zorunlu = ("source_code", "source_topic", "raw_payload", "logged_at")
        eksik = [sutun for sutun in zorunlu if sutun not in baslik]
        if eksik:
            raise ValueError(f"{SAYFA} sütunları eksik: {', '.join(eksik)}")

        kayitlar = []
        for numara, satir in enumerate(satirlar, start=2):
            alanlar = dict(zip(baslik, satir))
            if alanlar.get("source_code") != "mega":
                continue
            if alanlar.get("source_topic") != KAYNAK_LOGS:
                raise ValueError(f"{SAYFA} {numara}. satır: Mega logs dışında bir konu var.")
            yuk = alanlar.get("raw_payload")
            if not isinstance(yuk, str) or not yuk.strip():
                raise ValueError(f"{SAYFA} {numara}. satır: raw_payload boş veya metin değil.")
            zaman = alanlar.get("logged_at")
            if not isinstance(zaman, datetime):
                try:
                    zaman = datetime.fromisoformat(str(zaman))
                except ValueError as hata:
                    raise ValueError(f"{SAYFA} {numara}. satır: geçersiz logged_at.") from hata
            kayitlar.append(Kayit(zaman.astimezone(), yuk))

        if not kayitlar:
            raise ValueError(f"{SAYFA} sayfasında oynatılabilir Mega kaydı yok.")
        return kayitlar
    finally:
        kitap.close()


def yayinla(istemci: mqtt.Client, konu: str, yuk: str) -> None:
    if konu not in SIM_YAYIN_KONULARI:
        raise ValueError(f"SİM yayın konusuna izin verilmiyor: {konu}")
    iletim = istemci.publish(konu, yuk, qos=1, retain=False)
    iletim.wait_for_publish(timeout=MQTT_YAYIN_ZAMAN_ASIMI)
    if not iletim.is_published():
        raise RuntimeError(f"Broker yayın onayı vermedi: {konu}")


def oynatma_plani(kayitlar: Sequence[Kayit], hiz: float) -> list[tuple[float, Kayit]]:
    kaynak_baslangici = kayitlar[0].zaman
    plan = []
    onceki = 0.0
    for kayit in kayitlar:
        saniye = (kayit.zaman - kaynak_baslangici).total_seconds()
        hedef = max(onceki, saniye / hiz)
        if hedef - onceki > MAKS_KAYIT_ARALIGI:
            raise ValueError("İki kayıt arasındaki oynatma beklemesi bir saati aşıyor. --hiz değerini artırın.")
        plan.append((hedef, kayit))
        onceki = hedef
    return plan


def zamanli_oynat(
    plan: Sequence[tuple[float, Kayit]],
    gonder: Callable[[str, str], None],
    *,
    saat: Callable[[], float] = monotonic,
    bekle: Callable[[float], None] = sleep,
) -> None:
    baslangic = saat()
    kalp_zamani = baslangic
    for saniye, kayit in plan:
        hedef = baslangic + saniye
        while kalp_zamani <= max(hedef, saat()):
            bekle(max(0, kalp_zamani - saat()))
            kalp_zamani = saat() + 5
            gonder(SIM_HEARTBEAT, "online")
            if saat() >= hedef:
                break
        bekle(max(0, hedef - saat()))
        gonder(SIM_LOGS, kayit.yuk)


def sim_denetle(istemci: httpx.Client) -> None:
    kip = istemci.get("/api/v2/kip", params={"ayrim": "true"}).raise_for_status().json()
    if kip.get("kip") != "sim":
        raise ValueError("8090'daki MES, SİM kipinde değil.")
    if kip.get("veri_ayrik") is not True:
        raise ValueError("SİM'in yazma yolları logs/sim altında doğrulanamadı. MES'i bu sürümden, başlatıcının sim kipiyle açın.")
    panel = istemci.get(f"{MODUL}/dashboard").raise_for_status().json()
    izin = panel.get("command_permissions", {})
    beklenen_konu = SIM_LOGS.removesuffix("/logs") + "/cmd"
    if izin.get("transport_topic") != beklenen_konu or izin.get("mode") != "read_only":
        raise ValueError("SİM konveyör ayarları uyuşmuyor. MES'i başlatıcının sim kipiyle açın.")
    if not panel.get("connection", {}).get("mqtt", {}).get("connected"):
        raise ValueError("SİM'in MQTT bağlantısı hazır değil.")


def sim_hazirla(
    istemci: httpx.Client, emir_id: str, *, neden: str = "B4.5 SİM geçmiş kayıt oynatma"
) -> None:
    sim_denetle(istemci)

    cihaz = CIHAZ

    def kiosk_post(uc, **alanlar):
        return istemci.post(f"{KIOSK}/{uc}", json={"device_id": cihaz, **alanlar}).raise_for_status()

    kiosk = istemci.get(f"{KIOSK}/bootstrap?device_id={CIHAZ}").raise_for_status().json()
    emirler = kiosk["work_orders"]
    aktif = emirler.get("active_order")
    if aktif and (aktif["order_id"] != emir_id or aktif["status"] != "active"):
        raise ValueError(f"SİM kioskunda etkin veya onay bekleyen bir emir var: {aktif['order_id']}")
    if not aktif and not any(emir["order_id"] == emir_id for emir in emirler["queue"]):
        raise ValueError(f"SİM kuyruğunda iş emri bulunamadı: {emir_id}")

    durum = kiosk["operational_state"]
    if durum == "idle_ready":
        # Kiosk aynı anda başka bir açılış başladıysa var olan oturumu döndürür.
        cihaz = f"sim-oynat-{uuid4().hex}"
        oturum = kiosk_post("shift/start").json()["session"]
        if oturum.get("deviceId") != cihaz:
            raise ValueError("SİM açılış oturumunu başka bir cihaz başlattı. Kontrol listesini kiosktan tamamlayın.")
        kiosk_post(
            "maintenance/complete",
            phase="opening",
            completed_steps=[
                {"step_code": adim["stepCode"], "completed": True} for adim in oturum["steps"]
            ],
        )
    elif durum == "opening_checklist":
        raise ValueError("SİM kioskunda mevcut bir açılış kontrol listesi var. Kiosktan tamamlayıp yeniden deneyin.")
    elif durum != "shift_active_running":
        raise ValueError(f"SİM kioskunda emir başlatılamıyor: {durum}")
    if aktif:
        return

    try:
        cevap = kiosk_post(
            "work-orders/start", order_id=emir_id, transition_reason=neden
        ).json()
        if cevap.get("order_id") != emir_id:
            raise ValueError("Kiosk seçilen emri onaylamadı.")
    except (ValueError, httpx.HTTPError) as hata:
        raise RuntimeError(
            f"{emir_id} başlatılamadı. SİM vardiyası açık kaldı; kiosk durumunu kontrol edin. ({hata})"
        ) from hata


@contextmanager
def mqtt_oturumu(istemci: mqtt.Client):
    baglanti_bitti = Event()
    neden = None

    def baglandi(_istemci, _veri, _bayraklar, kod, _ozellikler):
        nonlocal neden
        neden = kod
        baglanti_bitti.set()

    istemci.on_connect = baglandi
    try:
        istemci.connect(SIM_BROKER, 1883)
        if istemci.loop_start() != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("SİM MQTT yayın döngüsü başlatılamadı.")
        if not baglanti_bitti.wait(MQTT_BAGLANTI_ZAMAN_ASIMI) or neden.is_failure:
            raise RuntimeError(f"SİM broker bağlantısı kurulamadı: {neden or 'zaman aşımı'}")
        yield
    finally:
        try:
            istemci.disconnect()
        finally:
            istemci.loop_stop()


def canli_oynat(plan: Sequence[tuple[float, Kayit]], emir_id: str | None) -> None:
    istemci = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    with mqtt_oturumu(istemci):
        with httpx.Client(base_url=SIM_HTTP, trust_env=False, follow_redirects=False, timeout=8) as http:
            if emir_id is None:
                sim_denetle(http)
            else:
                sim_hazirla(http, emir_id)
        zamanli_oynat(plan, lambda konu, yuk: yayinla(istemci, konu, yuk))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("excel", type=Path, help="logs dışında bulunan Excel kopyası")
    parser.add_argument("--hiz", type=float, default=1, help="oynatma hız çarpanı (varsayılan: 1)")
    parser.add_argument("--kuru", action="store_true", help="kayıtları yayınlamadan listele")
    parser.add_argument("--hazirla", metavar="EMIR_ID", help="SİM vardiyasını aç ve kuyruktaki emri başlat")
    args = parser.parse_args(argv)
    if not isfinite(args.hiz) or args.hiz <= 0:
        parser.error("--hiz sonlu ve pozitif olmalı.")
    try:
        kayitlar = excel_oku(args.excel)
        plan = oynatma_plani(kayitlar, args.hiz)
        if args.kuru:
            for kayit in kayitlar:
                print(f"{kayit.zaman.isoformat()} {SIM_LOGS} {kayit.yuk}")
        else:
            canli_oynat(plan, args.hazirla)
        print(f"{len(kayitlar)} Mega kaydı {'listelendi' if args.kuru else 'SİM’e gönderildi'}.")
        return 0
    except (OSError, ValueError, RuntimeError, BadZipFile, InvalidFileException, httpx.HTTPError) as hata:
        parser.exit(1, f"SİM oynatma durdu: {hata}\n")
    except KeyboardInterrupt:
        parser.exit(130, "SİM oynatma kesildi.\n")


if __name__ == "__main__":
    raise SystemExit(main())
