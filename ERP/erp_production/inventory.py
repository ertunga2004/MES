"""Domain rules for items, BOMs, and manual inventory movements."""

from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from erp_production.models import (
    Bom,
    BomAudit,
    BomLine,
    Item,
    RouteTemplate,
    RouteTemplateStep,
    StockBalance,
    StockMove,
    WorkOrder,
    WorkOrderOperation,
)
from erp_production.packages import (
    validate_active_package_bom,
    validate_package_item_metadata,
    validate_package_route,
)
from erp_production.schemas import BomCreate, BomLineInput, BomUpdate, ItemCreate, ItemUpdate, StockMovementCreate


def create_item(db: Session, data: ItemCreate) -> Item:
    values = data.model_dump()
    box_equivalent = validate_package_item_metadata(
        db, item_id=None, item_type=values["item_type"], uom=values["uom"],
        package_size=values["package_size"], package_box_item_id=values["package_box_item_id"],
        minimum_stock=values["minimum_stock"],
    )
    item = Item(**values, box_equivalent=box_equivalent)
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
    package_fields = {"package_size", "package_box_item_id", "minimum_stock"}
    if any(value is None for key, value in values.items() if key not in package_fields):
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
    package_user = db.scalar(select(Item.id).where(
        Item.package_box_item_id == item.id,
    ).limit(1))
    if package_user:
        next_type = values.get("item_type", item.item_type)
        next_uom = values.get("uom", item.uom)
        next_active = values.get("active", item.active)
        if next_type != "semi" or str(next_uom).strip().casefold() != "adet" or not next_active:
            raise HTTPException(status_code=409, detail="Paket SKU'larda kutu ailesi olarak kullanılan ürün aktif, adet birimli semi kalmalıdır.")
    normalized: dict[str, object] = {}
    for key, value in values.items():
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise HTTPException(status_code=422, detail=f"{key} alanı boş bırakılamaz.")
        normalized[key] = value
    package_values = {
        "package_size": normalized.get("package_size", item.package_size),
        "package_box_item_id": normalized.get("package_box_item_id", item.package_box_item_id),
        "minimum_stock": normalized.get("minimum_stock", item.minimum_stock),
    }
    package_structure_changed = any(
        package_values[key] != getattr(item, key)
        for key in ("package_size", "package_box_item_id")
    )
    if item.package_size is not None and package_values["package_size"] is None:
        has_setup = db.scalar(select(RouteTemplate.id).where(
            RouteTemplate.product_item_id == item.id, RouteTemplate.active.is_(True)
        ).limit(1)) or db.scalar(select(Bom.id).where(
            Bom.product_item_id == item.id, Bom.active.is_(True)
        ).limit(1))
        if has_setup:
            raise HTTPException(status_code=409, detail="Etkin rota veya BOM kullanan paket SKU'nun paket metadata alanları kaldırılamaz.")
    if package_structure_changed and db.scalar(select(WorkOrder.id).where(
        WorkOrder.product_item_id == item.id
    ).limit(1)):
        raise HTTPException(status_code=409, detail="Paket boyutu veya kutu ailesi iş emri geçmişi oluştuktan sonra değiştirilemez.")
    effective_type = normalized.get("item_type", item.item_type)
    effective_uom = normalized.get("uom", item.uom)
    box_equivalent = validate_package_item_metadata(
        db, item_id=item.id, item_type=effective_type, uom=effective_uom,
        package_size=package_values["package_size"],
        package_box_item_id=package_values["package_box_item_id"],
        minimum_stock=package_values["minimum_stock"],
    )
    normalized.update(package_values)
    normalized["box_equivalent"] = box_equivalent
    try:
        for key, value in normalized.items():
            setattr(item, key, value)
        active_routes = db.scalars(select(RouteTemplate).where(
            RouteTemplate.product_item_id == item.id, RouteTemplate.active.is_(True)
        ).options(joinedload(RouteTemplate.steps).joinedload(RouteTemplateStep.operation))).unique().all()
        for route in active_routes:
            validate_package_route(db, item, route.steps)
        if item.package_size is not None:
            active_boms = db.scalars(select(Bom).where(
                Bom.product_item_id == item.id, Bom.active.is_(True)
            )).all()
            for bom in active_boms:
                _validate_package_bom(db, bom)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ürün kodu başka bir kayıtta kullanılıyor.") from exc
    db.refresh(item)
    return item


