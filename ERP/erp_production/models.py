"""ERP master data and inventory models."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp_production.db import Base


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    mes_station_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    operations: Mapped[list["StationOperation"]] = relationship(
        back_populates="station", order_by="StationOperation.name"
    )


class StationOperation(Base):
    __tablename__ = "station_operations"
    __table_args__ = (
        UniqueConstraint("name", name="uq_station_operations_name"),
        CheckConstraint("package_size IS NULL OR package_size IN ('P1', 'P2', 'P3')", name="ck_station_operations_package_size"),
        CheckConstraint(
            "(package_size IS NULL AND box_qty_per_package IS NULL) OR "
            "(package_size = 'P1' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 1) OR "
            "(package_size = 'P2' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 2) OR "
            "(package_size = 'P3' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 3)",
            name="ck_station_operations_package_ratio",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    package_size: Mapped[str | None] = mapped_column(String(8))
    box_qty_per_package: Mapped[int | None] = mapped_column(Integer)

    station: Mapped[Station] = relationship(back_populates="operations")

    @property
    def station_code(self) -> str:
        return self.station.code

    @property
    def station_name(self) -> str:
        return self.station.name


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("item_type IN ('raw', 'semi', 'finished')", name="ck_items_item_type"),
        CheckConstraint(
            "(package_size IS NULL AND package_box_item_id IS NULL AND box_equivalent IS NULL AND minimum_stock IS NULL) OR "
            "(package_size = 'P1' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 1 AND minimum_stock IS NOT NULL AND minimum_stock >= 0) OR "
            "(package_size = 'P2' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 2 AND minimum_stock IS NOT NULL AND minimum_stock >= 0) OR "
            "(package_size = 'P3' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 3 AND minimum_stock IS NOT NULL AND minimum_stock >= 0)",
            name="ck_items_package_metadata",
        ),
        Index("ix_items_package_box_item_id", "package_box_item_id"),
        UniqueConstraint("code", name="uq_items_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    uom: Mapped[str] = mapped_column(String(16), nullable=False)
    item_type: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    package_size: Mapped[str | None] = mapped_column(String(8))
    package_box_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("items.id", ondelete="RESTRICT", name="fk_items_package_box_item_id_items")
    )
    box_equivalent: Mapped[int | None] = mapped_column(Integer)
    minimum_stock: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    stock_balance: Mapped["StockBalance"] = relationship(back_populates="item", cascade="all, delete-orphan")
    package_box_item: Mapped["Item | None"] = relationship(
        foreign_keys=[package_box_item_id], remote_side="Item.id", back_populates="package_products",
    )
    package_products: Mapped[list["Item"]] = relationship(
        foreign_keys=[package_box_item_id], back_populates="package_box_item",
    )


class Bom(Base):
    __tablename__ = "boms"
    __table_args__ = (
        UniqueConstraint("product_item_id", "version", name="uq_boms_product_version"),
        Index(
            "uq_boms_active_product",
            "product_item_id",
            unique=True,
            sqlite_where=text("active = 1"),
            postgresql_where=text("active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    product: Mapped[Item] = relationship(foreign_keys=[product_item_id])
    lines: Mapped[list["BomLine"]] = relationship(
        back_populates="bom", cascade="all, delete-orphan", order_by="BomLine.position, BomLine.id"
    )


class BomLine(Base):
    __tablename__ = "bom_lines"
    __table_args__ = (
        Index(
            "uq_bom_lines_root_component", "bom_id", "component_item_id", unique=True,
            sqlite_where=text("parent_line_id IS NULL"), postgresql_where=text("parent_line_id IS NULL"),
        ),
        Index(
            "uq_bom_lines_child_component", "parent_line_id", "component_item_id", unique=True,
            sqlite_where=text("parent_line_id IS NOT NULL"), postgresql_where=text("parent_line_id IS NOT NULL"),
        ),
        CheckConstraint("qty_per_unit > 0", name="ck_bom_lines_qty_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bom_id: Mapped[int] = mapped_column(ForeignKey("boms.id", ondelete="CASCADE"), nullable=False)
    parent_line_id: Mapped[int | None] = mapped_column(ForeignKey("bom_lines.id", ondelete="CASCADE"))
    component_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    qty_per_unit: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    operation_seq: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    bom: Mapped[Bom] = relationship(back_populates="lines")
    component: Mapped[Item] = relationship(foreign_keys=[component_item_id])
    parent: Mapped["BomLine | None"] = relationship(
        back_populates="children", remote_side="BomLine.id", foreign_keys=[parent_line_id]
    )
    children: Mapped[list["BomLine"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan", passive_deletes=True,
        order_by="BomLine.position, BomLine.id",
    )


class BomAudit(Base):
    __tablename__ = "bom_audits"
    __table_args__ = (Index("ix_bom_audits_bom_created", "bom_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bom_id: Mapped[int | None] = mapped_column(Integer)
    product_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    component_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_component_item_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    old_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    new_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class StockBalance(Base):
    __tablename__ = "stock_balances"

    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("0"))

    item: Mapped[Item] = relationship(back_populates="stock_balance")


class StockMove(Base):
    __tablename__ = "stock_moves"
    __table_args__ = (
        CheckConstraint("move_type IN ('RECEIPT', 'ISSUE', 'ADJUSTMENT', 'SCRAP')", name="ck_stock_moves_type"),
        CheckConstraint(
            "(move_type = 'RECEIPT' AND qty > 0) OR "
            "(move_type = 'ISSUE' AND qty < 0) OR "
            "(move_type = 'ADJUSTMENT' AND qty != 0) OR (move_type = 'SCRAP' AND qty < 0)",
            name="ck_stock_moves_qty_sign",
        ),
        Index("ix_stock_moves_item_created", "item_id", "created_at"),
        Index("ix_stock_moves_ref", "ref_type", "ref_id"),
        UniqueConstraint("idempotency_key", name="uq_stock_moves_idempotency_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    move_type: Mapped[str] = mapped_column(String(16), nullable=False)
    ref_type: Mapped[str | None] = mapped_column(String(32))
    ref_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(160))

    item: Mapped[Item] = relationship()


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (
        CheckConstraint("target_qty > 0", name="ck_work_orders_target_positive"),
        CheckConstraint("completed_qty >= 0", name="ck_work_orders_completed_nonnegative"),
        CheckConstraint(
            "status IN ('DRAFT', 'PLANNED', 'RELEASED', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'CLOSED', 'CANCELLED')",
            name="ck_work_orders_status",
        ),
        CheckConstraint(
            "mes_sync_status IN ('PENDING', 'SYNCED', 'FAILED', 'WARNING')",
            name="ck_work_orders_sync_status",
        ),
        Index("ix_work_orders_status_planned", "status", "planned_start"),
        Index("ix_work_orders_station_status", "station_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wo_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    mes_job_id: Mapped[str] = mapped_column(String(39), unique=True, nullable=False)
    product_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    bom_id: Mapped[int] = mapped_column(ForeignKey("boms.id", ondelete="RESTRICT"), nullable=False)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False)
    target_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    mes_sync_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    reconciliation_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stock_mismatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    target_exceeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reconciled_completed_qty: Mapped[int | None] = mapped_column(Integer)
    last_reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    product: Mapped[Item] = relationship(foreign_keys=[product_item_id])
    bom: Mapped[Bom] = relationship(foreign_keys=[bom_id])
    station: Mapped[Station] = relationship(foreign_keys=[station_id])
    events: Mapped[list["WorkOrderEvent"]] = relationship(
        back_populates="work_order", cascade="all, delete-orphan", order_by="WorkOrderEvent.id"
    )
    outbox: Mapped[list["MesOutbox"]] = relationship(
        back_populates="work_order", cascade="all, delete-orphan", order_by="MesOutbox.id"
    )
    operations: Mapped[list["WorkOrderOperation"]] = relationship(
        back_populates="work_order", cascade="all, delete-orphan", order_by="WorkOrderOperation.seq"
    )


class RouteTemplate(Base):
    __tablename__ = "route_templates"
    __table_args__ = (
        UniqueConstraint("product_item_id", "version", name="uq_route_templates_product_version"),
        Index(
            "uq_route_templates_active_product", "product_item_id", unique=True,
            sqlite_where=text("active = 1"), postgresql_where=text("active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    product: Mapped[Item] = relationship(foreign_keys=[product_item_id])
    steps: Mapped[list["RouteTemplateStep"]] = relationship(
        back_populates="template", cascade="all, delete-orphan", order_by="RouteTemplateStep.seq"
    )


class RouteTemplateStep(Base):
    __tablename__ = "route_template_steps"
    __table_args__ = (
        UniqueConstraint("route_template_id", "seq", name="uq_route_template_steps_seq"),
        UniqueConstraint("route_template_id", "operation_id", name="uq_route_template_steps_operation"),
        CheckConstraint("seq > 0 AND seq % 10 = 0", name="ck_route_template_steps_seq_positive"),
        CheckConstraint("step_type IN ('TRANSFORM', 'PASS_THROUGH')", name="ck_route_template_steps_type"),
        CheckConstraint("input_qty_per_output > 0", name="ck_route_template_steps_ratio_positive"),
        CheckConstraint("input_qty > 0", name="ck_route_template_steps_input_qty_positive"),
        CheckConstraint("output_qty > 0", name="ck_route_template_steps_output_qty_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route_template_id: Mapped[int] = mapped_column(ForeignKey("route_templates.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_id: Mapped[int] = mapped_column(ForeignKey("station_operations.id", ondelete="RESTRICT"), nullable=False)
    instructions: Mapped[str | None] = mapped_column(String(2000))
    step_type: Mapped[str] = mapped_column(String(16), nullable=False)
    input_item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"))
    output_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    input_qty_per_output: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))
    input_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))
    output_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))

    template: Mapped[RouteTemplate] = relationship(back_populates="steps")
    operation: Mapped[StationOperation] = relationship()
    input_item: Mapped[Item | None] = relationship(foreign_keys=[input_item_id])
    output_item: Mapped[Item] = relationship(foreign_keys=[output_item_id])


class WorkOrderOperation(Base):
    __tablename__ = "work_order_operations"
    __table_args__ = (
        CheckConstraint(
            "(package_size IS NULL AND box_qty_per_package IS NULL) OR "
            "(package_size = 'P1' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 1) OR "
            "(package_size = 'P2' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 2) OR "
            "(package_size = 'P3' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 3)",
            name="ck_work_order_operations_package_ratio",
        ),
        UniqueConstraint("work_order_id", "seq", name="uq_work_order_operations_seq"),
        UniqueConstraint("mes_job_id", name="uq_work_order_operations_mes_job_id"),
        CheckConstraint("step_type IN ('TRANSFORM', 'PASS_THROUGH')", name="ck_work_order_operations_type"),
        CheckConstraint("target_qty > 0", name="ck_work_order_operations_target_positive"),
        CheckConstraint("completed_qty >= 0 AND scrap_qty >= 0", name="ck_work_order_operations_counts_nonnegative"),
        CheckConstraint("input_qty_per_output > 0", name="ck_work_order_operations_ratio_positive"),
        CheckConstraint("input_qty > 0", name="ck_work_order_operations_input_qty_positive"),
        CheckConstraint("output_qty > 0", name="ck_work_order_operations_output_qty_positive"),
        CheckConstraint(
            "status IN ('PLANNED', 'RELEASED', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'CLOSED', 'CANCELLED')",
            name="ck_work_order_operations_status",
        ),
        CheckConstraint("mes_sync_status IN ('PENDING', 'SYNCED', 'FAILED', 'WARNING')", name="ck_work_order_operations_sync_status"),
        Index("ix_work_order_operations_station_status", "station_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False)
    route_template_step_id: Mapped[int | None] = mapped_column(ForeignKey("route_template_steps.id", ondelete="SET NULL"))
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="RESTRICT"), nullable=False)
    operation_name: Mapped[str] = mapped_column(String(80), nullable=False)
    instructions: Mapped[str | None] = mapped_column(String(2000))
    step_type: Mapped[str] = mapped_column(String(16), nullable=False)
    input_item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"))
    output_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False)
    input_qty_per_output: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))
    input_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))
    output_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("1"))
    package_size: Mapped[str | None] = mapped_column(String(8))
    box_qty_per_package: Mapped[int | None] = mapped_column(Integer)
    mes_job_id: Mapped[str] = mapped_column(String(39), nullable=False)
    target_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scrap_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PLANNED")
    mes_sync_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    reconciliation_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stock_mismatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    target_exceeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    work_order: Mapped[WorkOrder] = relationship(back_populates="operations")
    route_template_step: Mapped[RouteTemplateStep | None] = relationship()
    station: Mapped[Station] = relationship()
    input_item: Mapped[Item | None] = relationship(foreign_keys=[input_item_id])
    output_item: Mapped[Item] = relationship(foreign_keys=[output_item_id])


class OperationScrap(Base):
    __tablename__ = "operation_scrap"
    __table_args__ = (UniqueConstraint("request_id", name="uq_operation_scrap_request_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    operation_id: Mapped[int] = mapped_column(ForeignKey("work_order_operations.id", ondelete="CASCADE"), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    operation: Mapped[WorkOrderOperation] = relationship()


class StationSnapshot(Base):
    __tablename__ = "station_snapshots"

    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(128), nullable=False)

    station: Mapped[Station] = relationship()


class WorkOrderEvent(Base):
    __tablename__ = "work_order_events"
    __table_args__ = (Index("ix_work_order_events_order_created", "work_order_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    work_order: Mapped[WorkOrder] = relationship(back_populates="events")


class MesInbox(Base):
    __tablename__ = "mes_inbox"
    __table_args__ = (
        Index("ix_mes_inbox_result_received", "result", "received_at"),
        Index("ix_mes_inbox_job_received", "work_order_id", "received_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_event_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id", ondelete="SET NULL"))
    operation_id: Mapped[int | None] = mapped_column(ForeignKey("work_order_operations.id", ondelete="SET NULL"))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    error: Mapped[str | None] = mapped_column(String(1000))

    work_order: Mapped[WorkOrder | None] = relationship()


class MesReconciliation(Base):
    __tablename__ = "mes_reconciliations"
    __table_args__ = (Index("ix_mes_reconciliations_order_created", "work_order_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    erp_completed_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    mes_completed_qty: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (Index("ix_import_batches_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    entity: Mapped[str] = mapped_column(String(32), nullable=False)
    rows: Mapped[list] = mapped_column(JSON, nullable=False)
    errors: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PREVIEW")
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class MesOutbox(Base):
    __tablename__ = "mes_outbox"
    __table_args__ = (
        CheckConstraint("command IN ('RELEASE', 'RELEASE_ROUTE', 'PAUSE', 'CLOSE')", name="ck_mes_outbox_command"),
        CheckConstraint(
            "status IN ('PENDING', 'IN_FLIGHT', 'ACCEPTED', 'APPLIED', 'FAILED', 'CANCELLED')",
            name="ck_mes_outbox_status",
        ),
        Index("ix_mes_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_mes_outbox_order_status", "work_order_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False)
    operation_id: Mapped[int | None] = mapped_column(ForeignKey("work_order_operations.id", ondelete="CASCADE"))
    command: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    pilot_materials: Mapped[dict | None] = mapped_column(JSON)
    response_payload: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    work_order: Mapped[WorkOrder] = relationship(back_populates="outbox")

