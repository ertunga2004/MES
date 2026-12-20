"""AnyLogic live-state.json karelerini SİM MES'e aktar."""

from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path
from random import randrange
from time import monotonic, sleep
from uuid import uuid4

import httpx
import paho.mqtt.client as mqtt

if __package__:
    from . import sim_oynat as sim
else:
    import sim_oynat as sim


RENK = {"kirmizi": "KIRMIZI", "mavi": "MAVI", "sari": "SARI"}
GIYOTIN_CMD = f"{sim.SIM_GIYOTIN}/cmd"
IZIN_SURESI = 5


class Hat:
    def __init__(self, gonder, *, saat=monotonic):
        self.gonder = gonder
        self.saat = saat
        self.run_id = None
        self.kare_no = self.olay_no = 0
        self.sim_zamani = 0.0
        self.mega_no = randrange(1_000_000, 1_000_000_000)
        self.bekleyen = {}
        self.boot = f"SIMHAT-{uuid4().hex}"
        self.n = 0
        self.kesen = None
        self.kesim_emri = ""
        self.izin = (0.0, "")
        self.son_nabiz = -float("inf")

    def komut(self, _client, _userdata, mesaj):
        if mesaj.retain or mesaj.topic != GIYOTIN_CMD:
            return
        parcalar = mesaj.payload.decode("utf-8", "replace").split("|")
        if parcalar == ["IZIN", "0"]:
            self.izin = (0.0, "")
        elif parcalar[:2] == ["IZIN", "1"]:
            emir = parcalar[2][3:] if len(parcalar) == 3 and parcalar[2].startswith("wo=") else ""
            self.izin = (self.saat() + IZIN_SURESI, emir) if emir.strip() else (0.0, "")

    def izinli_emir(self):
        son, emir = self.izin
        return emir if self.saat() < son else ""

    def durum(self):
        izin = int(bool(self.izinli_emir()))
        busy = int(self.kesen is not None)
        # Tazelenen iznin emri değişse bile bu sayaç başlangıç emrine aittir.
        self.gonder(f"{sim.SIM_GIYOTIN}/status",
                    f"STATE|izin={izin}|busy={busy}|n={self.n}|boot={self.boot}|wo={self.kesim_emri}")

    def nabiz(self):
        if self.saat() - self.son_nabiz >= 1:
            self.gonder(sim.SIM_HEARTBEAT, "online")
            self.gonder(f"{sim.SIM_GIYOTIN}/heartbeat", "online")
            self.durum()
            self.son_nabiz = self.saat()

    def olay(self, mesaj):
        olay, kutu, renk, _ = mesaj.split(";", 3)
        if olay == "KAMERA_BITIS":
            if kutu in self.bekleyen:
                raise ValueError(f"Kamera olayı yinelendi: {kutu}")
            self.mega_no += 1
            self.bekleyen[kutu] = (self.mega_no, RENK[renk])
            self.gonder(sim.SIM_LOGS, f"MEGA|AUTO|QUEUE=ENQ|ITEM_ID={self.mega_no}|MEASURE_ID={self.mega_no}"
                        f"|COLOR={RENK[renk]}|DECISION_SOURCE=CORE_STABLE|REVIEW=0")
        elif olay == "ROBOT_BIRAKTI":
            if kutu not in self.bekleyen:
                raise ValueError(f"Kamera olayı eksik: {kutu}")
            numara, olculen_renk = self.bekleyen.pop(kutu)
            self.gonder(sim.SIM_LOGS, f"MEGA|ROBOT|EVENT=RELEASED|ITEM_ID={numara}|MEASURE_ID={numara}|TRIGGER=TIMER")
            self.gonder(sim.SIM_LOGS, f"MEGA|AUTO|STATE=WAIT_ARM|EVENT=PICKPLACE_DONE|ITEM_ID={numara}"
                        f"|MEASURE_ID={numara}|COLOR={olculen_renk}|DECISION_SOURCE=CORE_STABLE|REVIEW=0")
            return
        elif olay == "KESIM_BASLADI":
            emir = self.izinli_emir()
            if emir and self.kesen is None:
                self.kesen = kutu
                self.kesim_emri = emir
                self.n += 1
                self.gonder(f"{sim.SIM_GIYOTIN}/evt", f"BTN|{self.n}")
                self.gonder(f"{sim.SIM_GIYOTIN}/evt", f"DOWN|{self.n}")
                self.durum()
            return
        elif olay == "KESIM_BITTI":
            if kutu == self.kesen:
                self.gonder(f"{sim.SIM_GIYOTIN}/evt", f"UP|{self.n}")
                self.kesen = None
                self.durum()

    def kare(self, kare):
        if kare["type"] != "anylogic-state" or kare["schemaVersion"] != 1 or not kare["runId"]:
            raise ValueError("AnyLogic kare biçimi desteklenmiyor.")
        if self.run_id is not None and kare["runId"] != self.run_id:
            raise ValueError("AnyLogic koşusu değişti. Yeni koşu için aracı yeniden açın.")
        self.run_id = kare["runId"]
        if kare["seq"] <= self.kare_no:
            return
        if not isfinite(kare["simTime"]) or kare["simTime"] < self.sim_zamani:
            raise ValueError("AnyLogic kare zamanı geçersiz.")
        yeni = [olay for olay in kare["events"] if olay["seq"] > self.olay_no]
        for beklenen, olay in enumerate(yeni, self.olay_no + 1):
            if olay["seq"] != beklenen:
                raise ValueError(f"AnyLogic olay aralığı eksik. Beklenen olay {beklenen}.")
            ad, kutu, renk, _ = olay["message"].split(";", 3)
            if ad in ("KAMERA_BITIS", "ROBOT_BIRAKTI", "KESIM_BASLADI", "KESIM_BITTI") and not kutu:
                raise ValueError(f"Kutu kimliği eksik: {ad}")
            if ad == "KAMERA_BITIS" and renk not in RENK:
                raise ValueError(f"AnyLogic rengi desteklenmiyor: {renk}")
        for olay in yeni:
            self.olay(olay["message"])
            self.olay_no = olay["seq"]
        self.kare_no = kare["seq"]
        self.sim_zamani = kare["simTime"]


