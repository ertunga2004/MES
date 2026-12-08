"""Align operation assignments in the shipped ERP sample."""

import hashlib
import json

from alembic import op
from sqlalchemy import text

revision = "0018_align_sample_bom_operations"
down_revision = "0017_package_item_operation_metadata"
branch_labels = None
depends_on = None

SAMPLE_BOM_SIGNATURE = "34d8abbde8b728567b972cc7a15b31783dceb776c35c7ac869222f17fe2d4c01"


def upgrade() -> None:
    db = op.get_bind()
    boms = [tuple(row) for row in db.execute(text(
        "SELECT id, product_item_id, version, active FROM boms ORDER BY id"
    ))]
    lines = [tuple(row) for row in db.execute(text(
        "SELECT id, bom_id, component_item_id, qty_per_unit, operation_seq, position, parent_line_id "
        "FROM bom_lines ORDER BY id"
    ))]
    steps = [tuple(row) for row in db.execute(text(
        "SELECT r.product_item_id, s.seq, s.step_type, s.input_item_id, s.output_item_id "
        "FROM route_templates r JOIN route_template_steps s ON s.route_template_id = r.id "
        "WHERE r.active = 1 ORDER BY r.product_item_id, s.seq"
    ))]
    signature = hashlib.sha256(json.dumps([boms, lines, steps], separators=(",", ":")).encode())
    if signature.hexdigest() != SAMPLE_BOM_SIGNATURE:
        return
    if db.execute(text(
        "SELECT 1 FROM work_orders WHERE status NOT IN ('DRAFT', 'PLANNED') "
        "UNION ALL SELECT 1 FROM mes_outbox LIMIT 1"
    )).first():
        return

    blank_id = db.execute(text("SELECT id FROM items WHERE code = 'KUTU-STD'")).scalar_one()
    wrap_id = db.execute(text("SELECT id FROM items WHERE code = 'AMB'")).scalar_one()

    def audit(bom_id, product_id, item_id, parent_item_id, quantity, action):
        db.execute(text(
            "INSERT INTO bom_audits (bom_id, product_item_id, component_item_id, parent_component_item_id, "
            "action, old_qty, new_qty, actor, created_at) "
            "VALUES (:bom, :product, :item, :parent, :action, :old, :qty, 'bom-route-alignment', CURRENT_TIMESTAMP)"
        ), dict(bom=bom_id, product=product_id, item=item_id, parent=parent_item_id,
                action=action, old=quantity if action == "UPDATE" else None, qty=quantity))

    for bom_id, product_id, _, _ in boms:
        route = [step for step in steps if step[0] == product_id]
        _, packing_seq, _, box_id, _ = route[-1]
        (_, producing_seq, _, _, _), = [step for step in route if step[2] == "TRANSFORM" and step[4] == box_id]
        rows = {line[2]: line for line in lines if line[1] == bom_id}
        box = rows[box_id]

        for component_id, seq in ((box_id, producing_seq), (wrap_id, packing_seq)):
            line_id, _, _, quantity, old_seq, _, _ = rows[component_id]
            if old_seq != seq:
                db.execute(text("UPDATE bom_lines SET operation_seq = :seq WHERE id = :id"),
                           dict(seq=seq, id=line_id))
                audit(bom_id, product_id, component_id, None, quantity, "UPDATE")

        blank = rows.get(blank_id)
        if blank is None:
            # The sample's active small blue package lost the entire box subtree.
            reference_bom, = [other[0] for other in boms if other[1] == product_id and other[0] != bom_id]
            reference = [line for line in lines if line[1] == reference_bom]
            reference_box, = [line for line in reference if line[2] == box_id]
            parents = {reference_box[0]: (box[0], box_id)}
            for line_id, _, item_id, quantity, seq, position, parent in reference:
                if parent not in parents:
                    continue
                parent_line_id, parent_item_id = parents[parent]
                added = db.execute(text(
                    "INSERT INTO bom_lines (bom_id, component_item_id, qty_per_unit, "
                    "operation_seq, position, parent_line_id) VALUES (:bom, :item, :qty, :seq, :position, :parent)"
                ), dict(bom=bom_id, item=item_id, qty=quantity, seq=seq, position=position, parent=parent_line_id))
                parents[line_id] = (added.lastrowid, item_id)
                audit(bom_id, product_id, item_id, parent_item_id, quantity, "ADD")
        elif blank[6] is None:
            position = 1 + max(line[5] for line in rows.values() if line[6] == box[0])
            db.execute(text(
                "UPDATE bom_lines SET parent_line_id = :parent, position = :position, "
                "operation_seq = NULL WHERE id = :id"
            ), dict(parent=box[0], position=position, id=blank[0]))
            audit(bom_id, product_id, blank_id, box_id, blank[3], "UPDATE")


def downgrade() -> None:
    # The corrected recipe remains valid on the older schema.
    pass
