from dataclasses import replace

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

import erp_production.config as config_module


PREVIOUS_REVISION = "0013_route_input_output_quantities"


def migration_config(tmp_path, monkeypatch) -> Config:
    monkeypatch.setattr(
        config_module,
        "settings",
        replace(config_module.settings, data_directory=tmp_path),
    )
    return Config(str(config_module.PROJECT_ROOT / "alembic.ini"))


def test_multi_level_bom_migration_upgrades_and_downgrades_empty_database(tmp_path, monkeypatch) -> None:
    config = migration_config(tmp_path, monkeypatch)
    database_path = tmp_path / "erp.sqlite3"

    command.upgrade(config, "head")
    engine = create_engine(f"sqlite+pysqlite:///{database_path}")
    assert "parent_line_id" in {column["name"] for column in inspect(engine).get_columns("bom_lines")}
    assert {"uq_bom_lines_root_component", "uq_bom_lines_child_component"}.issubset(
        {index["name"] for index in inspect(engine).get_indexes("bom_lines")}
    )
    parent_fk = next(
        foreign_key for foreign_key in inspect(engine).get_foreign_keys("bom_lines")
        if foreign_key["constrained_columns"] == ["parent_line_id"]
    )
    assert parent_fk["referred_table"] == "bom_lines"
    assert parent_fk["options"].get("ondelete") == "CASCADE"
    engine.dispose()

    command.downgrade(config, PREVIOUS_REVISION)
    engine = create_engine(f"sqlite+pysqlite:///{database_path}")
    assert "parent_line_id" not in {column["name"] for column in inspect(engine).get_columns("bom_lines")}
    assert "uq_bom_lines_component" in {constraint["name"] for constraint in inspect(engine).get_unique_constraints("bom_lines")}
    engine.dispose()


def test_multi_level_bom_migration_preserves_existing_lines_on_upgrade_and_downgrade(
    tmp_path, monkeypatch
) -> None:
    config = migration_config(tmp_path, monkeypatch)
    database_path = tmp_path / "erp.sqlite3"
    command.upgrade(config, PREVIOUS_REVISION)
    engine = create_engine(f"sqlite+pysqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO items (id, code, name, uom, item_type, active) VALUES "
            "(1, 'FG-MIG', 'Ürün', 'adet', 'finished', 1), "
            "(2, 'RM-MIG', 'Hammadde', 'kg', 'raw', 1)"
        ))
        connection.execute(text(
            "INSERT INTO boms (id, product_item_id, version, active) VALUES (1, 1, 1, 1)"
        ))
        connection.execute(text(
            "INSERT INTO bom_lines (id, bom_id, component_item_id, qty_per_unit, operation_seq, position) "
            "VALUES (7, 1, 2, 1.2500, 10, 0)"
        ))
    engine.dispose()

    command.upgrade(config, "head")
    engine = create_engine(f"sqlite+pysqlite:///{database_path}")
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, bom_id, component_item_id, qty_per_unit, operation_seq, position, parent_line_id "
            "FROM bom_lines WHERE id = 7"
        )).one()
    assert row[:6] == (7, 1, 2, 1.25, 10, 0)
    assert row[6] is None
    engine.dispose()

    command.downgrade(config, PREVIOUS_REVISION)
    engine = create_engine(f"sqlite+pysqlite:///{database_path}")
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, bom_id, component_item_id, qty_per_unit, operation_seq, position FROM bom_lines WHERE id = 7"
        )).one()
    assert row == (7, 1, 2, 1.25, 10, 0)
    engine.dispose()


def test_station_catalog_upgrade_disambiguates_legacy_names(tmp_path, monkeypatch) -> None:
    config = migration_config(tmp_path, monkeypatch)
    command.upgrade(config, "0015_release_route")
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'erp.sqlite3'}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO stations (id, code, name, mes_station_key, default_operation_name) VALUES "
            "(101, 'A', 'A', 'a', 'Kesim'), "
            "(102, 'B', 'B', 'b', 'Kesim'), "
            "(103, 'C', 'C', 'c', 'Kesim (A)')"
        ))

    command.upgrade(config, "head")
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT station_id, name FROM station_operations WHERE station_id >= 101 ORDER BY station_id"
        )).all()
        assert len(rows) == 3
        assert len({row.name for row in rows}) == 3
        assert rows[0].name.startswith("Kesim")
        assert rows[1].name == "Kesim (B)"
        assert rows[2].name == "Kesim (A)"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    engine.dispose()