def oku(yol):
    return json.loads(yol.read_text(encoding="utf-8"))


def oynat(hat, kareler, hiz):
    baslangic = monotonic()
    ilk_zaman = kareler[0]["simTime"]
    for kare in kareler:
        hedef = baslangic + (kare["simTime"] - ilk_zaman) / hiz
        while monotonic() < hedef:
            hat.nabiz()
            sleep(max(0, min(0.2, hedef - monotonic())))
        hat.nabiz()
        hat.kare(kare)


def takip(hat, yol):
    while True:
        hat.nabiz()
        if yol.is_file():
            hat.kare(oku(yol))
        sleep(0.2)


def canli(yol, kareler, hiz, emir_id):
    istemci = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    hat = Hat(lambda konu, yuk: sim.yayinla(istemci, konu, yuk))
    istemci.on_message = hat.komut
    istemci.will_set(f"{sim.SIM_GIYOTIN}/heartbeat", "offline", qos=1)
    with sim.mqtt_oturumu(istemci):
        with httpx.Client(base_url=sim.SIM_HTTP, trust_env=False, timeout=8) as http:
            if emir_id:
                sim.sim_hazirla(http, emir_id, neden="B4.6 SİM AnyLogic")
            else:
                sim.sim_denetle(http)
        sonuc, _ = istemci.subscribe(GIYOTIN_CMD, qos=1)
        if sonuc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("SİM giyotin izni dinlenemiyor.")
        try:
            if kareler is None:
                takip(hat, yol)
            else:
                oynat(hat, kareler, hiz)
        finally:
            if istemci.is_connected():
                hat.gonder(f"{sim.SIM_GIYOTIN}/heartbeat", "offline")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dosya", type=Path, help="AnyLogic JSON karesi veya kayıtlı kare dizisi")
    parser.add_argument("--izle", action="store_true", help="AnyLogic'in güncellediği tek kare dosyasını izle")
    parser.add_argument("--kuru", action="store_true", help="çevrimi izin açık varsayımıyla ağsız önizle")
    parser.add_argument("--hiz", type=float, default=1, help="kayıtlı karelerin oynatma hız çarpanı")
    parser.add_argument("--hazirla", metavar="EMIR_ID", help="SİM vardiyasını aç ve SİM'de yüklü emri başlat")
    args = parser.parse_args(argv)
    if not isfinite(args.hiz) or args.hiz <= 0:
        parser.error("--hiz sonlu ve pozitif olmalı.")
    if args.izle and (args.kuru or args.hiz != 1):
        parser.error("--izle ile --kuru veya --hiz kullanılamaz.")
    try:
        kareler = None
        if not args.izle:
            veri = oku(args.dosya)
            kareler = veri if isinstance(veri, list) else [veri]
            if not kareler:
                raise ValueError("Kare dizisi boş.")
            # Dosyanın sonundaki bir biçim hatası yüzünden yarım bir emir bırakma.
            kontrol = Hat(print if args.kuru else lambda *_: None)
            kontrol.izin = (float("inf"), "ONIZLEME")
            onceki = kareler[0]["simTime"]
            for kare in kareler:
                if (kare["simTime"] - onceki) / args.hiz > sim.MAKS_KAYIT_ARALIGI:
                    raise ValueError("İki kare arasındaki bekleme bir saati aşıyor. --hiz değerini artırın.")
                kontrol.kare(kare)
                onceki = kare["simTime"]
        if not args.kuru:
            canli(args.dosya, kareler, args.hiz, args.hazirla)
        return 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, httpx.HTTPError) as hata:
        parser.exit(1, f"SİM hat aktarımı durdu: {hata}\n")
    except KeyboardInterrupt:
        parser.exit(130, "SİM hat aktarımı kesildi.\n")


if __name__ == "__main__":
    raise SystemExit(main())
