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
        self.manager = _manager(directory)
        self.sink = _Sink()
        state = self.manager.read_state()
        orders = state["workOrders"]
        orders["ordersById"]["PAKET"] = {
            **orders["ordersById"]["WO-1"],
            "orderId": "PAKET",
            "materials": [{"stockCode": "KUTU"}],
        }
        orders["orderSequence"].insert(0, "PAKET")
        self.manager.write_state(state)

        runtime = type("Runtime", (), {"excel_sink": self.sink, "oee_manager": self.manager})()
        self.enterContext(patch.object(app_module, "oee_state_manager", self.manager))
        self.enterContext(patch.object(app_module, "runtime_service", runtime))
        self.client = TestClient(app_module.create_app())
        self.addCleanup(self.client.close)

    def test_kesim_sirasi_paket_emrini_atlar_ve_emir_bilgilerini_verir(self) -> None:
        progress = self.client.get("/api/v2/istasyonlar").json()["progress"]

        self.assertEqual(progress["sirada"], ["PAKET", "WO-1"])
        self.assertEqual(progress["kesim_sirasi"], [{"order_id": "WO-1", "renk": "red", "kutu": 2}])

    def test_paket_emri_dogrudan_istekle_baslatilamaz(self) -> None:
        response = self.client.post(
            "/api/v2/istasyonlar/kesim/basla",
            json={"request_id": "paket-basla", "order_id": "PAKET"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "PAKET_EMRI_ISTASYONDA_BASLATILAMAZ")
        self.assertFalse(self.manager.read_state()["workOrders"]["activeOrderId"])
        self.assertEqual(self.sink.events, [])
