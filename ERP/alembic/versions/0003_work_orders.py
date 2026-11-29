"""Add work orders and immutable transition audit events."""

from alembic import op
import sqlalchemy as sa

revision = "0003_work_orders"
down_revision = "0002_items_boms_stock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("wo_no", sa.String(length=64), nullable=False),
        sa.Column("mes_job_id", sa.String(length=39), nullable=False),
        sa.Column("product_item_id", sa.Integer(), nullable=False),
        sa.Column("bom_id", sa.Integer(), nullable=False),
        sa.Column("work_center_id", sa.Integer(), nullable=False),
        sa.Column("target_qty", sa.Integer(), nullable=False),
        sa.Column("completed_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="DRAFT"),
        sa.Column("mes_sync_status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("reconciliation_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stock_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("target_exceeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reconciled_completed_qty", sa.Integer(), nullable=True),
        sa.Column("last_reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.CheckConstraint("target_qty > 0", name="ck_work_orders_target_positive"),
        sa.CheckConstraint("completed_qty >= 0", name="ck_work_orders_completed_nonnegative"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PLANNED', 'RELEASED', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'CLOSED', 'CANCELLED')",
            name="ck_work_orders_status",
        ),
        sa.CheckConstraint(
            "mes_sync_status IN ('PENDING', 'SYNCED', 'FAILED', 'WARNING')",
            name="ck_work_orders_sync_status",
        ),
        sa.ForeignKeyConstraint(["product_item_id"], ["items.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bom_id"], ["boms.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["work_center_id"], ["work_centers.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("wo_no", name="uq_work_orders_wo_no"),
        sa.UniqueConstraint("mes_job_id", name="uq_work_orders_mes_job_id"),
    )
    op.create_index("ix_work_orders_status_planned", "work_orders", ["status", "planned_start"])
    op.create_index("ix_work_orders_center_status", "work_orders", ["work_center_id", "status"])

    op.create_table(
        "work_order_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=True),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_work_order_events_order_created", "work_order_events", ["work_order_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_work_order_events_order_created", table_name="work_order_events")
    op.drop_table("work_order_events")
    op.drop_index("ix_work_orders_center_status", table_name="work_orders")
    op.drop_index("ix_work_orders_status_planned", table_name="work_orders")
    op.drop_table("work_orders")

