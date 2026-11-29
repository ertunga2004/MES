"""Domain rules for items, BOMs, and manual inventory movements."""

from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from erp_production.models import Bom, BomAudit, BomLine, Item, StockBalance, StockMove
from erp_production.schemas import BomCreate, BomLineInput, BomUpdate, ItemCreate, ItemUpdate, StockMovementCreate


def create_item(db: Session, data: ItemCreate) -> Item:
    item = Item(**data.model_dump())
    db.add(item)
    try:
        db.flush()
        db.add(StockBalance(item_id=item.id, on_hand=Decimal("0")))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu ürün kodu zaten kayıtlı.") from exc
    db.refresh(item)
    return item


def update_item(db: Session, item: Item, data: ItemUpdate) -> Item:
    values = data.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise HTTPException(status_code=422, detail="Ürün alanları null bırakılamaz.")
    if values.get("item_type") and values["item_type"] != "finished":
        if db.scalar(select(Bom.id).where(Bom.product_item_id == item.id).limit(1)):
            raise HTTPException(status_code=409, detail="BOM'u bulunan ürünün türü finished kalmalıdır.")
    if values.get("item_type") == "finished" and db.scalar(
        select(BomLine.id).where(BomLine.component_item_id == item.id).limit(1)
    ):
        raise HTTPException(status_code=409, detail="BOM bileşeni olan ürünün türü raw veya semi kalmalıdır.")
    if values.get("active") is False:
        active_bom = db.scalar(select(Bom.id).where(Bom.product_item_id == item.id, Bom.active.is_(True)))
        if active_bom:
            raise HTTPException(status_code=409, detail="Aktif BOM'u olan ürün pasife alınamaz.")
        active_component = db.scalar(
            select(BomLine.id)
            .join(Bom, Bom.id == BomLine.bom_id)
            .where(BomLine.component_item_id == item.id, Bom.active.is_(True))
            .limit(1)
        )
        if active_component:
            raise HTTPException(status_code=409, detail="Aktif BOM'da kullanılan bileşen pasife alınamaz.")
    normalized: dict[str, object] = {}
    for key, value in values.items():
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise HTTPException(status_code=422, detail=f"{key} alanı boş bırakılamaz.")
        normalized[key] = value
    for key, value in normalized.items():
        setattr(item, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ürün kodu başka bir kayıtta kullanılıyor.") from exc
    db.refresh(item)
    return item


def delete_item(db: Session, item: Item) -> None:
    has_bom_use = db.scalar(
        select(BomLine.id).where(BomLine.component_item_id == item.id).limit(1)
    ) or db.scalar(select(Bom.id).where(Bom.product_item_id == item.id).limit(1))
    has_moves = db.scalar(select(StockMove.id).where(StockMove.item_id == item.id).limit(1))
    if has_bom_use or has_moves or (item.stock_balance and item.stock_balance.on_hand != 0):
        raise HTTPException(status_code=409, detail="Geçmiş hareketi veya BOM bağlantısı olan ürün silinemez; pasife alın.")
    db.delete(item)
    db.commit()


def _audit_bom_line(
    db: Session, bom: Bom, component_item_id: int, action: str,
    old_qty: Decimal | None, new_qty: Decimal | None, actor: str,
) -> None:
    db.add(BomAudit(
        bom_id=bom.id, product_item_id=bom.product_item_id, component_item_id=component_item_id,
        action=action, old_qty=old_qty, new_qty=new_qty, actor=actor,
    ))


def _validate_bom_items(db: Session, product_item_id: int, lines: list) -> None:
    product = db.get(Item, product_item_id)
    if product is None or not product.active or product.item_type != "finished":
        raise HTTPException(status_code=422, detail="BOM ürünü aktif ve finished türünde olmalıdır.")
    for line in lines:
        component = db.get(Item, line.component_item_id)
        if component is None or not component.active:
            raise HTTPException(status_code=422, detail=f"Bileşen {line.component_item_id} aktif raw/semi ürün olmalıdır.")
        if component.id == product.id:
            raise HTTPException(status_code=422, detail="Ürün kendisinin BOM bileşeni olamaz.")
        if component.item_type not in ("raw", "semi"):
            raise HTTPException(status_code=422, detail=f"Bileşen {line.component_item_id} aktif raw/semi ürün olmalıdır.")
        nested_bom_id = db.scalar(select(Bom.id).where(Bom.product_item_id == component.id))
        if nested_bom_id and db.scalar(select(BomLine.id).where(
            BomLine.bom_id == nested_bom_id, BomLine.component_item_id == product.id,
        )):
            raise HTTPException(status_code=422, detail="Döngü riski: bileşenin alt BOM'u bu ürünü içeriyor.")


def _activate_bom(db: Session, bom: Bom) -> None:
    db.query(Bom).filter(
        Bom.product_item_id == bom.product_item_id,
        Bom.id != bom.id,
        Bom.active.is_(True),
    ).update({Bom.active: False}, synchronize_session=False)
    bom.active = True


def create_bom(db: Session, data: BomCreate, actor: str = "system") -> Bom:
    _validate_bom_items(db, data.product_item_id, data.lines)
    bom = Bom(
        product_item_id=data.product_item_id,
        version=data.version,
        active=False,
        lines=[BomLine(**line.model_dump(), position=index) for index, line in enumerate(data.lines)],
    )
    db.add(bom)
    try:
        db.flush()
        for line in bom.lines:
            _audit_bom_line(db, bom, line.component_item_id, "ADD", None, line.qty_per_unit, actor)
        if data.active:
            _activate_bom(db, bom)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="BOM sürümü zaten var veya aktif BOM çakışması oluştu.") from exc
    return db.scalars(
        select(Bom)
        .options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
        .where(Bom.id == bom.id)
    ).unique().one()


