from decimal import Decimal
from pathlib import Path

import pytest

from erp_production.quantities import format_qty, parse_quantity
from erp_production.schemas import BomLineInput, RouteStepInput, StockMovementCreate


@pytest.mark.parametrize(
    ("value", "formatted"),
    [
        (Decimal("2.0000"), "2"),
        (Decimal("1.5000"), "1,5"),
        (Decimal("0.1000"), "0,1"),
        (Decimal("0.0000"), "0"),
    ],
)
def test_format_qty_removes_trailing_zeroes_and_uses_decimal_comma(value, formatted) -> None:
    assert format_qty(value) == formatted


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2,5", Decimal("2.5")), ("2.5", Decimal("2.5")), (Decimal("2.5000"), Decimal("2.5000"))],
)
def test_parse_quantity_normalizes_comma_and_accepts_decimal(value, expected) -> None:
    assert parse_quantity(value) == expected


def test_quantity_schemas_accept_decimal_comma_without_changing_positive_rule() -> None:
    bom_line = BomLineInput(component_item_id=1, qty_per_unit="2,5")
    stock_move = StockMovementCreate(item_id=1, move_type="RECEIPT", quantity="2,5")
    route_step = RouteStepInput(
        seq=10,
        station_id=1,
        operation_name="Kesim",
        input_item_id=1,
        output_item_id=2,
        input_qty="2,5",
        output_qty="1,5",
    )

    assert bom_line.qty_per_unit == Decimal("2.5")
    assert stock_move.quantity == Decimal("2.5")
    assert route_step.input_qty == Decimal("2.5")
    assert route_step.output_qty == Decimal("1.5")
    with pytest.raises(ValueError):
        BomLineInput(component_item_id=1, qty_per_unit="0")


def test_both_template_environments_register_qty_filter() -> None:
    from erp_production.app import templates as app_templates
    from erp_production.routes import templates as route_templates

    assert app_templates.env.filters["qty"](Decimal("2.0000")) == "2"
    assert route_templates.env.filters["qty"](Decimal("1.5000")) == "1,5"


def test_decimal_quantity_inputs_use_any_step_and_quantity_displays_use_filter() -> None:
    template_dir = Path(__file__).parents[1] / "erp_production" / "templates"
    names = ("boms.html", "stock.html", "items.html", "routes.html", "work_orders.html", "work_order_edit.html", "work_order_detail.html")
    sources = {name: (template_dir / name).read_text() for name in names}

    assert all('step="any"' in sources[name] for name in ("boms.html", "stock.html", "routes.html"))
    assert all('step="0.0001"' not in sources[name] for name in ("boms.html", "stock.html", "routes.html"))
    assert all("|qty" in source for source in sources.values())
    assert "|qty" in sources["boms.html"]
    assert "|qty" in sources["stock.html"]
    assert "|qty" in sources["routes.html"]
