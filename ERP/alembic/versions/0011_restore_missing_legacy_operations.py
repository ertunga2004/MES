"""Restore a one-step operation snapshot where an older work order lacks one."""

from alembic import op
import sqlalchemy as sa

revision = "0011_restore_missing_legacy_operations"
down_revision = "0010_stations_operation_details"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Legacy work orders are one-step jobs. Recreate only absent snapshots from their
    # immutable parent fields; existing operation histories are never overwritten.
    op.get_bind().execute(sa.text("""
        INSERT INTO work_order_operations (
          work_order_id, route_template_step_id, seq, station_id, operation_name, instructions,
          step_type, input_item_id, output_item_id, input_qty_per_output, mes_job_id,
          target_qty, completed_qty, scrap_qty, status, mes_sync_status,
          reconciliation_flag, stock_mismatch, target_exceeded, released_at, closed_at, version
        )
        SELECT wo.id, NULL, 10, wo.station_id,
          substr(COALESCE(s.default_operation_name, s.name || ' işlemi'), 1, 80), NULL,
          'TRANSFORM', NULL, wo.product_item_id, 1, wo.mes_job_id,
          wo.target_qty, wo.completed_qty, 0,
          CASE WHEN wo.status = 'DRAFT' THEN 'PLANNED' ELSE wo.status END,
          wo.mes_sync_status, wo.reconciliation_flag, wo.stock_mismatch, wo.target_exceeded,
          wo.released_at, wo.closed_at, wo.version
        FROM work_orders wo
        JOIN stations s ON s.id = wo.station_id
        WHERE NOT EXISTS (
          SELECT 1 FROM work_order_operations opx WHERE opx.work_order_id = wo.id
        )
    """))
    op.get_bind().execute(sa.text("""
        UPDATE mes_outbox SET operation_id = (
          SELECT opx.id FROM work_order_operations opx
          WHERE opx.work_order_id = mes_outbox.work_order_id ORDER BY opx.seq LIMIT 1
        ) WHERE operation_id IS NULL AND work_order_id IS NOT NULL
    """))


def downgrade() -> None:
    # Reconstructed rows are indistinguishable from legacy snapshots; preserve them.
    pass

