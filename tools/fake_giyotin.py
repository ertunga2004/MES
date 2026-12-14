"""B1.8: sahte giyotin (Nano + ESP32 koprusu yerine), yalniz 127.0.0.1 broker.

`<kok>/cmd`'deki `IZIN|1` (or. `IZIN|1|wo=WO-1`, `IZIN 1`) ve `IZIN|0`'a uyar. Ayirici bosluk ya da `|`. Izin `--bekci` saniye
tazelenmezse kendiliginden kapanir (Nano'daki 5 sn bekci). Izin acikken her Enter bir
kesimdir: `<kok>/evt`'e `BTN|n`, `DOWN|n`, `UP|n`. Izin kapaliyken Enter hareket uretmez.
`<kok>/status` (retained) `STATE|izin=|busy=|n=|boot=|ust=|alt=|hiz=`, `<kok>/heartbeat` (retained,
LWT `offline`) `online`.

Ayar komutlari (giyotin-erpnext-tasarim.md 2.2; yanitlar `<kok>/log`'a): `UST <0-180>`, `ALT <0-180>`,
`HIZ <60-600>`, `KAYDET` (sahte EEPROM), `AYAR?`, `VARSAYILAN` (150/0/250, kaydetmez), `STATUS`.
Ayar yalniz izin kapaliyken: aksi `ERR|IZIN_ACIK`. Sinir disi ya da |UST-ALT| < 10: `ERR|ARALIK`.
Bilinmeyen komut: `ERR|KOMUT`. `ARM`/`DISARM` = `IZIN 1`/`IZIN 0`.

Kullanim: python tools/fake_giyotin.py [--kok sau/iot/sim/giyotin --host broker.emqx.io --port 1883] [--port 18883]   (q + Enter: cikis)
Port varsayilani 18883: Demo kipinin brokeri.
"""
from __future__ import annotations

import argparse
import secrets
import sys
import time
from typing import Callable

YEREL_HOSTLAR = {"127.0.0.1", "localhost", "::1"}
SIM_HOST = "broker.emqx.io"
SIM_KOK_ONEKI = "sau/iot/sim/"


def hedef_denetle(host: str, kok: str) -> str:
    """Yerel broker her zaman serbest; SIM icin broker.emqx.io yalniz `sau/iot/sim/...` kokuyle."""
    if host in YEREL_HOSTLAR:
        return host
    if host == SIM_HOST and kok.rstrip("/").startswith(SIM_KOK_ONEKI):
        return host
    raise SystemExit(f"Reddedildi: {host!r}. Yerel broker (127.0.0.1) kullan; {SIM_HOST} yalniz {SIM_KOK_ONEKI}... koku ile.")
VARSAYILAN_AYAR = {"ust": 150, "alt": 0, "hiz": 250}


