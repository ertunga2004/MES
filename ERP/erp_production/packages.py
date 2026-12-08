"""Package SKU metadata and one-route packaging validation."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from erp_production.models import Bom, Item, RouteTemplate, RouteTemplateStep, Station, StationOperation


PACKAGE_BOX_EQUIVALENTS = {"P1": 1, "P2": 2, "P3": 3}


def validate_package_item_metadata(
    db,
    *,
    item_id: int | None,
    item_type: str,
    uom: str,
    package_size: str | None,
    package_box_item_id: int | None,
    minimum_stock: int | None,
) -> int | None:
    values = (package_size, package_box_item_id, minimum_stock)
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise HTTPException(status_code=422, detail="Paket SKU için boyut, kutu ailesi ve minimum stok birlikte girilmelidir.")
    size = str(package_size).strip().upper()
    box_equivalent = PACKAGE_BOX_EQUIVALENTS.get(size)
    if box_equivalent is None:
        raise HTTPException(status_code=422, detail="Paket boyutu P1, P2 veya P3 olmalıdır.")
    if item_type != "finished" or str(uom).strip().casefold() != "adet":
        raise HTTPException(status_code=422, detail="Paket SKU finished türünde ve adet biriminde olmalıdır.")
    if minimum_stock is None or minimum_stock < 0:
        raise HTTPException(status_code=422, detail="Paket minimum stoğu sıfır veya daha büyük tam sayı olmalıdır.")
    if item_id is not None and int(package_box_item_id) == item_id:
        raise HTTPException(status_code=422, detail="Paket SKU kendi kutu ailesi olamaz.")
    box_item = db.get(Item, int(package_box_item_id))
    if (box_item is None or not box_item.active or box_item.item_type != "semi"
            or box_item.uom.strip().casefold() != "adet" or box_item.package_size is not None):
        raise HTTPException(status_code=422, detail="Paket kutu ailesi aktif, paket olmayan semi türünde ve adet biriminde olmalıdır.")
    return box_equivalent


def validate_station_package_metadata(station: Station, package_size: str | None,
                                      box_qty_per_package: int | None) -> None:
    if package_size is None and box_qty_per_package is None:
        return
    size = str(package_size or "").strip().upper()
    expected = PACKAGE_BOX_EQUIVALENTS.get(size)
    if station.mes_station_key != "paketleme":
        raise HTTPException(status_code=422, detail="Paket boyutu/oranı yalnız Paketleme istasyonu operasyonunda kullanılabilir.")
    if expected is None or box_qty_per_package != expected:
        raise HTTPException(status_code=422, detail="Paketleme operasyon oranı boyuta uymalıdır: P1=1, P2=2, P3=3 kutu.")


def _step_package_metadata(db, step):
    """Return the catalogue metadata and station for either a route or WO snapshot."""
    operation = getattr(step, "operation", None)
    if operation is None:
        operation_id = getattr(step, "operation_id", None)
        operation = db.get(StationOperation, operation_id) if operation_id is not None else None
    package_size = getattr(step, "package_size", None)
    boxes_per_package = getattr(step, "box_qty_per_package", None)
    station = getattr(operation, "station", None) if operation is not None else None
    station_id = getattr(step, "station_id", None)
    if station is None and station_id is None and operation is not None:
        station_id = operation.station_id
    if station is None and station_id is not None:
        station = db.get(Station, station_id)
    if operation is not None:
        package_size = package_size or operation.package_size
        boxes_per_package = boxes_per_package or operation.box_qty_per_package
    return package_size, boxes_per_package, station


def validate_package_route(db, product: Item, steps: list) -> None:
    ordered = sorted(steps, key=lambda step: step.seq)
    operation_rows = [(_step_package_metadata(db, step), step) for step in ordered]
    package_rows = [(metadata, step) for metadata, step in operation_rows if metadata[0] is not None]
    if product.package_size is None:
        if package_rows:
            raise HTTPException(status_code=422, detail="Paketleme boyutlu operasyon yalnız paket SKU rotasında kullanılabilir.")
        return
    validate_package_item_metadata(
        db, item_id=product.id, item_type=product.item_type, uom=product.uom,
        package_size=product.package_size, package_box_item_id=product.package_box_item_id,
        minimum_stock=product.minimum_stock,
    )
    expected_boxes = PACKAGE_BOX_EQUIVALENTS.get(product.package_size)
    if expected_boxes is None or product.package_box_item_id is None or product.box_equivalent != expected_boxes:
        raise HTTPException(status_code=422, detail="Paket SKU metadata kaydı eksik veya tutarsız.")
    if not ordered:
        raise HTTPException(status_code=422, detail="Paket SKU rotası operasyon içermelidir.")
    final_step = ordered[-1]
    final_size, final_boxes, station = operation_rows[-1][0]
    if (station is None or station.mes_station_key != "paketleme"
            or final_size != product.package_size or final_boxes != expected_boxes):
        raise HTTPException(status_code=422, detail="Paket SKU boyutu ve son Paketleme operasyonunun boyut/oranı eşleşmelidir.")
    if any(step.seq != final_step.seq for operation, step in package_rows):
        raise HTTPException(status_code=422, detail="Paketleme operasyonu rota içinde yalnız son adım olabilir.")
    if (final_step.step_type != "TRANSFORM"
            or final_step.input_item_id != product.package_box_item_id
            or final_step.output_item_id != product.id
            or Decimal(final_step.input_qty) != Decimal(expected_boxes)
            or Decimal(final_step.output_qty) != Decimal("1")):
        raise HTTPException(status_code=422, detail="Son Paketleme adımı aynı aile kutusunu paket eşdeğeri kadar tüketip bir paket SKU üretmelidir.")


def validate_package_bom(db, product: Item, bom: Bom, route_or_steps) -> None:
    if product.package_size is None:
        return
    steps = getattr(route_or_steps, "steps", route_or_steps)
    steps = sorted(steps, key=lambda step: step.seq)
    validate_package_route(db, product, steps)
    if not steps:
        raise HTTPException(status_code=422, detail="Paket BOM'u için aktif rota gereklidir.")
    final_seq = steps[-1].seq
    expected_boxes = PACKAGE_BOX_EQUIVALENTS[product.package_size]
    family_rows = [line for line in bom.lines if line.component_item_id == product.package_box_item_id]
    box_line = family_rows[0] if len(family_rows) == 1 else None
    if (box_line is None or box_line.parent_line_id is not None
            or Decimal(box_line.qty_per_unit) != Decimal(expected_boxes)):
        raise HTTPException(status_code=422, detail="Paket BOM'u son Paketleme operasyonunda doğru aileden kutuyu P1/P2/P3 eşdeğeri kadar tüketmelidir.")

    # Older nested BOMs stored the packaging step on the box row.
    if box_line.operation_seq != final_seq and not (
        any(line.parent_line_id == box_line.id for line in bom.lines)
        and any(step.seq == box_line.operation_seq and step.step_type == "TRANSFORM"
                and step.output_item_id == box_line.component_item_id for step in steps[:-1])
    ):
        raise HTTPException(status_code=422, detail="Kutu satırına, alt bileşenleri varsa kutuyu üreten operasyonu, hazır geliyorsa son Paketleme operasyonunu atayın.")

    other_packing_items = {line.component_item_id for line in bom.lines
                           if line.operation_seq == final_seq and line.id != box_line.id}
    if other_packing_items and db.scalar(select(Item.id).where(
        Item.package_box_item_id.in_(other_packing_items),
    ).limit(1)) is not None:
        raise HTTPException(status_code=422, detail="Paketleme adımında başka aile/renge ait yarı mamul kutu kullanılamaz.")


def validate_active_package_bom(db, bom: Bom) -> None:
    product = db.get(Item, bom.product_item_id)
    if product is None or product.package_size is None:
        return
    route = db.scalars(
        select(RouteTemplate).where(
            RouteTemplate.product_item_id == product.id, RouteTemplate.active.is_(True),
        ).options(
            joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.operation).joinedload(StationOperation.station),
            joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.input_item),
            joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.output_item),
        )
    ).unique().one_or_none()
    if route is None:
        raise HTTPException(status_code=422, detail="Paket BOM'unu etkinleştirmeden önce paket SKU için etkin rota oluşturun.")
    validate_package_bom(db, product, bom, route)
