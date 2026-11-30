"""Permit full-route release commands in the MES outbox."""

from alembic import op
import sqlalchemy as sa


revision = "0014_release_route"
down_revision = "0013_route_input_output_quantities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mes_outbox") as batch:
        batch.drop_constraint("ck_mes_outbox_command", type_="check")
        batch.create_check_constraint("ck_mes_outbox_command", "command IN ('RELEASE', 'RELEASE_ROUTE', 'PAUSE', 'CLOSE')")
        batch.add_column(sa.Column("pilot_materials", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("mes_outbox") as batch:
        batch.drop_constraint("ck_mes_outbox_command", type_="check")
        batch.create_check_constraint("ck_mes_outbox_command", "command IN ('RELEASE', 'PAUSE', 'CLOSE')")
        batch.drop_column("pilot_materials")
