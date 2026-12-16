"""Kilit denetimi (F1.3): degisen dosyalarda kilitli dosya var mi?

Kullanim (repo kokunden):  python tools/kilit_denetimi.py [--taban atolye-mes-v2]
Taban ile HEAD arasindaki commit'li degisiklikleri (`git diff --name-only <taban>...HEAD`) ve
commit edilmemis degisiklikleri (`git status --porcelain`) tarar. Kilitli dosya varsa listeler, cikis 1.

Bu dosya kilitlidir. Liste AGENTS.md "kilitli dosyalar" bolumuyle aynidir
(`tests/test_kapi_denetimi.py` ikisinin uyumunu denetler).
"""
from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

KILITLI: tuple[str, ...] = (
    "mes_web/oee_state.py", "mes_web/app.py", "mes_web/excel_runtime.py", "mes_web/runtime.py", "mes_web/config.py",
    "mes_web/mqtt_runtime.py", "mes_web/store.py", "mes_web/parsers.py", "CPP/*", "Giyotin_kontrol/src/main.cpp",
    "mes_web/stations/kayit.py", "mes_web/erpnext/kapi.py",
    "tests/test_contract_*", "tests/test_mega_seal.py", "tests/test_golden_replay.py", "tests/fixtures/*",
    "tests/ortam_izolasyonu.py", "tests/test_ortam_izolasyonu.py", "tests/test_stations_kayit.py",
    "tests/test_stations_table.py", "tests/test_kapi_denetimi.py", "tests/test_hurda_prizi.py", "tests/test_stations_raylar.py",
    "mes_web/stations/routes.py", "mes_web/stations/ortam.py", "tools/kilit_denetimi.py", "erpnext/pwd.yml",
)


def kilitli_mi(yol: str) -> bool:
    yol = yol.replace("\\", "/").strip().strip('"')
    return any(fnmatch.fnmatchcase(yol, desen) for desen in KILITLI)


def _git(*args: str) -> list[str]:
    cikti = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [s for s in cikti.splitlines() if s.strip()]


def degisenler(taban: str) -> list[str]:
    yollar = set(_git("diff", "--name-only", f"{taban}...HEAD"))
    for satir in _git("status", "--porcelain"):
        yol = satir[3:]
        yollar.update(p.strip() for p in yol.split(" -> "))
    return sorted(yollar)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="kilitli dosya denetimi")
    ap.add_argument("--taban", default="atolye-mes-v2")
    args = ap.parse_args(argv)
    ihlal = [y for y in degisenler(args.taban) if kilitli_mi(y)]
    for yol in ihlal:
        print(f"KILITLI: {yol}")
    print(f"KILITLI_DEGISIKLIK = {len(ihlal)}")
    return 1 if ihlal else 0


if __name__ == "__main__":
    sys.exit(main())
