"""FERP dosyasındaki paket emirlerini yerel MES kuyruğuna ekler."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import httpx


SOURCE = Path(__file__).resolve().parents[1] / "mes_web" / "ferp_import" / "ferp_work_orders.json"
IMPORT_PATH = "/api/modules/konveyor_main/work-orders/import"


def paket_emirleri(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    orders = data.get("orders") if isinstance(data, dict) else None
    if not isinstance(orders, list):
        raise ValueError("Kaynak dosyada iş emri listesi yok.")
    return [
        {**row, "erpnext": {}}
        for row in orders
        if isinstance(row, dict) and isinstance(row.get("materials"), list) and row["materials"]
    ]


def yeni_numarali(orders: list[dict], ek: str) -> list[dict]:
    """Emir numarasina ek koyar: MES paket cevrimlerini numaraya gore sayar, ayni numara eski cevrimleri tasir."""
    out = []
    for row in orders:
        labels = dict(row.get("ferp_labels") or {})
        numara = str(row.get("order_id") or labels.get("lblMMFB0_NUMBER") or "").strip()
        if numara:
            numara = f"{numara}-{ek}"
            labels["lblMMFB0_NUMBER"] = numara
            row = {**row, "order_id": numara, "ferp_labels": labels}
        out.append(row)
    return out


def yukle(path: Path, port: int, *, transport: httpx.BaseTransport | None = None, ek: str = "") -> int:
    orders = paket_emirleri(path)
    if ek:
        orders = yeni_numarali(orders, ek)
    if not orders:
        return 0
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False, transport=transport) as client:
        response = client.post(IMPORT_PATH, json={"orders": orders, "replace_existing": False})
        response.raise_for_status()
    return len(orders)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080, help="Yerel MES portu (varsayılan 8080)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port 1 ile 65535 arasında olmalı.")
    try:
        count = yukle(SOURCE, args.port, ek=datetime.now().strftime("%d%H%M%S"))
    except (OSError, ValueError, httpx.HTTPError) as exc:
        print(f"Paket emirleri yüklenemedi ({type(exc).__name__}).")
        return 1
    print(f"{count} paket emri yüklendi." if count else "Dosyada paket emri yok.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