class SahteGiyotin:
    def __init__(self, kok: str, yayinla: Callable[[str, str, bool], None], bekci_sn: float = 5.0,
                 saat: Callable[[], float] = time.monotonic) -> None:
        self.kok, self.yayinla, self.bekci_sn, self.saat = kok.rstrip("/"), yayinla, bekci_sn, saat
        self.boot, self.n, self.izin, self.son_izin = secrets.token_hex(2).upper(), 0, False, 0.0
        self.ayar, self.kayitli = dict(VARSAYILAN_AYAR), None  # kayitli: sahte EEPROM (None = bos)

    def durum(self) -> None:
        a = self.ayar
        self.yayinla(f"{self.kok}/status", f"STATE|izin={int(self.izin)}|busy=0|n={self.n}|boot={self.boot}"
                     f"|ust={a['ust']}|alt={a['alt']}|hiz={a['hiz']}", True)

    def yanit(self, metin: str) -> None:
        self.yayinla(f"{self.kok}/log", metin, False)

    def komut(self, payload: str) -> None:
        parca = [p for p in payload.strip().upper().replace("|", " ").split() if p]
        if not parca:
            return
        ad, arg = parca[0], parca[1:]
        if parca[0] in ("ARM", "DISARM"):
            ad, arg = "IZIN", ["1" if parca[0] == "ARM" else "0"]
        if ad == "IZIN":
            if arg and arg[0] in ("0", "1"):
                self.izin, self.son_izin = arg[0] == "1", self.saat()
                self.durum()
            else:
                self.yanit("ERR|KOMUT")
        elif ad in ("UST", "ALT", "HIZ"):
            self._ayarla(ad.lower(), arg)
        elif ad == "KAYDET":
            if self.izin:
                return self.yanit("ERR|IZIN_ACIK")
            self.kayitli = dict(self.ayar)
            self.yanit("OK|KAYDET")
        elif ad == "AYAR?":
            a = self.ayar
            kaynak = "eeprom" if self.kayitli == a else "varsayilan" if self.kayitli is None and a == VARSAYILAN_AYAR else "ram"
            self.yanit(f"AYAR|ust={a['ust']}|alt={a['alt']}|hiz={a['hiz']}|kayitli={int(self.kayitli is not None)}|kaynak={kaynak}")
        elif ad == "VARSAYILAN":
            if self.izin:
                return self.yanit("ERR|IZIN_ACIK")
            self.ayar = dict(VARSAYILAN_AYAR)
            self.yanit("OK|VARSAYILAN")
        elif ad == "STATUS":
            self.durum()
        else:
            self.yanit("ERR|KOMUT")

    def _ayarla(self, alan: str, arg: list[str]) -> None:
        if self.izin:
            return self.yanit("ERR|IZIN_ACIK")
        if not arg or not arg[0].isdigit():
            return self.yanit("ERR|ARALIK")
        deger = int(arg[0])
        yeni = dict(self.ayar, **{alan: deger})
        aralik_ok = (60 <= deger <= 600) if alan == "hiz" else (0 <= deger <= 180)
        if not aralik_ok or abs(yeni["ust"] - yeni["alt"]) < 10:
            return self.yanit("ERR|ARALIK")
        self.ayar = yeni
        self.yanit(f"OK|{alan.upper()}={deger}")

    def bekci(self) -> None:
        if self.izin and self.bekci_sn > 0 and self.saat() - self.son_izin > self.bekci_sn:
            self.izin = False
            self.durum()

    def kes(self) -> bool:
        self.bekci()
        if not self.izin:
            return False
        self.n += 1
        for olay in ("BTN", "DOWN", "UP"):
            self.yayinla(f"{self.kok}/evt", f"{olay}|{self.n}", False)
        self.durum()
        return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="sahte giyotin")
    ap.add_argument("--kok", default="sau/iot/giyotin")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18883, help="Demo kipiyle ayni (Start-MesKip.ps1)")
    ap.add_argument("--bekci", type=float, default=5.0, help="izin tazelenmezse kapanma suresi (sn); 0 = kapali")
    args = ap.parse_args(argv)
    hedef_denetle(args.host, args.kok)
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-giyotin-{secrets.token_hex(3)}")
    kok = args.kok.rstrip("/")
    cihaz = SahteGiyotin(kok, lambda konu, yuk, kalici: client.publish(konu, yuk, qos=0, retain=kalici), args.bekci)
    client.will_set(f"{kok}/heartbeat", "offline", retain=True)
    client.on_connect = lambda c, u, f, rc, p=None: (c.subscribe(f"{kok}/cmd"), c.publish(f"{kok}/heartbeat", "online", retain=True), cihaz.durum())
    client.on_message = lambda c, u, m: cihaz.komut(m.payload.decode("utf-8", "replace"))
    client.connect(args.host, args.port, 30)
    client.loop_start()
    print(f"sahte giyotin boot={cihaz.boot} kok={kok}. Enter = kesim, q = cikis.")
    for satir in sys.stdin:
        if satir.strip().lower() == "q":
            break
        print(f"kesim n={cihaz.n}" if cihaz.kes() else "izin KAPALI: kesim yok")
    client.publish(f"{kok}/heartbeat", "offline", retain=True).wait_for_publish(5)
    client.loop_stop()
    client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