def update_bom(db: Session, bom: Bom, data: BomUpdate, actor: str = "system") -> Bom:
    values = data.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise HTTPException(status_code=422, detail="BOM alanları null bırakılamaz.")
    if "lines" in values:
        if data.lines is None:
            raise HTTPException(status_code=422, detail="BOM bileşen listesi null olamaz.")
        _validate_bom_items(db, bom.product_item_id, data.lines)
        old_lines = {line.component_item_id: line for line in bom.lines}
        new_lines = {line.component_item_id: line for line in data.lines}
        for component_id in old_lines.keys() - new_lines.keys():
            _audit_bom_line(db, bom, component_id, "REMOVE", old_lines[component_id].qty_per_unit, None, actor)
        for component_id in new_lines.keys() - old_lines.keys():
            _audit_bom_line(db, bom, component_id, "ADD", None, new_lines[component_id].qty_per_unit, actor)
        for component_id in old_lines.keys() & new_lines.keys():
            old_line = old_lines[component_id]
            new_line = new_lines[component_id]
            if old_line.qty_per_unit != new_line.qty_per_unit or old_line.operation_seq != new_line.operation_seq:
                _audit_bom_line(db, bom, component_id, "UPDATE", old_line.qty_per_unit, new_line.qty_per_unit, actor)
        bom.lines.clear()
        db.flush()
        bom.lines.extend(BomLine(**line.model_dump(), position=index) for index, line in enumerate(data.lines))
    if "version" in values:
        bom.version = values["version"]
    if values.get("active") is True:
        _validate_bom_items(db, bom.product_item_id, list(bom.lines))
        _activate_bom(db, bom)
    elif values.get("active") is False:
        bom.active = False
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="BOM sürümü başka bir kayıtla çakışıyor.") from exc
    return db.scalars(
        select(Bom)
        .options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
        .where(Bom.id == bom.id)
    ).unique().one()


