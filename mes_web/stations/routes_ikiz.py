"""Zehra'nin ray yonlendiricisi (B4.2, B4.3). Iskelet: Atolye; icini Zehra doldurur.

Beklenen uclar: GET /ikiz, GET /api/v2/kip.
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from ..config import AppConfig
from .ortam import RayOrtami


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/ikiz", response_class=FileResponse)
    async def ikiz(request: Request) -> Response:
        if request.query_params.get("twin") != "live":
            query = request.url.include_query_params(twin="live").query
            return RedirectResponse(f"/ikiz?{query}")
        return FileResponse(ortam.static_dir / "ikiz.html")

    @router.get("/api/v2/kip")
    async def kip() -> dict[str, str]:
        return {"kip": AppConfig.from_env().kip}

    return router


def baslat(ortam: RayOrtami) -> None:
    return None


def durdur() -> None:
    return None
