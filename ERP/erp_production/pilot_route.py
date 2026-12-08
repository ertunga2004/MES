"""Atölye full-route release validation and stock reconciliation."""

from decimal import Decimal, ROUND_CEILING

from fastapi import HTTPException
from sqlalchemy import func, select

from erp_production.bom import bom_explosion
from erp_production.config import settings
from erp_production.models import MesOutbox, MesReconciliation, StockBalance, StockMove
from erp_production.packages import validate_package_bom, validate_package_item_metadata


PILOT_STATIONS = ("giyotin", "bantlama", "konveyor", "paketleme")
TERMINAL_STATES = {"COMPLETED", "CLOSED", "CANCELLED"}


def latest_pilot_command(db, order):
    return db.scalar(select(MesOutbox).where(
        MesOutbox.work_order_id == order.id, MesOutbox.command == "RELEASE_ROUTE"
    ).order_by(MesOutbox.id.desc()).limit(1))


def uses_pilot_route(db, order):
    if latest_pilot_command(db, order) is not None:
        return True
    if len(order.operations) < 2 or order.product.code not in settings.mes_pilot_catalog.get("products", {}):
        return False
    legacy_releases = db.scalars(select(MesOutbox).where(
        MesOutbox.work_order_id == order.id, MesOutbox.command == "RELEASE",
    ))
    return all((row.response_payload or {}).get("superseded_mock_release") is True for row in legacy_releases)


def pilot_error(code, message):
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def package_bom_consumption(order, operations, packaging_codes):
    producers = {op.output_item_id: op.seq for op in operations if op.step_type == "TRANSFORM"}
    consumption = {op.seq: {} for op in operations}
    first_seq, packing_seq = operations[0].seq, operations[-1].seq
    for row in bom_explosion(list(order.bom.lines)):
        if row.produced:
            continue
        item = row.line.component
        seq = row.line.operation_seq
        if seq is None and row.parent_item is not None:
            seq = producers.get(row.parent_item.id, row.consumption_seq)
        if seq is None:
            seq = packing_seq if item.code in packaging_codes else first_seq
        if seq not in consumption:
            raise pilot_error("BOM_INVALID", "BOM tüketim operasyonu pilot rotasında bulunamadı.")
        by_item = consumption[seq]
        by_item[item.id] = by_item.get(item.id, Decimal(0)) + row.effective_qty_per_unit
    return consumption


