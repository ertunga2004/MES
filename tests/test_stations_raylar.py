from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from mes_web.oee_state import OeeRuntimeStateManager, default_runtime_state
from mes_web.stations import routes
from mes_web.stations.ortam import RayOrtami


class RaySozlesmesiTests(unittest.TestCase):
    """Ray iskeleti: dort ray, sabit sozlesme; baslat/durdur sunucu omrunde tam bir kez."""

    def test_dort_ray_ve_sozlesme(self) -> None:
        adlar = [r.__name__.rsplit(".", 1)[1] for r in routes.RAYLAR]
        self.assertEqual(adlar, ["routes_giyotin", "routes_ikiz", "routes_kutu", "routes_erpnext"])
        for ray in routes.RAYLAR:
            for ad in ("build_router", "baslat", "durdur"):
                self.assertTrue(callable(getattr(ray, ad, None)), f"{ray.__name__}.{ad}")

    def test_baslat_ve_durdur_bir_kez(self) -> None:
        sayac: dict[str, list[str]] = {}

        def sahte_ray(ad: str):
            class _Ray:
                __name__ = f"mes_web.stations.{ad}"

                @staticmethod
                def build_router(ortam: RayOrtami) -> APIRouter:
                    self.assertIsInstance(ortam, RayOrtami)
                    r = APIRouter()

                    @r.get(f"/test-ray/{ad}")
                    def _uc() -> dict[str, str]:
                        return {"ray": ad}

                    return r

                @staticmethod
                def baslat(ortam: RayOrtami) -> None:
                    sayac.setdefault(ad, []).append("baslat")

                @staticmethod
                def durdur() -> None:
                    sayac.setdefault(ad, []).append("durdur")

            return _Ray

        raylar = tuple(sahte_ray(a) for a in ("routes_giyotin", "routes_ikiz", "routes_kutu", "routes_erpnext"))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, patch.object(routes, "RAYLAR", raylar), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            manager = OeeRuntimeStateManager(Path(d) / "s.json")
            manager.write_state(default_runtime_state())
            app = FastAPI()
            app.include_router(routes.build_station_router(lambda: manager, lambda: None, lambda: "t", Path(d)))
            with TestClient(app) as client:
                self.assertEqual(client.get("/test-ray/routes_kutu").json(), {"ray": "routes_kutu"})
        self.assertEqual(sayac, {a: ["baslat", "durdur"] for a in ("routes_giyotin", "routes_ikiz", "routes_kutu", "routes_erpnext")})


if __name__ == "__main__":
    unittest.main()
