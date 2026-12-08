"""Add package SKU metadata and immutable work-order operation snapshots."""

from alembic import op
import sqlalchemy as sa


revision = "0017_package_item_operation_metadata"
down_revision = "0016_station_operation_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("package_size", sa.String(length=8), nullable=True))
        batch.add_column(sa.Column("package_box_item_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("box_equivalent", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("minimum_stock", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_items_package_box_item_id_items", "items", ["package_box_item_id"], ["id"],
            ondelete="RESTRICT",
        )
        batch.create_check_constraint(
            "ck_items_package_metadata",
            "(package_size IS NULL AND package_box_item_id IS NULL AND box_equivalent IS NULL AND minimum_stock IS NULL) OR "
            "(package_size = 'P1' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 1 AND minimum_stock IS NOT NULL AND minimum_stock >= 0) OR "
            "(package_size = 'P2' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 2 AND minimum_stock IS NOT NULL AND minimum_stock >= 0) OR "
            "(package_size = 'P3' AND package_box_item_id IS NOT NULL AND box_equivalent IS NOT NULL AND box_equivalent = 3 AND minimum_stock IS NOT NULL AND minimum_stock >= 0)",
        )
    op.create_index("ix_items_package_box_item_id", "items", ["package_box_item_id"])

    with op.batch_alter_table("station_operations") as batch:
        batch.add_column(sa.Column("package_size", sa.String(length=8), nullable=True))
        batch.add_column(sa.Column("box_qty_per_package", sa.Integer(), nullable=True))
        batch.create_check_constraint(
            "ck_station_operations_package_size",
            "package_size IS NULL OR package_size IN ('P1', 'P2', 'P3')",
        )
        batch.create_check_constraint(
            "ck_station_operations_package_ratio",
            "(package_size IS NULL AND box_qty_per_package IS NULL) OR "
            "(package_size = 'P1' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 1) OR "
            "(package_size = 'P2' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 2) OR "
            "(package_size = 'P3' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 3)",
        )

    with op.batch_alter_table("work_order_operations") as batch:
        batch.add_column(sa.Column("package_size", sa.String(length=8), nullable=True))
        batch.add_column(sa.Column("box_qty_per_package", sa.Integer(), nullable=True))
        batch.create_check_constraint(
            "ck_work_order_operations_package_ratio",
            "(package_size IS NULL AND box_qty_per_package IS NULL) OR "
            "(package_size = 'P1' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 1) OR "
            "(package_size = 'P2' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 2) OR "
            "(package_size = 'P3' AND box_qty_per_package IS NOT NULL AND box_qty_per_package = 3)",
        )


def downgrade() -> None:
    with op.batch_alter_table("work_order_operations") as batch:
        batch.drop_constraint("ck_work_order_operations_package_ratio", type_="check")
        batch.drop_column("box_qty_per_package")
        batch.drop_column("package_size")

    with op.batch_alter_table("station_operations") as batch:
        batch.drop_constraint("ck_station_operations_package_ratio", type_="check")
        batch.drop_constraint("ck_station_operations_package_size", type_="check")
        batch.drop_column("box_qty_per_package")
        batch.drop_column("package_size")

    op.drop_index("ix_items_package_box_item_id", table_name="items")
    with op.batch_alter_table("items") as batch:
        batch.drop_constraint("ck_items_package_metadata", type_="check")
        batch.drop_constraint("fk_items_package_box_item_id_items", type_="foreignkey")
        batch.drop_column("minimum_stock")
        batch.drop_column("box_equivalent")
        batch.drop_column("package_box_item_id")
        batch.drop_column("package_size")
