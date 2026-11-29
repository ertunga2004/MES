"""Add transactional MES command outbox."""

from alembic import op
import sqlalchemy as sa

revision = "0004_mes_outbox"
down_revision = "0003_work_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mes_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("command", sa.String(length=16), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("response_payload", sa.JSON(), nullable=True),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.CheckConstraint("command IN ('RELEASE', 'PAUSE', 'CLOSE')", name="ck_mes_outbox_command"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'IN_FLIGHT', 'ACCEPTED', 'APPLIED', 'FAILED', 'CANCELLED')",
            name="ck_mes_outbox_status",
        ),
        sa.ForeignKeyConstraint(["work_order_id"], ["work_orders.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("request_id", name="uq_mes_outbox_request_id"),
    )
    op.create_index("ix_mes_outbox_status_next", "mes_outbox", ["status", "next_attempt_at"])
    op.create_index("ix_mes_outbox_order_status", "mes_outbox", ["work_order_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_mes_outbox_order_status", table_name="mes_outbox")
    op.drop_index("ix_mes_outbox_status_next", table_name="mes_outbox")
    op.drop_table("mes_outbox")

