"""Rename work centers to stations and persist route operation descriptions."""

from alembic import op
import sqlalchemy as sa

revision = "0010_stations_operation_details"
down_revision = "0009_bom_tree_audit"
branch_labels = None
depends_on = None


def _rename(table: str, old: str, new: str) -> None:
    with op.batch_alter_table(table, recreate="always") as batch:
        batch.alter_column(old, new_column_name=new, existing_type=sa.Integer(), nullable=False)


def upgrade() -> None:
    bind = op.get_bind()
    # SQLite updates referencing FKs on table rename, retaining the original rows and IDs.
    op.rename_table("work_centers", "stations")
    op.add_column("stations", sa.Column("default_operation_name", sa.String(80)))

    for table in ("work_orders", "route_template_steps", "work_order_operations", "station_snapshots"):
        _rename(table, "work_center_id", "station_id")

    with op.batch_alter_table("route_template_steps", recreate="always") as batch:
        batch.drop_constraint("ck_route_template_steps_seq_positive", type_="check")

    # Add descriptive fields with safe backfills. Existing operation sequence snapshots remain untouched.
    for table in ("route_template_steps", "work_order_operations"):
        op.add_column(table, sa.Column("operation_name", sa.String(80), nullable=True))
        op.add_column(table, sa.Column("instructions", sa.String(2000)))
        bind.execute(sa.text(f"""UPDATE {table} SET operation_name =
            substr((SELECT name || ' işlemi' FROM stations WHERE stations.id = {table}.station_id), 1, 80)
            WHERE operation_name IS NULL"""))
        with op.batch_alter_table(table) as batch:
            batch.alter_column("operation_name", existing_type=sa.String(80), nullable=False)

    # New route sequence convention is 10, 20, 30. Existing BOM allocations follow the active route.
    routes = bind.execute(sa.text("SELECT id, product_item_id, active FROM route_templates ORDER BY id")).all()
    active_seq_map: dict[int, dict[int, int]] = {}
    for route_id in routes:
        route_id, product_id, active = route_id
        steps = bind.execute(sa.text(
            "SELECT id, seq FROM route_template_steps WHERE route_template_id=:id ORDER BY seq, id"
        ), {"id": route_id}).all()
        if active:
            active_seq_map[product_id] = {old_seq: index * 10 for index, (_step_id, old_seq) in enumerate(steps, 1)}
        for step_id, old_seq in steps:
            bind.execute(sa.text("UPDATE route_template_steps SET seq=:new WHERE id=:id"),
                         {"new": -old_seq, "id": step_id})
        for index, (step_id, old_seq) in enumerate(steps, 1):
            new_seq = index * 10
            bind.execute(sa.text("UPDATE route_template_steps SET seq=:new WHERE id=:id"),
                         {"new": new_seq, "id": step_id})
    for bom_id, product_id in bind.execute(sa.text("SELECT id, product_item_id FROM boms")):
        seq_map = active_seq_map.get(product_id, {})
        for old_seq, new_seq in seq_map.items():
            bind.execute(sa.text("UPDATE bom_lines SET operation_seq=:new WHERE bom_id=:bom AND operation_seq=:old"),
                         {"new": new_seq, "bom": bom_id, "old": old_seq})
    with op.batch_alter_table("route_template_steps", recreate="always") as batch:
        batch.create_check_constraint("ck_route_template_steps_seq_positive", "seq > 0 AND seq % 10 = 0")

    for table, index_name, columns in (
        ("work_orders", "ix_work_orders_center_status", ["station_id", "status"]),
        ("work_order_operations", "ix_work_order_operations_center_status", ["station_id", "status"]),
    ):
        indexes = {row["name"] for row in sa.inspect(bind).get_indexes(table)}
        if index_name in indexes:
            op.drop_index(index_name, table_name=table)
        new_name = "ix_work_orders_station_status" if table == "work_orders" else "ix_work_order_operations_station_status"
        op.create_index(new_name, table, columns)

    # Verify every old identifier still resolves before removing the source table.
    for table in ("work_orders", "route_template_steps", "work_order_operations", "station_snapshots"):
        bad = bind.scalar(sa.text(f"SELECT count(*) FROM {table} t LEFT JOIN stations s ON s.id=t.station_id WHERE s.id IS NULL"))
        if bad:
            raise RuntimeError(f"{table} istasyon bağlantısı doğrulanamadı.")


def downgrade() -> None:
    op.rename_table("stations", "work_centers")
    op.drop_column("work_centers", "default_operation_name")
    for table in ("work_orders", "route_template_steps", "work_order_operations", "station_snapshots"):
        _rename(table, "station_id", "work_center_id")
    for table in ("route_template_steps", "work_order_operations"):
        op.drop_column(table, "instructions")
        op.drop_column(table, "operation_name")
    for table, idx in (("work_orders", "ix_work_orders_station_status"),
                       ("work_order_operations", "ix_work_order_operations_station_status")):
        op.drop_index(idx, table_name=table)

