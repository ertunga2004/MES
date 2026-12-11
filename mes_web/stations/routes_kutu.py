"""Zeynep'in ray yonlendiricisi (B2.7, B2.3, B2.8, B2.4). Iskelet: Atolye; icini Zeynep doldurur.

Beklenen uclar: bantlama, kalite, kapat-eksik, izleme uclari; izleyici baslat()'ta.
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