def compile_pilot_route(db, order):
    catalog = settings.mes_pilot_catalog
    product = catalog.get("products", {}).get(order.product.code)
    operations = sorted(order.operations, key=lambda row: row.seq)
    if not isinstance(product, dict) or product.get("color") not in ("blue", "red", "yellow"):
        raise pilot_error("ITEM_UNKNOWN", "Pilot ürününün katalogda doğrulanmış rengi gerekli.")
    if (tuple(op.station.mes_station_key for op in operations) != PILOT_STATIONS
            or order.product.uom.strip().casefold() != "adet"):
        raise pilot_error("INVALID_WORK_ORDER_STATE", "Pilot, dört istasyonun sıralı rotasını ve adet birimini gerektirir.")
    if not order.product.active or not order.bom.active or any(not row.component.active for row in order.bom.lines):
        raise pilot_error("ITEM_UNKNOWN", "Pilotun mamulü, BOM'u ve bileşenleri aktif olmalıdır.")
    package_order = order.product.package_size is not None
    package_consumption = {}
    if package_order:
        try:
            validate_package_item_metadata(
                db, item_id=order.product.id, item_type=order.product.item_type, uom=order.product.uom,
                package_size=order.product.package_size,
                package_box_item_id=order.product.package_box_item_id,
                minimum_stock=order.product.minimum_stock,
            )
            validate_package_bom(db, order.product, order.bom, operations)
            if product.get("boxes_per_package", 1) != order.product.box_equivalent:
                raise pilot_error("BOM_INVALID", "Pilot kataloğundaki paket/kutu oranı ERP reçetesiyle uyuşmuyor.")
            package_consumption = package_bom_consumption(
                order, operations, product.get("packaging_material_item_codes", ()),
            )
        except ValueError as exc:
            raise pilot_error("BOM_INVALID", str(exc)) from exc
        except HTTPException as exc:
            if exc.status_code == 409:
                raise
            message = exc.detail if isinstance(exc.detail, str) else "Paket SKU, rota ve BOM eşleşmesi geçersiz."
            raise pilot_error("BOM_INVALID", message) from exc
    else:
        empty_box_code = product.get("empty_box_item_code")
        if not isinstance(empty_box_code, str) or not empty_box_code:
            raise pilot_error("BOM_INVALID", "Eski pilot biçimi için katalogda onaylı boş kutu kodu gereklidir.")
        taping = operations[1]
        empty_boxes = [row for row in order.bom.lines if row.operation_seq == taping.seq
                       and row.component.code == empty_box_code]
        if (len(empty_boxes) != 1 or empty_boxes[0].qty_per_unit != 1
                or empty_boxes[0].component.uom.strip().casefold() != "adet"):
            raise pilot_error("BOM_INVALID", "Bantlama BOM satırı kutu başına bir adet onaylı boş kutu içermelidir.")

    expected_targets = [order.target_qty] * len(operations)
    for index in range(len(operations) - 1, 0, -1):
        ratio = Decimal(operations[index].input_qty) / Decimal(operations[index].output_qty)
        expected_targets[index - 1] = int(
            (Decimal(expected_targets[index]) * ratio).to_integral_value(rounding=ROUND_CEILING)
        )

    payload = {
        "work_order_no": order.wo_no, "product_code": order.product.code, "product_color": product["color"],
        "target_qty": order.target_qty, "unit": "adet", "operations": [],
    }
    materials = {}
    available = {}

    def on_hand(item_id):
        if item_id not in available:
            balance = db.get(StockBalance, item_id)
            if balance is None:
                raise pilot_error("ITEM_UNKNOWN", "Pilot kaleminin stok bakiyesi bulunamadı.")
            available[item_id] = balance.on_hand
        return available[item_id]

    for index, (station, op) in enumerate(zip(PILOT_STATIONS, operations, strict=True)):
        expected_target = expected_targets[index]
        step_type = "PASS_THROUGH" if station == "konveyor" else "TRANSFORM"
        if (not op.station.active or catalog["work_centers"].get(op.station.code) != station
                or op.step_type != step_type or op.target_qty != expected_target):
            raise pilot_error("TARGET_INVALID", f"{op.station.code} pilot istasyonuna, hedefe veya adım tipine uymuyor.")
        output = op.output_item
        outputs = product.get("outputs") or {}
        if not output.active or output.code != outputs.get(station) or output.uom.strip().casefold() != "adet":
            raise pilot_error("ITEM_UNKNOWN", f"{op.station.code} için onaylı adet çıktı kalemi gerekli.")
        expected_input_ratio = (
            order.product.box_equivalent if package_order and station == "paketleme"
            else 2 if station == "bantlama" else 1
        )
        if (index and (op.input_item_id != operations[index - 1].output_item_id
                       or Decimal(op.input_qty) != Decimal(op.output_qty) * expected_input_ratio)
                or op.input_item and not op.input_item.active):
            raise pilot_error("BOM_INVALID", f"{op.station.code} girdisi önceki istasyonun çıktısına uymuyor.")
        bom_quantities = package_consumption[op.seq] if package_order else {
            line.component_item_id: line.qty_per_unit for line in order.bom.lines
            if line.operation_seq == op.seq or (index == 0 and line.operation_seq is None)
        }
        if step_type == "PASS_THROUGH" and (bom_quantities or op.input_item_id != op.output_item_id):
            raise pilot_error("BOM_INVALID", "Konveyör geçişinde stok kalemi dönüşmemeli ve BOM tüketimi olmamalıdır.")
        if step_type == "TRANSFORM":
            issues = {
                item_id: (quantity * order.target_qty / op.target_qty, "BOM")
                for item_id, quantity in bom_quantities.items()
            }
            if op.input_item_id is not None:
                ratio = Decimal(op.input_qty) / Decimal(op.output_qty)
                if op.input_item_id in issues and issues[op.input_item_id][0] != ratio:
                    raise pilot_error("BOM_INVALID", f"{op.station.code} için BOM ve rota girdi miktarları uyuşmuyor.")
                issues.setdefault(op.input_item_id, (ratio, "INPUT"))
            for item_id, (quantity, _) in issues.items():
                if quantity != quantity.quantize(Decimal("0.0001")):
                    raise pilot_error("BOM_INVALID", "Operasyon birim tüketimi ERP stok hassasiyetine sığmıyor.")
                remaining = on_hand(item_id) - quantity * op.target_qty
                if remaining < 0:
                    raise pilot_error("MATERIALS_INSUFFICIENT", f"{op.station.code} için malzeme veya ara stok yetersiz.")
                available[item_id] = remaining
            available[output.id] = on_hand(output.id) + op.target_qty
            materials[str(op.seq)] = {str(item_id): [str(qty), source] for item_id, (qty, source) in issues.items()}
        payload["operations"].append({
            "operation_seq": op.seq, "mes_job_id": op.mes_job_id, "work_center_code": op.station.code,
            "station_code": station, "target_qty": op.target_qty, "unit": "adet", "step_type": step_type,
            "output_item_code": output.code,
        })
    return payload, materials


