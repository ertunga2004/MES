"""Add item, BOM, and stock tables."""

from alembic import op
import sqlalchemy as sa

revision = "0002_items_boms_stock"
down_revision = "0001_initial_work_center"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("uom", sa.String(length=16), nullable=False),
        sa.Column("item_type", sa.String(length=16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.CheckConstraint("item_type IN ('raw', 'semi', 'finished')", name="ck_items_item_type"),
        sa.UniqueConstraint("code", name="uq_items_code"),
    )

    op.create_table(
        "boms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_item_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["product_item_id"], ["items.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("product_item_id", "version", name="uq_boms_product_version"),
    )
    op.create_index(
        "uq_boms_active_product",
        "boms",
        ["product_item_id"],
        unique=True,
        sqlite_where=sa.text("active = 1"),
        postgresql_where=sa.text("active = true"),
    )

    op.create_table(
        "bom_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bom_id", sa.Integer(), nullable=False),
        sa.Column("component_item_id", sa.Integer(), nullable=False),
        sa.Column("qty_per_unit", sa.Numeric(14, 4), nullable=False),
        sa.CheckConstraint("qty_per_unit > 0", name="ck_bom_lines_qty_positive"),
        sa.ForeignKeyConstraint(["bom_id"], ["boms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["component_item_id"], ["items.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("bom_id", "component_item_id", name="uq_bom_lines_component"),
    )

    op.create_table(
        "stock_balances",
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("on_hand", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("item_id"),
    )

    op.create_table(
        "stock_moves",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("qty", sa.Numeric(14, 4), nullable=False),
        sa.Column("move_type", sa.String(length=16), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=True),
        sa.Column("ref_id", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.CheckConstraint("move_type IN ('RECEIPT', 'ISSUE', 'ADJUSTMENT')", name="ck_stock_moves_type"),
        sa.CheckConstraint(
            "(move_type = 'RECEIPT' AND qty > 0) OR "
            "(move_type = 'ISSUE' AND qty < 0) OR "
            "(move_type = 'ADJUSTMENT' AND qty != 0)",
            name="ck_stock_moves_qty_sign",
        ),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("idempotency_key", name="uq_stock_moves_idempotency_key"),
    )
    op.create_index("ix_stock_moves_item_created", "stock_moves", ["item_id", "created_at"])
    op.create_index("ix_stock_moves_ref", "stock_moves", ["ref_type", "ref_id"])


def downgrade() -> None:
    op.drop_index("ix_stock_moves_ref", table_name="stock_moves")
    op.drop_index("ix_stock_moves_item_created", table_name="stock_moves")
    op.drop_table("stock_moves")
    op.drop_table("stock_balances")
    op.drop_table("bom_lines")
    op.drop_index("uq_boms_active_product", table_name="boms")
    op.drop_table("boms")
    op.drop_table("items")

