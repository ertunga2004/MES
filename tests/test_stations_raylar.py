from __future__ import annotations

import ortam_izolasyonu  # noqa: F401  T0: mes_web iceri aktarimindan once; testler gercek logs/ klasorune yazmaz

import contextlib
import io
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

    def _calistir(self, raylar) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, patch.object(routes, "RAYLAR", raylar), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            manager = OeeRuntimeStateManager(Path(d) / "s.json")
            manager.write_state(default_runtime_state())
            app = FastAPI()
            app.include_router(routes.build_station_router(lambda: manager, lambda: None, lambda: "t", Path(d)))
            with TestClient(app):
                pass

    @staticmethod
    def _ray(ad: str, kayit: list[str], *, baslat_hata: bool = False, durdur_hata: bool = False):
        class _Ray:
            __name__ = f"mes_web.stations.{ad}"

            @staticmethod
            def build_router(ortam: RayOrtami) -> APIRouter:
                return APIRouter()

            @staticmethod
            def baslat(ortam: RayOrtami) -> None:
                if baslat_hata:
                    raise RuntimeError("baslat")
                kayit.append(f"{ad}+")

            @staticmethod
            def durdur() -> None:
                kayit.append(f"{ad}-")
                if durdur_hata:
                    raise RuntimeError("durdur")

        return _Ray

    def test_yarim_acilista_baslayanlar_kapanir(self) -> None:
        kayit: list[str] = []
        raylar = (self._ray("a", kayit), self._ray("b", kayit), self._ray("c", kayit, baslat_hata=True), self._ray("d", kayit))
        with self.assertRaises(RuntimeError):
            self._calistir(raylar)
        self.assertEqual(kayit, ["a+", "b+", "b-", "a-"])

    def test_kapanista_bir_ray_hatasi_digerlerini_engellemez(self) -> None:
        kayit: list[str] = []
        raylar = (self._ray("a", kayit), self._ray("b", kayit, durdur_hata=True), self._ray("c", kayit))
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                self._calistir(raylar)
            except RuntimeError:
                pass
        self.assertEqual(kayit, ["a+", "b+", "c+", "c-", "b-", "a-"])


if __name__ == "__main__":
    unittest.main()
