import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import erp_production.__main__ as entrypoint

def run_seed_demo(data_dir: Path) -> subprocess.CompletedProcess[str]:
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update({
        "ERP_ENVIRONMENT": "test",
        "ERP_MES_GATEWAY": "mock",
        "ERP_DATA_DIR": str(data_dir),
        "ERP_SESSION_SECRET": "demo-session-secret-for-tests",
    })
    return subprocess.run(
        [sys.executable, "-m", "erp_production", "seed-demo"],
        cwd=repo, env=env, check=True, capture_output=True, text=True,
    )


def test_seed_demo_creates_mavi_kutu_bom_route_and_work_order(tmp_path: Path) -> None:
    result = run_seed_demo(tmp_path)
    run_seed_demo(tmp_path)
    db_path = tmp_path / "erp.sqlite3"

    with sqlite3.connect(db_path) as connection:
        items = dict(connection.execute("SELECT code, name FROM items"))
        assert items["FG-MAVI-KUTU"] == "Mavi Kutu"
        assert items["SF-KESILMIS-MAVI-BANT"] == "Kesilmiş Mavi Bant"
        assert items["RM-MAVI-BANT-RULOSU"] == "Mavi Bant Rulosu"
        assert items["RM-BOS-KUTU"] == "Boş Kutu"

        product_id = connection.execute("SELECT id FROM items WHERE code='FG-MAVI-KUTU'").fetchone()[0]
        bom_id = connection.execute(
            "SELECT id FROM boms WHERE product_item_id=? AND active=1", (product_id,)
        ).fetchone()[0]
        bom_rows = connection.execute(
            "SELECT item.code, line.qty_per_unit, line.operation_seq, line.parent_line_id, line.id "
            "FROM bom_lines AS line JOIN items AS item ON item.id=line.component_item_id "
            "WHERE line.bom_id=? ORDER BY line.id", (bom_id,)
        ).fetchall()
        assert [(row[0], row[1], row[2], row[3]) for row in bom_rows] == [
            ("SF-KESILMIS-MAVI-BANT", 2, 10, None),
            ("RM-BOS-KUTU", 1, 20, None),
            ("RM-MAVI-BANT-RULOSU", 0.1, None, bom_rows[0][4]),
        ]

        route_id = connection.execute(
            "SELECT id FROM route_templates WHERE product_item_id=? AND active=1", (product_id,)
        ).fetchone()[0]
        steps = connection.execute(
            "SELECT steps.seq, stations.name, input_item.code, steps.input_qty, steps.output_qty, output_item.code "
            "FROM route_template_steps AS steps "
            "JOIN station_operations ON station_operations.id=steps.operation_id "
            "JOIN stations ON stations.id=station_operations.station_id "
            "LEFT JOIN items AS input_item ON input_item.id=steps.input_item_id "
            "JOIN items AS output_item ON output_item.id=steps.output_item_id "
            "WHERE steps.route_template_id=? ORDER BY steps.seq", (route_id,)
        ).fetchall()
        assert [(row[0], row[1], row[2], row[3], row[4], row[5]) for row in steps] == [
            (10, "Giyotin 01", "RM-MAVI-BANT-RULOSU", 0.1, 1, "SF-KESILMIS-MAVI-BANT"),
            (20, "Bantlama", "SF-KESILMIS-MAVI-BANT", 2, 1, "FG-MAVI-KUTU"),
        ]
        order = connection.execute(
            "SELECT id, target_qty, status FROM work_orders WHERE mes_job_id='TEST-DEMO-001'"
        ).fetchone()
        assert order and order[1:] == (10, "DRAFT")
        operations = connection.execute(
            "SELECT seq, target_qty, route_template_step_id FROM work_order_operations "
            "WHERE work_order_id=? ORDER BY seq", (order[0],)
        ).fetchall()
        assert [(row[0], row[1]) for row in operations] == [(10, 20), (20, 10)]
        assert all(row[2] is not None for row in operations)
        assert connection.execute("SELECT COUNT(*) FROM work_orders WHERE mes_job_id='TEST-DEMO-001'").fetchone()[0] == 1

        sample_stocks = dict(connection.execute(
            "SELECT items.code, stock_balances.on_hand FROM items "
            "JOIN stock_balances ON stock_balances.item_id=items.id "
            "WHERE items.code IN ('P001','P002','P003','RULO-M','RULO-K','RULO-S','KUTU-STD',"
            "'KB-K','KB-M','KB-S','BMK','BKK','BSK')"
        ))
        assert sample_stocks == {
            "P001": 200, "P002": 80, "P003": 0,
            "RULO-M": 2000, "RULO-K": 5000, "RULO-S": 0,
            "KUTU-STD": 12920,
            "KB-K": 0, "KB-M": 0, "KB-S": 0, "BMK": 0, "BKK": 0, "BSK": 0,
        }
        sample_names = dict(connection.execute(
            "SELECT code, name FROM items WHERE code IN ('P001','P002','P003','RULO-M','RULO-K','RULO-S',"
            "'KUTU-STD','KB-K','KB-M','KB-S','BMK','BKK','BSK')"
        ))
        assert sample_names == {
            "P001": "KIRMIZI KUTU", "P002": "MAVİ KUTU", "P003": "SARI KUTU",
            "RULO-M": "Mavi Bant", "RULO-K": "Kırmızı Bant", "RULO-S": "Sarı Bant",
            "KUTU-STD": "KUTU", "KB-K": "Kesilmiş Kırmızı Bant",
            "KB-M": "Kesilmiş Mavi Bant", "KB-S": "Kesilmiş Sarı Bant",
            "BMK": "Bantlanmış Mavi Kutu", "BKK": "Bantlanmış Kırmızı Kutu",
            "BSK": "Bantlanmış Sarı Kutu",
        }
        sample_boms = dict(connection.execute(
            "SELECT items.code, boms.active FROM boms "
            "JOIN items ON items.id=boms.product_item_id WHERE boms.version=1 "
            "AND items.code IN ('P001','P002','P003')"
        ))
        assert sample_boms == {"P001": 1, "P002": 0, "P003": 1}
        sample_bom_shapes = {
            "P001": ("BKK", "KB-K", "RULO-K"),
            "P002": ("BMK", "KB-M", "RULO-M"),
            "P003": ("BSK", "KB-S", "RULO-S"),
        }
        for product_code, (semi_code, tape_code, roll_code) in sample_bom_shapes.items():
            bom_id = connection.execute(
                "SELECT boms.id FROM boms JOIN items ON items.id=boms.product_item_id "
                "WHERE items.code=? AND boms.version=1", (product_code,),
            ).fetchone()[0]
            rows = connection.execute(
                "SELECT component.code, line.qty_per_unit, line.operation_seq, parent_component.code "
                "FROM bom_lines AS line JOIN items AS component ON component.id=line.component_item_id "
                "LEFT JOIN bom_lines AS parent_line ON parent_line.id=line.parent_line_id "
                "LEFT JOIN items AS parent_component ON parent_component.id=parent_line.component_item_id "
                "WHERE line.bom_id=? ORDER BY line.id", (bom_id,),
            ).fetchall()
            assert [(row[0], float(row[1]), row[2], row[3]) for row in rows] == [
                (semi_code, 1.0, 30, None),
                ("KUTU-STD", 1.0, 20, semi_code),
                (tape_code, 2.0, 10, semi_code),
                (roll_code, 0.5, None, tape_code),
            ]
        assert connection.execute(
            "SELECT COUNT(*) FROM route_templates "
            "JOIN items ON items.id=route_templates.product_item_id "
            "WHERE route_templates.version=3 AND route_templates.active=1 "
            "AND items.code IN ('P001','P002','P003')"
        ).fetchone()[0] == 3
        sample_routes = {
            "P001": ("BKK", "KB-K", "RULO-K"),
            "P002": ("BMK", "KB-M", "RULO-M"),
            "P003": ("BSK", "KB-S", "RULO-S"),
        }
        expected_steps = (10, 20, 30, 40)
        for product_code, (semi_code, tape_code, roll_code) in sample_routes.items():
            rows = connection.execute(
                "SELECT steps.seq, stations.code, operations.name, input_item.code, steps.input_qty, "
                "output_item.code, steps.output_qty, steps.step_type "
                "FROM route_template_steps AS steps "
                "JOIN route_templates ON route_templates.id=steps.route_template_id "
                "JOIN items AS product ON product.id=route_templates.product_item_id "
                "JOIN station_operations AS operations ON operations.id=steps.operation_id "
                "JOIN stations ON stations.id=operations.station_id "
                "LEFT JOIN items AS input_item ON input_item.id=steps.input_item_id "
                "JOIN items AS output_item ON output_item.id=steps.output_item_id "
                "WHERE product.code=? AND route_templates.version=3 ORDER BY steps.seq", (product_code,),
            ).fetchall()
            assert tuple(row[0] for row in rows) == expected_steps
            assert [(row[1], row[2], row[3], float(row[4]), row[5], float(row[6]), row[7]) for row in rows] == [
                ("GIYOTIN-01", "Kesme", roll_code, 0.5, tape_code, 1.0, "TRANSFORM"),
                ("BANTLAMA-01", "Bantlama işlemi", tape_code, 2.0, semi_code, 1.0, "TRANSFORM"),
                ("KONVEYOR-01", "Kalite Kontrol", semi_code, 1.0, semi_code, 1.0, "PASS_THROUGH"),
                ("PAKETLEME-01", "Paketleme işlemi", semi_code, 1.0, product_code, 1.0, "TRANSFORM"),
            ]
        assert connection.execute(
            "SELECT COUNT(*) FROM items WHERE code IN ('P001','P002','P003','RULO-M','RULO-K','RULO-S',"
            "'KUTU-STD','KB-K','KB-M','KB-S','BMK','BKK','BSK')"
        ).fetchone()[0] == 13

    assert "Mavi Kutu" in result.stdout


@pytest.mark.parametrize(
    ("environment", "gateway", "message"),
    [("development", "mock", "test"), ("test", "http", "mock")],
)
def test_seed_demo_requires_test_environment_and_mock_gateway(
    monkeypatch, environment: str, gateway: str, message: str,
) -> None:
    monkeypatch.setattr(
        entrypoint, "settings",
        replace(entrypoint.settings, environment=environment, mes_gateway_mode=gateway),
    )

    with pytest.raises(RuntimeError, match=message):
        entrypoint.seed_demo_data()