def delete_item(db: Session, item: Item) -> None:
    if db.scalar(select(Item.id).where(Item.package_box_item_id == item.id).limit(1)):
        raise HTTPException(status_code=409, detail="Paket SKU'ların kutu ailesi olarak bağlı olan ürün silinemez.")
    has_bom_use = db.scalar(
        select(BomLine.id).where(BomLine.component_item_id == item.id).limit(1)
    ) or db.scalar(select(Bom.id).where(Bom.product_item_id == item.id).limit(1))
    if has_bom_use:
        raise HTTPException(status_code=409, detail="BOM bağlantısı olan ürün silinemez; kullanımda değilse pasife alın.")

    has_route_use = db.scalar(
        select(RouteTemplate.id).where(RouteTemplate.product_item_id == item.id).limit(1)
    ) or db.scalar(
        select(RouteTemplateStep.id).where(
            (RouteTemplateStep.input_item_id == item.id) | (RouteTemplateStep.output_item_id == item.id)
        ).limit(1)
    )
    if has_route_use:
        raise HTTPException(
            status_code=409,
            detail="Bu ürün rota adımlarında kullanılıyor; ilgili rotalardan kaldırılmadan silinemez.",
        )

    has_work_order_use = db.scalar(
        select(WorkOrder.id).where(WorkOrder.product_item_id == item.id).limit(1)
    ) or db.scalar(
        select(WorkOrderOperation.id).where(
            (WorkOrderOperation.input_item_id == item.id) | (WorkOrderOperation.output_item_id == item.id)
        ).limit(1)
    )
    if has_work_order_use:
        raise HTTPException(
            status_code=409,
            detail="Bu ürün üretim emirlerinde kullanılıyor; geçmiş kayıtlar nedeniyle silinemez.",
        )

    has_moves = db.scalar(select(StockMove.id).where(StockMove.item_id == item.id).limit(1))
    if has_moves or (item.stock_balance and item.stock_balance.on_hand != 0):
        raise HTTPException(
            status_code=409,
            detail="Stok hareketi veya mevcut stoğu olan ürün silinemez; kullanımda değilse pasife alın.",
        )
    db.delete(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ürün başka bir kayıtta kullanıldığı için silinemedi; önce bağlı kayıtları kaldırın.",
        ) from exc


def _audit_bom_line(
    db: Session, bom: Bom, component_item_id: int, action: str,
    old_qty: Decimal | None, new_qty: Decimal | None, actor: str,
    parent_component_item_id: int | None = None,
) -> None:
    db.add(BomAudit(
        bom_id=bom.id, product_item_id=bom.product_item_id, component_item_id=component_item_id,
        parent_component_item_id=parent_component_item_id,
        action=action, old_qty=old_qty, new_qty=new_qty, actor=actor,
    ))


def _item_reaches_product(db: Session, item_id: int, product_item_id: int) -> bool:
    """Check whether an item's BOM graph eventually consumes the requested product."""
    pending = [item_id]
    visited: set[int] = set()
    while pending:
        current = pending.pop()
        if current == product_item_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        bom_ids = db.scalars(select(Bom.id).where(Bom.product_item_id == current)).all()
        if bom_ids:
            pending.extend(db.scalars(
                select(BomLine.component_item_id).where(BomLine.bom_id.in_(bom_ids))
            ).all())
    return False


