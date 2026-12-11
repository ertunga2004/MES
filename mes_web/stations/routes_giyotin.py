"""Zehra'nin ray yonlendiricisi (B5.4a, B5.4b, B5.4c). Iskelet: Atolye; icini Zehra doldurur.

Beklenen uclar: GET /api/v2/giyotin, POST /api/v2/giyotin/komut; giyotin dinleyicisi baslat()'ta.
Sozlesme (`routes.py` bunu cagirir, adlari ve imzalari degistirme):
- `build_router(ortam)`: uclari ekleyip yonlendiriciyi dondurur.
- `baslat(ortam)`: sunucu acilisinda BIR KEZ cagrilir; arka plan isi (MQTT dinleyici vb.) burada baslar.
- `durdur()`: sunucu kapanirken BIR KEZ cagrilir; baslatilani kapatir.
`router.on_startup` / `on_shutdown` KULLANMA: FastAPI 0.167'de alt yonlendirici olaylari birden cok kez calisir.
Bir kez calismayi `routes.py` garanti eder (`tests/test_stations_raylar.py`).
"""

from __future__ import annotations

from fastapi import APIRouter

from .ortam import RayOrtami


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()
    return router


def baslat(ortam: RayOrtami) -> None:
    return None


def durdur() -> None:
    return None