def check_pilot_completion(db, order, release, now, *, review_reason=None):
    if order.status in TERMINAL_STATES and not (review_reason and order.status == "COMPLETED"):
        return None, None
    if order.status != "COMPLETED" and any(op.completed_qty for op in order.operations):
        order.status = "IN_PROGRESS"
    if (release.status != "APPLIED" or (order.reconciliation_flag and not review_reason)
            or not all(op.status == "COMPLETED" and op.completed_qty - op.scrap_qty >= op.target_qty
                       for op in order.operations)):
        return None, None
    stock_items = set()
    for op in order.operations:
        actual = dict(((kind, item_id), amount) for kind, item_id, amount in db.execute(
            select(StockMove.move_type, StockMove.item_id, func.sum(StockMove.qty)).where(
                StockMove.ref_type == "OPERATION", StockMove.ref_id == str(op.id),
                StockMove.move_type.in_(("ISSUE", "RECEIPT")),
            ).group_by(StockMove.move_type, StockMove.item_id)
        ))
        expected = {}
        if op.step_type == "TRANSFORM":
            expected = {("ISSUE", int(item)): -Decimal(row[0]) * op.completed_qty
                        for item, row in release.pilot_materials[str(op.seq)].items()}
            expected["RECEIPT", op.output_item_id] = Decimal(op.completed_qty)
        if actual != expected:
            order.reconciliation_flag = op.reconciliation_flag = True
            order.mes_sync_status = op.mes_sync_status = "WARNING"
            return None, f"Operasyon {op.seq} için MES sayaçları ile ERP stok hareketleri uyuşmuyor."
        stock_items.update(item_id for _, item_id in expected)
    if review_reason:
        if any(db.get(StockBalance, item_id).on_hand < 0 for item_id in stock_items):
            return None, "Pilot stok kalemlerinden en az biri hâlâ eksi bakiyede."
        order.reconciliation_flag = order.stock_mismatch = False
        order.mes_sync_status = "SYNCED"
        for op in order.operations:
            op.reconciliation_flag = op.stock_mismatch = False
            op.mes_sync_status = "SYNCED"
            op.version += 1
    order.status = "COMPLETED"
    order.last_reconciled_at = now
    order.reconciled_completed_qty = order.completed_qty
    detail = "Dört MES operasyon hedefi ve ERP stok hareketleri uyuşuyor."
    if review_reason:
        detail += f" Mutabakat gerekçesi: {review_reason}"
    row = MesReconciliation(work_order_id=order.id, result="MATCHED", erp_completed_qty=order.completed_qty,
                            mes_completed_qty=order.completed_qty, details=detail)
    db.add(row)
    return row, None

