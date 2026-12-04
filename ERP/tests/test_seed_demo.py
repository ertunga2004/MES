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
            "JOIN station_operations AS operation ON operation.id=steps.operation_id "
            "JOIN stations ON stations.id=operation.station_id "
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
