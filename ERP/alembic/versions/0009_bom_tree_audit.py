"""Add BOM row ordering and durable component quantity audit."""

from alembic import op
import sqlalchemy as sa

revision = "0009_bom_tree_audit"
down_revision = "0008_multi_center_routing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bom_lines", sa.Column("position", sa.Integer(), nullable=False, server_default="0"))
    with op.batch_alter_table("bom_lines") as batch:
        batch.drop_constraint("uq_bom_lines_component_operation", type_="unique")
        batch.create_unique_constraint("uq_bom_lines_component", ["bom_id", "component_item_id"])

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, bom_id FROM bom_lines ORDER BY bom_id, id")).all()
    positions: dict[int, int] = {}
    for line_id, bom_id in rows:
        position = positions.get(bom_id, 0)
        bind.execute(sa.text("UPDATE bom_lines SET position = :position WHERE id = :line_id"),
                     {"position": position, "line_id": line_id})
        positions[bom_id] = position + 1

    op.create_table(
        "bom_audits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bom_id", sa.Integer()),
        sa.Column("product_item_id", sa.Integer(), nullable=False),
        sa.Column("component_item_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("old_qty", sa.Numeric(14, 4)),
        sa.Column("new_qty", sa.Numeric(14, 4)),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_bom_audits_bom_created", "bom_audits", ["bom_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_bom_audits_bom_created", table_name="bom_audits")
    op.drop_table("bom_audits")
    with op.batch_alter_table("bom_lines") as batch:
        batch.drop_constraint("uq_bom_lines_component", type_="unique")
        batch.create_unique_constraint("uq_bom_lines_component_operation", ["bom_id", "component_item_id", "operation_seq"])
        batch.drop_column("position")
