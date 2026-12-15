from __future__ import annotations

import ortam_izolasyonu

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from mes_web.app import create_app


class KipUcuTest(unittest.TestCase):
    def test_endpoint_reads_sim_mode_from_environment(self):
        with patch.dict(os.environ, {"MES_WEB_KIP": "sim"}):
            client = TestClient(create_app())
            response = client.get("/api/v2/kip")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"kip": "sim"})

    def test_endpoint_returns_gercek_in_gercek_mode(self):
        with patch.dict(os.environ, {"MES_WEB_KIP": "gercek"}):
            client = TestClient(create_app())
            response = client.get("/api/v2/kip")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"kip": "gercek"})

    def test_ikiz_defaults_to_live_and_preserves_other_parameters(self):
        client = TestClient(create_app())
        response = client.get("/ikiz?kamera=robot", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(response.headers["Location"], "/ikiz?kamera=robot&twin=live")
        self.assertEqual(client.get("/ikiz?twin=live").status_code, 200)
