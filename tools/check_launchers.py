"""Baslatici zincirini calistirmadan kontrol eder.

Her baslaticinin isaret ettigi dosya ve klasorlerin repoda var olup olmadigina bakar:
  - .cmd -> powershell -File hedefi
  - Start-MesApp.ps1 katalogu: calisma klasoru, giris dosyasi, requirements, observer argumanlari
  - kip baslaticilarinin okudugu sabit yollar
  - macOS .command dosyalarinin git'te calistirilabilir olarak kayitli olmasi

Kullanim (repo kokunden): python tools/check_launchers.py   ->  son satir "MISSING = 0" olmali.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHERS = ROOT / "Baslaticilar"
REQUIRED_PATHS = [
    "Baslaticilar/MES Web.cmd",
    "Baslaticilar/ps1/Start-MesApp.ps1",
    "Baslaticilar/ps1/Start-MesKip.ps1",
    "Baslaticilar/MES Web.command",
    "raspberry/tools/publish_time_sync.ps1",
    "mes_web/__main__.py",
    "mes_web/requirements.txt",
    "mes_web/ferp_import",
    "MES_Konveyor_Veritabani_Sablonu.xlsx",
    "docs/FERP_XLS/ferp_labels.xlsx",
    "docs/KURULUM.md",
]

missing = 0


def report(ok: bool, label: str) -> None:
    global missing
    if not ok:
        missing += 1
    print(("OK   " if ok else "MISS ") + label)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


# 1) .cmd -> powershell -File hedefi
cmd_files = sorted(ROOT.glob("*.cmd")) + sorted(LAUNCHERS.rglob("*.cmd")) + sorted((ROOT / "raspberry" / "tools").glob("*.cmd"))
for cmd in cmd_files:
    text = cmd.read_text(encoding="utf-8", errors="ignore")
    for match in re.finditer(r'-File\s+"%(?:~dp0|SCRIPT_DIR%)([^"]+)"', text):
        target = match.group(1).replace("%SCRIPT_DIR%", "").replace("\\", "/")
        report((cmd.parent / target).exists(), f"{rel(cmd)} -> {target}")

# 2) Start-MesApp.ps1 katalogu
catalog_path = LAUNCHERS / "ps1" / "Start-MesApp.ps1"
catalog = catalog_path.read_text(encoding="utf-8") if catalog_path.exists() else ""
report(catalog_path.exists(), f"katalog dosyasi {rel(catalog_path)}")
entry_re = r'WorkingDir = (?:Join-Path \$repoRoot "([^"]+)"|\$repoRoot)\s*\n\s*EntryKind = "(\w+)"\s*\n\s*Entry = "([^"]*)"'
for match in re.finditer(entry_re, catalog):
    work_dir, kind, entry = match.group(1) or "", match.group(2), match.group(3)
    if kind == "script":
        target = ROOT / work_dir.replace("\\", "/") / entry
    elif kind == "module":
        target = ROOT / entry / "__main__.py"
    else:
        continue
    report(target.exists(), f"katalog {work_dir or '.'} {entry} ({kind})")
for match in re.finditer(r'Requirements = Join-Path \$repoRoot "([^"]+)"', catalog):
    report((ROOT / match.group(1).replace("\\", "/")).exists(), f"requirements {match.group(1)}")
for match in re.finditer(r'"(?:--config|--boxes)", "([^"]+)"', catalog):
    report((ROOT / "raspberry" / match.group(1)).exists(), f"observer argumani {match.group(1)}")

# 3) Sabit yollar
for path in REQUIRED_PATHS:
    report((ROOT / path).exists(), f"dosya {path}")

# 3b) demo kipi gercek veriden ayri mi (logs/demo)
for kip_file in (LAUNCHERS / "ps1" / "Start-MesKip.ps1", LAUNCHERS / "MES Web.command"):
    text = kip_file.read_text(encoding="utf-8").replace("\\", "/") if kip_file.exists() else ""
    ok = "logs/demo" in text and "MES_WEB_OEE_RUNTIME_STATE_PATH" in text and "MES_WEB_EXCEL_WORKBOOK_PATH" in text
    report(ok, f"{rel(kip_file)} demo verisi logs/demo altinda")

# 4) macOS .command dosyalari git'te calistirilabilir mi (100755)
for command in sorted(LAUNCHERS.glob("*.command")):
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-s", "--", rel(command)],
        capture_output=True, text=True, encoding="utf-8",
    )
    mode = result.stdout.split(" ", 1)[0] if result.stdout else "yok"
    report(mode == "100755", f"{rel(command)} git modu {mode} (beklenen 100755)")

print("MISSING =", missing)
sys.exit(1 if missing else 0)
