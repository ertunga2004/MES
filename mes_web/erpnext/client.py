"""Atölye ERPNext REST API'sinden salt okunur iş emri ve ana veri erişimi."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

import httpx

from .errors import ErpResponseError, ErpUnavailable


_PAGE_SIZE = 100


class ErpNextClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8081",
        *,
        api_token: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"Accept": "application/json"}
        if api_token:
            headers["Authorization"] = f"token {api_token}"
        self._http = httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=5.0,
            trust_env=False,
            transport=transport,
        )

    def __enter__(self) -> ErpNextClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def ping(self) -> bool:
        return self._get("/api/method/ping").get("message") == "pong"

    def list_open_work_orders(self) -> list[dict[str, Any]]:
        filters = [
            ["production_item", "like", "ATL-%"],
            ["docstatus", "=", 1],
            ["status", "not in", ["Closed", "Stopped", "Completed", "Cancelled"]],
        ]
        params: dict[str, str | int] = {
            "filters": json.dumps(filters),
            "fields": json.dumps(["name", "production_item", "docstatus", "status", "description"]),
            "order_by": "name asc",
            "limit_page_length": _PAGE_SIZE,
        }
        orders = []
        offset = 0
        while True:
            params["limit_start"] = offset
            payload = self._get("/api/resource/Work%20Order", params=params)
            page = self._rows(payload.get("data"), "İş emri listesi")
            # Deneme emirleri (tools/erpnext_smoke.py) MES kuyruğuna girmez.
            orders.extend(order for order in page if not str(order.get("description") or "").startswith("MES-TEST"))
            if len(page) < _PAGE_SIZE:
                return orders
            offset += len(page)

    def get_work_order(self, name: str) -> dict[str, Any]:
        return self._document("Work Order", name)

    def get_bom_items(self, name: str) -> list[dict[str, Any]]:
        return self._rows(self._document("BOM", name).get("items"), "BOM satırları")

    def get_item(self, name: str) -> dict[str, Any]:
        return self._document("Item", name)

    def _document(self, doctype: str, name: str) -> dict[str, Any]:
        if not name or name in {".", ".."}:
            raise ValueError("Belge adı geçersiz.")
        path = f"/api/resource/{quote(doctype, safe='')}/{quote(name, safe='')}"
        data = self._get(path).get("data")
        if not isinstance(data, dict):
            raise ErpResponseError("ERPNext belge yanıtı geçersiz.")
        return data

    @staticmethod
    def _rows(data: Any, label: str) -> list[dict[str, Any]]:
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise ErpResponseError(f"{label} için ERPNext yanıtı geçersiz.")
        return data

    def _get(self, path: str, *, params: dict[str, str | int] | None = None) -> dict[str, Any]:
        try:
            response = self._http.get(path, params=params)
        except httpx.RequestError:
            raise ErpUnavailable("ERPNext'e ulaşılamadı.") from None
        if response.status_code >= 500:
            raise ErpUnavailable(f"ERPNext sunucu hatası ({response.status_code}).")
        if not response.is_success:
            raise ErpResponseError("ERPNext okuma isteğini reddetti.", status_code=response.status_code)
        try:
            payload = response.json()
        except ValueError:
            raise ErpResponseError("ERPNext geçerli JSON döndürmedi.") from None
        if not isinstance(payload, dict):
            raise ErpResponseError("ERPNext beklenen JSON nesnesini döndürmedi.")
        return payload