def add_bom_line(db: Session, bom: Bom, component_item_id: int, qty_per_unit: Decimal,
                 operation_seq: int | None, actor: str) -> Bom:
    data = BomLineInput(component_item_id=component_item_id, qty_per_unit=qty_per_unit,
                        operation_seq=operation_seq)
    if db.scalar(select(BomLine.id).where(
        BomLine.bom_id == bom.id, BomLine.component_item_id == component_item_id,
    )):
        raise HTTPException(status_code=422, detail="Bu bileşen BOM'da zaten var. Mevcut satırı düzenleyin.")
    _validate_bom_items(db, bom.product_item_id, [data])
    position = db.scalar(select(BomLine.position).where(BomLine.bom_id == bom.id).order_by(BomLine.position.desc()).limit(1))
    line = BomLine(**data.model_dump(), position=(position + 1 if position is not None else 0))
    bom.lines.append(line)
    _audit_bom_line(db, bom, component_item_id, "ADD", None, qty_per_unit, actor)
    db.commit()
    return db.scalars(select(Bom).options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
                      .where(Bom.id == bom.id)).unique().one()


def update_bom_line(db: Session, bom: Bom, line: BomLine, qty_per_unit: Decimal,
                     operation_seq: int | None, actor: str) -> Bom:
    data = BomLineInput(component_item_id=line.component_item_id, qty_per_unit=qty_per_unit,
                        operation_seq=operation_seq)
    _validate_bom_items(db, bom.product_item_id, [data])
    if line.qty_per_unit != qty_per_unit or line.operation_seq != operation_seq:
        _audit_bom_line(db, bom, line.component_item_id, "UPDATE", line.qty_per_unit, qty_per_unit, actor)
        line.qty_per_unit = qty_per_unit
        line.operation_seq = operation_seq
        db.commit()
    return db.scalars(select(Bom).options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
                      .where(Bom.id == bom.id)).unique().one()


def delete_bom_line(db: Session, bom: Bom, line: BomLine, actor: str) -> None:
    _audit_bom_line(db, bom, line.component_item_id, "REMOVE", line.qty_per_unit, None, actor)
    db.delete(line)
    db.flush()
    for position, remaining in enumerate(db.scalars(
        select(BomLine).where(BomLine.bom_id == bom.id).order_by(BomLine.position, BomLine.id)
    ).all()):
        remaining.position = position
    db.commit()


def move_bom_line(db: Session, bom: Bom, line: BomLine, direction: int, actor: str) -> None:
    ordered = db.scalars(select(BomLine).where(BomLine.bom_id == bom.id,
                                               BomLine.operation_seq == line.operation_seq)
                         .order_by(BomLine.position, BomLine.id)).all()
    index = ordered.index(line)
    target = index + direction
    if target < 0 or target >= len(ordered):
        return
    neighbor = ordered[target]
    line.position, neighbor.position = neighbor.position, line.position
    _audit_bom_line(db, bom, line.component_item_id, "REORDER", line.qty_per_unit, line.qty_per_unit, actor)
    db.commit()


def delete_bom(db: Session, bom: Bom) -> None:
    if bom.active:
        raise HTTPException(status_code=409, detail="Aktif BOM silinemez; önce pasife alın.")
    db.delete(bom)
    db.commit()


def move_stock(db: Session, data: StockMovementCreate) -> StockMove:
    item = db.get(Item, data.item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    if not item.active:
        raise HTTPException(status_code=409, detail="Pasif ürün için stok hareketi yapılamaz.")

    if data.move_type == "RECEIPT":
        signed_qty = data.quantity
    elif data.move_type in {"ISSUE", "SCRAP"}:
        signed_qty = -data.quantity
    else:
        signed_qty = data.quantity

    result = db.execute(
        update(StockBalance)
        .where(
            StockBalance.item_id == item.id,
            StockBalance.on_hand + signed_qty >= 0,
        )
        .values(on_hand=StockBalance.on_hand + signed_qty)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Yetersiz stok: manuel işlem bakiyeyi negatife düşüremez.")

    movement = StockMove(
        item_id=item.id,
        qty=signed_qty,
        move_type=data.move_type,
        reason=data.reason,
        ref_type="MANUAL",
    )
    db.add(movement)
    db.commit()
    db.refresh(movement)
    return movement