def _validate_bom_items(
    db: Session, product_item_id: int, lines: list, *, bom: Bom | None = None,
    parent_must_be_in_payload: bool = False,
) -> None:
    product = db.get(Item, product_item_id)
    if product is None or not product.active or product.item_type != "finished":
        raise HTTPException(status_code=422, detail="BOM ürünü aktif ve finished türünde olmalıdır.")

    existing = {line.id: line for line in bom.lines} if bom else {}
    incoming_by_key = {(line.parent_line_id, line.component_item_id): line for line in lines}
    incoming_by_id = {
        existing[key].id: line for key, line in incoming_by_key.items() if key in existing
    }
    for line in lines:
        component = db.get(Item, line.component_item_id)
        if component is None or not component.active:
            raise HTTPException(status_code=422, detail=f"Bileşen {line.component_item_id} aktif raw/semi ürün olmalıdır.")
        if component.id == product.id and line.parent_line_id is not None:
            raise HTTPException(status_code=422, detail="Döngü riski: BOM ürünü alt bileşen olamaz.")
        if component.id == product.id:
            raise HTTPException(status_code=422, detail="Ürün kendisinin BOM bileşeni olamaz.")
        if component.item_type not in ("raw", "semi"):
            raise HTTPException(status_code=422, detail=f"Bileşen {line.component_item_id} aktif raw/semi ürün olmalıdır.")
        if _item_reaches_product(db, component.id, product.id):
            raise HTTPException(status_code=422, detail="Döngü riski: bileşenin alt BOM'u bu ürünü içeriyor.")

        parent_id = line.parent_line_id
        if parent_id is None:
            continue
        parent = existing.get(parent_id)
        if parent is None or parent.bom_id != (bom.id if bom else None):
            raise HTTPException(status_code=422, detail="Üst bileşen aynı BOM içinde bulunmalıdır.")
        parent_input = incoming_by_key.get((parent.parent_line_id, parent.component_item_id))
        parent_item_id = parent_input.component_item_id if parent_input else parent.component_item_id
        parent_item = db.get(Item, parent_item_id)
        if parent_item is None or parent_item.item_type != "semi":
            raise HTTPException(status_code=422, detail="Alt bileşen yalnız yarı mamul satırına eklenebilir.")
        parent_operation = parent_input.operation_seq if parent_input else parent.operation_seq
        if parent_operation is None:
            raise HTTPException(status_code=422, detail="Alt bileşeni olan yarı mamule üretim operasyonu atanmalıdır.")

        if parent_must_be_in_payload and (parent.parent_line_id, parent.component_item_id) not in incoming_by_key:
            raise HTTPException(status_code=422, detail="Alt bileşenin üst satırı BOM listesinde bulunmalıdır.")

        # Walk persisted ancestors. This also prevents moving a row beneath itself.
        ancestor_id = parent.id
        ancestors: set[int] = set()
        while ancestor_id is not None:
            if ancestor_id in ancestors:
                raise HTTPException(status_code=422, detail="Döngü riski: BOM ebeveyn bağlantısı geçersiz.")
            ancestors.add(ancestor_id)
            ancestor = existing.get(ancestor_id)
            if ancestor is None:
                break
            if ancestor.component_item_id in {component.id, product.id}:
                raise HTTPException(status_code=422, detail="Döngü riski: bileşen kendi atasını veya BOM ürününü içeremez.")
            incoming_ancestor = incoming_by_id.get(ancestor_id)
            ancestor_id = incoming_ancestor.parent_line_id if incoming_ancestor else ancestor.parent_line_id
        if len(ancestors) >= 4:
            raise HTTPException(status_code=422, detail="BOM ağacı en fazla 4 seviyeyi destekler.")

def _parent_component_id(db: Session, bom: Bom, parent_line_id: int | None) -> int | None:
    if parent_line_id is None:
        return None
    parent = db.get(BomLine, parent_line_id)
    if parent is None or parent.bom_id != bom.id:
        raise HTTPException(status_code=422, detail="Üst bileşen aynı BOM içinde bulunmalıdır.")
    return parent.component_item_id


def _descendants(line: BomLine) -> list[BomLine]:
    result: list[BomLine] = []
    for child in line.children:
        result.extend(_descendants(child))
        result.append(child)
    return result


def _audit_removed_tree(db: Session, bom: Bom, line: BomLine, actor: str) -> list[BomLine]:
    removed: list[BomLine] = []

    def walk(current: BomLine, parent_component_id: int | None) -> None:
        for child in list(current.children):
            walk(child, current.component_item_id)
        _audit_bom_line(
            db, bom, current.component_item_id, "REMOVE", current.qty_per_unit, None, actor,
            parent_component_item_id=parent_component_id,
        )
        removed.append(current)

    walk(line, _parent_component_id(db, bom, line.parent_line_id))
    return removed


def _validate_package_bom(db: Session, bom: Bom) -> None:
    try:
        validate_active_package_bom(db, bom)
    except HTTPException:
        db.rollback()
        raise


