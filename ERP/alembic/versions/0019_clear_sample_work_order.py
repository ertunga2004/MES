"""Remove the untouched work order that shipped with the sample database."""

from alembic import context, op
from sqlalchemy import text

revision = "0019_clear_sample_work_order"
down_revision = "0018_align_sample_bom_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Apply the sample work order cleanup with a database connection.")

    db = op.get_bind()
    order_id = db.execute(text("""
        SELECT w.id
        FROM work_orders AS w
        JOIN items AS p ON p.id = w.product_item_id
        WHERE w.wo_no = 'WO-2026-E0BC2452'
          AND w.created_at = '2026-12-08 11:32:01.262250'
          AND p.code = 'PKT-B-KIR'
          AND w.target_qty = 30
          AND w.completed_qty = 0
          AND w.version = 2
          AND w.status = 'PLANNED'
          AND w.released_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM mes_outbox AS o WHERE o.work_order_id = w.id)
          AND NOT EXISTS (SELECT 1 FROM mes_inbox AS i WHERE i.work_order_id = w.id)
          AND NOT EXISTS (SELECT 1 FROM mes_reconciliations AS r WHERE r.work_order_id = w.id)
          AND NOT EXISTS (
              SELECT 1 FROM stock_moves AS m
              WHERE m.ref_type = 'WORK_ORDER' AND m.ref_id = CAST(w.id AS TEXT)
          )
          AND NOT EXISTS (
              SELECT 1 FROM work_order_operations AS o
              WHERE o.work_order_id = w.id AND (
                  o.status <> 'PLANNED' OR o.completed_qty <> 0 OR o.scrap_qty <> 0
                  OR o.released_at IS NOT NULL
                  OR EXISTS (SELECT 1 FROM mes_inbox AS i WHERE i.operation_id = o.id)
                  OR EXISTS (SELECT 1 FROM operation_scrap AS s WHERE s.operation_id = o.id)
                  OR EXISTS (
                      SELECT 1 FROM stock_moves AS m
                      WHERE m.ref_type = 'OPERATION' AND m.ref_id = CAST(o.id AS TEXT)
                  )
              )
          )
    """)).scalar_one_or_none()
    if order_id is None:
        return

    params = {"order_id": order_id}
    db.execute(text("DELETE FROM work_order_events WHERE work_order_id = :order_id"), params)
    db.execute(text("DELETE FROM work_order_operations WHERE work_order_id = :order_id"), params)
    db.execute(text("DELETE FROM work_orders WHERE id = :order_id"), params)


def downgrade() -> None:
    pass
