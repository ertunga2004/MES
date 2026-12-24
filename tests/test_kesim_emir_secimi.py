from __future__ import annotations

import ortam_izolasyonu  # noqa: F401

import tempfile
import unittest

from fastapi.testclient import TestClient
from unittest.mock import patch

import mes_web.app as app_module
from test_stations import _manager, _Sink


class KesimEmirSecimiTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.manager = _manager(directory, orders=2)
        self.sink = _Sink()
        runtime = type("Runtime", (), {"excel_sink": self.sink, "oee_manager": self.manager})()
        self.enterContext(patch.object(app_module, "oee_state_manager", self.manager))
        self.enterContext(patch.object(app_module, "runtime_service", runtime))
        self.client = TestClient(app_module.create_app())
        self.addCleanup(self.client.close)

    def test_kesim_sirasi_kuyruk_sirasiyla_emir_bilgilerini_verir(self) -> None:
        progress = self.client.get("/api/v2/istasyonlar").json()["progress"]

        self.assertEqual([(e["order_id"], e["renk"], e["kutu"], e["siradaki"]) for e in progress["emirler"]],
                         [("WO-1", "red", 2, "kesim"), ("WO-2", "red", 2, "kesim")])
