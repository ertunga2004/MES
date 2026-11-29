"""Remove the Kaplama station from the station catalogue."""

from alembic import op
import sqlalchemy as sa

revision = "0012_remove_kaplama_station"
down_revision = "0011_restore_missing_legacy_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    station_id = bind.scalar(sa.text("SELECT id FROM stations WHERE code='KAPLAMA-01'"))
    if station_id is None:
        return
    for table in ("work_orders", "route_template_steps", "work_order_operations"):
        count = bind.scalar(sa.text(f"SELECT count(*) FROM {table} WHERE station_id=:id"), {"id": station_id})
        if count:
            raise RuntimeError(f"Kaplama istasyonu {table} kayıtlarında kullanılıyor; silme durduruldu.")
    bind.execute(sa.text("DELETE FROM stations WHERE id=:id"), {"id": station_id})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("""
        INSERT INTO stations (code, name, mes_station_key, active)
        SELECT 'KAPLAMA-01', 'Kaplama', 'kaplama', 1
        WHERE NOT EXISTS (SELECT 1 FROM stations WHERE code='KAPLAMA-01')
    """))

