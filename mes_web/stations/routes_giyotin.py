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

import logging

from fastapi import APIRouter

from .giyotin import GiyotinDinleyici
from .ortam import RayOrtami

_LOG = logging.getLogger(__name__)
_dinleyici: GiyotinDinleyici | None = None


def build_router(ortam: RayOrtami) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v2/giyotin")
    def giyotin_durumu() -> dict:
        return (_dinleyici or GiyotinDinleyici(ortam)).ozet()

    return router


def baslat(ortam: RayOrtami) -> None:
    global _dinleyici
    _dinleyici = GiyotinDinleyici(ortam)
    try:
        _dinleyici.baslat()
    except (ImportError, OSError, RuntimeError, ValueError):
        _LOG.exception("Giyotin MQTT dinleyicisi başlatılamadı")
        durdur()


def durdur() -> None:
    global _dinleyici
    dinleyici, _dinleyici = _dinleyici, None
    if dinleyici is not None:
        dinleyici.durdur()
