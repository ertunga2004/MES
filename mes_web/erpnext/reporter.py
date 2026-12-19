"""MES kapanışını bir Manufacture ve gerekiyorsa ERPNext kapatması olarak işler."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import httpx

from . import outbox
from .client import ErpNextClient
from .errors import ErpResponseError, ErpUnavailable


_WORK_ORDER_METHOD = "/api/method/erpnext.manufacturing.doctype.work_order.work_order."
_STOCK_ENTRY = "/api/resource/Stock%20Entry"
_CLOSED = ("Cancelled", "Closed", "Completed", "Stopped")


class Rejected(RuntimeError):
    """Belge durumu bu bildirimin otomatik gönderimine uygun değil."""


class ErpNextWriter(ErpNextClient):
    def _write(self, method: str, path: str, payload: dict) -> dict:
        try:
            response = self._http.request(method, path, json=payload)
        except httpx.RequestError:
            raise ErpUnavailable("ERPNext yazım yanıtı alınamadı.") from None
        if response.status_code >= 500:
            raise ErpUnavailable("ERPNext yazım sunucusu isteği tamamlayamadı.")
        if not response.is_success:
            raise ErpResponseError("ERPNext yazım isteğini reddetti.", status_code=response.status_code)
        try:
            data = response.json()
        except ValueError:
            raise ErpResponseError("ERPNext yazım yanıtı geçersiz.") from None
        if not isinstance(data, dict):
            raise ErpResponseError("ERPNext yazım yanıtı geçersiz.")
        return data

    def find_manufacture(self, identity: str) -> dict | None:
        result = self._get(_STOCK_ENTRY, params={
            "filters": json.dumps([["mes_notification_id", "=", identity]]),
            "fields": json.dumps(["name", "docstatus", "purpose", "work_order", "fg_completed_qty"]),
            "limit_page_length": 2,
        })
        rows = self._rows(result.get("data"), "MES Manufacture araması")
        if len(rows) > 1:
            raise Rejected("birden_fazla_manufacture")
        return rows[0] if rows else None

    def create_manufacture(self, name: str, qty: int, identity: str) -> dict:
        template = self._write("POST", _WORK_ORDER_METHOD + "make_stock_entry",
                               {"work_order_id": name, "purpose": "Manufacture", "qty": qty}).get("message")
        if not isinstance(template, dict):
            raise ErpResponseError("ERPNext Manufacture taslağı alınamadı.")
        template.pop("name", None)
        document = {**template, "doctype": "Stock Entry", "docstatus": 0, "mes_notification_id": identity}
        _check_stock_entry(document, name, qty, draft_template=True)
        created = self._write("POST", _STOCK_ENTRY, document).get("data")
        _check_stock_entry(created, name, qty)
        return created

    def submit_manufacture(self, name: str, job: dict) -> None:
        document = self._document("Stock Entry", name)
        if document.get("docstatus") == 1:
            return
        if document.get("docstatus") != 0:
            raise Rejected("manufacture_iptal")
        _require_open(_read_order(self, job))
        result = self._write("POST", "/api/method/frappe.client.submit", {"doc": document}).get("message")
        if not isinstance(result, dict) or result.get("docstatus") != 1:
            raise ErpResponseError("ERPNext Manufacture onayı doğrulanamadı.")

    def close_work_order(self, order: dict, identity: str) -> None:
        name = order["name"]
        if order.get("mes_notification_id") != identity:
            self._write("PUT", f"/api/resource/Work%20Order/{quote(name, safe='')}",
                        {"mes_notification_id": identity})
        result = self._write("POST", _WORK_ORDER_METHOD + "close_work_order",
                             {"work_order": name, "status": "Closed"})
        if result.get("message") != "Closed":
            raise ErpResponseError("ERPNext iş emri kapanışı doğrulanamadı.")


def _check_stock_entry(document: dict, name: str, qty: int, *, draft_template: bool = False) -> None:
    if not isinstance(document, dict) or (not draft_template and not document.get("name")):
        raise ErpResponseError("ERPNext Manufacture kaydı okunamadı.")
    if (document.get("work_order"), document.get("purpose"), document.get("fg_completed_qty")) != (name, "Manufacture", qty):
        raise Rejected("manufacture_kimlik_uyusmazligi")


def enqueue(result: dict, config) -> dict:
    if getattr(config, "kip", None) == "sim":
        return {"status": "skipped", "reason": "sim"}
    order = result.get("order") or {}
    identity = order.get("erpnext") or {}
    name = identity.get("name") if isinstance(identity, dict) else None
    if not isinstance(name, str) or not name.strip() or name.strip() in {".", ".."}:
        return {"status": "skipped", "reason": "erpnext_disi"}
    name = name.strip()
    creation = identity.get("creation")
    good, qty = order.get("goodQty"), order.get("quantity")
    if (not isinstance(creation, str) or not creation.strip()
            or type(good) is not int or type(qty) is not int or not 0 <= good <= qty or qty == 0):
        return {"status": "error", "reason": "erpnext_bildirim_gecersiz"}
    creation = creation.strip()
    digest = hashlib.sha256(creation.encode()).hexdigest()[:16]
    stations = (result.get("state") or {}).get("stations") or {}
    cancelled = bool(((stations.get("orders") or {}).get(order.get("orderId"), {})).get("erp_iptal"))
    job = {
        "id": f"MES-{name}-{digest}", "name": name, "creation": creation, "good_qty": good, "qty": qty,
        "short": bool(result.get("kisa_kapama")), "status": "rejected" if cancelled else "queued",
        "fg": "pending" if good else "skipped", "close": "pending" if good < qty else "skipped",
    }
    if cancelled:
        job["reason"] = "erpnext_iptal"
    directory = outbox.folder(config.oee_runtime_state_path)
    try:
        saved = outbox.enqueue(directory, job)
    except outbox.InvalidJob:
        outbox.add_error(directory, "outbox_kaydi_okunamadi", name)
        return {"status": "error", "reason": "outbox_kaydi_okunamadi"}
    except OSError:
        outbox.add_error(directory, "outbox_yazilamadi", name)
        return {"status": "error", "reason": "outbox_yazilamadi"}
    return {"status": saved["status"], "notification_id": saved["id"]}


def _read_order(erp: ErpNextWriter, job: dict) -> dict:
    order = erp.get_work_order(job["name"])
    if order.get("docstatus") == 2 or order.get("status") == "Cancelled":
        raise Rejected("erpnext_iptal")
    if (order.get("name"), order.get("creation"), order.get("qty")) != (job["name"], job["creation"], job["qty"]):
        raise Rejected("erpnext_emir_kimlik_uyusmazligi")
    return order


def _require_open(order: dict) -> None:
    if order.get("docstatus") != 1 or not order.get("status") or order["status"] in _CLOSED:
        raise Rejected("erpnext_emir_acik_degil")


def _send(erp: ErpNextWriter, path: Path, job: dict) -> None:
    name, good = job["name"], job["good_qty"]
    if job["fg"] == "pending":
        order = _read_order(erp, job)
        identity = job["id"] + "-FG"
        entry = erp.find_manufacture(identity)
        if entry is None:
            _require_open(order)
            entry = erp.create_manufacture(name, good, identity)
        _check_stock_entry(entry, name, good)
        if entry.get("docstatus") != 1:
            if entry.get("docstatus") != 0:
                raise Rejected("manufacture_iptal")
            erp.submit_manufacture(entry["name"], job)
        job["fg"] = "sent"
        outbox.write_job(path, job)

    if job["close"] == "pending":
        order = _read_order(erp, job)
        identity = job["id"] + "-CLOSE"
        if (order.get("status"), order.get("mes_notification_id")) != ("Closed", identity):
            _require_open(order)
            erp.close_work_order(order, identity)
        job["close"] = "sent"
    job["status"] = "sent"
    outbox.write_job(path, job)


def flush(directory: Path, base_url: str, api_token: str | None) -> bool:
    """Sırayı işle. Yeniden denenecek hata varsa True döner."""
    jobs = list(outbox.pending(directory))
    if not jobs:
        return False
    with ErpNextWriter(base_url=base_url, api_token=api_token) as erp:
        for path, job in jobs:
            try:
                _send(erp, path, job)
            except Rejected as exc:
                job.update(status="rejected", reason=str(exc))
                outbox.write_job(path, job)
                outbox.add_error(directory, job["reason"], job["name"])
            except ErpResponseError as exc:
                if exc.status_code in (None, 409, 429):
                    return True
                job.update(status="rejected", reason=f"erpnext_http_{exc.status_code}")
                outbox.write_job(path, job)
                outbox.add_error(directory, job["reason"], job["name"])
            except (ErpUnavailable, OSError):
                return True
    return False
