"""B1.8: sahte giyotin (Nano + ESP32 koprusu yerine), yalniz 127.0.0.1 broker.

`<kok>/cmd`'deki `IZIN|1` (or. `IZIN|1|wo=WO-1`) ve `IZIN|0`'a uyar. Izin `--bekci` saniye
tazelenmezse kendiliginden kapanir (Nano'daki 5 sn bekci). Izin acikken her Enter bir
kesimdir: `<kok>/evt`'e `BTN|n`, `DOWN|n`, `UP|n`. Izin kapaliyken Enter hareket uretmez.
`<kok>/status` (retained) `STATE|izin=|busy=|n=|boot=`, `<kok>/heartbeat` (retained,
LWT `offline`) `online`.

Kullanim: python tools/fake_giyotin.py [--kok sim/giyotin] [--port 18883]   (q + Enter: cikis)
Port varsayilani 18883: Demo kipinin brokeri.
"""
from __future__ import annotations

import argparse
import secrets
import sys
import time
from typing import Callable

YEREL_HOSTLAR = {"127.0.0.1", "localhost", "::1"}


class SahteGiyotin:
    def __init__(self, kok: str, yayinla: Callable[[str, str, bool], None], bekci_sn: float = 5.0,
                 saat: Callable[[], float] = time.monotonic) -> None:
        self.kok, self.yayinla, self.bekci_sn, self.saat = kok.rstrip("/"), yayinla, bekci_sn, saat
        self.boot, self.n, self.izin, self.son_izin = secrets.token_hex(2).upper(), 0, False, 0.0

    def durum(self) -> None:
        self.yayinla(f"{self.kok}/status", f"STATE|izin={int(self.izin)}|busy=0|n={self.n}|boot={self.boot}", True)

    def komut(self, payload: str) -> None:
        parca = payload.strip().split("|")
        if parca[0] == "IZIN" and len(parca) > 1 and parca[1] in ("0", "1"):
            self.izin, self.son_izin = parca[1] == "1", self.saat()
            self.durum()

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
    if args.host not in YEREL_HOSTLAR:
        raise SystemExit(f"Yalniz yerel broker: {args.host!r} reddedildi (127.0.0.1 kullan).")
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
