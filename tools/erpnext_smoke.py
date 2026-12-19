"""Yerel Atölye ERPNext'teki MES-TEST emrinde geri yazımı ve tekrarı doğrula."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import quote

from mes_web.erpnext import kapi, outbox, reporter
from mes_web.erpnext.client import ErpNextClient
from mes_web.erpnext.errors import ErpResponseError, ErpUnavailable
from mes_web.erpnext.source import _api_token


LOCAL_URL = "http://127.0.0.1:8081"
TEST_LABEL = "MES-TEST"
STOCK_FIELDS = ["name", "purpose", "docstatus", "fg_completed_qty", "mes_notification_id"]


def _list(erp: ErpNextClient, doctype: str, field: str, value: str, fields: list[str]) -> list[dict]:
    response = erp._get(f"/api/resource/{quote(doctype, safe='')}", params={
        "filters": json.dumps([[field, "=", value]]),
        "fields": json.dumps(fields),
        "limit_page_length": 2,
    })
    return erp._rows(response.get("data"), doctype)


def _test_order(erp: ErpNextClient) -> dict:
    matches = _list(erp, "Work Order", "description", TEST_LABEL, ["name"])
    if len(matches) != 1:
        raise RuntimeError("Beklenen tek MES-TEST emri bulunamadı.")
    name = matches[0].get("name")
    if not isinstance(name, str) or not name.strip() or name in {".", ".."}:
        raise RuntimeError("MES-TEST emir adı geçersiz.")
    order = erp.get_work_order(name)
    if (
        order.get("name") != name
        or order.get("description") != TEST_LABEL
        or order.get("company") != "Atolye Konveyor"
        or order.get("production_item") != "ATL-KUTU-RED"
        or order.get("qty") != 3
        or order.get("docstatus") != 1
        or not isinstance(order.get("creation"), str)
        or not order["creation"].strip()
    ):
        raise RuntimeError("MES-TEST emri beklenen Atölye prova kaydıyla eşleşmiyor.")
    return order


def _stock_entries(erp: ErpNextClient, order_name: str) -> list[dict]:
    return _list(erp, "Stock Entry", "work_order", order_name, STOCK_FIELDS)


def _verify_stock(entry: dict, notification: str) -> None:
    if (
        not entry.get("name")
        or entry.get("purpose") != "Manufacture"
        or entry.get("mes_notification_id") != notification + "-FG"
        or entry.get("fg_completed_qty") != 1
        or entry.get("docstatus") not in (0, 1)
    ):
        raise RuntimeError("MES-TEST emrinde beklenen dışı bir bağlı stok kaydı var.")


def _send_once(erp: ErpNextClient, token: str) -> tuple[str, str, int, str]:
    order = _test_order(erp)
    name = order["name"]
    if _list(erp, "Job Card", "work_order", name, ["name"]):
        raise RuntimeError("MES-TEST emrine bağlı Job Card var.")
    with TemporaryDirectory(prefix="mes-erpnext-smoke-") as temp:
        config = SimpleNamespace(kip="gercek", oee_runtime_state_path=Path(temp) / "mes-state.json")
        queued = kapi.rapor_ver({"kisa_kapama": True, "order": {
            "orderId": name, "goodQty": 1, "quantity": 3,
            "erpnext": {"name": name, "creation": order["creation"]},
        }}, config)
        if queued.get("status") != "queued":
            raise RuntimeError("Prova bildirimi geçici outbox'a alınamadı.")
        notification = queued["notification_id"]
        before = _stock_entries(erp, name)
        if len(before) > 1:
            raise RuntimeError("MES-TEST emrine birden fazla Stock Entry bağlı.")
        for entry in before:
            _verify_stock(entry, notification)
        if order.get("status") == "Closed" and (
            not before or order.get("mes_notification_id") != notification + "-CLOSE"
        ):
            raise RuntimeError("MES-TEST emri bu prova kimliğiyle kapanmamış.")
        directory = outbox.folder(config.oee_runtime_state_path)
        if reporter.flush(directory, LOCAL_URL, token):
            raise RuntimeError("ERPNext işlemi tamamlanamadı. Aynı komutla tekrar denenebilir.")
        if outbox.errors(directory):
            reason = outbox.errors(directory)[0]["neden"]
            raise RuntimeError(f"ERPNext prova bildirimini reddetti ({reason}).")

    closed = erp.get_work_order(name)
    entries = _stock_entries(erp, name)
    if (
        closed.get("status") != "Closed"
        or closed.get("mes_notification_id") != notification + "-CLOSE"
        or closed.get("produced_qty") != 1
        or len(entries) != 1
    ):
        raise RuntimeError("Tek Manufacture kaydı ve bir kutuyla kapanış doğrulanamadı.")
    _verify_stock(entries[0], notification)
    if entries[0]["docstatus"] != 1 or _list(erp, "Job Card", "work_order", name, ["name"]):
        raise RuntimeError("Manufacture onayı ya da sıfır Job Card doğrulanamadı.")
    return name, entries[0]["name"], len(before), notification


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", choices=[LOCAL_URL], default=LOCAL_URL, help="Atölye ERPNext adresi")
    args = parser.parse_args()
    try:
        token = _api_token(args.url)
        if not token:
            raise RuntimeError("Yerel Atölye ERPNext API anahtarı ve sırrı gerekli.")
        with ErpNextClient(args.url, api_token=token) as erp:
            order, stock, before, notification = _send_once(erp, token)
            repeated_order, repeated_stock, repeated_before, repeated_id = _send_once(erp, token)
        if (repeated_order, repeated_stock, repeated_before, repeated_id) != (order, stock, 1, notification):
            raise RuntimeError("Tekrar gönderimde aynı kayıt korunmadı.")
    except (ErpResponseError, ErpUnavailable, RuntimeError, OSError) as exc:
        print(f"B3.7 başarısız: {exc}", file=sys.stderr)
        return 1
    print(f"B3.7 OK | {order} | {stock} | Stock Entry {before}→1→1 | Closed | Job Card 0")
    print(f"Bildirim kimliği: {notification}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
