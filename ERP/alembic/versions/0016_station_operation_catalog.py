"""Move route operation names into a station-owned operation catalogue."""

from alembic import op
import sqlalchemy as sa


revision = "0016_station_operation_catalog"
down_revision = "0015_release_route"
branch_labels = None
depends_on = None


def _legacy_operations(bind):
    candidates: dict[tuple[int, str], None] = {}
    station_names = {
        int(row.id): (str(row.code), str(row.name))
        for row in bind.execute(sa.text("SELECT id, code, name FROM stations"))
    }

    for row in bind.execute(sa.text(
        "SELECT id, default_operation_name FROM stations "
        "WHERE default_operation_name IS NOT NULL"
    )):
        name = str(row.default_operation_name).strip()
        if not name:
            continue
        if len(name) > 80:
            raise RuntimeError(
                f"İstasyon {row.id} varsayılan operasyon adı 80 karakterden uzun; "
                "geçişten önce kısaltın."
            )
        candidates[(int(row.id), name)] = None

    route_rows = list(bind.execute(sa.text(
        "SELECT id, station_id, operation_name FROM route_template_steps ORDER BY id"
    )))
    for row in route_rows:
        name = str(row.operation_name or "").strip()
        station_id = int(row.station_id)
        if station_id not in station_names:
            raise RuntimeError(
                f"Rota adımı {row.id}, bulunmayan istasyon {station_id} değerine bağlı."
            )
        if not name:
            raise RuntimeError(
                f"Rota adımı {row.id} için operasyon adı boş; geçişten önce düzeltin."
            )
        if len(name) > 80:
            raise RuntimeError(
                f"Rota adımı {row.id} operasyon adı 80 karakterden uzun; geçişten önce kısaltın."
            )
        candidates[(station_id, name)] = None

    name_stations: dict[str, set[int]] = {}
    for station_id, name in candidates:
        name_stations.setdefault(name, set()).add(station_id)
    # Reserve existing names so a generated label cannot replace an unrelated operation.
    reserved_names = set(name_stations)
    catalogue_names = {}
    for station_id, name in sorted(candidates):
        catalogue_name = name
        if len(name_stations[name]) > 1:
            station_code = station_names[station_id][0]
            suffix = f" ({station_code})"
            catalogue_name = name[:80 - len(suffix)] + suffix
            sequence = 2
            while catalogue_name in reserved_names:
                suffix = f" ({station_code}, {sequence})"
                catalogue_name = name[:80 - len(suffix)] + suffix
                sequence += 1
            reserved_names.add(catalogue_name)
        catalogue_names[station_id, name] = catalogue_name

    operation_id_by_station_name = {
        key: index for index, key in enumerate(sorted(candidates), start=1)
    }
    return route_rows, operation_id_by_station_name, catalogue_names


def upgrade() -> None:
    bind = op.get_bind()
    route_rows, operation_ids, catalogue_names = _legacy_operations(bind)

    op.create_table(
        "station_operations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("station_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["station_id"], ["stations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_station_operations_name"),
    )
    op.create_index(
        "ix_station_operations_station_active", "station_operations", ["station_id", "active"]
    )

    if operation_ids:
        station_operation_table = sa.table(
            "station_operations",
            sa.column("id", sa.Integer()),
            sa.column("station_id", sa.Integer()),
            sa.column("name", sa.String(80)),
            sa.column("active", sa.Boolean()),
        )
        op.bulk_insert(station_operation_table, [
            {
                "id": operation_id, "station_id": station_id,
                "name": catalogue_names[station_id, name], "active": True,
            }
            for (station_id, name), operation_id in operation_ids.items()
        ])
        if bind.dialect.name == "postgresql":
            bind.execute(sa.text("""
                SELECT setval(
                  pg_get_serial_sequence('station_operations', 'id'),
                  (SELECT MAX(id) FROM station_operations),
                  true
                )
            """))

    with op.batch_alter_table("route_template_steps") as batch:
        batch.add_column(sa.Column("operation_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_route_template_steps_operation_id_station_operations",
            "station_operations", ["operation_id"], ["id"], ondelete="RESTRICT",
        )

    for row in route_rows:
        key = (int(row.station_id), str(row.operation_name).strip())
        bind.execute(
            sa.text("UPDATE route_template_steps SET operation_id=:operation_id WHERE id=:id"),
            {"operation_id": operation_ids[key], "id": int(row.id)},
        )

    with op.batch_alter_table("route_template_steps") as batch:
        batch.alter_column(
            "operation_id", existing_type=sa.Integer(), nullable=False
        )
        batch.drop_column("station_id")
        batch.drop_column("operation_name")
        batch.create_unique_constraint(
            "uq_route_template_steps_operation", ["route_template_id", "operation_id"]
        )

    with op.batch_alter_table("stations") as batch:
        batch.drop_column("default_operation_name")


def downgrade() -> None:
    bind = op.get_bind()
    station_names = {
        int(row.id): f"{row.code} ({row.name})"
        for row in bind.execute(sa.text("SELECT id, code, name FROM stations"))
    }
    operations_by_station: dict[int, list] = {}
    for row in bind.execute(sa.text(
        "SELECT id, station_id, name, active FROM station_operations ORDER BY station_id, id"
    )):
        operations_by_station.setdefault(int(row.station_id), []).append(row)
    unrepresentable = {
        station_id: rows
        for station_id, rows in operations_by_station.items()
        if len(rows) > 1 or any(not row.active for row in rows)
    }
    if unrepresentable:
        details = []
        for station_id, rows in sorted(unrepresentable.items()):
            operations = ", ".join(
                f"{row.name!r}{' (pasif)' if not row.active else ''}" for row in rows
            )
            details.append(f"{station_names[station_id]}: {operations}")
        raise RuntimeError(
            "Operasyon kataloğu eski şemaya kayıpsız geri alınamıyor; "
            "istasyon başına tek aktif operasyon bırakın: " + "; ".join(details)
        )

    with op.batch_alter_table("stations") as batch:
        batch.add_column(sa.Column("default_operation_name", sa.String(length=80), nullable=True))

    with op.batch_alter_table("route_template_steps") as batch:
        batch.add_column(sa.Column("station_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("operation_name", sa.String(length=80), nullable=True))
        batch.create_foreign_key(
            "fk_route_template_steps_station_id_stations", "stations", ["station_id"], ["id"],
            ondelete="RESTRICT",
        )

    bind.execute(sa.text("""
        UPDATE route_template_steps
        SET station_id = (
          SELECT station_id FROM station_operations WHERE station_operations.id = route_template_steps.operation_id
        ),
        operation_name = (
          SELECT name FROM station_operations WHERE station_operations.id = route_template_steps.operation_id
        )
    """))

    with op.batch_alter_table("route_template_steps") as batch:
        batch.drop_constraint("uq_route_template_steps_operation", type_="unique")
        batch.drop_constraint(
            "fk_route_template_steps_operation_id_station_operations", type_="foreignkey"
        )
        batch.alter_column("station_id", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("operation_name", existing_type=sa.String(length=80), nullable=False)
        batch.drop_column("operation_id")

    # The preflight guarantees at most one active catalogue entry per station,
    # so the old schema can preserve every station's operation definition.
    bind.execute(sa.text("""
        UPDATE stations
        SET default_operation_name = (
          SELECT name FROM station_operations
          WHERE station_operations.station_id = stations.id
          ORDER BY station_operations.id LIMIT 1
        )
    """))
    op.drop_index("ix_station_operations_station_active", table_name="station_operations")
    op.drop_table("station_operations")
