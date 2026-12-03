"""Atölye full-route release validation and stock reconciliation."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select

from erp_production.config import settings
from erp_production.models import MesOutbox, MesReconciliation, StockBalance, StockMove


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
    return db.scalar(select(MesOutbox.id).where(
        MesOutbox.work_order_id == order.id, MesOutbox.command == "RELEASE",
    ).limit(1)) is None


def pilot_error(code, message):
    return HTTPException(status_code=409, detail={"code": code, "message": message})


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

    taping = operations[1]
    empty_boxes = [row for row in order.bom.lines if row.operation_seq == taping.seq
                   and row.component.code == product.get("empty_box_item_code")]
    if len(empty_boxes) != 1 or empty_boxes[0].qty_per_unit != 1 or empty_boxes[0].component.uom.strip().casefold() != "adet":
        raise pilot_error("BOM_INVALID", "Bantlama BOM satırı kutu başına bir adet onaylı boş kutu içermelidir.")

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
        expected_target = order.target_qty * 2 if station == "giyotin" else order.target_qty
        step_type = "PASS_THROUGH" if station == "konveyor" else "TRANSFORM"
        if (not op.station.active or catalog["work_centers"].get(op.station.code) != station
                or op.step_type != step_type or op.target_qty != expected_target):
            raise pilot_error("TARGET_INVALID", f"{op.station.code} pilot istasyonuna, hedefe veya adım tipine uymuyor.")
        output = op.output_item
        outputs = product.get("outputs") or {}
        if not output.active or output.code != outputs.get(station) or output.uom.strip().casefold() != "adet":
            raise pilot_error("ITEM_UNKNOWN", f"{op.station.code} için onaylı adet çıktı kalemi gerekli.")
        if (index and (op.input_item_id != operations[index - 1].output_item_id
                       or Decimal(op.input_qty) != Decimal(op.output_qty) * (2 if station == "bantlama" else 1))
                or op.input_item and not op.input_item.active):
            raise pilot_error("BOM_INVALID", f"{op.station.code} girdisi önceki istasyonun çıktısına uymuyor.")
        lines = [line for line in order.bom.lines
                 if line.operation_seq == op.seq or (index == 0 and line.operation_seq is None)]
        if step_type == "PASS_THROUGH" and (lines or op.input_item_id != op.output_item_id):
            raise pilot_error("BOM_INVALID", "Konveyör geçişinde stok kalemi dönüşmemeli ve BOM tüketimi olmamalıdır.")
        if step_type == "TRANSFORM":
            issues = {
                line.component_item_id: (line.qty_per_unit * order.target_qty / op.target_qty, "BOM")
                for line in lines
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

