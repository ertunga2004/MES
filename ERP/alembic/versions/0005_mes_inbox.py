"""Add idempotent MES event inbox."""

from alembic import op
import sqlalchemy as sa

revision = "0005_mes_inbox"
down_revision = "0004_mes_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mes_inbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_event_id", sa.String(length=128), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.String(length=32), nullable=False),
        sa.Column("error", sa.String(length=1000), nullable=True),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("source_event_id", name="uq_mes_inbox_source_event_id"),
    )
    op.create_index("ix_mes_inbox_result_received", "mes_inbox", ["result", "received_at"])
    op.create_index("ix_mes_inbox_job_received", "mes_inbox", ["work_order_id", "received_at"])


def downgrade() -> None:
    op.drop_index("ix_mes_inbox_job_received", table_name="mes_inbox")
    op.drop_index("ix_mes_inbox_result_received", table_name="mes_inbox")
    op.drop_table("mes_inbox")
