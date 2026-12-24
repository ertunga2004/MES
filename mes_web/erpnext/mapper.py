"""ERPNext iş emirlerini MES'in kutu emri biçimine eşler."""

from __future__ import annotations

import html
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from ..stations.table import STATIONS
from .errors import ErpResponseError


_LOG = logging.getLogger(__name__)
_COLORS = {"red", "yellow", "blue"}
_BOX = "ATL-KUTU-RENKSIZ"
_ROTA = [station.erpnext_operation for station in sorted(STATIONS, key=lambda station: station.order)]


class WorkOrderMappingError(ValueError):
    """İş emri Atölye'nin kutu ve bant sözleşmesine uymuyor."""


def _required_text(order: Mapping[str, Any], field: str) -> str:
    value = order.get(field)
    if not isinstance(value, str) or not value.strip():
        raise WorkOrderMappingError(f"{field} alanı eksik.")
    return value.strip()


def _quantity(value: object) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _satirlar(text: object) -> list[str]:
    """Operasyon açıklaması düz metin ya da HTML olabilir; boş olmayan satırları döndürür."""
    if not isinstance(text, str):
        return []
    text = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]*>", "", text))
    return [line.strip() for line in text.splitlines() if line.strip()]


def _paketleme_adimlari(order: Mapping[str, Any]) -> list[str]:
    rows = order.get("operations")
    if not isinstance(rows, list) or [row.get("operation") for row in rows if isinstance(row, Mapping)] != _ROTA:
        raise WorkOrderMappingError(f"Operasyonlar sırasıyla {', '.join(_ROTA)} olmalı.")
    return _satirlar(rows[-1].get("description"))


def _map_fields(order: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(order, Mapping):
        raise WorkOrderMappingError("İş emri alanları okunamadı.")
    name = _required_text(order, "name")
    product = _required_text(order, "production_item")
    creation = _required_text(order, "creation")
    bom = _required_text(order, "bom_no")
    color = _required_text(order, "mes_color").lower()
    if color not in _COLORS:
        raise WorkOrderMappingError("mes_color Atölye renklerinden biri olmalı.")
    amount = _quantity(order.get("qty"))
    if amount is None or amount <= 0 or amount != amount.to_integral_value():
        raise WorkOrderMappingError("qty pozitif tam sayı olmalı.")

    adimlar = _paketleme_adimlari(order)
    qty = int(amount)
    item_name = order.get("item_name")
    return {
        "orderId": name,
        "productCode": product,
        "stockCode": product,
        "stockName": item_name.strip() if isinstance(item_name, str) and item_name.strip() else product,
        "productColor": color,
        "quantity": qty,
        "requirements": [{"renk": color, "qty": qty}],
        "materials": [],
        "erpnext": {"name": name, "creation": creation, "bom_no": bom,
                    "planlanan_baslangic": str(order.get("planned_start_date") or ""),
                    "paketleme_adimlari": adimlar},
    }


def _validate_bom(bom_items: Sequence[Mapping[str, Any]], color: str) -> None:
    expected = {_BOX: 1, f"ATL-BANT-{color.upper()}": 2}
    # ERPNext stock_qty verdiğinde depodan düşülecek miktarı stok biriminden karşılaştır.
    actual = {}
    for row in bom_items:
        if not isinstance(row, Mapping) or not isinstance(row.get("item_code"), str):
            raise WorkOrderMappingError("BOM satırında item_code eksik.")
        quantity = row.get("stock_qty")
        if quantity is None:
            quantity = row.get("qty")
        actual[row["item_code"]] = _quantity(quantity)
    if len(bom_items) != len(expected) or actual != expected:
        raise WorkOrderMappingError(f"BOM bir renksiz kutu ve iki {color} bant içermeli.")


def map_work_order(order: Mapping[str, Any], bom_items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Bir ERPNext emrinden `import_work_orders` için tek bir satır üretir."""
    mapped = _map_fields(order)
    _validate_bom(bom_items, mapped["productColor"])
    return mapped


def map_work_orders(
    order_summaries: Iterable[Mapping[str, Any]],
    *,
    get_work_order: Callable[[str], Mapping[str, Any]],
    get_bom_items: Callable[[str], Sequence[Mapping[str, Any]]],
) -> list[dict[str, Any]]:
    """Listeden emir adını alır ve eşleme için ERPNext'teki tam belgeyi okur."""
    result = []
    for summary in order_summaries:
        raw_name = summary.get("name") if isinstance(summary, Mapping) else None
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        if not name:
            _LOG.warning("ERPNext adsız emir atlandı. name alanı eksik.")
            continue

        document = "İş emri"
        try:
            mapped = _map_fields(get_work_order(name))
            document = "BOM"
            _validate_bom(get_bom_items(mapped["erpnext"]["bom_no"]), mapped["productColor"])
        except ValueError as exc:
            _LOG.warning("ERPNext iş emri %r atlandı. %s", name, exc)
            continue
        except ErpResponseError as exc:
            if exc.status_code == 404:
                reason = "bulunamadı."
            elif exc.status_code is None:
                reason = "yanıt biçimi geçersiz."
            else:
                raise
            _LOG.warning("ERPNext iş emri %r atlandı. %s %s", name, document, reason)
            continue
        result.append(mapped)
    return result
