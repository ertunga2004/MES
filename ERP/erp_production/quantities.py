"""Shared quantity parsing and display helpers."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BeforeValidator


def parse_quantity(value: object) -> Decimal:
    """Parse a decimal quantity, accepting either comma or point separators."""
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("Miktar geçerli bir sayı olmalıdır.") from exc


def format_qty(value: object) -> str:
    """Render a decimal without redundant zeroes and with a Turkish separator."""
    quantity = parse_quantity(value)
    if quantity == 0:
        return "0"
    formatted = format(quantity.normalize(), "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted.replace(".", ",")


QuantityInput = Annotated[Decimal, BeforeValidator(parse_quantity)]


def register_qty_filter(templates) -> None:
    """Register the shared quantity formatter on a Jinja2Templates instance."""
    templates.env.filters["qty"] = format_qty
