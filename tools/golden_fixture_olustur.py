"""B1.3 / T4: altin tekrar oynatma fixture'ini ve beklenen ciktiyi uretir.

Kullanim (repo kokunden):
  python tools/golden_fixture_olustur.py fixture <gunluk.xlsx>
      Gunluk Excel'in `99_Raw_Logs` sayfasindan yalniz `sau/iot/mega/konveyor/logs`
      konusundaki `MEGA|` / `ESP32|` satirlarini `tests/fixtures/mega_golden.jsonl`'a yazar.
      Kiosk, tablet, sistem satirlari (operator adi tasiyabilir) alinmaz.
      Kaynak dosya yalniz okunur (openpyxl read_only). Gercek `logs/` yerine bir kopyasini verin.
  python tools/golden_fixture_olustur.py beklenen
      Fixture'i bugunku koddan gecirip `tests/fixtures/golden_expected.json`'u yeniden yazar.
      Bunu yalniz Atolye, gerekceli ayri commit ile yapar (sozlesme degisikligi).
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures"
FIXTURE_PATH = FIXTURE_DIR / "mega_golden.jsonl"
EXPECTED_PATH = FIXTURE_DIR / "golden_expected.json"
LOGS_TOPIC = "sau/iot/mega/konveyor/logs"


def fixture_yaz(kaynak: Path) -> int:
    import openpyxl

    md5 = hashlib.md5(kaynak.read_bytes()).hexdigest()
    workbook = openpyxl.load_workbook(kaynak, read_only=True)
    try:
        rows = list(workbook["99_Raw_Logs"].iter_rows(values_only=True))
    finally:
        workbook.close()
    header = rows[0]
    kayitlar = []
    for row in rows[1:]:
        data = dict(zip(header, row))
        payload = str(data.get("raw_payload") or "")
        if str(data.get("source_topic") or "") != LOGS_TOPIC:
            continue
        if not payload.startswith(("MEGA|", "ESP32|")):
            continue
        kayitlar.append({"logged_at": str(data.get("logged_at") or ""), "topic": LOGS_TOPIC, "payload": payload})
    meta = {
        "meta": {
            "kaynak_dosya": kaynak.name,
            "kaynak_sayfa": "99_Raw_Logs",
            "kaynak_md5": md5,
            "filtre": f"source_topic == {LOGS_TOPIC} ve raw_payload MEGA| veya ESP32| ile baslar",
            "satir_sayisi": len(kayitlar),
            "not": "Yalniz Mega/ESP32 hat satirlari; kisisel veri yok. Uretim: tools/golden_fixture_olustur.py",
        }
    }
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    with FIXTURE_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(meta, ensure_ascii=False) + "\n")
        for sira, kayit in enumerate(kayitlar, start=1):
            handle.write(json.dumps({"seq": sira, **kayit}, ensure_ascii=False) + "\n")
    return len(kayitlar)


def beklenen_yaz() -> None:
    sys.path.insert(0, str(REPO_ROOT / "tests"))
    sys.path.insert(0, str(REPO_ROOT))
    import test_golden_replay  # noqa: E402  (ortam_izolasyonu'nu da yukler)

    sonuc = test_golden_replay.golden_replay()
    EXPECTED_PATH.write_text(json.dumps(sonuc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "fixture":
        print(f"{fixture_yaz(Path(argv[1]))} satir -> {FIXTURE_PATH}")
        return 0
    if len(argv) == 1 and argv[0] == "beklenen":
        beklenen_yaz()
        print(f"-> {EXPECTED_PATH}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
