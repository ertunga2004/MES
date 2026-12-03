"""Add same-BOM parent links for nested component trees."""

from alembic import op
import sqlalchemy as sa

revision = "0014_multi_level_bom"
down_revision = "0013_route_input_output_quantities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("bom_lines") as batch:
        batch.add_column(sa.Column("parent_line_id", sa.Integer(), nullable=True))
        batch.drop_constraint("uq_bom_lines_component", type_="unique")
        batch.create_foreign_key(
            "fk_bom_lines_parent_line_id", "bom_lines", ["parent_line_id"], ["id"], ondelete="CASCADE"
        )
    with op.batch_alter_table("bom_audits") as batch:
        batch.add_column(sa.Column("parent_component_item_id", sa.Integer(), nullable=True))

    op.create_index(
        "uq_bom_lines_root_component", "bom_lines", ["bom_id", "component_item_id"], unique=True,
        sqlite_where=sa.text("parent_line_id IS NULL"),
        postgresql_where=sa.text("parent_line_id IS NULL"),
    )
    op.create_index(
        "uq_bom_lines_child_component", "bom_lines", ["parent_line_id", "component_item_id"], unique=True,
        sqlite_where=sa.text("parent_line_id IS NOT NULL"),
        postgresql_where=sa.text("parent_line_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_bom_lines_child_component", table_name="bom_lines")
    op.drop_index("uq_bom_lines_root_component", table_name="bom_lines")
    with op.batch_alter_table("bom_lines") as batch:
        batch.drop_constraint("fk_bom_lines_parent_line_id", type_="foreignkey")
        batch.drop_column("parent_line_id")
        batch.create_unique_constraint("uq_bom_lines_component", ["bom_id", "component_item_id"])
    with op.batch_alter_table("bom_audits") as batch:
        batch.drop_column("parent_component_item_id")