def _validate_production_operation(db: Session, bom: Bom, line: BomLine, operation_seq: int | None) -> None:
    producer_id = db.scalar(select(RouteTemplateStep.id).join(RouteTemplate).where(
        RouteTemplate.product_item_id == bom.product_item_id,
        RouteTemplate.active.is_(True),
        RouteTemplateStep.seq == operation_seq,
        RouteTemplateStep.step_type == "TRANSFORM",
        RouteTemplateStep.output_item_id == line.component_item_id,
    ))
    if producer_id is None:
        raise HTTPException(status_code=422, detail="Yarı mamul için etkin rotadaki üretim operasyonunu seçin.")


def _activate_bom(db: Session, bom: Bom) -> None:
    _validate_package_bom(db, bom)
    db.query(Bom).filter(
        Bom.product_item_id == bom.product_item_id,
        Bom.id != bom.id,
        Bom.active.is_(True),
    ).update({Bom.active: False}, synchronize_session=False)
    bom.active = True


def create_bom(db: Session, data: BomCreate, actor: str = "system") -> Bom:
    if any(line.parent_line_id is not None for line in data.lines):
        raise HTTPException(status_code=422, detail="Yeni BOM satırları önce üst seviye olarak eklenmelidir.")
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
            _audit_bom_line(db, bom, line.component_item_id, "ADD", None, line.qty_per_unit, actor,
                            parent_component_item_id=None)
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
        _validate_bom_items(db, bom.product_item_id, data.lines, bom=bom, parent_must_be_in_payload=True)
        old_by_key = {(line.parent_line_id, line.component_item_id): line for line in bom.lines}
        new_by_key = {(line.parent_line_id, line.component_item_id): line for line in data.lines}
        retained_ids: set[int] = set()
        for key in old_by_key.keys() - new_by_key.keys():
            old_line = old_by_key[key]
            if old_line.id in retained_ids:
                continue
            removed = _audit_removed_tree(db, bom, old_line, actor)
            retained_ids.update(row.id for row in removed)
        if retained_ids:
            bom.lines[:] = [line for line in bom.lines if line.id not in retained_ids]
        db.flush()
        for index, line_data in enumerate(data.lines):
            key = (line_data.parent_line_id, line_data.component_item_id)
            old_line = old_by_key.get(key)
            if old_line is None or old_line.id in retained_ids:
                line = BomLine(**line_data.model_dump(), position=index)
                bom.lines.append(line)
                db.flush()
                _audit_bom_line(db, bom, line.component_item_id, "ADD", None, line.qty_per_unit, actor,
                                parent_component_item_id=_parent_component_id(db, bom, line.parent_line_id))
                continue
            if old_line.children and old_line.operation_seq != line_data.operation_seq:
                _validate_production_operation(db, bom, old_line, line_data.operation_seq)
            if (old_line.qty_per_unit != line_data.qty_per_unit
                    or old_line.operation_seq != line_data.operation_seq):
                _audit_bom_line(db, bom, old_line.component_item_id, "UPDATE", old_line.qty_per_unit,
                                line_data.qty_per_unit, actor,
                                parent_component_item_id=_parent_component_id(db, bom, old_line.parent_line_id))
            old_line.qty_per_unit = line_data.qty_per_unit
            old_line.operation_seq = line_data.operation_seq
            old_line.position = index
    if "version" in values:
        bom.version = values["version"]
    if values.get("active") is True:
        _validate_bom_items(db, bom.product_item_id, list(bom.lines))
        _activate_bom(db, bom)
    elif values.get("active") is False:
        bom.active = False
    elif bom.active:
        _validate_package_bom(db, bom)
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
                 operation_seq: int | None, actor: str, parent_line_id: int | None = None) -> Bom:
    data = BomLineInput(component_item_id=component_item_id, qty_per_unit=qty_per_unit,
                        operation_seq=operation_seq, parent_line_id=parent_line_id)
    if db.scalar(select(BomLine.id).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id.is_(parent_line_id),
        BomLine.component_item_id == component_item_id,
    )):
        raise HTTPException(status_code=422, detail="Bu bileşen aynı üst satır altında zaten var. Mevcut satırı düzenleyin.")
    if parent_line_id is not None:
        parent = db.get(BomLine, parent_line_id)
        if parent is None or parent.bom_id != bom.id:
            raise HTTPException(status_code=422, detail="Üst bileşen aynı BOM içinde bulunmalıdır.")
        _validate_bom_items(db, bom.product_item_id, [data], bom=bom)
    else:
        _validate_bom_items(db, bom.product_item_id, [data])
    position = db.scalar(select(BomLine.position).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id.is_(parent_line_id)
    ).order_by(BomLine.position.desc()).limit(1))
    line = BomLine(**data.model_dump(), position=(position + 1 if position is not None else 0))
    bom.lines.append(line)
    db.flush()
    _audit_bom_line(db, bom, component_item_id, "ADD", None, qty_per_unit, actor,
                    parent_component_item_id=_parent_component_id(db, bom, parent_line_id))
    if bom.active:
        _validate_package_bom(db, bom)
    db.commit()
    return db.scalars(select(Bom).options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
                      .where(Bom.id == bom.id)).unique().one()


