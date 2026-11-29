"""Persist manual MES counter reconciliation results."""

from alembic import op
import sqlalchemy as sa

revision = "0006_mes_reconciliation"
down_revision = "0005_mes_inbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mes_reconciliations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column("erp_completed_qty", sa.Integer(), nullable=False),
        sa.Column("mes_completed_qty", sa.Integer(), nullable=True),
        sa.Column("details", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_mes_reconciliations_order_created", "mes_reconciliations", ["work_order_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_mes_reconciliations_order_created", table_name="mes_reconciliations")
    op.drop_table("mes_reconciliations")
