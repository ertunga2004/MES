"""Add production work centers, route snapshots, operations, and station state."""

from alembic import op
import sqlalchemy as sa

revision = "0008_multi_center_routing"
down_revision = "0007_import_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE work_centers SET mes_station_key = 'giyotin' WHERE code = 'GIYOTIN-01'"))
    op.bulk_insert(
        sa.table(
            "work_centers",
            sa.column("code", sa.String()),
            sa.column("name", sa.String()),
            sa.column("mes_station_key", sa.String()),
            sa.column("active", sa.Boolean()),
        ),
        [
            {"code": "BANTLAMA-01", "name": "Bantlama", "mes_station_key": "bantlama", "active": True},
            {"code": "KAPLAMA-01", "name": "Kaplama", "mes_station_key": "kaplama", "active": True},
            {"code": "KONVEYOR-01", "name": "Konveyör", "mes_station_key": "konveyor", "active": True},
            {"code": "PAKETLEME-01", "name": "Paketleme", "mes_station_key": "paketleme", "active": True},
        ],
    )
    op.add_column("bom_lines", sa.Column("operation_seq", sa.Integer(), nullable=True))
    with op.batch_alter_table("bom_lines") as batch:
        batch.drop_constraint("uq_bom_lines_component", type_="unique")
        batch.create_unique_constraint("uq_bom_lines_component_operation", ["bom_id", "component_item_id", "operation_seq"])
    with op.batch_alter_table("stock_moves") as batch:
        batch.drop_constraint("ck_stock_moves_type", type_="check")
        batch.drop_constraint("ck_stock_moves_qty_sign", type_="check")
        batch.create_check_constraint("ck_stock_moves_type", "move_type IN ('RECEIPT', 'ISSUE', 'ADJUSTMENT', 'SCRAP')")
        batch.create_check_constraint(
            "ck_stock_moves_qty_sign",
            "(move_type = 'RECEIPT' AND qty > 0) OR "
            "(move_type = 'ISSUE' AND qty < 0) OR "
            "(move_type = 'ADJUSTMENT' AND qty != 0) OR (move_type = 'SCRAP' AND qty < 0)",
        )

    op.create_table(
        "route_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("product_item_id", "version", name="uq_route_templates_product_version"),
    )
    op.create_index(
        "uq_route_templates_active_product", "route_templates", ["product_item_id"], unique=True,
        sqlite_where=sa.text("active = 1"), postgresql_where=sa.text("active = true"),
    )
    op.create_table(
        "route_template_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("route_template_id", sa.Integer(), sa.ForeignKey("route_templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("work_center_id", sa.Integer(), sa.ForeignKey("work_centers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("step_type", sa.String(16), nullable=False),
        sa.Column("input_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT")),
        sa.Column("output_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("input_qty_per_output", sa.Numeric(14, 4), nullable=False, server_default="1"),
        sa.UniqueConstraint("route_template_id", "seq", name="uq_route_template_steps_seq"),
        sa.CheckConstraint("seq > 0", name="ck_route_template_steps_seq_positive"),
        sa.CheckConstraint("step_type IN ('TRANSFORM', 'PASS_THROUGH')", name="ck_route_template_steps_type"),
        sa.CheckConstraint("input_qty_per_output > 0", name="ck_route_template_steps_ratio_positive"),
    )
    op.create_table(
        "work_order_operations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("work_order_id", sa.Integer(), sa.ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("route_template_step_id", sa.Integer(), sa.ForeignKey("route_template_steps.id", ondelete="SET NULL")),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("work_center_id", sa.Integer(), sa.ForeignKey("work_centers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("step_type", sa.String(16), nullable=False),
        sa.Column("input_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT")),
        sa.Column("output_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("input_qty_per_output", sa.Numeric(14, 4), nullable=False, server_default="1"),
        sa.Column("mes_job_id", sa.String(39), nullable=False),
        sa.Column("target_qty", sa.Integer(), nullable=False),
        sa.Column("completed_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scrap_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="PLANNED"),
        sa.Column("mes_sync_status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("reconciliation_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stock_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("target_exceeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("work_order_id", "seq", name="uq_work_order_operations_seq"),
        sa.UniqueConstraint("mes_job_id", name="uq_work_order_operations_mes_job_id"),
        sa.CheckConstraint("step_type IN ('TRANSFORM', 'PASS_THROUGH')", name="ck_work_order_operations_type"),
        sa.CheckConstraint("target_qty > 0", name="ck_work_order_operations_target_positive"),
        sa.CheckConstraint("completed_qty >= 0 AND scrap_qty >= 0", name="ck_work_order_operations_counts_nonnegative"),
        sa.CheckConstraint("input_qty_per_output > 0", name="ck_work_order_operations_ratio_positive"),
        sa.CheckConstraint("status IN ('PLANNED', 'RELEASED', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'CLOSED', 'CANCELLED')", name="ck_work_order_operations_status"),
        sa.CheckConstraint("mes_sync_status IN ('PENDING', 'SYNCED', 'FAILED', 'WARNING')", name="ck_work_order_operations_sync_status"),
    )
    op.create_index("ix_work_order_operations_center_status", "work_order_operations", ["work_center_id", "status"])
    op.create_table(
        "operation_scrap",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("work_order_operations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("request_id", name="uq_operation_scrap_request_id"),
        sa.CheckConstraint("qty > 0", name="ck_operation_scrap_qty_positive"),
    )
    op.create_table(
        "station_snapshots",
        sa.Column("work_center_id", sa.Integer(), sa.ForeignKey("work_centers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_event_id", sa.String(128), nullable=False),
    )
    with op.batch_alter_table("mes_outbox") as batch:
        batch.add_column(sa.Column("operation_id", sa.Integer(), sa.ForeignKey(
            "work_order_operations.id", ondelete="CASCADE", name="fk_mes_outbox_operation_id"
        )))
    with op.batch_alter_table("mes_inbox") as batch:
        batch.add_column(sa.Column("operation_id", sa.Integer(), sa.ForeignKey(
            "work_order_operations.id", ondelete="SET NULL", name="fk_mes_inbox_operation_id"
        )))
    op.create_index("ix_mes_outbox_operation_status", "mes_outbox", ["operation_id", "status"])

    # Keep each existing MES job identifier and ledger link; migration creates one legacy operation per order.
    if bind.dialect.name == "sqlite":
        insert_sql = sa.text(
            """INSERT INTO work_order_operations
               (work_order_id, seq, work_center_id, step_type, output_item_id, input_qty_per_output,
                mes_job_id, target_qty, completed_qty, scrap_qty, status, mes_sync_status,
                reconciliation_flag, stock_mismatch, target_exceeded, released_at, closed_at, version)
               SELECT wo.id, 10, wo.work_center_id, 'TRANSFORM', wo.product_item_id, 1,
                      wo.mes_job_id, wo.target_qty, wo.completed_qty, 0,
                      CASE WHEN wo.status = 'DRAFT' THEN 'PLANNED' ELSE wo.status END,
                      wo.mes_sync_status, wo.reconciliation_flag, wo.stock_mismatch, wo.target_exceeded,
                      wo.released_at, wo.closed_at, wo.version FROM work_orders wo"""
        )
    else:
        insert_sql = sa.text(
            """INSERT INTO work_order_operations
               (work_order_id, seq, work_center_id, step_type, output_item_id, input_qty_per_output,
                mes_job_id, target_qty, completed_qty, scrap_qty, status, mes_sync_status,
                reconciliation_flag, stock_mismatch, target_exceeded, released_at, closed_at, version)
               SELECT wo.id, 10, wo.work_center_id, 'TRANSFORM', wo.product_item_id, 1,
                      wo.mes_job_id, wo.target_qty, wo.completed_qty, 0,
                      CASE WHEN wo.status = 'DRAFT' THEN 'PLANNED' ELSE wo.status END,
                      wo.mes_sync_status, wo.reconciliation_flag, wo.stock_mismatch, wo.target_exceeded,
                      wo.released_at, wo.closed_at, wo.version FROM work_orders wo"""
        )
    bind.execute(insert_sql)
    bind.execute(sa.text(
        "UPDATE mes_outbox SET operation_id = (SELECT id FROM work_order_operations opx WHERE opx.work_order_id = mes_outbox.work_order_id AND opx.seq = 10)"
    ))


def downgrade() -> None:
    op.drop_index("ix_mes_outbox_operation_status", table_name="mes_outbox")
    op.drop_column("mes_inbox", "operation_id")
    op.drop_column("mes_outbox", "operation_id")
    op.drop_table("station_snapshots")
    op.drop_table("operation_scrap")
    op.drop_index("ix_work_order_operations_center_status", table_name="work_order_operations")
    op.drop_table("work_order_operations")
    op.drop_table("route_template_steps")
    op.drop_index("uq_route_templates_active_product", table_name="route_templates")
    op.drop_table("route_templates")
    with op.batch_alter_table("bom_lines") as batch:
        batch.drop_constraint("uq_bom_lines_component_operation", type_="unique")
        batch.create_unique_constraint("uq_bom_lines_component", ["bom_id", "component_item_id"])
    op.drop_column("bom_lines", "operation_seq")
    with op.batch_alter_table("stock_moves") as batch:
        batch.drop_constraint("ck_stock_moves_type", type_="check")
        batch.drop_constraint("ck_stock_moves_qty_sign", type_="check")
        batch.create_check_constraint("ck_stock_moves_type", "move_type IN ('RECEIPT', 'ISSUE', 'ADJUSTMENT')")
        batch.create_check_constraint(
            "ck_stock_moves_qty_sign",
            "(move_type = 'RECEIPT' AND qty > 0) OR "
            "(move_type = 'ISSUE' AND qty < 0) OR (move_type = 'ADJUSTMENT' AND qty != 0)",
        )
    op.execute(sa.text("UPDATE work_centers SET mes_station_key = 'GIYOTIN-01' WHERE code = 'GIYOTIN-01'"))
    for code in ("BANTLAMA-01", "KAPLAMA-01", "KONVEYOR-01", "PAKETLEME-01"):
        op.execute(sa.text("DELETE FROM work_centers WHERE code = :code").bindparams(code=code))
