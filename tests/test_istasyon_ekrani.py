import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import mes_web.app as app_module
from mes_web.stations import bridge
from test_stations import _Sink, _hazirla, _kayit, _manager


class KesimTabletiTests(unittest.TestCase):
    def test_tablet_sunucudaki_kesim_esigini_okur(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as klasor:
            manager = _manager(klasor, qty=3)
            sink = _Sink()
            with (
                patch.object(app_module, "oee_state_manager", manager),
                patch.object(app_module, "runtime_service", type("Runtime", (), {"excel_sink": sink})()),
            ):
                client = TestClient(app_module.create_app())
                self.addCleanup(client.close)
                _hazirla(client, "kesim")
                basla = client.post("/api/v2/istasyonlar/kesim/basla", json={"request_id": "basla", "order_id": "WO-1"})
                self.assertEqual(basla.status_code, 200, basla.text)
                kayit = _kayit(manager, sink)
                for n in range(1, 8):
                    bridge.kesim_kaydi(kayit, request_id=f"up-{n}", n=n, boot="T1")
                    if n in (5, 7):
                        response = client.get("/api/v2/istasyonlar?istasyon=kesim")
                        row = response.json()["progress"]["order"]["istasyonlar"]["kesim"]
                        expected = (5, 6, False, 0) if n == 5 else (7, 6, True, 1)
                        self.assertEqual((row["adet"], row["minimum"], row["bitir_acik"], row["fazla"]), expected)

    def test_tablet_stil_dosyasini_sunucu_sunar(self):
        with self.subTest("kesim ve bantlama aynı stili yükler"), patch.object(app_module, "runtime_service", None):
            client = TestClient(app_module.create_app())
            self.addCleanup(client.close)
            for station in ("kesim", "bantlama"):
                self.assertIn('href="/static/istasyon.css"', client.get(f"/istasyon/{station}").text)
            self.assertTrue(client.get("/static/istasyon.css").headers.get("content-type", "").startswith("text/css"))
