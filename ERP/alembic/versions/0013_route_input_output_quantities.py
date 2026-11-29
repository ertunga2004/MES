"""Store route input and output quantities separately."""

from alembic import op
import sqlalchemy as sa

revision = "0013_route_input_output_quantities"
down_revision = "0012_remove_kaplama_station"
branch_labels = None
depends_on = None


def _upgrade_table(table: str) -> None:
    op.add_column(table, sa.Column("input_qty", sa.Numeric(14, 4), nullable=True))
    op.add_column(table, sa.Column("output_qty", sa.Numeric(14, 4), nullable=True))
    bind = op.get_bind()
    bind.execute(sa.text(f"UPDATE {table} SET input_qty=input_qty_per_output, output_qty=1"))
    with op.batch_alter_table(table) as batch:
        batch.alter_column("input_qty", existing_type=sa.Numeric(14, 4), nullable=False)
        batch.alter_column("output_qty", existing_type=sa.Numeric(14, 4), nullable=False)
        if table == "route_template_steps":
            batch.create_check_constraint("ck_route_template_steps_input_qty_positive", "input_qty > 0")
            batch.create_check_constraint("ck_route_template_steps_output_qty_positive", "output_qty > 0")
        else:
            batch.create_check_constraint("ck_work_order_operations_input_qty_positive", "input_qty > 0")
            batch.create_check_constraint("ck_work_order_operations_output_qty_positive", "output_qty > 0")


def upgrade() -> None:
    _upgrade_table("route_template_steps")
    _upgrade_table("work_order_operations")


def downgrade() -> None:
    for table in ("route_template_steps", "work_order_operations"):
        prefix = "ck_route_template_steps" if table == "route_template_steps" else "ck_work_order_operations"
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"{prefix}_input_qty_positive", type_="check")
            batch.drop_constraint(f"{prefix}_output_qty_positive", type_="check")
            batch.drop_column("input_qty")
            batch.drop_column("output_qty")