def update_bom_line(db: Session, bom: Bom, line: BomLine, qty_per_unit: Decimal,
                     operation_seq: int | None, actor: str, parent_line_id: int | None = None) -> Bom:
    data = BomLineInput(component_item_id=line.component_item_id, qty_per_unit=qty_per_unit,
                        operation_seq=operation_seq, parent_line_id=parent_line_id)
    if line.children and line.operation_seq != operation_seq:
        _validate_production_operation(db, bom, line, operation_seq)
    _validate_bom_items(db, bom.product_item_id, [data], bom=bom)
    duplicate = db.scalar(select(BomLine.id).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id.is_(parent_line_id),
        BomLine.component_item_id == line.component_item_id, BomLine.id != line.id,
    ))
    if duplicate:
        raise HTTPException(status_code=422, detail="Bu bileşen aynı üst satır altında zaten var.")
    if line.qty_per_unit != qty_per_unit or line.operation_seq != operation_seq or line.parent_line_id != parent_line_id:
        _audit_bom_line(db, bom, line.component_item_id, "UPDATE", line.qty_per_unit, qty_per_unit, actor,
                        parent_component_item_id=_parent_component_id(db, bom, line.parent_line_id))
        line.qty_per_unit = qty_per_unit
        line.operation_seq = operation_seq
        line.parent_line_id = parent_line_id
        if bom.active:
            _validate_package_bom(db, bom)
        db.commit()
    return db.scalars(select(Bom).options(joinedload(Bom.product), joinedload(Bom.lines).joinedload(BomLine.component))
                      .where(Bom.id == bom.id)).unique().one()


def delete_bom_line(db: Session, bom: Bom, line: BomLine, actor: str) -> None:
    _audit_removed_tree(db, bom, line, actor)
    db.delete(line)
    db.flush()
    siblings = db.scalars(select(BomLine).where(
        BomLine.bom_id == bom.id, BomLine.parent_line_id.is_(line.parent_line_id)
    ).order_by(BomLine.position, BomLine.id)).all()
    for position, remaining in enumerate(siblings):
        remaining.position = position
    if bom.active:
        _validate_package_bom(db, bom)
    db.commit()


def move_bom_line(db: Session, bom: Bom, line: BomLine, direction: int, actor: str) -> None:
    ordered = db.scalars(select(BomLine).where(BomLine.bom_id == bom.id,
                                               BomLine.parent_line_id.is_(line.parent_line_id),
                                               BomLine.operation_seq == line.operation_seq)
                         .order_by(BomLine.position, BomLine.id)).all()
    index = ordered.index(line)
    target = index + direction
    if target < 0 or target >= len(ordered):
        return
    neighbor = ordered[target]
    line.position, neighbor.position = neighbor.position, line.position
    _audit_bom_line(db, bom, line.component_item_id, "REORDER", line.qty_per_unit, line.qty_per_unit, actor,
                    parent_component_item_id=_parent_component_id(db, bom, line.parent_line_id))
    db.commit()


def delete_bom(db: Session, bom: Bom, actor: str = "system") -> None:
    if bom.active:
        raise HTTPException(status_code=409, detail="Aktif BOM silinemez; önce pasife alın.")
    if db.scalar(select(WorkOrder.id).where(WorkOrder.bom_id == bom.id).limit(1)):
        raise HTTPException(status_code=409, detail="Üretim emrinde kullanılmış BOM silinemez; geçmiş kayıtları korumak için pasife alın.")

    # Preserve a removal audit for every row, including nested components,
    # before the ORM cascades the complete BOM tree.
    for line in list(bom.lines):
        _audit_removed_tree(db, bom, line, actor)
    db.delete(bom)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Bu BOM geçmiş kayıtlarda kullanıldığı için silinemiyor.") from exc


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

