"""Atölye ERPNext'te kendi MES-TEST emrini açıp istasyon bildirimlerini uçtan uca dener.

    python -m tools.erpnext_smoke --senaryo tam|hurda|hepsi-hurda|cift [--env <.env yolu>]

MES durumu geçici klasörde sahtedir; eşleme, sıra ve gönderim gerçek koddur (`mapper`, `reporter`, `outbox`).
`MES-TEST` ile başlayan emirler MES kuyruğuna girmez (`client.list_open_work_orders`). Belge silinmez.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from mes_web.erpnext import outbox, reporter, source
from mes_web.erpnext.errors import ErpResponseError, ErpUnavailable
from mes_web.erpnext.mapper import map_work_order
from mes_web.stations.table import STATIONS


LOCAL_URL = "http://127.0.0.1:8081"
ADET = 3
SAGLAM = {"tam": 3, "hurda": 2, "hepsi-hurda": 0, "cift": 3}


def _rows(erp: reporter.ErpNextWriter, doctype: str, order_name: str, fields: list[str]) -> list[dict]:
    response = erp._get(f"/api/resource/{quote(doctype)}", params={
        "filters": json.dumps([["work_order", "=", order_name]]), "fields": json.dumps(fields),
        "order_by": "creation asc", "limit_page_length": 0,
    })
    return erp._rows(response.get("data"), doctype)


def emir_ac(erp: reporter.ErpNextWriter, senaryo: str) -> str:
    boms = erp._get("/api/resource/BOM", params={"filters": json.dumps([
        ["item", "=", "ATL-KUTU-RED"], ["with_operations", "=", 1], ["docstatus", "=", 1], ["is_default", "=", 1],
    ])})["data"]
    if len(boms) != 1:
        raise RuntimeError("Operasyonlu tek varsayılan BOM bulunamadı.")
    bom = erp._document("BOM", boms[0]["name"])
    alanlar = ("operation", "workstation", "time_in_mins", "sequence_id", "description")
    belge = erp._write("POST", "/api/resource/Work%20Order", {
        "company": bom["company"], "production_item": bom["item"], "bom_no": bom["name"], "qty": ADET, "mes_color": "red",
        "description": f"MES-TEST {senaryo} {datetime.now():%H%M%S}", "skip_transfer": 1,
        "source_warehouse": "Stores - ATL", "wip_warehouse": "Work In Progress - ATL",
        "fg_warehouse": "Finished Goods - ATL", "planned_start_date": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
        # REST ile açılan emir, BOM operasyonlarını kendisi almaz.
        "operations": [{alan: row.get(alan) for alan in alanlar} | {"bom": bom["name"]} for row in bom["operations"]],
    })["data"]
    erp._write("POST", "/api/method/frappe.client.submit", {"doc": belge})
    return belge["name"]


def sahte_durum(order: dict, saglam: int, simdi: datetime) -> dict:
    """Dört istasyonu bitmiş MES durumu; her istasyon bir dakika sürer.

    >>> order = {"orderId": "WO", "quantity": 3, "erpnext": {"name": "WO", "creation": "c"}}
    >>> an = datetime(2026, 12, 24, tzinfo=timezone.utc)
    >>> [(job["is"], job.get("adet")) for job in reporter.isler(sahte_durum(order, 2, an))]
    [('kesim', 3), ('bantlama', 3), ('konveyor', 2), ('paketleme', 2), ('mamul_girisi', None)]
    >>> [job["is"] for job in reporter.isler(sahte_durum(order, 0, an))]
    ['kesim', 'bantlama', 'konveyor', 'kapanis']
    """
    rows: dict = {"akis": 2}
    for station in STATIONS:
        basla = simdi - timedelta(minutes=len(STATIONS) + 1 - station.order)
        rows[station.id] = {"durum": "bitti", "adet": saglam, "basladi_at": basla.isoformat(),
                            "bitti_at": (basla + timedelta(minutes=1)).isoformat()}
    if not saglam:
        rows["paketleme"] = {"durum": "bitti", "adet": 0, "atlandi": True}
    oid = order["orderId"]
    return {"workOrders": {"ordersById": {oid: order}}, "stations": {"orders": {oid: rows}}}


def gonder(state: dict, token: str) -> None:
    with TemporaryDirectory(prefix="mes-erpnext-smoke-") as temp:
        directory = outbox.folder(Path(temp) / "mes-state.json")
        for _ in range(2):  # ikinci tur hiçbir şey göndermez
            reporter.sirala(directory, state)
            if reporter.flush(directory, LOCAL_URL, token):
                raise RuntimeError("ERPNext işlemi tamamlanamadı (geçici hata).")
        ozet = outbox.ozet(directory)
        if ozet["reddedilenler"] or ozet["bekleyen_is"]:
            raise RuntimeError(f"Gönderilmeyen iş kaldı: {ozet}")


def oku(erp: reporter.ErpNextWriter, name: str) -> dict:
    order = erp.get_work_order(name)
    return {
        "emir": {alan: order.get(alan) for alan in ("name", "status", "qty", "produced_qty", "process_loss_qty")},
        "kartlar": _rows(erp, "Job Card", name, ["name", "operation", "docstatus", "status", "for_quantity",
                                                 "total_completed_qty", "process_loss_qty", "mes_notification_id"]),
        "stok": _rows(erp, "Stock Entry", name, ["name", "purpose", "docstatus", "fg_completed_qty", "process_loss_qty",
                                                 "mes_notification_id"]),
    }


def dogrula(sonuc: dict, saglam: int) -> None:
    """
    >>> dogrula({"emir": {"status": "Closed", "produced_qty": 0}, "stok": [], "kartlar": [{"docstatus": 1}] * 4}, 0)
    Traceback (most recent call last):
    ...
    RuntimeError: ERPNext sonucu beklenenle eşleşmiyor.
    """
    emir, onayli = sonuc["emir"], [kart for kart in sonuc["kartlar"] if kart["docstatus"] == 1]
    if ((emir["status"], emir["produced_qty"]) != ("Completed" if saglam else "Closed", saglam)
            or len(onayli) != (4 if saglam else 3)
            or [stok["docstatus"] for stok in sonuc["stok"]] != ([1] if saglam else [])):
        raise RuntimeError("ERPNext sonucu beklenenle eşleşmiyor.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--senaryo", choices=list(SAGLAM), required=True)
    parser.add_argument("--env", type=Path, help="ATL_API_KEY ve ATL_API_SECRET içeren dosya")
    args = parser.parse_args(argv)
    if args.env:
        source._ENV_FILE = args.env
    saglam = SAGLAM[args.senaryo]
    try:
        token = source._api_token(LOCAL_URL)
        if not token:
            raise RuntimeError("Yerel Atölye ERPNext API anahtarı ve sırrı gerekli.")
        with reporter.ErpNextWriter(LOCAL_URL, api_token=token) as erp:
            name = emir_ac(erp, args.senaryo)
            if any(row["name"] == name for row in erp.list_open_work_orders()):
                raise RuntimeError("Deneme emri MES kuyruğundan dışlanmadı.")
            order = erp.get_work_order(name)
            mapped = map_work_order(order, erp.get_bom_items(order["bom_no"]))
            state = sahte_durum(mapped, saglam, datetime.now(timezone.utc))
            gonder(state, token)
            sonuc = oku(erp, name)
            if args.senaryo == "cift":  # outbox kaybolmuş gibi boş klasörden yeniden gönder
                gonder(state, token)
                if oku(erp, name) != sonuc:
                    raise RuntimeError("Tekrar gönderim ERPNext kaydını değiştirdi.")
            print(json.dumps(sonuc, ensure_ascii=False, indent=1))
            dogrula(sonuc, saglam)
    except (ErpResponseError, ErpUnavailable, RuntimeError, OSError) as exc:
        print(f"Başarısız: {exc} {getattr(exc, 'sebep', '')}", file=sys.stderr)
        return 1
    print(f"OK {args.senaryo} | {name} | adımlar: {mapped['erpnext']['paketleme_adimlari']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
