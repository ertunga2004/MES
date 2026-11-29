"""Store import previews until explicit user confirmation."""

from alembic import op
import sqlalchemy as sa

revision = "0007_import_batches"
down_revision = "0006_mes_reconciliation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(length=36), nullable=False),
        sa.Column("entity", sa.String(length=32), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PREVIEW"),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.current_timestamp()),
        sa.UniqueConstraint("token", name="uq_import_batches_token"),
    )
    op.create_index("ix_import_batches_status_created", "import_batches", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_import_batches_status_created", table_name="import_batches")
    op.drop_table("import_batches")
