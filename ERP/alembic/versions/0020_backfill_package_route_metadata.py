"""Restore package metadata for the existing medium and large package routes."""

from alembic import op
from sqlalchemy import text


revision = "0020_backfill_package_route_metadata"
down_revision = "0019_clear_sample_work_order"
branch_labels = None
depends_on = None

BOX_FAMILIES = {"KIR": "P001", "MAVİ": "P002", "SARI": "P003"}


def upgrade() -> None:
    db = op.get_bind()
    for prefix, size, ratio in (("PKT-O", "P2", 2), ("PKT-B", "P3", 3)):
        routes_by_operation = {}
        for color, box in BOX_FAMILIES.items():
            row = db.execute(text("""
                SELECT product.id AS item_id, box.id AS box_id, step.id AS step_id,
                       operation.id AS operation_id, operation.package_size AS operation_size,
                       operation.box_qty_per_package AS operation_ratio
                FROM items AS product
                JOIN route_templates AS route ON route.product_item_id = product.id AND route.active = 1
                JOIN route_template_steps AS step ON step.route_template_id = route.id
                JOIN station_operations AS operation ON operation.id = step.operation_id
                JOIN stations AS station ON station.id = operation.station_id
                JOIN items AS box ON box.id = step.input_item_id
                WHERE product.code = :code AND product.active = 1
                  AND product.item_type = 'finished' AND lower(product.uom) = 'adet'
                  AND (product.package_size IS NULL OR
                       (product.package_size = :size AND product.box_equivalent = :ratio
                        AND product.package_box_item_id = box.id))
                  AND box.code = :box AND box.active = 1
                  AND box.item_type = 'semi' AND lower(box.uom) = 'adet'
                  AND station.mes_station_key = 'paketleme'
                  AND step.step_type = 'TRANSFORM' AND step.output_item_id = product.id
                  AND step.input_qty = :ratio AND step.output_qty = 1
                  AND step.seq = (SELECT max(s.seq) FROM route_template_steps AS s
                                  WHERE s.route_template_id = route.id)
            """), {"code": f"{prefix}-{color}", "box": box, "size": size, "ratio": ratio}).mappings().one_or_none()
            if row is not None:
                routes_by_operation.setdefault(row["operation_id"], []).append(row)

        for operation_id, routes in routes_by_operation.items():
            first = routes[0]
            if first["operation_size"] is None:
                uses = db.execute(text("""
                    SELECT count(*) FROM route_template_steps AS step
                    JOIN route_templates AS route ON route.id = step.route_template_id
                    WHERE route.active = 1 AND step.operation_id = :operation_id
                """), {"operation_id": operation_id}).scalar_one()
                if uses != len(routes):
                    continue
                db.execute(text("""
                    UPDATE station_operations SET package_size = :size, box_qty_per_package = :ratio
                    WHERE id = :operation_id AND package_size IS NULL
                """), {"operation_id": operation_id, "size": size, "ratio": ratio})
            elif (first["operation_size"], first["operation_ratio"]) != (size, ratio):
                continue

            for route in routes:
                params = {**route, "size": size, "ratio": ratio}
                db.execute(text("""
                    UPDATE items
                    SET package_size = :size, box_equivalent = :ratio,
                        package_box_item_id = :box_id, minimum_stock = 0
                    WHERE id = :item_id AND package_size IS NULL
                """), params)
                # Existing unsubmitted orders retain their IDs, quantities and operation assignments.
                db.execute(text("""
                    UPDATE work_order_operations AS pending
                    SET package_size = :size, box_qty_per_package = :ratio
                    WHERE pending.route_template_step_id = :step_id AND pending.package_size IS NULL
                      AND pending.input_item_id = :box_id AND pending.output_item_id = :item_id
                      AND pending.input_qty = :ratio AND pending.output_qty = 1
                      AND EXISTS (
                          SELECT 1 FROM work_orders AS wo
                          WHERE wo.id = pending.work_order_id AND wo.product_item_id = :item_id
                            AND wo.status IN ('DRAFT', 'PLANNED') AND wo.released_at IS NULL
                            AND wo.completed_qty = 0
                            AND NOT EXISTS (
                                SELECT 1 FROM work_order_operations AS history
                                WHERE history.work_order_id = wo.id AND
                                    (history.status <> 'PLANNED' OR history.released_at IS NOT NULL
                                     OR history.completed_qty <> 0 OR history.scrap_qty <> 0)
                            )
                            AND NOT EXISTS (SELECT 1 FROM mes_outbox AS cmd WHERE cmd.work_order_id = wo.id)
                            AND NOT EXISTS (SELECT 1 FROM mes_inbox AS evt WHERE evt.work_order_id = wo.id)
                            AND NOT EXISTS (SELECT 1 FROM mes_reconciliations AS rec WHERE rec.work_order_id = wo.id)
                      )
                """), params)


def downgrade() -> None:
    # Backfilled values describe existing route data and remain valid on the previous schema.
    pass
