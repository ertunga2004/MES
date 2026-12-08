"""Shared BOM tree traversal and effective material quantities."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from erp_production.models import BomLine, Item
from erp_production.quantities import format_qty


@dataclass(frozen=True)
class BomExplosionLine:
    line: BomLine
    effective_qty_per_unit: Decimal
    consumption_seq: int | None
    production_seq: int | None
    produced: bool
    depth: int
    parent_line: BomLine | None
    parent_item: Item | None


def bom_route_warnings(
    exploded: list[BomExplosionLine], steps: list, flow_by_seq: dict[int, object],
) -> list[dict[str, object]]:
    """Compare effective BOM rows with route input/output flow for one finished item."""
    if not steps:
        return []
    by_seq = {step.seq: step for step in steps}
    produced_groups: dict[tuple[int | None, int], list[BomExplosionLine]] = {}
    leaf_groups: dict[tuple[int | None, int], list[BomExplosionLine]] = {}
    for row in exploded:
        key = (row.production_seq if row.produced else row.consumption_seq, row.line.component_item_id)
        target = produced_groups if row.produced else leaf_groups
        target.setdefault(key, []).append(row)

    warnings: list[dict[str, object]] = []

    def append_group_warning(
        rows: list[BomExplosionLine], kind: str, seq: int | None, expected: Decimal | None,
        actual: Decimal, message: str,
    ) -> None:
        for row in rows:
            warnings.append({
                "line_id": row.line.id,
                "item_id": row.line.component_item_id,
                "item_code": row.line.component.code,
                "operation_seq": seq,
                "kind": kind,
                "expected_qty": expected,
                "bom_qty": actual,
                "message": message,
            })

    tolerance = Decimal("0.0001")
    for (seq, item_id), rows in produced_groups.items():
        actual = sum((row.effective_qty_per_unit for row in rows), start=Decimal("0"))
        step = by_seq.get(seq)
        if step is None or step.step_type != "TRANSFORM" or step.output_item_id != item_id:
            item_code = rows[0].line.component.code
            append_group_warning(
                rows, "unproduced", seq, None, actual,
                f"{item_code} yarı mamulü rota çıktısıyla eşleşmiyor; BOM miktarı {format_qty(actual)}.",
            )
            continue
        expected = flow_by_seq[seq].output_qty_per_product
        if abs(actual - expected) > tolerance:
            item_code = rows[0].line.component.code
            append_group_warning(
                rows, "output_ratio", seq, expected, actual,
                f"{item_code}: BOM miktarı {format_qty(actual)}, rota çıktısı {format_qty(expected)} ile eşleşmiyor.",
            )

    for (seq, item_id), rows in leaf_groups.items():
        step = by_seq.get(seq)
        if step is None or step.input_item_id != item_id:
            continue
        expected = flow_by_seq[seq].input_qty_per_product
        if expected is None:
            continue
        actual = sum((row.effective_qty_per_unit for row in rows), start=Decimal("0"))
        if abs(actual - expected) > tolerance:
            append_group_warning(
                rows, "input_ratio", seq, expected, actual,
                f"{rows[0].line.component.code}: BOM girdisi {format_qty(actual)}, "
                f"rota girdisi {format_qty(expected)} ile eşleşmiyor.",
            )
    return warnings


def build_bom_nodes(
    exploded: list[BomExplosionLine], balances: dict[int, Decimal],
    warnings: list[dict[str, object]] | None = None, *, target_qty: int = 1,
    below_bom_ids: dict[int, int] | None = None,
) -> list[dict[str, object]]:
    """Build recursive display/API rows from the shared explosion result."""
    warnings_by_line: dict[int, list[dict[str, object]]] = {}
    for warning in warnings or []:
        warnings_by_line.setdefault(warning["line_id"], []).append(warning)

    by_id: dict[int, dict[str, object]] = {}
    for row in exploded:
        line = row.line
        item = line.component
        available = balances.get(item.id, Decimal("0"))
        required = row.effective_qty_per_unit * target_qty
        by_id[line.id] = {
            "line": line,
            "line_id": line.id,
            "parent_line_id": line.parent_line_id,
            "parent_item_id": row.parent_item.id if row.parent_item else None,
            "parent_item": row.parent_item,
            "component": item,
            "component_item_id": item.id,
            "code": item.code,
            "name": item.name,
            "uom": item.uom,
            "item_type": item.item_type,
            "qty_per_unit": line.qty_per_unit,
            "effective_qty_per_unit": row.effective_qty_per_unit,
            "required_qty": required,
            "available_qty": available,
            "on_hand": available,
            "below_bom_id": (below_bom_ids or {}).get(item.id),
            "shortage_qty": max(required - available, Decimal("0")) if not row.produced else Decimal("0"),
            "operation_seq": line.operation_seq,
            "production_seq": row.production_seq,
            "consumption_seq": row.consumption_seq,
            "produced": row.produced,
            "depth": row.depth,
            "parent_line": row.parent_line,
            "children": [],
            "warnings": warnings_by_line.get(line.id, []),
        }
    roots = []
    for row in exploded:
        node = by_id[row.line.id]
        if row.parent_line is None:
            roots.append(node)
        else:
            by_id[row.parent_line.id]["children"].append(node)
    return roots


def bom_explosion(lines: list[BomLine]) -> list[BomExplosionLine]:
    """Flatten a BOM in tree order, multiplying component quantities along each path."""
    rows = list(lines)
    by_id: dict[int, BomLine] = {}
    for line in rows:
        if line.id is None:
            raise ValueError("BOM satırları patlatılmadan önce kaydedilmelidir.")
        if line.id in by_id:
            raise ValueError("BOM satır kimlikleri yinelenemez.")
        by_id[line.id] = line

    children: dict[int, list[BomLine]] = {line_id: [] for line_id in by_id}
    roots: list[BomLine] = []
    bom_ids = {line.bom_id for line in rows}
    if len(bom_ids) > 1:
        raise ValueError("Tek patlatma çağrısı yalnız bir BOM içindeki satırları alabilir.")

    for line in rows:
        if line.parent_line_id is None:
            roots.append(line)
            continue
        parent = by_id.get(line.parent_line_id)
        if parent is None:
            raise ValueError(f"BOM satırı {line.id} aynı ağaç içinde olmayan bir üst satıra bağlı.")
        if parent.bom_id != line.bom_id:
            raise ValueError(f"BOM satırı {line.id} başka bir BOM'daki üst satıra bağlı.")
        children[parent.id].append(line)

    def row_order(row: BomLine) -> tuple[int, int]:
        return row.position, row.id

    roots.sort(key=row_order)
    for siblings in children.values():
        siblings.sort(key=row_order)

    result: list[BomExplosionLine] = []
    visited: set[int] = set()

    def walk(
        line: BomLine,
        parent: BomLine | None,
        effective_qty: Decimal,
        depth: int,
    ) -> None:
        if line.id in visited:
            raise ValueError("BOM ağacında ebeveyn döngüsü bulundu.")
        if depth > 4:
            raise ValueError("BOM ağacı en fazla 4 seviyeyi destekler.")
        visited.add(line.id)
        descendants = children[line.id]
        produced = bool(descendants)
        if produced:
            if line.component.item_type != "semi":
                raise ValueError("Alt bileşenleri olan BOM satırı yarı mamul olmalıdır.")
            if line.operation_seq is None:
                raise ValueError("Alt bileşeni olan yarı mamule üretim operasyonu atanmalıdır.")
        if parent is not None and parent.operation_seq is None:
            raise ValueError("Alt bileşen üretim operasyonu olmayan bir satırın altında olamaz.")

        consumption_seq = None
        production_seq = None
        if produced:
            production_seq = line.operation_seq
        else:
            consumption_seq = line.operation_seq
            if consumption_seq is None and parent is not None:
                consumption_seq = parent.operation_seq
        result.append(BomExplosionLine(
            line=line,
            effective_qty_per_unit=effective_qty,
            consumption_seq=consumption_seq,
            production_seq=production_seq,
            produced=produced,
            depth=depth,
            parent_line=parent,
            parent_item=parent.component if parent is not None else None,
        ))
        for child in descendants:
            walk(child, line, effective_qty * Decimal(child.qty_per_unit), depth + 1)

    for root in roots:
        walk(root, None, Decimal(root.qty_per_unit), 1)
    if len(visited) != len(rows):
        raise ValueError("BOM ağacı kök satırdan erişilemeyen döngü veya satır içeriyor.")
    return result
