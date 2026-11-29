"""Create initial work center table and seed GIYOTIN-01."""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_work_center"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_centers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("mes_station_key", sa.String(length=64), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("code", name="uq_work_centers_code"),
        sa.UniqueConstraint("mes_station_key", name="uq_work_centers_mes_station_key"),
    )
    work_centers = sa.table(
        "work_centers",
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("mes_station_key", sa.String()),
        sa.column("active", sa.Boolean()),
    )
    op.bulk_insert(
        work_centers,
        [{"code": "GIYOTIN-01", "name": "Giyotin 01", "mes_station_key": "GIYOTIN-01", "active": True}],
    )


def downgrade() -> None:
    op.drop_table("work_centers")

