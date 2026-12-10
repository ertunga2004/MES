"""B1.8: sahte Mega. Hat olmadan konveyor urunu uretir (yalniz 127.0.0.1 broker).

Cumleler uydurulmaz: B1.3 altin fixture'indaki (`tests/fixtures/mega_golden.jsonl`) ilk
ENQ -> RELEASED -> PICKPLACE_DONE uclusu sablon alinir; yalniz ITEM_ID, MEASURE_ID ve
COLOR degisir. ESP32'nin ekledigi SRC_MS / BRIDGE_* alanlari atilir.

Kullanim (repo kokunden):
  python tools/fake_mega.py --renkler KIRMIZI,KIRMIZI,MAVI --ilk-id 1000
  python tools/fake_mega.py --renkler SARI --kuru            # yalniz listeler
  python tools/fake_mega.py --kok sim/mega/konveyor ...       # SIM kipi

Yayin konusu `<kok>/logs`. Varsayilan kok Demo MES'in dinledigi `sau/iot/mega/konveyor`;
broker yalniz 127.0.0.1 olabilir (gercek hat broker'ina yazmaz). Port varsayilani 18883 (Demo kipi).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "mega_golden.jsonl"
YEREL_HOSTLAR = {"127.0.0.1", "localhost", "::1"}
RENKLER = ("KIRMIZI", "SARI", "MAVI")
_ESP32_ALANLARI = re.compile(r"\|(SRC_MS|BRIDGE_SEQ|BRIDGE_RX_MS)=[^|]*")


def sablonlar(fixture: Path = FIXTURE_PATH) -> tuple[str, str, str]:
    """Fixture'daki ilk urunun ENQ, RELEASED, PICKPLACE_DONE satirlari."""
    satirlar = [json.loads(s).get("payload", "") for s in fixture.read_text(encoding="utf-8").splitlines() if s.strip()]
    enq = next(p for p in satirlar if "QUEUE=ENQ" in p)
    item = re.search(r"ITEM_ID=(\d+)", enq).group(1)
    rel = next(p for p in satirlar if "EVENT=RELEASED" in p and f"ITEM_ID={item}|" in p)
    done = next(p for p in satirlar if "EVENT=PICKPLACE_DONE" in p and f"ITEM_ID={item}|" in p)
    return tuple(_ESP32_ALANLARI.sub("", p) for p in (enq, rel, done))  # type: ignore[return-value]


def uret(renkler: list[str], ilk_id: int, fixture: Path = FIXTURE_PATH) -> list[str]:
    """Her renk icin 3 cumle: ENQ, RELEASED, PICKPLACE_DONE."""
    cikti: list[str] = []
    for sira, renk in enumerate(renkler):
        renk = renk.strip().upper()
        if renk not in RENKLER:
            raise ValueError(f"bilinmeyen renk {renk!r}; gecerli: {', '.join(RENKLER)}")
        kimlik = ilk_id + sira
        for sablon in sablonlar(fixture):
            satir = re.sub(r"ITEM_ID=\d+", f"ITEM_ID={kimlik}", sablon)
            satir = re.sub(r"MEASURE_ID=\d+", f"MEASURE_ID={kimlik}", satir)
            cikti.append(re.sub(r"COLOR=[A-Z]+", f"COLOR={renk}", satir))
    return cikti


def yerel_host(host: str) -> str:
    if host not in YEREL_HOSTLAR:
        raise SystemExit(f"Yalniz yerel broker: {host!r} reddedildi (127.0.0.1 kullan).")
    return host


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--renkler", required=True, help="virgulle: KIRMIZI,SARI,MAVI")
    ap.add_argument("--ilk-id", type=int, default=1000, help="ilk ITEM_ID (her kosuda farkli verin)")
    ap.add_argument("--kok", default="sau/iot/mega/konveyor")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18883, help="Demo kipiyle ayni (Start-MesKip.ps1)")
    ap.add_argument("--aralik", type=float, default=0.5, help="cumleler arasi saniye")
    ap.add_argument("--kuru", action="store_true", help="yayinlamadan listele")
    args = ap.parse_args(argv)
    host = yerel_host(args.host)
    satirlar = uret([r for r in args.renkler.split(",") if r.strip()], args.ilk_id)
    konu = f"{args.kok.rstrip('/')}/logs"
    if args.kuru:
        for satir in satirlar:
            print(f"{konu} {satir}")
        return 0
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-mega-{int(time.time())}")
    client.connect(host, args.port, 30)
    client.loop_start()
    for satir in satirlar:
        client.publish(konu, satir, qos=0).wait_for_publish(5)
        print(f"{konu} {satir}")
        time.sleep(args.aralik)
    client.loop_stop()
    client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
